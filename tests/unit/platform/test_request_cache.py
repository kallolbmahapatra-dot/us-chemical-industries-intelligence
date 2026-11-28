"""Request-scoped memoization: identical read-only lookups run once per request, never across."""

from __future__ import annotations

import pytest

from cii.platform.request_cache import active, memo, request_cache


def test_outside_a_request_every_lookup_runs() -> None:
    calls: list[int] = []
    assert not active()
    for _ in range(3):
        memo("k", lambda: calls.append(1) or "v")
    assert len(calls) == 3


def test_inside_a_request_an_identical_lookup_runs_once_and_ends_with_the_request() -> None:
    calls: list[int] = []
    with request_cache():
        assert active()
        assert [memo("k", lambda: calls.append(1) or "v") for _ in range(5)] == ["v"] * 5
        memo("other", lambda: calls.append(2) or "w")
    assert calls == [1, 2]
    with request_cache():  # a new request starts empty: no cross-request staleness
        memo("k", lambda: calls.append(3) or "v")
    assert calls == [1, 2, 3]


def test_exceptions_are_not_cached_and_lists_are_copies() -> None:
    attempts: list[int] = []

    def flaky() -> list[int]:
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transient")
        return [1, 2]

    with request_cache():
        with pytest.raises(RuntimeError):
            memo("f", flaky)
        first = memo("f", flaky)
        first.append(99)  # a caller changing its list must not change the next caller's
        assert memo("f", flaky) == [1, 2]
    assert len(attempts) == 2


def test_nested_blocks_share_the_outer_request() -> None:
    calls: list[int] = []
    with request_cache():
        memo("k", lambda: calls.append(1) or "v")
        with request_cache():
            memo("k", lambda: calls.append(2) or "v")
    assert calls == [1]
