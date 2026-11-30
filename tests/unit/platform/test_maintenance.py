"""Maintenance jobs: retention service rules, the daily schedule and cross-service worker liveness."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from cii.contracts.enums import EventStage, EventType, JobStatus, JobType
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import InMemoryJobEventLog
from cii.platform.jobs.heartbeat import Heartbeat
from cii.platform.jobs.heartbeat_store import InMemoryWorkerHeartbeatStore, worker_liveness
from cii.platform.jobs.queue import InMemoryJobQueue
from cii.platform.jobs.scheduler import GC_PRIORITY, MaintenanceScheduler
from cii.platform.retention import (
    ARTIFACT_GC_NEEDS_REVIEW,
    USAGE_EXPORT_NOT_AUTOMATED,
    VISITOR_PERIOD_NOT_CONFIGURED,
    RetentionPolicy,
    RetentionRule,
    RetentionService,
)

NOW = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)


class _Store:
    """Records the cutoffs it was given and returns fixed counts."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, datetime, bool]] = []

    def visitor_records(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        self.calls.append(("visitor", cutoff, dry_run))
        return {"chat_session": 2, "query_run": 3, "query_step": 4, "answer_evidence": 5}

    def sec_request_log(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        self.calls.append(("sec", cutoff, dry_run))
        return {"sec_request_log": 7}

    def ingestion_events(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        self.calls.append(("events", cutoff, dry_run))
        return {"ingestion_event": 11}

    def terminal_jobs(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        self.calls.append(("jobs", cutoff, dry_run))
        return {"ingestion_job": 13}

    def model_usage_past(self, cutoff: datetime) -> dict[str, int]:
        self.calls.append(("usage", cutoff, False))
        return {"model_usage_ledger": 17}


def test_retention_applies_the_sealed_periods_and_records_one_event_per_rule() -> None:
    store, events = _Store(), InMemoryJobEventLog(FixedClock(NOW))
    job_id = uuid4()
    report = RetentionService(store, events, clock=FixedClock(NOW)).run(
        RetentionPolicy(visitor_days=30), job_id=job_id
    )
    cutoffs = {name: cutoff for name, cutoff, _ in store.calls}
    assert cutoffs == {
        "visitor": NOW - timedelta(days=30),
        "sec": NOW - timedelta(days=30),
        "events": NOW - timedelta(days=90),
        "jobs": NOW - timedelta(days=90),
        "usage": NOW - timedelta(days=180),
    }
    recorded = events.for_job(job_id)
    assert len(recorded) == len(RetentionRule) == len(report.outcomes)
    assert all(e.stage is EventStage.gc for e in recorded)
    visitor = next(e for e in recorded if e.details["rule"] == "visitor_records")
    assert visitor.event_type is EventType.succeeded and visitor.details["deleted_query_run"] == 3
    usage = report.outcome(RetentionRule.model_usage_ledger)
    assert not usage.executed and usage.skipped_reason == USAGE_EXPORT_NOT_AUTOMATED
    artifacts = report.outcome(RetentionRule.stored_artifacts)
    assert not artifacts.executed and artifacts.skipped_reason == ARTIFACT_GC_NEEDS_REVIEW


def test_without_the_d24_period_visitor_records_are_not_touched() -> None:
    store, events = _Store(), InMemoryJobEventLog(FixedClock(NOW))
    report = RetentionService(store, events, clock=FixedClock(NOW)).run(
        RetentionPolicy(visitor_days=None)
    )
    assert "visitor" not in {name for name, _, _ in store.calls}
    outcome = report.outcome(RetentionRule.visitor_records)
    assert not outcome.executed and outcome.skipped_reason == VISITOR_PERIOD_NOT_CONFIGURED


def test_a_dry_run_is_passed_through_and_labelled() -> None:
    store, events = _Store(), InMemoryJobEventLog(FixedClock(NOW))
    job_id = uuid4()
    RetentionService(store, events, clock=FixedClock(NOW)).run(
        RetentionPolicy(visitor_days=30), dry_run=True, job_id=job_id
    )
    assert all(dry for name, _, dry in store.calls if name != "usage")
    visitor = next(e for e in events.for_job(job_id) if e.details["rule"] == "visitor_records")
    assert visitor.details["would_delete_chat_session"] == 2 and visitor.details["dry_run"] is True


@pytest.mark.parametrize("days", [0, 366, -1])
def test_the_visitor_period_is_bounded(days: int) -> None:
    with pytest.raises(ValueError):
        RetentionPolicy(visitor_days=days)


# --- schedule ---------------------------------------------------------------------------------


def _eastern(hour: int, minute: int = 0, day: int = 1) -> datetime:
    # 2027-03-01 is in EST (UTC-5).
    return datetime(2027, 3, day, hour + 5, minute, tzinfo=UTC)


def test_retention_is_enqueued_once_per_day_from_07_00_eastern() -> None:
    clock = FixedClock(_eastern(6, 59))
    queue = InMemoryJobQueue(clock)
    scheduler = MaintenanceScheduler(queue, clock=clock)
    assert scheduler.enqueue_due() == []
    clock.set(_eastern(7, 0))
    [ref] = scheduler.enqueue_due()
    assert ref.job_type is JobType.retention_gc and not ref.deduplicated
    assert ref.status is JobStatus.queued
    clock.set(_eastern(18, 0))
    assert scheduler.enqueue_due() == []  # same local day
    clock.set(_eastern(7, 30, day=2))
    assert len(scheduler.enqueue_due()) == 1
    jobs = queue.list_jobs()
    assert len(jobs) == 2 and {job.job_type for job in jobs} == {JobType.retention_gc}
    assert {job.priority for job in jobs} == {GC_PRIORITY}


def test_two_workers_racing_create_one_job_per_day() -> None:
    clock = FixedClock(_eastern(8))
    queue = InMemoryJobQueue(clock)
    [first] = MaintenanceScheduler(queue, clock=clock).enqueue_due()
    [second] = MaintenanceScheduler(queue, clock=clock).enqueue_due()
    assert second.deduplicated and second.job_id == first.job_id


# --- liveness ---------------------------------------------------------------------------------


def test_database_liveness_is_alive_stale_or_never_seen() -> None:
    clock = FixedClock(NOW)
    store = InMemoryWorkerHeartbeatStore(clock)
    assert worker_liveness(store.latest_beat_at, clock=clock).state == "never_seen"
    store.beat("w1", started_at=NOW, app_version="0.1.0")
    assert worker_liveness(store.latest_beat_at, clock=clock).state == "alive"
    clock.advance(timedelta(minutes=4))
    assert worker_liveness(store.latest_beat_at, clock=clock).state == "stale"
    store.remove("w1")
    assert store.latest_beat_at() is None


class _Ticks:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_heartbeat_publishes_only_while_healthy_and_survives_publish_failures(
    tmp_path: Path,
) -> None:
    ticks = _Ticks()
    published: list[float] = []
    beat = Heartbeat(
        None, monotonic=ticks, wall_clock=ticks, stale_after_seconds=60,
        publish=lambda: published.append(ticks.now),
    )
    assert beat.beat() and published == [1000.0]
    ticks.now += 61
    assert beat.beat() is False and published == [1000.0]  # wedged: nothing published

    def failing() -> None:
        raise RuntimeError("database unreachable")

    flaky = Heartbeat(tmp_path / "hb", monotonic=ticks, wall_clock=ticks, publish=failing)
    assert flaky.beat() is True  # the file is still refreshed
    assert (tmp_path / "hb").exists()
