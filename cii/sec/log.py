"""``SecRequestLog`` port: one row per SEC request attempt (G §3.1 step 7; ``cii.sec_request_log``).

What is recorded: method, host, URL path (no query; SEC URLs carry none), purpose, attempt number,
HTTP status, outcome (``SecRequestOutcome``), whether conditional headers were sent, decoded body
bytes and duration. Never recorded: headers (the User-Agent included), bodies, error texts.

``InMemorySecRequestLog`` serves unit tests and the offline composition; ``PostgresSecRequestLog``
appends to ``cii.sec_request_log`` (DDL ``0002_platform.sql``) with bound parameters inside
``TransactionalDatabase.transaction()``. The table belongs to the SEC connector (one writer).
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from pydantic import AwareDatetime, Field
from sqlalchemy import text

from cii.contracts.base import ContractModel
from cii.contracts.enums import HttpMethod, SecHost, SecRequestOutcome, SecRequestPurpose
from cii.platform.db import TransactionalDatabase


class SecRequestRecord(ContractModel):
    """One row of ``cii.sec_request_log``."""

    requested_at: AwareDatetime
    method: HttpMethod = HttpMethod.GET
    host: SecHost
    path: str = Field(pattern=r"^/[A-Za-z0-9._\-/]*$", max_length=2048)
    purpose: SecRequestPurpose
    attempt: int = Field(ge=1, le=32767)
    http_status: int | None = Field(default=None, ge=100, le=599)
    outcome: SecRequestOutcome
    conditional: bool = False
    bytes: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)
    job_id: UUID | None = None


@runtime_checkable
class SecRequestLog(Protocol):
    def record(self, entry: SecRequestRecord) -> None: ...


class InMemorySecRequestLog:
    def __init__(self) -> None:
        self._entries: list[SecRequestRecord] = []
        self._lock = threading.Lock()

    def record(self, entry: SecRequestRecord) -> None:
        with self._lock:
            self._entries.append(entry)

    @property
    def entries(self) -> list[SecRequestRecord]:
        with self._lock:
            return list(self._entries)


_INSERT = text(
    "INSERT INTO cii.sec_request_log (requested_at, job_id, method, host, path, purpose, attempt, "
    "http_status, outcome, conditional, bytes, duration_ms) VALUES (:requested_at, :job_id, "
    ":method, :host, :path, :purpose, :attempt, :http_status, :outcome, :conditional, :bytes, "
    ":duration_ms)"
)
_SELECT_SINCE = text(
    "SELECT requested_at, job_id, method, host, path, purpose, attempt, http_status, outcome, "
    "conditional, bytes, duration_ms FROM cii.sec_request_log WHERE requested_at >= :since "
    "ORDER BY request_id"
)


class PostgresSecRequestLog:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def __repr__(self) -> str:
        return "PostgresSecRequestLog()"

    def record(self, entry: SecRequestRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                _INSERT,
                {
                    "requested_at": entry.requested_at,
                    "job_id": entry.job_id,
                    "method": entry.method.value,
                    "host": entry.host.value,
                    "path": entry.path,
                    "purpose": entry.purpose.value,
                    "attempt": entry.attempt,
                    "http_status": entry.http_status,
                    "outcome": entry.outcome.value,
                    "conditional": entry.conditional,
                    "bytes": entry.bytes,
                    "duration_ms": entry.duration_ms,
                },
            )

    def since(self, since: datetime) -> list[SecRequestRecord]:
        """Rows recorded at or after ``since`` in insertion order (operator diagnostics)."""
        with self._database.transaction() as connection:
            rows = connection.execute(_SELECT_SINCE, {"since": since}).mappings().all()
        return [
            SecRequestRecord(
                requested_at=row["requested_at"],
                job_id=row["job_id"],
                method=HttpMethod(row["method"]),
                host=SecHost(row["host"]),
                path=row["path"],
                purpose=SecRequestPurpose(row["purpose"]),
                attempt=row["attempt"],
                http_status=row["http_status"],
                outcome=SecRequestOutcome(row["outcome"]),
                conditional=row["conditional"],
                bytes=row["bytes"],
                duration_ms=row["duration_ms"],
            )
            for row in rows
        ]


__all__ = ["InMemorySecRequestLog", "PostgresSecRequestLog", "SecRequestLog", "SecRequestRecord"]
