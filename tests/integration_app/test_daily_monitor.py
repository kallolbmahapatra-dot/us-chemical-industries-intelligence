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
        kwargs.setdefault("sleep", self.wait)  # an in-run wait for a retry advances the fixed clock, not real time
        return dm.run_daily(self.app, self.transport, run_date=day, dry_run=False, progress=self.events.append, **kwargs)

    def new_process(self) -> None:
        """Each scheduled run is a new process with an empty SEC cache; a same-day rerun in one test needs the same."""
        from cii.sec.cache import InMemorySecCache

        self.app.sec._cache = InMemorySecCache()  # type: ignore[attr-defined]

    def wait(self, seconds: float) -> None:
        assert isinstance(self.app.clock, FixedClock)
        self.app.clock.advance(timedelta(seconds=seconds))

    def later(self, hours: int) -> None:
        assert isinstance(self.app.clock, FixedClock)
        self.app.clock.advance(timedelta(hours=hours))

    def jobs(self) -> list[Any]:
        return self.app.jobs.list_jobs(limit=200)

    def locks(self) -> list[Any]:
        return self.app.jobs.list_jobs(requested_by=dm.LOCK_REQUESTER, limit=200)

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


def ran(summary: dm.DailySummary) -> list[tuple[str, str]]:
    return [(j["type"], j["outcome"]) for j in summary.downstream.get("jobs", [])]


def changed_companyfacts() -> dict[str, Any]:
    """Company Facts with a newly reported comparative period (a new snapshot: a new artifact)."""
    doc = scenario.companyfacts()
    doc["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"].append(
        {"start": "2024-01-01", "end": "2024-12-31", "val": 401_000_000, "accn": scenario.TENK, "fy": 2025, "fp": "FY",
         "form": "10-K", "filed": "2026-02-20", "frame": "CY2024"})
    return doc


# --- monitoring with no change ----------------------------------------------------------------------------------


def test_no_change_records_the_sec_check_and_does_nothing_else(tmp_path: Path) -> None:  # 1, 6, 23
    w = world(tmp_path)
    facts_before, jobs_before = w.facts(), {j.job_id for j in w.jobs()}
    previous = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    summary = w.run(DAY1)
    report = issuer(summary)
    assert summary.status == "succeeded" and summary.issuers_checked == 1 and summary.scope == "full"
    assert report.check["submissions_http_status"] == 200  # a genuine (fake-SEC) answer in this run
    assert report.changes == [] and report.decisions == ["no_change: availability recorded, nothing else done"]
    assert report.companyfacts == "unchanged" and w.facts() == facts_before  # 6: the projected snapshot is not reloaded
    new_jobs = [j for j in w.jobs() if j.job_id not in jobs_before]
    assert [(j.job_type, j.requested_by) for j in new_jobs] == [(JobType.availability_refresh, dm.LOCK_REQUESTER)]  # 23
    assert new_jobs[0].status is JobStatus.succeeded and new_jobs[0].scheduled_at == dm.NEVER_DUE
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
    # The new accession is registered, so the snapshot is projected again: facts naming it get their filing link.
    assert report.decisions == ["queue_filing_ingest", "project_companyfacts: new filings registered"]
    assert ran(summary) == [("filing_ingest", "succeeded"), ("index_build", "succeeded")]
    assert summary.downstream["verification"] == [{"cik": scenario.CIK, "accession": NEW_10K, "status": "searchable", "hits": 3}]
    assert report.outstanding == [] and summary.status == "succeeded"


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
    assert [j.requested_by for j in new] == [dm.LOCK_REQUESTER]  # no second ingest or index build
    assert second.downstream["jobs"] == [] and second.status == "succeeded"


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
    w.providers.sec._routes[FACTS] = [ok_json(changed_companyfacts())]
    before = w.facts()
    summary = w.run(DAY1)
    report = issuer(summary)
    assert "companyfacts_changed" in report.changes and report.companyfacts == "projected"
    assert report.decisions == ["project_companyfacts: snapshot not projected yet"]
    assert w.facts() == before + 1 and summary.status == "succeeded"


def test_a_failed_projection_is_partial_and_projected_on_the_next_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world(tmp_path)
    w.providers.sec._routes[FACTS] = [ok_json(changed_companyfacts())]
    before = w.facts()

    def failing(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="write failed")

    with monkeypatch.context() as patch:
        patch.setattr(w.app.facts, "load_companyfacts", failing)
        first = w.run(DAY1)
    assert issuer(first).companyfacts == "projection_failed" and first.status == "partial"
    assert w.facts() == before  # nothing projected...
    w.later(24)
    second = w.run(DAY2)  # ...so the same snapshot is not "unchanged": it is projected now
    assert issuer(second).companyfacts == "projected" and issuer(second).companyfacts_reason == "snapshot not projected yet"
    assert w.facts() == before + 1 and second.status == "succeeded"


def test_a_snapshot_that_could_not_be_stored_is_not_a_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC answered 200, but storing the snapshot failed, so nothing was projected: the day is partial, not closed."""
    from cii.contracts.enums import ArtifactType

    w = world(tmp_path)
    w.providers.sec._routes[FACTS] = [ok_json(changed_companyfacts())]
    before = w.facts()
    real = w.app.artifacts.register_original

    def store_fails_for_companyfacts(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("artifact_type") is ArtifactType.companyfacts_json:
            raise CIIError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="write failed")
        return real(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(w.app.artifacts, "register_original", store_fails_for_companyfacts)
        first = w.run(DAY1)
    assert issuer(first).companyfacts == "not_loaded" and first.status == "partial"
    assert any("company facts not loaded" in note for note in first.notes)
    assert w.facts() == before
    w.new_process()
    second = w.run(DAY1)  # the day stayed open: a rerun does it again and projects the snapshot
    assert second.lock.get("state") != "already_done" and issuer(second).companyfacts == "projected"
    assert w.facts() == before + 1 and second.status == "succeeded"


def test_an_unusable_company_facts_body_is_not_a_success(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.providers.sec._routes[FACTS] = [ok_json({"cik": "not a number", "facts": "not an object"})]
    summary = w.run(DAY1)
    assert issuer(summary).companyfacts == "not_loaded" and summary.status == "partial"


def test_a_transient_download_test_failure_keeps_the_day_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An object-store or SEC outage during the smoke tests lowers the tier under the approved rules, but the run
    is not a success: a later run checks again."""
    w = world(tmp_path)

    def unreadable(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.STORE_READ_FAILED, retryable=True, user_message="store unreadable")

    with monkeypatch.context() as patch:
        patch.setattr(w.app.ingestion, "fetch_and_smoke_test", unreadable)
        summary = w.run(DAY1)
    report = issuer(summary)
    assert report.check["status"] == "succeeded"  # SEC answered; the availability run is stored as the rules say
    assert report.download_problems and all("STORE_READ_FAILED" in p for p in report.download_problems)
    assert summary.status == "partial"
    assert "download_test_failed_transiently: the day stays open; checked again on the next run" in report.decisions


def test_a_download_test_404_is_a_finding_not_a_run_problem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world(tmp_path)

    def gone(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.SEC_HTTP_404, retryable=False, user_message="not found")

    with monkeypatch.context() as patch:
        patch.setattr(w.app.ingestion, "fetch_and_smoke_test", gone)
        summary = w.run(DAY1)
    assert issuer(summary).download_problems == []


def test_a_snapshot_seen_by_the_availability_only_refresh_is_still_projected(tmp_path: Path) -> None:
    from cii.cli.availability_refresh import availability_only_service, refresh_issuer_availability

    w = world(tmp_path)
    w.providers.sec._routes[FACTS] = [ok_json(changed_companyfacts())]
    record = next(r for r in w.app.catalogue_repo.list_issuers() if r.cik == scenario.CIK)
    before = w.facts()
    assert refresh_issuer_availability(w.app, availability_only_service(w.app), w.transport, record).status == "succeeded"
    assert w.facts() == before  # that command never projects; it records the snapshot on its availability run
    w.new_process()
    summary = w.run(DAY1)
    assert issuer(summary).companyfacts == "projected" and w.facts() == before + 1


def test_reprojection_on_request_loads_an_unchanged_snapshot(tmp_path: Path) -> None:
    w = world(tmp_path)
    summary = w.run(DAY1, reproject_companyfacts=True)
    report = issuer(summary)
    assert report.companyfacts == "projected" and report.companyfacts_reason == "reprojection requested"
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
    assert [lock.status for lock in w.locks()] == [JobStatus.failed]  # never recorded as a successful day


def test_invalid_filing_metadata_is_a_failed_check(tmp_path: Path) -> None:  # 10
    w = world(tmp_path)
    broken = _submissions_with(_entry("not-an-accession", "10-K", "2026-06-16", "2026-03-31", "x.htm"))
    w.providers.sec._routes[SUBMISSIONS] = [ok_json(broken)]
    summary = w.run(DAY1)
    report = issuer(summary)
    assert (report.check["status"], report.check["failure_code"]) == ("failed", "SEC_SCHEMA_MISMATCH")  # the whole document is rejected
    assert summary.status == "failed" and summary.downstream["jobs"] == []


def test_a_missing_primary_document_is_retried_daily_until_sec_serves_it(tmp_path: Path) -> None:  # 11
    w = world(tmp_path)
    publish_new_10k(w, document_ok=False)  # the new 10-K's primary document is missing at SEC
    first = w.run(DAY1)
    report = issuer(first)
    stored = w.app.catalogue_repo.latest_successful_availability(scenario.ISSUER_ID)
    assert stored is not None and stored.result.primary_download_status.value != "ok"  # recorded, not hidden
    assert "tier_changed" in report.changes and stored.result.published_tier is not PublishedTier.A
    assert report.decisions[0] == "queue_filing_ingest"
    assert [(j["type"], j["outcome"], j["error"]) for j in first.downstream["jobs"]] == [("filing_ingest", "failed", "SEC_HTTP_404")]
    assert report.outstanding == [f"latest 10-K {NEW_10K} is not ingested"] and first.status == "partial"
    publish_new_10k(w)  # SEC now serves the document
    w.later(24)
    second = w.run(DAY2)
    assert issuer(second).decisions[0] == "retry_filing_ingest"  # a cause that clears by itself: one retry per day
    assert ran(second) == [("filing_ingest", "succeeded"), ("index_build", "succeeded")]
    assert issuer(second).outstanding == [] and second.status == "succeeded"


# --- downstream failures ----------------------------------------------------------------------------------------


def test_an_ingestion_failure_is_partial_and_waits_for_an_operator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 12
    w = world(tmp_path)
    publish_new_10k(w)

    def failing(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.PARSE_EMPTY_DOCUMENT, retryable=False, user_message="parse failed")

    monkeypatch.setattr(w.app.ingestion, "ingest_filing", failing)
    first = w.run(DAY1)
    assert ran(first) == [("filing_ingest", "failed")]
    assert first.status == "partial" and first.downstream["verification"] == []
    assert issuer(first).outstanding == [f"latest 10-K {NEW_10K} is not ingested"]
    w.later(24)
    second = w.run(DAY2)  # not a cause that clears by itself: not retried, reported every day
    assert issuer(second).decisions[0] == (
        "ingest_previously_failed: operator review (PARSE_EMPTY_DOCUMENT); not retried automatically (after a fix: --retry-failed-ingests)"
    )
    assert second.downstream["jobs"] == [] and second.status == "partial"
    monkeypatch.undo()  # the operator fixed the cause
    w.new_process()
    third = w.run(DAY2, retry_failed_ingests=True)
    assert issuer(third).decisions[0] == "retry_filing_ingest"
    assert ran(third) == [("filing_ingest", "succeeded"), ("index_build", "succeeded")] and third.status == "succeeded"


def test_an_indexing_failure_is_partial_and_the_next_day_retries_the_index_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 13, 18
    w = world(tmp_path)
    publish_new_10k(w)
    assert w.app.index_service is not None

    def failing(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.QDRANT_UNAVAILABLE, retryable=False, user_message="vector store down")

    with monkeypatch.context() as patch:
        patch.setattr(w.app.index_service, "build", failing)
        first = w.run(DAY1)
    assert ran(first) == [("filing_ingest", "succeeded"), ("index_build", "failed")]
    assert issuer(first).outstanding == [f"latest 10-K {NEW_10K} is not indexed"] and first.status == "partial"
    w.later(24)
    second = w.run(DAY2)
    assert issuer(second).decisions == ["retry_index_build"]  # ingested, not indexed, last build failed: the index only
    assert ran(second) == [("index_build", "succeeded")]
    assert second.downstream["verification"][0]["status"] == "searchable" and second.status == "succeeded"


def test_an_index_build_that_embedded_nothing_is_not_a_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The index service records chunks it could not embed and returns normally (an embedding outage)."""
    from cii.contracts.indexing import IndexBuildSummary

    w = world(tmp_path)
    publish_new_10k(w)
    assert w.app.index_service is not None

    def nothing_embedded(index_id: Any, scope: Any) -> IndexBuildSummary:
        return IndexBuildSummary(index_id=index_id, filings=1, chunks_total=12, upserted=0, failed=12, pending=0)

    with monkeypatch.context() as patch:
        patch.setattr(w.app.index_service, "build", nothing_embedded)
        first = w.run(DAY1)
    # retried in the run after 1 and 5 minutes of back-off, then dead-lettered: never "succeeded"
    assert ran(first) == [("filing_ingest", "succeeded"), ("index_build", "retry"), ("index_build", "retry"), ("index_build", "dead_letter")]
    assert first.downstream["waited_s"] == 360
    assert issuer(first).outstanding == [f"latest 10-K {NEW_10K} is not indexed"] and first.status == "partial"
    w.later(24)
    second = w.run(DAY2)
    assert issuer(second).decisions == ["retry_index_build"] and second.status == "succeeded"


def test_without_indexing_a_new_filing_is_ingested_and_the_day_is_partial(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.app = dataclasses.replace(w.app, index_service=None)  # Qdrant or embedding secrets missing
    publish_new_10k(w)
    summary = w.run(DAY1)
    assert ran(summary) == [("filing_ingest", "succeeded")]
    assert summary.downstream["indexing_available"] is False
    assert issuer(summary).outstanding == [f"latest 10-K {NEW_10K} is not indexed (indexing is not configured)"]
    assert summary.status == "partial"


def test_a_retryable_failure_is_retried_after_its_backoff_in_the_same_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 19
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
    summary = w.run(DAY1)
    assert ran(summary) == [("filing_ingest", "retry"), ("filing_ingest", "succeeded"), ("index_build", "succeeded")]
    assert summary.downstream["waited_s"] == 60 and summary.status == "succeeded"


def test_a_retry_due_after_the_budget_is_left_for_the_next_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 19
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
    first = w.run(DAY1, time_budget_s=30)  # the 60 s back-off does not fit
    assert ran(first) == [("filing_ingest", "retry")]
    assert first.downstream["still_queued"] == 1 and first.status == "partial"  # not a successful day
    w.later(24)
    second = w.run(DAY2)  # the queued retry is ours: it runs, then its index build
    assert issuer(second).decisions[0] == "filing_ingest_already_queued"
    assert ran(second) == [("filing_ingest", "succeeded"), ("index_build", "succeeded")] and second.status == "succeeded"


# --- runs, locks and recovery -----------------------------------------------------------------------------------


def test_a_second_run_on_the_same_day_is_skipped(tmp_path: Path) -> None:  # 14
    w = world(tmp_path)
    first = w.run(DAY1)
    jobs = {j.job_id for j in w.jobs()}
    second = w.run(DAY1)
    assert first.status == "succeeded" and second.status == "skipped" and second.lock["state"] == "already_done"
    assert {j.job_id for j in w.jobs()} == jobs and second.issuers == []  # no SEC request, no job, no write
    w.new_process()
    third = w.run(DAY1, force=True)
    assert third.status == "succeeded" and third.lock["run_number"] == 2


def test_a_rerun_after_a_failed_day_does_the_day_again(tmp_path: Path) -> None:
    w = world(tmp_path)
    w.providers.sec._routes[SUBMISSIONS] = [status(503)]
    assert w.run(DAY1).status == "failed"
    w.providers.sec._routes[SUBMISSIONS] = [ok_json(fixture_json(f"submissions_CIK{scenario.CIK}.json"))]
    w.new_process()
    again = w.run(DAY1)  # same day: not "skipped", because the day did not succeed
    assert again.lock["state"] == "acquired" and again.status == "succeeded"
    assert w.run(DAY1).status == "skipped"


def test_a_limited_run_never_completes_the_day(tmp_path: Path) -> None:
    w = world(tmp_path)
    limited = w.run(DAY1, ciks=["9990001"])  # an unpadded CIK is normalized
    assert limited.scope == "limited" and limited.issuers_total == 1 and limited.status == "succeeded"
    assert w.locks()[0].subject_key == f"daily-sec-monitor:{DAY1.isoformat()}:limited"
    w.new_process()
    full = w.run(DAY1)  # the full run still runs
    assert full.scope == "full" and full.lock["state"] == "acquired" and full.status == "succeeded"


def test_an_unreachable_database_before_the_lock_is_a_failed_run_with_a_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cii.contracts.errors import StorageError

    w = world(tmp_path)

    def unavailable(*_a: Any, **_k: Any) -> Any:
        raise StorageError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="The database is unavailable.")

    monkeypatch.setattr(w.app.catalogue_repo, "list_issuers", unavailable)
    summary = w.run(DAY1)
    assert summary.status == "failed" and summary.finished_at is not None
    assert summary.notes == ["the database or job queue is unavailable before the run started (STORE_WRITE_FAILED); nothing was checked"]
    monkeypatch.undo()
    monkeypatch.setattr(w.app.jobs, "list_jobs", unavailable)  # the queue fails while the lock is taken
    assert w.run(DAY1).status == "failed"


def test_selecting_no_issuer_is_a_failed_run(tmp_path: Path) -> None:
    w = world(tmp_path)
    summary = w.run(DAY1, ciks=["0000000001"])
    assert summary.status == "failed" and summary.issuers_total == 0 and summary.notes
    assert w.locks() == []  # refused before any write


def test_a_concurrent_run_is_refused_while_another_holds_the_lock(tmp_path: Path) -> None:  # 15
    w = world(tmp_path)
    holder = dm.DailyLock(w.app, DAY1, worker_id="other-runner")
    assert holder.acquire()[0] == "acquired"
    summary = w.run(DAY1)
    assert summary.status == "refused" and summary.lock["state"] == "in_progress" and summary.issuers == []
    forced = w.run(DAY2, force=True)  # neither another date nor --force-rerun bypasses the lock
    assert forced.status == "refused"
    holder.release("succeeded", "done")


def test_the_lock_row_is_never_taken_by_a_general_worker_and_never_moves_other_jobs(tmp_path: Path) -> None:
    from cii.contracts.enums import JobSubjectType
    from cii.contracts.jobs import JobSpec

    w = world(tmp_path)
    ui = w.app.jobs.enqueue(JobSpec(job_type=JobType.availability_refresh, subject_type=JobSubjectType.issuer, subject_key=scenario.CIK,
                                    idempotency_key="ui-refresh", requested_by="ui:visitor", priority=10, payload={}))
    holder = dm.DailyLock(w.app, DAY1, worker_id="monitor")
    assert holder.acquire()[0] == "acquired"
    general = w.app.jobs.lease("general-worker", job_types={JobType.availability_refresh})
    assert general is not None and general.job_id == ui.job_id  # the visitor's refresh, never the lock row
    holder.release("succeeded", "done")
    view = w.app.jobs.get(ui.job_id)
    assert view is not None and view.attempts == 1  # leased once, by the general worker only


def test_an_interrupted_run_is_recovered_after_its_lease_expires(tmp_path: Path) -> None:  # 18
    w = world(tmp_path)
    crashed = dm.DailyLock(w.app, DAY1, worker_id="crashed-runner")
    assert crashed.acquire()[0] == "acquired"
    crashed._stop.set()  # the process died: no more lease renewals
    w.later(2)  # longer than the one-hour lease
    summary = w.run(DAY1)
    assert summary.lock["state"] == "acquired" and summary.lock["run_number"] == 2 and summary.status == "succeeded"
    assert [lock.status for lock in w.locks()] == [JobStatus.succeeded, JobStatus.dead_letter]


def test_a_lock_row_left_queued_by_a_dead_run_is_retired(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world(tmp_path)
    stalled = dm.DailyLock(w.app, DAY1, worker_id="stalled")
    with monkeypatch.context() as patch:
        patch.setattr(w.app.jobs, "lease_job", lambda *_a, **_k: None)  # the process died between enqueue and lease
        assert stalled.acquire()[0] == "in_progress"
    assert w.run(DAY1).status == "refused"  # a run may still be starting
    w.later(1)
    summary = w.run(DAY1)
    assert summary.status == "succeeded" and len(summary.lock["retired_orphans"]) == 1


def test_an_exception_fails_the_run_and_releases_the_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(dm, "refresh_issuer_availability", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("bug")))
        summary = w.run(DAY1)
    assert summary.status == "failed" and "run aborted: RuntimeError" in summary.notes
    assert [lock.status for lock in w.locks()] == [JobStatus.failed]  # released at once: a rerun need not wait an hour
    w.new_process()
    assert w.run(DAY1).status == "succeeded"


def test_an_interrupted_run_releases_the_lock_and_keeps_its_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    w = world(tmp_path)
    held: list[dm.DailySummary] = []
    with monkeypatch.context() as patch:
        patch.setattr(dm, "refresh_issuer_availability", lambda *_a, **_k: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            w.run(DAY1, on_start=held.append)
    assert held[0].status == "failed" and held[0].finished_at is not None
    assert [lock.status for lock in w.locks()] == [JobStatus.failed]
    w.new_process()
    assert w.run(DAY1).status == "succeeded"  # the day stays open


def test_a_lock_row_that_cannot_be_completed_downgrades_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cii.contracts.errors import StorageError

    w = world(tmp_path)
    real = w.app.jobs.complete

    def complete(job_id: Any, outcome: Any, *, worker_id: str | None = None) -> None:
        if worker_id is not None and worker_id.startswith("daily-monitor:"):
            raise StorageError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="lease lost")
        real(job_id, outcome, worker_id=worker_id)

    monkeypatch.setattr(w.app.jobs, "complete", complete)
    summary = w.run(DAY1)
    assert summary.status == "partial" and "partial: the run's lock row could not be completed" in summary.notes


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


def test_issuers_beyond_the_time_budget_are_reported_not_checked(tmp_path: Path) -> None:
    w = world(tmp_path, two_issuers=True)
    summary = w.run(DAY1, time_budget_s=0)
    assert summary.issuers_not_checked == 2 and summary.issuers_checked == 0 and summary.status == "failed"


def test_a_stored_snapshot_is_not_a_fresh_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # 21
    w = world(tmp_path)
    monkeypatch.setattr(w.app.discovery, "refresh_issuer", lambda cik, **_k: None)  # answers from the store, no SEC request
    summary = w.run(DAY1)
    report = issuer(summary)
    assert report.check["failure_code"] == "SUBMISSIONS_NOT_FETCHED" and summary.status == "failed"


def test_a_retry_queued_by_another_requester_is_not_adopted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cii.contracts.enums import JobSubjectType
    from cii.contracts.jobs import JobSpec

    w = world(tmp_path)
    publish_new_10k(w)
    assert w.app.index_service is not None
    with monkeypatch.context() as patch:
        patch.setattr(w.app.index_service, "build", lambda *_a, **_k: (_ for _ in ()).throw(
            CIIError(ErrorCode.QDRANT_UNAVAILABLE, retryable=False, user_message="down")))
        assert w.run(DAY1).status == "partial"
    filing = w.app.filings.get_filing(NEW_10K)
    theirs = w.app.jobs.enqueue(JobSpec(job_type=JobType.index_build, subject_type=JobSubjectType.index, subject_key=scenario.INDEX_ID,
                                        idempotency_key=f"index_build:{scenario.INDEX_ID}:{NEW_10K}:retry-{DAY2.isoformat()}",
                                        requested_by="cli:operator",
                                        payload={"index_id": scenario.INDEX_ID, "scope": {"filing_ids": [str(filing.filing_id)]}}))
    w.later(24)
    second = w.run(DAY2)
    assert issuer(second).decisions == ["index_build_retry_queued_by_other_requester: not run by the monitor"]
    current = w.app.jobs.get(theirs.job_id)
    assert current is not None and (current.status, current.attempts) == (JobStatus.queued, 0) and second.status == "partial"


def test_the_second_eligibility_pass_refreshes_submissions_before_recording_a_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An availability run claims that SEC was checked: the post-ingest re-evaluation refreshes first."""
    from cii.app_services.jobs import JobHandlers
    from cii.contracts.enums import IndustryClassification

    w = world(tmp_path)
    calls: list[str] = []
    real_get, real_refresh, real_evaluate = w.app.catalogue_repo.get_issuer, w.app.discovery.refresh_issuer, w.app.availability.evaluate
    monkeypatch.setattr(w.app.eligibility, "evaluate", lambda *_a, **_k: None)
    monkeypatch.setattr(w.app.catalogue_repo, "get_issuer",  # the issuer has just entered review: the stored run is stale
                        lambda issuer_id: (r := real_get(issuer_id)) and dataclasses.replace(r, classification=IndustryClassification.review_required))
    monkeypatch.setattr(w.app.discovery, "refresh_issuer", lambda cik, **k: (calls.append("refresh"), real_refresh(cik, **k))[1])
    monkeypatch.setattr(w.app.availability, "evaluate", lambda *a, **k: (calls.append("evaluate"), real_evaluate(*a, **k))[1])
    assert JobHandlers(w.app)._publishable(scenario.ISSUER_ID) is False  # under review: never published
    assert calls == ["refresh", "evaluate"]


def test_the_second_eligibility_pass_asks_sec_even_when_a_response_is_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Inside a monitor run every issuer's submissions are cached for hours; the second pass must not record a check
    from that cache. Right after a run (cache warm), it still sends a submissions request to SEC."""
    from cii.app_services.jobs import JobHandlers
    from cii.contracts.enums import IndustryClassification

    w = world(tmp_path)
    assert w.run(DAY1).status == "succeeded"  # the in-memory cache now holds the submissions (TTL 12 h)
    real_get = w.app.catalogue_repo.get_issuer
    monkeypatch.setattr(w.app.eligibility, "evaluate", lambda *_a, **_k: None)
    monkeypatch.setattr(w.app.catalogue_repo, "get_issuer",
                        lambda issuer_id: (r := real_get(issuer_id)) and dataclasses.replace(r, classification=IndustryClassification.review_required))
    mark = w.transport.mark()
    JobHandlers(w.app)._publishable(scenario.ISSUER_ID)
    asked = [entry for entry in w.transport.since(mark) if SUBMISSIONS in entry[1]]
    assert asked and asked[0][2] in (200, 304)


def test_the_second_eligibility_pass_records_nothing_when_sec_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cii.app_services.jobs import JobHandlers
    from cii.contracts.enums import IndustryClassification

    w = world(tmp_path)
    assert w.run(DAY1).status == "succeeded"
    runs_before = w.app.catalogue_repo.latest_availability(scenario.ISSUER_ID)
    w.providers.sec._routes[SUBMISSIONS] = [status(503)] * 10
    real_get = w.app.catalogue_repo.get_issuer
    monkeypatch.setattr(w.app.eligibility, "evaluate", lambda *_a, **_k: None)
    monkeypatch.setattr(w.app.catalogue_repo, "get_issuer",
                        lambda issuer_id: (r := real_get(issuer_id)) and dataclasses.replace(r, classification=IndustryClassification.review_required))
    with pytest.raises(CIIError):
        JobHandlers(w.app)._publishable(scenario.ISSUER_ID)
    after = w.app.catalogue_repo.latest_availability(scenario.ISSUER_ID)
    assert after is not None and runs_before is not None and after.result.run_id == runs_before.result.run_id


# --- write scope ------------------------------------------------------------------------------------------------


def test_only_the_declared_job_types_are_created_and_other_requesters_jobs_are_never_run(tmp_path: Path) -> None:  # 24
    from cii.contracts.enums import JobSubjectType
    from cii.contracts.jobs import JobSpec

    w = world(tmp_path)
    foreign = w.app.jobs.enqueue(JobSpec(job_type=JobType.filing_ingest, subject_type=JobSubjectType.filing, subject_key="x",
                                         idempotency_key="owner:manual", requested_by="owner", priority=10,
                                         payload={"filing_id": "00000000-0000-0000-0000-000000000000"}))
    publish_new_10k(w)
    summary = w.run(DAY1)
    assert [f["job_id"] for f in summary.foreign_jobs] == [str(foreign.job_id)]  # reported
    current = w.app.jobs.get(foreign.job_id)
    assert current is not None and (current.status, current.attempts) == (JobStatus.queued, 0)  # untouched, even at priority 10
    assert ran(summary) == [("filing_ingest", "succeeded"), ("index_build", "succeeded")] and summary.status == "succeeded"
    created = {j.job_type for j in w.jobs() if j.job_id != foreign.job_id and j.requested_by != "owner"} - {
        j.job_type for j in w.jobs() if j.created_at < w.app.clock.now() - timedelta(hours=1)}
    assert created <= {JobType.availability_refresh, JobType.filing_ingest, JobType.index_build}
    serving = w.app.index_service.serving_index() if w.app.index_service else None
    assert serving is not None and serving.index_id == scenario.INDEX_ID  # no activation or new index


def test_another_requesters_queued_job_for_the_same_filing_is_not_run(tmp_path: Path) -> None:
    from cii.contracts.enums import JobSubjectType
    from cii.contracts.jobs import JobSpec

    w = world(tmp_path)
    publish_new_10k(w)
    w.run(DAY1, downstream=False)  # registers the new filing only (a limited run)
    filing = w.app.filings.get_filing(NEW_10K)
    theirs = w.app.jobs.enqueue(JobSpec(job_type=JobType.filing_ingest, subject_type=JobSubjectType.filing, subject_key=NEW_10K,
                                        idempotency_key=f"filing_ingest:{NEW_10K}", requested_by="cli:operator",
                                        payload={"filing_id": str(filing.filing_id)}))
    w.new_process()
    summary = w.run(DAY1)
    assert issuer(summary).decisions[0] == "filing_ingest_queued_by_other_requester: not run by the monitor"
    current = w.app.jobs.get(theirs.job_id)
    assert current is not None and current.status is JobStatus.queued and summary.status == "partial"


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


def test_a_real_run_writes_its_json_and_markdown_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dm, "preflight", lambda *_a, **_k: [])  # preflight needs a real database (tested with the refresh command)
    providers = scenario.providers(tmp_path)
    events: list[dict[str, Any]] = []
    out_json, out_md = tmp_path / "summary.json", tmp_path / "report.md"
    code = dm.main(["--acknowledge-write-set", "--summary-json", str(out_json), "--report-md", str(out_md)],
                   env=_env(), overrides=providers.overrides(None), progress=events.append)
    saved = __import__("json").loads(out_json.read_text(encoding="utf-8"))
    assert code == 1 and saved["status"] == "failed"  # an empty catalogue: no issuer selected is never a success
    assert "no issuer selected" in saved["notes"][0]
    assert "# Daily SEC monitor" in out_md.read_text(encoding="utf-8")
    assert events[-1] == {"event": "daily_finished", "status": "failed", "run_id": saved["run_id"]}


def test_a_dry_run_selects_issuers_and_writes_nothing(tmp_path: Path) -> None:
    w = world(tmp_path)
    jobs = {j.job_id for j in w.jobs()}
    summary = dm.run_daily(w.app, w.transport, run_date=DAY1, dry_run=True, progress=w.events.append)
    assert summary.status == "succeeded" and summary.issuers_total == 1 and summary.issuers == []
    assert {j.job_id for j in w.jobs()} == jobs
    assert "Daily SEC monitor" in dm.render_report(summary)
