"""The refresh evidence snapshot's SQL against the migrated schema (PostgreSQL), as the read-only role sees it.

A snapshot of an untouched database compares PASS / NONE with itself; a row written to a must-not-change table
between two snapshots (here an ingestion job) is an unexpected write.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import text

from tests.integration.pg import PgDatabase

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("availability_refresh_evidence", ROOT / "tools" / "availability_refresh_evidence.py")
assert _spec is not None and _spec.loader is not None
evidence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evidence)


def _reader(pg_db: PgDatabase):  # type: ignore[no-untyped-def]
    engine = pg_db.engine()

    def run(sql: str) -> list[dict[str, Any]]:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            rows = [dict(row) for row in connection.execute(text(sql)).mappings().all()]
            connection.rollback()
        return rows

    return run, engine


def test_snapshot_sql_runs_read_only_and_detects_an_unexpected_job(pg_db: PgDatabase) -> None:
    run, engine = _reader(pg_db)
    try:
        before = evidence.snapshot(run)
        assert before["schema_version"] and before["table_counts"]["financial_fact"] == 0
        assert set(evidence.DECLARED) <= set(before["table_counts"])  # every declared table exists in the schema
        assert set(evidence.AMBIENT) <= set(before["table_counts"])
        same = evidence.compare(before, evidence.snapshot(run))
        assert (same["safety_verdict"], same["refresh_verdict"]) == ("PASS", "NONE")

        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO cii.ingestion_job (job_id, job_type, subject_type, subject_key, payload, idempotency_key, "
                    "requested_by, scheduled_at, created_at) VALUES (:id, 'filing_ingest', 'filing', 'x', '{}'::jsonb, "
                    ":key, 'test', :at, :at)"
                ),
                {"id": uuid4(), "key": f"test:{uuid4()}", "at": datetime.now(UTC)},
            )
        after = evidence.snapshot(run)
        verdict = evidence.compare(before, after)
        assert verdict["safety_verdict"] == "FAIL"
        assert any("ingestion_job" in name for name in verdict["unexpected_writes"])
    finally:
        engine.dispose()
