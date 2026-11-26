"""The worker process: one-shot runs, the maintenance schedule hook and the heartbeat publisher."""

from __future__ import annotations

from pathlib import Path

import pytest

from cii.app_services.composition import Overrides, build_application
from cii.cli import worker as worker_cli
from cii.config import Settings
from cii.contracts.enums import ErrorCode, JobType
from cii.contracts.errors import StorageError
from cii.platform.jobs.scheduler import MaintenanceScheduler
from tests.helpers import BASE_ENV


def test_a_one_shot_run_without_a_database_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for key, value in {**BASE_ENV, "CII_WORK_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("CII_DATABASE_URL", raising=False)
    assert worker_cli.main(["--once"]) == 0


def test_without_a_database_no_heartbeat_is_published(tmp_path: Path) -> None:
    app = build_application(
        Settings.from_env({**BASE_ENV, "CII_WORK_DIR": str(tmp_path)}),
        overrides=Overrides(use_database=False),
    )
    try:
        assert worker_cli._publisher(app, "host:1") is None
    finally:
        app.close()


class _FailingQueue:
    def enqueue(self, spec: object) -> object:
        raise StorageError(
            ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="down", details={}
        )


def test_a_schedule_failure_is_logged_and_does_not_stop_the_worker(
    caplog: pytest.LogCaptureFixture,
) -> None:
    scheduler = MaintenanceScheduler(_FailingQueue())  # type: ignore[arg-type]
    with caplog.at_level("WARNING", logger="cii.cli.worker"):
        worker_cli._enqueue_due(scheduler)  # must not raise
    worker_cli._enqueue_due(None)
    assert JobType.retention_gc in scheduler.job_types
    assert "maintenance schedule not enqueued error_code=STORE_WRITE_FAILED" in caplog.text
