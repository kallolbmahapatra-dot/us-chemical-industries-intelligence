"""Worker heartbeat: refreshed only while the worker makes progress."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from cii.platform.jobs.heartbeat import Heartbeat, check_heartbeat


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _heartbeat(tmp_path: Path, clock: Clock, **kwargs: float) -> Heartbeat:
    return Heartbeat(tmp_path / "hb", monotonic=clock, wall_clock=clock, **kwargs)


def test_an_idle_loop_that_keeps_polling_stays_healthy(tmp_path: Path) -> None:
    clock = Clock()
    beat = _heartbeat(tmp_path, clock, stale_after_seconds=60)
    assert beat.beat() and check_heartbeat(tmp_path / "hb", wall_clock=clock) == (True, "ok")
    clock.now += 50
    beat.progress()
    clock.now += 50
    assert beat.beat()  # 50 s since the last poll: still fresh


def test_a_wedged_loop_stops_refreshing_and_the_file_goes_stale(tmp_path: Path) -> None:
    clock = Clock()
    beat = _heartbeat(tmp_path, clock, stale_after_seconds=60)
    assert beat.beat()
    clock.now += 61  # no progress() call for longer than the allowance
    assert beat.healthy() is False and beat.beat() is False
    clock.now += 100
    assert check_heartbeat(tmp_path / "hb", max_age_seconds=120, wall_clock=clock) == (
        False,
        "heartbeat_stale",
    )


def test_a_running_job_counts_as_progress_but_only_up_to_the_job_limit(tmp_path: Path) -> None:
    clock = Clock()
    beat = _heartbeat(tmp_path, clock, stale_after_seconds=60, max_job_seconds=600)
    with beat.working():
        clock.now += 500  # a long job, far beyond the idle allowance
        assert beat.healthy()
        clock.now += 200  # beyond the per-job limit
        assert not beat.healthy()
    assert beat.healthy()  # finishing a job counts as progress


def test_check_reports_fixed_tokens(tmp_path: Path) -> None:
    clock = Clock()
    path = tmp_path / "hb"
    assert check_heartbeat(path, wall_clock=clock) == (False, "heartbeat_missing")
    path.write_text("not a number", encoding="ascii")
    assert check_heartbeat(path, wall_clock=clock) == (False, "heartbeat_unreadable")
    path.write_text(f"{clock.now + 3600:.0f}", encoding="ascii")
    assert check_heartbeat(path, wall_clock=clock) == (False, "heartbeat_in_the_future")


def test_the_thread_refreshes_the_file_and_stop_removes_it(tmp_path: Path) -> None:
    beat = Heartbeat(tmp_path / "hb", interval_seconds=0.05)
    beat.start()
    first = (tmp_path / "hb").read_text(encoding="ascii")
    time.sleep(0.3)
    assert (tmp_path / "hb").exists() and float(first) > 0
    beat.stop()
    assert not (tmp_path / "hb").exists()


def test_durations_must_be_positive(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        Heartbeat(tmp_path / "hb", interval_seconds=0)
