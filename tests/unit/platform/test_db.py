"""PostgreSQL connection foundation: configuration, engine wiring, health check, error translation."""

from __future__ import annotations

from typing import Any

import psycopg
import psycopg.errors
import pytest
from sqlalchemy.exc import OperationalError as SAOperationalError
from sqlalchemy.exc import ProgrammingError as SAProgrammingError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.platform.db import (
    Database,
    DatabaseConfig,
    DatabaseHealth,
    SqlAlchemyDatabase,
    translate_database_error,
)
from tests.fakes.sqlalchemy_stub import StubEngine, stub_database
from tests.helpers import BASE_ENV, DB_TEST_PASSWORD

SESSION_POOLER = f"postgresql://cii_app.ref:{DB_TEST_PASSWORD}@aws-0-ap-northeast-2.pooler.supabase.com:5432/postgres"
DIRECT = f"postgresql://cii_app:{DB_TEST_PASSWORD}@db.abcdefghijkl.supabase.co:5432/postgres"


# --- configuration -----------------------------------------------------------------------


@pytest.mark.parametrize("url", [SESSION_POOLER, DIRECT, DIRECT.replace("postgresql", "postgres")])
def test_accepts_session_pooler_and_direct_connections(url: str) -> None:
    config = DatabaseConfig(url=url)
    assert config.sqlalchemy_url().drivername == "postgresql+psycopg"
    assert DB_TEST_PASSWORD not in repr(config)
    assert DB_TEST_PASSWORD not in str(config.sqlalchemy_url())
    assert "cii_app" not in repr(config)


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (f"postgresql://u:{DB_TEST_PASSWORD}@x.pooler.supabase.com:6543/postgres",
         "transaction pooler"),
        (f"mysql://u:{DB_TEST_PASSWORD}@host/db", "postgresql:// scheme"),
        (f"postgresql://:{DB_TEST_PASSWORD}@host/db", "user, host and database"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@/db", "user, host and database"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host", "user, host and database"),
        (f"not a url {DB_TEST_PASSWORD}", "not a valid PostgreSQL connection URL"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host/db?sslmode=disable", "sslmode"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host/db?sslmode=require", "sslmode"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host/db?sslrootcert=/x", "sslrootcert"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host/db?connect_timeout=0", "connect_timeout"),
        (f"postgresql://u:{DB_TEST_PASSWORD}@host/db?options=-c%20statement_timeout%3D0",
         "options"),
    ],
)
def test_rejects_unsafe_or_invalid_urls_without_echoing_the_password(url: str, message: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        DatabaseConfig(url=url)
    assert message in str(caught.value)
    assert DB_TEST_PASSWORD not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "overrides",
    [{"connect_timeout_s": 0}, {"connect_timeout_s": 61}, {"statement_timeout_ms": 0},
     {"statement_timeout_ms": 600001}, {"ssl_root_cert": ""}],
)
def test_rejects_unbounded_timeouts_and_empty_root_cert(overrides: dict[str, Any]) -> None:
    with pytest.raises(ConfigurationError):
        DatabaseConfig(url=DIRECT, **overrides)


def test_ssl_root_cert_must_be_system_or_an_existing_file(tmp_path) -> None:
    with pytest.raises(ConfigurationError, match="readable CA file"):
        DatabaseConfig(url=DIRECT, ssl_root_cert=str(tmp_path / "missing.crt"))
    ca_file = tmp_path / "provider-ca.crt"
    ca_file.write_text("placeholder", encoding="utf-8")
    assert DatabaseConfig(url=DIRECT, ssl_root_cert=str(ca_file)).connect_args()[
        "sslrootcert"
    ] == str(ca_file)


def test_connect_args_always_verify_full_with_bounded_timeouts() -> None:
    config = DatabaseConfig(url=DIRECT, connect_timeout_s=7, statement_timeout_ms=1500)
    assert config.connect_args() == {
        "sslmode": "verify-full",
        "sslrootcert": "system",
        "connect_timeout": 7,
        "application_name": "cii",
        "options": "-c statement_timeout=1500",
    }


def test_from_settings() -> None:
    with pytest.raises(ConfigurationError, match="CII_DATABASE_URL"):
        DatabaseConfig.from_settings(Settings.from_env(BASE_ENV))
    settings = Settings.from_env({
        **BASE_ENV,
        "CII_DATABASE_URL": DIRECT,
        "CII_DATABASE_CONNECT_TIMEOUT_SECONDS": "5",
        "CII_DATABASE_STATEMENT_TIMEOUT_MS": "2000",
    })
    config = DatabaseConfig.from_settings(settings)
    assert (config.connect_timeout_s, config.statement_timeout_ms) == (5, 2000)
    assert (config.host, config.port, config.database) == ("db.abcdefghijkl.supabase.co", 5432,
                                                           "postgres")


# --- engine wiring -----------------------------------------------------------------------


def test_engine_is_created_lazily_with_tls_timeouts_and_hidden_parameters() -> None:
    engine = StubEngine()
    database = stub_database(engine, connect_timeout_s=9)
    assert engine.statements == []  # no connection at construction
    (url,), kwargs = engine.created_with  # type: ignore[misc]
    assert url.drivername == "postgresql+psycopg"
    assert kwargs["connect_args"]["sslmode"] == "verify-full"
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["hide_parameters"] is True
    assert kwargs["pool_timeout"] == 9
    assert isinstance(database, Database)
    assert DB_TEST_PASSWORD not in repr(database)


def test_real_engine_passes_verify_full_and_timeouts_to_libpq(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    def fake_connect(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        raise psycopg.OperationalError(
            f'connection to server failed: FATAL: password authentication failed for user "cii_app" '
            f"{DB_TEST_PASSWORD}"
        )

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    database = SqlAlchemyDatabase(DatabaseConfig(url=DIRECT, statement_timeout_ms=4000))
    with pytest.raises(StorageError) as caught:
        database.health_check()
    assert {key: captured[key] for key in ("sslmode", "sslrootcert", "connect_timeout",
                                           "application_name", "options")} == {
        "sslmode": "verify-full",
        "sslrootcert": "system",
        "connect_timeout": 10,
        "application_name": "cii",
        "options": "-c statement_timeout=4000",
    }
    error = caught.value
    assert (error.code, error.retryable, error.details["failure"]) == (
        ErrorCode.STORE_READ_FAILED, False, "authentication",
    )
    rendered = f"{error} {error!r} {error.to_payload().model_dump_json()}"
    assert DB_TEST_PASSWORD not in rendered and "cii_app" not in rendered
    assert error.__cause__ is None and error.__context__ is None
    database.dispose()


# --- health check ------------------------------------------------------------------------


def test_health_check_runs_read_only_and_rolls_back() -> None:
    engine = StubEngine()
    health = stub_database(engine).health_check()
    assert engine.statements[0] == "SET TRANSACTION READ ONLY"
    assert engine.rollbacks == 1 and engine.closed == 1
    assert all(statement.lstrip().upper().startswith(("SET TRANSACTION", "SELECT"))
               for statement in engine.statements)
    assert health == DatabaseHealth(
        server_version_num=160004, server_version="16.4", statement_timeout="30s",
        read_only_transaction=True, tls_in_use=True, latency_ms=42,
    )
    assert health.version_supported and health.ok


@pytest.mark.parametrize(
    ("row", "tls", "attribute"),
    [
        ((140011, "14.11", "30s", "on"), True, "version_supported"),
        ((160004, "16.4", "30s", "on"), False, "ok"),
        ((160004, "16.4", "30s", "on"), None, "ok"),
        ((160004, "16.4", "30s", "off"), True, "ok"),
    ],
)
def test_health_is_not_ok_for_old_versions_plaintext_or_writable(row, tls, attribute) -> None:
    health = stub_database(StubEngine(row=row, tls=tls)).health_check()
    assert getattr(health, attribute) is False


@pytest.mark.parametrize("row", [None, ("16", "16.4", "30s", "on"), (True, "x", "y", "on"), (1,)])
def test_unexpected_health_rows_fail_closed(row: Any) -> None:
    with pytest.raises(StorageError) as caught:
        stub_database(StubEngine(row=row)).health_check()
    assert caught.value.details["failure"] == "unexpected_result"


def test_dispose_releases_the_engine() -> None:
    engine = StubEngine()
    stub_database(engine).dispose()
    assert engine.disposed == 1


# --- error translation -------------------------------------------------------------------


def _wrapped(orig: BaseException) -> SAOperationalError:
    return SAOperationalError("SELECT 1", {"secret_param": DB_TEST_PASSWORD}, orig)


TRANSLATIONS = [
    ("invalid_password", _wrapped(psycopg.errors.InvalidPassword("x")), "authentication", False),
    ("auth_message", psycopg.OperationalError("password authentication failed for user"),
     "authentication", False),
    ("statement_timeout", _wrapped(psycopg.errors.QueryCanceled(
        "canceling statement due to statement timeout")), "statement_timeout", True),
    ("connect_timeout", psycopg.OperationalError("connection timeout expired"),
     "connect_timeout", True),
    ("tls", psycopg.OperationalError("SSL error: certificate verify failed"), "tls", False),
    ("database_missing", _wrapped(psycopg.errors.InvalidCatalogName("x")), "database_missing",
     False),
    ("too_many_connections", _wrapped(psycopg.errors.TooManyConnections("x")), "unavailable",
     True),
    ("server_gone", psycopg.OperationalError("server closed the connection unexpectedly"),
     "unavailable", True),
    ("os_error", ConnectionRefusedError("refused"), "unavailable", True),
    ("pool_timeout", PoolTimeoutError("QueuePool limit"), "pool_timeout", True),
    ("programming", _wrapped(psycopg.ProgrammingError("syntax error")), "database_error", False),
    ("programming_realistic_wrapper",
     SAProgrammingError("SELECT 1", {}, psycopg.ProgrammingError("syntax error")),
     "database_error", False),
    ("interface_error", psycopg.InterfaceError("the connection is closed"), "unavailable", True),
    ("sqlalchemy_operational_without_driver_error", SAOperationalError("SELECT 1", {}, None),
     "unavailable", True),
]


@pytest.mark.parametrize(("case", "exc", "failure", "retryable"), TRANSLATIONS,
                         ids=[t[0] for t in TRANSLATIONS])
def test_error_translation(case: str, exc: BaseException, failure: str, retryable: bool) -> None:
    error = translate_database_error(exc, operation="read")
    assert error.code is ErrorCode.STORE_READ_FAILED
    assert (error.details["failure"], error.retryable) == (failure, retryable)
    assert error.details["component"] == "postgres"
    assert DB_TEST_PASSWORD not in error.to_payload().model_dump_json()


def test_sqlstate_is_reported_and_write_operations_use_the_write_code() -> None:
    error = translate_database_error(_wrapped(psycopg.errors.InvalidPassword("x")),
                                     operation="write")
    assert error.code is ErrorCode.STORE_WRITE_FAILED
    assert error.details["sqlstate"] == "28P01"


def test_health_check_translates_driver_errors_from_the_engine() -> None:
    engine = StubEngine(fail_with=_wrapped(psycopg.errors.QueryCanceled("x")))
    with pytest.raises(StorageError) as caught:
        stub_database(engine).health_check()
    assert caught.value.details["failure"] == "statement_timeout"
    assert caught.value.retryable is True
    assert caught.value.__context__ is None
