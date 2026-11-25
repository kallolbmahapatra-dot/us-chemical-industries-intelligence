"""Issuer and availability contracts (F §4.2, §4.4; E §3.3, §3.5; G §5.3.1)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from cii.contracts.availability import (
    AvailabilityBatchSummary,
    AvailabilityResult,
    AvailabilityScope,
    ConceptCoverage,
    DownloadTest,
    ExpectedCoverage,
    LateFilingNoticeRecord,
    LateNoticeAssessment,
    Part2Evidence,
)
from cii.contracts.enums import ConsistencyStatus, LateNoticeOutcome, PublishedTier
from cii.contracts.facts import ConceptCoverage as FactsConceptCoverage
from cii.contracts.ids import filing_id_for, issuer_id_for
from cii.contracts.issuer import (
    CatalogueEntry,
    DiscoveryRunSummary,
    DiscoverySource,
    EligibilityDecision,
    EvidenceRef,
    IssuerMention,
    ManualDecisionCommand,
    NameAlias,
    ReviewImportSummary,
    RuleTraceEntry,
    TickerObservation,
)
from cii.contracts.issuer import ConceptCoverage as IssuerConceptCoverage
from tests.unit.contracts.builders import ACCESSION, CIK_A, DOC_URL, NOW, U1, U2, issuer_ref

# --- eligibility -------------------------------------------------------------------------------

EVIDENCE = {"kind": "reviewer_note", "note": "Reviewed the business description in Item 1."}
RATIONALE = "Primarily a coatings manufacturer."  # >= 20 characters


def _decision(**overrides: Any) -> EligibilityDecision:
    values: dict[str, Any] = {
        "decision_id": U1,
        "issuer_id": issuer_id_for(CIK_A),
        "classification": "adjacent",
        "business_category": "paints_coatings",
        "decision_basis": "manual",
        "rules_version": "1.1.0-proposed",
        "rule_trace": [],
        "reason_codes": [],
        "evidence": [EVIDENCE],
        "rationale": RATIONALE,
        "decided_by": "reviewer:r1",
        "decided_at": NOW,
        "supersedes_decision_id": None,
    }
    values.update(overrides)
    return EligibilityDecision(**values)


def test_a_manual_decision_needs_a_rationale_and_evidence() -> None:
    assert _decision().rationale == RATIONALE
    assert len("x" * 20) == 20 and _decision(rationale="x" * 20).rationale == "x" * 20
    for overrides in (
        {"rationale": None},
        {"rationale": "x" * 19},
        {"rationale": "  " + "x" * 19 + "  "},  # stripped before the length is checked
        {"evidence": []},
    ):
        with pytest.raises(ValidationError, match="manual decision"):
            _decision(**overrides)


def test_a_rule_decision_needs_neither() -> None:
    decision = _decision(
        decision_basis="rule",
        rationale=None,
        evidence=[],
        decided_by="system:rules@1.1.0",
        rule_trace=[
            RuleTraceEntry(rule_id="SIC_DEFAULT", inputs={"sic": "2851"}, outcome="adjacent")
        ],
        reason_codes=["SIC_DEFAULT_ADJACENT"],
    )
    assert decision.rule_trace[0].inputs == {"sic": "2851"}
    with pytest.raises(ValidationError):
        _decision(decided_at=datetime(2026, 11, 25, 12, 0))  # naive timestamp


def test_manual_decision_command_enforces_the_same_minimums() -> None:
    command = ManualDecisionCommand(
        issuer_id=issuer_id_for(CIK_A),
        classification="core",
        business_category="specialty_chemicals",
        rationale=RATIONALE,
        evidence=[EVIDENCE],
        reviewer="r1",
    )
    assert command.evidence[0].kind == "reviewer_note"
    for overrides in ({"rationale": "too short"}, {"evidence": []}, {"reviewer": ""}):
        with pytest.raises(ValidationError):
            ManualDecisionCommand(**{**command.model_dump(), **overrides})
    with pytest.raises(ValidationError):
        EvidenceRef(kind="hearsay", note="x")
    with pytest.raises(ValidationError):
        EvidenceRef(kind="sic", note="x" * 501)


def test_observations_and_small_catalogue_models() -> None:
    alias = NameAlias(
        alias_type="former_name",
        name="Synthetic Holdings Inc.",
        sec_valid_from=date(2018, 8, 24),
        sec_valid_to=None,
        first_observed_at=NOW,
        last_observed_at=NOW,
    )
    assert alias.alias_type == "former_name"
    with pytest.raises(ValidationError):
        TickerObservation(
            ticker="dow",  # tickers are upper-case
            exchange="NYSE",
            source="submissions_api",
            first_observed_at=NOW,
            last_observed_at=NOW,
            is_current=True,
        )
    mention = IssuerMention(
        issuer=issuer_ref(), matched_text="Synthetic", char_start=4, char_end=13
    )
    assert mention.issuer.cik == CIK_A
    assert DiscoverySource(kind="bulk_submissions_zip").kind == "bulk_submissions_zip"
    summary = DiscoveryRunSummary(
        run_id=U1,
        source_kind="bulk_submissions_zip",
        status="succeeded",
        rules_version="1.1.0-proposed",
        dry_run=False,
        started_at=NOW,
        finished_at=None,
        counts={"scanned": 900000, "candidates": 412, "excluded_by_sic": {"2834": 5200}},
        candidate_manifest_artifact_id=None,
    )
    assert summary.counts["excluded_by_sic"] == {"2834": 5200}
    assert ReviewImportSummary(rows_read=3, imported=2, skipped=1).errors == []


def _entry(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "issuer": issuer_ref(),
        "tickers": ["SYNP"],
        "exchanges": ["NYSE"],
        "classification": "core",
        "business_category": "plastics_resins_elastomers",
        "us_domiciled": True,
        "incorporation_jurisdiction": "Delaware",
        "incorporation_country": "US",
        "sec_reporting_status": "active",
        "exchange_listing_status": "listed",
        "published_tier": "A",
        "data_tier": "A",
        "latest_tracked_form": "10-K",
        "latest_tracked_filing_date": date(2026, 2, 5),
        "tenk_count": 1,
        "tenk_amendment_count": 0,
        "tenq_count": 3,
        "tenq_amendment_count": 0,
        "eightk_selected_count": 4,
        "tenk_filing_dates": [date(2026, 2, 5)],
        "tenq_filing_dates": [],
        "eightk_filing_dates": [],
        "xbrl_coverage_ratio": "0.9167",
        "core_concept_coverage": [],
        "last_success_at": NOW,
        "last_attempt_status": "succeeded",
        "is_stale": False,
        "research_readiness": "indexed",
        "selectable": True,
        "chat_enabled": True,
        "calc_enabled": True,
    }
    values.update(overrides)
    return values


def test_catalogue_entry_matches_the_ui_shape() -> None:
    entry = CatalogueEntry(**_entry())
    assert entry.failure_reasons == []  # default kept for the UI; F lists the field without one
    assert entry.xbrl_coverage_ratio == Decimal("0.9167")
    assert entry.published_tier is PublishedTier.A
    flagged = CatalogueEntry(**_entry(failure_reasons=["ANNUAL_OVERDUE"], published_tier=None))
    assert flagged.failure_reasons[0].value == "ANNUAL_OVERDUE"
    for overrides in (
        {"research_readiness": "ready"},
        {"last_attempt_status": "running"},
        {"tickers": ["lowercase"]},
        {"failure_reasons": ["NOT_A_REASON"]},
    ):
        with pytest.raises(ValidationError):
            CatalogueEntry(**_entry(**overrides))


def test_concept_coverage_is_one_class_re_exported() -> None:
    assert ConceptCoverage is FactsConceptCoverage is IssuerConceptCoverage


# --- late-filing notices (C-05, C-06) ----------------------------------------------------------

ADJUSTED_DUE = date(2026, 3, 2)
EXTENDED_DUE = date(2026, 3, 17)


def _check(rep_id: str, statement: str, status: str = "marked") -> dict[str, Any]:
    return {
        "rep_id": rep_id,
        "statement": statement,
        "status": status,
        "layout": "per_statement",
        "label_offset": 100,
        "marker_offset": 96,
        "marker_glyph": "x",
        "marker_count": 1,
    }


BOTH = [_check("REP_EFFORT", "a"), _check("REP_FILING_WITHIN", "b")]


def _assessment(**overrides: Any) -> dict[str, Any]:
    """An extension that is still pending: timely notice, both representations, report not filed."""
    values: dict[str, Any] = {
        "notice_presence": "same_report",
        "accession_number": "0009999901-26-000020",
        "form": "NT 10-K",
        "filing_date": date(2026, 3, 3),
        "period_of_report": date(2025, 12, 31),
        "period_basis": "header",
        "notice_deadline": date(2026, 3, 3),
        "timely": True,
        "representation": "both_marked",
        "representation_detail": BOTH,
        "representation_established": True,
        "evidence_completeness": "complete",
        "evidence_gaps": [],
        "report_outcome": "not_filed_extension_open",
        "outcome": "extension_pending",
        "extension_applied": True,
        "extended_due_date": EXTENDED_DUE,
        "regulatory_due_date": EXTENDED_DUE,
        "operational_anchor_date": EXTENDED_DUE,
        "availability_reason": "NT_FILED_PENDING",
    }
    values.update(overrides)
    return values


NOT_APPLIED = {
    "outcome": "representations_partial",
    "extension_applied": False,
    "representation": "partial",
    "representation_established": False,
    "regulatory_due_date": ADJUSTED_DUE,
    "operational_anchor_date": ADJUSTED_DUE,
    "availability_reason": "NT_PARTIAL_REPRESENTATION",
}


def test_an_applied_extension_is_consistent() -> None:
    pending = LateNoticeAssessment(**_assessment())
    assert pending.extension_applied and pending.regulatory_due_date == EXTENDED_DUE
    satisfied = LateNoticeAssessment(
        **_assessment(
            outcome="extension_satisfied",
            report_outcome="filed_within_extension",
            availability_reason=None,
        )
    )
    assert satisfied.outcome is LateNoticeOutcome.extension_satisfied


@pytest.mark.parametrize(
    "overrides",
    [
        # extension_applied <=> outcome in (extension_pending, extension_satisfied)
        {"extension_applied": False, "regulatory_due_date": ADJUSTED_DUE},
        {"outcome": "notice_late"},
        {**NOT_APPLIED, "extension_applied": True, "regulatory_due_date": EXTENDED_DUE},
        # extension_applied => timely, established, report inside or within the extension
        {"timely": False},
        {"timely": None},
        {"representation_established": False},
        {"report_outcome": "filed_after_extension"},
        {"report_outcome": "not_filed_extension_expired"},
        {"report_outcome": "filed_by_adjusted_due"},
        # extension_applied => regulatory_due_date == extended_due_date
        {"regulatory_due_date": ADJUSTED_DUE},
    ],
)
def test_late_notice_extension_rules(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        LateNoticeAssessment(**_assessment(**overrides))


def test_an_extension_that_is_not_applied() -> None:
    partial = LateNoticeAssessment(**_assessment(**NOT_APPLIED))
    assert not partial.extension_applied and partial.regulatory_due_date == ADJUSTED_DUE
    # extension_not_satisfied: established and timely, but the report came too late.
    LateNoticeAssessment(
        **_assessment(
            outcome="extension_not_satisfied",
            extension_applied=False,
            report_outcome="filed_after_extension",
            regulatory_due_date=ADJUSTED_DUE,
            availability_reason="NT_EXTENSION_NOT_APPLIED",
        )
    )


def test_evidence_undetermined_needs_incomplete_evidence() -> None:
    undetermined = {
        **NOT_APPLIED,
        "outcome": "evidence_undetermined",
        "representation": "undetermined",
        "evidence_completeness": "incomplete",
        "evidence_gaps": ["part2_evidence_undetermined"],
        "availability_reason": "NT_EXTENSION_NOT_APPLIED",
    }
    assert LateNoticeAssessment(**_assessment(**undetermined)).evidence_gaps
    with pytest.raises(ValidationError, match="evidence_undetermined"):
        LateNoticeAssessment(**_assessment(**{**undetermined, "evidence_completeness": "complete"}))


def _coverage(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "status": "current",
        "deadline_class": "large_accelerated",
        "last_periodic": None,
        "next_expected_form": "10-K",
        "next_expected_period_end": date(2025, 12, 31),
        "statutory_due_date": date(2026, 3, 1),
        "adjusted_due_date": ADJUSTED_DUE,
        "late_notice": None,
        "regulatory_due_date": ADJUSTED_DUE,
        "operational_due_date": date(2026, 3, 12),
        "grace_calendar_days": 10,
        "calendar_version": "1.0.0",
        "calendar_coverage": "verified",
        "explanation": "The annual report for FY2025 is expected by 2026-03-02.",
    }
    values.update(overrides)
    return values


def test_expected_coverage_ties_the_notice_to_the_adjusted_due_date() -> None:
    ExpectedCoverage(**_coverage())
    ExpectedCoverage(**_coverage(late_notice=_assessment(), regulatory_due_date=EXTENDED_DUE))
    ExpectedCoverage(**_coverage(late_notice=_assessment(**NOT_APPLIED)))
    # Without an applied extension the notice's regulatory due date is the adjusted due date.
    wrong = _assessment(**{**NOT_APPLIED, "regulatory_due_date": EXTENDED_DUE})
    LateNoticeAssessment(**wrong)  # valid on its own: adjusted_due_date is not on that model
    with pytest.raises(ValidationError, match="adjusted_due_date"):
        ExpectedCoverage(**_coverage(late_notice=wrong))
    for overrides in (
        {"next_expected_form": "20-F"},
        {"deadline_class": "smaller_reporting"},
        {"calendar_coverage": "guessed"},
        {"explanation": "x" * 501},
    ):
        with pytest.raises(ValidationError):
            ExpectedCoverage(**_coverage(**overrides))


def _notice(**overrides: Any) -> LateFilingNoticeRecord:
    values: dict[str, Any] = {
        "filing_id": filing_id_for("0009999901-26-000020"),
        "target_form_family": "10-K",
        "period_of_report": date(2025, 12, 31),
        "period_basis": "header",
        "representation_status": "both_marked",
        "part2_layout": "per_statement",
        "representation_detail": BOTH,
        "parser_version": "nt_part2@3.0.0",
        "reviewed_by": None,
        "review_rationale": None,
    }
    values.update(overrides)
    return LateFilingNoticeRecord(**values)


def test_late_filing_notice_record_mirrors_the_ddl_checks() -> None:
    assert _notice().excerpt is None
    # not_assessed needs nothing yet
    _notice(representation_status="not_assessed", part2_layout=None, parser_version=None)
    # a manual status needs a reviewer and a rationale, not a parser
    _notice(
        representation_status="manual_both_made",
        part2_layout=None,
        parser_version=None,
        reviewed_by="reviewer:r1",
        review_rationale="Both boxes are checked in the scanned original.",
    )
    for overrides in (
        {"parser_version": None},  # ck_nt_parsed
        {"part2_layout": None},
        {"representation_status": "manual_both_made"},  # ck_nt_manual_review: no reviewer
        {
            "representation_status": "manual_not_both_made",
            "reviewed_by": "reviewer:r1",
            "review_rationale": "too short",
        },
        {"target_form_family": "8-K"},
        {"excerpt": "x" * 301},
    ):
        with pytest.raises(ValidationError):
            _notice(**overrides)
    evidence = Part2Evidence(
        parser_version="nt_part2@3.0.0",
        scope_status="found",
        layout="per_statement",
        representation_detail=BOTH,
        joint_status="both_marked",
        unassociated_marker_count=0,
        notes=[],
    )
    assert evidence.joint_status == "both_marked"
    with pytest.raises(ValidationError):
        Part2Evidence(**{**evidence.model_dump(), "parser_version": "nt_part2@2.0.0"})


# --- availability run --------------------------------------------------------------------------


def _result(**overrides: Any) -> AvailabilityResult:
    values: dict[str, Any] = {
        "run_id": U2,
        "issuer_id": issuer_id_for(CIK_A),
        "cik": CIK_A,
        "rules_version": "1.1.0",
        "check_time": NOW,
        "window_start_date": date(2025, 11, 26),
        "window_end_date": date(2026, 11, 25),
        "tenk_count": 1,
        "tenk_amendment_count": 0,
        "tenq_count": 3,
        "tenq_amendment_count": 0,
        "eightk_selected_count": 2,
        "tenk_filing_dates": [date(2026, 2, 5)],
        "tenq_filing_dates": [],
        "eightk_filing_dates": [],
        "latest_tracked": None,
        "latest_periodic": None,
        "expected_coverage": _coverage(),
        "primary_download_status": "ok",
        "download_tests": [
            DownloadTest(
                accession_number=ACCESSION,
                url=DOC_URL,
                outcome="ok",
                http_status=200,
                artifact_id=U1,
                smoke_sections_found=12,
                error_code=None,
            )
        ],
        "companyfacts_status": "ok",
        "core_concept_coverage": [
            ConceptCoverage(
                group="revenue",
                present=True,
                tag="Revenues",
                unit="USD",
                period_start=date(2025, 1, 1),
                period_end=date(2025, 12, 31),
                accession_number=ACCESSION,
                note=None,
            )
        ],
        "xbrl_coverage_ratio": "0.9167",
        "period_consistency_status": "pass",
        "unit_consistency_status": "pass",
        "data_tier": "A",
        "published_tier": "A",
        "failure_reasons": [],
        "run_status": "succeeded",
        "last_success_at": NOW,
        "is_stale": False,
    }
    values.update(overrides)
    return AvailabilityResult(**values)


def test_availability_result_window_is_exactly_365_calendar_dates() -> None:
    result = _result()
    assert (result.window_end_date - result.window_start_date).days == 364
    assert result.period_consistency_status is ConsistencyStatus.passed  # value "pass"
    assert result.xbrl_coverage_ratio == Decimal("0.9167")
    # A window containing 29 February is still 365 dates (conventions §4).
    _result(window_start_date=date(2027, 3, 2), window_end_date=date(2028, 2, 29))
    for start in (date(2025, 11, 25), date(2025, 11, 27)):
        with pytest.raises(ValidationError, match="365 calendar dates"):
            _result(window_start_date=start)


def test_availability_result_row_constraints() -> None:
    with pytest.raises(ValidationError, match="data_tier"):
        _result(data_tier=None)  # ck_tier_on_success
    failed = _result(
        run_status="failed",
        data_tier=None,
        published_tier="C",
        failure_reasons=["SUBMISSIONS_FETCH_FAILED"],
    )
    assert failed.data_tier is None
    assert _result(xbrl_coverage_ratio=None).xbrl_coverage_ratio is None
    for ratio in ("1.01", "-0.1"):
        with pytest.raises(ValidationError):
            _result(xbrl_coverage_ratio=ratio)
    with pytest.raises(ValidationError):
        _result(check_time=datetime(2026, 11, 25, 12, 0))  # naive
    with pytest.raises(ValidationError):
        _result(run_status="running")


def test_availability_scope_and_batch_summary() -> None:
    scope = AvailabilityScope()
    assert scope.issuer_ids is None and scope.check_time is None and scope.download_test is True
    summary = AvailabilityBatchSummary(
        batch_id=U1, check_time=NOW, issuers_total=3, succeeded=2, failed=1,
        by_published_tier={"A": 1, "REVIEW_REQUIRED": 1},
    )  # fmt: skip
    assert summary.by_published_tier[PublishedTier.REVIEW_REQUIRED] == 1
    with pytest.raises(ValidationError):
        AvailabilityBatchSummary(
            batch_id=U1, check_time=NOW, issuers_total=-1, succeeded=0, failed=0
        )
