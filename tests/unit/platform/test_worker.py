"""Worker loop: one outcome per job, bounded retry with back-off, sanitized failures."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import pytest

from cii.contracts.enums import ErrorCode, EventStage, EventType, JobStatus, JobType
from cii.contracts.errors import SecError, ToolInputError
from cii.contracts.jobs import LeasedJob
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import InMemoryJobEventLog, JobEvent
from cii.platform.jobs.queue import InMemoryJobQueue
from cii.platform.jobs.worker import RETRY_BACKOFF_S, Worker, backoff_seconds
from tests.contract.job_queue_conformance import spec

START = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
SECRET = "handler-secret-DO-NOT-LEAK-7c1d"


def _setup(handler, **spec_kwargs):
    clock = FixedClock(START)
    queue = InMemoryJobQueue(clock)
    events = InMemoryJobEventLog(clock)
    worker = Worker(
        queue, {JobType.submissions_refresh: handler}, worker_id="host:1", events=events
    )
    ref = queue.enqueue(spec(**spec_kwargs))
    return clock, queue, events, worker, ref


def _retryable() -> SecError:
    return SecError(ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="SEC is unavailable.")


def test_backoff_follows_one_five_and_thirty_minutes() -> None:
    assert RETRY_BACKOFF_S == (60, 300, 1800)
    assert [backoff_seconds(n) for n in (1, 2, 3, 4, 9)] == [60, 300, 1800, 1800, 1800]
    with pytest.raises(ValueError):
        backoff_seconds(0)


def test_a_successful_handler_completes_the_job_and_records_an_event() -> None:
    seen: list[LeasedJob] = []
    _clock, queue, events, worker, ref = _setup(seen.append)
    run = worker.run_once()
    assert run is not None and run.outcome.outcome == "succeeded"
    assert seen[0].job_id == ref.job_id and seen[0].attempts == 1
    assert queue.get(ref.job_id).status is JobStatus.succeeded  # type: ignore[union-attr]
    assert [(e.stage, e.event_type) for e in events.events] == [
        (EventStage.discover, EventType.succeeded)
    ]
    assert worker.run_once() is None


def test_a_retryable_error_is_retried_with_backoff_until_attempts_run_out() -> None:
    calls = 0

    def handler(_job: LeasedJob) -> None:
        nonlocal calls
        calls += 1
        raise _retryable()

    clock, queue, events, worker, ref = _setup(handler, max_attempts=3)
    first = worker.run_once()
    assert first is not None and first.outcome.outcome == "retry"
    assert first.outcome.retry_after_s == 60
    assert worker.run_once() is None  # not due yet
    clock.advance(timedelta(seconds=60))
    second = worker.run_once()
    assert second is not None and second.outcome.retry_after_s == 300
    clock.advance(timedelta(seconds=300))
    third = worker.run_once()
    assert third is not None and third.outcome.outcome == "dead_letter"
    view = queue.get(ref.job_id)
    assert view is not None and view.status is JobStatus.dead_letter and view.attempts == 3
    assert view.last_error is not None and view.last_error.code is ErrorCode.SEC_HTTP_5XX
    assert calls == 3
    assert [e.event_type for e in events.events] == [
        EventType.retried, EventType.retried, EventType.failed,
    ]
    assert events.events[-1].details["outcome"] == "dead_letter"


def test_a_permanent_error_fails_the_job_without_retry() -> None:
    def handler(_job: LeasedJob) -> None:
        raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, retryable=False, user_message="No.")

    _clock, queue, _events, worker, ref = _setup(handler)
    run = worker.run_once()
    assert run is not None and run.outcome.outcome == "failed"
    assert queue.get(ref.job_id).status is JobStatus.failed  # type: ignore[union-attr]
    assert worker.run_once() is None


def test_an_unexpected_exception_fails_the_job_with_a_sanitized_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(_job: LeasedJob) -> None:
        raise RuntimeError(f"boom {SECRET}")

    _clock, queue, events, worker, ref = _setup(handler)
    with caplog.at_level(logging.DEBUG):
        run = worker.run_once()
    assert run is not None and run.outcome.outcome == "failed"
    view = queue.get(ref.job_id)
    assert view is not None and view.last_error is not None
    assert view.last_error.code is ErrorCode.TOOL_FAILED
    assert view.last_error.user_message == "The job failed unexpectedly."
    stored = view.model_dump_json() + caplog.text + repr(events.events)
    assert SECRET not in stored
    assert "RuntimeError" in caplog.text  # the type is logged, the message is not


def test_the_worker_keeps_running_after_a_failed_job() -> None:
    outcomes = iter([RuntimeError("first job"), None])

    def handler(_job: LeasedJob) -> None:
        error = next(outcomes)
        if error is not None:
            raise error

    _clock, queue, _events, worker, _ref = _setup(handler)
    queue.enqueue(spec())
    runs = worker.run_until_idle()
    assert [run.outcome.outcome for run in runs] == ["failed", "succeeded"]


def test_jobs_of_other_types_are_left_for_other_workers() -> None:
    clock = FixedClock(START)
    queue = InMemoryJobQueue(clock)
    worker = Worker(queue, {JobType.companyfacts_refresh: lambda _job: None}, worker_id="w")
    queue.enqueue(spec(job_type=JobType.submissions_refresh))
    assert worker.run_once() is None
    assert worker.job_types == frozenset({JobType.companyfacts_refresh})
    assert Worker(queue, {}, worker_id="w").run_once() is None
    with pytest.raises(ValueError):
        Worker(queue, {}, worker_id=" ")


def test_a_crashed_workers_job_is_swept_and_picked_up() -> None:
    clock = FixedClock(START)
    queue = InMemoryJobQueue(clock)
    ref = queue.enqueue(spec())
    queue.lease("crashed:1", lease_s=60)
    clock.advance(timedelta(seconds=120))
    done: list[int] = []
    worker = Worker(queue, {JobType.submissions_refresh: lambda job: done.append(job.attempts)},
                    worker_id="healthy:2")
    run = worker.run_once()
    assert run is not None and run.job.job_id == ref.job_id
    assert done == [2]


def test_event_messages_are_bounded_and_timestamps_must_be_aware() -> None:
    with pytest.raises(ValueError):
        JobEvent(stage=EventStage.fetch, event_type=EventType.failed, message="x" * 2001)
    with pytest.raises(ValueError):
        JobEvent(stage=EventStage.fetch, event_type=EventType.started,
                 occurred_at=datetime(2026, 1, 1))


def test_the_lease_is_renewed_while_a_long_job_runs() -> None:
    # An index build outlives one lease; without renewal another worker's sweep would re-queue it.
    import time as _time

    clock = FixedClock(START)
    queue = InMemoryJobQueue(clock)
    renewals: list[int] = []
    original = queue.heartbeat

    def counting_heartbeat(job_id, worker_id, *, lease_s=300):  # type: ignore[no-untyped-def]
        renewals.append(lease_s)
        original(job_id, worker_id, lease_s=lease_s)

    queue.heartbeat = counting_heartbeat  # type: ignore[method-assign]
    worker = Worker(
        queue,
        {JobType.submissions_refresh: lambda _job: _time.sleep(2.5)},
        worker_id="host:1",
        lease_s=3,  # renewed every second
    )
    ref = queue.enqueue(spec())
    run = worker.run_once()
    assert run is not None and run.outcome.outcome == "succeeded"
    assert len(renewals) >= 2 and set(renewals) == {3}
    view = queue.get(ref.job_id)
    assert view is not None and view.status is JobStatus.succeeded


def test_run_job_runs_only_the_named_job_and_records_its_outcome() -> None:
    seen: list[LeasedJob] = []
    _clock, queue, events, worker, first = _setup(seen.append, priority=10)
    mine = queue.enqueue(spec(priority=200))
    run = worker.run_job(mine.job_id)
    assert run is not None and run.job.job_id == mine.job_id and run.outcome.outcome == "succeeded"
    assert [job.job_id for job in seen] == [mine.job_id]  # the better-priority job was not taken
    assert queue.get(first.job_id).status is JobStatus.queued  # type: ignore[union-attr]
    assert queue.get(mine.job_id).status is JobStatus.succeeded  # type: ignore[union-attr]
    assert len(events.events) == 1
    assert worker.run_job(mine.job_id) is None  # terminal: not run twice


def test_run_job_ignores_unhandled_types_and_retries_with_backoff() -> None:
    _clock, queue, _events, worker, ref = _setup(lambda job: (_ for _ in ()).throw(_retryable()))
    other = queue.enqueue(spec(job_type=JobType.companyfacts_refresh))
    assert worker.run_job(other.job_id) is None  # no handler for this type: left untouched
    assert queue.get(other.job_id).status is JobStatus.queued  # type: ignore[union-attr]
    run = worker.run_job(ref.job_id)
    assert run is not None and run.outcome.outcome == "retry" and run.outcome.retry_after_s == 60
    view = queue.get(ref.job_id)
    assert view is not None and view.status is JobStatus.queued
    assert view.scheduled_at == START + timedelta(seconds=60)
