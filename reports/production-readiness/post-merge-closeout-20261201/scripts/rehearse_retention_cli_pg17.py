"""Rehearse the operator retention CLI (``python -m cii.cli.retention``) on DISPOSABLE PostgreSQL 17 over TLS.

Validates the operator execution path WITHOUT production: the real CLI, ``Settings.from_env()``, the application's
``sslmode=verify-full`` connection (against a throwaway CA trusted through ``CII_DATABASE_SSL_ROOT_CERT``), the
``cii_worker`` role, migration 0019 built by the production payload, synthetic visitor rows dated relative to the
real clock, the refusal paths, preview (read-only), apply with the exact phrase, the audit events and an idempotent
rerun. It does NOT validate the operator's own machine, network path to Supabase, or production data.

LOOPBACK ONLY (enforced by the reused rehearsal helpers). The disposable server must already have TLS enabled with a
certificate for ``localhost`` signed by ``--ca``.

Usage (repository root, project venv)::

    uv run --locked python reports/production-readiness/post-merge-closeout-20261201/scripts/rehearse_retention_cli_pg17.py \
        --superuser-url postgresql://postgres@127.0.0.1:55417/postgres --ca <ca.pem> --wrong-ca <other.pem> --out <evidence.json>
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE))

import rehearse_0019_pg17 as rh

CONFIRM = "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"
SHA = "b" * 64


def cli(r: rh.Rehearsal, role: str, ca: str, *args: str) -> tuple[int, str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("CII_")}
    env.update(
        {
            "CII_DATABASE_URL": f"postgresql://{role}:unused-trust-auth@localhost:{r.port}/{rh.DB}",
            "CII_DATABASE_SSL_ROOT_CERT": ca,
            "CII_SEC_USER_AGENT_ORG": "CII disposable rehearsal",
            "CII_SEC_USER_AGENT_EMAIL": "rehearsal@example.invalid",
        }
    )
    proc = subprocess.run(
        [sys.executable, "-m", "cii.cli.retention", *args],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=180, check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def seed(r: rh.Rehearsal) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    old, recent = now - timedelta(days=4), now - timedelta(days=1)
    ids = {n: uuid.uuid4() for n in (
        "elig_a", "elig_b", "elig_empty", "recent", "protected", "in_use", "user",
        "r_a", "r_b", "r_recent", "r_eval", "r_running", "r_user", "issuer", "manifest", "eval_run")}
    with psycopg.connect(r.conninfo(), autocommit=False) as c:
        c.execute("INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
                  "VALUES (%s, '0000000002', 'CLI Rehearsal Issuer', %s, %s)", (ids["issuer"], now, now))
        c.execute("INSERT INTO cii.evaluation_case (case_id, dataset_version, category, query_text, expected_behavior, "
                  "gold_status, required_evidence, errata_version, effective_required_evidence, "
                  "expected_policy_outcome, scoring_profile, is_dev_subset, dataset_sha256) VALUES ('CII-US-001', "
                  "'1.0.0', 'company_facts', 'q', 'answer', 'pending', '{}'::jsonb, '1.0.2', '{}'::jsonb, 'answer', "
                  "'narrative', true, %s)", (SHA,))
        c.execute("INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, selection_rules) "
                  "VALUES (%s, 'cli-rehearsal', '1', 'draft', '{}'::jsonb)", (ids["manifest"],))
        c.execute("INSERT INTO cii.evaluation_run (eval_run_id, name, protocol, dataset_version, errata_version, "
                  "binding_version, gold_version, corpus_manifest_id, case_selection, git_commit, config_hash, status, "
                  "case_ids) VALUES (%s, 'cli-rehearsal', 'agent', '1.0.0', '1.0.2', 'b1', 'g1', %s, 'dev', %s, %s, "
                  "'running', ARRAY['CII-US-001'])", (ids["eval_run"], ids["manifest"], "d" * 40, SHA))
        for name, active, ref in (
            ("elig_a", old, None), ("elig_b", old, None), ("elig_empty", old, None), ("recent", recent, None),
            ("protected", old, None), ("in_use", old, None), ("user", now - timedelta(days=30), "user:rehearsal"),
        ):
            c.execute("INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
                      "VALUES (%s, %s, %s, %s)", (ids[name], ref or f"anon:{ids[name]}", old - timedelta(days=1), active))

        def run(run_id: uuid.UUID, session: uuid.UUID, *, status: str = "completed", created: datetime = old,
                eval_run: uuid.UUID | None = None) -> None:
            c.execute("INSERT INTO cii.query_run (query_run_id, session_id, origin, eval_run_id, query_sha256, "
                      "graph_version, status, created_at, completed_at) VALUES (%s, %s, 'ui', %s, %s, 'rehearsal', "
                      "%s, %s, %s)", (run_id, session, eval_run, SHA, status, created,
                                      None if status == "running" else created))

        for run_name, session in (("r_a", "elig_a"), ("r_b", "elig_b")):
            run(ids[run_name], ids[session])
            c.execute("INSERT INTO cii.query_step (query_run_id, step_no, node, status, started_at, duration_ms, "
                      "input_digest) VALUES (%s, 1, 'ingress', 'succeeded', %s, 1, %s)", (ids[run_name], old, SHA))
            c.execute("INSERT INTO cii.answer_evidence (query_run_id, evidence_label, evidence_kind, issuer_id) "
                      "VALUES (%s, 'E1', 'catalogue', %s)", (ids[run_name], ids["issuer"]))
        run(ids["r_recent"], ids["recent"])
        run(ids["r_eval"], ids["protected"], eval_run=ids["eval_run"])
        run(ids["r_running"], ids["in_use"], status="running")
        run(ids["r_user"], ids["user"], created=now - timedelta(days=30))
        c.commit()
    return ids


def report_of(stdout: str) -> dict[str, Any]:
    data = json.loads(stdout)
    return {"dry_run": data["dry_run"], "counts": data["counts"], "batches": data["batches"],
            "retained_sessions": data["retained_sessions"], "pending_sessions": data["pending_sessions"]}


def gc_events(r: rh.Rehearsal) -> dict[str, int]:
    rows = r.su("SELECT coalesce(details->>'scope', '?'), count(*) FROM cii.ingestion_event "
                "WHERE stage = 'gc' AND details->>'rule' = 'visitor_history' GROUP BY 1 ORDER BY 1")
    return {str(k): int(v) for k, v in rows}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--superuser-url", required=True)
    p.add_argument("--ca", required=True)
    p.add_argument("--wrong-ca", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    r = rh.Rehearsal(args.superuser_url)
    started = time.time()
    rh.DB = "cii_cli_rehearsal"
    rh.setup(r)
    rh.migrate_to_0018(r)
    rc, out = r.payload(rh.APPLY)
    r.check("0019 applied with the production payload", [0, "0019"], [rc, r.revision()])
    ids = seed(r)
    skew = r.su("SELECT extract(epoch FROM (now() - %s::timestamptz))", (datetime.now(UTC),))[0][0]
    r.check("host clock and database clock agree within 5 s (NTP precondition)", True, abs(float(skew)) < 5)
    ssl = r.as_role("cii_worker", "SELECT 1")  # plain local connection sanity
    r.check("cii_worker can log in", [(1,)], ssl)

    # Refusal paths: nothing connects, nothing is deleted.
    for label, cli_args in (
        ("--apply without --confirm", ["--apply"]),
        ("--apply with a wrong phrase", ["--apply", "--confirm", "delete visitor history older than 3 days"]),
        ("--confirm without --apply", ["--confirm", CONFIRM]),
        ("--batch-size 0", ["--batch-size", "0"]),
        ("--batch-size 1001", ["--batch-size", "1001"]),
    ):
        rc, _out, _err = cli(r, "cii_worker", args.ca, *cli_args)
        r.check(f"CLI refuses {label} (exit 2)", 2, rc)

    data_before = r.data_checksums()
    rc, _out, err = cli(r, "cii_worker", args.wrong_ca)
    r.check("verify-full TLS: an untrusted CA is refused (no connection, exit 1)", [1, "Retention operation failed"],
            [rc, err.strip().split(":")[0]])
    rc, _out, err = cli(r, "cii_app", args.ca)
    r.check("wrong role (cii_app) fails closed: no EXECUTE on the 0019 function", [1, "Retention operation failed"],
            [rc, err.strip().split(":")[0]])

    expected_preview = {"dry_run": True, "counts": {"chat_session": 3, "query_run": 2, "query_step": 2,
                                                    "answer_evidence": 2},
                        "batches": 0, "retained_sessions": 2, "pending_sessions": 0}
    rc, out, err = cli(r, "cii_worker", args.ca)
    r.check("preview over verify-full TLS as cii_worker (exit 0)", [0, ""], [rc, err.strip()])
    preview = report_of(out)
    r.check("preview counts: 3 eligible sessions (one empty), 2 runs, 2 steps, 2 evidence; 2 retained",
            expected_preview, preview)
    r.check("preview wrote nothing (all table checksums unchanged, no audit event)", [True, {}],
            [r.data_checksums() == data_before, gc_events(r)])

    rc, out = r.payload(rh.ROLLBACK)
    r.check("disposable database rolled back to 0018 for the fail-closed check", [0, "0018"], [rc, r.revision()])
    rc, _out, err = cli(r, "cii_worker", args.ca)
    r.check("without migration 0019 the preview fails closed (exit 1)", [1, "Retention operation failed"],
            [rc, err.strip().split(":")[0]])
    rc, out = r.payload(rh.APPLY)
    r.check("0019 re-applied", [0, "0019"], [rc, r.revision()])

    rc, out, err = cli(r, "cii_worker", args.ca, "--apply", "--confirm", CONFIRM)
    r.check("apply with the exact phrase (exit 0)", [0, ""], [rc, err.strip()])
    applied = report_of(out)
    r.check("apply deleted exactly what the preview counted, in one batch, nothing pending",
            {**expected_preview, "dry_run": False, "batches": 1}, applied)
    remaining = {name: bool(r.su("SELECT 1 FROM cii.chat_session WHERE session_id = %s", (ids[name],)))
                 for name in ("elig_a", "elig_b", "elig_empty", "recent", "protected", "in_use", "user")}
    r.check("only the eligible sessions are gone", {"elig_a": False, "elig_b": False, "elig_empty": False,
            "recent": True, "protected": True, "in_use": True, "user": True}, remaining)
    runs = {name: bool(r.su("SELECT 1 FROM cii.query_run WHERE query_run_id = %s", (ids[name],)))
            for name in ("r_a", "r_b", "r_recent", "r_eval", "r_running", "r_user")}
    r.check("only the eligible runs are gone (eval-linked, running, recent and user runs kept)",
            {"r_a": False, "r_b": False, "r_recent": True, "r_eval": True, "r_running": True, "r_user": True}, runs)
    r.check("audit: one batch event and one run summary in cii.ingestion_event (stage gc)",
            {"batch": 1, "run": 1}, gc_events(r))

    rc, out, _err = cli(r, "cii_worker", args.ca, "--apply", "--confirm", CONFIRM)
    rerun = report_of(out)
    r.check("rerun is idempotent: nothing more to delete, 2 still retained", [0, {"chat_session": 0, "query_run": 0,
            "query_step": 0, "answer_evidence": 0}, 0, 2], [rc, rerun["counts"], rerun["batches"],
                                                          rerun["retained_sessions"]])

    passed = all(s["pass"] for s in r.steps)
    evidence = {
        "rehearsal": "operator retention CLI on disposable PostgreSQL over verify-full TLS (never production)",
        "server_version": r.su("SHOW server_version", db="postgres")[0][0],
        "repo_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                                      check=True).stdout.strip(),
        "python": sys.version.split()[0],
        "preview_report": preview,
        "apply_report": applied,
        "steps": r.steps,
        "passed": passed,
        "checks": len(r.steps),
        "failed": [s["step"] for s in r.steps if not s["pass"]],
        "seconds": round(time.time() - started, 1),
    }
    args.out.write_text(json.dumps(evidence, indent=1, default=str) + "\n", encoding="utf-8")
    r.su(f"DROP DATABASE IF EXISTS {rh.DB} WITH (FORCE)", db="postgres")
    print(json.dumps({"passed": passed, "checks": len(r.steps), "failed": evidence["failed"]}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
