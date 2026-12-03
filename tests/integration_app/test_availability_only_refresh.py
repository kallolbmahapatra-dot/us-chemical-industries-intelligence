"""The operator's availability-only refresh (``cii.cli.availability_refresh``), 2026-12-03.

The documented operator paths are broader than an availability refresh: the bootstrap ``corpus`` stage ingests
filings, and the worker's ``availability_refresh`` handler chains ``filing_ingest`` / ``index_build`` jobs. These tests
pin what the narrow command does and does not do, in the offline synthetic world (tests/e2e_offline/scenario.py):

* SEC is asked for each issuer's submissions (HTTP 200 observed) before a check is recorded;
* a new ``succeeded`` availability run is persisted, with the approved rules (same tier as the pipeline's run);
* no job is enqueued, although the worker's handler would queue a ``filing_ingest`` for the same issuer;
* Company Facts are not projected into ``financial_fact``;
* an SEC failure or a cached (unrequested) snapshot is a failure: the previous check stands, the run is partial;
* a real run is refused without ``--acknowledge-write-set`` and, in production, without ``--confirm-production``.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cii.app_services.composition import Application, build_application
from cii.app_services.jobs import JobHandlers, research_refresh_issuers
from cii.cli import availability_refresh as cmd
from cii.contracts.enums import DiscoverySourceKind, JobType, PublishedTier
from cii.contracts.facts import FactQuery
from cii.contracts.issuer import DiscoverySource
from cii.platform.clock import FixedClock
from tests.e2e_offline import scenario
from tests.fakes.sec import status
from tests.helpers import BASE_ENV
from tests.unit.observability.logstate import preserved_logging


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """``cmd.main`` calls ``configure_logging`` (the ``cii`` logger stops propagating); leave no trace of it."""
    with preserved_logging():
        yield


def _world(tmp_path: Path) -> tuple[Application, cmd.ObservingTransport, Any]:
    """Discovery and one availability evaluation (as the bootstrap's steps 1-2), without ingestion."""
    providers = scenario.providers(tmp_path)
    base = providers.overrides(None)
    transport = cmd.ObservingTransport(base.sec_transport)
    settings = dataclasses.replace(scenario.settings(tmp_path / "work"), work_dir=None)
    app = build_application(settings, overrides=dataclasses.replace(base, sec_transport=transport))
    app.discovery.run_discovery(DiscoverySource(kind=DiscoverySourceKind.submissions_api))
    first = app.availability.evaluate(scenario.ISSUER_ID, download_test=True)
    assert first.run_status == "succeeded" and first.published_tier is PublishedTier.A
    return app, transport, providers


def _two_days_later(app: Application) -> None:
    """The refresh runs after the 48-hour window; the SEC response cache (TTL 12 h) has expired, as in a fresh process."""
    assert isinstance(app.clock, FixedClock)
    app.clock.advance(timedelta(hours=50))


def _quiet(_event: dict[str, Any]) -> None:
    return None


def test_selection_is_the_scheduled_refresh_selection(tmp_path: Path) -> None:
    app, _transport, _providers = _world(tmp_path)
    selected = research_refresh_issuers(app.catalogue_repo)
    assert [r.cik for r in selected] == [scenario.CIK]


def test_refresh_asks_sec_then_records_a_new_succeeded_run_and_queues_nothing(
    tmp_path: Path,
) -> None:
    app, transport, providers = _world(tmp_path)
    before = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert before is not None
    _two_days_later(app)
    requests_before = len(providers.sec.requests)

    summary = cmd.run_refresh(app, transport, progress=_quiet)

    assert summary.complete and (summary.issuers_total, summary.succeeded, summary.failed) == (
        1,
        1,
        0,
    )
    outcome = summary.issuers[0]
    assert outcome.status == "succeeded" and outcome.submissions_http_status == 200
    assert outcome.companyfacts_http_status == 200
    assert f"/submissions/CIK{scenario.CIK}.json" in providers.sec.paths[requests_before:]
    after = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert after is not None and str(after.result.run_id) == outcome.availability_run_id
    assert after.result.run_id != before.result.run_id
    assert after.result.check_time == before.result.check_time + timedelta(hours=50)
    assert after.result.published_tier is before.result.published_tier  # same approved rules
    assert summary.jobs_before == summary.jobs_after == {"total": 0} and summary.jobs_unchanged
    assert app.jobs.list_jobs(limit=50) == []


def test_the_worker_handler_would_have_queued_an_ingest_for_the_same_issuer(tmp_path: Path) -> None:
    """Why the command exists: the job path chains ingestion, which this authorization excludes."""
    app, _transport, _providers = _world(tmp_path)
    _two_days_later(app)
    job = SimpleNamespace(job_id="j1", job_type=JobType.availability_refresh, payload={})
    JobHandlers(app).availability_refresh(job)  # type: ignore[arg-type]
    queued = app.jobs.list_jobs(limit=50)
    assert [j.job_type for j in queued] == [JobType.filing_ingest]


def test_company_facts_are_not_projected_into_financial_fact(tmp_path: Path) -> None:
    app, transport, _providers = _world(tmp_path)
    facts_before = app.facts.query(FactQuery(issuer_id=scenario.ISSUER_ID))
    calls: list[object] = []
    original = app.facts.load_companyfacts

    def spy(*args: object, **kwargs: object) -> object:
        calls.append(args)
        return original(*args, **kwargs)  # type: ignore[arg-type]

    app.facts.load_companyfacts = spy  # type: ignore[method-assign]
    _two_days_later(app)
    summary = cmd.run_refresh(app, transport, progress=_quiet)
    assert summary.complete and summary.fact_projection_disabled
    assert calls == []
    assert app.facts.query(FactQuery(issuer_id=scenario.ISSUER_ID)) == facts_before


def test_an_sec_failure_keeps_the_previous_check_and_the_refresh_is_partial(tmp_path: Path) -> None:
    app, transport, providers = _world(tmp_path)
    before = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert before is not None
    providers.sec.add(
        f"/submissions/CIK{scenario.CIK}.json", status(503), status(503), status(503), status(503)
    )
    providers.sec._routes[f"/submissions/CIK{scenario.CIK}.json"].pop(
        0
    )  # drop the 200 queued first
    _two_days_later(app)
    app.sec._sleep = lambda _seconds: None  # retries without waiting

    summary = cmd.run_refresh(app, transport, progress=_quiet)

    assert not summary.complete and (summary.succeeded, summary.failed) == (0, 1)
    outcome = summary.issuers[0]
    assert outcome.status == "failed" and outcome.stage == "sec_submissions"
    assert outcome.failure_code is not None and outcome.retryable is True
    after = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert after is not None and after.result.run_id == before.result.run_id  # still overdue
    report = cmd.render_report(summary)
    assert report.startswith("# Availability-only refresh report") and "PARTIAL - 1 of 1" in report


def test_a_snapshot_served_without_an_sec_request_is_not_a_refresh(tmp_path: Path) -> None:
    """Within the cache TTL the client answers from cache: no HTTP 200 in this run, so no check is recorded."""
    app, transport, _providers = _world(tmp_path)  # same instant: the submissions are still cached
    before = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    summary = cmd.run_refresh(app, transport, progress=_quiet)
    outcome = summary.issuers[0]
    assert outcome.status == "failed" and outcome.failure_code == "SUBMISSIONS_NOT_FETCHED"
    after = app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert before is not None and after is not None and after.result.run_id == before.result.run_id


def test_dry_run_requests_nothing_and_writes_nothing(tmp_path: Path) -> None:
    app, transport, providers = _world(tmp_path)
    _two_days_later(app)
    requests_before = len(providers.sec.requests)
    runs_before = app.catalogue_repo.latest_availability(scenario.ISSUER_ID)
    events: list[dict[str, Any]] = []
    summary = cmd.run_refresh(app, transport, dry_run=True, progress=events.append)
    assert summary.dry_run and summary.issuers == [] and summary.issuers_total == 1
    assert len(providers.sec.requests) == requests_before
    assert app.catalogue_repo.latest_availability(scenario.ISSUER_ID) == runs_before
    assert [e["event"] for e in events] == ["refresh_selected", "would_refresh"]
    assert "DRY RUN" in cmd.render_report(summary)


def _env(**extra: str) -> dict[str, str]:
    env = {**BASE_ENV, "CII_SESSION_HMAC_KEY": scenario.HMAC_KEY}
    env.update(extra)
    return env


def test_a_real_run_without_the_write_set_acknowledgement_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = _env(
        CII_DATABASE_URL="postgresql://u:p@db.invalid:5432/x",
        CII_SEC_EGRESS_AUTHORIZED="true",
        CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET="cii-artifacts",
    )
    assert cmd.main([], env=env) == cmd.EXIT_REFUSED
    reasons = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["reasons"]
    assert any("--acknowledge-write-set" in r for r in reasons)


def test_production_needs_confirmation_egress_and_a_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    env = _env(CII_ENVIRONMENT="production")
    env.pop("CII_DATABASE_URL", None)
    env.pop("CII_SEC_EGRESS_AUTHORIZED", None)
    assert cmd.main(["--acknowledge-write-set"], env=env) == cmd.EXIT_REFUSED
    out = capsys.readouterr().out.strip().splitlines()[-1]
    assert "refresh_refused" in out
    reasons = " ".join(json.loads(out)["reasons"])
    assert "database" in reasons and "SEC egress" in reasons and "--confirm-production" in reasons


def test_the_worker_database_role_is_used_and_no_persistent_cache(tmp_path: Path) -> None:
    env = _env(
        CII_DATABASE_URL="postgresql://app@db.invalid:5432/x",
        CII_WORKER_DATABASE_URL="postgresql://worker@db.invalid:5432/x",
        CII_WORK_DIR=str(tmp_path / "persistent"),
    )
    settings = cmd.settings_for_refresh(env)
    assert settings.database_url == "postgresql://worker@db.invalid:5432/x"
    assert settings.work_dir is None


def test_the_bootstrap_role_stage_runs_only_the_refresh_and_needs_the_acknowledgement() -> None:
    """The ``availability`` container stage calls the command and nothing else (no provider check, no ingest)."""
    from cii.deploy import bootstrap_role

    assert "availability" in bootstrap_role.STAGES
    state = bootstrap_role.BootstrapState()
    env = _env(
        CII_BOOTSTRAP_STAGE="availability",
        CII_DATABASE_URL="postgresql://u:p@db.invalid:5432/x",
        CII_SEC_EGRESS_AUTHORIZED="true",
        CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET="cii-artifacts",
    )
    bootstrap_role._work(env, state)
    events = list(state.events)
    assert state.phase == "failed" and state.error == "availability refresh refused"
    assert [e["event"] for e in events] == ["bootstrap_stage", "refresh_refused"]
    assert any("--acknowledge-write-set" in r for r in events[-1]["reasons"])
