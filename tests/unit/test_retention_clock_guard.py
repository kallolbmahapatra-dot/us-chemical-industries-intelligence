"""The clock-skew guard of visitor-history retention (ADR-0020), without a database.

A fake database answers the statements a run sends before it would lock or count anything, and
records every statement and how each transaction ended. The application clock is a ``FixedClock``
set at a chosen distance from the fake database clock. The same guard against a real PostgreSQL
clock is tested in ``tests/integration/test_visitor_retention_clock_pg.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.platform import retention
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import JobEvent
from cii.platform.retention import (
    MAX_CLOCK_SKEW,
    PostgresVisitorRetentionStore,
    RetentionClockSkewError,
    RetentionCounts,
    VisitorRetentionService,
)

DATABASE_NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
THREE_DAYS = timedelta(days=retention.VISITOR_HISTORY_DAYS)
JUST_OVER = MAX_CLOCK_SKEW + timedelta(milliseconds=1)


class _Result:
    def __init__(self, value: Any) -> None:
        self._value = value

    def scalar_one(self) -> Any:
        return self._value

    def scalars(self) -> Iterator[Any]:
        return iter(self._value)

    def one(self) -> Any:
        return self._value


class _FakeDatabase:
    """One fake connection; nothing is eligible, so an apply ends after its first batch."""

    def __init__(self, database_now: object = DATABASE_NOW) -> None:
        self.database_now = database_now
        self.sent: list[object] = []
        self.transactions: list[str] = []  # "commit" or "rollback", in order

    @contextmanager
    def transaction(self) -> Iterator[_FakeDatabase]:
        try:
            yield self
        except BaseException:
            self.transactions.append("rollback")
            raise
        self.transactions.append("commit")

    def execute(self, statement: object, params: object = None) -> _Result:
        self.sent.append(statement)
        if statement is retention._DATABASE_NOW:
            return _Result(self.database_now)
        if statement is retention._LOCK_SESSIONS:
            return _Result([])
        if statement is retention._COUNT_ELIGIBLE:
            return _Result(SimpleNamespace(sessions=1, retained=2, runs=3, steps=4, evidence=5))
        if statement is retention._READ_COMMITTED or statement is retention._READ_ONLY:
            return _Result(None)
        raise AssertionError(f"unexpected statement: {statement}")


class _Events:
    def __init__(self) -> None:
        self.recorded: list[JobEvent] = []

    def record(self, event: JobEvent) -> None:
        self.recorded.append(event)

    def for_filing(self, filing_id: uuid.UUID, *, limit: int = 100) -> list[JobEvent]:
        return []

    def for_job(self, job_id: uuid.UUID, *, limit: int = 100) -> list[JobEvent]:
        return []


def _service(
    database: _FakeDatabase, skew: timedelta
) -> tuple[VisitorRetentionService, _Events]:
    """A service whose application clock is ``skew`` ahead of the fake database clock."""
    clock = FixedClock(DATABASE_NOW + skew)
    events = _Events()
    store = PostgresVisitorRetentionStore(database, clock=clock)
    return VisitorRetentionService(store, events, clock=clock), events


@pytest.mark.parametrize(
    "skew",
    [timedelta(0), timedelta(seconds=1), timedelta(seconds=59), MAX_CLOCK_SKEW, -MAX_CLOCK_SKEW],
    ids=["equal", "1s-ahead", "59s-ahead", "at-limit-ahead", "at-limit-behind"],
)
def test_an_apply_within_the_limit_goes_ahead_and_reports_the_skew(skew: timedelta) -> None:
    database = _FakeDatabase()
    service, events = _service(database, skew)

    report = service.run(dry_run=False)

    assert report.clock_skew_seconds == skew.total_seconds()
    assert report.max_clock_skew_seconds == MAX_CLOCK_SKEW.total_seconds()
    assert report.cutoff == DATABASE_NOW + skew - THREE_DAYS
    # The clocks are read first, before the batch looks for sessions to lock.
    assert database.sent[:3] == [
        retention._READ_COMMITTED, retention._DATABASE_NOW, retention._LOCK_SESSIONS,
    ]
    assert [event.details["scope"] for event in events.recorded] == ["run"]


@pytest.mark.parametrize(
    "skew",
    [JUST_OVER, timedelta(minutes=10), THREE_DAYS, -JUST_OVER, -timedelta(minutes=10)],
    ids=["just-over-ahead", "10min-ahead", "3d-ahead", "just-over-behind", "10min-behind"],
)
def test_an_apply_beyond_the_limit_refuses_before_locking_anything(skew: timedelta) -> None:
    database = _FakeDatabase()
    service, events = _service(database, skew)

    with pytest.raises(RetentionClockSkewError) as refused:
        service.run(dry_run=False)

    error = refused.value
    assert isinstance(error, StorageError)
    assert error.code is ErrorCode.STORE_WRITE_FAILED and error.retryable is False
    assert error.details == {
        "component": "retention",
        "failure": "clock_skew",
        "clock_skew_seconds": round(skew.total_seconds(), 3),
        "cutoff_lead_seconds": round(skew.total_seconds(), 3),
        "max_clock_skew_seconds": MAX_CLOCK_SKEW.total_seconds(),
        "committed_batches": 0,
    }
    assert f"{skew.total_seconds():+.3f} s" in error.user_message
    # Nothing was locked, counted, deleted or audited, and the transaction rolled back.
    assert database.sent == [retention._READ_COMMITTED, retention._DATABASE_NOW]
    assert database.transactions == ["rollback"]
    assert events.recorded == []


def test_a_preview_reports_any_skew_and_never_refuses() -> None:
    database = _FakeDatabase()
    service, events = _service(database, timedelta(minutes=10))

    report = service.run(dry_run=True)

    assert report.dry_run and report.clock_skew_seconds == 600.0
    assert report.counts == RetentionCounts(
        chat_session=1, query_run=3, query_step=4, answer_evidence=5
    )
    assert report.retained_sessions == 2
    assert database.sent == [
        retention._READ_ONLY, retention._DATABASE_NOW, retention._COUNT_ELIGIBLE,
    ]
    assert database.transactions == ["commit"] and events.recorded == []


def test_the_store_checks_the_cutoff_it_is_given_whatever_clock_produced_it() -> None:
    """The store's own clock agrees with the database, but the cutoff passed in came from a clock
    running ten minutes ahead: refused. A cutoff earlier than the database's deletes less: fine."""
    database = _FakeDatabase()
    store = PostgresVisitorRetentionStore(database, clock=FixedClock(DATABASE_NOW))
    database_cutoff = DATABASE_NOW - THREE_DAYS

    with pytest.raises(RetentionClockSkewError) as refused:
        store.delete(database_cutoff + timedelta(minutes=10))
    assert refused.value.details["failure"] == "cutoff_ahead_of_database"
    assert refused.value.details["clock_skew_seconds"] == 0.0
    assert refused.value.details["cutoff_lead_seconds"] == 600.0
    assert database.sent == [retention._READ_COMMITTED, retention._DATABASE_NOW]

    assert store.delete(database_cutoff + MAX_CLOCK_SKEW).batches == 0
    result = store.delete(database_cutoff - timedelta(days=1))
    assert result.batches == 0 and result.clock_skew == timedelta(0)


@pytest.mark.parametrize(
    "reading", [None, "2026-12-01 12:00:00", datetime(2026, 12, 1, 12, 0)],
    ids=["null", "text", "naive"],
)
def test_an_unreadable_database_clock_refuses_too(reading: object) -> None:
    database = _FakeDatabase(database_now=reading)
    service, events = _service(database, timedelta(0))

    with pytest.raises(StorageError) as refused:
        service.run(dry_run=False)

    assert refused.value.details == {"component": "retention", "failure": "database_clock"}
    assert database.sent == [retention._READ_COMMITTED, retention._DATABASE_NOW]
    assert database.transactions == ["rollback"] and events.recorded == []
