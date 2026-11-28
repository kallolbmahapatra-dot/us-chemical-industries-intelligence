"""Request-scoped memoization of read-only lookups in the finance path (Fix 6: performance).

The Financial analysis page asks for every catalogue metric over five fiscal periods: about 125
calculations per request. Profiling (2026-11-28, Dow Inc.) showed they need only five distinct
periods and a few dozen distinct fact sets, yet each calculation re-resolved its fiscal period
(~250 filing-registry queries), re-ran identical Company Facts queries (546), re-read the issuer's
catalogue entry (125 reads of the catalogue view) and re-fetched filings for provenance: ~2,000
queries, 25-40 s on the 0.15-CPU instance.

``request_cache()`` opens a cache for the duration of one request (a context variable, so it is
per thread/task and never shared between requests). ``memo(key, compute)`` returns the cached value
of an identical lookup made earlier in the same request, or computes it. Outside a
``request_cache()`` block it simply calls ``compute``: workers, ingestion and every write path are
unaffected, and there is no cross-request staleness. Exceptions are never cached. Lists are
returned as copies so a caller cannot change another caller's result.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, cast

_CACHE: ContextVar[dict[Hashable, Any] | None] = ContextVar("cii_finance_request_cache", default=None)


@contextmanager
def request_cache() -> Iterator[dict[Hashable, Any]]:
    """Memoize read-only finance lookups until the block ends (nested blocks reuse the outer one)."""
    existing = _CACHE.get()
    if existing is not None:
        yield existing
        return
    store: dict[Hashable, Any] = {}
    token = _CACHE.set(store)
    try:
        yield store
    finally:
        _CACHE.reset(token)


def memo[T](key: Hashable, compute: Callable[[], T]) -> T:
    store = _CACHE.get()
    if store is None:
        return compute()
    if key not in store:
        store[key] = compute()
    value = store[key]
    return cast(T, list(value)) if isinstance(value, list) else cast(T, value)


def active() -> bool:
    return _CACHE.get() is not None


__all__ = ["active", "memo", "request_cache"]
