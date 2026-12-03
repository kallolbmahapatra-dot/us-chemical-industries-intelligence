"""Read-only before/after evidence for the availability-only SEC refresh (``cii.cli.availability_refresh``).

Two steps, run by the operator around the refresh::

    # 1. before the refresh
    python tools/availability_refresh_evidence.py snapshot --out pre.json --database-url-env CII_WORKER_DATABASE_URL
    # ... run the refresh (docs/runbooks/AVAILABILITY_ONLY_REFRESH.md) ...
    # 2. after it
    python tools/availability_refresh_evidence.py snapshot --out post.json --database-url-env CII_WORKER_DATABASE_URL
    python tools/availability_refresh_evidence.py compare pre.json post.json \
        --refresh-summary refresh_summary.json --out-json verdict.json --out-md verdict.md

``snapshot`` runs only ``SELECT`` statements, inside a ``READ ONLY`` transaction when it connects to the
database directly (``--database-url-env``, the *name* of an environment variable holding the URL; the URL is
never printed). ``--supabase-project REF`` uses the Supabase Management API's read-only query endpoint
instead, with a personal access token from ``SUPABASE_ACCESS_TOKEN``. A snapshot holds counts, maxima,
digests and public SEC identifiers (CIK, company name); no secret, no visitor text.

``compare`` classifies every table of schema ``cii``:

* **declared** -- the refresh's declared write set (``WRITE_SET`` of the command); changes are reported;
* **ambient** -- written by visitors using the live application during the window (research runs);
  changes are reported, never a failure;
* **must not change** -- everything else, notably ``financial_fact``, ``ingestion_job``, the ingestion
  tables, ``index_manifest`` / ``chunk_index_entry`` and ``worker_heartbeat``. Any change is an
  **unexpected write** and the safety verdict is FAIL.

It also checks the schema version, the ``financial_fact`` value digest and ``last_seen_at`` maximum (the
projection would touch both), the index manifest rows, and whether each eligible issuer gained a newer
successful availability check (refresh verdict COMPLETE / PARTIAL / NONE). Exit code: 0 when safety PASSES
and the refresh is COMPLETE, 3 when safety PASSES and the refresh is PARTIAL or NONE, 1 when safety FAILS.

Qdrant is not reachable from SQL. The command never constructs a vector store (tests
``tests/integration_app/test_availability_only_refresh.py``); the database-side evidence is that
``index_manifest`` (including ``point_count``) and ``chunk_index_entry`` are unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA = "cii"
STALE_AFTER = timedelta(hours=48)
SNAPSHOT_VERSION = 1

DECLARED = frozenset(
    {
        "sec_request_log",
        "source_artifact",
        "storage_location",
        "issuer",
        "issuer_alias",
        "issuer_ticker_observation",
        "issuer_sic_observation",
        "filing",
        "filing_issuer",
        "filing_header_filer",
        "issuer_eligibility_decision",
        "ingestion_event",
        "availability_run",
    }
)
AMBIENT = frozenset(
    {
        "chat_session",
        "query_run",
        "query_step",
        "answer_evidence",
        "model_usage_ledger",
        "calculation_input",
        "calculation_result",
    }
)
# Must-not-change tables whose maximum timestamp is also compared (a row can be touched without a count change).
WATCHED_MAXIMA: Mapping[str, str] = {
    "financial_fact": "last_seen_at",
    "ingestion_job": "created_at",
    "document_chunk": "created_at",
    "worker_heartbeat": "last_beat_at",
    "issuer_relationship": "recorded_at",
    "discovery_run": "started_at",
    "late_filing_notice": "assessed_at",
}
REPORTED_MAXIMA: Mapping[str, str] = {
    "availability_run": "created_at",
    "sec_request_log": "requested_at",
    "source_artifact": "created_at",
    "ingestion_event": "occurred_at",
    "issuer_eligibility_decision": "decided_at",
    "query_run": "created_at",
}

Query = Callable[[str], list[dict[str, Any]]]


# --- connections ---------------------------------------------------------------------------------


def database_query(env_name: str) -> Query:
    """Direct connection with the application's own adapter (``sslmode=verify-full``; CA from
    ``CII_DATABASE_SSL_ROOT_CERT``, a file path or ``system``). Every statement runs in a READ ONLY transaction."""
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise SystemExit(f"environment variable {env_name} is not set")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from sqlalchemy import text

    from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase

    database = SqlAlchemyDatabase(
        DatabaseConfig(
            url=raw,
            ssl_root_cert=os.environ.get("CII_DATABASE_SSL_ROOT_CERT", "").strip() or "system",
            statement_timeout_ms=120000,
        )
    )

    def run(sql: str) -> list[dict[str, Any]]:
        with database.transaction() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            return [dict(row) for row in connection.execute(text(sql)).mappings().all()]

    return run


def supabase_query(project_ref: str) -> Query:
    token = os.environ.get("SUPABASE_ACCESS_TOKEN", "").strip() or "injected-by-proxy"
    endpoint = f"https://api.supabase.com/v1/projects/{project_ref}/database/query/read-only"

    def run(sql: str) -> list[dict[str, Any]]:
        request = urllib.request.Request(
            endpoint,
            data=json.dumps({"query": sql}).encode(),
            method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.loads(response.read())
        if not isinstance(result, list):
            raise TypeError("unexpected response from the read-only query endpoint")
        return result

    return run


# --- snapshot ------------------------------------------------------------------------------------


def _one(query: Query, sql: str) -> dict[str, Any]:
    rows = query(sql)
    return rows[0] if rows else {}


def snapshot(query: Query) -> dict[str, Any]:
    tables = [
        row["table_name"]
        for row in query(
            "SELECT table_name FROM information_schema.tables "
            f"WHERE table_schema = '{SCHEMA}' AND table_type = 'BASE TABLE' ORDER BY table_name"
        )
    ]
    counts_sql = " UNION ALL ".join(
        f"SELECT '{name}' AS table_name, count(*)::bigint AS n FROM {SCHEMA}.{name}" for name in tables
    )
    counts = {row["table_name"]: int(row["n"]) for row in query(counts_sql)}
    maxima: dict[str, str | None] = {}
    for table, column in {**WATCHED_MAXIMA, **REPORTED_MAXIMA}.items():
        if table in counts:
            value = _one(query, f"SELECT max({column})::text AS m FROM {SCHEMA}.{table}").get("m")
            maxima[f"{table}.{column}"] = value
    snap: dict[str, Any] = {
        "snapshot_version": SNAPSHOT_VERSION,
        "captured_at": _one(query, "SELECT (now() AT TIME ZONE 'utc')::text AS t")["t"],
        "schema_version": [r["version_num"] for r in query("SELECT version_num FROM cii_meta.alembic_version")],
        "table_counts": counts,
        "maxima": maxima,
        "financial_fact": _one(
            query,
            "SELECT count(*)::bigint AS n, max(last_seen_at)::text AS max_last_seen, "
            "md5(coalesce(string_agg(fact_id::text || ':' || coalesce(value_numeric::text, '') || ':' || unit "
            "|| ':' || coalesce(period_end::text, '') || ':' || status, ',' ORDER BY fact_id), '')) AS value_digest "
            f"FROM {SCHEMA}.financial_fact",
        ),
        "index_manifest": query(
            "SELECT index_id::text, qdrant_collection, purpose, status, is_serving_active, point_count, "
            "ready_at::text, retired_at::text, coverage_measured_at::text "
            f"FROM {SCHEMA}.index_manifest ORDER BY created_at, index_id"
        ),
        "ingestion_jobs": query(
            "SELECT job_type, status, count(*)::bigint AS n, max(created_at)::text AS max_created "
            f"FROM {SCHEMA}.ingestion_job GROUP BY 1, 2 ORDER BY 1, 2"
        ),
        "availability_runs_by_status": query(
            "SELECT run_status, count(*)::bigint AS n, max(check_time)::text AS max_check "
            f"FROM {SCHEMA}.availability_run GROUP BY 1 ORDER BY 1"
        ),
        "eligible_issuers": query(
            "WITH ok AS (SELECT DISTINCT ON (a.issuer_id) a.issuer_id, a.run_id, a.check_time, a.published_tier "
            f"FROM {SCHEMA}.availability_run a WHERE a.run_status = 'succeeded' "
            "ORDER BY a.issuer_id, a.check_time DESC, a.created_at DESC), "
            "latest AS (SELECT DISTINCT ON (a.issuer_id) a.issuer_id, a.run_status, a.check_time "
            f"FROM {SCHEMA}.availability_run a ORDER BY a.issuer_id, a.created_at DESC) "
            "SELECT i.cik, i.current_name AS name, ok.run_id::text AS ok_run_id, ok.check_time::text AS ok_check_time, "
            "ok.published_tier AS ok_tier, latest.run_status AS latest_status, latest.check_time::text AS latest_check "
            f"FROM {SCHEMA}.issuer i LEFT JOIN ok ON ok.issuer_id = i.issuer_id "
            "LEFT JOIN latest ON latest.issuer_id = i.issuer_id "
            "WHERE i.classification IN ('core', 'adjacent') AND i.sec_reporting_status = 'active' ORDER BY i.cik"
        ),
        "source_artifacts_by_type": query(
            "SELECT artifact_type, count(*)::bigint AS n, max(created_at)::text AS max_created "
            f"FROM {SCHEMA}.source_artifact GROUP BY 1 ORDER BY 1"
        ),
    }
    return snap


# --- compare -------------------------------------------------------------------------------------


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace(" ", "T")
    if text.endswith("+00"):
        text += ":00"
    parsed = datetime.fromisoformat(text)
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def classify(table: str) -> str:
    if table in DECLARED:
        return "declared"
    if table in AMBIENT:
        return "ambient"
    return "must_not_change"


def compare(pre: Mapping[str, Any], post: Mapping[str, Any], summary: Mapping[str, Any] | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    unexpected: list[str] = []

    def check(name: str, ok: bool, detail: Any, *, safety: bool = True) -> None:
        checks.append({"check": name, "ok": bool(ok), "safety": safety, "detail": detail})
        if safety and not ok:
            unexpected.append(name)

    check("schema version unchanged (no migration)", pre["schema_version"] == post["schema_version"],
          {"before": pre["schema_version"], "after": post["schema_version"]})
    ff_pre, ff_post = pre["financial_fact"], post["financial_fact"]
    check(
        "financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection)",
        (ff_pre.get("n"), ff_pre.get("value_digest"), ff_pre.get("max_last_seen"))
        == (ff_post.get("n"), ff_post.get("value_digest"), ff_post.get("max_last_seen")),
        {"before": ff_pre, "after": ff_post},
    )
    check("ingestion_job unchanged (no job enqueued, leased or run)", pre["ingestion_jobs"] == post["ingestion_jobs"],
          {"before": pre["ingestion_jobs"], "after": post["ingestion_jobs"]})
    check("index_manifest rows identical (no index build, activation or point-count change)",
          pre["index_manifest"] == post["index_manifest"],
          {"before": pre["index_manifest"], "after": post["index_manifest"]})

    tables: list[dict[str, Any]] = []
    for table in sorted(set(pre["table_counts"]) | set(post["table_counts"])):
        before, after = pre["table_counts"].get(table), post["table_counts"].get(table)
        kind = classify(table)
        changed = before != after
        tables.append({"table": table, "class": kind, "before": before, "after": after,
                       "delta": (after or 0) - (before or 0), "changed": changed})
        if kind == "must_not_change":
            check(f"{table}: row count unchanged", not changed, {"before": before, "after": after})
    for key in sorted(set(pre["maxima"]) | set(post["maxima"])):
        table = key.split(".", 1)[0]
        if classify(table) == "must_not_change":
            check(f"{key}: maximum unchanged", pre["maxima"].get(key) == post["maxima"].get(key),
                  {"before": pre["maxima"].get(key), "after": post["maxima"].get(key)})

    pre_at, post_at = _ts(pre["captured_at"]), _ts(post["captured_at"])
    assert pre_at is not None and post_at is not None
    before_by_cik = {row["cik"]: row for row in pre["eligible_issuers"]}
    refreshed, not_refreshed, tier_changes = [], [], []
    for row in post["eligible_issuers"]:
        ok_at = _ts(row.get("ok_check_time"))
        if ok_at is not None and ok_at > pre_at:
            refreshed.append(row["cik"])
        else:
            not_refreshed.append({"cik": row["cik"], "name": row["name"], "last_success": row.get("ok_check_time"),
                                  "latest_attempt": row.get("latest_status")})
        old = before_by_cik.get(row["cik"], {})
        if old.get("ok_tier") != row.get("ok_tier"):
            tier_changes.append({"cik": row["cik"], "name": row["name"], "from": old.get("ok_tier"), "to": row.get("ok_tier")})
    overdue_after = [
        row["cik"] for row in post["eligible_issuers"]
        if (_ts(row.get("ok_check_time")) or datetime.min) < post_at - STALE_AFTER
    ]
    eligible = len(post["eligible_issuers"])
    refresh_verdict = "COMPLETE" if eligible and len(refreshed) == eligible else ("PARTIAL" if refreshed else "NONE")
    check("every eligible issuer has a successful check newer than the pre-snapshot", refresh_verdict == "COMPLETE",
          {"eligible": eligible, "refreshed": len(refreshed), "not_refreshed": not_refreshed}, safety=False)

    if summary is not None:
        succeeded = sorted(str(item.get("cik")) for item in summary.get("issuers", []) if item.get("status") == "succeeded")
        check("refresh summary's succeeded issuers match the database", succeeded == sorted(refreshed),
              {"summary_succeeded": len(succeeded), "database_refreshed": len(refreshed)}, safety=False)
        jobs = summary.get("jobs_before"), summary.get("jobs_after")
        check("refresh summary reports no job change", jobs[0] == jobs[1], {"jobs_before": jobs[0], "jobs_after": jobs[1]})

    safety = "PASS" if not unexpected else "FAIL"
    return {
        "safety_verdict": safety,
        "refresh_verdict": refresh_verdict,
        "unexpected_writes": unexpected,
        "window": {"pre_snapshot": pre["captured_at"], "post_snapshot": post["captured_at"]},
        "eligible_issuers": eligible,
        "refreshed": len(refreshed),
        "not_refreshed": not_refreshed,
        "overdue_after": len(overdue_after),
        "tier_changes": tier_changes,
        "checks": checks,
        "tables": tables,
    }


def render(verdict: Mapping[str, Any]) -> str:
    lines = [
        "# Availability-only refresh: before/after evidence",
        "",
        f"* **Safety verdict:** {verdict['safety_verdict']}"
        + (f" (unexpected writes: {', '.join(verdict['unexpected_writes'])})" if verdict["unexpected_writes"] else ""),
        (
            f"* **Refresh verdict:** {verdict['refresh_verdict']} -- {verdict['refreshed']} of "
            f"{verdict['eligible_issuers']} eligible issuers have a successful check newer than the pre-snapshot"
        ),
        f"* **Overdue after the refresh (last success older than 48 h):** {verdict['overdue_after']}",
        f"* **Window:** {verdict['window']['pre_snapshot']} -> {verdict['window']['post_snapshot']} UTC",
        "",
        "## Checks",
        "",
        "| Check | Kind | Result |",
        "|---|---|---|",
    ]
    for item in verdict["checks"]:
        kind = "safety" if item["safety"] else "refresh"
        lines.append(f"| {item['check']} | {kind} | {'PASS' if item['ok'] else 'FAIL'} |")
    lines += ["", "## Table row counts", "", "| Table | Class | Before | After | Delta |", "|---|---|---:|---:|---:|"]
    for row in verdict["tables"]:
        if row["changed"] or row["class"] != "must_not_change":
            lines.append(f"| {row['table']} | {row['class']} | {row['before']} | {row['after']} | {row['delta']:+d} |")
    unchanged = [r["table"] for r in verdict["tables"] if r["class"] == "must_not_change" and not r["changed"]]
    lines += ["", f"Unchanged must-not-change tables ({len(unchanged)}): {', '.join(unchanged)}."]
    if verdict["tier_changes"]:
        lines += ["", "## Tier changes", "", "| CIK | Company | From | To |", "|---|---|---|---|"]
        lines += [f"| {t['cik']} | {t['name']} | {t['from']} | {t['to']} |" for t in verdict["tier_changes"]]
    if verdict["not_refreshed"]:
        lines += ["", "## Not refreshed (still on their previous check)", "", "| CIK | Company | Last success | Latest attempt |",
                  "|---|---|---|---|"]
        lines += [f"| {n['cik']} | {n['name']} | {n['last_success']} | {n['latest_attempt']} |" for n in verdict["not_refreshed"]]
    return "\n".join(lines) + "\n"


# --- entry point ---------------------------------------------------------------------------------


def _query_from(args: argparse.Namespace) -> Query:
    if args.supabase_project:
        return supabase_query(args.supabase_project)
    return database_query(args.database_url_env)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot", help="capture read-only counts, maxima and digests")
    snap.add_argument("--out", type=Path, required=True)
    source = snap.add_mutually_exclusive_group()
    source.add_argument("--database-url-env", default="CII_WORKER_DATABASE_URL",
                        help="name of the environment variable holding the database URL (default %(default)s)")
    source.add_argument("--supabase-project", help="Supabase project ref (read-only query endpoint)")
    cmp_ = sub.add_parser("compare", help="compare two snapshots")
    cmp_.add_argument("pre", type=Path)
    cmp_.add_argument("post", type=Path)
    cmp_.add_argument("--refresh-summary", type=Path)
    cmp_.add_argument("--out-json", type=Path)
    cmp_.add_argument("--out-md", type=Path)
    args = parser.parse_args(argv)

    if args.command == "snapshot":
        data = snapshot(_query_from(args))
        args.out.write_text(json.dumps(data, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
        print(json.dumps({"captured_at": data["captured_at"], "eligible_issuers": len(data["eligible_issuers"]),
                          "financial_fact": data["financial_fact"].get("n"), "out": str(args.out)}))
        return 0
    pre = json.loads(args.pre.read_text(encoding="utf-8"))
    post = json.loads(args.post.read_text(encoding="utf-8"))
    summary = json.loads(args.refresh_summary.read_text(encoding="utf-8")) if args.refresh_summary else None
    verdict = compare(pre, post, summary)
    if args.out_json:
        args.out_json.write_text(json.dumps(verdict, indent=1, default=str) + "\n", encoding="utf-8")
    report = render(verdict)
    if args.out_md:
        args.out_md.write_text(report, encoding="utf-8")
    print(json.dumps({k: verdict[k] for k in ("safety_verdict", "refresh_verdict", "refreshed", "eligible_issuers",
                                              "overdue_after", "unexpected_writes")}))
    if verdict["safety_verdict"] != "PASS":
        return 1
    return 0 if verdict["refresh_verdict"] == "COMPLETE" else 3


if __name__ == "__main__":
    sys.exit(main())
