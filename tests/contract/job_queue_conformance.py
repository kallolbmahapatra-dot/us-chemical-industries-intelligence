"""One behavioural suite for every ``JobQueue`` implementation (F §3; G §11).

Subclasses provide ``make_queue(clock)``. The in-memory implementation runs in the default suite
(``tests/contract/test_job_queue_conformance.py``); PostgreSQL runs the same tests under
``tests/integration`` as the worker role.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from cii.contracts.enums import ErrorCode, JobStatus, JobSubjectType, JobType
from cii.contracts.errors import ErrorPayload, StorageError
from cii.contracts.jobs import JobOutcome, JobSpec
from cii.platform.clock import FixedClock
from cii.platform.jobs.queue import JobQueue

START = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
CIK = "0000029915"


def spec(
    *,
    job_type: JobType = JobType.submissions_refresh,
    key: str | None = None,
    priority: int = 100,
    max_attempts: int = 3,
    requested_by: str = "scheduler",
    scheduled_at: datetime | None = None,
) -> JobSpec:
    payloads = {
        JobType.submissions_refresh: {"cik": CIK},
        JobType.availability_refresh: {},
        JobType.companyfacts_refresh: {"cik": CIK},
    }
    return JobSpec(
        job_type=job_type,
        subject_type=JobSubjectType.issuer,
        subject_key=CIK,
        priority=priority,
        max_attempts=max_attempts,
        idempotency_key=key,
        requested_by=requested_by,
        scheduled_at=scheduled_at,
        payload=payloads[job_type],
    )


ERROR = ErrorPayload(
    code=ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="SEC is unavailable.",
    details={"failure": "unavailable"},
)


class JobQueueConformance:
    """Mixin: define ``make_queue`` in the subclass (a pytest class without ``__init__``)."""

    def make_queue(self, clock: FixedClock) -> JobQueue:  # pragma: no cover - overridden
        raise NotImplementedError

    @pytest.fixture
    def clock(self) -> FixedClock:
        return FixedClock(START)

    @pytest.fixture
    def queue(self, clock: FixedClock) -> JobQueue:
        return self.make_queue(clock)

    def test_enqueue_creates_a_queued_job(self, queue: JobQueue) -> None:
        ref = queue.enqueue(spec())
        assert ref.status is JobStatus.queued and ref.deduplicated is False
        assert ref.enqueued_at == START
        view = queue.get(ref.job_id)
        assert view is not None
        assert (view.status, view.attempts, view.max_attempts) == (JobStatus.queued, 0, 3)
        assert view.requested_by == "scheduler" and view.subject_key == CIK
        assert view.started_at is None and view.finished_at is None and view.last_error is None

    def test_enqueue_is_idempotent_by_key(self, queue: JobQueue) -> None:
        first = queue.enqueue(spec(key="submissions:0000029915:2026-11-25"))
        second = queue.enqueue(spec(key="submissions:0000029915:2026-11-25"))
        assert second.job_id == first.job_id
        assert second.deduplicated is True and first.deduplicated is False
        other = queue.enqueue(spec(key="submissions:0000029915:2026-11-26"))
        assert other.job_id != first.job_id
        assert len(queue.list_jobs()) == 2

    def test_jobs_without_a_key_are_never_deduplicated(self, queue: JobQueue) -> None:
        assert queue.enqueue(spec()).job_id != queue.enqueue(spec()).job_id

    def test_a_deduplicated_request_reports_the_existing_status(self, queue: JobQueue) -> None:
        first = queue.enqueue(spec(key="k"))
        queue.lease("w1")
        again = queue.enqueue(spec(key="k"))
        assert again.job_id == first.job_id and again.status is JobStatus.running

    def test_lease_takes_priority_then_schedule_order(self, queue: JobQueue, clock: FixedClock) -> None:
        late = queue.enqueue(spec(priority=100))
        clock.advance(timedelta(seconds=1))
        batch = queue.enqueue(spec(priority=200))
        clock.advance(timedelta(seconds=1))
        user = queue.enqueue(spec(priority=10))
        order = [queue.lease("w1").job_id for _ in range(3)]  # type: ignore[union-attr]
        assert order == [user.job_id, late.job_id, batch.job_id]
        assert queue.lease("w1") is None

    def test_a_job_is_not_leased_before_its_scheduled_time(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        ref = queue.enqueue(spec(scheduled_at=START + timedelta(minutes=10)))
        assert queue.lease("w1") is None
        clock.advance(timedelta(minutes=10))
        leased = queue.lease("w1")
        assert leased is not None and leased.job_id == ref.job_id

    def test_lease_counts_the_attempt_and_sets_the_lease(self, queue: JobQueue) -> None:
        ref = queue.enqueue(spec())
        leased = queue.lease("worker-a", lease_s=120)
        assert leased is not None
        assert (leased.job_id, leased.attempts, leased.lease_owner) == (ref.job_id, 1, "worker-a")
        assert leased.lease_expires_at == START + timedelta(seconds=120)
        assert leased.typed_payload().cik == CIK  # type: ignore[attr-defined]
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.running and view.started_at == START

    def test_a_leased_job_is_not_handed_to_a_second_worker(self, queue: JobQueue) -> None:
        queue.enqueue(spec())
        assert queue.lease("w1") is not None
        assert queue.lease("w2") is None

    def test_lease_can_be_restricted_to_job_types(self, queue: JobQueue) -> None:
        queue.enqueue(spec(job_type=JobType.submissions_refresh))
        facts = queue.enqueue(spec(job_type=JobType.companyfacts_refresh))
        leased = queue.lease("w1", job_types={JobType.companyfacts_refresh})
        assert leased is not None and leased.job_id == facts.job_id
        assert queue.lease("w1", job_types={JobType.companyfacts_refresh}) is None

    def test_lease_job_takes_the_named_job_whatever_its_schedule(self, queue: JobQueue) -> None:
        first = queue.enqueue(spec(priority=10))
        never_due = queue.enqueue(spec(scheduled_at=START + timedelta(days=365_000)))
        leased = queue.lease_job(never_due.job_id, "w1", lease_s=120)
        assert leased is not None and (leased.job_id, leased.attempts) == (never_due.job_id, 1)
        assert leased.lease_owner == "w1" and leased.lease_expires_at == START + timedelta(seconds=120)
        view = queue.get(never_due.job_id)
        assert view is not None and view.status is JobStatus.running
        untouched = queue.get(first.job_id)
        assert untouched is not None and untouched.status is JobStatus.queued  # nothing else leased

    def test_a_job_not_due_is_never_handed_out_by_lease(self, queue: JobQueue) -> None:
        queue.enqueue(spec(scheduled_at=START + timedelta(days=365_000)))
        assert queue.lease("w1") is None

    def test_lease_job_takes_a_job_at_most_once_and_only_while_queued(
        self, queue: JobQueue
    ) -> None:
        ref = queue.enqueue(spec())
        assert queue.lease_job(ref.job_id, "w1") is not None
        assert queue.lease_job(ref.job_id, "w2") is None  # running: not handed out again
        queue.complete(ref.job_id, JobOutcome(outcome="succeeded"), worker_id="w1")
        assert queue.lease_job(ref.job_id, "w2") is None  # terminal
        assert queue.lease_job(uuid4(), "w1") is None  # unknown

    def test_a_narrowed_sweep_recovers_only_the_named_requester_or_jobs(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        mine = queue.enqueue(spec(requested_by="daily-monitor:lock"))
        theirs = queue.enqueue(spec(requested_by="cli:operator"))
        named = queue.enqueue(spec(requested_by="cli:operator"))
        for ref in (mine, theirs, named):
            assert queue.lease_job(ref.job_id, "w1", lease_s=60) is not None
        clock.advance(timedelta(seconds=61))
        assert queue.sweep_expired(requested_by="daily-monitor:lock") == 1
        assert queue.sweep_expired(job_ids=[named.job_id]) == 1
        statuses = {ref.job_id: queue.get(ref.job_id).status for ref in (mine, theirs, named)}  # type: ignore[union-attr]
        assert statuses == {mine.job_id: JobStatus.queued, theirs.job_id: JobStatus.running, named.job_id: JobStatus.queued}
        assert queue.sweep_expired() == 1  # unnarrowed: the remaining expired job

    def test_success_is_terminal(self, queue: JobQueue, clock: FixedClock) -> None:
        ref = queue.enqueue(spec())
        queue.lease("w1")
        clock.advance(timedelta(seconds=30))
        queue.complete(ref.job_id, JobOutcome(outcome="succeeded"), worker_id="w1")
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.succeeded
        assert view.finished_at == START + timedelta(seconds=30)
        assert queue.lease("w1") is None

    def test_retry_requeues_after_the_backoff_and_keeps_the_error(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        ref = queue.enqueue(spec())
        queue.lease("w1")
        queue.complete(
            ref.job_id, JobOutcome(outcome="retry", error=ERROR, retry_after_s=60), worker_id="w1"
        )
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.queued
        assert view.last_error == ERROR and view.finished_at is None
        assert queue.lease("w1") is None
        clock.advance(timedelta(seconds=60))
        again = queue.lease("w1")
        assert again is not None and again.attempts == 2

    @pytest.mark.parametrize(
        ("outcome", "status"),
        [("failed", JobStatus.failed), ("dead_letter", JobStatus.dead_letter)],
    )
    def test_failure_outcomes_are_terminal(
        self, queue: JobQueue, outcome: str, status: JobStatus
    ) -> None:
        ref = queue.enqueue(spec())
        queue.lease("w1")
        queue.complete(ref.job_id, JobOutcome(outcome=outcome, error=ERROR), worker_id="w1")
        view = queue.get(ref.job_id)
        assert view is not None and view.status is status and view.last_error == ERROR
        assert view.finished_at is not None

    def test_only_the_lease_holder_may_complete_or_heartbeat(self, queue: JobQueue) -> None:
        ref = queue.enqueue(spec())
        queue.lease("w1")
        for action in (
            lambda: queue.complete(ref.job_id, JobOutcome(outcome="succeeded"), worker_id="w2"),
            lambda: queue.heartbeat(ref.job_id, "w2"),
        ):
            with pytest.raises(StorageError) as excinfo:
                action()
            assert excinfo.value.details["failure"] == "lease_lost"
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.running

    def test_a_job_that_is_not_running_cannot_be_completed(self, queue: JobQueue) -> None:
        ref = queue.enqueue(spec())
        with pytest.raises(StorageError) as excinfo:
            queue.complete(ref.job_id, JobOutcome(outcome="succeeded"))
        assert excinfo.value.details["failure"] == "lease_lost"
        with pytest.raises(StorageError) as excinfo:
            queue.complete(uuid4(), JobOutcome(outcome="succeeded"))
        assert excinfo.value.code is ErrorCode.STORE_NOT_FOUND

    def test_heartbeat_extends_the_lease(self, queue: JobQueue, clock: FixedClock) -> None:
        ref = queue.enqueue(spec())
        queue.lease("w1", lease_s=60)
        clock.advance(timedelta(seconds=50))
        queue.heartbeat(ref.job_id, "w1", lease_s=60)
        clock.advance(timedelta(seconds=50))
        assert queue.sweep_expired() == 0
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.running

    def test_an_expired_lease_returns_the_job_to_the_queue(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        ref = queue.enqueue(spec(max_attempts=2))
        queue.lease("crashed-worker", lease_s=60)
        clock.advance(timedelta(seconds=59))
        assert queue.sweep_expired() == 0
        clock.advance(timedelta(seconds=2))
        assert queue.sweep_expired() == 1
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.queued and view.attempts == 1
        again = queue.lease("w2", lease_s=60)
        assert again is not None and again.attempts == 2

    def test_an_expired_lease_on_the_last_attempt_is_dead_lettered(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        ref = queue.enqueue(spec(max_attempts=1))
        queue.lease("crashed-worker", lease_s=60)
        clock.advance(timedelta(seconds=61))
        assert queue.sweep_expired() == 1
        view = queue.get(ref.job_id)
        assert view is not None and view.status is JobStatus.dead_letter
        assert view.finished_at is not None
        assert queue.lease("w2") is None

    def test_listing_filters_by_requester_and_ids_newest_first(
        self, queue: JobQueue, clock: FixedClock
    ) -> None:
        first = queue.enqueue(spec(requested_by="ui:aaaa"))
        clock.advance(timedelta(seconds=1))
        second = queue.enqueue(spec(requested_by="ui:aaaa"))
        clock.advance(timedelta(seconds=1))
        other = queue.enqueue(spec(requested_by="ui:bbbb"))
        mine = queue.list_jobs(requested_by="ui:aaaa")
        assert [view.job_id for view in mine] == [second.job_id, first.job_id]
        assert [view.job_id for view in queue.list_jobs(job_ids=[other.job_id])] == [other.job_id]
        assert queue.list_jobs(requested_by="ui:aaaa", job_ids=[other.job_id]) == []
        assert len(queue.list_jobs(limit=2)) == 2
        assert [view.job_id for view in queue.list_jobs(limit=2, offset=2)] == [first.job_id]

    def test_unknown_job_lookup_returns_none(self, queue: JobQueue) -> None:
        assert queue.get(uuid4()) is None

    @pytest.mark.parametrize("lease_s", [0, -1, 3601])
    def test_lease_duration_is_bounded(self, queue: JobQueue, lease_s: int) -> None:
        queue.enqueue(spec())
        with pytest.raises(ValueError):
            queue.lease("w1", lease_s=lease_s)
