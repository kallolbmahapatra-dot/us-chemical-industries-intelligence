"""Cross-service worker liveness (table ``cii.worker_heartbeat``, E §3.2).

The heartbeat *file* (``heartbeat.py``) lets the orchestrator restart a wedged worker container,
but only the worker's own container can read it. The web service, which answers the status page,
runs in another container and cannot see that file. This module publishes the same "making
progress" signal to the database, where every service can read it:

* the worker upserts its row (``worker_id``, ``started_at``, ``last_beat_at``, ``app_version``)
  while it makes progress, and deletes the row when it stops cleanly;
* the status service reads the newest ``last_beat_at`` and reports the worker as reachable only
  when a beat is recent (``WorkerLiveness``), never because a worker is merely configured.

Privileges (E §3.13): ``cii_worker`` writes the table; ``cii_app`` may read it. The row holds no
secret: a host-derived worker id, timestamps and the application version. ``holds_sec_egress_lock``
is written ``false``: this process takes no SEC egress lock (the shared limiter is in process).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Protocol, runtime_checkable

from sqlalchemy import text

from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase

LIVENESS_WINDOW: Final = timedelta(minutes=3)


@runtime_checkable
class WorkerHeartbeatStore(Protocol):
    def beat(self, worker_id: str, *, started_at: datetime, app_version: str) -> None: ...

    def remove(self, worker_id: str) -> None: ...

    def latest_beat_at(self) -> datetime | None: ...


_UPSERT = text(
    "INSERT INTO cii.worker_heartbeat "
    "(worker_id, started_at, last_beat_at, app_version, holds_sec_egress_lock) "
    "VALUES (:worker_id, :started_at, :at, :app_version, false) "
    "ON CONFLICT (worker_id) DO UPDATE SET last_beat_at = EXCLUDED.last_beat_at, "
    "app_version = EXCLUDED.app_version"
)
_DELETE = text("DELETE FROM cii.worker_heartbeat WHERE worker_id = :worker_id")
_LATEST = text("SELECT max(last_beat_at) FROM cii.worker_heartbeat")


class PostgresWorkerHeartbeatStore:
    def __init__(self, database: TransactionalDatabase, *, clock: Clock | None = None) -> None:
        self._database = database
        self._clock = clock or SystemClock()

    def __repr__(self) -> str:
        return "PostgresWorkerHeartbeatStore()"

    def beat(self, worker_id: str, *, started_at: datetime, app_version: str) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                _UPSERT,
                {
                    "worker_id": worker_id,
                    "started_at": started_at,
                    "at": self._clock.now(),
                    "app_version": app_version,
                },
            )

    def remove(self, worker_id: str) -> None:
        with self._database.transaction() as connection:
            connection.execute(_DELETE, {"worker_id": worker_id})

    def latest_beat_at(self) -> datetime | None:
        with self._database.transaction() as connection:
            value = connection.execute(_LATEST).scalar_one()
        return value if isinstance(value, datetime) else None


class InMemoryWorkerHeartbeatStore:
    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or SystemClock()
        self._beats: dict[str, datetime] = {}
        self._lock = threading.Lock()

    def beat(self, worker_id: str, *, started_at: datetime, app_version: str) -> None:
        with self._lock:
            self._beats[worker_id] = self._clock.now()

    def remove(self, worker_id: str) -> None:
        with self._lock:
            self._beats.pop(worker_id, None)

    def latest_beat_at(self) -> datetime | None:
        with self._lock:
            return max(self._beats.values(), default=None)


@dataclass(frozen=True, slots=True)
class WorkerLiveness:
    """What the newest database heartbeat says about the worker fleet."""

    state: str  # 'alive' | 'stale' | 'never_seen'
    last_beat_at: datetime | None


def worker_liveness(
    latest: Callable[[], datetime | None],
    *,
    clock: Clock | None = None,
    window: timedelta = LIVENESS_WINDOW,
) -> WorkerLiveness:
    beat = latest()
    if beat is None:
        return WorkerLiveness("never_seen", None)
    now = (clock or SystemClock()).now()
    return WorkerLiveness("alive" if now - beat <= window else "stale", beat)


__all__ = [
    "LIVENESS_WINDOW",
    "InMemoryWorkerHeartbeatStore",
    "PostgresWorkerHeartbeatStore",
    "WorkerHeartbeatStore",
    "WorkerLiveness",
    "worker_liveness",
]
