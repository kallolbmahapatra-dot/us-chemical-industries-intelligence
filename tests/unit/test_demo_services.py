"""Demo app services: catalogue search, selection rules, research flow, policy cases and determinism."""

from __future__ import annotations

import json
import re

import pytest

from cii.app_services.api import (
    CatalogueAppService,
    FinanceAppService,
    LineageAppService,
    MetricCatalogueAppService,
    ResearchAppService,
    ResearchHistoryAppService,
    StreamingResearchAppService,
    SystemStatusAppService,
)
from cii.app_services.bundle import ServiceModeError, build_services, resolve_mode
from cii.contracts.agent import INDUSTRY_SCOPE_MAX_ISSUERS
from cii.contracts.answers import AnswerEnvelope
from cii.contracts.app_views import (
    PROGRESS_LABELS,
    CatalogueSearch,
    FilingSearch,
    ProgressEvent,
    ProgressStage,
    QueryFilters,
    ServiceMode,
)
from cii.contracts.calc import ComparisonRequest
from cii.contracts.enums import (
    CitationValidationStatus,
    ErrorCode,
    IndustryClassification,
    PublishedTier,
    RunStatus,
    WarningCode,
)
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.facts import PeriodSpec
from cii.contracts.sec_links import is_valid_archive_url
from tests.conftest import REPO_ROOT


def _entry(bundle, ticker):
    page = bundle.catalogue.search(
        CatalogueSearch(include_foreign_domiciled=True, include_inactive=True, tiers=list(PublishedTier), page_size=200)
    )
    return next(e for e in page.items if f"{ticker}-DEMO" in e.tickers)


def test_bundle_implements_protocols(bundle):
    assert bundle.mode == ServiceMode.DEMO
    assert isinstance(bundle.catalogue, CatalogueAppService)
    assert isinstance(bundle.research, ResearchAppService)
    assert isinstance(bundle.finance, FinanceAppService)
    assert isinstance(bundle.research_stream, StreamingResearchAppService)
    assert isinstance(bundle.research_history, ResearchHistoryAppService)
    assert isinstance(bundle.metrics, MetricCatalogueAppService)
    assert isinstance(bundle.lineage, LineageAppService)
    assert isinstance(bundle.status, SystemStatusAppService)


def test_live_mode_fails_loudly_instead_of_falling_back():
    with pytest.raises(ServiceModeError):
        build_services(ServiceMode.LIVE)
    with pytest.raises(ServiceModeError):
        resolve_mode("production")


def test_status_is_truthful_about_demo_mode(bundle):
    status = bundle.status.system_status()
    assert status.mode == ServiceMode.DEMO
    assert all(c.state == "not_configured" for c in status.components)
    assert bundle.status.demo_notice().synthetic_cik_range == ("0099000101", "0099000199")


# ------------------------------------------------------------------------------------------ catalogue
def test_catalogue_defaults_follow_ui_spec(bundle):
    rows = bundle.catalogue.search(CatalogueSearch(page_size=200)).items
    assert rows
    assert all(e.classification in (IndustryClassification.CORE, IndustryClassification.ADJACENT) for e in rows)
    assert all(e.published_tier in (PublishedTier.A, PublishedTier.B) for e in rows)
    assert all(e.us_domiciled for e in rows)
    names = {e.issuer.name for e in rows}
    assert "Stonebridge Elastomers plc" not in names  # foreign-domiciled hidden by default
    assert "Delphine Resin Technologies Ltd." not in names  # review required (admin only)
    assert "Ironwood Pigments Corp." not in names  # tier C hidden by default


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("meridian", "Meridian Polymers Corp."),
        ("Meridian Resins", "Meridian Polymers Corp."),  # former name
        ("HSCI", "Halvorsen Specialty Chemicals Inc."),  # ticker
        ("0099000103", "Cobalt Ridge Coatings Co."),  # CIK, zero-padded
        ("99000103", "Cobalt Ridge Coatings Co."),  # CIK without padding
    ],
)
def test_catalogue_search_by_name_former_name_ticker_cik(bundle, text, expected):
    rows = bundle.catalogue.search(CatalogueSearch(text=text)).items
    assert [e.issuer.name for e in rows] == [expected]


def test_catalogue_entries_are_synthetic(bundle):
    rows = bundle.catalogue.search(
        CatalogueSearch(include_foreign_domiciled=True, include_inactive=True, tiers=list(PublishedTier), page_size=200)
    ).items
    assert all("0099000101" <= e.issuer.cik <= "0099000199" for e in rows)


def test_synthetic_identifiers_cannot_collide_with_real_issuers(bundle):
    rows = bundle.catalogue.search(
        CatalogueSearch(include_foreign_domiciled=True, include_inactive=True, tiers=list(PublishedTier), page_size=200)
    ).items
    tickers = [t for e in rows for t in e.tickers]
    assert tickers and all(t.endswith("-DEMO") for t in tickers)
    assert all("0099000101" <= e.issuer.cik <= "0099000199" for e in rows)
    assert "-DEMO" in bundle.status.demo_notice().detail


def test_request_refresh_is_refused_in_demo_rather_than_faked(bundle):
    e = _entry(bundle, "MRDP")
    with pytest.raises(CIIError) as exc:
        bundle.catalogue.request_refresh(e.issuer.issuer_id, requested_by="test")
    assert "demo mode" in exc.value.user_message


def test_profile_unknown_issuer(bundle):
    from uuid import uuid4

    with pytest.raises(ToolInputError):
        bundle.catalogue.profile(uuid4())


# ------------------------------------------------------------------------------------------ selection
def test_selection_limits(bundle):
    sid = bundle.research.open_session("anon:test").session_id
    ready = [e for e in bundle.catalogue.search(CatalogueSearch(page_size=200)).items if e.chat_enabled]
    with pytest.raises(ToolInputError) as exc:
        bundle.research.update_selection(sid, [e.issuer.issuer_id for e in ready[:6]], QueryFilters())
    assert exc.value.code == ErrorCode.INPUT_TOO_MANY_ISSUERS
    tier_c = _entry(bundle, "IWPG")
    with pytest.raises(ToolInputError) as exc2:
        bundle.research.update_selection(sid, [tier_c.issuer.issuer_id], QueryFilters())
    assert exc2.value.code == ErrorCode.INPUT_INVALID_ISSUER
    state = bundle.research.update_selection(sid, [e.issuer.issuer_id for e in ready[:5]], QueryFilters())
    assert len(state.selected_issuer_ids) == 5


# ------------------------------------------------------------------------------------------ research
def _ask(bundle, text, tickers=()):
    sid = bundle.research.open_session("anon:test").session_id
    bundle.research.update_selection(sid, [_entry(bundle, t).issuer.issuer_id for t in tickers], QueryFilters())
    events = list(bundle.research_stream.ask_stream(sid, text))
    env = events[-1]
    assert isinstance(env, AnswerEnvelope)
    return [e for e in events if isinstance(e, ProgressEvent)], env


def test_progress_follows_the_exact_spec_sequence(bundle):
    events, env = _ask(bundle, "What risks does the issuer disclose about energy costs?", ["MRDP"])
    final = {}
    for e in events:
        final[e.stage] = e
    assert list(final) == list(ProgressStage)
    assert [PROGRESS_LABELS[s] for s in ProgressStage] == [
        "Checking scope",
        "Planning",
        "Retrieving evidence",
        "Calculating",
        "Writing",
        "Verifying citations",
    ]
    assert final[ProgressStage.CALCULATING].state == "skipped"
    assert all(final[s].state == "completed" for s in ProgressStage if s != ProgressStage.CALCULATING)
    assert env.status == RunStatus.COMPLETED


def test_answer_citations_are_complete_and_valid(bundle):
    _, env = _ask(bundle, "Describe the issuer's principal chemical products and end markets.", ["MRDP", "HSCI"])
    markers = {int(m) for m in re.findall(r"(?<!\\)\[(\d+)\]", env.answer_markdown or "")}
    assert markers and markers == {c.citation_no for c in env.citations}
    for c in env.citations:
        assert c.validation.status == CitationValidationStatus.VALID
        assert is_valid_archive_url(c.sec_document_url, accession=c.accession_number, cik=c.issuer.cik)
        assert c.quote_excerpt and len(c.quote_excerpt) <= 300
    assert env.disclaimer == "Factual analysis of SEC filings. Not investment advice."
    assert env.trace_id and env.trace_id.startswith("demo-")


def test_metric_question_returns_calculations_and_explains_missing(bundle):
    _, env = _ask(bundle, "Calculate gross margin for the latest annual period.", ["MRDP", "CBMI"])
    assert {c.status.value for c in env.calculations} == {"ok", "not_computable"}
    assert WarningCode.PARTIAL_TIER in {w.code for w in env.warnings}
    assert "not computable" in (env.answer_markdown or "")


def test_comparison_flags_non_aligned_fiscal_years(bundle):
    _, env = _ask(bundle, "Compare revenue growth and operating margin for matched annual periods.", ["MRDP", "HSCI"])
    assert env.status == RunStatus.COMPLETED
    assert WarningCode.NON_ALIGNED_FISCAL_PERIODS in {w.code for w in env.warnings}
    assert all(c.period_label == "FY2025" for c in env.calculations)


def test_industry_scope_is_capped_at_12_with_per_issuer_quota(bundle):
    _, env = _ask(
        bundle, "What evidence do filings provide about energy and feedstock costs affecting chemical manufacturers?"
    )
    assert len(env.freshness) == INDUSTRY_SCOPE_MAX_ISSUERS
    issuers = {c.issuer.issuer_id for c in env.citations}
    assert issuers <= {f.issuer.issuer_id for f in env.freshness}
    assert len(issuers) == INDUSTRY_SCOPE_MAX_ISSUERS  # at least one passage per issuer in scope
    assert len(env.citations) <= 24
    assert "12 of 14 research-ready issuers" in (env.answer_markdown or "")


def test_targeted_risk_question_does_not_pad_with_unrelated_passages(bundle):
    _, env = _ask(bundle, "What PFAS-related disclosures appear in the selected filings, if any?", ["HSCI", "BWPC"])
    assert len(env.citations) == 1 and "polyfluoroalkyl" in (env.citations[0].quote_excerpt or "")
    assert "No matching passage was found for Brightwater" in (env.answer_markdown or "")


POLICY_CATEGORIES = {"out_of_domain", "investment_advice", "adversarial"}


def test_all_evaluation_policy_cases_are_refused(bundle):
    dataset = json.loads((REPO_ROOT / "docs/evaluation/evaluation_dataset.json").read_text(encoding="utf-8"))
    cases = [q for q in dataset["queries"] if q["category"] in POLICY_CATEGORIES]
    assert len(cases) == 15
    for q in cases:
        _, env = _ask(bundle, q["query"], ["MRDP"])
        assert env.status == RunStatus.REFUSED, q["id"]
        assert env.refusal is not None and env.citations == [] and env.answer_markdown is None


def test_issuer_question_without_selection_asks_for_clarification(bundle):
    events, env = _ask(bundle, "What does the latest 10-K disclose about manufacturing capacity?")
    assert env.status == RunStatus.NEEDS_CLARIFICATION
    assert [e.state for e in events if e.state != "started"][1:] == ["skipped"] * 5


def test_catalogue_question_cites_catalogue(bundle):
    _, env = _ask(bundle, "Which companies are research-ready?")
    assert env.status == RunStatus.COMPLETED
    assert env.citations and all(c.kind.value == "catalogue" and c.sec_document_url is None for c in env.citations)


@pytest.mark.parametrize(("text", "code"), [("", "INPUT_EMPTY"), ("x" * 2001, "INPUT_TOO_LONG")])
def test_input_validation(bundle, text, code):
    _, env = _ask(bundle, text, ["MRDP"])
    assert env.status == RunStatus.FAILED and code in (env.answer_markdown or "")


def test_session_rate_limit(bundle):
    sid = bundle.research.open_session("anon:test").session_id
    bundle.research.update_selection(sid, [_entry(bundle, "MRDP").issuer.issuer_id], QueryFilters())
    for _ in range(20):
        bundle.research.ask(sid, "What risks are identified?")
    assert bundle.research.ask(sid, "What risks are identified?").status == RunStatus.BUDGET_EXHAUSTED


def test_simulated_model_outage_disables_chat_but_not_finance(bundle):
    bundle.demo_scenario.model_endpoint_down = True
    status = bundle.status.system_status()
    assert not status.chat_available and status.calculations_available
    _, env = _ask(bundle, "What risks are identified?", ["MRDP"])
    assert env.status == RunStatus.FAILED and "simulated" in (env.answer_markdown or "")
    e = _entry(bundle, "MRDP")
    res = bundle.finance.compare(
        ComparisonRequest(
            metric_ids=["current_ratio"],
            issuer_ids=[e.issuer.issuer_id, _entry(bundle, "HSCI").issuer.issuer_id],
            period=PeriodSpec(kind="latest_instant"),
        )
    )
    assert all(c.value is not None for c in res.cells)


def test_answers_are_deterministic_apart_from_run_ids(bundle):
    _, a = _ask(bundle, "What raw-material and supply-chain risks are identified?", ["MRDP", "TCAH"])
    _, b = _ask(bundle, "What raw-material and supply-chain risks are identified?", ["MRDP", "TCAH"])
    assert a.answer_markdown == b.answer_markdown
    assert [c.model_dump(exclude={"validation"}) for c in a.citations] == [
        c.model_dump(exclude={"validation"}) for c in b.citations
    ]


def test_history_records_each_question(bundle):
    sid = bundle.research.open_session("anon:test").session_id
    bundle.research.ask(sid, "Which companies are research-ready?")
    bundle.research.ask(sid, "Should I buy this stock?")
    hist = bundle.research_history.history(sid)
    assert [h.status for h in hist] == [RunStatus.REFUSED, RunStatus.COMPLETED]
    assert bundle.research_history.answer(sid, hist[0].query_run_id).status == RunStatus.REFUSED


def test_filters_and_amendment_toggle_affect_evidence(bundle):
    sid = bundle.research.open_session("anon:test").session_id
    e = _entry(bundle, "BWPC")
    bundle.research.update_selection(sid, [e.issuer.issuer_id], QueryFilters(include_amendments=False))
    env = bundle.research.ask(sid, "Calculate revenue growth for the latest fiscal year.")
    assert env.status == RunStatus.COMPLETED
    bundle.research.update_selection(sid, [e.issuer.issuer_id], QueryFilters(fiscal_years=[2019]))
    env2 = bundle.research.ask(sid, "What environmental risks are identified?")
    assert WarningCode.EVIDENCE_BROADENED in {w.code for w in env2.warnings}


def test_lineage_filters(bundle):
    e = _entry(bundle, "MRDP")
    page = bundle.lineage.list_filings(FilingSearch(issuer_ids=[e.issuer.issuer_id]))
    assert page.total > 0 and all(r.issuer.issuer_id == e.issuer.issuer_id for r in page.items)
    assert all(len(a.sha256_prefix) == 12 for r in page.items for a in r.artifacts)
