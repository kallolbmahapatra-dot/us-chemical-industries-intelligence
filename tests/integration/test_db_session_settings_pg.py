"""The statement timeout reaches the server even when the startup ``options`` are dropped.

The Supabase session pooler accepts the ``options=-c statement_timeout=...`` startup parameter but
does not forward it, so the server kept its default (120000 ms) and the health check reported the
database as degraded. ``SqlAlchemyDatabase`` therefore also applies the timeout with ``SET`` on
every new connection. The harness engine connects without any startup options, which is exactly
the pooler's behaviour.
"""

from __future__ import annotations

from sqlalchemy import text

from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
from tests.integration import pg

_PLACEHOLDER_URL = "postgresql://cii_app:unused@db.invalid.example:5432/postgres"


def test_statement_timeout_is_applied_on_each_new_connection(pg_db: pg.PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    database = SqlAlchemyDatabase(
        DatabaseConfig(url=_PLACEHOLDER_URL, statement_timeout_ms=4321),
        engine_factory=lambda *_a, **_k: engine,
    )
    try:
        health = database.health_check()
        assert health.statement_timeout_ms == 4321
        assert health.statement_timeout_applied is True
        assert health.read_only_transaction is True
        # A repository transaction on a fresh pooled connection sees the same setting.
        engine.dispose()
        with database.transaction() as connection:
            value = connection.execute(text("SHOW statement_timeout")).scalar_one()
        assert value in ("4321ms", "4321")
    finally:
        database.dispose()
