"""Alembic environment for the CII schema (E §3, §6).

Two ways to run:

* Programmatic (tests, tooling): ``cii.platform.migrations.upgrade(connection)`` passes an open
  SQLAlchemy connection; this module only configures Alembic on it.
* Command line (``alembic upgrade head``, an operator action): the connection is built from
  ``CII_MIGRATION_DATABASE_URL`` with the same validation and TLS rules as the application
  (``sslmode=verify-full``), and it runs only when ``CII_MIGRATION_CONFIRM_DATABASE`` equals the
  database name in that URL. The second variable exists so that a migration can never reach a
  live database by accident: applying migrations to a live database needs separate owner
  authorization (ADR-0017). The URL is never printed.

The bookkeeping table is ``cii_meta.alembic_version`` (see ``cii.platform.migrations``).
Offline SQL generation is not supported: the revisions execute reviewed SQL files as they are.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from cii.config import ConfigurationError
from cii.platform.migrations import (
    CONNECTION_ATTRIBUTE,
    VERSION_TABLE,
    VERSION_TABLE_SCHEMA,
    environment_database_config,
)


def _run(connection: Connection) -> None:
    # Checked first instead of CREATE SCHEMA IF NOT EXISTS: that statement needs the CREATE
    # privilege on the database even when the schema already exists.
    exists = connection.execute(
        text("SELECT 1 FROM pg_namespace WHERE nspname = :name"), {"name": VERSION_TABLE_SCHEMA}
    ).first()
    if exists is None:
        connection.execute(text(f"CREATE SCHEMA {VERSION_TABLE_SCHEMA}"))
    context.configure(
        connection=connection,
        target_metadata=None,
        version_table=VERSION_TABLE,
        version_table_schema=VERSION_TABLE_SCHEMA,
        transactional_ddl=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    provided = context.config.attributes.get(CONNECTION_ATTRIBUTE)
    if provided is not None:
        _run(provided)
        return
    config = environment_database_config()
    engine = create_engine(
        config.sqlalchemy_url(), connect_args=config.connect_args(), hide_parameters=True
    )
    try:
        with engine.connect() as connection:
            _run(connection)
            connection.commit()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise ConfigurationError(
        "Offline SQL generation is not supported: the reviewed SQL files in db/migrations/sql "
        "are the migration source"
    )
run_migrations_online()
