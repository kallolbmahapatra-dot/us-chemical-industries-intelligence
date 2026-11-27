"""Supabase PostgreSQL connection foundation (ADR-0005; E §3.1, §3.13; K §4; preflight P-PG-01/02).

Scope: validated connection configuration, a lazily connecting SQLAlchemy 2.x Core engine over
psycopg 3, a read-only health check, sanitized error translation and the transaction boundary used
by the module repositories (``transaction()``). There are no tables or domain logic here: the
schema of E is applied by the reviewed migrations under ``db/migrations`` (see
``cii.platform.migrations``) and each owning module keeps its SQL in its own ``repo.py``.

Security rules enforced in code:

* TLS is always ``sslmode=verify-full`` (certificate chain and host name). No setting weakens it.
* The connection URL is validated by allowlist: no query parameters at all (any of them could
  override the host, port or TLS behaviour), a syntactically valid host, and the parameters that
  SQLAlchemy will hand to libpq must equal the validated host and port.
* Bounded ``connect_timeout`` and server-side ``statement_timeout``; the health check verifies
  that the server actually applied the statement timeout.
* Supabase's transaction-mode pooler (port 6543) is rejected: CII needs session-mode or direct
  connections for prepared statements and advisory locks (ADR-0005 decision 2).
* The connection URL (which contains the password) is never rendered in ``repr``, errors or logs.
* The health check runs in a ``READ ONLY`` transaction that is always rolled back.
* Repository SQL runs through ``transaction()``: bound parameters only, one transaction per unit of
  work, commit on success and rollback on any error; driver errors leave as sanitized
  ``StorageError`` values that carry the SQLSTATE and nothing else from the server.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

import psycopg
import psycopg.errors
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import (
    ArgumentError,
    DBAPIError,
    InterfaceError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError, StorageError

APPLICATION_NAME = "cii"
MINIMUM_SERVER_VERSION_NUM = 150000  # A-04 / ADR-0005 decision 1: PostgreSQL >= 15
SSL_MODE = "verify-full"
_SUPABASE_TRANSACTION_POOLER_PORT = 6543
_ALLOWED_DRIVERS = frozenset({"postgresql", "postgres", "postgresql+psycopg"})
# A DNS host name (no trailing dot), an IPv4 address or a bracket-free IPv6 literal. This rejects
# '@' (an unescaped password character), '/' (Unix sockets), ',' (multi-host) and other syntax.
_HOST = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$|^[0-9A-Fa-f:]+$"
)
# The only libpq parameters that may come from the URL; everything else is set by CII.
_URL_DERIVED_PARAMETERS = frozenset({"host", "port", "user", "password", "dbname"})
_DATABASE_ERRORS: tuple[type[BaseException], ...] = (SQLAlchemyError, psycopg.Error, OSError)
# Inside a repository transaction an OSError is more likely to come from the caller's own block
# (a staging file) than from the driver, so only driver and SQLAlchemy errors are translated there.
_TRANSACTION_ERRORS: tuple[type[BaseException], ...] = (SQLAlchemyError, psycopg.Error)

_SET_READ_ONLY = text("SET TRANSACTION READ ONLY")
# statement_timeout is read from pg_settings in its base unit (milliseconds) so it can be compared
# with the configured value; current_setting() would return a formatted string such as '30s'.
_HEALTH_SQL = text(
    "SELECT current_setting('server_version_num')::int, current_setting('server_version'), "
    "(SELECT setting FROM pg_settings WHERE name = 'statement_timeout'), "
    "current_setting('transaction_read_only')"
)


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    url: str = field(repr=False)
    ssl_root_cert: str = "system"
    connect_timeout_s: int = 10
    statement_timeout_ms: int = 30000
    _parsed: URL = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_parsed", _parse_database_url(self.url))
        if not 1 <= self.connect_timeout_s <= 60:
            raise ConfigurationError("Database connect timeout must be between 1 and 60 seconds")
        if not 1 <= self.statement_timeout_ms <= 600000:
            raise ConfigurationError(
                "Database statement timeout must be between 1 and 600000 milliseconds"
            )
        root = self.ssl_root_cert.strip()
        if not root:
            raise ConfigurationError("CII_DATABASE_SSL_ROOT_CERT must be 'system' or a file path")
        if root != "system" and not os.path.isfile(root):
            raise ConfigurationError(
                "CII_DATABASE_SSL_ROOT_CERT must be 'system' or point to a readable CA file"
            )

    def __repr__(self) -> str:
        return (
            f"DatabaseConfig(host={self.host!r}, port={self.port!r}, database={self.database!r}, "
            f"sslmode={SSL_MODE!r}, connect_timeout_s={self.connect_timeout_s!r}, "
            f"statement_timeout_ms={self.statement_timeout_ms!r})"
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> DatabaseConfig:
        missing = settings.missing_database_requirements()
        if missing:
            raise ConfigurationError(
                "Database is not configured; missing: " + ", ".join(missing)
            )
        assert settings.database_url is not None
        return cls(
            url=settings.database_url,
            ssl_root_cert=settings.database_ssl_root_cert,
            connect_timeout_s=settings.database_connect_timeout_seconds,
            statement_timeout_ms=settings.database_statement_timeout_ms,
        )

    @property
    def host(self) -> str | None:
        return self._parsed.host

    @property
    def port(self) -> int | None:
        return self._parsed.port

    @property
    def database(self) -> str | None:
        return self._parsed.database

    def sqlalchemy_url(self) -> URL:
        return self._parsed.set(drivername="postgresql+psycopg")

    def connect_args(self) -> dict[str, Any]:
        """libpq parameters passed by psycopg in addition to host, port, user, password, dbname."""
        return {
            "sslmode": SSL_MODE,
            "sslrootcert": self.ssl_root_cert.strip(),
            "connect_timeout": self.connect_timeout_s,
            "application_name": APPLICATION_NAME,
            "options": f"-c statement_timeout={self.statement_timeout_ms}",
        }


def _parse_database_url(raw: str) -> URL:
    """Validate the URL by allowlist. Messages never echo it (it contains the password)."""
    parsed: URL | None = None
    try:
        parsed = make_url(raw.strip())
    except (ArgumentError, ValueError, TypeError, AttributeError):
        parsed = None
    if parsed is None:
        raise ConfigurationError("CII_DATABASE_URL is not a valid PostgreSQL connection URL")
    if parsed.drivername not in _ALLOWED_DRIVERS:
        raise ConfigurationError("CII_DATABASE_URL must use the postgresql:// scheme")
    if not parsed.host or not parsed.username or not parsed.database:
        raise ConfigurationError("CII_DATABASE_URL must include a user, host and database name")
    if parsed.query:
        # Any query parameter could override the host, port or TLS behaviour (e.g. host=,
        # port=, sslkeylogfile=, ssl_min_protocol_version=). CII sets all of them itself.
        raise ConfigurationError(
            "CII_DATABASE_URL must not contain query parameters; CII sets TLS, timeouts and "
            "connection options itself (rejected: " + ", ".join(sorted(parsed.query)) + ")"
        )
    if not _HOST.fullmatch(parsed.host):
        raise ConfigurationError(
            "CII_DATABASE_URL host is not a valid host name; percent-encode special characters "
            "in the password"
        )
    if (
        parsed.host.lower().endswith(".pooler.supabase.com")
        and parsed.port == _SUPABASE_TRANSACTION_POOLER_PORT
    ):
        raise ConfigurationError(
            "The Supabase transaction pooler (port 6543) is not supported; use the session "
            "pooler on port 5432 or a direct connection (ADR-0005)"
        )
    _verify_effective_target(parsed)
    return parsed


def _verify_effective_target(parsed: URL) -> None:
    """Defence in depth: what SQLAlchemy will hand to libpq must equal what was validated."""
    _, params = PGDialect_psycopg().create_connect_args(
        parsed.set(drivername="postgresql+psycopg")
    )
    unexpected = set(params) - _URL_DERIVED_PARAMETERS
    port = params.get("port")
    if (
        unexpected
        or params.get("host") != parsed.host
        or (port is not None and int(port) != parsed.port)
    ):
        raise ConfigurationError(
            "CII_DATABASE_URL resolves to connection parameters that differ from the validated "
            "host and port"
        )


@dataclass(frozen=True, slots=True)
class DatabaseHealth:
    server_version_num: int
    server_version: str
    statement_timeout_ms: int | None
    statement_timeout_applied: bool  # the server reports the configured statement timeout
    read_only_transaction: bool
    tls_in_use: bool | None  # TLS on CII's own client connection (psycopg pgconn.ssl_in_use)
    latency_ms: int

    @property
    def version_supported(self) -> bool:
        return self.server_version_num >= MINIMUM_SERVER_VERSION_NUM

    @property
    def ok(self) -> bool:
        return (
            self.version_supported
            and self.tls_in_use is True
            and self.read_only_transaction
            and self.statement_timeout_applied
        )


@runtime_checkable
class Database(Protocol):
    """Database port. Domain modules never see engines, sessions or SQL drivers through it."""

    def health_check(self) -> DatabaseHealth: ...

    def dispose(self) -> None: ...


@runtime_checkable
class TransactionalDatabase(Protocol):
    """What a module repository needs from the platform: a transaction boundary.

    ``transaction()`` yields a SQLAlchemy Core connection inside one database transaction. The
    transaction commits when the block ends normally and rolls back when it raises. Repositories
    use bound parameters only and never build SQL from caller-supplied text.
    """

    def transaction(self) -> AbstractContextManager[Connection]: ...


_FAILURE_MESSAGES = {
    "authentication": "The database rejected the configured credentials.",
    "tls": "TLS verification of the database connection failed.",
    "connect_timeout": "The database did not accept a connection within the timeout.",
    "pool_timeout": "No database connection became available within the timeout.",
    "statement_timeout": "A database statement exceeded the configured statement timeout.",
    "database_missing": "The configured database does not exist.",
    "configuration": "The database or connection pooler rejected a connection parameter.",
    "unavailable": "The database is unavailable.",
    "unexpected_result": "The database returned an unexpected result.",
    "database_error": "The database reported an error.",
}
_RETRYABLE = frozenset({"connect_timeout", "pool_timeout", "statement_timeout", "unavailable"})

# Classification of driver errors (review finding F-02).
#
# What the real driver does: a failure while *connecting* is raised by psycopg as a plain
# ``psycopg.OperationalError`` whose ``sqlstate`` is ``None``. libpq only exposes the server's
# SQLSTATE through its result object, which psycopg does not use for a failed connection; the
# server's words are inside the message ("connection failed: connection to server at ... failed:
# FATAL:  database "x" does not exist"). Failures after the connection exists (a statement
# cancelled, a table missing) are raised as the psycopg class for their SQLSTATE and do carry it.
# The recorded shapes are in tests/fixtures/postgres/libpq_connect_errors.json.
#
# Consequences, all deliberate and bounded:
#
# * Text is matched only after every double-quoted identifier (host, database, role, relation) has
#   been blanked, so a database that is *named* "timeout expired" or "certificate" cannot steer
#   the result.
# * The few connect-time server rejections whose SQLSTATE CII acts on are recognised by their
#   fixed PostgreSQL message, but only behind the ``FATAL:`` label libpq puts on them.
# * Messages are matched in English only. A message that is not recognised is an availability
#   failure (retryable); it is never promoted to a permanent one. The caller's retry budget, not
#   this module, ends the retrying of a permanent fault that it could not recognise.
_QUOTED_IDENTIFIER = re.compile(r'"(?:[^"]|"")*"')
_CONNECT_FATAL_SQLSTATES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'\bfatal:\s+password authentication failed for user ""'), "28P01"),
    (re.compile(r'\bfatal:\s+role "" does not exist'), "28000"),
    (re.compile(r"\bfatal:\s+no pg_hba\.conf entry for "), "28000"),
    (re.compile(r'\bfatal:\s+database "" does not exist'), "3D000"),
)
# Connection drops that libpq reports with an "SSL" prefix are transport failures, not trust
# failures, and are retryable. Trust failures are matched by specific phrases only, so a host
# name that merely contains "ssl" or "tls" is not misclassified.
_TRANSIENT_SSL_MARKERS = (
    "ssl syscall error",
    "ssl connection has been closed unexpectedly",
    "eof detected",
)
# A pooler or server that refuses a startup parameter (e.g. PgBouncer-style poolers and the
# ``options`` parameter that carries statement_timeout) is a permanent incompatibility.
_CONFIGURATION_MARKERS = (
    "unsupported startup parameter",
    "unrecognized configuration parameter",
)
_TLS_MARKERS = (
    "certificate",
    "server does not support ssl",
    "ssl error",
    "sslmode",
    "tlsv1 alert",
    "handshake",
)


def _message_shape(original: BaseException) -> str:
    """Lower-cased message with quoted identifiers blanked; inspected only, never stored."""
    return _QUOTED_IDENTIFIER.sub('""', str(original)).lower()


def _connect_failure_sqlstate(shape: str) -> str | None:
    """The SQLSTATE of a connect-time server rejection that the driver did not report."""
    for pattern, sqlstate in _CONNECT_FATAL_SQLSTATES:
        if pattern.search(shape):
            return sqlstate
    return None


def _classify(exc: BaseException) -> tuple[str, str | None]:
    """Return ``(failure, sqlstate)``; ``sqlstate`` is only what the driver itself reported."""
    if isinstance(exc, PoolTimeoutError):
        return "pool_timeout", None
    original: BaseException = exc.orig if isinstance(exc, DBAPIError) and exc.orig else exc
    reported = getattr(original, "sqlstate", None) if isinstance(original, psycopg.Error) else None
    shape = _message_shape(original)
    sqlstate = reported or _connect_failure_sqlstate(shape)
    # Definite, permanent answers from the server come first: retrying cannot change them, and
    # they must win over a transport failure on another address in a combined libpq message.
    if sqlstate in ("28P01", "28000") or "authentication failed" in shape:
        return "authentication", reported
    if sqlstate == "3D000":
        return "database_missing", reported
    if any(marker in shape for marker in _CONFIGURATION_MARKERS):
        return "configuration", reported
    if sqlstate == "57014" or "statement timeout" in shape:
        return "statement_timeout", reported
    if isinstance(original, psycopg.errors.ConnectionTimeout) or "timeout expired" in shape:
        return "connect_timeout", reported
    if any(marker in shape for marker in _TRANSIENT_SSL_MARKERS):
        return "unavailable", reported
    if any(marker in shape for marker in _TLS_MARKERS):
        return "tls", reported
    # 08xxx connection exceptions, 53300 too many connections, 57P01-57P03 shutdown/startup.
    if sqlstate == "53300" or (sqlstate or "").startswith(("08", "57P")):
        return "unavailable", reported
    if isinstance(original, (psycopg.OperationalError, psycopg.InterfaceError, OSError)):
        return "unavailable", reported
    # Only fall back to the SQLAlchemy wrapper type when no driver error is attached; otherwise
    # the driver error decides (a wrapped ProgrammingError is not an availability problem).
    if original is exc and isinstance(exc, (OperationalError, InterfaceError)):
        return "unavailable", reported
    return "database_error", reported


def translate_database_error(
    exc: BaseException, *, operation: Literal["read", "write"]
) -> StorageError:
    """Map a driver/SQLAlchemy exception to a sanitized ``StorageError`` (AMB-03).

    The original message is inspected for classification only. The returned error carries a
    fixed user message and, when the driver reported one, the five-character SQLSTATE, never the
    server message, connection string, host or SQL parameters. A connect-time failure has no
    driver SQLSTATE (see the notes above ``_classify``), so ``details["sqlstate"]`` is ``None``
    there even when the classification is certain.
    """
    failure, sqlstate = _classify(exc)
    return StorageError(
        ErrorCode.STORE_READ_FAILED if operation == "read" else ErrorCode.STORE_WRITE_FAILED,
        retryable=failure in _RETRYABLE,
        user_message=_FAILURE_MESSAGES[failure],
        details={"component": "postgres", "failure": failure, "sqlstate": sqlstate},
    )


def _unexpected_result() -> StorageError:
    return StorageError(
        ErrorCode.STORE_READ_FAILED,
        retryable=False,
        user_message=_FAILURE_MESSAGES["unexpected_result"],
        details={"component": "postgres", "failure": "unexpected_result", "sqlstate": None},
    )


def _client_tls_in_use(connection: Any) -> bool | None:
    """TLS state of CII's own connection. Through a pooler, ``pg_stat_ssl`` would describe the
    pooler-to-server link instead, so the client-side libpq state is used."""
    try:
        value = connection.connection.dbapi_connection.pgconn.ssl_in_use
    except AttributeError:
        return None
    return value if isinstance(value, bool) else None


def _session_settings_listener(statement_timeout_ms: int) -> Callable[[Any, Any], None]:
    """A ``connect`` listener that applies the statement timeout on every new connection.

    The ``options=-c statement_timeout=...`` startup parameter is not enough on its own: the
    Supabase session pooler (Supavisor) accepts it but does not forward it, so the server keeps
    its own default (observed: 120000 ms) and the health check reports the timeout as not applied.
    A plain ``SET`` on the new session works through a session-mode pooler and a direct connection
    alike. The value is a validated integer, never caller text.
    """
    statement = f"SET statement_timeout = {int(statement_timeout_ms)}"

    def apply(dbapi_connection: Any, _record: Any) -> None:
        previous = dbapi_connection.autocommit
        dbapi_connection.autocommit = True
        try:
            dbapi_connection.execute(statement)
        finally:
            dbapi_connection.autocommit = previous

    return apply


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


class SqlAlchemyDatabase:
    """``Database`` adapter: SQLAlchemy 2.x Core engine over psycopg 3 (ADR-0005 decision 3).

    Constructing the adapter does not connect; the first connection is made by a call.
    """

    def __init__(
        self,
        config: DatabaseConfig,
        *,
        engine_factory: Callable[..., Engine] = create_engine,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._config = config
        self._clock = clock
        self._engine = engine_factory(
            config.sqlalchemy_url(),
            connect_args=config.connect_args(),
            pool_pre_ping=True,
            pool_timeout=config.connect_timeout_s,
            hide_parameters=True,
        )
        if isinstance(self._engine, Engine):
            event.listen(
                self._engine, "connect", _session_settings_listener(config.statement_timeout_ms)
            )

    def __repr__(self) -> str:
        return f"SqlAlchemyDatabase({self._config!r})"

    def health_check(self) -> DatabaseHealth:
        started = self._clock()
        error: StorageError | None = None
        row: Any = None
        tls: bool | None = None
        try:
            with self._engine.connect() as connection:
                connection.execute(_SET_READ_ONLY)
                row = connection.execute(_HEALTH_SQL).one()
                tls = _client_tls_in_use(connection)
                connection.rollback()
        except _DATABASE_ERRORS as exc:
            error = translate_database_error(exc, operation="read")
        if error is not None:
            raise error
        latency_ms = max(0, round((self._clock() - started) * 1000))
        values: tuple[Any, Any, Any, Any] | None = None
        try:
            values = (row[0], row[1], row[2], row[3])
        except (TypeError, IndexError, KeyError):
            values = None
        if values is None or isinstance(values[0], bool) or not isinstance(values[0], int):
            raise _unexpected_result()
        version_num, version, statement_timeout, read_only = values
        timeout_ms = _as_int(statement_timeout)
        return DatabaseHealth(
            server_version_num=version_num,
            server_version=str(version),
            statement_timeout_ms=timeout_ms,
            statement_timeout_applied=timeout_ms == self._config.statement_timeout_ms,
            read_only_transaction=str(read_only).lower() == "on",
            tls_in_use=tls,
            latency_ms=latency_ms,
        )

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        """One read-write unit of work: commit on success, roll back on any error.

        A ``CIIError`` raised by the block passes through unchanged (after the rollback). A driver
        or SQLAlchemy error becomes a sanitized ``StorageError`` (``STORE_WRITE_FAILED``) raised
        outside the ``except`` block, so neither the statement, its parameters nor the server
        message is chained to it; ``details["sqlstate"]`` keeps the five-character SQLSTATE for
        callers that map database guards (for example the evaluation ``CIE0x`` states).
        """
        error: StorageError | None = None
        try:
            with self._engine.begin() as connection:
                yield connection
        except CIIError:
            raise
        except _TRANSACTION_ERRORS as exc:
            error = translate_database_error(exc, operation="write")
        if error is not None:
            raise error

    def dispose(self) -> None:
        self._engine.dispose()


__all__ = [
    "APPLICATION_NAME",
    "MINIMUM_SERVER_VERSION_NUM",
    "SSL_MODE",
    "Database",
    "DatabaseConfig",
    "DatabaseHealth",
    "SqlAlchemyDatabase",
    "TransactionalDatabase",
    "translate_database_error",
]
