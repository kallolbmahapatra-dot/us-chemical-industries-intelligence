"""The supervisor keeps the UI and API alive together, and stops them gracefully."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

from cii.deploy.supervisor import ChildSpec, Supervisor

ENV = {"PATH": os.environ.get("PATH", "")}


def _spec(name: str, code: str) -> ChildSpec:
    return ChildSpec(name, (sys.executable, "-c", code), ENV)


SLEEP = "import time; time.sleep(60)"


def test_a_child_that_exits_stops_the_other_and_fails_the_container() -> None:
    supervisor = Supervisor(
        [_spec("api", "import sys; sys.exit(3)"), _spec("ui", SLEEP)], grace_seconds=5, poll_seconds=0.05
    )
    started = time.monotonic()
    assert supervisor.run() == 3
    assert time.monotonic() - started < 10  # the sleeping sibling was terminated, not waited for


def test_a_clean_exit_of_one_child_still_counts_as_failure() -> None:
    supervisor = Supervisor(
        [_spec("api", "pass"), _spec("ui", SLEEP)], grace_seconds=5, poll_seconds=0.05
    )
    assert supervisor.run() == 1  # nothing that should run forever may stop quietly


def test_a_requested_stop_terminates_every_child_and_returns_zero() -> None:
    supervisor = Supervisor(
        [_spec("api", SLEEP), _spec("ui", SLEEP)], grace_seconds=5, poll_seconds=0.05
    )
    threading.Timer(0.5, supervisor.request_stop).start()
    assert supervisor.run() == 0
    assert all(process.poll() is not None for _spec_, process in supervisor._children)


def test_a_child_that_ignores_sigterm_is_killed_after_the_grace_period() -> None:
    stubborn = (
        "import signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "print('ready', flush=True)\n"
        "time.sleep(60)\n"
    )
    supervisor = Supervisor([_spec("ui", stubborn)], grace_seconds=0.5, poll_seconds=0.05)
    threading.Timer(1.0, supervisor.request_stop).start()
    started = time.monotonic()
    assert supervisor.run() == 0
    assert time.monotonic() - started < 10
    assert supervisor._children[0][1].returncode != 0


def test_each_child_gets_only_its_own_environment() -> None:
    probe = "import os, sys; sys.exit(0 if 'ONLY_FOR_API' in os.environ else 9)"
    api = ChildSpec("api", (sys.executable, "-c", probe), {**ENV, "ONLY_FOR_API": "1"})
    ui = ChildSpec("ui", (sys.executable, "-c", probe), dict(ENV))
    assert Supervisor([ui], grace_seconds=2, poll_seconds=0.05).run() == 9
    supervisor = Supervisor([api, _spec("ui", SLEEP)], grace_seconds=2, poll_seconds=0.05)
    threading.Timer(0.5, supervisor.request_stop).start()
    assert supervisor.run() in (0, 1)  # the api probe exits at once; either order is a stop


def test_at_least_one_child_is_required() -> None:
    with pytest.raises(ValueError):
        Supervisor([])
