"""Token bucket, fixed-window limiter and clock (fake time; nothing sleeps for real)."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta, timezone

import pytest

from cii.platform.clock import Clock, FixedClock, SystemClock
from cii.platform.ratelimit import (
    SEC_HARD_CEILING_PER_SECOND,
    FixedWindowLimiter,
    TokenBucket,
)


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def _bucket(rate: float, burst: int) -> tuple[TokenBucket, FakeTime]:
    fake = FakeTime()
    return TokenBucket(rate, burst, clock=fake.clock, sleep=fake.sleep), fake


def test_a_burst_is_served_immediately_and_then_the_rate_applies() -> None:
    bucket, fake = _bucket(5, 5)
    for _ in range(5):
        assert bucket.acquire()
    assert fake.sleeps == []
    assert bucket.acquire()
    assert fake.sleeps == [pytest.approx(0.2)]


def test_the_average_rate_is_never_exceeded() -> None:
    bucket, fake = _bucket(5, 5)
    for _ in range(105):
        bucket.acquire()
    # 5 from the burst, then 100 more at 5 per second need at least 20 seconds.
    assert fake.now == pytest.approx(20.0)
    assert (105 - 5) / fake.now == pytest.approx(5.0)  # sustained rate after the burst


def test_tokens_accumulate_only_up_to_the_burst() -> None:
    bucket, fake = _bucket(5, 5)
    for _ in range(5):
        bucket.acquire()
    fake.now += 3600
    for _ in range(5):
        assert bucket.acquire()
    assert fake.sleeps == []
    bucket.acquire()
    assert len(fake.sleeps) == 1


def test_a_timeout_shorter_than_the_wait_fails_without_sleeping() -> None:
    bucket, fake = _bucket(1, 1)
    assert bucket.acquire()
    assert bucket.acquire(timeout_s=0.5) is False
    assert fake.sleeps == []
    assert bucket.acquire(timeout_s=2.0) is True


def test_the_sec_ceiling_cannot_be_exceeded_by_configuration() -> None:
    assert SEC_HARD_CEILING_PER_SECOND == 9
    TokenBucket(9, 5, hard_ceiling_per_second=SEC_HARD_CEILING_PER_SECOND)
    with pytest.raises(ValueError):
        TokenBucket(10, 5, hard_ceiling_per_second=SEC_HARD_CEILING_PER_SECOND)
    for rate, burst in ((0, 1), (-1, 1), (1, 0)):
        with pytest.raises(ValueError):
            TokenBucket(rate, burst)


def test_many_threads_share_one_bucket_without_exceeding_the_rate() -> None:
    fake = FakeTime()
    lock = threading.Lock()

    def sleep(seconds: float) -> None:
        with lock:
            fake.sleep(seconds)

    bucket = TokenBucket(5, 5, clock=fake.clock, sleep=sleep)
    threads = [threading.Thread(target=lambda: [bucket.acquire() for _ in range(5)]) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert fake.now == pytest.approx(4.0)  # 25 requests: 5 burst + 20 at 5 per second


def test_the_window_limiter_allows_the_limit_and_then_reports_when_to_retry() -> None:
    fake = FakeTime()
    limiter = FixedWindowLimiter(3, 60, clock=fake.clock)
    decisions = [limiter.check("a") for _ in range(3)]
    assert [d.allowed for d in decisions] == [True, True, True]
    assert [d.remaining for d in decisions] == [2, 1, 0]
    fake.now += 10.5
    blocked = limiter.check("a")
    assert blocked.allowed is False and blocked.remaining == 0
    assert blocked.retry_after_s == 50
    assert limiter.check("b").allowed is True  # keys are independent
    fake.now += 50
    assert limiter.check("a").allowed is True


def test_a_blocked_request_does_not_extend_the_window() -> None:
    fake = FakeTime()
    limiter = FixedWindowLimiter(1, 10, clock=fake.clock)
    assert limiter.check("a").allowed
    for _ in range(5):
        fake.now += 1
        assert not limiter.check("a").allowed
    fake.now += 5
    assert limiter.check("a").allowed


def test_cost_larger_than_one_is_counted() -> None:
    limiter = FixedWindowLimiter(5, 60, clock=lambda: 0.0)
    assert limiter.check("a", cost=4).remaining == 1
    assert limiter.check("a", cost=2).allowed is False
    assert limiter.check("a", cost=1).allowed is True
    with pytest.raises(ValueError):
        limiter.check("a", cost=0)


def test_memory_is_bounded_by_dropping_the_least_recently_seen_keys() -> None:
    limiter = FixedWindowLimiter(1, 60, max_keys=3, clock=lambda: 0.0)
    for key in ("a", "b", "c", "d"):
        assert limiter.check(key).allowed
    assert limiter.tracked_keys() == 3
    assert limiter.check("d").allowed is False  # still tracked
    assert limiter.check("a").allowed is True  # forgotten: more permissive, never less


@pytest.mark.parametrize("args", [(0, 60), (1, 0), (1, -5)])
def test_limiter_arguments_are_validated(args: tuple[int, float]) -> None:
    with pytest.raises(ValueError):
        FixedWindowLimiter(*args)
    with pytest.raises(ValueError):
        FixedWindowLimiter(1, 60, max_keys=0)


def test_clocks_are_timezone_aware_utc() -> None:
    assert isinstance(SystemClock(), Clock)
    now = SystemClock().now()
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)
    eastern = timezone(timedelta(hours=-5))
    clock = FixedClock(datetime(2026, 11, 25, 9, 0, tzinfo=eastern))
    assert clock.now() == datetime(2026, 11, 25, 14, 0, tzinfo=UTC)
    clock.advance(timedelta(hours=1))
    assert clock.now().hour == 15
    clock.set(datetime(2027, 1, 1, tzinfo=UTC))
    assert clock.now().year == 2027
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        clock.set(datetime(2026, 1, 1))
