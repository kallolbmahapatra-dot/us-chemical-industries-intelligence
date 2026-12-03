"""Generic job worker loop (G §11; F §6 rule 2).

``Worker.run_once`` sweeps expired leases, leases one job, runs the handler registered for its
type and records exactly one outcome:

* the handler returns                      -> ``succeeded``
* ``CIIError`` with ``retryable = True``   -> ``retry`` after a back-off while attempts remain,
                                              otherwise ``dead_letter``
* ``CIIError`` with ``retryable = False``  -> ``failed`` (terminal)
* any other exception                      -> ``failed`` with a fixed, sanitized error; only the
                                              exception type is logged

Back-off follows G §7.4: 1, 5 and 30 minutes for the first, second and third retry. Handlers must
be idempotent: a job can run again after a crash or a retry.

The worker contains no domain logic. Handlers live in ``cii.app_services.jobs`` and are passed in
by the composition root; one job runs at a time (G §11 concurrency).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from uuid import UUID

from cii.contracts.enums import ErrorCode, EventStage, EventType, JobType
from cii.contracts.errors import CIIError, ErrorPayload
from cii.contracts.jobs import JobOutcome, LeasedJob
from cii.platform.jobs.events import JobEvent, JobEventLog
from cii.platform.jobs.queue import DEFAULT_LEASE_S, JobQueue

_log = logging.getLogger(__name__)

RETRY_BACKOFF_S: tuple[int, ...] = (60, 300, 1800)  # G §7.4
JobHandler = Callable[[LeasedJob], None]

_STAGE_BY_JOB_TYPE: dict[JobType, EventStage] = {
    JobType.discovery_run: EventStage.discover,
    JobType.availability_refresh: EventStage.availability,
    JobType.submissions_refresh: EventStage.discover,
    JobType.companyfacts_refresh: EventStage.extract_facts,
    JobType.filing_ingest: EventStage.fetch,
    JobType.filing_reparse: EventStage.parse,
    JobType.index_build: EventStage.index,
    JobType.index_activate: EventStage.index,
    JobType.integrity_check: EventStage.integrity,
    JobType.retention_gc: EventStage.gc,
    JobType.eval_run: EventStage.validate,
    JobType.preflight: EventStage.validate,
}


@dataclass(frozen=True, slots=True)
class JobRun:
    job: LeasedJob
    outcome: JobOutcome


def backoff_seconds(attempt: int) -> int:
    """Back-off before the retry that follows attempt number ``attempt`` (1-based)."""
    if attempt < 1:
        raise ValueError("attempt numbers start at 1")
    return RETRY_BACKOFF_S[min(attempt, len(RETRY_BACKOFF_S)) - 1]


def _unexpected_failure() -> ErrorPayload:
    return ErrorPayload(
        code=ErrorCode.TOOL_FAILED,
        retryable=False,
        user_message="The job failed unexpectedly.",
        details={"component": "worker", "failure": "unexpected_exception"},
    )


class Worker:
    def __init__(
        self,
        queue: JobQueue,
        handlers: Mapping[JobType, JobHandler],
        *,
        worker_id: str,
        events: JobEventLog | None = None,
        lease_s: int = DEFAULT_LEASE_S,
    ) -> None:
        if not worker_id.strip():
            raise ValueError("worker_id must not be empty")
        self._queue = queue
        self._handlers = dict(handlers)
        self._worker_id = worker_id
        self._events = events
        self._lease_s = lease_s

    @property
    def job_types(self) -> frozenset[JobType]:
        return frozenset(self._handlers)

    def run_once(self) -> JobRun | None:
        """Run at most one job. ``None`` when no job of a handled type is due."""
        self._queue.sweep_expired()
        if not self._handlers:
            return None
        job = self._queue.lease(
            self._worker_id, job_types=set(self._handlers), lease_s=self._lease_s
        )
        if job is None:
            return None
        outcome = self._execute_leased(job)
        self._queue.complete(job.job_id, outcome, worker_id=self._worker_id)
        self._record(job, outcome)
        return JobRun(job=job, outcome=outcome)

    def run_job(self, job_id: UUID) -> JobRun | None:
        """Run one named job of a handled type, if it is queued (``JobQueue.lease_job``).

        For callers that must run exactly their own jobs and never take another requester's due
        job of the same type (the daily SEC monitor). The caller decides whether the job is due.
        The outcome, retry back-off, lease renewal and event are the same as in ``run_once``.
        """
        current = self._queue.get(job_id)
        if current is None or current.job_type not in self._handlers:
            return None
        job = self._queue.lease_job(job_id, self._worker_id, lease_s=self._lease_s)
        if job is None:
            return None
        outcome = self._execute_leased(job)
        self._queue.complete(job.job_id, outcome, worker_id=self._worker_id)
        self._record(job, outcome)
        return JobRun(job=job, outcome=outcome)

    def run_until_idle(self, *, max_jobs: int = 1000) -> list[JobRun]:
        """Run due jobs until none is left (or ``max_jobs`` ran). For tests and one-shot CLIs."""
        runs: list[JobRun] = []
        while len(runs) < max_jobs:
            run = self.run_once()
            if run is None:
                break
            runs.append(run)
        return runs

    def _execute_leased(self, job: LeasedJob) -> JobOutcome:
        """Run the handler while renewing the lease every third of its length.

        A long job (an index build embeds thousands of inputs) outlives one lease. Without renewal
        another worker's ``sweep_expired`` re-queues it mid-run and this worker's ``complete``
        then fails with a lost lease.
        """
        stop = threading.Event()
        interval = max(1.0, self._lease_s / 3)

        def renew() -> None:
            while not stop.wait(interval):
                try:
                    self._queue.heartbeat(job.job_id, self._worker_id, lease_s=self._lease_s)
                except CIIError as exc:
                    _log.warning(
                        "lease renewal failed job_id=%s code=%s", job.job_id, exc.code.value
                    )
                    return

        renewer = threading.Thread(target=renew, name=f"lease-{job.job_id}", daemon=True)
        renewer.start()
        try:
            return self._execute(job)
        finally:
            stop.set()
            renewer.join(timeout=5)

    def _execute(self, job: LeasedJob) -> JobOutcome:
        handler = self._handlers[job.job_type]
        failure: CIIError | None = None
        unexpected: str | None = None
        try:
            handler(job)
        except CIIError as exc:
            failure = exc
        except Exception as exc:  # noqa: BLE001 - a handler bug must not kill the worker loop
            unexpected = type(exc).__name__
        if unexpected is not None:
            _log.error(
                "job failed unexpectedly job_type=%s exception_type=%s",
                job.job_type.value,
                unexpected,
            )
            return JobOutcome(outcome="failed", error=_unexpected_failure())
        if failure is None:
            return JobOutcome(outcome="succeeded")
        payload = failure.to_payload()
        if not failure.retryable:
            return JobOutcome(outcome="failed", error=payload)
        if job.attempts >= job.max_attempts:
            return JobOutcome(outcome="dead_letter", error=payload)
        return JobOutcome(
            outcome="retry", error=payload, retry_after_s=backoff_seconds(job.attempts)
        )

    def _record(self, job: LeasedJob, outcome: JobOutcome) -> None:
        if self._events is None:
            return
        event_type = {
            "succeeded": EventType.succeeded,
            "retry": EventType.retried,
            "failed": EventType.failed,
            "dead_letter": EventType.failed,
        }[outcome.outcome]
        self._events.record(
            JobEvent(
                stage=_STAGE_BY_JOB_TYPE[job.job_type],
                event_type=event_type,
                job_id=job.job_id,
                error_code=outcome.error.code if outcome.error else None,
                retryable=outcome.error.retryable if outcome.error else None,
                message=outcome.error.user_message if outcome.error else None,
                details={
                    "job_type": job.job_type.value,
                    "attempt": job.attempts,
                    "outcome": outcome.outcome,
                },
            )
        )


__all__ = ["RETRY_BACKOFF_S", "JobHandler", "JobRun", "Worker", "backoff_seconds"]
