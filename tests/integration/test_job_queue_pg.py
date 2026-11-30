"""``PostgresJobQueue`` against the shared conformance suite, as the real database roles."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from cii.contracts.enums import ErrorCode, EventStage, EventType, JobStatus, JobType
from cii.contracts.errors import StorageError
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import JobEvent, PostgresJobEventLog
from cii.platform.jobs.queue import JobQueue, PostgresJobQueue
from tests.contract.job_queue_conformance import START, JobQueueConformance, spec
from tests.integration.pg import PgDatabase


class TestPostgresJobQueue(JobQueueConformance):
    @pytest.fixture(autouse=True)
    def _database(self, pg_db: PgDatabase) -> Iterator[None]:
        self._db = pg_db.database("cii_worker")
        yield
        self._db.dispose()

    def make_queue(self, clock: FixedClock) -> JobQueue:
        return PostgresJobQueue(self._db, clock)


def test_the_ui_role_may_enqueue_only_refresh_jobs(pg_db: PgDatabase) -> None:
    """E §3.13 policy p_app_enqueue: the UI role inserts availability/submissions refreshes only."""
    database = pg_db.database("cii_app")
    try:
        queue = PostgresJobQueue(database, FixedClock(START))
        allowed = queue.enqueue(spec(job_type=JobType.submissions_refresh, requested_by="ui:abc"))
        assert allowed.status is JobStatus.queued
        with pytest.raises(StorageError) as excinfo:
            queue.enqueue(spec(job_type=JobType.companyfacts_refresh, requested_by="ui:abc"))
        assert excinfo.value.code is ErrorCode.STORE_WRITE_FAILED
        assert excinfo.value.details["sqlstate"] == "42501"
        # ... and it cannot lease or complete jobs (no UPDATE privilege).
        with pytest.raises(StorageError):
            queue.lease("ui-as-worker")
    finally:
        database.dispose()


def test_events_are_appended_and_read_back_newest_first(pg_db: PgDatabase) -> None:
    database = pg_db.database("cii_worker")
    try:
        clock = FixedClock(START)
        queue = PostgresJobQueue(database, clock)
        log = PostgresJobEventLog(database, clock)
        job = queue.enqueue(spec())
        log.record(JobEvent(stage=EventStage.discover, event_type=EventType.started, job_id=job.job_id))
        log.record(
            JobEvent(
                stage=EventStage.discover,
                event_type=EventType.failed,
                job_id=job.job_id,
                error_code=ErrorCode.SEC_HTTP_5XX,
                retryable=True,
                message="SEC is unavailable.",
                details={"attempt": 1},
                occurred_at=datetime(2026, 11, 25, 12, 5, tzinfo=UTC),
            )
        )
        events = log.for_job(job.job_id)
        assert [event.event_type for event in events] == [EventType.failed, EventType.started]
        assert events[0].error_code is ErrorCode.SEC_HTTP_5XX and events[0].details == {"attempt": 1}
        assert events[1].occurred_at == START
        assert log.for_job(uuid4()) == []
    finally:
        database.dispose()
