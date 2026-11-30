"""Worker liveness signal for container health checks.

The worker has no HTTP port, so an orchestrator cannot probe it the way it probes the web
service. ``Heartbeat`` writes a small file while the worker is *making progress*, and
``check_heartbeat`` (used by ``python -m cii.deploy.healthcheck worker``) reports whether that file
is fresh.

Progress, not merely "the process exists": a background thread refreshes the file only while

* the polling loop has completed an iteration recently (``progress`` was called), or
* a job is running (``working``) and has not exceeded ``max_job_seconds``.

A loop that is wedged outside a job, or a job that runs far longer than any lease allows, stops
the refresh, the file goes stale, and the health check fails so the orchestrator can restart the
worker. The file holds only a timestamp.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

HEARTBEAT_VARIABLE = "CII_WORKER_HEARTBEAT_FILE"
DEFAULT_MAX_AGE_SECONDS = 120.0


class Heartbeat:
    def __init__(
        self,
        path: Path,
        *,
        interval_seconds: float = 10.0,
        stale_after_seconds: float = 90.0,
        max_job_seconds: float = 3600.0,
        monotonic: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if interval_seconds <= 0 or stale_after_seconds <= 0 or max_job_seconds <= 0:
            raise ValueError("heartbeat durations must be positive")
        self._path = path
        self._interval = interval_seconds
        self._stale_after = stale_after_seconds
        self._max_job = max_job_seconds
        self._monotonic = monotonic
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._last_progress = monotonic()
        self._busy_since: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def progress(self) -> None:
        with self._lock:
            self._last_progress = self._monotonic()

    @contextlib.contextmanager
    def working(self) -> Iterator[None]:
        with self._lock:
            self._busy_since = self._monotonic()
        try:
            yield
        finally:
            with self._lock:
                self._busy_since = None
                self._last_progress = self._monotonic()

    def healthy(self) -> bool:
        now = self._monotonic()
        with self._lock:
            if self._busy_since is not None:
                return now - self._busy_since <= self._max_job
            return now - self._last_progress <= self._stale_after

    def beat(self) -> bool:
        """Write the heartbeat file if the worker is healthy. Returns whether it was written."""
        if not self.healthy():
            return False
        temporary = self._path.with_name(f".{self._path.name}.tmp")
        temporary.write_text(f"{self._wall_clock():.0f}\n", encoding="ascii")
        os.replace(temporary, self._path)
        return True

    def start(self) -> None:
        self.beat()
        thread = threading.Thread(target=self._run, name="cii-heartbeat", daemon=True)
        self._thread = thread
        thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.beat()
            except OSError:
                continue  # a transient write failure shows up as a stale file, never as a crash

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        with contextlib.suppress(FileNotFoundError):
            self._path.unlink()


def check_heartbeat(
    path: Path,
    *,
    max_age_seconds: float = DEFAULT_MAX_AGE_SECONDS,
    wall_clock: Callable[[], float] = time.time,
) -> tuple[bool, str]:
    """``(ok, reason)`` for the heartbeat file; ``reason`` is a fixed token, never file content."""
    try:
        recorded = float(path.read_text(encoding="ascii").strip())
    except FileNotFoundError:
        return False, "heartbeat_missing"
    except (OSError, ValueError):
        return False, "heartbeat_unreadable"
    age = wall_clock() - recorded
    if age < -5.0:
        return False, "heartbeat_in_the_future"
    if age > max_age_seconds:
        return False, "heartbeat_stale"
    return True, "ok"


__all__ = ["DEFAULT_MAX_AGE_SECONDS", "HEARTBEAT_VARIABLE", "Heartbeat", "check_heartbeat"]
