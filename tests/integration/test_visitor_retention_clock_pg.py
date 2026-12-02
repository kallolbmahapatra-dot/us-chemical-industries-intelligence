"""The clock-skew guard of the three-day visitor-history retention (ADR-0020), against the real
database clock on disposable PostgreSQL 0001-0019.

The other retention tests run at a fixed instant and pin the guard's database clock reading. Here
nothing is pinned: the server answers ``clock_timestamp()`` itself, and the application clock is
this machine's clock, shifted where a test models an operator machine whose clock is wrong. The
server of these tests is on loopback (the same host), so an unshifted clock agrees with it to well
within the limit. Retention connects as ``cii_worker``; only seed data is written by the superuser;
assertions read the persisted database state. Nothing connects to a hosted database.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.app_services.composition import Overrides, build_application
from cii.app_services.jobs import job_handlers
from cii.config import Settings
from cii.contracts.enums import ErrorCode, JobSubjectType, JobType
from cii.contracts.jobs import JobSpec
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import PostgresJobEventLog
from cii.platform.jobs.worker import Worker
from cii.platform.retention import (
    MAX_CLOCK_SKEW,
    PostgresVisitorRetentionStore,
    RetentionClockSkewError,
    RetentionCounts,
    VisitorRetentionService,
)
from tests.helpers import BASE_ENV
from tests.integration.pg import PgDatabase

SHA = "a" * 64
# How far the wrong clocks below are off: far beyond the limit, far within the seeds' margins.
OFF = timedelta(minutes=10)
# Allowance for the time between reading a clock here and the guard's own reading.
SLACK_S = 5.0


class _ShiftedClock:
    """This machine's clock plus an offset that a test may change: an operator machine whose
    clock is ahead (positive offset), behind (negative) or right (zero)."""

    def __init__(self, offset: timedelta = timedelta(0)) -> None:
        self.offset = offset

    def now(self) -> datetime:
        return datetime.now(UTC) + self.offset


@pytest.fixture
def worker(pg_db: PgDatabase) -> Iterator[SqlAlchemyDatabase]:
    database = pg_db.database("cii_worker")
    try:
        yield database
    finally:
        database.dispose()


def _scalar(db: PgDatabase, sql: str, **params: object) -> Any:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return c.execute(text(sql), params).scalar_one()
    finally:
        engine.dispose()


def _ids(db: PgDatabase, sql: str) -> set[str]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return {str(value) for value in c.execute(text(sql)).scalars()}
    finally:
        engine.dispose()


def _visitor(c: Connection, last_active: datetime) -> uuid.UUID:
    """An anonymous session with one completed UI run, both as old as ``last_active``."""
    session_id = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
            "VALUES (:id, :ref, :created, :active)"
        ),
        {"id": session_id, "ref": f"anon:{session_id}", "created": last_active - timedelta(days=1),
         "active": last_active},
    )
    c.execute(
        text(
            "INSERT INTO cii.query_run (query_run_id, session_id, origin, query_sha256, "
            "graph_version, status, created_at, completed_at) VALUES (:id, :session, 'ui', :sha, "
            "'test-graph', 'completed', :at, :at)"
        ),
        {"id": uuid.uuid4(), "session": session_id, "sha": SHA,
         "at": last_active - timedelta(minutes=1)},
    )
    return session_id


def _seed(db: PgDatabase, *idle: timedelta) -> list[uuid.UUID]:
    """One visitor per entry of ``idle``, last active that long before the database's now."""
    engine = db.engine()
    try:
        with engine.begin() as c:
            database_now: datetime = c.execute(text("SELECT now()")).scalar_one()
            return [_visitor(c, database_now - age) for age in idle]
    finally:
        engine.dispose()


# Idle for less than three days by the database clock, but past the cutoff of a clock running
# OFF ahead: the session a fast operator machine would delete too early.
ALMOST_THREE_DAYS = timedelta(days=3) - timedelta(minutes=5)
FIVE_DAYS = timedelta(days=5)


def _service(worker: SqlAlchemyDatabase, clock: _ShiftedClock) -> VisitorRetentionService:
    return VisitorRetentionService(
        PostgresVisitorRetentionStore(worker, clock=clock),
        PostgresJobEventLog(worker, clock),
        clock=clock,
    )


def _retention_events(db: PgDatabase) -> int:
    return int(_scalar(
        db, "SELECT count(*) FROM cii.ingestion_event WHERE details->>'rule' = 'visitor_history'"
    ))


def test_a_preview_from_a_fast_machine_reports_the_skew_and_stays_read_only(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    _seed(pg_db, ALMOST_THREE_DAYS, FIVE_DAYS)
    report = _service(worker, _ShiftedClock(OFF)).run(dry_run=True)
    # The risk the guard is for: by the fast clock the session idle for less than three days
    # already counts as eligible.
    assert report.dry_run and report.counts.chat_session == 2
    assert report.clock_skew_seconds is not None
    assert abs(report.clock_skew_seconds - OFF.total_seconds()) < SLACK_S
    assert report.max_clock_skew_seconds == MAX_CLOCK_SKEW.total_seconds()
    # A preview reports the skew but never refuses, and it wrote nothing.
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 2
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 2
    assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0


@pytest.mark.parametrize("offset", [OFF, -OFF], ids=["ahead", "behind"])
def test_an_apply_with_a_skewed_clock_deletes_nothing_and_writes_no_audit_event(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, offset: timedelta
) -> None:
    _seed(pg_db, ALMOST_THREE_DAYS, FIVE_DAYS)
    sessions = _ids(pg_db, "SELECT session_id FROM cii.chat_session")
    runs = _ids(pg_db, "SELECT query_run_id FROM cii.query_run")

    with pytest.raises(RetentionClockSkewError) as refused:
        _service(worker, _ShiftedClock(offset)).run(dry_run=False)

    error = refused.value
    assert error.code is ErrorCode.STORE_WRITE_FAILED and error.retryable is False
    assert error.details["failure"] == "clock_skew"
    assert error.details["committed_batches"] == 0
    assert error.details["max_clock_skew_seconds"] == MAX_CLOCK_SKEW.total_seconds()
    skew = error.details["clock_skew_seconds"]
    assert isinstance(skew, float) and abs(skew - offset.total_seconds()) < SLACK_S
    # Not even the session that was eligible by every clock went: nothing was deleted.
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == sessions
    assert _ids(pg_db, "SELECT query_run_id FROM cii.query_run") == runs
    assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0  # no audit event


def test_an_apply_with_a_synchronised_clock_deletes_by_the_true_three_days(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    young, old = _seed(pg_db, ALMOST_THREE_DAYS, FIVE_DAYS)
    report = _service(worker, _ShiftedClock()).run(dry_run=False)
    assert report.counts == RetentionCounts(chat_session=1, query_run=1)
    assert report.clock_skew_seconds is not None
    assert abs(report.clock_skew_seconds) < MAX_CLOCK_SKEW.total_seconds()
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(young)}
    assert old not in {uuid.UUID(s) for s in _ids(pg_db, "SELECT session_id FROM cii.chat_session")}
    assert _retention_events(pg_db) == 2  # one batch event and the run summary


def test_a_clock_stepped_during_a_run_stops_it_before_the_next_batch(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clocks agree when the run starts; the machine's clock is stepped OFF ahead while the
    first batch runs. That batch commits with its audit event; the next transaction refuses
    before it locks anything, so the second session stays whole and no run summary is written."""
    older, newer = _seed(pg_db, timedelta(days=5), timedelta(days=4))
    clock = _ShiftedClock()
    store = PostgresVisitorRetentionStore(worker, batch_size=1, clock=clock)
    original = store._lock_sessions

    def lock_then_step_the_clock(
        connection: Connection, cutoff: datetime, skip: set[uuid.UUID]
    ) -> list[uuid.UUID]:
        locked = original(connection, cutoff, skip)
        clock.offset = OFF
        return locked

    monkeypatch.setattr(store, "_lock_sessions", lock_then_step_the_clock)
    service = VisitorRetentionService(store, PostgresJobEventLog(worker, clock), clock=clock)
    with pytest.raises(RetentionClockSkewError) as refused:
        service.run(dry_run=False)

    assert refused.value.details["committed_batches"] == 1
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(newer)}
    assert older not in {uuid.UUID(s) for s in _ids(pg_db, "SELECT session_id FROM cii.chat_session")}
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run WHERE session_id = :id", id=newer) == 1
    assert _scalar(
        pg_db, "SELECT count(*) FROM cii.ingestion_event WHERE details->>'scope' = 'batch'"
    ) == 1
    assert _scalar(
        pg_db, "SELECT count(*) FROM cii.ingestion_event WHERE details->>'scope' = 'run'"
    ) == 0


def test_the_worker_job_on_a_fast_machine_fails_without_deleting(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, tmp_path: Path
) -> None:
    """The other apply path: a ``retention_gc`` job with ``"dry_run": false`` on a worker whose
    clock runs ahead fails terminally (not retried) and deletes nothing."""
    _seed(pg_db, ALMOST_THREE_DAYS, FIVE_DAYS)
    settings = Settings.from_env({**BASE_ENV, "CII_WORK_DIR": str(tmp_path)})
    app = build_application(
        settings, overrides=Overrides(database=worker, clock=_ShiftedClock(OFF))
    )
    try:
        runner = Worker(app.jobs, job_handlers(app), worker_id="test-worker", events=app.job_events)
        app.jobs.enqueue(
            JobSpec(job_type=JobType.retention_gc, subject_type=JobSubjectType.global_,
                    requested_by="test", idempotency_key="retention:fast-clock",
                    payload={"dry_run": False})
        )
        run = runner.run_once()
    finally:
        app.close()
    assert run is not None and run.outcome.outcome == "failed"
    assert run.outcome.error is not None
    assert run.outcome.error.code is ErrorCode.STORE_WRITE_FAILED
    assert run.outcome.error.details["failure"] == "clock_skew"
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 2
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 2
    # The worker records the job's failure; retention itself wrote no audit event.
    assert _retention_events(pg_db) == 0
