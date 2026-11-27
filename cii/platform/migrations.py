"""Schema migrations runner (E §3, §6; ADR-0005).

The schema is applied by Alembic revisions under ``db/migrations/versions``. Every revision runs
one SQL file from ``db/migrations/sql`` verbatim:

* ``0001`` … ``0014`` are byte-identical copies of the sealed v0.9.4 DDL
  (``architecture-design/v0.9.4/sql``). They are never edited here; a test compares the bytes.
  v0.9.4 differs from v0.9.3 only in the role-membership precondition of ``0014`` (C-14):
  ``0001`` … ``0013`` and the ``0014`` downgrade are byte-identical in both packages.
* ``0015`` onwards are additive migrations owned by the implementation (ADR-0017 decisions).

Why the SQL is executed through the driver connection and not through ``sqlalchemy.text``: the
sealed scripts are multi-statement and contain ``DO $$ … $$`` blocks, ``format('%I')`` calls and
regular-expression literals. ``text()`` would read ``:name`` sequences as bind parameters, and any
call that passes a (possibly empty) parameter collection makes psycopg use server-side binding,
which accepts neither several statements nor a literal ``%``. A psycopg ``execute`` with no
parameters uses the simple query protocol and runs the script exactly as written.

Nothing in this module connects to a database by itself or decides that a migration may run:
callers pass an open connection (tests, the migration CLI). Applying migrations to a live
database needs separate owner authorization (ADR-0017, authority and release gates).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection

from cii.config import ConfigurationError
from cii.platform.db import DatabaseConfig

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_ROOT = REPOSITORY_ROOT / "db" / "migrations"
SQL_DIR = MIGRATIONS_ROOT / "sql"
SEALED_SQL_DIR = REPOSITORY_ROOT / "architecture-design" / "v0.9.4" / "sql"
# The Alembic bookkeeping table lives outside the application schema: migration 0013 grants the
# worker role write access to every table that exists in ``cii`` when it runs, and the migration
# history must not be writable by an application role.
VERSION_TABLE_SCHEMA = "cii_meta"
VERSION_TABLE = "alembic_version"
CONNECTION_ATTRIBUTE = "connection"
LAST_SEALED_REVISION = "0014"

URL_VARIABLE = "CII_MIGRATION_DATABASE_URL"
CONFIRM_VARIABLE = "CII_MIGRATION_CONFIRM_DATABASE"
ROOT_CERT_VARIABLE = "CII_DATABASE_SSL_ROOT_CERT"
MIGRATION_STATEMENT_TIMEOUT_MS = 600000

_SQL_FILE_NAME = re.compile(r"^[0-9]{4}_[a-z0-9_]+(\.down)?\.sql$")


class MigrationError(RuntimeError):
    """Raised for a migration script that is missing or not addressable. Never carries SQL."""


def migration_sql(name: str) -> str:
    """Return the text of ``db/migrations/sql/<name>``; the name is validated, never a path."""
    if not _SQL_FILE_NAME.fullmatch(name):
        raise MigrationError("migration script name is not valid")
    path = SQL_DIR / name
    if not path.is_file():
        raise MigrationError(f"migration script is missing: {name}")
    return path.read_text(encoding="utf-8")


def execute_script(connection: Connection, sql: str) -> None:
    """Run a multi-statement SQL script on ``connection`` inside its current transaction."""
    driver_connection: Any = connection.connection.driver_connection
    if driver_connection is None:  # pragma: no cover - a closed connection is a caller bug
        raise MigrationError("the migration connection is closed")
    driver_connection.execute(sql)


def environment_database_config(env: Mapping[str, str] | None = None) -> DatabaseConfig:
    """Connection configuration for an operator-run ``alembic`` command.

    ``CII_MIGRATION_DATABASE_URL`` is validated like the application URL (``verify-full`` TLS,
    no query parameters) and is accepted only when ``CII_MIGRATION_CONFIRM_DATABASE`` equals the
    database name it targets. The confirmation exists so that a migration cannot reach a live
    database by accident. Messages never contain the URL.
    """
    source = os.environ if env is None else env
    url = source.get(URL_VARIABLE, "").strip()
    if not url:
        raise ConfigurationError(f"{URL_VARIABLE} is not set; nothing was migrated")
    config = DatabaseConfig(
        url=url,
        ssl_root_cert=source.get(ROOT_CERT_VARIABLE, "").strip() or "system",
        statement_timeout_ms=MIGRATION_STATEMENT_TIMEOUT_MS,
    )
    confirmed = source.get(CONFIRM_VARIABLE, "").strip()
    if not confirmed or confirmed != config.database:
        raise ConfigurationError(
            f"{CONFIRM_VARIABLE} must equal the target database name; migrations against a live "
            "database need separate owner authorization"
        )
    return config


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_ROOT))
    if connection is not None:
        config.attributes[CONNECTION_ATTRIBUTE] = connection
    return config


def script_revisions() -> tuple[str, ...]:
    """Revision identifiers from base to head, in application order."""
    script = ScriptDirectory.from_config(alembic_config())
    return tuple(reversed([revision.revision for revision in script.walk_revisions()]))


def head_revision() -> str:
    script = ScriptDirectory.from_config(alembic_config())
    head = script.get_current_head()
    if head is None:  # pragma: no cover - the repository always ships revisions
        raise MigrationError("no migration revisions are defined")
    return head


def current_revision(connection: Connection) -> str | None:
    """The revision recorded in the database, or ``None`` for a database without history."""
    context = MigrationContext.configure(
        connection,
        opts={"version_table": VERSION_TABLE, "version_table_schema": VERSION_TABLE_SCHEMA},
    )
    return context.get_current_revision()


def upgrade(connection: Connection, revision: str = "head") -> None:
    """Apply migrations up to ``revision`` on an open connection (the caller commits)."""
    command.upgrade(alembic_config(connection), revision)


def downgrade(connection: Connection, revision: str) -> None:
    """Development only: revisions without a reviewed downgrade script refuse to run."""
    command.downgrade(alembic_config(connection), revision)


__all__ = [
    "CONFIRM_VARIABLE",
    "CONNECTION_ATTRIBUTE",
    "LAST_SEALED_REVISION",
    "MIGRATIONS_ROOT",
    "SEALED_SQL_DIR",
    "SQL_DIR",
    "URL_VARIABLE",
    "VERSION_TABLE",
    "VERSION_TABLE_SCHEMA",
    "MigrationError",
    "alembic_config",
    "current_revision",
    "downgrade",
    "environment_database_config",
    "execute_script",
    "head_revision",
    "migration_sql",
    "script_revisions",
    "upgrade",
]
