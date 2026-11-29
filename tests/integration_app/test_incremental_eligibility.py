"""Incremental onboarding re-evaluates eligibility once Item 1 is stored (PR #31 review, Correction B).

A new issuer is first classified from its SIC and name: no 10-K of it is stored yet, so the rules'
Item 1 (Business) keyword signals see nothing. The bootstrap evaluates eligibility a second time
after ingestion (its step 3b). The worker chain (refresh -> availability -> ``filing_ingest`` ->
``index_build``) did not: a ``filing_ingest`` queued the index build directly, so an issuer whose
Item 1 should have sent it to review was indexed and became research-ready on its SIC alone.

Offline synthetic world (tests/e2e_offline/scenario.py): issuer 1 is bootstrapped and serves from the
active index; issuer 2 (``tests/integration_app/second_issuer.py``, SIC 2821) is then onboarded
incrementally by worker jobs, with its 10-K's Item 1 varied per case. Nothing leaves the process.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from cii.app_services.composition import Application, build_application
from cii.app_services.jobs import JobHandlers, job_handlers
from cii.catalogue.eligibility import SPOT_CHECK_CODE
from cii.cli import bootstrap
from cii.contracts.enums import (
    AvailabilityReason,
    BusinessCategory,
    DecisionBasis,
    ErrorCode,
    IndustryClassification,
    JobStatus,
    JobSubjectType,
    JobType,
    PublishedTier,
    StageStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.issuer import EvidenceRef, ManualDecisionCommand
from cii.contracts.jobs import JobSpec
from cii.platform.jobs.worker import Worker
from tests.e2e_offline import scenario
from tests.fakes.sec import FakeSecServer, ok, ok_json
from tests.integration_app.second_issuer import (
    CIK2,
    ISSUER2_ID,
    TENK2,
    add_second_issuer,
    submissions2,
)

C = IndustryClassification
TENK2_DOCUMENT = f"/Archives/edgar/data/{CIK2.lstrip('0')}/{TENK2.replace('-', '')}/syn-20251231.htm"
ITEM1_HEADING = '<p><a name="item1"></a><b>Item 1. Business</b></p>'
SHELL = "The company is a shell company and has no operations of its own."
GASES = "The company also supplies industrial gases to its resin customers."

Transform = Callable[[str], str]


def with_item1(sentence: str) -> Transform:
    """Issuer 2's 10-K with ``sentence`` as the first paragraph of its Item 1."""
    return lambda body: body.replace(ITEM1_HEADING, f'{ITEM1_HEADING}<p style="margin:0">{sentence}</p>', 1)


def without_item1(body: str) -> str:
    """Issuer 2's 10-K whose business section carries no Item 1 heading (the sectioner finds none)."""
    return body.replace(ITEM1_HEADING, "<p><b>Overview</b></p>", 1).replace(
        '<a href="#item1">Item 1. Business</a>', '<a href="#item1">Overview</a>', 1
    )


def serve_issuer2(sec: FakeSecServer, *, tenk: Transform | None, sic: str | None = None) -> None:
    add_second_issuer(sec)
    if tenk is not None:
        body = sec._routes[TENK2_DOCUMENT][0].body.decode("utf-8")
        changed = tenk(body)
        assert changed != body, "the 10-K transform must change the document"
        sec._routes[TENK2_DOCUMENT] = [ok(changed.encode("utf-8"))]
    if sic is not None:
        doc = submissions2()
        doc["sic"], doc["sicDescription"] = sic, "Chemicals & Allied Products"
        sec._routes[f"/submissions/CIK{CIK2}.json"] = [ok_json(json.loads(json.dumps(doc)))]


def enqueue(app: Application, job_type: JobType, subject_key: str, payload: dict[str, Any]) -> None:
    app.jobs.enqueue(
        JobSpec(
            job_type=job_type,
            subject_type=JobSubjectType.issuer,
            subject_key=subject_key,
            requested_by="test",
            payload=payload,
        )
    )


@dataclass
class Onboarded:
    app: Application
    sec: FakeSecServer
    worker: Worker
    runs: list[Any]

    @property
    def kinds(self) -> list[JobType]:
        return [run.job.job_type for run in self.runs]

    def jobs(self, job_type: JobType) -> list[Any]:
        return [j for j in self.app.jobs.list_jobs(limit=100) if j.job_type is job_type]

    def decisions(self) -> list[Any]:
        return self.app.catalogue_repo.list_decisions(ISSUER2_ID)

    def classification(self) -> IndustryClassification:
        issuer = self.app.catalogue_repo.get_issuer(ISSUER2_ID)
        assert issuer is not None
        return issuer.classification

    def availability(self) -> Any:
        latest = self.app.catalogue_repo.latest_successful_availability(ISSUER2_ID)
        assert latest is not None
        return latest.result

    def tier(self) -> PublishedTier:
        tier: PublishedTier = self.availability().published_tier
        return tier

    def research_ready(self) -> bool:
        return self.app.catalogue.get_entry(ISSUER2_ID).chat_enabled

    def indexed(self) -> bool:
        return self.app.filings.get_filing(TENK2).stage_status.index is StageStatus.succeeded

    def companyfacts_requests(self) -> int:
        return sum(1 for path in self.sec.paths if path == f"/api/xbrl/companyfacts/CIK{CIK2}.json")


class AvailabilityRuns:
    """Every ``availability.evaluate`` of the application, in order (installed before the refresh)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self.results: list[Any] = []

    def install(self, app: Application) -> None:
        evaluate = app.availability.evaluate

        def recording(issuer_id: Any, **kwargs: Any) -> Any:
            result = evaluate(issuer_id, **kwargs)
            self.results.append(result)
            return result

        self._monkeypatch.setattr(app.availability, "evaluate", recording)

    @property
    def tiers(self) -> list[PublishedTier]:
        return [result.published_tier for result in self.results]


@contextmanager
def incremental(
    tmp_path: Path,
    *,
    tenk: Transform | None = None,
    sic: str | None = None,
    before_refresh: Callable[[Application], None] | None = None,
    after_refresh: Callable[[Application], None] | None = None,
) -> Iterator[Onboarded]:
    """Issuer 1 bootstrapped with an active serving index; issuer 2 then onboarded by worker jobs.

    ``after_refresh`` runs between the ``availability_refresh`` job and the ``filing_ingest`` it
    queued (a reviewer's decision arriving while the ingest waits in the queue)."""
    fakes = scenario.providers(tmp_path, candidate_ciks=(scenario.CIK,))
    serve_issuer2(fakes.sec, tenk=tenk, sic=sic)
    app = build_application(scenario.settings(tmp_path / "work"), overrides=fakes.overrides(None))
    try:
        scenario.run_pipeline(app)
        worker = Worker(app.jobs, job_handlers(app), worker_id="test", events=app.job_events)
        enqueue(app, JobType.submissions_refresh, CIK2, {"cik": CIK2})  # issuer 2 enters the catalogue
        assert [r.job.job_type for r in worker.run_until_idle(max_jobs=5)] == [JobType.submissions_refresh]
        if before_refresh is not None:
            before_refresh(app)
        enqueue(app, JobType.availability_refresh, CIK2, {"issuer_ids": [str(ISSUER2_ID)]})
        if after_refresh is None:
            runs = worker.run_until_idle(max_jobs=10)
        else:
            runs = worker.run_until_idle(max_jobs=1)
            assert [r.job.job_type for r in runs] == [JobType.availability_refresh]
            after_refresh(app)
            runs += worker.run_until_idle(max_jobs=10)
        yield Onboarded(app=app, sec=fakes.sec, worker=worker, runs=runs)
    finally:
        app.close()


def bootstrapped(tmp_path: Path, *, tenk: Transform | None = None, sic: str | None = None) -> dict[str, Any]:
    """Issuer 2's outcome when the full bootstrap processes the same evidence."""
    fakes = scenario.providers(tmp_path, candidate_ciks=())  # the seed comes from settings
    serve_issuer2(fakes.sec, tenk=tenk, sic=sic)
    settings = scenario.settings(
        tmp_path / "work", extra={"CII_DISCOVERY_SEED_CIKS": f"{scenario.CIK},{CIK2}"}
    )
    app = build_application(settings, overrides=fakes.overrides(None))
    try:
        report = bootstrap.run_bootstrap(
            app,
            bootstrap.BootstrapPlan(index_id=scenario.INDEX_ID),
            seed_ciks=settings.discovery_seed_ciks,
            progress=lambda _event: None,
        )
        assert report.errors == []
        return outcome(app)
    finally:
        app.close()


def outcome(app: Application) -> dict[str, Any]:
    issuer = app.catalogue_repo.get_issuer(ISSUER2_ID)
    assert issuer is not None and issuer.current_decision_id is not None
    decision = app.catalogue_repo.get_decision(issuer.current_decision_id)
    assert decision is not None
    latest = app.catalogue_repo.latest_successful_availability(ISSUER2_ID)
    assert latest is not None
    return {
        "classification": decision.classification,
        "business_category": decision.business_category,
        # SPOT_CHECK is the rules' random review sample (10%, seeded by the discovery run id, which only
        # the bootstrap has); the rules exclude it when comparing outcomes, and so does this test
        "reason_codes": sorted(c for c in decision.reason_codes if c != SPOT_CHECK_CODE),
        "published_tier": latest.result.published_tier,
        "indexed": app.filings.get_filing(TENK2).stage_status.index is StageStatus.succeeded,
        "research_ready": app.catalogue.get_entry(ISSUER2_ID).chat_enabled,
    }


# --- case 1: Item 1 sends an issuer that is eligible by SIC to review ------------------------------


def test_item1_evidence_that_triggers_review_keeps_the_new_issuer_out_of_research(tmp_path: Path) -> None:
    with incremental(tmp_path, tenk=with_item1(SHELL)) as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest]
        assert all(run.outcome.outcome == "succeeded" for run in world.runs)
        first, second = world.decisions()
        # first evaluation: SIC and name only (no 10-K stored yet)
        assert first.classification is C.core and "KW_SHELL" not in first.reason_codes
        # second evaluation: the stored Item 1 fires the shell-company review flag
        assert second.classification is C.review_required and "KW_SHELL" in second.reason_codes
        assert second.supersedes_decision_id == first.decision_id
        assert world.classification() is C.review_required
        assert world.tier() is PublishedTier.REVIEW_REQUIRED  # availability re-ran for the new class
        # ingested (the evidence is kept) but never queued for the serving index
        assert world.app.filings.get_filing(TENK2).stage_status.parse is StageStatus.succeeded
        assert world.jobs(JobType.index_build) == []
        assert not world.indexed() and not world.research_ready()


# --- case 2: Item 1 confirms the business -------------------------------------------------------


def test_item1_evidence_that_confirms_the_business_is_applied_and_the_issuer_is_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = AvailabilityRuns(monkeypatch)
    with incremental(tmp_path, tenk=with_item1(GASES), before_refresh=runs.install) as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest, JobType.index_build]
        assert all(run.outcome.outcome == "succeeded" for run in world.runs)
        first, second = world.decisions()
        assert "KW_INDUSTRIAL_GAS" not in first.reason_codes
        assert second.classification is C.core and "KW_INDUSTRIAL_GAS" in second.reason_codes
        assert any(e.kind == "keyword" and "item1_excerpt" in (e.note or "") for e in second.evidence)
        assert world.tier() is PublishedTier.A
        assert world.indexed() and world.research_ready()
        # the new decision is still core (not under review), so the refresh's availability run stands:
        # availability was evaluated once. (Counted directly: the SEC client caches Company Facts for
        # 24 hours, so the number of requests alone could not show it.)
        assert runs.tiers == [PublishedTier.A]
        assert world.companyfacts_requests() == 1


# --- case 3: no Item 1, or a failed ingestion ----------------------------------------------------


def test_an_issuer_awaiting_review_is_not_promoted_when_its_10k_has_no_item1(tmp_path: Path) -> None:
    """SIC 2800 routes the issuer to review; its 10-K is ingested for the evidence, as in the bootstrap."""
    with incremental(tmp_path, tenk=without_item1, sic="2800") as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest]
        tenk = world.app.filings.get_filing(TENK2)
        assert tenk.stage_status.parse is StageStatus.succeeded
        sections = world.app.documents.sections_for_filing(tenk.filing_id)
        assert sections and all(s.section_code != "10K.ITEM_1" for s in sections)
        (decision,) = world.decisions()  # missing evidence changes nothing
        assert decision.classification is C.review_required
        assert "GENERIC_CHEMICALS_SIC" in decision.reason_codes
        assert world.tier() is PublishedTier.REVIEW_REQUIRED
        assert world.jobs(JobType.index_build) == [] and not world.research_ready()


def _ingest_job() -> SimpleNamespace:
    return SimpleNamespace(job_id=uuid4(), job_type=JobType.filing_ingest, payload={"filing_id": str(uuid4())})


def test_a_failed_ingestion_evaluates_nothing_queues_nothing_and_fails_visibly() -> None:
    calls: list[str] = []
    outcome_ = SimpleNamespace(error_code=ErrorCode.PARSE_DECODE_FAILED, last_successful_stage="fetched")
    app = SimpleNamespace(
        ingestion=SimpleNamespace(ingest_filing=lambda *_a, **_k: outcome_),
        eligibility=SimpleNamespace(evaluate=lambda issuer_id: calls.append("evaluate")),
        jobs=SimpleNamespace(enqueue=lambda spec: calls.append("enqueue")),
    )
    with pytest.raises(CIIError) as caught:
        JobHandlers(app).filing_ingest(_ingest_job())  # type: ignore[arg-type]
    assert caught.value.code is ErrorCode.PARSE_DECODE_FAILED and caught.value.retryable is False
    assert calls == []  # no promotion from missing evidence, no index build


def test_a_transient_ingestion_failure_is_retried_with_nothing_evaluated_or_queued() -> None:
    calls: list[str] = []

    def unavailable(*_a: Any, **_k: Any) -> Any:
        raise CIIError(ErrorCode.SEC_TIMEOUT, retryable=True, user_message="The SEC request timed out.")

    app = SimpleNamespace(
        ingestion=SimpleNamespace(ingest_filing=unavailable),
        eligibility=SimpleNamespace(evaluate=lambda issuer_id: calls.append("evaluate")),
        jobs=SimpleNamespace(enqueue=lambda spec: calls.append("enqueue")),
    )
    with pytest.raises(CIIError) as caught:
        JobHandlers(app).filing_ingest(_ingest_job())  # type: ignore[arg-type]
    assert caught.value.retryable is True  # the worker schedules a bounded retry
    assert calls == []


# --- case 4: a manual decision stays sticky -------------------------------------------------------


def _manual_core(app: Application) -> None:
    app.eligibility.record_manual_decision(
        ManualDecisionCommand(
            issuer_id=ISSUER2_ID,
            classification=C.core,
            business_category=BusinessCategory.plastics_resins_elastomers,
            rationale="Its annual report describes resin manufacturing at its own plants.",
            evidence=[EvidenceRef(kind="reviewer_note", note="synthetic 10-K, Item 1")],
            reviewer="test",
        )
    )


def test_a_manual_decision_without_a_material_change_survives_the_second_pass(tmp_path: Path) -> None:
    with incremental(tmp_path, tenk=with_item1(SHELL), before_refresh=_manual_core) as world:
        decisions = world.decisions()
        assert decisions[-1].decision_basis is DecisionBasis.manual
        assert world.classification() is C.core  # KW_SHELL in Item 1 is not a material change
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest, JobType.index_build]
        assert world.indexed() and world.research_ready()
        assert len(world.decisions()) == len(decisions) == 2  # SIC decision + manual, nothing appended


# --- case 5: a retried ingestion job duplicates nothing -------------------------------------------


def test_running_the_same_ingestion_again_appends_and_queues_nothing_new(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = AvailabilityRuns(monkeypatch)
    with incremental(tmp_path, tenk=with_item1(GASES), before_refresh=runs.install) as world:
        job = next(run.job for run in world.runs if run.job.job_type is JobType.filing_ingest)
        decisions = len(world.decisions())
        tenk = world.app.filings.get_filing(TENK2)
        chunks = len(world.app.documents.chunks_for_filing(tenk.filing_id, scenario.CHUNKER_ID))
        downloads = sum(1 for path in world.sec.paths if path == TENK2_DOCUMENT)
        facts_requests = world.companyfacts_requests()
        evaluations = len(runs.results)
        JobHandlers(world.app).filing_ingest(job)  # the same job, run again (a retry)
        assert len(world.decisions()) == decisions
        assert len(runs.results) == evaluations == 1  # no availability run beyond the refresh's
        assert len(world.jobs(JobType.index_build)) == 1  # same idempotency key: no second build
        assert len(world.app.documents.chunks_for_filing(tenk.filing_id, scenario.CHUNKER_ID)) == chunks
        assert sum(1 for path in world.sec.paths if path == TENK2_DOCUMENT) == downloads
        assert world.companyfacts_requests() == facts_requests
        assert world.worker.run_until_idle(max_jobs=5) == []


def test_a_retry_after_an_interrupted_second_pass_finishes_it_without_a_second_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first attempt stops after the new decision, before availability: the retry completes it."""
    state = {"interrupted": False}

    def interrupt_once(app: Application) -> None:
        evaluate = app.availability.evaluate
        calls = {"n": 0}

        def flaky(issuer_id: Any, **kwargs: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 2:  # 1: the refresh's own evaluation; 2: the second pass
                state["interrupted"] = True
                raise CIIError(ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="Retry later.")
            return evaluate(issuer_id, **kwargs)

        monkeypatch.setattr(app.availability, "evaluate", flaky)

    with incremental(tmp_path, tenk=with_item1(SHELL), before_refresh=interrupt_once) as world:
        assert state["interrupted"]
        (job,) = world.jobs(JobType.filing_ingest)
        assert job.status is JobStatus.queued and job.attempts == 1  # visible, scheduled for retry
        assert world.classification() is C.review_required  # the decision was written
        assert world.jobs(JobType.index_build) == []  # and nothing was indexed meanwhile
        world.app.clock.advance(timedelta(hours=2))  # type: ignore[attr-defined]  # past the backoff
        again = world.worker.run_until_idle(max_jobs=5)
        assert [r.job.job_type for r in again] == [JobType.filing_ingest]
        assert len(world.decisions()) == 2  # no second review decision
        assert world.tier() is PublishedTier.REVIEW_REQUIRED  # availability finally re-ran
        assert world.jobs(JobType.index_build) == [] and not world.research_ready()


# --- which classification changes re-run availability ----------------------------------------------
#
# Availability reads the classification in one place: ``review_required`` or not (published tier and
# the CLASSIFICATION_REVIEW reason; tests/unit/catalogue/test_availability.py::
# test_classification_affects_availability_only_through_review_required). The second pass therefore
# re-runs availability when the stored run and the issuer disagree on that, and never for a change
# between core and adjacent. The decision below arrives while the ingest waits in the queue.


def _decide(classification: IndustryClassification, category: BusinessCategory) -> Callable[[Application], None]:
    def record(app: Application) -> None:
        app.eligibility.record_manual_decision(
            ManualDecisionCommand(
                issuer_id=ISSUER2_ID,
                classification=classification,
                business_category=category,
                rationale="Reviewed from the issuer's annual report, Item 1.",
                evidence=[EvidenceRef(kind="reviewer_note", note="synthetic 10-K, Item 1")],
                reviewer="test",
            )
        )

    return record


def _retry_ingest(world: Onboarded) -> None:
    job = next(run.job for run in world.runs if run.job.job_type is JobType.filing_ingest)
    JobHandlers(world.app).filing_ingest(job)


def test_a_change_between_core_and_adjacent_keeps_the_stored_availability(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = AvailabilityRuns(monkeypatch)
    to_adjacent = _decide(C.adjacent, BusinessCategory.paints_coatings)
    with incremental(tmp_path, before_refresh=runs.install, after_refresh=to_adjacent) as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest, JobType.index_build]
        assert all(run.outcome.outcome == "succeeded" for run in world.runs)
        assert world.classification() is C.adjacent
        # availability ran once, for the refresh, when the issuer was core: that run still stands
        assert runs.tiers == [PublishedTier.A]
        assert world.availability().run_id == runs.results[0].run_id
        assert world.indexed() and world.research_ready()


def test_leaving_review_reruns_availability_once_and_the_issuer_is_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SIC 2800 sends the issuer to review; the reviewer decides it while the ingest is queued."""
    runs = AvailabilityRuns(monkeypatch)
    to_core = _decide(C.core, BusinessCategory.specialty_chemicals)
    with incremental(tmp_path, sic="2800", before_refresh=runs.install, after_refresh=to_core) as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest, JobType.index_build]
        # the refresh's run was computed while the issuer was under review, so the second pass ran
        # availability again, once, and that run publishes the issuer
        assert runs.tiers == [PublishedTier.REVIEW_REQUIRED, PublishedTier.A]
        first, second = runs.results
        assert AvailabilityReason.CLASSIFICATION_REVIEW in first.failure_reasons
        assert AvailabilityReason.CLASSIFICATION_REVIEW not in second.failure_reasons
        assert world.availability().run_id == second.run_id
        assert world.companyfacts_requests() == 1  # the re-run read Company Facts from the 24 h cache
        assert world.classification() is C.core and world.indexed() and world.research_ready()
        _retry_ingest(world)  # a retry finds the stored run current: no third availability run
        assert len(runs.results) == 2
        assert len(world.jobs(JobType.index_build)) == 1


@pytest.mark.parametrize("sic", [None, "2800"], ids=["was-core", "was-under-review"])
def test_an_issuer_excluded_before_the_second_pass_is_not_indexed_or_reevaluated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sic: str | None
) -> None:
    """Excluded issuers are never evaluated for availability (as in the bootstrap and the scheduled
    refresh): the second pass does not evaluate one and never indexes its filing."""
    runs = AvailabilityRuns(monkeypatch)
    to_excluded = _decide(C.excluded, BusinessCategory.diversified_limited_chemical)
    with incremental(tmp_path, sic=sic, before_refresh=runs.install, after_refresh=to_excluded) as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest]
        assert all(run.outcome.outcome == "succeeded" for run in world.runs)
        assert world.classification() is C.excluded
        assert world.app.filings.get_filing(TENK2).stage_status.parse is StageStatus.succeeded
        assert len(runs.results) == 1  # the refresh's run only: nothing was evaluated again
        assert world.jobs(JobType.index_build) == []
        assert not world.indexed() and not world.research_ready()
        _retry_ingest(world)
        assert len(runs.results) == 1 and world.jobs(JobType.index_build) == []


# --- bootstrap and incremental onboarding agree ---------------------------------------------------


@pytest.mark.parametrize(
    ("tenk", "sic"),
    [(None, None), (with_item1(SHELL), None), (with_item1(GASES), None), (without_item1, "2800")],
    ids=["fixture-item1", "item1-shell-company", "item1-industrial-gases", "no-item1-sic-2800"],
)
def test_bootstrap_and_incremental_onboarding_reach_the_same_eligibility_outcome(
    tmp_path: Path, tenk: Transform | None, sic: str | None
) -> None:
    expected = bootstrapped(tmp_path / "bootstrap", tenk=tenk, sic=sic)
    with incremental(tmp_path / "incremental", tenk=tenk, sic=sic) as world:
        assert outcome(world.app) == expected


def test_a_review_resolved_after_the_evidence_ingest_is_indexed_on_the_next_refresh(tmp_path: Path) -> None:
    """Closure pass 2026-11-29 (review finding F2). Under review, the issuer's 10-K is ingested as
    evidence and not indexed. When the review ends in core or adjacent after that ingest ran (the
    usual order), the issuer's next refresh queues the index build that filing_ingest could not:
    the filing is already parsed, so no second ingest runs and nothing else would index it."""
    with incremental(tmp_path, sic="2800") as world:
        assert world.kinds == [JobType.availability_refresh, JobType.filing_ingest]
        assert world.classification() is C.review_required
        assert world.app.filings.get_filing(TENK2).stage_status.parse is StageStatus.succeeded
        assert world.jobs(JobType.index_build) == [] and not world.indexed()

        _decide(C.core, BusinessCategory.specialty_chemicals)(world.app)  # the reviewer approves
        enqueue(world.app, JobType.availability_refresh, CIK2, {"issuer_ids": [str(ISSUER2_ID)]})
        world.worker.run_until_idle(max_jobs=10)
        assert world.tier() is PublishedTier.A and world.classification() is C.core
        assert len(world.jobs(JobType.index_build)) == 1
        assert world.indexed() and world.research_ready()

        # a later refresh adds neither an ingest nor a second index build
        enqueue(world.app, JobType.availability_refresh, CIK2, {"issuer_ids": [str(ISSUER2_ID)]})
        world.worker.run_until_idle(max_jobs=10)
        assert len(world.jobs(JobType.index_build)) == 1 and len(world.jobs(JobType.filing_ingest)) == 1


def test_an_issuer_that_stays_under_review_is_still_not_indexed_by_a_refresh(tmp_path: Path) -> None:
    with incremental(tmp_path, sic="2800") as world:
        assert world.classification() is C.review_required
        enqueue(world.app, JobType.availability_refresh, CIK2, {"issuer_ids": [str(ISSUER2_ID)]})
        world.worker.run_until_idle(max_jobs=10)
        assert world.jobs(JobType.index_build) == [] and not world.indexed() and not world.research_ready()
