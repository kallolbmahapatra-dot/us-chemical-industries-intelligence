"""Global SEC circuit breaker (G §3.1 step 2, §3.2; ``sec_access_policy`` ``circuit_breaker``).

Rules
    * HTTP 403 opens the breaker (a possible undeclared-tool block).
    * Two HTTP 429 responses within 60 seconds open it.
    * Open means ``open_minutes`` (10) from the opening instant; while open every SEC request is
      refused with ``SEC_CIRCUIT_OPEN`` before anything is sent. It closes by itself afterwards
      (SEC: access resumes after 10 minutes below the threshold) and forgets earlier 429s.

Scope is global: one instance is shared by every client of the process (the single egress
process, ADR-0014). Time comes from an injected ``Clock``. ``on_open`` lets the worker persist the
open-until instant (``worker_heartbeat.sec_breaker_open_until``); the breaker itself keeps no
database state.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from cii.platform.clock import Clock

OPEN_FOR = timedelta(minutes=10)
TOO_MANY_REQUESTS_WINDOW = timedelta(seconds=60)
TOO_MANY_REQUESTS_TO_OPEN = 2


class CircuitBreaker:
    def __init__(
        self,
        clock: Clock,
        *,
        open_for: timedelta = OPEN_FOR,
        window_429: timedelta = TOO_MANY_REQUESTS_WINDOW,
        on_open: Callable[[datetime], None] | None = None,
    ) -> None:
        if open_for <= timedelta(0) or window_429 <= timedelta(0):
            raise ValueError("breaker durations must be positive")
        self._clock = clock
        self._open_for = open_for
        self._window = window_429
        self._on_open = on_open
        self._open_until: datetime | None = None
        self._recent_429: list[datetime] = []
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"CircuitBreaker(open_until={self.open_until()!r})"

    def open_until(self) -> datetime | None:
        """The instant the breaker closes, or ``None`` when it is closed."""
        with self._lock:
            return self._current_open_until(self._clock.now())

    def is_open(self) -> bool:
        return self.open_until() is not None

    def _current_open_until(self, now: datetime) -> datetime | None:
        if self._open_until is not None and now >= self._open_until:
            self._open_until = None
        return self._open_until

    def _open(self, now: datetime) -> None:
        self._open_until = now + self._open_for
        self._recent_429.clear()
        until = self._open_until
        if self._on_open is not None:
            self._on_open(until)

    def record_403(self) -> None:
        with self._lock:
            self._open(self._clock.now())

    def record_429(self) -> bool:
        """Count a 429; returns ``True`` when this one opened the breaker."""
        with self._lock:
            now = self._clock.now()
            self._recent_429 = [at for at in self._recent_429 if now - at < self._window]
            self._recent_429.append(now)
            if len(self._recent_429) >= TOO_MANY_REQUESTS_TO_OPEN:
                self._open(now)
                return True
            return False


__all__ = ["OPEN_FOR", "TOO_MANY_REQUESTS_WINDOW", "CircuitBreaker"]
