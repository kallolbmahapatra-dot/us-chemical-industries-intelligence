"""Ad-hoc local rehearsal of migration 0019 on a DISPOSABLE PostgreSQL (loopback only).

Never points at a hosted database: the URL is hard-coded to 127.0.0.1:54329.
Run from the repository root:  PYTHONPATH=. uv run python <this file>
"""

from __future__ import annotations

import json

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from cii.platform.migrations import current_revision, execute_script, migration_sql, upgrade
from tests.integration.pg import drop, empty_database

SUPER = make_url("postgresql+psycopg://postgres@127.0.0.1:54329/postgres")
assert SUPER.host == "127.0.0.1"
FN = "cii.visitor_retention_session_protected(uuid)"
UP = migration_sql("0019_visitor_retention_protection.sql")
DOWN = migration_sql("0019_visitor_retention_protection.down.sql")
results: dict[str, object] = {}

db = empty_database(SUPER)
url = SUPER.set(database=db.name)
engine = create_engine(url, poolclass=NullPool)
try:
    with engine.begin() as c:
        c.execute(text("SET ROLE cii_migrator"))
        upgrade(c, "0018")
    with engine.connect() as c:
        results["start_revision"] = current_revision(c)

    def attempt(label: str, prepare: list[str]) -> None:
        """Run 0019 as cii_migrator after `prepare` (as superuser), always rolled back."""
        with engine.connect() as c:
            tx = c.begin()
            try:
                for stmt in prepare:
                    c.execute(text(stmt))
                c.execute(text("SET LOCAL ROLE cii_migrator"))
                execute_script(c, UP)
                results[label] = "APPLIED (guard did not refuse)"
            except Exception as exc:  # noqa: BLE001 - we want the message
                msg = str(getattr(exc, "orig", exc)).splitlines()[0]
                results[label] = f"REFUSED: {msg}"
            finally:
                tx.rollback()

    attempt("guard_force_rls_query_run", ["ALTER TABLE cii.query_run FORCE ROW LEVEL SECURITY"])
    attempt("guard_force_rls_evaluation_result",
            ["ALTER TABLE cii.evaluation_result FORCE ROW LEVEL SECURITY"])
    attempt("guard_owner_mismatch_ledger",
            ["DROP ROLE IF EXISTS rehearsal_other", "CREATE ROLE rehearsal_other NOLOGIN",
             "ALTER TABLE cii.model_usage_ledger OWNER TO rehearsal_other"])
    with engine.begin() as c:
        c.execute(text("DROP ROLE IF EXISTS rehearsal_other"))

    # Production-style payload (mirrors docs/verification/capstone_20261130/migration_0018/apply_0018_production.sql)
    payload = (
        "DO $guard$ BEGIN IF (SELECT count(*) FROM cii_meta.alembic_version) <> 1 OR "
        "(SELECT version_num FROM cii_meta.alembic_version) <> '0018' THEN "
        "RAISE EXCEPTION 'migration 0019 refused: database is not at revision 0018'; END IF; "
        "IF to_regprocedure('" + FN + "') IS NOT NULL THEN "
        "RAISE EXCEPTION 'migration 0019 refused: function already exists'; END IF; END $guard$;\n"
        "SET LOCAL ROLE cii_migrator;\n" + UP +
        "\nUPDATE cii_meta.alembic_version SET version_num = '0019' WHERE version_num = '0018';\n"
    )
    with engine.begin() as c:
        execute_script(c, payload)
    with engine.connect() as c:
        results["payload_revision_after"] = current_revision(c)
        row = c.execute(text(
            "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, p.proacl::text, "
            "array_to_string(p.proconfig, ',') FROM pg_proc p WHERE p.oid = to_regprocedure(:fn)"),
            {"fn": FN}).one()
        results["function"] = {"owner": row[0], "security_definer": row[1], "volatile": row[2],
                               "acl": row[3], "config": row[4]}
        results["execute_privilege"] = {
            r: c.execute(text("SELECT has_function_privilege(:r, :fn, 'EXECUTE')"),
                         {"r": r, "fn": FN}).scalar_one()
            for r in ("cii_worker", "cii_app", "cii_eval", "cii_migrator")
        }
        results["public_execute"] = c.execute(text(
            "SELECT EXISTS (SELECT 1 FROM pg_proc p, aclexplode(p.proacl) a "
            "WHERE p.oid = to_regprocedure(:fn) AND a.grantee = 0)"), {"fn": FN}).scalar_one()
        results["table_owners"] = dict(c.execute(text(
            "SELECT relname, pg_get_userbyid(relowner) || CASE WHEN relforcerowsecurity "
            "THEN ' FORCE' ELSE '' END FROM pg_class WHERE oid IN ('cii.query_run'::regclass, "
            "'cii.evaluation_result'::regclass, 'cii.model_usage_ledger'::regclass, "
            "'cii.chat_session'::regclass) ORDER BY 1")).all())
        results["dependents_on_function"] = c.execute(text(
            "SELECT count(*) FROM pg_depend WHERE refobjid = to_regprocedure(:fn) "
            "AND deptype = 'n'"), {"fn": FN}).scalar_one()

    # Second application of the same payload must be refused by its guard.
    try:
        with engine.begin() as c:
            execute_script(c, payload)
        results["payload_reapply"] = "APPLIED TWICE (unexpected)"
    except Exception as exc:  # noqa: BLE001
        results["payload_reapply"] = "REFUSED: " + str(getattr(exc, "orig", exc)).splitlines()[0]

    # Rollback rehearsal: down script + version row, as one guarded transaction.
    rollback = (
        "DO $g$ BEGIN IF (SELECT version_num FROM cii_meta.alembic_version) <> '0019' THEN "
        "RAISE EXCEPTION 'rollback refused: not at 0019'; END IF; END $g$;\n"
        "SET LOCAL ROLE cii_migrator;\n" + DOWN +
        "\nUPDATE cii_meta.alembic_version SET version_num = '0018' WHERE version_num = '0019';\n"
    )
    with engine.begin() as c:
        execute_script(c, rollback)
    with engine.connect() as c:
        results["rollback_revision_after"] = current_revision(c)
        results["rollback_function_exists"] = c.execute(
            text("SELECT to_regprocedure(:fn) IS NOT NULL"), {"fn": FN}).scalar_one()
finally:
    engine.dispose()
    drop(SUPER, db.name)

print(json.dumps(results, indent=2, default=str))
