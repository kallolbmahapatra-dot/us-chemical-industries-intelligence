"""A deliberately small process supervisor for the ``web`` container.

The web container runs two processes that must live and die together: the Streamlit UI on the
public port and the API on a loopback port. The rules are the minimum an orchestrator needs:

* both are started with their own environment (the UI never receives provider secrets);
* if **either** exits while no stop was requested, the other is stopped and the supervisor exits
  non-zero, so the container fails its health check or restarts instead of serving a UI whose
  backend is gone;
* on SIGTERM/SIGINT both children get SIGTERM, up to ``grace_seconds`` to finish in-flight work,
  and then SIGKILL. The supervisor returns 0 for a requested stop.

It is not a general init system: it does not restart children and it does not reap strangers.
Run the container with the platform's init option (``docker run --init``) when that matters.
"""

from __future__ import annotations

import logging
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from types import FrameType

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ChildSpec:
    name: str
    argv: tuple[str, ...]
    env: Mapping[str, str]
    cwd: str | None = None


class Supervisor:
    def __init__(
        self,
        specs: Sequence[ChildSpec],
        *,
        grace_seconds: float = 25.0,
        poll_seconds: float = 0.25,
        spawn: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen,
    ) -> None:
        if not specs:
            raise ValueError("at least one child is required")
        self._specs = list(specs)
        self._grace = grace_seconds
        self._poll = poll_seconds
        self._spawn = spawn
        self._stop = threading.Event()
        self._children: list[tuple[ChildSpec, subprocess.Popen[bytes]]] = []

    def request_stop(self) -> None:
        self._stop.set()

    def install_signal_handlers(self) -> None:
        def _handler(_signum: int, _frame: FrameType | None) -> None:
            self.request_stop()

        signal.signal(signal.SIGTERM, _handler)
        signal.signal(signal.SIGINT, _handler)

    def run(self) -> int:
        try:
            for spec in self._specs:
                process = self._spawn(
                    list(spec.argv), env=dict(spec.env), cwd=spec.cwd, close_fds=True
                )
                self._children.append((spec, process))
                _log.info("started child=%s", spec.name)
            return self._wait()
        finally:
            self._terminate_all()

    def _wait(self) -> int:
        while not self._stop.wait(self._poll):
            for spec, process in self._children:
                code = process.poll()
                if code is not None:
                    _log.error("child exited unexpectedly child=%s exit_code=%s", spec.name, code)
                    return code if code > 0 else 1
        _log.info("stop requested; terminating children")
        return 0

    def _terminate_all(self) -> None:
        running = [(spec, p) for spec, p in self._children if p.poll() is None]
        for _spec, process in running:
            process.terminate()
        deadline = time.monotonic() + self._grace
        for spec, process in running:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                process.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                _log.warning("child did not stop in time; killing child=%s", spec.name)
                process.kill()
                process.wait()


__all__ = ["ChildSpec", "Supervisor"]
