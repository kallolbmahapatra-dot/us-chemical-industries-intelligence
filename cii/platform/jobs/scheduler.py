"""Worker-internal maintenance schedule (G §11 "Schedule"; G §12; E §7).

G §11 schedules the retention GC daily at 07:00 US Eastern time with GC priority 200. The worker
calls ``MaintenanceScheduler.enqueue_due`` on every loop iteration; the job is enqueued at most
once per local day, and the idempotency key ``retention_gc:<YYYY-MM-DD>`` makes the enqueue safe
when several workers (or restarts) race: the queue returns the existing job instead of a second
one (``JobQueue.enqueue`` contract).

Only maintenance that needs no live-operation gate is scheduled here. The SEC-dependent schedule
of G §11 (weekly discovery, daily availability) is not: those jobs need owner-authorized SEC
egress and would only fail at their gate. G §9.2 defers the scheduling of ``integrity_check``
("on demand in MVP"); it is enqueued by an operator.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, time
from typing import Final
from zoneinfo import ZoneInfo

from pydantic import JsonValue

from cii.contracts.enums import JobSubjectType, JobType
from cii.contracts.jobs import JobRef, JobSpec
from cii.platform.clock import Clock, SystemClock
from cii.platform.jobs.queue import JobQueue

SCHEDULE_TIMEZONE: Final = "America/New_York"  # G §11: the schedule is in ET
GC_PRIORITY: Final = 200  # G §11 priorities: 200 = GC


@dataclass(frozen=True, slots=True)
class DailyJob:
    job_type: JobType
    at: time  # local time in the schedule's time zone
    priority: int
    payload: dict[str, JsonValue] = field(default_factory=dict)

    def idempotency_key(self, day: date) -> str:
        return f"{self.job_type.value}:{day.isoformat()}"


RETENTION_GC_DAILY: Final = DailyJob(JobType.retention_gc, time(7, 0), GC_PRIORITY)


class MaintenanceScheduler:
    def __init__(
        self,
        queue: JobQueue,
        jobs: Sequence[DailyJob] = (RETENTION_GC_DAILY,),
        *,
        clock: Clock | None = None,
        timezone: str = SCHEDULE_TIMEZONE,
    ) -> None:
        self._queue = queue
        self._jobs = tuple(jobs)
        self._clock = clock or SystemClock()
        self._tz = ZoneInfo(timezone)
        self._enqueued: dict[JobType, date] = {}

    @property
    def job_types(self) -> frozenset[JobType]:
        return frozenset(job.job_type for job in self._jobs)

    def enqueue_due(self) -> list[JobRef]:
        """Enqueue each scheduled job whose time has come today and is not enqueued yet."""
        local = self._clock.now().astimezone(self._tz)
        today = local.date()
        refs: list[JobRef] = []
        for job in self._jobs:
            if local.time() < job.at or self._enqueued.get(job.job_type) == today:
                continue
            ref = self._queue.enqueue(
                JobSpec(
                    job_type=job.job_type,
                    subject_type=JobSubjectType.global_,
                    priority=job.priority,
                    idempotency_key=job.idempotency_key(today),
                    requested_by="scheduler",
                    payload=dict(job.payload),
                )
            )
            self._enqueued[job.job_type] = today
            refs.append(ref)
        return refs


__all__ = [
    "GC_PRIORITY",
    "RETENTION_GC_DAILY",
    "SCHEDULE_TIMEZONE",
    "DailyJob",
    "MaintenanceScheduler",
]
