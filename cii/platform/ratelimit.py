"""Rate limiting primitives shared by the SEC connector and the public API.

``TokenBucket``
    A blocking limiter for outbound requests. The SEC connector uses one shared bucket for every
    SEC request in the process (spec ``sec_access_policy``: 5 requests per second by default, a
    configuration hard ceiling of 9, below the SEC's stated maximum of 10). The bucket never
    lets more than ``burst`` requests start at once and never exceeds ``rate`` on average.

``FixedWindowLimiter``
    A non-blocking limiter for inbound requests, keyed by an opaque client reference. It answers
    "may this caller proceed, and if not, when" and never sleeps. Memory is bounded: the least
    recently seen keys are dropped when ``max_keys`` is reached, which can only make the limiter
    more permissive for a key that had been idle longest, never less.

Both are in-process and thread-safe. Neither coordinates across processes: a deployment with
several processes multiplies the effective limit, and the SEC egress lock (ADR-0014) is what
keeps SEC traffic in a single process.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

SEC_HARD_CEILING_PER_SECOND = 9  # sec_access_policy: never configure more than this


class TokenBucket:
    """Blocking token bucket: ``rate`` tokens per second, at most ``burst`` stored."""

    def __init__(
        self,
        rate_per_second: float,
        burst: int,
        *,
        hard_ceiling_per_second: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate_per_second must be positive")
        if burst < 1:
            raise ValueError("burst must be at least 1")
        if hard_ceiling_per_second is not None and rate_per_second > hard_ceiling_per_second:
            raise ValueError("rate_per_second exceeds the hard ceiling")
        self._rate = float(rate_per_second)
        self._burst = burst
        self._clock = clock
        self._sleep = sleep
        self._tokens = float(burst)
        self._updated = clock()
        self._lock = threading.Lock()

    @property
    def rate_per_second(self) -> float:
        return self._rate

    @property
    def burst(self) -> int:
        return self._burst

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._updated)
        self._updated = now
        self._tokens = min(float(self._burst), self._tokens + elapsed * self._rate)

    def acquire(self, timeout_s: float | None = None) -> bool:
        """Take one token, waiting if necessary. ``False`` if it cannot be had within the timeout.

        The lock is held while waiting, so waiters are served one at a time and the average rate
        holds for any number of threads.
        """
        with self._lock:
            self._refill()
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return True
            wait = (1.0 - self._tokens) / self._rate
            if timeout_s is not None and wait > timeout_s:
                return False
            self._sleep(wait)
            self._refill()
            # The token that accrued during the wait is the one being taken. If the clock moved
            # less than the sleep asked for, the balance is clamped at zero (never negative).
            self._tokens = max(0.0, self._tokens - 1.0)
            return True


@dataclass(frozen=True, slots=True)
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after_s: int  # whole seconds until the window resets; 0 when allowed


class FixedWindowLimiter:
    """At most ``limit`` events per ``window_s`` seconds for each key."""

    def __init__(
        self,
        limit: int,
        window_s: float,
        *,
        max_keys: int = 50_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        if window_s <= 0:
            raise ValueError("window_s must be positive")
        if max_keys < 1:
            raise ValueError("max_keys must be at least 1")
        self._limit = limit
        self._window_s = float(window_s)
        self._max_keys = max_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: OrderedDict[str, tuple[float, int]] = OrderedDict()

    @property
    def limit(self) -> int:
        return self._limit

    def check(self, key: str, *, cost: int = 1) -> RateDecision:
        """Count ``cost`` events for ``key`` if they fit in its current window."""
        if cost < 1:
            raise ValueError("cost must be at least 1")
        now = self._clock()
        with self._lock:
            started, used = self._windows.get(key, (now, 0))
            if now - started >= self._window_s:
                started, used = now, 0
            if used + cost > self._limit:
                self._windows[key] = (started, used)
                self._windows.move_to_end(key)
                remaining_s = max(0.0, self._window_s - (now - started))
                return RateDecision(
                    allowed=False,
                    limit=self._limit,
                    remaining=max(0, self._limit - used),
                    retry_after_s=max(1, int(remaining_s) + (remaining_s % 1 > 0)),
                )
            used += cost
            self._windows[key] = (started, used)
            self._windows.move_to_end(key)
            while len(self._windows) > self._max_keys:
                self._windows.popitem(last=False)
            return RateDecision(
                allowed=True, limit=self._limit, remaining=self._limit - used, retry_after_s=0
            )

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._windows)


__all__ = ["SEC_HARD_CEILING_PER_SECOND", "FixedWindowLimiter", "RateDecision", "TokenBucket"]
