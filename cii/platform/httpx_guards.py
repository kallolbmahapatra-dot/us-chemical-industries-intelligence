"""Guards shared by the httpx-based provider adapters (IIT chat, Qdrant).

What these guards do, and what they do not
    httpx timeouts bound each network operation (connect, each write, each read), not the request
    as a whole. On top of them this module adds a *deadline check* and a *response size limit*.
    Neither is a strict total deadline, and the measured limits matter:

    * ``stamp_deadline`` (request hook) records ``start + read timeout``. ``response_guard``
      (response hook) compares the clock with it once the response headers have arrived and
      again after every body chunk, and raises ``httpx.ReadTimeout`` when it has passed.
    * Nothing is checked while the headers are still arriving: httpx has no hook for that phase,
      and every header read restarts the per-read timeout. A peer that sends one header byte
      shorter than the read timeout apart can hold the request open far beyond the deadline.
      Measured with ``tests/tools/measure_http_deadlines.py`` (timeout 1.0 s, loopback): a silent
      peer and a stalled TLS handshake end at about 1.0x; a body trickling at 0.9 s per byte ends
      at 1.84x (the deadline plus one blocked read); a header trickle was still running when the
      experiment stopped it at 12x. See the PR #5 verification report, AMB-19.
    * A strict total deadline needs a read timeout that shrinks to the remaining budget, which
      means replacing httpcore's network layer or running a watchdog. That is an architecture
      decision and is deliberately not made here.

Bounded, uncompressed responses
    ``request_identity_encoding`` asks for ``Accept-Encoding: identity`` and ``response_guard``
    refuses any other ``Content-Encoding``, so a small compressed body cannot expand into memory
    (the SDKs read the whole body, and httpx decodes it without a size limit). A declared
    ``Content-Length`` above the limit is refused before reading, and an undeclared or chunked
    body is counted as it streams. A refused response raises ``UnsafeResponse``.

Header-safe credentials
    API keys are sent in HTTP headers. A value with non-ASCII or whitespace characters (for
    example a pasted zero-width space) would make httpx raise ``UnicodeEncodeError`` with the
    full header value attached, so such values are rejected at configuration time.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import httpx

DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
# Request-extension key of the checked deadline (a check point, not a strict total deadline).
_DEADLINE_KEY = "cii.deadline_check"
_clock = time.monotonic  # module attribute so tests can substitute a fake clock
_MAX_CAUSE_DEPTH = 16


class UnsafeResponse(httpx.RequestError):
    """A response CII refuses to read; ``reason`` is ``"too_large"`` or ``"content_encoding"``."""

    def __init__(self, reason: str, request: httpx.Request) -> None:
        super().__init__(f"response refused: {reason}", request=request)
        self.reason = reason


def unsafe_response_in(exc: BaseException) -> UnsafeResponse | None:
    """The ``UnsafeResponse`` in an exception's cause/context chain, if any (SDK wrappers hide it)."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(seen) < _MAX_CAUSE_DEPTH:
        if isinstance(current, UnsafeResponse):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


def header_value_is_safe(value: str) -> bool:
    return bool(value) and value.isascii() and value.isprintable() and not any(
        character.isspace() for character in value
    )


def _deadline_exceeded(request: httpx.Request) -> httpx.ReadTimeout:
    return httpx.ReadTimeout("request deadline exceeded", request=request)


def request_identity_encoding(request: httpx.Request) -> None:
    """Request hook: never ask for a compressed response."""
    request.headers["Accept-Encoding"] = "identity"


def stamp_deadline(request: httpx.Request) -> None:
    """Request hook: record ``now + read timeout`` for the response guard to check."""
    timeout = request.extensions.get("timeout") or {}
    budget = timeout.get("read")
    if isinstance(budget, int | float) and not isinstance(budget, bool):
        request.extensions[_DEADLINE_KEY] = _clock() + float(budget)


class _GuardedStream(httpx.SyncByteStream):
    def __init__(
        self,
        inner: httpx.SyncByteStream,
        deadline: float | None,
        max_bytes: int,
        request: httpx.Request,
    ) -> None:
        self._inner = inner
        self._deadline = deadline
        self._max_bytes = max_bytes
        self._request = request

    def __iter__(self) -> Iterator[bytes]:
        received = 0
        for chunk in self._inner:
            if self._deadline is not None and _clock() > self._deadline:
                raise _deadline_exceeded(self._request)
            received += len(chunk)
            if received > self._max_bytes:
                raise UnsafeResponse("too_large", self._request)
            yield chunk

    def close(self) -> None:
        self._inner.close()


def response_guard(max_body_bytes: int = DEFAULT_MAX_RESPONSE_BYTES) -> Callable[[httpx.Response], None]:
    """Response hook: refuse compressed or oversized bodies and check the deadline (see above)."""
    if max_body_bytes <= 0:
        raise ValueError("max_body_bytes must be positive")

    def guard(response: httpx.Response) -> None:
        request = response.request
        deadline = request.extensions.get(_DEADLINE_KEY)
        if isinstance(deadline, float) and _clock() > deadline:
            raise _deadline_exceeded(request)
        encoding = response.headers.get("content-encoding", "").strip().lower()
        if encoding not in ("", "identity"):
            raise UnsafeResponse("content_encoding", request)
        declared = response.headers.get("content-length", "").strip()
        if declared.isascii() and declared.isdigit() and int(declared) > max_body_bytes:
            raise UnsafeResponse("too_large", request)
        if isinstance(response.stream, httpx.SyncByteStream):
            response.stream = _GuardedStream(
                response.stream,
                deadline if isinstance(deadline, float) else None,
                max_body_bytes,
                request,
            )

    return guard


__all__ = [
    "DEFAULT_MAX_RESPONSE_BYTES",
    "UnsafeResponse",
    "header_value_is_safe",
    "request_identity_encoding",
    "response_guard",
    "stamp_deadline",
    "unsafe_response_in",
]
