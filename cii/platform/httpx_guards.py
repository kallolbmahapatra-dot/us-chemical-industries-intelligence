"""Guards shared by the httpx-based provider adapters (IIT chat, Qdrant).

Total request deadline
    httpx timeouts bound each network operation (connect, each read, each write), not the
    request as a whole: a peer that trickles bytes can keep a request open far beyond the read
    timeout. ``stamp_deadline`` (request hook) records ``start + read timeout`` and
    ``enforce_deadline`` (response hook) fails the request with ``httpx.ReadTimeout`` once that
    deadline passes, checking after the headers and between body chunks. The worst case is
    therefore bounded by the deadline plus one read timeout (a single blocked read).

Header-safe credentials
    API keys are sent in HTTP headers. A value with non-ASCII or whitespace characters (for
    example a pasted zero-width space) would make httpx raise ``UnicodeEncodeError`` with the
    full header value attached, so such values are rejected at configuration time.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import httpx

_DEADLINE_KEY = "cii.total_deadline"
_clock = time.monotonic  # module attribute so tests can substitute a fake clock


def header_value_is_safe(value: str) -> bool:
    return bool(value) and value.isascii() and value.isprintable() and not any(
        character.isspace() for character in value
    )


def _deadline_exceeded(request: httpx.Request) -> httpx.ReadTimeout:
    return httpx.ReadTimeout("total request deadline exceeded", request=request)


def stamp_deadline(request: httpx.Request) -> None:
    timeout = request.extensions.get("timeout") or {}
    budget = timeout.get("read")
    if isinstance(budget, int | float) and not isinstance(budget, bool):
        request.extensions[_DEADLINE_KEY] = _clock() + float(budget)


class _DeadlineStream(httpx.SyncByteStream):
    def __init__(self, inner: httpx.SyncByteStream, deadline: float, request: httpx.Request):
        self._inner = inner
        self._deadline = deadline
        self._request = request

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._inner:
            if _clock() > self._deadline:
                raise _deadline_exceeded(self._request)
            yield chunk

    def close(self) -> None:
        self._inner.close()


def enforce_deadline(response: httpx.Response) -> None:
    deadline = response.request.extensions.get(_DEADLINE_KEY)
    if not isinstance(deadline, float):
        return
    if _clock() > deadline:
        raise _deadline_exceeded(response.request)
    if isinstance(response.stream, httpx.SyncByteStream):
        response.stream = _DeadlineStream(response.stream, deadline, response.request)


__all__ = ["enforce_deadline", "header_value_is_safe", "stamp_deadline"]
