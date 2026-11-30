"""Availability contracts (F §4.4, F §2.1; G §5; E §3.5).

``AvailabilityScope`` and ``AvailabilityBatchSummary`` are referenced by F §2.1 without a
definition; they carry the minimum fields ``AvailabilityService.refresh_batch`` and the
``availability_run.batch_id`` column imply. ``ConceptCoverage`` is defined in ``facts`` and
re-exported here.

Nothing in this module is a legal determination: ``LateNoticeAssessment`` is CII's evidence
classification of a Form 12b-25, used only for availability due dates (G §5.3.1).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.enums import (
    AvailabilityReason,
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DownloadTestStatus,
    ErrorCode,
    ExpectedCoverageStatus,
    LateNoticeOutcome,
    NoticePresence,
    NtRepresentationStatus,
    Part2Layout,
    PublishedTier,
    ReportFilingOutcome,
    RepresentationEvidenceStatus,
)
from cii.contracts.facts import ConceptCoverage
from cii.contracts.filing import FilingRef
from cii.contracts.ids import CIK, Accession, ArchiveUrl

PeriodBasisOfNotice = Literal["header", "submissions_report_date", "document_text", "unknown"]

WINDOW_SPAN_DAYS = 364  # DDL ck_window_365_dates: [start, end] inclusive = 365 calendar dates
NT_REVIEW_RATIONALE_MIN_CHARS = 20  # DDL ck_nt_manual_review

_EXTENSION_OUTCOMES = (LateNoticeOutcome.extension_pending, LateNoticeOutcome.extension_satisfied)
_EXTENSION_REPORT_OUTCOMES = (
    ReportFilingOutcome.filed_within_extension,
    ReportFilingOutcome.not_filed_extension_open,
)
_MANUAL_REPRESENTATIONS = (
    NtRepresentationStatus.manual_both_made,
    NtRepresentationStatus.manual_not_both_made,
)


class RepresentationCheck(ContractModel):
    """C-06 v3: one per Rule 12b-25(b)(2) representation.

    Offsets are characters in the whitespace-collapsed normalized text (G §5.3.1).
    """

    rep_id: Literal["REP_EFFORT", "REP_FILING_WITHIN"]
    statement: Literal["a", "b"]
    status: RepresentationEvidenceStatus
    layout: Part2Layout
    label_offset: int | None
    marker_offset: int | None
    marker_glyph: str | None
    marker_count: int


class LateNoticeAssessment(ContractModel):
    """G §5.3.1 (v3, C-05); stored inside ``ExpectedCoverage``; evidence classification only."""

    notice_presence: NoticePresence  # dimension 1: same_report | period_unknown
    accession_number: Accession | None
    form: str | None
    filing_date: date | None
    period_of_report: date | None
    period_basis: PeriodBasisOfNotice
    notice_deadline: date  # next business day after adjusted_due_date (Rule 12b-25(b)(1))
    timely: bool | None  # None when the period is unknown
    # dimensions 2-3: joint status of the governing notice(s)
    representation: NtRepresentationStatus | None
    # REP_EFFORT and REP_FILING_WITHIN, evaluated independently (C-06)
    representation_detail: list[RepresentationCheck]
    # class 'established' (both_marked | manual_both_made | group_marked if D-39)
    representation_established: bool
    evidence_completeness: Literal["complete", "incomplete"]  # dimension 4
    evidence_gaps: list[str]
    # dimension 5: Rule 12b-25(b)(2)(iii), independent of the notice
    report_outcome: ReportFilingOutcome
    outcome: LateNoticeOutcome  # dimension 6
    extension_applied: bool
    extended_due_date: date
    regulatory_due_date: date
    operational_anchor_date: date
    availability_reason: AvailabilityReason | None

    @model_validator(mode="after")
    def _extension_rules(self) -> LateNoticeAssessment:
        if self.extension_applied != (self.outcome in _EXTENSION_OUTCOMES):
            raise ValueError(
                "extension_applied holds exactly for the outcomes extension_pending and "
                "extension_satisfied"
            )
        if self.extension_applied:
            if not (
                self.timely is True
                and self.representation_established
                and self.report_outcome in _EXTENSION_REPORT_OUTCOMES
            ):
                raise ValueError(
                    "an applied extension needs a timely notice, established representations and "
                    "a report filed within, or still inside, the extension period"
                )
            if self.regulatory_due_date != self.extended_due_date:
                raise ValueError(
                    "with an applied extension regulatory_due_date is extended_due_date"
                )
        if (
            self.outcome is LateNoticeOutcome.evidence_undetermined
            and self.evidence_completeness != "incomplete"
        ):
            raise ValueError("outcome evidence_undetermined needs incomplete evidence")
        return self


class Part2Evidence(ContractModel):
    """C-06 parser output (``nt_part2@3.0.0``); persisted in ``late_filing_notice``."""

    parser_version: Literal["nt_part2@3.0.0"]
    scope_status: Literal["found", "not_found", "ambiguous"]
    layout: Part2Layout
    representation_detail: list[RepresentationCheck]
    joint_status: NtRepresentationStatus
    unassociated_marker_count: int
    notes: list[str]  # e.g. single_box_requires_review, unassociated_marker_in_scope


class ExpectedCoverage(ContractModel):
    status: ExpectedCoverageStatus
    deadline_class: Literal["large_accelerated", "accelerated", "other", "unknown"]
    last_periodic: FilingRef | None
    next_expected_form: Literal["10-K", "10-Q"] | None
    next_expected_period_end: date | None
    statutory_due_date: date | None  # period end + 60/75/90 or 40/45 calendar days
    adjusted_due_date: date | None  # Rule 0-3 roll-forward
    late_notice: LateNoticeAssessment | None
    # adjusted, or extended only for extension_pending / extension_satisfied
    regulatory_due_date: date | None
    # operational anchor + grace (G §5.3); 'overdue' only after it
    operational_due_date: date | None
    grace_calendar_days: int
    calendar_version: str
    calendar_coverage: Literal["verified", "rules_only"]
    explanation: str = Field(max_length=500)

    @model_validator(mode="after")
    def _regulatory_due_without_extension(self) -> ExpectedCoverage:
        # Second half of the F §4.4 rule "regulatory_due_date == (extended_due_date if
        # extension_applied else adjusted_due_date)": adjusted_due_date lives on this model.
        notice = self.late_notice
        if (
            notice is not None
            and not notice.extension_applied
            and self.adjusted_due_date is not None
            and notice.regulatory_due_date != self.adjusted_due_date
        ):
            raise ValueError(
                "without an applied extension the notice's regulatory_due_date is adjusted_due_date"
            )
        return self


class LateFilingNoticeRecord(ContractModel):
    """Row of ``late_filing_notice`` (per-notice evidence only)."""

    filing_id: UUID
    target_form_family: Literal["10-K", "10-Q"]
    period_of_report: date | None
    period_basis: PeriodBasisOfNotice
    representation_status: NtRepresentationStatus
    part2_layout: Part2Layout | None
    representation_detail: list[RepresentationCheck]
    parser_version: str | None
    excerpt: str | None = Field(None, max_length=300)
    reviewed_by: str | None
    review_rationale: str | None

    @model_validator(mode="after")
    def _row_constraints(self) -> LateFilingNoticeRecord:
        status = self.representation_status
        if status in _MANUAL_REPRESENTATIONS:  # DDL ck_nt_manual_review
            if (
                self.reviewed_by is None
                or self.review_rationale is None
                or len(self.review_rationale) < NT_REVIEW_RATIONALE_MIN_CHARS
            ):
                raise ValueError(
                    "a manual representation status needs reviewed_by and a review_rationale of "
                    "at least 20 characters"
                )
        elif status is not NtRepresentationStatus.not_assessed and (  # DDL ck_nt_parsed
            self.parser_version is None or self.part2_layout is None
        ):
            raise ValueError("a parsed representation status needs parser_version and part2_layout")
        return self


class DownloadTest(ContractModel):
    accession_number: Accession
    url: ArchiveUrl
    outcome: DownloadTestStatus
    http_status: int | None
    artifact_id: UUID | None
    smoke_sections_found: int | None
    error_code: ErrorCode | None


class AvailabilityResult(ContractModel):
    """Row of ``availability_run`` (E §3.5)."""

    run_id: UUID
    issuer_id: UUID
    cik: CIK
    rules_version: str
    check_time: AwareDatetime
    window_start_date: date
    window_end_date: date
    tenk_count: int
    tenk_amendment_count: int
    tenq_count: int
    tenq_amendment_count: int
    eightk_selected_count: int
    tenk_filing_dates: list[date]
    tenq_filing_dates: list[date]
    eightk_filing_dates: list[date]
    latest_tracked: FilingRef | None
    latest_periodic: FilingRef | None
    expected_coverage: ExpectedCoverage
    primary_download_status: DownloadTestStatus
    download_tests: list[DownloadTest]
    companyfacts_status: CompanyFactsStatus
    core_concept_coverage: list[ConceptCoverage]
    xbrl_coverage_ratio: Decimal | None = Field(ge=0, le=1)
    period_consistency_status: ConsistencyStatus
    unit_consistency_status: ConsistencyStatus
    data_tier: DataTier | None
    published_tier: PublishedTier
    failure_reasons: list[AvailabilityReason]
    run_status: Literal["succeeded", "failed"]
    last_success_at: AwareDatetime | None
    is_stale: bool

    @model_validator(mode="after")
    def _row_constraints(self) -> AvailabilityResult:
        if (self.window_end_date - self.window_start_date).days != WINDOW_SPAN_DAYS:
            raise ValueError("the availability window is exactly 365 calendar dates")
        if self.run_status == "succeeded" and self.data_tier is None:  # DDL ck_tier_on_success
            raise ValueError("a succeeded run has a data_tier")
        return self


class AvailabilityScope(ContractModel):
    """What ``AvailabilityService.refresh_batch`` evaluates (not defined in F).

    The parameters of ``AvailabilityService.evaluate``, for a set of issuers.
    """

    issuer_ids: list[UUID] | None = None  # None = every research-eligible issuer
    check_time: AwareDatetime | None = None  # None = now
    download_test: bool = True


class AvailabilityBatchSummary(ContractModel):
    """Result of one batch; its runs share ``availability_run.batch_id`` (not defined in F)."""

    batch_id: UUID
    check_time: AwareDatetime
    issuers_total: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    by_published_tier: dict[PublishedTier, int] = Field(default_factory=dict)


__all__ = [
    "NT_REVIEW_RATIONALE_MIN_CHARS",
    "WINDOW_SPAN_DAYS",
    "AvailabilityBatchSummary",
    "AvailabilityResult",
    "AvailabilityScope",
    "ConceptCoverage",
    "DownloadTest",
    "ExpectedCoverage",
    "LateFilingNoticeRecord",
    "LateNoticeAssessment",
    "Part2Evidence",
    "PeriodBasisOfNotice",
    "RepresentationCheck",
]
