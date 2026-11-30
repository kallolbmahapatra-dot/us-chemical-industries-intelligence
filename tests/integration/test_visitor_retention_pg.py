"""Three-day visitor-history retention against disposable PostgreSQL.

The suite verifies cutoff semantics, dry-run read-only behaviour, bounded deletion,
foreign-key cascades, preservation of active/recent/evaluation/CLI history, and rerun
idempotence. It never connects to the production Supabase project.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import InMemoryJobEventLog
from cii.platform.retention import (
    PostgresVisitorRetentionStore,
    VisitorRetentionService,
)
from tests.integration.pg import PgDatabase

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=3)
SHA = "a" * 64


def _seed(db: PgDatabase) -> dict[str, uuid.UUID]:
    ids = {name: uuid.uuid4() for name in (
        "old_session", "boundary_session", "recent_session", "running_session", "recent_activity_session",
        "old_run", "boundary_run", "recent_run", "running_run", "recent_activity_run", "orphan_run",
        "cli_run", "eval_run", "issuer",
    )}
    engine = db.engine()
    try:
        with engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO cii.issuer "
                    "(issuer_id, cik, current_name, first_seen_at, last_seen_at) "
                    "VALUES (:id, '0000000001', 'Retention Test Issuer', :seen, :seen)"
                ),
                {"id": ids["issuer"], "seen": NOW},
            )
            for name, at in (
                ("old_session", NOW - timedelta(days=4)),
                ("boundary_session", CUTOFF),
                ("recent_session", NOW - timedelta(days=2)),
                ("running_session", NOW - timedelta(days=4)),
                ("recent_activity_session", NOW - timedelta(days=4)),
            ):
                c.execute(
                    text(
                        "INSERT INTO cii.chat_session "
                        "(session_id, user_ref, created_at, last_active_at) "
                        "VALUES (:id, :ref, :created, :active)"
                    ),
                    {
                        "id": ids[name],
                        "ref": f"anon:{name}",
                        "created": NOW - timedelta(days=10),
                        "active": at,
                    },
                )

            run_rows = (
                ("old_run", "old_session", "ui", "completed", NOW - timedelta(days=5)),
                ("boundary_run", "boundary_session", "ui", "completed", NOW - timedelta(days=4)),
                # Old question, but session was active within 3 days: retain the full session history.
                ("recent_run", "recent_session", "ui", "completed", NOW - timedelta(days=5)),
                # Never delete a running request, even when its session is old.
                ("running_run", "running_session", "ui", "running", NOW - timedelta(days=5)),
                # A newer question protects a session even if its activity timestamp is stale.
                ("recent_activity_run", "recent_activity_session", "ui", "completed", NOW - timedelta(days=1)),
                ("orphan_run", None, "ui", "completed", NOW - timedelta(days=5)),
                ("cli_run", None, "cli", "completed", NOW - timedelta(days=5)),
                ("eval_run", None, "eval", "completed", NOW - timedelta(days=5)),
            )
            for run_name, session_name, origin, status, created in run_rows:
                c.execute(
                    text(
                        "INSERT INTO cii.query_run "
                        "(query_run_id, session_id, origin, query_sha256, graph_version, status, created_at) "
                        "VALUES (:id, :session, :origin, :sha, 'test-graph', :status, :created)"
                    ),
                    {
                        "id": ids[run_name],
                        "session": ids[session_name] if session_name else None,
                        "origin": origin,
                        "sha": SHA,
                        "status": status,
                        "created": created,
                    },
                )

            for run_name in ("old_run", "boundary_run"):
                c.execute(
                    text(
                        "INSERT INTO cii.query_step "
                        "(query_run_id, step_no, node, status, started_at, duration_ms, input_digest) "
                        "VALUES (:run, 1, 'ingress', 'succeeded', :at, 1, :sha)"
                    ),
                    {"run": ids[run_name], "at": NOW - timedelta(days=4), "sha": SHA},
                )
                c.execute(
                    text(
                        "INSERT INTO cii.answer_evidence "
                        "(query_run_id, evidence_label, evidence_kind, issuer_id) "
                        "VALUES (:run, 'E1', 'catalogue', :issuer)"
                    ),
                    {"run": ids[run_name], "issuer": ids["issuer"]},
                )
    finally:
        engine.dispose()
    return ids


def _scalar(db: PgDatabase, sql: str, **params: object) -> int:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return int(c.execute(text(sql), params).scalar_one())
    finally:
        engine.dispose()


def test_three_day_policy_preview_then_apply_is_bounded_and_idempotent(
    pg_db: PgDatabase,
) -> None:
    ids = _seed(pg_db)
    worker: SqlAlchemyDatabase = pg_db.database("cii_worker")
    try:
        events = InMemoryJobEventLog(FixedClock(NOW))
        service = VisitorRetentionService(
            PostgresVisitorRetentionStore(worker, batch_size=1),
            events,
            clock=FixedClock(NOW),
        )

        preview = service.run(dry_run=True)
        assert preview.cutoff == CUTOFF
        assert preview.counts.chat_session == 2
        assert preview.counts.query_run == 3
        assert preview.counts.query_step == 2
        assert preview.counts.answer_evidence == 2
        assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 5
        assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 8
        assert events.events == []  # preview is SELECT-only, including no audit write

        applied = service.run(dry_run=False)
        assert applied.counts.chat_session == 2  # running session is deliberately retained
        assert applied.counts.query_run == 3
        assert applied.counts.query_step == 2
        assert applied.counts.answer_evidence == 2

        remaining_sessions = {
            str(row)
            for row in _rows(
                pg_db,
                "SELECT session_id FROM cii.chat_session",
            )
        }
        assert remaining_sessions == {
            str(ids["recent_session"]),
            str(ids["running_session"]),
            str(ids["recent_activity_session"]),
        }
        remaining_runs = {
            str(row)
            for row in _rows(pg_db, "SELECT query_run_id FROM cii.query_run")
        }
        assert remaining_runs == {
            str(ids["recent_run"]),
            str(ids["running_run"]),
            str(ids["recent_activity_run"]),
            str(ids["cli_run"]),
            str(ids["eval_run"]),
        }
        assert _scalar(pg_db, "SELECT count(*) FROM cii.query_step") == 0
        assert _scalar(pg_db, "SELECT count(*) FROM cii.answer_evidence") == 0
        assert len(events.events) == 1
        assert events.events[0].details["retention_days"] == 3

        again = service.run(dry_run=False)
        assert again.counts == type(again.counts)()
        assert len(events.events) == 2
    finally:
        worker.dispose()


def _rows(db: PgDatabase, sql: str) -> list[object]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return list(c.execute(text(sql)).scalars())
    finally:
        engine.dispose()
