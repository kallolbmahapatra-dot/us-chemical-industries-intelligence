"""The local trace sink: a bounded in-memory buffer and optional JSON lines (L §7.1, ADR-0012).

This is the only sink of this phase. It talks to nothing outside the process: records stay in a
ring buffer, and when the caller supplies a text stream each record is also written to it as one
JSON object per line. No exporter to a third party exists here (D-16 is not decided by this
module).

The sink stores what it is given. It receives ``TraceRecord`` objects from ``TracerFacade``, which
has already applied the schema allowlist, reasoning removal, redaction and the content policy;
used directly, without the facade, it protects nothing.

Bounds: the buffer keeps the newest ``capacity`` records and counts the ones it evicted. The
stream is the caller's: it is never closed here, its size is not limited here, and a failing
write is counted (``write_errors``) instead of raised, so tracing cannot break a request.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime
from typing import Any, Final, TextIO

from cii.observability.api import ContentPolicy, Redactor, TraceRecord
from cii.observability.schema import DEFAULT_TRACE_SCHEMA, TraceSchema
from cii.observability.tracer import TracerFacade

DEFAULT_CAPACITY: Final = 2048


class LocalTraceSink:
    """Ring buffer of the newest ``capacity`` records, optionally mirrored to a text stream."""

    def __init__(self, *, capacity: int = DEFAULT_CAPACITY, stream: TextIO | None = None) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self._records: deque[TraceRecord] = deque(maxlen=capacity)
        self._capacity = capacity
        self._stream = stream
        self._lock = threading.Lock()
        self._evicted = 0
        self._write_errors = 0

    def __repr__(self) -> str:
        return (
            f"LocalTraceSink(capacity={self._capacity}, records={len(self._records)}, "
            f"evicted={self._evicted}, stream={'yes' if self._stream is not None else 'no'})"
        )

    @property
    def local(self) -> bool:
        return True

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def evicted(self) -> int:
        """How many records were pushed out of the buffer by newer ones."""
        return self._evicted

    @property
    def write_errors(self) -> int:
        """How many records could not be written to the stream."""
        return self._write_errors

    def emit(self, record: TraceRecord) -> None:
        with self._lock:
            if len(self._records) == self._capacity:
                self._evicted += 1
            self._records.append(record)
            if self._stream is None:
                return
            try:
                self._stream.write(record.to_json() + "\n")
            except (OSError, ValueError):  # a closed or full stream, or an unserializable record
                self._write_errors += 1

    def flush(self) -> None:
        with self._lock:
            if self._stream is None:
                return
            try:
                self._stream.flush()
            except (OSError, ValueError):
                self._write_errors += 1

    def records(self) -> tuple[TraceRecord, ...]:
        """A snapshot of the buffer, oldest first."""
        with self._lock:
            return tuple(self._records)

    def clear(self) -> None:
        with self._lock:
            self._records.clear()


class LocalTracer(TracerFacade):
    """``TracerFacade`` over a ``LocalTraceSink``: the tracer of this phase.

    ``production`` has no default on purpose: it selects the default content policy (``ids_only``
    in production, ``redacted_truncated`` otherwise) and forbids ``full_local``.
    """

    def __init__(
        self,
        *,
        redactor: Redactor,
        production: bool,
        content_policy: ContentPolicy | None = None,
        capacity: int = DEFAULT_CAPACITY,
        stream: TextIO | None = None,
        schema: TraceSchema = DEFAULT_TRACE_SCHEMA,
        strict: bool = False,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        sink = LocalTraceSink(capacity=capacity, stream=stream)
        optional: dict[str, Any] = {}
        if clock is not None:
            optional["clock"] = clock
        if now is not None:
            optional["now"] = now
        super().__init__(
            sink,
            redactor=redactor,
            production=production,
            content_policy=content_policy,
            schema=schema,
            strict=strict,
            **optional,
        )
        self._local_sink = sink

    @property
    def sink(self) -> LocalTraceSink:
        return self._local_sink

    def records(self) -> tuple[TraceRecord, ...]:
        """A snapshot of the stored records, oldest first."""
        return self._local_sink.records()


__all__ = ["DEFAULT_CAPACITY", "LocalTraceSink", "LocalTracer"]
