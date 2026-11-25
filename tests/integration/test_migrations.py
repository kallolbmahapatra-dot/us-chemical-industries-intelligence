"""The migrations apply to a real PostgreSQL and produce the specified schema (E §3, §6)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from cii.platform.migrations import (
    LAST_SEALED_REVISION,
    VERSION_TABLE,
    VERSION_TABLE_SCHEMA,
    current_revision,
    downgrade,
    head_revision,
    upgrade,
)
from tests.integration.pg import PgDatabase

# E §2 table inventory (43 tables) plus the additive tables of migration 0015.
SEALED_TABLE_COUNT = 43
ADDITIVE_TABLES = {"dense_unit_plan", "dense_unit"}
SEALED_VIEWS = {
    "v_catalogue",
    "v_corpus_counts",
    "v_corpus_retrieval_readiness",
    "v_filing_lineage",
    "v_issuer_availability_current",
    "v_model_usage_daily",
    "v_review_queue",
}


def _tables(database: PgDatabase) -> set[str]:
    engine = database.engine()
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'cii'")
            )
            return {row[0] for row in rows}
    finally:
        engine.dispose()


def test_head_creates_every_specified_table_and_view(pg_db: PgDatabase) -> None:
    tables = _tables(pg_db)
    assert ADDITIVE_TABLES <= tables
    assert len(tables - ADDITIVE_TABLES) == SEALED_TABLE_COUNT
    engine = pg_db.engine()
    try:
        with engine.connect() as connection:
            views = {
                row[0]
                for row in connection.execute(
                    text("SELECT viewname FROM pg_views WHERE schemaname = 'cii'")
                )
            }
            assert views == SEALED_VIEWS
            assert current_revision(connection) == head_revision()
    finally:
        engine.dispose()


def test_migration_history_is_not_in_the_application_schema(pg_db: PgDatabase) -> None:
    assert VERSION_TABLE not in _tables(pg_db)
    engine = pg_db.engine("cii_worker")
    try:
        with engine.connect() as connection, pytest.raises(ProgrammingError) as excinfo:
            connection.execute(
                text(f"UPDATE {VERSION_TABLE_SCHEMA}.{VERSION_TABLE} SET version_num = 'x'")
            )
        assert "permission denied" in str(excinfo.value).lower()
    finally:
        engine.dispose()


def test_every_table_has_row_level_security_enabled(pg_db: PgDatabase) -> None:
    engine = pg_db.engine()
    try:
        with engine.connect() as connection:
            unprotected = [
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "WHERE n.nspname = 'cii' AND c.relkind = 'r' AND NOT c.relrowsecurity"
                    )
                )
            ]
    finally:
        engine.dispose()
    # evaluation_audit_log is written by SECURITY DEFINER triggers only and is protected by
    # privileges and its own guard trigger instead of RLS (E §3.14).
    assert unprotected in ([], ["evaluation_audit_log"])


def test_upgrade_is_idempotent_and_stepwise_from_an_empty_database(pg_empty: PgDatabase) -> None:
    engine = pg_empty.engine()
    try:
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection, LAST_SEALED_REVISION)
        with engine.connect() as connection:
            assert current_revision(connection) == LAST_SEALED_REVISION
        assert not (ADDITIVE_TABLES & _tables(pg_empty))
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection)
            upgrade(connection)  # a second run at head is a no-op
        with engine.connect() as connection:
            assert current_revision(connection) == head_revision()
    finally:
        engine.dispose()
    assert ADDITIVE_TABLES <= _tables(pg_empty)


def test_reference_data_migration_is_forward_only(pg_db: PgDatabase) -> None:
    engine = pg_db.engine()
    try:
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            with pytest.raises(NotImplementedError):
                downgrade(connection, "0015")
    finally:
        engine.dispose()


def test_the_runtime_additions_downgrade_to_the_sealed_schema(pg_empty: PgDatabase) -> None:
    engine = pg_empty.engine()
    try:
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection, "0015")
        assert ADDITIVE_TABLES <= _tables(pg_empty)
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            downgrade(connection, LAST_SEALED_REVISION)
        with engine.connect() as connection:
            assert current_revision(connection) == LAST_SEALED_REVISION
            added_columns = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'cii' AND ("
                    "(table_name = 'chat_session' AND column_name IN "
                    "('advisory_version', 'advisory_accepted_at', 'expires_at')) OR "
                    "(table_name = 'index_manifest' AND column_name = 'dense_config'))"
                )
            ).scalar_one()
        assert added_columns == 0
    finally:
        engine.dispose()
    tables = _tables(pg_empty)
    assert not (ADDITIVE_TABLES & tables)
    assert len(tables) == SEALED_TABLE_COUNT


def test_application_roles_get_only_the_specified_privileges_on_new_tables(
    pg_db: PgDatabase,
) -> None:
    engine = pg_db.engine()
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT grantee, table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) "
                    "FROM information_schema.role_table_grants "
                    "WHERE table_schema = 'cii' AND table_name IN ('dense_unit', 'dense_unit_plan') "
                    "AND grantee IN ('cii_app', 'cii_worker', 'cii_eval', 'PUBLIC') "
                    "GROUP BY grantee, table_name"
                )
            )
            grants = {(row[0], row[1]): row[2] for row in rows}
    finally:
        engine.dispose()
    for table in ("dense_unit", "dense_unit_plan"):
        assert grants[("cii_app", table)] == "SELECT"
        assert grants[("cii_eval", table)] == "SELECT"
        assert grants[("cii_worker", table)] == "DELETE,INSERT,SELECT,UPDATE"
        assert ("PUBLIC", table) not in grants


def test_the_ui_role_cannot_write_pipeline_tables(pg_db: PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    try:
        with engine.connect() as connection, pytest.raises(ProgrammingError) as excinfo:
            connection.execute(text("DELETE FROM cii.issuer"))
        assert "permission denied" in str(excinfo.value).lower()
    finally:
        engine.dispose()


def test_us_location_reference_rows_are_seeded(pg_db: PgDatabase) -> None:
    engine = pg_db.engine("cii_app")
    try:
        with engine.connect() as connection:
            states, territories = connection.execute(
                text(
                    "SELECT count(*) FILTER (WHERE is_us_state_or_dc), "
                    "count(*) FILTER (WHERE is_us_territory) FROM cii.ref_edgar_location_code"
                )
            ).one()
            delaware = connection.execute(
                text(
                    "SELECT name, iso_country, is_us_state_or_dc FROM cii.ref_edgar_location_code "
                    "WHERE code = 'DE'"
                )
            ).one()
    finally:
        engine.dispose()
    assert (states, territories) == (51, 5)
    assert tuple(delaware) == ("Delaware", "US", True)
