"""The daily SEC monitor (``cii.cli.daily_monitor``): monitoring every day, downstream processing only on a change.

Every test runs the real composition (catalogue, registry, availability rules, ingestion, the job chain, the
incremental index build on the in-process Qdrant fake, hybrid retrieval) over the synthetic offline SEC. Failures are
simulated with fake SEC responses or with a failing service call. Nothing here is a live production test.

The numbered comments (# 1 … # 24) map the tests to the scenarios that the daily-monitoring mandate requires.
"""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from cii.app_services.composition import Application, build_application
from cii.cli import daily_monitor as dm
from cii.cli.availability_refresh import ObservingTransport
from cii.contracts.enums import ErrorCode, JobStatus, JobType, PublishedTier
from cii.contracts.errors import CIIError
from cii.contracts.facts import FactQuery
from cii.platform.clock import FixedClock
from tests.e2e_offline import scenario
from tests.fakes.sec import fixture_bytes, fixture_json, ok, ok_json, raises, status
from tests.helpers import BASE_ENV
from tests.integration_app.second_issuer import CIK2, add_second_issuer, run_two_issuer_pipeline
from tests.unit.observability.logstate import preserved_logging

NEW_10K = "0009990001-26-000070"
NEW_10KA = "0009990001-26-000080"
SUBMISSIONS = f"/submissions/CIK{scenario.CIK}.json"
FACTS = f"/api/xbrl/companyfacts/CIK{scenario.CIK}.json"
DAY1, DAY2, DAY3 = date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 19)


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    with preserved_logging():
        yield


@dataclasses.dataclass
class World:
    app: Application
    transport: ObservingTransport
    providers: Any
    events: list[dict[str, Any]] = dataclasses.field(default_factory=list)

    def run(self, day: date, **kwargs: Any) -> dm.DailySummary:
        return dm.run_daily(self.app, self.transport, run_date=day, dry_run=False, progress=self.events.append, **kwargs)

    def later(self, hours: int) -> None:
        assert isinstance(self.app.clock, FixedClock)
        self.app.clock.advance(timedelta(hours=hours))

    def jobs(self) -> list[Any]:
        return self.app.jobs.list_jobs(limit=200)

    def facts(self) -> int:
        return len(self.app.facts.query(FactQuery(issuer_id=scenario.ISSUER_ID)))


def world(tmp_path: Path, *, two_issuers: bool = False) -> World:
    """The deployed state: discovery, availability, ingestion and an active serving index; then 50 hours pass."""
    providers = scenario.providers(tmp_path, candidate_ciks=(scenario.CIK, CIK2) if two_issuers else (scenario.CIK,))
    if two_issuers:
        add_second_issuer(providers.sec)
    base = providers.overrides(None)
    transport = ObservingTransport(base.sec_transport)
    settings = dataclasses.replace(scenario.settings(tmp_path / "work"), work_dir=None)
    app = build_application(settings, overrides=dataclasses.replace(base, sec_transport=transport))
    run_two_issuer_pipeline(app) if two_issuers else scenario.run_pipeline(app)
    w = World(app, transport, providers)
    w.later(50)
    return w


def _submissions_with(*entries: dict[str, Any]) -> dict[str, Any]:
    sub = copy.deepcopy(fixture_json(f"submissions_CIK{scenario.CIK}.json"))
    recent = sub["filings"]["recent"]
    for entry in entries:
        for key in recent:
            recent[key].insert(0, entry.get(key, recent[key][-1]))
    return sub


def _entry(accession: str, form: str, filed: str, report: str, document: str) -> dict[str, Any]:
    return {"accessionNumber": accession, "filingDate": filed, "reportDate": report, "acceptanceDateTime": f"{filed}T16:05:00.000Z",
            "form": form, "core_type": form, "primaryDocument": document, "primaryDocDescription": form, "items": "",
            "size": 123456, "isXBRL": 1, "isInlineXBRL": 1}


def publish_new_10k(w: World, *, document_ok: bool = True) -> None:
    """SEC now lists a new annual report (a new accession) and serves its archive files."""
    w.providers.sec._routes[SUBMISSIONS] = [ok_json(_submissions_with(_entry(NEW_10K, "10-K", "2026-06-16", "2026-03-31", "syn-20260331k.htm")))]
    directory = f"/Archives/edgar/data/9990001/{NEW_10K.replace('-', '')}"
    headers = (fixture_bytes(f"{scenario.TENK}-index-headers.html").decode()
               .replace(scenario.TENK, NEW_10K).replace(scenario.TENK.replace("-", ""), NEW_10K.replace("-", ""))
               .replace("syn-20251231.htm", "syn-20260331k.htm"))
    w.providers.sec.add(f"{directory}/{NEW_10K}-index-headers.html", ok(headers.encode()))
    document = (scenario.INGESTION_FIXTURES / "synthetic_10k.htm").read_text(encoding="utf-8").replace("Environmental permits", "Updated environmental permits")
    w.providers.sec.add(f"{directory}/syn-20260331k.htm", ok(document.encode()) if document_ok else status(404))


def issuer(summary: dm.DailySummary, cik: str = scenario.CIK) -> dm.IssuerReport:
    return next(i for i in summary.issuers if i.cik == cik)


# --- monitoring with no change ----------------------------------------------------------------------------------


def test_no_change_records_the_sec_check_and_does_nothing_else(tmp_path: Path) -> None:  # 1, 6, 23
    w = world(tmp_path)
    facts_before, jobs_before = w.facts(), {j.job_id for j in w.jobs()}
    previous = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    summary = w.run(DAY1)
    report = issuer(summary)
    assert summary.status == "succeeded" and summary.issuers_checked == 1
    assert report.check["submissions_http_status"] == 200  # a genuine (fake-SEC) answer in this run
    assert report.changes == [] and report.decisions == ["no_change: availability recorded, nothing else done"]
    assert report.companyfacts == "unchanged" and w.facts() == facts_before  # 6: no re-projection
    new_jobs = [j for j in w.jobs() if j.job_id not in jobs_before]
    assert [j.job_type for j in new_jobs] == [JobType.availability_refresh]  # only the day's run lock: no ingest, no index (23)
    assert new_jobs[0].status is JobStatus.succeeded
    latest = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert latest is not None and previous is not None and latest.result.run_id != previous.result.run_id


# --- filings ----------------------------------------------------------------------------------------------------


def test_a_new_10k_is_ingested_indexed_and_searchable(tmp_path: Path) -> None:  # 2, 22
    w = world(tmp_path)
    publish_new_10k(w)
    summary = w.run(DAY1)
    report = issuer(summary)
    assert {"new_filings", "new_latest_10k", "submissions_snapshot_changed"} <= set(report.changes)
    assert report.new_filings == [{"accession": NEW_10K, "form": "10-K", "amendment": False}]
    assert report.decisions == ["queue_filing_ingest"]
    outcomes = [(j["type"], j["outcome"]) for j in summary.downstream["jobs"]]
    assert outcomes == [("filing_ingest", "succeeded"), ("index_build", "succeeded")]
    assert summary.downstream["verification"] == [{"cik": scenario.CIK, "accession": NEW_10K, "status": "searchable", "hits": 3}]
    assert summary.status == "succeeded"


def test_an_already_processed_filing_is_not_processed_again(tmp_path: Path) -> None:  # 3, 23
    w = world(tmp_path)
    publish_new_10k(w)
    w.run(DAY1)
    jobs_after_first = {j.job_id for j in w.jobs()}
    w.later(24)
    second = w.run(DAY2)
    report = issuer(second)
    assert "new_filings" not in report.changes and report.decisions == ["no_change: availability recorded, nothing else done"]
    new = [j for j in w.jobs() if j.job_id not in jobs_after_first]
    assert [j.job_type for j in new] == [JobType.availability_refresh]  # no second ingest or index build
    assert second.downstream["jobs"] == []


def test_an_amendment_is_detected_and_reported_but_not_ingested(tmp_path: Path) -> None:  # 4
    w = world(tmp_path)
    w.providers.sec._routes[SUBMISSIONS] = [ok_json(_submissions_with(_entry(NEW_10KA, "10-K/A", "2026-06-16", "2025-12-31", "syn-20251231b.htm")))]
    summary = w.run(DAY1)
    report = issuer(summary)
    assert "new_amendment" in report.changes and "new_latest_10k" not in report.changes
    assert report.new_filings == [{"accession": NEW_10KA, "form": "10-K/A", "amendment": True}]
    assert "new filings recorded; corpus rule ingests only the latest original 10-K" in report.decisions
    assert summary.downstream["jobs"] == [] and summary.status == "succeeded"


# --- Company Facts ----------------------------------------------------------------------------------------------


def test_changed_company_facts_are_projected(tmp_path: Path) -> None:  # 5
    w = world(tmp_path)
    doc = scenario.companyfacts()
    doc["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"].append(  # a newly reported comparative period
        {"start": "2024-01-01", "end": "2024-12-31", "val": 401_000_000, "accn": scenario.TENK, "fy": 2025, "fp": "FY",
         "form": "10-K", "filed": "2026-02-20", "frame": "CY2024"})
    w.providers.sec._routes[FACTS] = [ok_json(doc)]
    before = w.facts()
    summary = w.run(DAY1)
    report = issuer(summary)
    assert "companyfacts_changed" in report.changes and report.companyfacts == "projected"
    assert report.decisions == ["project_companyfacts: changed snapshot projected into financial_fact"]
    assert w.facts() == before + 1
    assert summary.status == "succeeded"


# --- SEC failures -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("response", "label"),
    [
        (status(429, retry_after="1"), "rate_limited"),  # 7
        (raises(lambda request: httpx.ReadTimeout("timed out", request=request)), "timeout"),  # 8
        (status(503), "unavailable"),  # 9
    ],
)
def test_an_sec_failure_records_no_check_and_keeps_the_overdue_notice(tmp_path: Path, response: Any, label: str) -> None:  # 7, 8, 9, 20
    w = world(tmp_path)
    previous = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    w.providers.sec._routes[SUBMISSIONS] = [response]
    summary = w.run(DAY1)
    report = issuer(summary)
    assert report.check["status"] == "failed" and report.check["failure_code"]
    assert report.decisions == ["check_failed: previous successful check kept; overdue notice stays"]
    assert summary.status == "failed" and summary.issuers_checked == 0
    latest = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert latest is not None and previous is not None and latest.result.run_id == previous.result.run_id  # 20
    lock = w.app.jobs.get(next(j.job_id for j in w.jobs() if j.job_type is JobType.availability_refresh and j.requested_by.startswith("daily-monitor")))
    assert lock is not None and lock.status is JobStatus.failed  # never recorded as a successful day


def test_invalid_filing_metadata_is_a_failed_check(tmp_path: Path) -> None:  # 10
    w = world(tmp_path)
    broken = _submissions_with(_entry("not-an-accession", "10-K", "2026-06-16", "2026-03-31", "x.htm"))
    w.providers.sec._routes[SUBMISSIONS] = [ok_json(broken)]
    summary = w.run(DAY1)
    report = issuer(summary)
    assert summary.status in {"failed", "partial"}
    assert report.check["status"] == "failed" or "new_filings" not in report.changes  # never registered as a filing
    assert all(j["type"] != "filing_ingest" for j in summary.downstream.get("jobs", []))


def test_an_incomplete_primary_download_is_recorded_not_hidden(tmp_path: Path) -> None:  # 11
    w = world(tmp_path)
    publish_new_10k(w, document_ok=False)  # the new 10-K's primary document is missing at SEC
    summary = w.run(DAY1)
    report = issuer(summary)
    stored = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert stored is not None and stored.result.primary_download_status.value != "ok"
    assert stored.result.published_tier is not PublishedTier.A
    assert "tier_changed" in report.changes
    assert summary.status != "succeeded" or not any(j["type"] == "index_build" for j in summary.downstream.get("jobs", []))


# --- downstream failures ----------------------------------------------------------------------------------------


def test_an_ingestion_failure_makes_the_day_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 12
    w = world(tmp_path)
    publish_new_10k(w)

    def failing(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.PARSE_EMPTY_DOCUMENT, retryable=False, user_message="parse failed")

    monkeypatch.setattr(w.app.ingestion, "ingest_filing", failing)
    summary = w.run(DAY1)
    assert [(j["type"], j["outcome"]) for j in summary.downstream["jobs"]] == [("filing_ingest", "failed")]
    assert summary.status == "partial" and summary.downstream["verification"] == []


def test_an_indexing_failure_is_partial_and_the_next_day_retries_the_index_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 13, 18
    w = world(tmp_path)
    publish_new_10k(w)
    assert w.app.index_service is not None
    real_build = w.app.index_service.build

    def failing(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.QDRANT_UNAVAILABLE, retryable=False, user_message="vector store down")

    monkeypatch.setattr(w.app.index_service, "build", failing)
    first = w.run(DAY1)
    assert [(j["type"], j["outcome"]) for j in first.downstream["jobs"]] == [("filing_ingest", "succeeded"), ("index_build", "failed")]
    assert first.status == "partial"
    monkeypatch.setattr(w.app.index_service, "build", real_build)
    w.later(24)
    second = w.run(DAY2)
    assert issuer(second).decisions == ["retry_index_build"]  # ingested, not indexed, last build failed: the index only
    assert [(j["type"], j["outcome"]) for j in second.downstream["jobs"]] == [("index_build", "succeeded")]
    assert second.downstream["verification"][0]["status"] == "searchable" and second.status == "succeeded"


def test_a_retryable_failure_is_retried_with_backoff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 19
    w = world(tmp_path)
    publish_new_10k(w)
    real = w.app.ingestion.ingest_filing
    calls = {"n": 0}

    def flaky(*a: Any, **k: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise CIIError(ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="busy")
        return real(*a, **k)

    monkeypatch.setattr(w.app.ingestion, "ingest_filing", flaky)
    first = w.run(DAY1)
    assert [(j["type"], j["outcome"]) for j in first.downstream["jobs"]] == [("filing_ingest", "retry")]
    assert first.downstream["still_queued"] == 1 and first.status == "partial"  # not a successful day
    w.later(24)
    second = w.run(DAY2)  # the backoff has passed: the queued retry runs, then its index build
    assert [(j["type"], j["outcome"]) for j in second.downstream["jobs"]] == [("filing_ingest", "succeeded"), ("index_build", "succeeded")]
    assert second.status == "succeeded"


# --- runs, locks and recovery -----------------------------------------------------------------------------------


def test_a_second_run_on_the_same_day_is_skipped(tmp_path: Path) -> None:  # 14
    w = world(tmp_path)
    first = w.run(DAY1)
    jobs = {j.job_id for j in w.jobs()}
    second = w.run(DAY1)
    assert first.status == "succeeded" and second.status == "skipped" and second.lock["state"] == "already_done"
    assert {j.job_id for j in w.jobs()} == jobs and second.issuers == []  # no SEC request, no job, no write


def test_a_concurrent_run_is_refused_while_the_day_is_locked(tmp_path: Path) -> None:  # 15
    w = world(tmp_path)
    holder = dm.DailyLock(w.app, DAY1, worker_id="other-runner", force=False)
    assert holder.acquire()[0] == "acquired"
    summary = w.run(DAY1)
    assert summary.status == "refused" and summary.lock["state"] == "in_progress" and summary.issuers == []
    holder.release("succeeded", "done")


def test_an_interrupted_run_is_resumed_after_its_lease_expires(tmp_path: Path) -> None:  # 18
    w = world(tmp_path)
    crashed = dm.DailyLock(w.app, DAY1, worker_id="crashed-runner", force=False)
    assert crashed.acquire()[0] == "acquired"
    crashed._stop.set()  # the process died: no more lease renewals
    w.later(2)  # longer than the one-hour lease
    summary = w.run(DAY1)
    assert summary.lock["state"] == "acquired" and summary.lock["attempt"] == 2 and summary.status == "succeeded"


def test_one_failing_issuer_does_not_stop_the_others(tmp_path: Path) -> None:  # 16
    w = world(tmp_path, two_issuers=True)
    w.providers.sec._routes[f"/submissions/CIK{CIK2}.json"] = [status(503)]
    summary = w.run(DAY1)
    assert (summary.issuers_checked, summary.issuers_failed, summary.status) == (1, 1, "partial")
    assert issuer(summary, scenario.CIK).check["status"] == "succeeded"
    assert issuer(summary, CIK2).check["status"] == "failed"


def test_a_day_where_every_issuer_fails_is_a_failed_run(tmp_path: Path) -> None:  # 17
    w = world(tmp_path, two_issuers=True)
    for cik in (scenario.CIK, CIK2):
        w.providers.sec._routes[f"/submissions/CIK{cik}.json"] = [status(503)]
    summary = w.run(DAY1)
    assert (summary.issuers_checked, summary.status) == (0, "failed")


def test_a_stored_snapshot_is_not_a_fresh_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 21
    w = world(tmp_path)
    monkeypatch.setattr(w.app.discovery, "refresh_issuer", lambda cik, **_k: None)  # answers from the store, no SEC request
    summary = w.run(DAY1)
    report = issuer(summary)
    assert report.check["failure_code"] == "SUBMISSIONS_NOT_FETCHED" and summary.status == "failed"


# --- write scope ------------------------------------------------------------------------------------------------


def test_only_the_declared_job_types_are_created_and_foreign_jobs_are_not_run(tmp_path: Path) -> None:  # 24
    w = world(tmp_path)
    from cii.contracts.enums import JobSubjectType
    from cii.contracts.jobs import JobSpec

    foreign = w.app.jobs.enqueue(JobSpec(job_type=JobType.filing_ingest, subject_type=JobSubjectType.filing, subject_key="x",
                                         idempotency_key="owner:manual", requested_by="owner", payload={"filing_id": "00000000-0000-0000-0000-000000000000"}))
    publish_new_10k(w)
    summary = w.run(DAY1)
    assert summary.downstream["status"] == "deferred"
    assert [f["job_id"] for f in summary.downstream["foreign_jobs"]] == [str(foreign.job_id)]
    assert summary.status == "partial"  # a queued ingest that did not run is not a successful day
    current = w.app.jobs.get(foreign.job_id)
    assert current is not None and current.status is JobStatus.queued  # untouched
    created = {j.job_type for j in w.jobs() if j.requested_by.startswith("daily-monitor") or j.requested_by.startswith("chain:")}
    assert created <= {JobType.availability_refresh, JobType.filing_ingest, JobType.index_build}
    serving = w.app.index_service.serving_index() if w.app.index_service else None
    assert serving is not None and serving.index_id == scenario.INDEX_ID  # no activation or new index


# --- command line -----------------------------------------------------------------------------------------------


def _env(**extra: str) -> dict[str, str]:
    env = {**BASE_ENV, "CII_SEC_EGRESS_AUTHORIZED": "true", "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET": "cii-artifacts", **extra}
    env.pop("CII_DATABASE_URL", None)
    return env


def test_the_command_refuses_without_production_confirmation_and_write_set(tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []
    code = dm.main([], env=_env(CII_ENVIRONMENT="production", CII_WORKER_DATABASE_URL="postgresql://u:p@db.invalid:5432/postgres"), progress=events.append)
    assert code == 78
    reasons = " ".join(events[-1]["reasons"])
    assert "--confirm-production" in reasons and "--acknowledge-write-set" in reasons


def test_a_dry_run_selects_issuers_and_writes_nothing(tmp_path: Path) -> None:
    w = world(tmp_path)
    jobs = {j.job_id for j in w.jobs()}
    summary = dm.run_daily(w.app, w.transport, run_date=DAY1, dry_run=True, progress=w.events.append)
    assert summary.status == "succeeded" and summary.issuers_total == 1 and summary.issuers == []
    assert {j.job_id for j in w.jobs()} == jobs
    assert "Daily SEC monitor" in dm.render_report(summary)
