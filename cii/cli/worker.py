"""Job worker process: ``python -m cii.cli.worker [--once] [--poll-seconds N]``.

Leases one job at a time from the job queue (PostgreSQL ``FOR UPDATE SKIP LOCKED`` when a
database is configured) and runs its handler (``cii.app_services.jobs``). Live operations stay
behind their gates: with the default configuration SEC egress, artifact uploads and Qdrant
writes are all refused, so a worker started without owner authorization fails such jobs with
their gate's error instead of contacting a service.

``--once`` runs due jobs until none is left and exits (for cron-style scheduling and tests).
Without it the worker polls until interrupted (SIGINT/SIGTERM end it after the current job).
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
from collections.abc import Sequence
from pathlib import Path
from types import FrameType

from cii.app_services.composition import build_application, secret_values
from cii.app_services.jobs import job_handlers
from cii.config import Settings
from cii.observability.logging import configure_logging
from cii.platform.jobs.heartbeat import HEARTBEAT_VARIABLE, Heartbeat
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
    return parser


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
    heartbeat: Heartbeat | None = None
    if args.heartbeat_file and not args.once:
        heartbeat = Heartbeat(
            Path(args.heartbeat_file), stale_after_seconds=args.poll_seconds * 3 + 30.0
        )
        heartbeat.start()
    try:
        if args.once:
            runs = worker.run_until_idle()
            _log.info("worker finished jobs=%d", len(runs))
            return 0
        while not stop.is_set():
            if heartbeat is None:
                ran = worker.run_once()
            else:
                with heartbeat.working():
                    ran = worker.run_once()
            if ran is None:
                stop.wait(args.poll_seconds)
        return 0
    finally:
        if heartbeat is not None:
            heartbeat.stop()
        app.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
