"""The daily SEC monitor's lock (``cii.cli.daily_monitor.DailyLock``) on ``PostgresJobQueue``, as the worker role.

The offline monitor tests run the same lock on the in-memory queue; this checks the SQL path: the never-due lock row,
the lease by id, the run number's idempotency key, crash recovery through the lease sweep, and that a general worker
never takes a lock row.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from cii.cli import daily_monitor as dm
from cii.contracts.enums import JobStatus, JobSubjectType, JobType
from cii.contracts.jobs import JobSpec
from cii.platform.clock import FixedClock
from cii.platform.jobs.queue import PostgresJobQueue
from tests.contract.job_queue_conformance import START
from tests.integration.pg import PgDatabase

DAY = date(2026, 11, 25)


@pytest.fixture
def env(pg_db: PgDatabase) -> Iterator[Any]:
    database = pg_db.database("cii_worker")
    clock = FixedClock(START)
    yield SimpleNamespace(jobs=PostgresJobQueue(database, clock), clock=clock)
    database.dispose()


def lock(env: Any, worker: str, **kwargs: Any) -> dm.DailyLock:
    return dm.DailyLock(env, DAY, worker_id=worker, **kwargs)


def test_one_run_at_a_time_and_a_succeeded_day_is_done(env: Any) -> None:
    first = lock(env, "runner-a")
    state, details = first.acquire()
    assert state == "acquired" and details["run_number"] == 1
    row = env.jobs.get(first.job.job_id)
    assert row.status is JobStatus.running and row.scheduled_at == dm.NEVER_DUE and row.requested_by == dm.LOCK_REQUESTER
    assert lock(env, "runner-b").acquire()[0] == "in_progress"
    assert lock(env, "runner-b", force=True).acquire()[0] == "in_progress"  # force never bypasses the lock
    first.release("succeeded", "done")
    assert lock(env, "runner-b").acquire()[0] == "already_done"
    forced = lock(env, "runner-b", force=True)
    state, details = forced.acquire()
    assert state == "acquired" and details["run_number"] == 2 and details["key"] == "daily-sec-monitor:run:2"
    forced.release("succeeded", "done")


def test_a_failed_or_limited_run_leaves_the_day_open(env: Any) -> None:
    limited = lock(env, "runner-a", full=False)
    assert limited.acquire()[0] == "acquired"
    limited.release("succeeded", "done")
    failed = lock(env, "runner-a")
    assert failed.acquire()[0] == "acquired"
    failed.release("partial", "one issuer failed")
    assert env.jobs.get(failed.job.job_id).status is JobStatus.failed
    again = lock(env, "runner-a")
    assert again.acquire()[0] == "acquired"  # neither the limited nor the partial run completed the day
    again.release("succeeded", "done")


def test_a_crashed_run_is_dead_lettered_after_its_lease_and_the_next_run_proceeds(env: Any) -> None:
    crashed = lock(env, "crashed")
    assert crashed.acquire()[0] == "acquired"
    crashed._stop.set()
    env.clock.advance(timedelta(seconds=dm.LOCK_LEASE_S + 1))
    successor = lock(env, "runner-b")
    assert successor.acquire()[0] == "acquired"
    assert env.jobs.get(crashed.job.job_id).status is JobStatus.dead_letter
    successor.release("succeeded", "done")


def test_a_general_worker_never_takes_a_lock_row(env: Any) -> None:
    visitor = env.jobs.enqueue(JobSpec(job_type=JobType.availability_refresh, subject_type=JobSubjectType.issuer,
                                       subject_key="0000029915", idempotency_key="ui", requested_by="ui:visitor",
                                       priority=10, payload={}))
    held = lock(env, "monitor")
    assert held.acquire()[0] == "acquired"  # the visitor's due, better-priority refresh is not leased or moved
    assert env.jobs.get(visitor.job_id).attempts == 0
    leased = env.jobs.lease("general-worker", job_types={JobType.availability_refresh})
    assert leased is not None and leased.job_id == visitor.job_id
    assert env.jobs.lease("general-worker", job_types={JobType.availability_refresh}) is None
    held.release("succeeded", "done")
