"""Job worker process: ``python -m cii.cli.worker [--once] [--poll-seconds N]``.

Leases one job at a time from the job queue (PostgreSQL ``FOR UPDATE SKIP LOCKED`` when a
database is configured) and runs its handler (``cii.app_services.jobs``). Live operations stay
behind their gates: with the default configuration SEC egress, artifact uploads and Qdrant
writes are all refused, so a worker started without owner authorization fails such jobs with
their gate's error instead of contacting a service.

``--once`` runs due jobs until none is left and exits (for cron-style scheduling and tests).
Without it the worker polls until interrupted (SIGINT/SIGTERM end it after the current job).

Maintenance schedule (G §11): when the worker can run ``retention_gc`` (a database is
configured), it enqueues the daily retention job itself (``MaintenanceScheduler``; idempotent per
day, so restarts and parallel workers enqueue it once). ``--no-schedule`` turns this off.

Liveness: while polling, the worker refreshes its heartbeat file (``--heartbeat-file``) for the
container health check and, when a database is configured, its ``worker_heartbeat`` row, which the
web service reads to report whether a worker is making progress (cross-service readiness).
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import sys
import threading
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from types import FrameType

from cii import __version__
from cii.app_services.composition import Application, build_application, secret_values
from cii.app_services.jobs import job_handlers
from cii.config import Settings
from cii.contracts.enums import JobType
from cii.contracts.errors import CIIError
from cii.observability.logging import configure_logging
from cii.platform.jobs.heartbeat import HEARTBEAT_VARIABLE, Heartbeat
from cii.platform.jobs.scheduler import MaintenanceScheduler
from cii.platform.jobs.worker import Worker

_log = logging.getLogger(__name__)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-worker", description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="run due jobs, then exit")
    parser.add_argument(
        "--poll-seconds", type=float, default=5.0, help="idle wait between polls (1-300)"
    )
    parser.add_argument(
        "--heartbeat-file",
        default=os.environ.get(HEARTBEAT_VARIABLE, "").strip() or None,
        help=f"liveness file refreshed while the worker makes progress (env {HEARTBEAT_VARIABLE})",
    )
    parser.add_argument(
        "--no-schedule",
        action="store_true",
        help="do not enqueue the daily maintenance jobs (retention GC)",
    )
    return parser


def _enqueue_due(scheduler: MaintenanceScheduler | None) -> None:
    if scheduler is None:
        return
    try:
        for ref in scheduler.enqueue_due():
            _log.info(
                "scheduled job_type=%s deduplicated=%s", ref.job_type.value, ref.deduplicated
            )
    except CIIError as exc:  # a database hiccup must not stop the worker; the next poll retries
        _log.warning("maintenance schedule not enqueued error_code=%s", exc.code.value)


def _publisher(app: Application, worker_id: str) -> Callable[[], None] | None:
    if app.database is None:
        return None
    started_at = app.clock.now()

    def publish() -> None:
        app.worker_heartbeats.beat(worker_id, started_at=started_at, app_version=__version__)

    return publish


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not 1.0 <= args.poll_seconds <= 300.0:
        print("--poll-seconds must be between 1 and 300", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    configure_logging(
        settings.log_level,
        secret_values=secret_values(settings),
        production=settings.environment == "production",
        stream=sys.stderr,
    )
    app = build_application(settings)
    worker_id = f"{socket.gethostname()[:40]}:{uuid.uuid4().hex[:8]}"
    worker = Worker(app.jobs, job_handlers(app), worker_id=worker_id, events=app.job_events)
    stop = threading.Event()

    def _stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    _log.info("worker started job_types=%s", ",".join(sorted(t.value for t in worker.job_types)))
    scheduler = (
        MaintenanceScheduler(app.jobs, clock=app.clock)
        if not args.no_schedule and JobType.retention_gc in worker.job_types
        else None
    )
    publish = _publisher(app, worker_id)
    heartbeat: Heartbeat | None = None
    if (args.heartbeat_file or publish is not None) and not args.once:
        heartbeat = Heartbeat(
            Path(args.heartbeat_file) if args.heartbeat_file else None,
            stale_after_seconds=args.poll_seconds * 3 + 30.0,
            publish=publish,
        )
        heartbeat.start()
    try:
        if args.once:
            _enqueue_due(scheduler)
            runs = worker.run_until_idle()
            _log.info("worker finished jobs=%d", len(runs))
            return 0
        while not stop.is_set():
            _enqueue_due(scheduler)
            if heartbeat is None:
                ran = worker.run_once()
            else:
                heartbeat.progress()
                with heartbeat.working():
                    ran = worker.run_once()
            if ran is None:
                stop.wait(args.poll_seconds)
        return 0
    finally:
        if heartbeat is not None:
            heartbeat.stop()
        if publish is not None:
            try:
                app.worker_heartbeats.remove(worker_id)
            except CIIError:
                _log.warning("worker heartbeat row not removed")
        app.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
