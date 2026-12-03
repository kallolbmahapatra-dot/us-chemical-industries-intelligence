"""``JobQueue`` port and implementations (F §3; G §11; table ``cii.ingestion_job``, E §3.2).

Semantics, identical for both implementations and checked by one conformance suite
(``tests/contract/job_queue_conformance.py``):

* ``enqueue`` is idempotent by ``idempotency_key``: a second request with the same key returns
  the existing job with ``deduplicated=True`` and creates nothing.
* ``lease`` hands the oldest due job of the best priority to exactly one worker (PostgreSQL:
  ``FOR UPDATE SKIP LOCKED``), counts the attempt and sets a lease that expires unless the worker
  sends heartbeats.
* ``lease_job`` leases one named job, and only while it is ``queued``, whatever its schedule. It is
  the same atomic transition as ``lease``: of two callers, at most one gets the job. A caller that
  must run exactly its own jobs (the daily SEC monitor, ``cii.cli.daily_monitor``) uses it instead
  of taking the next due job of a type.
* ``complete`` records one of: succeeded; retry after a back-off (queued again); failed (terminal,
  not retryable); dead_letter (retries exhausted). Only the worker that holds the lease may
  complete or heartbeat a job.
* ``sweep_expired`` returns jobs whose lease expired (a crashed worker) to the queue, or to
  ``dead_letter`` when their attempts are used up. Attempts are never reset. A caller that must not
  touch other requesters' jobs narrows it with ``requested_by`` and/or ``job_ids``.

Time comes from a ``Clock``; the SQL never calls ``now()`` for decisions, so both implementations
behave the same in tests with a fixed clock. ``last_error`` stores an ``ErrorPayload`` that the
caller has already redacted (F §6).

Privileges (E §3.13): the worker role has full access to ``ingestion_job``; the UI role may only
insert ``availability_refresh`` and ``submissions_refresh`` jobs and read. This module does not
work around that: an insert the role may not make fails with a sanitized ``StorageError``.
"""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Row

from cii.contracts.enums import ErrorCode, JobStatus, JobSubjectType, JobType
from cii.contracts.errors import ErrorPayload, StorageError
from cii.contracts.jobs import JobOutcome, JobRef, JobSpec, JobStatusView, LeasedJob
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase

DEFAULT_LEASE_S = 300  # G §11: lease 5 minutes, extended by heartbeats
TERMINAL_STATUSES = frozenset(
    {JobStatus.succeeded, JobStatus.failed, JobStatus.dead_letter, JobStatus.cancelled}
)


@runtime_checkable
class JobQueue(Protocol):
    def enqueue(self, spec: JobSpec) -> JobRef: ...

    def lease(
        self, worker_id: str, *, job_types: set[JobType] | None = None, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None: ...

    def lease_job(
        self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None:
        """Lease this job if it is queued (its ``scheduled_at`` is not checked); else None."""
        ...

    def heartbeat(
        self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S
    ) -> None: ...

    def complete(
        self, job_id: UUID, outcome: JobOutcome, *, worker_id: str | None = None
    ) -> None:
        """Record the outcome. With ``worker_id`` the job must be leased by that worker."""
        ...

    def get(self, job_id: UUID) -> JobStatusView | None: ...

    def list_jobs(
        self,
        *,
        requested_by: str | None = None,
        job_ids: Sequence[UUID] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[JobStatusView]: ...

    def sweep_expired(
        self, *, requested_by: str | None = None, job_ids: Sequence[UUID] | None = None
    ) -> int:
        """Recover expired leases; only of this requester / these jobs when given."""
        ...


def _lease_lost() -> StorageError:
    return StorageError(
        ErrorCode.STORE_WRITE_FAILED,
        retryable=False,
        user_message="The job is not leased by this worker.",
        details={"component": "job_queue", "failure": "lease_lost"},
    )


def _unknown_job() -> StorageError:
    return StorageError(
        ErrorCode.STORE_NOT_FOUND,
        retryable=False,
        user_message="The job does not exist.",
        details={"component": "job_queue", "failure": "unknown_job"},
    )


def _validate_lease_s(lease_s: int) -> None:
    if not 1 <= lease_s <= 3600:
        raise ValueError("lease_s must be between 1 and 3600 seconds")


@dataclass(frozen=True)
class _Job:
    job_id: UUID
    spec: JobSpec
    status: JobStatus
    attempts: int
    scheduled_at: datetime
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    last_error: ErrorPayload | None = None

    def view(self) -> JobStatusView:
        return JobStatusView(
            job_id=self.job_id,
            job_type=self.spec.job_type,
            subject_type=self.spec.subject_type,
            subject_key=self.spec.subject_key,
            status=self.status,
            priority=self.spec.priority,
            attempts=self.attempts,
            max_attempts=self.spec.max_attempts,
            requested_by=self.spec.requested_by,
            scheduled_at=self.scheduled_at,
            started_at=self.started_at,
            finished_at=self.finished_at,
            last_error=self.last_error,
            created_at=self.created_at,
        )


class InMemoryJobQueue:
    """Thread-safe in-memory ``JobQueue`` for tests and the offline composition."""

    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or SystemClock()
        self._lock = threading.Lock()
        self._jobs: dict[UUID, _Job] = {}
        self._by_key: dict[str, UUID] = {}
        self._sequence = 0
        self._order: dict[UUID, int] = {}

    def enqueue(self, spec: JobSpec) -> JobRef:
        now = self._clock.now()
        with self._lock:
            if spec.idempotency_key is not None and spec.idempotency_key in self._by_key:
                existing = self._jobs[self._by_key[spec.idempotency_key]]
                return JobRef(
                    job_id=existing.job_id,
                    job_type=existing.spec.job_type,
                    status=existing.status,
                    enqueued_at=existing.created_at,
                    deduplicated=True,
                )
            job = _Job(
                job_id=uuid.uuid4(),
                spec=spec,
                status=JobStatus.queued,
                attempts=0,
                scheduled_at=spec.scheduled_at or now,
                created_at=now,
            )
            self._jobs[job.job_id] = job
            self._sequence += 1
            self._order[job.job_id] = self._sequence
            if spec.idempotency_key is not None:
                self._by_key[spec.idempotency_key] = job.job_id
            return JobRef(
                job_id=job.job_id,
                job_type=spec.job_type,
                status=job.status,
                enqueued_at=job.created_at,
                deduplicated=False,
            )

    def lease(
        self, worker_id: str, *, job_types: set[JobType] | None = None, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        with self._lock:
            due = [
                job
                for job in self._jobs.values()
                if job.status is JobStatus.queued
                and job.scheduled_at <= now
                and (job_types is None or job.spec.job_type in job_types)
            ]
            if not due:
                return None
            chosen = min(
                due, key=lambda j: (j.spec.priority, j.scheduled_at, self._order[j.job_id])
            )
            return self._take(chosen, worker_id, now, lease_s)

    def lease_job(
        self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.status is not JobStatus.queued:
                return None
            return self._take(job, worker_id, now, lease_s)

    def _take(self, job: _Job, worker_id: str, now: datetime, lease_s: int) -> LeasedJob:
        """Queued -> running for ``worker_id`` (the caller holds ``self._lock``)."""
        leased = replace(
            job,
            status=JobStatus.running,
            attempts=job.attempts + 1,
            started_at=job.started_at or now,
            lease_owner=worker_id,
            lease_expires_at=now + timedelta(seconds=lease_s),
        )
        self._jobs[leased.job_id] = leased
        assert leased.lease_expires_at is not None
        return LeasedJob(
            job_id=leased.job_id,
            job_type=leased.spec.job_type,
            subject_type=leased.spec.subject_type,
            subject_key=leased.spec.subject_key,
            attempts=leased.attempts,
            max_attempts=leased.spec.max_attempts,
            lease_owner=worker_id,
            lease_expires_at=leased.lease_expires_at,
            payload=leased.spec.payload,
        )

    def _owned(self, job_id: UUID, worker_id: str | None) -> _Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise _unknown_job()
        if job.status is not JobStatus.running or (
            worker_id is not None and job.lease_owner != worker_id
        ):
            raise _lease_lost()
        return job

    def heartbeat(self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S) -> None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        with self._lock:
            job = self._owned(job_id, worker_id)
            self._jobs[job_id] = replace(job, lease_expires_at=now + timedelta(seconds=lease_s))

    def complete(self, job_id: UUID, outcome: JobOutcome, *, worker_id: str | None = None) -> None:
        now = self._clock.now()
        with self._lock:
            job = self._owned(job_id, worker_id)
            if outcome.outcome == "retry":
                assert outcome.retry_after_s is not None
                updated = replace(
                    job,
                    status=JobStatus.queued,
                    scheduled_at=now + timedelta(seconds=outcome.retry_after_s),
                    lease_owner=None,
                    lease_expires_at=None,
                    last_error=outcome.error,
                )
            else:
                updated = replace(
                    job,
                    status=JobStatus(outcome.outcome),
                    finished_at=now,
                    lease_owner=None,
                    lease_expires_at=None,
                    last_error=outcome.error,
                )
            self._jobs[job_id] = updated

    def get(self, job_id: UUID) -> JobStatusView | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.view() if job is not None else None

    def list_jobs(
        self,
        *,
        requested_by: str | None = None,
        job_ids: Sequence[UUID] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[JobStatusView]:
        wanted = set(job_ids) if job_ids is not None else None
        with self._lock:
            jobs = [
                job
                for job in self._jobs.values()
                if (requested_by is None or job.spec.requested_by == requested_by)
                and (wanted is None or job.job_id in wanted)
            ]
            jobs.sort(key=lambda j: (j.created_at, self._order[j.job_id]), reverse=True)
            return [job.view() for job in jobs[offset : offset + limit]]

    def sweep_expired(
        self, *, requested_by: str | None = None, job_ids: Sequence[UUID] | None = None
    ) -> int:
        now = self._clock.now()
        wanted = set(job_ids) if job_ids is not None else None
        swept = 0
        with self._lock:
            for job in list(self._jobs.values()):
                if (
                    job.status is not JobStatus.running
                    or job.lease_expires_at is None
                    or job.lease_expires_at >= now
                    or (requested_by is not None and job.spec.requested_by != requested_by)
                    or (wanted is not None and job.job_id not in wanted)
                ):
                    continue
                exhausted = job.attempts >= job.spec.max_attempts
                self._jobs[job.job_id] = replace(
                    job,
                    status=JobStatus.dead_letter if exhausted else JobStatus.queued,
                    finished_at=now if exhausted else None,
                    lease_owner=None,
                    lease_expires_at=None,
                )
                swept += 1
        return swept


_COLUMNS = (
    "job_id, job_type, subject_type, subject_key, payload, priority, status, attempts, "
    "max_attempts, requested_by, scheduled_at, started_at, finished_at, lease_owner, "
    "lease_expires_at, last_error, created_at"
)


def _view(row: Row[Any]) -> JobStatusView:
    last_error = row.last_error
    return JobStatusView(
        job_id=row.job_id,
        job_type=JobType(row.job_type),
        subject_type=JobSubjectType(row.subject_type),
        subject_key=row.subject_key,
        status=JobStatus(row.status),
        priority=row.priority,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        requested_by=row.requested_by,
        scheduled_at=row.scheduled_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        last_error=ErrorPayload.model_validate(last_error) if last_error is not None else None,
        created_at=row.created_at,
    )


def _leased(row: Row[Any]) -> LeasedJob:
    return LeasedJob(
        job_id=row.job_id,
        job_type=JobType(row.job_type),
        subject_type=JobSubjectType(row.subject_type),
        subject_key=row.subject_key,
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        lease_owner=row.lease_owner,
        lease_expires_at=row.lease_expires_at,
        payload=row.payload,
    )


class PostgresJobQueue:
    """``JobQueue`` on ``cii.ingestion_job`` (bound parameters only)."""

    def __init__(self, database: TransactionalDatabase, clock: Clock | None = None) -> None:
        self._database = database
        self._clock = clock or SystemClock()

    def enqueue(self, spec: JobSpec) -> JobRef:
        now = self._clock.now()
        parameters = {
            "job_type": spec.job_type.value,
            "subject_type": spec.subject_type.value,
            "subject_key": spec.subject_key,
            "payload": json.dumps(spec.payload, sort_keys=True),
            "priority": spec.priority,
            "max_attempts": spec.max_attempts,
            "idempotency_key": spec.idempotency_key,
            "requested_by": spec.requested_by,
            "scheduled_at": spec.scheduled_at or now,
            "now": now,
        }
        with self._database.transaction() as connection:
            inserted = connection.execute(
                text(
                    "INSERT INTO cii.ingestion_job (job_type, subject_type, subject_key, payload, "
                    "priority, max_attempts, idempotency_key, requested_by, scheduled_at, created_at) "
                    "VALUES (:job_type, :subject_type, :subject_key, CAST(:payload AS jsonb), "
                    ":priority, :max_attempts, :idempotency_key, :requested_by, :scheduled_at, :now) "
                    "ON CONFLICT (idempotency_key) DO NOTHING "
                    "RETURNING job_id, status, created_at"
                ),
                parameters,
            ).first()
            if inserted is not None:
                return JobRef(
                    job_id=inserted.job_id,
                    job_type=spec.job_type,
                    status=JobStatus(inserted.status),
                    enqueued_at=inserted.created_at,
                    deduplicated=False,
                )
            existing = connection.execute(
                text(
                    "SELECT job_id, job_type, status, created_at FROM cii.ingestion_job "
                    "WHERE idempotency_key = :idempotency_key"
                ),
                {"idempotency_key": spec.idempotency_key},
            ).one()
            return JobRef(
                job_id=existing.job_id,
                job_type=JobType(existing.job_type),
                status=JobStatus(existing.status),
                enqueued_at=existing.created_at,
                deduplicated=True,
            )

    def lease(
        self, worker_id: str, *, job_types: set[JobType] | None = None, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        types = sorted(job_type.value for job_type in job_types) if job_types is not None else None
        with self._database.transaction() as connection:
            row = connection.execute(
                text(
                    "WITH next AS ("
                    "  SELECT job_id FROM cii.ingestion_job"
                    "  WHERE status = 'queued' AND scheduled_at <= :now"
                    "    AND (CAST(:types AS text[]) IS NULL OR job_type = ANY (CAST(:types AS text[])))"
                    "  ORDER BY priority, scheduled_at, created_at"
                    "  FOR UPDATE SKIP LOCKED LIMIT 1) "
                    "UPDATE cii.ingestion_job j SET status = 'running', attempts = j.attempts + 1, "
                    "  started_at = COALESCE(j.started_at, :now), lease_owner = :worker_id, "
                    "  lease_expires_at = :expires "
                    "FROM next WHERE j.job_id = next.job_id "
                    "RETURNING j.job_id, j.job_type, j.subject_type, j.subject_key, j.attempts, "
                    "  j.max_attempts, j.lease_owner, j.lease_expires_at, j.payload"
                ),
                {
                    "now": now,
                    "types": types,
                    "worker_id": worker_id,
                    "expires": now + timedelta(seconds=lease_s),
                },
            ).first()
        return _leased(row) if row is not None else None

    def lease_job(
        self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S
    ) -> LeasedJob | None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        with self._database.transaction() as connection:
            row = connection.execute(
                text(
                    "UPDATE cii.ingestion_job SET status = 'running', attempts = attempts + 1, "
                    "  started_at = COALESCE(started_at, :now), lease_owner = :worker_id, "
                    "  lease_expires_at = :expires "
                    "WHERE job_id = :job_id AND status = 'queued' "
                    "RETURNING job_id, job_type, subject_type, subject_key, attempts, max_attempts, "
                    "  lease_owner, lease_expires_at, payload"
                ),
                {
                    "now": now,
                    "job_id": job_id,
                    "worker_id": worker_id,
                    "expires": now + timedelta(seconds=lease_s),
                },
            ).first()
        return _leased(row) if row is not None else None

    def _require_update(self, connection: Connection, job_id: UUID, updated: int) -> None:
        if updated:
            return
        exists = connection.execute(
            text("SELECT 1 FROM cii.ingestion_job WHERE job_id = :job_id"), {"job_id": job_id}
        ).first()
        raise _unknown_job() if exists is None else _lease_lost()

    def heartbeat(self, job_id: UUID, worker_id: str, *, lease_s: int = DEFAULT_LEASE_S) -> None:
        _validate_lease_s(lease_s)
        now = self._clock.now()
        with self._database.transaction() as connection:
            result = connection.execute(
                text(
                    "UPDATE cii.ingestion_job SET lease_expires_at = :expires "
                    "WHERE job_id = :job_id AND status = 'running' AND lease_owner = :worker_id"
                ),
                {"expires": now + timedelta(seconds=lease_s), "job_id": job_id, "worker_id": worker_id},
            )
            self._require_update(connection, job_id, result.rowcount)

    def complete(self, job_id: UUID, outcome: JobOutcome, *, worker_id: str | None = None) -> None:
        now = self._clock.now()
        error = (
            json.dumps(outcome.error.model_dump(mode="json"), sort_keys=True)
            if outcome.error is not None
            else None
        )
        retry = outcome.outcome == "retry"
        parameters = {
            "job_id": job_id,
            "worker_id": worker_id,
            "status": "queued" if retry else outcome.outcome,
            "scheduled_at": now + timedelta(seconds=outcome.retry_after_s or 0) if retry else None,
            "finished_at": None if retry else now,
            "error": error,
        }
        with self._database.transaction() as connection:
            result = connection.execute(
                text(
                    "UPDATE cii.ingestion_job SET status = :status, "
                    "  scheduled_at = COALESCE(CAST(:scheduled_at AS timestamptz), scheduled_at), "
                    "  finished_at = CAST(:finished_at AS timestamptz), lease_owner = NULL, "
                    "  lease_expires_at = NULL, last_error = CAST(:error AS jsonb) "
                    "WHERE job_id = :job_id AND status = 'running' "
                    "  AND (CAST(:worker_id AS text) IS NULL OR lease_owner = :worker_id)"
                ),
                parameters,
            )
            self._require_update(connection, job_id, result.rowcount)

    def get(self, job_id: UUID) -> JobStatusView | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                text(f"SELECT {_COLUMNS} FROM cii.ingestion_job WHERE job_id = :job_id"),
                {"job_id": job_id},
            ).first()
        return _view(row) if row is not None else None

    def list_jobs(
        self,
        *,
        requested_by: str | None = None,
        job_ids: Sequence[UUID] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[JobStatusView]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("limit must be between 1 and 200 and offset must not be negative")
        ids = [str(job_id) for job_id in job_ids] if job_ids is not None else None
        with self._database.transaction() as connection:
            rows = connection.execute(
                text(
                    f"SELECT {_COLUMNS} FROM cii.ingestion_job "
                    "WHERE (CAST(:requested_by AS text) IS NULL OR requested_by = :requested_by) "
                    "  AND (CAST(:ids AS uuid[]) IS NULL OR job_id = ANY (CAST(:ids AS uuid[]))) "
                    "ORDER BY created_at DESC, job_id LIMIT :limit OFFSET :offset"
                ),
                {"requested_by": requested_by, "ids": ids, "limit": limit, "offset": offset},
            ).all()
        return [_view(row) for row in rows]

    def sweep_expired(
        self, *, requested_by: str | None = None, job_ids: Sequence[UUID] | None = None
    ) -> int:
        now = self._clock.now()
        ids = [str(job_id) for job_id in job_ids] if job_ids is not None else None
        with self._database.transaction() as connection:
            result = connection.execute(
                text(
                    "UPDATE cii.ingestion_job SET "
                    "  status = CASE WHEN attempts >= max_attempts THEN 'dead_letter' ELSE 'queued' END, "
                    "  finished_at = CASE WHEN attempts >= max_attempts THEN :now ELSE NULL END, "
                    "  lease_owner = NULL, lease_expires_at = NULL "
                    "WHERE status = 'running' AND lease_expires_at < :now "
                    "  AND (CAST(:requested_by AS text) IS NULL OR requested_by = :requested_by) "
                    "  AND (CAST(:ids AS uuid[]) IS NULL OR job_id = ANY (CAST(:ids AS uuid[])))"
                ),
                {"now": now, "requested_by": requested_by, "ids": ids},
            )
            return int(result.rowcount)


__all__ = [
    "DEFAULT_LEASE_S",
    "TERMINAL_STATUSES",
    "InMemoryJobQueue",
    "JobQueue",
    "PostgresJobQueue",
]
