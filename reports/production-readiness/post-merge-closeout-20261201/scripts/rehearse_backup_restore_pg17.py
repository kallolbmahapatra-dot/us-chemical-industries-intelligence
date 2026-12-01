"""Rehearse the production backup procedure end to end on DISPOSABLE PostgreSQL 17 (no production access).

What is rehearsed: ``tools/supabase_logical_backup.py`` UNCHANGED (its ``export`` and ``verify_restore``), with only the
transport replaced: instead of the Supabase Management API's read-only endpoint, each query runs in a READ ONLY
transaction as a local role with the attributes of ``supabase_read_only_user`` (BYPASSRLS + pg_read_all_data). The
source is a disposable database at revision 0018 (built by the repository's migrations, synthetic rows only); the
target is a second disposable database built the same way. This is NOT a restore verification of a production backup:
it proves the procedure, the file integrity checks, and PostgreSQL 17 compatibility of the restore path.

LOOPBACK ONLY (enforced by the reused rehearsal helpers).

Usage (repository root, project venv)::

    uv run --locked python reports/production-readiness/post-merge-closeout-20261201/scripts/rehearse_backup_restore_pg17.py \
        --superuser-url postgresql://postgres@127.0.0.1:55417/postgres \
        --production-fingerprint <prod_fingerprint.json> --workdir <scratch dir> --out <evidence.json>
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools"))

import rehearse_0019_pg17 as rh
import supabase_logical_backup as backup

from cii.platform.migrations import current_revision, script_revisions

SOURCE = "cii_backup_rehearsal_src"
TARGET = "cii_backup_rehearsal_dst"


class LocalReadOnlySql:
    """Stand-in for the Management API's read-only endpoint: one READ ONLY transaction per query, as ro_reader."""

    def __init__(self, conninfo: str) -> None:
        self._conn = psycopg.connect(conninfo, autocommit=False, row_factory=dict_row)
        self.requests = 0

    def query(self, sql: str) -> list[dict[str, Any]]:
        self.requests += 1
        try:
            self._conn.execute("BEGIN READ ONLY")
            cur = self._conn.cursor()
            cur.execute(sql)
            rows: list[dict[str, Any]] = []
            while True:  # multi-statement text (SET LOCAL ...; SELECT ...): keep the last result with rows
                if cur.description is not None:
                    rows = [dict(r) for r in cur.fetchall()]
                if not cur.nextset():
                    break
            return rows
        finally:
            self._conn.rollback()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--superuser-url", required=True)
    p.add_argument("--production-fingerprint", type=Path, required=True)
    p.add_argument("--workdir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    r = rh.Rehearsal(args.superuser_url)
    started = time.time()

    # Source: disposable 0018 database with synthetic visitor/evaluation rows.
    rh.DB = SOURCE
    rh.setup(r)
    rh.migrate_to_0018(r)
    rh.seed(r)
    source_checksums = r.data_checksums()
    r.check("source is a disposable database at 0018", "0018", r.revision())

    # Export with the unchanged tool; only the transport is local.
    out_dir = args.workdir / f"backup_rehearsal_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    ro_conninfo = r.conninfo("ro_reader", db=SOURCE)
    backup.ReadOnlySql = lambda _ref: LocalReadOnlySql(ro_conninfo)  # type: ignore[assignment,misc]
    manifest = backup.export("disposable-rehearsal", out_dir)
    r.check("export reports ok and a consistent snapshot", [True, True], [manifest["ok"], manifest["consistent_snapshot"]])
    r.check("export ran as a read-only BYPASSRLS role", ["ro_reader", "on"],
            [manifest["source"]["role"], manifest["source"]["read_only"]])
    r.check("manifest records revision and server version", ["0018", True],
            [manifest["source"]["alembic_revision"], manifest["source"]["server_version"].startswith("PostgreSQL 17.")])
    r.check("every table of cii and cii_meta exported", 46, len(manifest["tables"]))

    # Independent integrity: recompute every file digest and decompress every file.
    bad_digest, bad_rows = [], []
    for entry in manifest["tables"]:
        data = (out_dir / entry["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["file_sha256"] or len(data) != entry["file_bytes"]:
            bad_digest.append(entry["file"])
        with gzip.open(out_dir / entry["file"], "rt", encoding="utf-8") as handle:
            if sum(1 for _ in handle) != entry["server_count"]:
                bad_rows.append(entry["file"])
    r.check("independently recomputed SHA-256 and size match the manifest for every file", [], bad_digest)
    r.check("every gzip file decompresses and holds exactly server_count rows", [], bad_rows)
    manifest_sha256 = hashlib.sha256((out_dir / "manifest.json").read_bytes()).hexdigest()

    # Target: a second disposable database built by the migrations to the manifest's revision.
    rh.DB = TARGET
    r.su(f"DROP DATABASE IF EXISTS {TARGET} WITH (FORCE)", db="postgres")
    r.su(f"CREATE DATABASE {TARGET}", db="postgres")
    r.su(f"GRANT CREATE ON DATABASE {TARGET} TO cii_migrator", db="postgres")
    rh.migrate_to_0018(r)
    report = backup.verify_restore(out_dir, f"postgresql://{r.superuser}@{r.host}:{r.port}/{TARGET}",
                                   disposable_target=True)
    r.check("verify-restore: all tables match (count + content checksum) and revision matches",
            [True, 46, 46, []], [report["ok"], report["tables"], report["tables_matching"], report["mismatches"]])
    r.check("restored data equals the source data, table by table", True, r.data_checksums() == source_checksums)

    # Schema, functions, ownership, policies, indexes, constraints: restored catalog vs production's.
    prod = {(o["kind"], o["key"], o["detail"]) for o in json.loads(args.production_fingerprint.read_text())}
    restored = r.fingerprint()
    r.check("restored catalog equals production's catalog object for object",
            {"only_in_first": [], "only_in_second": []}, rh.diff(prod, restored))
    from sqlalchemy import create_engine

    engine = create_engine(f"postgresql+psycopg://{r.superuser}@{r.host}:{r.port}/{TARGET}")
    try:
        with engine.connect() as c:
            revision = current_revision(c)
    finally:
        engine.dispose()
    r.check("Alembic sees the restored revision; 0019 remains to apply", ["0018", "0019"],
            [revision, script_revisions()[script_revisions().index(revision) + 1]])

    passed = all(s["pass"] for s in r.steps)
    evidence = {
        "rehearsal": "logical backup export + restore procedure on disposable PostgreSQL (never production)",
        "server_version": r.su("SHOW server_version", db="postgres")[0][0],
        "repo_commit": rh.subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True,
                                         text=True, check=True).stdout.strip(),
        "tool": "tools/supabase_logical_backup.py",
        "tool_sha256": hashlib.sha256((REPO / "tools" / "supabase_logical_backup.py").read_bytes()).hexdigest(),
        "manifest_sha256": manifest_sha256,
        "export_requests": manifest["requests"],
        "export_seconds": round(manifest["finished_at_unix"] - manifest["started_at_unix"], 2),
        "restore_report": report,
        "steps": r.steps,
        "passed": passed,
        "checks": len(r.steps),
        "failed": [s["step"] for s in r.steps if not s["pass"]],
        "seconds": round(time.time() - started, 1),
    }
    args.out.write_text(json.dumps(evidence, indent=1, default=str) + "\n", encoding="utf-8")
    for db in (SOURCE, TARGET):
        r.su(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)", db="postgres")
    print(json.dumps({"passed": passed, "checks": len(r.steps), "failed": evidence["failed"]}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
