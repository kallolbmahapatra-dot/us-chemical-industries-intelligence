"""Append-only job and pipeline events (table ``cii.ingestion_event``, E §3.2; F §6 rule 2).

Every job outcome and every pipeline stage transition writes one event. Events are the audit
trail of ingestion: what ran, for which issuer/filing/artifact, and how it ended. ``message`` and
``details`` are written as given, so callers pass only redacted, human-readable text and short
scalar details (never credentials, headers, URLs with user information or response bodies).
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode, EventStage, EventType
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase

MAX_MESSAGE_CHARS = 2000  # ingestion_event.message CHECK


@dataclass(frozen=True, slots=True)
class JobEvent:
    stage: EventStage
    event_type: EventType
    job_id: UUID | None = None
    issuer_id: UUID | None = None
    filing_id: UUID | None = None
    artifact_id: UUID | None = None
    error_code: ErrorCode | None = None
    retryable: bool | None = None
    message: str | None = None
    details: dict[str, JsonScalar] = field(default_factory=dict)
    occurred_at: datetime | None = None  # None = the log's clock

    def __post_init__(self) -> None:
        if self.message is not None and len(self.message) > MAX_MESSAGE_CHARS:
            raise ValueError(f"an event message is at most {MAX_MESSAGE_CHARS} characters")
        if self.occurred_at is not None and self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must be timezone-aware")


@runtime_checkable
class JobEventLog(Protocol):
    def record(self, event: JobEvent) -> None: ...

    def for_filing(self, filing_id: UUID, *, limit: int = 100) -> list[JobEvent]: ...

    def for_job(self, job_id: UUID, *, limit: int = 100) -> list[JobEvent]: ...


class InMemoryJobEventLog:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or SystemClock()
        self._lock = threading.Lock()
        self._events: list[JobEvent] = []

    def record(self, event: JobEvent) -> None:
        stamped = (
            event
            if event.occurred_at is not None
            else JobEvent(
                stage=event.stage,
                event_type=event.event_type,
                job_id=event.job_id,
                issuer_id=event.issuer_id,
                filing_id=event.filing_id,
                artifact_id=event.artifact_id,
                error_code=event.error_code,
                retryable=event.retryable,
                message=event.message,
                details=dict(event.details),
                occurred_at=self._clock.now(),
            )
        )
        with self._lock:
            self._events.append(stamped)

    def _select(self, limit: int, **match: UUID) -> list[JobEvent]:
        with self._lock:
            matching = [
                event
                for event in self._events
                if all(getattr(event, key) == value for key, value in match.items())
            ]
        return list(reversed(matching))[:limit]

    def for_filing(self, filing_id: UUID, *, limit: int = 100) -> list[JobEvent]:
        return self._select(limit, filing_id=filing_id)

    def for_job(self, job_id: UUID, *, limit: int = 100) -> list[JobEvent]:
        return self._select(limit, job_id=job_id)

    @property
    def events(self) -> list[JobEvent]:
        with self._lock:
            return list(self._events)


_EVENT_COLUMNS = (
    "occurred_at, job_id, issuer_id, filing_id, artifact_id, stage, event_type, error_code, "
    "retryable, message, details"
)


def insert_event(connection: Connection, event: JobEvent, *, occurred_at: datetime) -> None:
    """Write one event on the caller's open connection, inside the caller's transaction.

    For writes that must commit or roll back together with their audit row (the visitor-history
    retention of ADR-0020: a deletion batch and its audit event are one transaction).
    ``PostgresJobEventLog.record`` runs the same statement in a transaction of its own.
    """
    connection.execute(
        text(
            f"INSERT INTO cii.ingestion_event ({_EVENT_COLUMNS}) VALUES (:occurred_at, "
            ":job_id, :issuer_id, :filing_id, :artifact_id, :stage, :event_type, "
            ":error_code, :retryable, :message, CAST(:details AS jsonb))"
        ),
        {
            "occurred_at": event.occurred_at or occurred_at,
            "job_id": event.job_id,
            "issuer_id": event.issuer_id,
            "filing_id": event.filing_id,
            "artifact_id": event.artifact_id,
            "stage": event.stage.value,
            "event_type": event.event_type.value,
            "error_code": event.error_code.value if event.error_code else None,
            "retryable": event.retryable,
            "message": event.message,
            "details": json.dumps(event.details, sort_keys=True),
        },
    )


class PostgresJobEventLog:
    def __init__(self, database: TransactionalDatabase, clock: Clock | None = None) -> None:
        self._database = database
        self._clock = clock or SystemClock()

    def record(self, event: JobEvent) -> None:
        with self._database.transaction() as connection:
            insert_event(connection, event, occurred_at=self._clock.now())

    def _select(self, column: str, value: UUID, limit: int) -> list[JobEvent]:
        if column not in ("filing_id", "job_id"):  # constants only; never caller text
            raise ValueError("unsupported event filter")
        with self._database.transaction() as connection:
            rows = connection.execute(
                text(
                    f"SELECT {_EVENT_COLUMNS} FROM cii.ingestion_event WHERE {column} = :value "
                    "ORDER BY occurred_at DESC, event_id DESC LIMIT :limit"
                ),
                {"value": value, "limit": limit},
            ).all()
        return [
            JobEvent(
                stage=EventStage(row.stage),
                event_type=EventType(row.event_type),
                job_id=row.job_id,
                issuer_id=row.issuer_id,
                filing_id=row.filing_id,
                artifact_id=row.artifact_id,
                error_code=ErrorCode(row.error_code) if row.error_code else None,
                retryable=row.retryable,
                message=row.message,
                details=dict(row.details),
                occurred_at=row.occurred_at,
            )
            for row in rows
        ]

    def for_filing(self, filing_id: UUID, *, limit: int = 100) -> list[JobEvent]:
        return self._select("filing_id", filing_id, limit)

    def for_job(self, job_id: UUID, *, limit: int = 100) -> list[JobEvent]:
        return self._select("job_id", job_id, limit)


__all__ = [
    "MAX_MESSAGE_CHARS",
    "InMemoryJobEventLog",
    "JobEvent",
    "JobEventLog",
    "PostgresJobEventLog",
    "insert_event",
]
