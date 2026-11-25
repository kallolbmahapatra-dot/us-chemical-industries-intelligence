"""``Clock`` port (F §3): timezone-aware UTC time, replaceable by a fake in tests.

Conventions §4: stored timestamps are ``timestamptz`` written in UTC, and Python uses
timezone-aware ``datetime`` values only. Code that needs "now" takes a ``Clock`` instead of
calling ``datetime.now`` so that time-dependent rules (availability windows, staleness, leases,
rate limits) are testable with fixed instants.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    """The real clock: the current instant in UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """A settable clock for tests and replays; refuses naive datetimes."""

    def __init__(self, instant: datetime) -> None:
        self._instant = _aware(instant)

    def now(self) -> datetime:
        return self._instant

    def set(self, instant: datetime) -> None:
        self._instant = _aware(instant)

    def advance(self, delta: timedelta) -> None:
        self._instant = self._instant + delta


def _aware(instant: datetime) -> datetime:
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("a clock instant must be timezone-aware")
    return instant.astimezone(UTC)


__all__ = ["Clock", "FixedClock", "SystemClock"]
