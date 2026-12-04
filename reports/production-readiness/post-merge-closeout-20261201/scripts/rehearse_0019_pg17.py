"""Rehearse migration 0019 on a DISPOSABLE PostgreSQL 17 server built to production's 0018 state.

LOOPBACK ONLY. The script refuses any host other than 127.0.0.1/localhost/::1, creates its own database and roles,
and never reads a production credential. It needs the container superuser only to create roles and the database,
to seed synthetic rows, and to break the 0019 prerequisites on purpose (negative tests).

What it models: Supabase's ``postgres`` session role, which applied migration 0018 to production, is NOT a superuser;
it has BYPASSRLS and is a member of the four CII roles (production catalog, 2026-12-01). The rehearsal role
``supa_admin`` has the same attributes, and the payloads are sent as ONE query string (``psql -c``), as the Management
API does. The 0001-0018 schema is built by the repository's own migration runner as ``cii_migrator`` and compared,
object by object, with production's catalog fingerprint (``catalog_fingerprint.sql``, read-only).

Usage (from the repository root, project venv)::

    uv run --locked python reports/production-readiness/post-merge-closeout-20261201/scripts/rehearse_0019_pg17.py \
        --superuser-url postgresql://postgres@127.0.0.1:55417/postgres \
        --production-fingerprint <prod_fingerprint.json> --out <evidence.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import psycopg
from sqlalchemy import create_engine, text

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO))

from cii.platform.migrations import upgrade

DB = "cii_rehearsal_0019"
FUNCTION = "cii.visitor_retention_session_protected(uuid)"
FINGERPRINT_SQL = (HERE / "catalog_fingerprint.sql").read_text(encoding="utf-8")
APPLY = (HERE / "apply_0019_production.sql").read_text(encoding="utf-8")
ROLLBACK = (HERE / "rollback_0019_production.sql").read_text(encoding="utf-8")
GUARD_ERROR = "0019: cii.visitor_retention_session_protected must be owned by the owner of the tables it reads"
PROTECTED_TABLES = ("query_run", "evaluation_result", "model_usage_ledger")
CHECKSUM_SQL = (
    "SELECT count(*)::bigint, coalesce(md5(string_agg(h, '' ORDER BY h)), md5('')) "
    "FROM (SELECT md5(t::text) AS h FROM {table} t) s"
)
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
OLD = NOW - timedelta(days=5)
SHA = "a" * 64
# `psql -c` exits 1 when the server rejects the query (3 is only for scripts run with -f and ON_ERROR_STOP).
PSQL_SQL_ERROR = 1


class Rehearsal:
    def __init__(self, superuser_url: str) -> None:
        parts = urlsplit(superuser_url)
        if parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise SystemExit("refusing: the rehearsal server must be on a loopback address")
        self.host = parts.hostname
        self.port = parts.port or 5432
        self.superuser = parts.username or "postgres"
        self.steps: list[dict[str, Any]] = []

    # --- connections ----------------------------------------------------------------------------------------------
    def conninfo(self, role: str | None = None, db: str | None = None) -> str:
        return f"host={self.host} port={self.port} dbname={db or DB} user={role or self.superuser}"

    def su(self, sql: str, params: Any = None, *, db: str | None = None) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.conninfo(db=db), autocommit=True) as c:
            cur = c.execute(sql, params)
            return cur.fetchall() if cur.description else []

    def as_role(self, role: str, sql: str, params: Any = None) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.conninfo(role)) as c:
            cur = c.execute(sql, params)
            return cur.fetchall() if cur.description else []

    def payload(self, sql: str, role: str = "supa_admin") -> tuple[int, str]:
        """Send the whole payload as ONE query string, as the Management API does."""
        proc = subprocess.run(
            ["psql", "-X", "-q", "-h", self.host, "-p", str(self.port), "-U", role, "-d", DB,
             "-v", "ON_ERROR_STOP=1", "-c", sql],
            capture_output=True, text=True, timeout=120, check=False,
        )
        return proc.returncode, (proc.stdout + proc.stderr).strip()

    # --- recording ------------------------------------------------------------------------------------------------
    def check(self, name: str, expected: Any, observed: Any) -> bool:
        ok = expected == observed
        self.steps.append({"step": name, "expected": expected, "observed": observed, "pass": ok})
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  expected={expected!r} observed={observed!r}"),
              flush=True)
        return ok

    # --- state probes ---------------------------------------------------------------------------------------------
    def revision(self) -> str:
        return str(self.su("SELECT string_agg(version_num, ',') FROM cii_meta.alembic_version")[0][0])

    def function_present(self) -> bool:
        return bool(self.su(f"SELECT to_regprocedure('{FUNCTION}') IS NOT NULL")[0][0])

    def fingerprint(self) -> set[tuple[str, str, str]]:
        return {(k, key, d) for k, key, d in self.su(FINGERPRINT_SQL)}

    def data_checksums(self) -> dict[str, tuple[int, str]]:
        tables = self.su(
            "SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind IN ('r','p') AND n.nspname IN ('cii','cii_meta') ORDER BY 1"
        )
        out = {}
        for (table,) in tables:
            n, digest = self.su(CHECKSUM_SQL.format(table=table))[0]
            out[table] = (int(n), str(digest))
        return out

    def state(self) -> dict[str, Any]:
        return {"revision": self.revision(), "function_present": self.function_present()}


def setup(r: Rehearsal) -> None:
    r.su(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)", db="postgres")
    for role in ("cii_migrator", "cii_worker", "cii_app", "cii_eval"):
        if not r.su("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,), db="postgres"):
            r.su(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS", db="postgres")
    extra = {
        # Supabase's administrative `postgres` role: not a superuser, BYPASSRLS, member of the CII roles.
        "supa_admin": "LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB BYPASSRLS",
        # supabase_read_only_user: BYPASSRLS + pg_read_all_data (the read-only Management API endpoint).
        "ro_reader": "LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB BYPASSRLS",
        # Any other login role (PUBLIC only).
        "outsider": "LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS",
        # Target of the negative owner-guard test.
        "other_owner": "NOLOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS",
    }
    for role, attrs in extra.items():
        if not r.su("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,), db="postgres"):
            r.su(f"CREATE ROLE {role} {attrs}", db="postgres")
    r.su("GRANT cii_migrator, cii_worker, cii_app, cii_eval TO supa_admin", db="postgres")
    r.su("GRANT pg_read_all_data TO ro_reader", db="postgres")
    r.su(f"CREATE DATABASE {DB}", db="postgres")
    r.su(f"GRANT CREATE ON DATABASE {DB} TO cii_migrator", db="postgres")


def migrate_to_0018(r: Rehearsal) -> None:
    engine = create_engine(
        f"postgresql+psycopg://supa_admin@{r.host}:{r.port}/{DB}", hide_parameters=True
    )
    try:
        with engine.begin() as connection:
            connection.execute(text("SET ROLE cii_migrator"))
            upgrade(connection, "0018")
    finally:
        engine.dispose()


def seed(r: Rehearsal) -> dict[str, uuid.UUID]:
    """Synthetic rows only (no production data): one session per protection case."""
    ids = {name: uuid.uuid4() for name in (
        "ui_only", "empty", "eval_linked", "cli_linked", "result_linked", "ledger_linked",
        "r_ui", "r_eval", "r_cli_ui", "r_cli", "r_result", "r_ledger", "issuer", "manifest", "eval_run")}
    with psycopg.connect(r.conninfo(), autocommit=False) as c:
        c.execute("INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
                  "VALUES (%s, '0000000001', 'Rehearsal Issuer', %s, %s)", (ids["issuer"], NOW, NOW))
        c.execute("INSERT INTO cii.evaluation_case (case_id, dataset_version, category, query_text, expected_behavior, "
                  "gold_status, required_evidence, errata_version, effective_required_evidence, "
                  "expected_policy_outcome, scoring_profile, is_dev_subset, dataset_sha256) VALUES ('CII-US-001', "
                  "'1.0.0', 'company_facts', 'q', 'answer', 'pending', '{}'::jsonb, '1.0.2', '{}'::jsonb, 'answer', "
                  "'narrative', true, %s)", (SHA,))
        c.execute("INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, selection_rules) "
                  "VALUES (%s, 'rehearsal', '1', 'draft', '{}'::jsonb)", (ids["manifest"],))
        c.execute("INSERT INTO cii.evaluation_run (eval_run_id, name, protocol, dataset_version, errata_version, "
                  "binding_version, gold_version, corpus_manifest_id, case_selection, git_commit, config_hash, status, "
                  "case_ids) VALUES (%s, 'rehearsal', 'agent', '1.0.0', '1.0.2', 'b1', 'g1', %s, 'dev', %s, %s, "
                  "'running', ARRAY['CII-US-001'])", (ids["eval_run"], ids["manifest"], "c" * 40, SHA))
        for name in ("ui_only", "empty", "eval_linked", "cli_linked", "result_linked", "ledger_linked"):
            c.execute("INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
                      "VALUES (%s, %s, %s, %s)", (ids[name], f"anon:{ids[name]}", OLD, OLD))

        def run(run_id: uuid.UUID, session: uuid.UUID, origin: str = "ui", eval_run: uuid.UUID | None = None) -> None:
            c.execute("INSERT INTO cii.query_run (query_run_id, session_id, origin, eval_run_id, query_sha256, "
                      "graph_version, status, created_at) VALUES (%s, %s, %s, %s, %s, 'rehearsal', 'completed', %s)",
                      (run_id, session, origin, eval_run, SHA, OLD))

        run(ids["r_ui"], ids["ui_only"])
        c.execute("INSERT INTO cii.query_step (query_run_id, step_no, node, status, started_at, duration_ms, "
                  "input_digest) VALUES (%s, 1, 'ingress', 'succeeded', %s, 1, %s)", (ids["r_ui"], OLD, SHA))
        c.execute("INSERT INTO cii.answer_evidence (query_run_id, evidence_label, evidence_kind, issuer_id) "
                  "VALUES (%s, 'E1', 'catalogue', %s)", (ids["r_ui"], ids["issuer"]))
        run(ids["r_eval"], ids["eval_linked"], eval_run=ids["eval_run"])
        run(ids["r_cli_ui"], ids["cli_linked"])
        run(ids["r_cli"], ids["cli_linked"], origin="cli")
        run(ids["r_result"], ids["result_linked"])
        c.execute("INSERT INTO cii.evaluation_result (eval_run_id, case_id, query_run_id) VALUES (%s, 'CII-US-001', %s)",
                  (ids["eval_run"], ids["r_result"]))
        run(ids["r_ledger"], ids["ledger_linked"])
        c.execute("INSERT INTO cii.model_usage_ledger (occurred_at, endpoint, model_id, purpose, status, query_run_id) "
                  "VALUES (%s, 'chat', 'rehearsal-model', 'synthesis', 'ok', %s)", (OLD, ids["r_ledger"]))
        c.commit()
    return ids


def diff(a: set[tuple[str, str, str]], b: set[tuple[str, str, str]]) -> dict[str, list[list[str]]]:
    return {"only_in_first": sorted(map(list, a - b)), "only_in_second": sorted(map(list, b - a))}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--superuser-url", required=True)
    p.add_argument("--production-fingerprint", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--keep", action="store_true", help="keep the disposable database afterwards")
    args = p.parse_args(argv)
    r = Rehearsal(args.superuser_url)
    started = time.time()
    meta = {
        "server_version": r.su("SHOW server_version", db="postgres")[0][0],
        "version": r.su("SELECT version()", db="postgres")[0][0],
        "apply_payload_sha256": hashlib.sha256(APPLY.encode()).hexdigest(),
        "rollback_payload_sha256": hashlib.sha256(ROLLBACK.encode()).hexdigest(),
        "fingerprint_sql_sha256": hashlib.sha256(FINGERPRINT_SQL.encode()).hexdigest(),
        "repo_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True,
                                      text=True, check=True).stdout.strip(),
        "started_utc": datetime.now(UTC).isoformat(),
    }

    # 1-2. Build the 0018 state with the repository's own runner, as cii_migrator from a non-superuser admin.
    setup(r)
    migrate_to_0018(r)
    r.check("starting revision is 0018", {"revision": "0018", "function_present": False}, r.state())

    # 3. Equivalence with production's catalog (read-only fingerprint of 2026-12-01).
    prod = {(o["kind"], o["key"], o["detail"]) for o in json.loads(args.production_fingerprint.read_text())}
    pre = r.fingerprint()
    equivalence = diff(prod, pre)
    r.check("migration-built 0018 catalog equals production's catalog (all objects)", {"only_in_first": [],
            "only_in_second": []}, equivalence)

    # Prerequisites as the production preflight will read them.
    owners = r.su("SELECT c.relname, pg_get_userbyid(c.relowner), c.relforcerowsecurity FROM pg_class c "
                  "WHERE c.oid IN ('cii.query_run'::regclass, 'cii.evaluation_result'::regclass, "
                  "'cii.model_usage_ledger'::regclass) ORDER BY 1")
    r.check("prerequisite tables owned by cii_migrator, FORCE RLS off",
            [[t, "cii_migrator", False] for t in sorted(PROTECTED_TABLES)], [list(x) for x in owners])
    r.check("execution role can SET ROLE cii_migrator", True,
            r.as_role("supa_admin", "SELECT pg_has_role(current_user, 'cii_migrator', 'SET')")[0][0])
    r.check("execution role is not a superuser and bypasses RLS (models Supabase postgres)", [False, True],
            list(r.su("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'supa_admin'")[0]))

    ids = seed(r)
    pre = r.fingerprint()
    data_pre = r.data_checksums()

    # 4. Negative: the payload without SET LOCAL ROLE (function owned by the session role) must be refused.
    no_role = APPLY.replace("SET LOCAL ROLE cii_migrator;\n", "", 1)
    rc, out = r.payload(no_role)
    r.check("without SET ROLE cii_migrator the owner guard refuses", [PSQL_SQL_ERROR, True], [rc, GUARD_ERROR in out])
    r.check("refused apply left revision 0018 and no function", {"revision": "0018", "function_present": False},
            r.state())

    # 5. Negative owner guard and FORCE RLS guard, one protected table at a time.
    for table in PROTECTED_TABLES:
        r.su(f"ALTER TABLE cii.{table} OWNER TO other_owner")
        rc, out = r.payload(APPLY)
        r.check(f"owner guard refuses when cii.{table} has another owner", [PSQL_SQL_ERROR, True], [rc, GUARD_ERROR in out])
        r.check(f"state unchanged after owner-guard refusal ({table})",
                {"revision": "0018", "function_present": False}, r.state())
        r.su(f"ALTER TABLE cii.{table} OWNER TO cii_migrator")
        r.su(f"ALTER TABLE cii.{table} FORCE ROW LEVEL SECURITY")
        rc, out = r.payload(APPLY)
        r.check(f"FORCE RLS guard refuses when cii.{table} forces RLS", [PSQL_SQL_ERROR, True], [rc, GUARD_ERROR in out])
        r.check(f"state unchanged after FORCE-RLS refusal ({table})",
                {"revision": "0018", "function_present": False}, r.state())
        r.su(f"ALTER TABLE cii.{table} NO FORCE ROW LEVEL SECURITY")
    r.check("catalog restored exactly after the negative tests", {"only_in_first": [], "only_in_second": []},
            diff(pre, r.fingerprint()))

    # 6. Apply the exact production payload.
    rc, out = r.payload(APPLY)
    r.check("production payload applies (exit 0, no output)", [0, ""], [rc, out])
    r.check("revision 0019 and function present", {"revision": "0019", "function_present": True}, r.state())
    props = r.su(f"SELECT pg_get_userbyid(proowner), prosecdef, provolatile::text, proconfig, proacl::text, "
                 f"pg_get_function_result(oid) FROM pg_proc WHERE oid = '{FUNCTION}'::regprocedure")[0]
    r.check("function owner, SECURITY DEFINER, STABLE, search_path, ACL, result type",
            ["cii_migrator", True, "s", ["search_path=pg_catalog, pg_temp"],
             "{cii_migrator=X/cii_migrator,cii_worker=X/cii_migrator}", "boolean"], list(props))
    privileges = {role: r.su(f"SELECT has_function_privilege(%s, '{FUNCTION}', 'EXECUTE')", (role,))[0][0]
                  for role in ("public", "cii_worker", "cii_migrator", "cii_app", "cii_eval", "ro_reader",
                               "outsider", "supa_admin")}
    r.check("EXECUTE privilege by role (supa_admin inherits cii_worker, as Supabase postgres does)",
            {"public": False, "cii_worker": True, "cii_migrator": True, "cii_app": False, "cii_eval": False,
             "ro_reader": False, "outsider": False, "supa_admin": True}, privileges)
    post = r.fingerprint()
    added = diff(pre, post)
    r.check("catalog change is exactly the one function (nothing else added, changed or removed)",
            [[], [["function", FUNCTION]]], [added["only_in_first"], [x[:2] for x in added["only_in_second"]]])
    data_post = r.data_checksums()
    r.check("data change is exactly the Alembic version row",
            ["cii_meta.alembic_version"], sorted(t for t in data_pre if data_pre[t] != data_post[t]))

    # 7. Worker execution: the function sees what RLS hides from the worker.
    expected = {"ui_only": False, "empty": False, "eval_linked": True, "cli_linked": True,
                "result_linked": True, "ledger_linked": True}
    observed = {name: r.as_role("cii_worker", "SELECT cii.visitor_retention_session_protected(%s)", (ids[name],))[0][0]
                for name in expected}
    r.check("cii_worker gets the correct answer for every protection case", expected, observed)
    r.check("unknown session id is not protected", False,
            r.as_role("cii_worker", "SELECT cii.visitor_retention_session_protected(%s)", (uuid.uuid4(),))[0][0])
    r.check("RLS hides the evaluation-linked run from cii_worker (why the function exists)", 0,
            r.as_role("cii_worker", "SELECT count(*) FROM cii.query_run WHERE query_run_id = %s",
                      (ids["r_eval"],))[0][0])
    try:
        r.as_role("cii_worker", "SELECT count(*) FROM cii.evaluation_result")
        worker_eval = "allowed"
    except psycopg.errors.InsufficientPrivilege:
        worker_eval = "permission denied"
    r.check("cii_worker cannot read cii.evaluation_result directly", "permission denied", worker_eval)

    # 8. Denied execution for every other role.
    def call_outcome(role: str) -> str:
        try:
            r.as_role(role, "SELECT cii.visitor_retention_session_protected(%s)", (ids["eval_linked"],))
            return "allowed"
        except psycopg.errors.InsufficientPrivilege as exc:
            message = str(exc).splitlines()[0]
            if "permission denied for function" in message:
                return "permission denied for function"
            if "permission denied for schema" in message:
                return "permission denied for schema"
            return message

    for role in ("cii_app", "cii_eval", "ro_reader"):
        r.check(f"{role} is refused EXECUTE (function ACL)", "permission denied for function", call_outcome(role))
    # A role with no CII grant cannot even resolve the schema (production: anon/authenticated have no USAGE on cii).
    r.check("outsider (PUBLIC only) is refused at the schema", "permission denied for schema", call_outcome("outsider"))
    # Defence in depth: with schema USAGE granted, REVOKE ... FROM PUBLIC alone still refuses the call.
    r.su("GRANT USAGE ON SCHEMA cii TO outsider")
    r.check("outsider with schema USAGE is still refused (REVOKE FROM PUBLIC holds by itself)",
            "permission denied for function", call_outcome("outsider"))
    r.su("REVOKE USAGE ON SCHEMA cii FROM outsider")
    r.check("catalog unchanged after the temporary USAGE grant", {"only_in_first": [], "only_in_second": []},
            diff(post, r.fingerprint()))

    # 9. Re-run and half-state guards.
    rc, out = r.payload(APPLY)
    r.check("re-running the payload at 0019 is refused", [PSQL_SQL_ERROR, True], [rc, "not at revision 0018" in out])
    r.su("UPDATE cii_meta.alembic_version SET version_num = '0018'")
    rc, out = r.payload(APPLY)
    r.check("payload refuses when the function already exists at 0018", [PSQL_SQL_ERROR, True], [rc, "already exists" in out])
    r.su("UPDATE cii_meta.alembic_version SET version_num = '0019'")
    r.check("catalog unchanged by refused re-runs", {"only_in_first": [], "only_in_second": []},
            diff(post, r.fingerprint()))

    # 10. Contingency rollback (function-only), then re-apply.
    rc, out = r.payload(ROLLBACK)
    r.check("rollback payload applies (exit 0)", [0, ""], [rc, out])
    r.check("after rollback: revision 0018, no function", {"revision": "0018", "function_present": False}, r.state())
    r.check("after rollback the catalog equals the pre-0019 catalog exactly",
            {"only_in_first": [], "only_in_second": []}, diff(pre, r.fingerprint()))
    r.check("after rollback all table data equals the pre-0019 data", True, r.data_checksums() == data_pre)
    rc, out = r.payload(ROLLBACK)
    r.check("re-running the rollback at 0018 is refused", [PSQL_SQL_ERROR, True], [rc, "not at revision 0019" in out])
    rc, out = r.payload(APPLY)
    r.check("re-apply after rollback succeeds", [0, ""], [rc, out])
    r.check("after re-apply the catalog equals the first post-0019 catalog exactly",
            {"only_in_first": [], "only_in_second": []}, diff(post, r.fingerprint()))
    r.check("after re-apply worker answers are unchanged", expected,
            {name: r.as_role("cii_worker", "SELECT cii.visitor_retention_session_protected(%s)", (ids[name],))[0][0]
             for name in expected})

    passed = all(s["pass"] for s in r.steps)
    evidence = {
        "rehearsal": "migration 0019 on disposable PostgreSQL (never production)",
        "meta": meta,
        "production_fingerprint_objects": len(prod),
        "rehearsal_fingerprint_objects_pre_0019": len(pre),
        "steps": r.steps,
        "passed": passed,
        "checks": len(r.steps),
        "failed": [s["step"] for s in r.steps if not s["pass"]],
        "seconds": round(time.time() - started, 1),
        "database_kept": args.keep,
    }
    args.out.write_text(json.dumps(evidence, indent=1, default=str) + "\n", encoding="utf-8")
    if not args.keep:
        r.su(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)", db="postgres")
    print(json.dumps({"passed": passed, "checks": len(r.steps), "failed": evidence["failed"]}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
