"""Data refresh: a refresh carries new filings all the way to the serving index (Fix 6).

Before: ``availability_refresh`` registered new filings but nothing queued their ingestion, and
``filing_ingest`` queued no indexing, so a refresh never made a new filing searchable; a failed
ingest was recorded as a succeeded job. Offline synthetic world (tests/e2e_offline/scenario.py).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from cii.app_services.composition import build_application
from cii.app_services.jobs import JobHandlers, job_handlers
from cii.contracts.enums import DiscoverySourceKind, ErrorCode, JobStatus, JobSubjectType, JobType
from cii.contracts.errors import CIIError
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import DiscoverySource
from cii.contracts.jobs import JobSpec
from cii.platform.jobs.worker import Worker
from tests.e2e_offline import scenario


def _app(tmp_path: Path):  # type: ignore[no-untyped-def]
    providers = scenario.providers(tmp_path)
    return build_application(scenario.settings(tmp_path / "work"), overrides=providers.overrides(None))


def _jobs(app):  # type: ignore[no-untyped-def]
    return {j.job_type: j for j in app.jobs.list_jobs(limit=50)}


def test_a_refresh_queues_the_latest_10k_ingest_and_the_worker_runs_it(tmp_path: Path) -> None:
    app = _app(tmp_path)
    app.discovery.run_discovery(DiscoverySource(kind=DiscoverySourceKind.submissions_api))
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.availability_refresh,
            subject_type=JobSubjectType.issuer,
            subject_key=scenario.CIK,
            requested_by="test",
            payload={"issuer_ids": [str(issuer_id_for(scenario.CIK))]},
        )
    )
    worker = Worker(app.jobs, job_handlers(app), worker_id="test", events=app.job_events)
    runs = worker.run_until_idle(max_jobs=10)
    kinds = [run.job.job_type for run in runs]
    assert kinds[:2] == [JobType.availability_refresh, JobType.filing_ingest]
    jobs = _jobs(app)
    assert jobs[JobType.filing_ingest].status is JobStatus.succeeded
    assert jobs[JobType.filing_ingest].subject_key == scenario.TENK
    tenk = app.filings.get_filing(scenario.TENK)
    assert tenk.stage_status.parse.value == "succeeded"
    assert JobType.index_build not in jobs  # no serving index yet: nothing to build into

    # a second refresh does not queue the same ingest again (idempotency key / already parsed)
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.availability_refresh,
            subject_type=JobSubjectType.issuer,
            subject_key=scenario.CIK,
            requested_by="test",
            payload={"issuer_ids": [str(issuer_id_for(scenario.CIK))]},
        )
    )
    again = worker.run_until_idle(max_jobs=10)
    assert [run.job.job_type for run in again] == [JobType.availability_refresh]


def test_an_ingested_filing_is_indexed_into_the_serving_index(tmp_path: Path) -> None:
    app = _app(tmp_path)
    scenario.run_pipeline(app)  # 10-K ingested, serving index active
    tenq = app.filings.get_filing(scenario.TENQ)
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.filing_ingest,
            subject_type=JobSubjectType.filing,
            subject_key=scenario.TENQ,
            requested_by="test",
            payload={"filing_id": str(tenq.filing_id)},
        )
    )
    worker = Worker(app.jobs, job_handlers(app), worker_id="test", events=app.job_events)
    runs = worker.run_until_idle(max_jobs=10)
    assert [run.job.job_type for run in runs] == [JobType.filing_ingest, JobType.index_build]
    assert all(run.outcome.outcome == "succeeded" for run in runs)
    completeness = app.index_service.filing_completeness([tenq.filing_id])[tenq.filing_id]
    assert completeness.state == "complete" and completeness.upserted > 0
    assert app.filings.get_filing(scenario.TENQ).stage_status.index.value == "succeeded"


def test_an_ingest_that_reports_an_error_fails_its_job() -> None:
    outcome = SimpleNamespace(error_code=ErrorCode.PARSE_DECODE_FAILED, last_successful_stage="fetched")
    app = SimpleNamespace(ingestion=SimpleNamespace(ingest_filing=lambda *_a, **_k: outcome))
    job = SimpleNamespace(
        job_id=uuid4(), job_type=JobType.filing_ingest, payload={"filing_id": str(uuid4())}
    )
    with pytest.raises(CIIError) as caught:
        JobHandlers(app).filing_ingest(job)  # type: ignore[arg-type]
    assert caught.value.code is ErrorCode.PARSE_DECODE_FAILED
    assert caught.value.retryable is False


# --- scheduled refresh (remediation 2026-12-02): an availability check is recorded only after SEC was asked ---


def _scheduled_refresh(app) -> None:  # type: ignore[no-untyped-def]
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.availability_refresh,
            subject_type=JobSubjectType.issuer,
            subject_key="scheduled",
            requested_by="test-scheduler",
            payload={},  # no issuer_ids: every research-eligible issuer
        )
    )


def test_a_scheduled_refresh_fetches_sec_submissions_before_recording_a_check(tmp_path: Path) -> None:
    """It used to evaluate the stored submissions snapshots (``refresh_batch``) and record a succeeded check
    -- restarting the 48-hour clock behind the answers' overdue notice -- without one SEC request."""
    app = _app(tmp_path)
    scenario.run_pipeline(app)
    issuer_id = issuer_id_for(scenario.CIK)
    before = app.catalogue_repo.latest_successful_availability(issuer_id)
    fetched: list[str] = []
    refresh = app.discovery.refresh_issuer

    def counting(cik: str, **kwargs):  # type: ignore[no-untyped-def]
        fetched.append(cik)
        return refresh(cik, **kwargs)

    app.discovery.refresh_issuer = counting  # type: ignore[method-assign]
    _scheduled_refresh(app)
    runs = Worker(app.jobs, job_handlers(app), worker_id="test", events=app.job_events).run_until_idle(max_jobs=10)
    assert runs[0].job.job_type is JobType.availability_refresh and runs[0].outcome.outcome == "succeeded"
    assert scenario.CIK in fetched  # SEC was asked first
    after = app.catalogue_repo.latest_successful_availability(issuer_id)
    assert after is not None and before is not None and after.result.run_id != before.result.run_id


def test_a_scheduled_refresh_whose_sec_request_fails_does_not_clear_the_overdue_check(tmp_path: Path) -> None:
    app = _app(tmp_path)
    scenario.run_pipeline(app)
    issuer_id = issuer_id_for(scenario.CIK)
    before = app.catalogue_repo.latest_successful_availability(issuer_id)
    assert before is not None

    def unavailable(cik: str, **_kwargs):  # type: ignore[no-untyped-def]
        raise CIIError(ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="SEC is unavailable.")

    app.discovery.refresh_issuer = unavailable  # type: ignore[method-assign]
    _scheduled_refresh(app)
    runs = Worker(app.jobs, job_handlers(app), worker_id="test", events=app.job_events).run_until_idle(max_jobs=1)
    assert runs[0].outcome.outcome in ("retry", "failed")  # never recorded as a completed refresh
    after = app.catalogue_repo.latest_successful_availability(issuer_id)
    assert after is not None and after.result.run_id == before.result.run_id  # the last real check stands
    assert after.result.check_time == before.result.check_time
