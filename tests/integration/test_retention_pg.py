"""Retention GC on PostgreSQL 0001-0017, run as ``cii_worker`` (E §7; G §12).

Seeds rows on both sides of every cutoff as the superuser, runs ``RetentionService`` with the
production ``PostgresRetentionStore`` through the worker role, and checks that exactly the rows
past their period are gone, that the rest is untouched, that a second run deletes nothing (it is
idempotent) and that every rule left an auditable ``gc`` event.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import PostgresJobEventLog
from cii.platform.jobs.heartbeat_store import PostgresWorkerHeartbeatStore, worker_liveness
from cii.platform.retention import (
    USAGE_EXPORT_NOT_AUTOMATED,
    VISITOR_PERIOD_NOT_CONFIGURED,
    PostgresRetentionStore,
    RetentionPolicy,
    RetentionRule,
    RetentionService,
)
from tests.integration.pg import PgDatabase

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
OLD = NOW - timedelta(days=200)  # past every period
RECENT = NOW - timedelta(days=5)  # within every period
SHA = "0" * 64


def _seed(db: PgDatabase) -> dict[str, uuid.UUID]:
    ids = {name: uuid.uuid4() for name in (
        "old_session", "new_session", "old_run", "new_run", "orphan_old_run", "eval_like_run",
        "old_job", "new_job", "discovery_job", "running_job",
    )}
    engine = db.engine()
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
                 "VALUES (:a, 'anon:old', :old, :old), (:b, 'anon:new', :old, :recent)"),
            {"a": ids["old_session"], "b": ids["new_session"], "old": OLD, "recent": RECENT},
        )
        for run, session, created in (
            ("old_run", "old_session", OLD),
            ("new_run", "new_session", OLD),  # old run of a session that is still active: kept
            ("orphan_old_run", None, OLD),
        ):
            c.execute(
                text("INSERT INTO cii.query_run (query_run_id, session_id, origin, query_sha256, "
                     "graph_version, status, created_at) VALUES (:id, :s, 'ui', :sha, 'g1', "
                     "'completed', :t)"),
                {"id": ids[run], "s": ids[session] if session else None, "sha": SHA, "t": created},
            )
        # A CLI run (not a visitor record) is never touched by the visitor rule.
        c.execute(
            text("INSERT INTO cii.query_run (query_run_id, origin, query_sha256, graph_version, "
                 "status, created_at) VALUES (:id, 'cli', :sha, 'g1', 'completed', :t)"),
            {"id": ids["eval_like_run"], "sha": SHA, "t": OLD},
        )
        c.execute(
            text("INSERT INTO cii.query_step (query_run_id, step_no, node, status, started_at, "
                 "duration_ms, input_digest) VALUES (:r, 1, 'ingress', 'succeeded', :t, 1, :sha)"),
            {"r": ids["old_run"], "t": OLD, "sha": SHA},
        )
        for job, status, finished in (
            ("old_job", "succeeded", OLD),
            ("new_job", "failed", RECENT),
            ("discovery_job", "succeeded", OLD),
            ("running_job", "running", None),
        ):
            c.execute(
                text("INSERT INTO cii.ingestion_job (job_id, job_type, subject_type, status, "
                     "requested_by, created_at, finished_at) VALUES (:id, 'availability_refresh', "
                     "'global', :st, 'test', :created, :finished)"),
                {"id": ids[job], "st": status, "created": OLD, "finished": finished},
            )
        c.execute(
            text("INSERT INTO cii.discovery_run (source_kind, status, rules_version, "
                 "discovery_config, job_id) VALUES ('submissions_api', 'succeeded', 'r1', '{}', :j)"),
            {"j": ids["discovery_job"]},
        )
        for at in (OLD, RECENT):
            c.execute(
                text("INSERT INTO cii.sec_request_log (requested_at, method, host, path, purpose, "
                     "attempt, outcome) VALUES (:t, 'GET', 'data.sec.gov', '/x', 'submissions', 1, 'ok')"),
                {"t": at},
            )
            c.execute(
                text("INSERT INTO cii.ingestion_event (occurred_at, stage, event_type) "
                     "VALUES (:t, 'fetch', 'succeeded')"),
                {"t": at},
            )
            c.execute(
                text("INSERT INTO cii.model_usage_ledger (occurred_at, endpoint, model_id, purpose, "
                     "status, query_run_id) VALUES (:t, 'chat', 'm', 'synthesis', 'ok', :r)"),
                {"t": at, "r": ids["old_run"]},
            )
    engine.dispose()
    return ids


def _count(db: PgDatabase, sql: str, **params: object) -> int:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return int(c.execute(text(sql), params).scalar_one())
    finally:
        engine.dispose()


@pytest.fixture
def roles(pg_db: PgDatabase) -> Iterator[dict[str, SqlAlchemyDatabase]]:
    opened = {role: pg_db.database(role) for role in ("cii_worker", "cii_app")}
    try:
        yield opened
    finally:
        for database in opened.values():
            database.dispose()


def _service(worker: SqlAlchemyDatabase) -> RetentionService:
    clock = FixedClock(NOW)
    return RetentionService(
        PostgresRetentionStore(worker), PostgresJobEventLog(worker, clock), clock=clock
    )


def test_retention_deletes_exactly_the_rows_past_their_period(
    pg_db: PgDatabase, roles: dict[str, SqlAlchemyDatabase]
) -> None:
    ids = _seed(pg_db)
    service = _service(roles["cii_worker"])

    dry = service.run(RetentionPolicy(visitor_days=30), dry_run=True)
    assert dry.outcome(RetentionRule.visitor_records).rows == {
        "chat_session": 1, "query_run": 2, "query_step": 1, "answer_evidence": 0,
    }
    assert _count(pg_db, "SELECT count(*) FROM cii.chat_session") == 2  # dry run deleted nothing

    report = service.run(RetentionPolicy(visitor_days=30))
    assert report.outcome(RetentionRule.visitor_records).rows["query_run"] == 2
    assert report.outcome(RetentionRule.sec_request_log).total == 1
    assert report.outcome(RetentionRule.ingestion_event).total == 1
    assert report.outcome(RetentionRule.ingestion_job).total == 1

    remaining_sessions = _count(pg_db, "SELECT count(*) FROM cii.chat_session WHERE session_id = :s",
                                s=ids["new_session"])
    assert remaining_sessions == 1
    assert _count(pg_db, "SELECT count(*) FROM cii.chat_session") == 1
    kept_runs = {
        str(row) for row in _rows(pg_db, "SELECT query_run_id FROM cii.query_run")
    }
    assert kept_runs == {str(ids["new_run"]), str(ids["eval_like_run"])}
    assert _count(pg_db, "SELECT count(*) FROM cii.query_step") == 0  # cascaded
    assert _count(pg_db, "SELECT count(*) FROM cii.sec_request_log") == 1
    # The model usage ledger is never deleted (export not automated); the link to the deleted
    # visitor run is cleared by the foreign key.
    assert _count(pg_db, "SELECT count(*) FROM cii.model_usage_ledger") == 2
    assert _count(pg_db, "SELECT count(*) FROM cii.model_usage_ledger WHERE query_run_id IS NOT NULL") == 0
    usage = report.outcome(RetentionRule.model_usage_ledger)
    assert not usage.executed and usage.skipped_reason == USAGE_EXPORT_NOT_AUTOMATED
    assert usage.rows == {"model_usage_ledger": 1}
    kept_jobs = {str(row) for row in _rows(pg_db, "SELECT job_id FROM cii.ingestion_job")}
    assert kept_jobs == {str(ids["new_job"]), str(ids["discovery_job"]), str(ids["running_job"])}

    # Every rule recorded one gc event, as the worker role, with counts only.
    gc_events = _count(pg_db, "SELECT count(*) FROM cii.ingestion_event WHERE stage = 'gc'")
    assert gc_events == 2 * len(report.outcomes)  # dry run + real run

    again = service.run(RetentionPolicy(visitor_days=30))
    for rule in (RetentionRule.visitor_records, RetentionRule.sec_request_log,
                 RetentionRule.ingestion_event, RetentionRule.ingestion_job):
        assert again.outcome(rule).total == 0, rule


def test_without_an_approved_visitor_period_visitor_records_are_kept(
    pg_db: PgDatabase, roles: dict[str, SqlAlchemyDatabase]
) -> None:
    _seed(pg_db)
    report = _service(roles["cii_worker"]).run(RetentionPolicy(visitor_days=None))
    visitor = report.outcome(RetentionRule.visitor_records)
    assert not visitor.executed and visitor.skipped_reason == VISITOR_PERIOD_NOT_CONFIGURED
    assert _count(pg_db, "SELECT count(*) FROM cii.chat_session") == 2
    assert _count(pg_db, "SELECT count(*) FROM cii.query_run") == 4
    skipped = _count(
        pg_db,
        "SELECT count(*) FROM cii.ingestion_event WHERE stage = 'gc' AND event_type = 'skipped' "
        "AND details->>'skipped_reason' = :r",
        r=VISITOR_PERIOD_NOT_CONFIGURED,
    )
    assert skipped == 1


def test_the_worker_heartbeat_is_visible_to_the_web_role(
    pg_db: PgDatabase, roles: dict[str, SqlAlchemyDatabase]
) -> None:
    clock = FixedClock(NOW)
    worker = PostgresWorkerHeartbeatStore(roles["cii_worker"], clock=clock)
    web = PostgresWorkerHeartbeatStore(roles["cii_app"], clock=clock)
    assert worker_liveness(web.latest_beat_at, clock=clock).state == "never_seen"
    worker.beat("host:abc", started_at=NOW, app_version="0.1.0")
    assert worker_liveness(web.latest_beat_at, clock=clock).state == "alive"
    clock.advance(timedelta(minutes=10))
    assert worker_liveness(web.latest_beat_at, clock=clock).state == "stale"
    worker.beat("host:abc", started_at=NOW, app_version="0.1.0")  # upsert, not a second row
    assert _count(pg_db, "SELECT count(*) FROM cii.worker_heartbeat") == 1
    worker.remove("host:abc")
    assert web.latest_beat_at() is None


def _rows(db: PgDatabase, sql: str) -> list[object]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return list(c.execute(text(sql)).scalars())
    finally:
        engine.dispose()
