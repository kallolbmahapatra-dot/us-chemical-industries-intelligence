"""``InMemoryJobQueue`` against the shared ``JobQueue`` conformance suite."""

from __future__ import annotations

from cii.platform.clock import FixedClock
from cii.platform.jobs.queue import InMemoryJobQueue, JobQueue
from tests.contract.job_queue_conformance import JobQueueConformance


class TestInMemoryJobQueue(JobQueueConformance):
    def make_queue(self, clock: FixedClock) -> JobQueue:
        return InMemoryJobQueue(clock)
