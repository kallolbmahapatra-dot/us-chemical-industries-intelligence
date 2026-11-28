"""Availability evaluation (G §5; ADR-0015; ``config/availability_rules.v1.1.yaml``).

Guarantees:

* window: ``window_end_date`` = calendar date of ``check_time`` in America/New_York,
  ``window_start_date = window_end_date - 364``; both bounds inclusive (365 dates, also across
  29 February; ``ck_window_365_dates``);
* counts (G §5.2) use exactly the form lists of the rules file and the selected 8-K items;
* expected coverage follows G §5.3 with the EDGAR business calendar (Rule 0-3 roll-forward) and the
  operational grace;
* Rule 12b-25 notices: the Part II parser and the NT review are NOT implemented in this phase, so
  every notice's representation status is ``not_assessed``. The G §5.3.1 classification is applied
  to that evidence, which can never establish the representations: a notice therefore never
  extends a deadline (outcomes ``period_unknown`` / ``not_needed_filed_on_time`` / ``notice_late``
  / ``evidence_undetermined`` and reason ``NT_EXTENSION_NOT_APPLIED``);
* download test (G §5.4) through ``IngestionPipeline.fetch_and_smoke_test`` for the latest 10-K
  and 10-Q in the window (``download_test=False`` records ``not_tested``);
* Company Facts coverage and consistency (G §5.5) through ``FactService``; when the composition
  root passes a ``fact_projection``, the registered snapshot is also projected into
  ``financial_fact`` (``FactService.load_companyfacts``): the availability refresh covers the
  ``companyfacts_refresh`` job, which has no handler in this phase (open issue E-12). A failed
  load is logged and changes neither the result nor the tier;
* tiers exactly as G §5.6; every failing condition appends its ``AvailabilityReason``;
* every evaluation is stored as one ``availability_run``; staleness after 48 hours (G §5.8).

``assess_late_notice``, ``export_nt_review_queue`` and ``import_nt_reviews`` raise
``NotImplementedInPhaseError`` (non-retryable). Nothing here is a legal determination.
"""

from __future__ import annotations

import calendar
import logging
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from cii.catalogue.business_calendar import BusinessCalendar
from cii.catalogue.models import (
    IssuerRecord,
    NotImplementedInPhaseError,
    StoredAvailabilityRun,
)
from cii.catalogue.repo import CatalogueRepository
from cii.catalogue.rules import AvailabilityRules
from cii.contracts.availability import (
    AvailabilityBatchSummary,
    AvailabilityResult,
    AvailabilityScope,
    DownloadTest,
    ExpectedCoverage,
    LateFilingNoticeRecord,
    LateNoticeAssessment,
)
from cii.contracts.enums import (
    ArtifactType,
    AvailabilityReason,
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DownloadTestStatus,
    ErrorCode,
    ExchangeListingStatus,
    ExpectedCoverageStatus,
    IndustryClassification,
    LateNoticeOutcome,
    NoticePresence,
    NtRepresentationStatus,
    PeriodBasis,
    PublishedTier,
    RelationshipStatus,
    RelationshipType,
    ReportFilingOutcome,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.facts import ConceptCoverage, ConceptGroups, ConceptProjection, FiscalPeriodRef
from cii.contracts.filing import Filing, FilingQuery, FilingRef
from cii.contracts.issuer import IssuerRef, ReviewImportSummary
from cii.contracts.sec_payloads import CompanyFactsDoc, SecJson
from cii.ingestion.api import IngestionPipeline
from cii.platform.clock import Clock, SystemClock
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.sec.api import SecClient
from cii.xbrl.api import FactService

_log = logging.getLogger(__name__)
_RATIO_QUANTUM = Decimal("0.0001")  # numeric(5,4)
_IDENTITY_REVIEW_TYPES = (RelationshipType.duplicate_of, RelationshipType.merged_into)
_PERIODIC_FOR_DELIST = frozenset({"10-K", "10-KT", "10-K405", "10-Q", "10-QT", "20-F", "40-F"})


# --- dates ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class DueDates:
    statutory_due: date
    adjusted_due: date
    notice_deadline: date
    extended_due: date


def availability_window(check_time: datetime, rules: AvailabilityRules) -> tuple[date, date]:
    """G §5.1: ``[end - 364, end]`` with ``end`` = date of ``check_time`` in America/New_York."""
    if check_time.tzinfo is None or check_time.utcoffset() is None:
        raise ValueError("check_time must be timezone-aware")
    end = check_time.astimezone(ZoneInfo(rules.timezone)).date()
    return end - timedelta(days=rules.window_start_offset_days), end


def due_dates(
    form: str,
    period_end: date,
    deadline_class: str,
    rules: AvailabilityRules,
    cal: BusinessCalendar,
) -> DueDates:
    """G §5.3 due-date arithmetic (Rule 0-3, Rule 12b-25(b)(1), C&DI 135.03/135.04)."""
    statutory = period_end + timedelta(days=rules.deadlines_days[form][deadline_class])
    adjusted = cal.on_or_next_business_day(statutory)
    notice = cal.next_business_day(adjusted)
    extended = cal.on_or_next_business_day(adjusted + timedelta(days=rules.nt_extension_days[form]))
    return DueDates(statutory, adjusted, notice, extended)


def deadline_class(category: str | None, rules: AvailabilityRules) -> str:
    """``filer_category_mapping``: case-insensitive ``contains``, first match wins."""
    text = (category or "").lower()
    default = "unknown"
    for contains, cls in rules.filer_category_mapping:
        if contains is None:
            default = cls
            continue
        if text and contains in text:
            return cls
    return default


def add_months(d: date, months: int) -> date:
    """Calendar month arithmetic; a month-end date stays a month-end date."""
    month_index = d.month - 1 + months
    year, month = d.year + month_index // 12, month_index % 12 + 1
    last = calendar.monthrange(year, month)[1]
    if d.day == calendar.monthrange(d.year, d.month)[1]:
        return date(year, month, last)
    return date(year, month, min(d.day, last))


def _fye_in(year: int, fye_mmdd: str) -> date:
    month, day = int(fye_mmdd[:2]), int(fye_mmdd[2:])
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def fiscal_quarter_of(report_date: date, fye_mmdd: str, tolerance_days: int) -> int:
    """Fiscal quarter (1..3) of a 10-Q period end; tolerant of 52/53-week calendars."""
    limit = report_date + timedelta(days=tolerance_days)
    previous = max(
        _fye_in(year, fye_mmdd)
        for year in (report_date.year - 2, report_date.year - 1, report_date.year)
        if _fye_in(year, fye_mmdd) <= limit
    )
    quarter = round((report_date - previous).days / 91.3125)
    return min(max(quarter, 1), 3)


def next_fiscal_year_end(report_date: date, fye_mmdd: str) -> date:
    for year in (report_date.year, report_date.year + 1):
        candidate = _fye_in(year, fye_mmdd)
        if candidate > report_date:
            return candidate
    return _fye_in(report_date.year + 2, fye_mmdd)  # pragma: no cover - unreachable


# --- counts --------------------------------------------------------------------------------


@dataclass(frozen=True)
class WindowCounts:
    tenk: list[Filing]
    tenk_amendments: list[Filing]
    tenq: list[Filing]
    tenq_amendments: list[Filing]
    eightk_selected: list[Filing]

    @property
    def tracked(self) -> list[Filing]:
        return [
            *self.tenk,
            *self.tenk_amendments,
            *self.tenq,
            *self.tenq_amendments,
            *self.eightk_selected,
        ]


def window_counts(
    filings: Iterable[Filing], start: date, end: date, rules: AvailabilityRules
) -> WindowCounts:
    inside = [f for f in filings if start <= f.filing_date <= end]

    def pick(forms: frozenset[str]) -> list[Filing]:
        return sorted((f for f in inside if f.form in forms), key=_filing_order)

    eightk = sorted(
        (f for f in inside if f.form in rules.current_forms and set(f.items) & rules.eight_k_items),
        key=_filing_order,
    )
    return WindowCounts(
        tenk=pick(rules.annual_originals),
        tenk_amendments=pick(rules.annual_amendments),
        tenq=pick(rules.quarterly_originals),
        tenq_amendments=pick(rules.quarterly_amendments),
        eightk_selected=eightk,
    )


def _filing_order(f: Filing) -> tuple[date, str]:
    return (f.filing_date, f.accession_number)


def _latest(filings: Iterable[Filing]) -> Filing | None:
    items = list(filings)
    return max(items, key=_filing_order) if items else None


def filing_ref(
    filing: Filing, issuer_id: UUID, names: Callable[[UUID], IssuerRef | None]
) -> FilingRef:
    joint = [
        ref
        for link in filing.linked_issuers
        if link.issuer_id != issuer_id and (ref := names(link.issuer_id)) is not None
    ]
    return FilingRef(
        filing_id=filing.filing_id,
        accession_number=filing.accession_number,
        form=filing.form,
        filing_date=filing.filing_date,
        report_date=filing.report_date,
        archive_cik=filing.archive_cik,
        sec_primary_document_url=filing.sec_primary_document_url,
        sec_filing_index_url=filing.sec_filing_index_url,
        joint_filers=joint,
    )


# --- late notices (G §5.3.1 classification over not-assessed evidence) ----------------------


@dataclass(frozen=True)
class NoticeInput:
    accession: str
    form: str
    filing_date: date
    period_of_report: date | None
    representation_status: NtRepresentationStatus = NtRepresentationStatus.not_assessed


def classify_report(
    report_filed: date | None, dd: DueDates, check_date: date
) -> ReportFilingOutcome:
    if report_filed is not None:
        if report_filed <= dd.adjusted_due:
            return ReportFilingOutcome.filed_by_adjusted_due
        if report_filed <= dd.extended_due:
            return ReportFilingOutcome.filed_within_extension
        return ReportFilingOutcome.filed_after_extension
    if check_date <= dd.extended_due:
        return ReportFilingOutcome.not_filed_extension_open
    return ReportFilingOutcome.not_filed_extension_expired


def assess_notices(
    notices: Sequence[NoticeInput],
    next_form: str,
    next_end: date,
    dd: DueDates,
    check_date: date,
    report_filed: date | None,
    rules: AvailabilityRules,
) -> LateNoticeAssessment | None:
    """G §5.3.1 ``assess_late_notice`` (reference model ``cii_ref/rule_12b25.py``)."""
    tol = rules.nt_period_tolerance_days
    family = [n for n in notices if rules.nt_target_form_family.get(n.form) == next_form]
    same = [
        n
        for n in family
        if n.period_of_report is not None and abs((n.period_of_report - next_end).days) <= tol
    ]
    unknown = [
        n
        for n in family
        if n.period_of_report is None and next_end < n.filing_date <= dd.notice_deadline
    ]
    report = classify_report(report_filed, dd, check_date)
    if not same and not unknown:
        return None

    def build(
        outcome: LateNoticeOutcome,
        notice: NoticeInput,
        *,
        presence: NoticePresence,
        timely: bool | None,
        established: bool,
        complete: bool,
        gaps: Sequence[str] = (),
    ) -> LateNoticeAssessment:
        extension = outcome in (
            LateNoticeOutcome.extension_pending,
            LateNoticeOutcome.extension_satisfied,
        )
        relied = extension or outcome is LateNoticeOutcome.extension_not_satisfied
        reason = rules.nt_availability_reason.get(outcome.value)
        return LateNoticeAssessment(
            notice_presence=presence,
            accession_number=notice.accession,
            form=notice.form,
            filing_date=notice.filing_date,
            period_of_report=notice.period_of_report,
            period_basis="submissions_report_date" if notice.period_of_report else "unknown",
            notice_deadline=dd.notice_deadline,
            timely=timely,
            representation=notice.representation_status,
            representation_detail=[],
            representation_established=established,
            evidence_completeness="complete" if complete else "incomplete",
            evidence_gaps=list(gaps),
            report_outcome=report,
            outcome=outcome,
            extension_applied=extension,
            extended_due_date=dd.extended_due,
            regulatory_due_date=dd.extended_due if extension else dd.adjusted_due,
            operational_anchor_date=dd.extended_due if relied else dd.adjusted_due,
            availability_reason=AvailabilityReason(reason) if reason else None,
        )

    def order(n: NoticeInput) -> tuple[date, str]:
        return (n.filing_date, n.accession)

    if not same:
        return build(
            LateNoticeOutcome.period_unknown,
            min(unknown, key=order),
            presence=NoticePresence.period_unknown,
            timely=None,
            established=False,
            complete=False,
            gaps=["period_of_report_unknown"],
        )
    timely = sorted((n for n in same if next_end < n.filing_date <= dd.notice_deadline), key=order)
    first = timely[0] if timely else min(same, key=order)
    presence = NoticePresence.same_report
    if report is ReportFilingOutcome.filed_by_adjusted_due:
        return build(
            LateNoticeOutcome.not_needed_filed_on_time,
            first,
            presence=presence,
            timely=bool(timely),
            established=False,
            complete=True,
        )
    if not timely:
        return build(
            LateNoticeOutcome.notice_late,
            first,
            presence=presence,
            timely=False,
            established=False,
            complete=True,
        )
    classes = {_representation_class(n.representation_status, rules) for n in timely}
    gaps: list[str] = []
    statuses = {n.representation_status for n in timely}
    if unknown:
        gaps.append("notice_with_unknown_period_in_notice_window")
    if NtRepresentationStatus.group_marked in statuses and not rules.single_box_auto_accept:
        gaps.append("single_box_requires_review")
    if NtRepresentationStatus.not_assessed in statuses:
        gaps.append("representation_not_assessed")
    if NtRepresentationStatus.undetermined in statuses:
        gaps.append("part2_evidence_undetermined")
    if len(classes) > 1 or classes == {"contradictory"}:
        return build(
            LateNoticeOutcome.evidence_contradictory,
            first,
            presence=presence,
            timely=True,
            established=False,
            complete=False,
            gaps=[*gaps, "conflicting_representation_evidence"],
        )
    cls = classes.pop()
    if cls == "undetermined" or gaps:
        return build(
            LateNoticeOutcome.evidence_undetermined,
            first,
            presence=presence,
            timely=True,
            established=False,
            complete=False,
            gaps=gaps or ["part2_evidence_undetermined"],
        )
    if cls == "not_made":
        outcome = LateNoticeOutcome.representations_not_made
    elif cls == "partial":
        outcome = LateNoticeOutcome.representations_partial
    else:
        # Unreachable in this phase: no notice is ever assessed, so no class is 'established'.
        # Refuse rather than apply an extension from unvalidated evidence (F §1).
        outcome = LateNoticeOutcome.evidence_undetermined
        return build(
            outcome,
            first,
            presence=presence,
            timely=True,
            established=False,
            complete=False,
            gaps=["part2_evidence_undetermined"],
        )
    return build(outcome, first, presence=presence, timely=True, established=False, complete=True)


def _representation_class(status: NtRepresentationStatus, rules: AvailabilityRules) -> str:
    if status is NtRepresentationStatus.group_marked and rules.single_box_auto_accept:
        return "established"
    for name, members in rules.representation_classes.items():
        if status.value in members:
            return name
    return "undetermined"


# --- expected coverage ---------------------------------------------------------------------


@dataclass(frozen=True)
class CoverageOutcome:
    coverage: ExpectedCoverage
    reasons: tuple[AvailabilityReason, ...]


def expected_coverage(
    filings: Sequence[Filing],
    *,
    fye_mmdd: str | None,
    category: str | None,
    check_date: date,
    rules: AvailabilityRules,
    cal: BusinessCalendar,
    last_ref: Callable[[Filing], FilingRef],
) -> CoverageOutcome:
    """G §5.3 ``expected_coverage`` without any Rule 12b-25 extension (see module docstring)."""
    periodic_forms = rules.annual_originals | rules.quarterly_originals
    periodic = [f for f in filings if f.form in periodic_forms and f.report_date is not None]
    dclass = deadline_class(category, rules)
    grace = rules.operational_grace_calendar_days

    def empty(status: ExpectedCoverageStatus, explanation: str) -> ExpectedCoverage:
        return ExpectedCoverage(
            status=status,
            deadline_class=dclass,
            last_periodic=None,
            next_expected_form=None,
            next_expected_period_end=None,
            statutory_due_date=None,
            adjusted_due_date=None,
            late_notice=None,
            regulatory_due_date=None,
            operational_due_date=None,
            grace_calendar_days=grace,
            calendar_version=cal.version,
            calendar_coverage="verified",
            explanation=explanation,
        )

    if not periodic:
        if any(f.form in rules.unsupported_periodic for f in filings):
            return CoverageOutcome(
                empty(
                    ExpectedCoverageStatus.unsupported_form_family,
                    "Annual reports are filed on Form 20-F/40-F, which CII does not support yet.",
                ),
                (AvailabilityReason.UNSUPPORTED_FORM_FAMILY,),
            )
        return CoverageOutcome(
            empty(ExpectedCoverageStatus.not_periodic_filer, "No 10-K or 10-Q filing is known."),
            (),
        )

    def family(f: Filing) -> str:
        return "10-K" if f.form in rules.annual_originals else "10-Q"

    last = max(periodic, key=lambda f: (f.report_date, f.filing_date, f.accession_number))
    assert last.report_date is not None
    annual = [f for f in periodic if family(f) == "10-K"]
    fye = fye_mmdd
    notes: list[str] = []
    if fye is None and annual:
        latest_annual = max(annual, key=lambda f: (f.report_date, f.filing_date))
        assert latest_annual.report_date is not None
        fye = latest_annual.report_date.strftime("%m%d")
    tol = rules.period_matching_tolerance_days
    if family(last) == "10-K":
        next_form, next_end = "10-Q", add_months(last.report_date, 3)
    elif fye is None:
        next_form, next_end = "10-Q", add_months(last.report_date, 3)
        notes.append("fiscal year end unknown; the next report is assumed to be a 10-Q")
    else:
        quarter = fiscal_quarter_of(last.report_date, fye, tol)
        next_form = "10-K" if quarter == 3 else "10-Q"
        next_end = (
            next_fiscal_year_end(last.report_date, fye)
            if quarter == 3
            else add_months(last.report_date, 3)
        )
    if dclass == "unknown":
        notes.append("filer category unknown; the longest deadlines are used")

    dd = due_dates(next_form, next_end, dclass, rules, cal)
    matching = [
        f
        for f in periodic
        if family(f) == next_form
        and f.report_date is not None
        and abs((f.report_date - next_end).days) <= tol
    ]
    report_filed = min((f.filing_date for f in matching), default=None)
    notices = [
        NoticeInput(
            accession=f.accession_number,
            form=f.form,
            filing_date=f.filing_date,
            period_of_report=f.report_date,
        )
        for f in filings
        if f.form in rules.late_notice_forms
    ]
    nt = assess_notices(notices, next_form, next_end, dd, check_date, report_filed, rules)
    regulatory_due = nt.regulatory_due_date if nt else dd.adjusted_due
    anchor = nt.operational_anchor_date if nt else dd.adjusted_due
    operational_due = anchor + timedelta(days=grace)
    filed = report_filed is not None
    status = (
        ExpectedCoverageStatus.overdue
        if check_date > operational_due and not filed
        else ExpectedCoverageStatus.current
    )
    if status is ExpectedCoverageStatus.current and len(periodic) < 2:
        status = ExpectedCoverageStatus.insufficient_history
    reasons: list[AvailabilityReason] = []
    if status is ExpectedCoverageStatus.overdue:
        reasons.append(
            AvailabilityReason.ANNUAL_OVERDUE
            if next_form == "10-K"
            else AvailabilityReason.QUARTERLY_OVERDUE
        )
    if nt is not None and nt.availability_reason is not None:
        reasons.append(nt.availability_reason)
    explanation = (
        f"Next expected {next_form} for the period ending {next_end.isoformat()}; regulatory due "
        f"{regulatory_due.isoformat()}, overdue after {operational_due.isoformat()}"
        + (f"; late notice: {nt.outcome.value}" if nt else "")
        + ("; " + "; ".join(notes) if notes else "")
        + "."
    )
    coverage = ExpectedCoverage(
        status=status,
        deadline_class=dclass,
        last_periodic=last_ref(last),
        next_expected_form=next_form,
        next_expected_period_end=next_end,
        statutory_due_date=dd.statutory_due,
        adjusted_due_date=dd.adjusted_due,
        late_notice=nt,
        regulatory_due_date=regulatory_due,
        operational_due_date=operational_due,
        grace_calendar_days=grace,
        calendar_version=cal.version,
        calendar_coverage=cal.coverage(
            dd.statutory_due, dd.adjusted_due, dd.notice_deadline, dd.extended_due
        ),
        explanation=explanation[:500],
    )
    return CoverageOutcome(coverage, tuple(reasons))


# --- tiers ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class TierInputs:
    reporting_status: SecReportingStatus
    coverage_status: ExpectedCoverageStatus
    primary_download: DownloadTestStatus
    any_download_ok: bool
    companyfacts: CompanyFactsStatus
    required_present: bool
    period: ConsistencyStatus
    unit: ConsistencyStatus
    classification: IndustryClassification
    identity_review: bool


def data_tier(t: TierInputs) -> DataTier:
    """G §5.6: A (all conditions), B (active and one periodic download smoke-tested), else C."""
    active = t.reporting_status is SecReportingStatus.active
    if (
        active
        and t.coverage_status is ExpectedCoverageStatus.current
        and t.primary_download is DownloadTestStatus.ok
        and t.companyfacts is CompanyFactsStatus.ok
        and t.required_present
        and t.period is ConsistencyStatus.passed
        and t.unit is ConsistencyStatus.passed
    ):
        return DataTier.A
    if active and t.any_download_ok:
        return DataTier.B
    return DataTier.C


def published_tier(t: TierInputs, tier: DataTier | None) -> PublishedTier:
    if t.classification is IndustryClassification.review_required or t.identity_review:
        return PublishedTier.REVIEW_REQUIRED
    return PublishedTier(tier.value) if tier is not None else PublishedTier.C


# --- service -------------------------------------------------------------------------------


def _dedupe(reasons: Iterable[AvailabilityReason]) -> list[AvailabilityReason]:
    out: list[AvailabilityReason] = []
    for reason in reasons:
        if reason not in out:
            out.append(reason)
    return out


class RuleBasedAvailabilityService:
    """``AvailabilityService`` (F §2.1)."""

    def __init__(
        self,
        *,
        repo: CatalogueRepository,
        rules: AvailabilityRules,
        filings: FilingRegistry,
        sec: SecClient,
        facts: FactService,
        artifacts: ArtifactRegistry | None = None,
        ingestion: IngestionPipeline | None = None,
        calendar: BusinessCalendar | None = None,
        clock: Clock | None = None,
        id_factory: Callable[[], UUID] = uuid4,
        fact_projection: ConceptProjection | None = None,
    ) -> None:
        self._repo = repo
        self._rules = rules
        self._projection = fact_projection
        self._filings = filings
        self._sec = sec
        self._facts = facts
        self._artifacts = artifacts
        self._ingestion = ingestion
        self._cal = calendar or BusinessCalendar.load(rules.business_calendar_path)
        self._clock = clock or SystemClock()
        self._new_id = id_factory

    # --- public interface -----------------------------------------------------------------

    def evaluate(
        self,
        issuer_id: UUID,
        *,
        check_time: datetime | None = None,
        download_test: bool = True,
    ) -> AvailabilityResult:
        return self._evaluate(issuer_id, check_time, download_test, batch_id=None)

    def refresh_batch(self, scope: AvailabilityScope) -> AvailabilityBatchSummary:
        batch_id = self._new_id()
        check_time = scope.check_time or self._clock.now()
        if scope.issuer_ids is not None:
            issuer_ids = list(dict.fromkeys(scope.issuer_ids))
        else:
            issuer_ids = [
                i.issuer_id
                for i in self._repo.list_issuers()
                if i.classification
                in (IndustryClassification.core, IndustryClassification.adjacent)
                and i.sec_reporting_status is SecReportingStatus.active
            ]
        succeeded = failed = 0
        tiers: Counter[PublishedTier] = Counter()
        for issuer_id in issuer_ids:
            result: AvailabilityResult | None = None
            try:
                result = self._evaluate(issuer_id, check_time, scope.download_test, batch_id)
            except CIIError:
                result = None
            if result is None or result.run_status == "failed":
                failed += 1
            else:
                succeeded += 1
            if result is not None:
                tiers[result.published_tier] += 1
        return AvailabilityBatchSummary(
            batch_id=batch_id,
            check_time=check_time,
            issuers_total=len(issuer_ids),
            succeeded=succeeded,
            failed=failed,
            by_published_tier=dict(tiers),
        )

    def latest(self, issuer_id: UUID) -> AvailabilityResult | None:
        stored = self._repo.latest_availability(issuer_id)
        if stored is None:
            return None
        success = self._repo.latest_successful_availability(issuer_id)
        last_success = success.result.check_time if success else None
        return stored.result.model_copy(
            update={"last_success_at": last_success, "is_stale": self._is_stale(last_success)}
        )

    def assess_late_notice(self, nt_filing_id: UUID) -> LateFilingNoticeRecord:
        raise NotImplementedInPhaseError("assess_late_notice")

    def export_nt_review_queue(self, out_path: Path) -> int:
        raise NotImplementedInPhaseError("export_nt_review_queue")

    def import_nt_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary:
        raise NotImplementedInPhaseError("import_nt_reviews")

    # --- evaluation -----------------------------------------------------------------------

    def _is_stale(self, last_success: datetime | None) -> bool:
        if last_success is None:
            return True
        return self._clock.now() - last_success > timedelta(hours=self._rules.stale_after_hours)

    def _issuer_ref(self, issuer_id: UUID) -> IssuerRef | None:
        rec = self._repo.get_issuer(issuer_id)
        return (
            IssuerRef(issuer_id=rec.issuer_id, cik=rec.cik, name=rec.current_name) if rec else None
        )

    def _evaluate(
        self,
        issuer_id: UUID,
        check_time: datetime | None,
        download_test: bool,
        batch_id: UUID | None,
    ) -> AvailabilityResult:
        issuer = self._repo.get_issuer(issuer_id)
        if issuer is None:
            raise ToolInputError(
                ErrorCode.INPUT_INVALID_ISSUER,
                retryable=False,
                user_message="The issuer is not in the catalogue.",
                details={"issuer_id": str(issuer_id)},
            )
        when = check_time or self._clock.now()
        if when.tzinfo is None or when.utcoffset() is None:
            raise ToolInputError(
                ErrorCode.TOOL_INPUT_INVALID,
                retryable=False,
                user_message="The check time must include a time zone.",
            )
        start, end = availability_window(when, self._rules)
        filings = self._filings.list_filings(FilingQuery(issuer_ids=[issuer_id]))
        counts = window_counts(filings, start, end, self._rules)

        def ref(filing: Filing) -> FilingRef:
            return filing_ref(filing, issuer_id, self._issuer_ref)

        reasons: list[AvailabilityReason] = []
        submissions_ok = issuer.latest_submissions_artifact_id is not None
        if not submissions_ok:
            reasons.append(AvailabilityReason.SUBMISSIONS_FETCH_FAILED)
        if issuer.sec_reporting_status is SecReportingStatus.inactive:
            reasons.append(AvailabilityReason.REPORTING_INACTIVE)
        elif issuer.sec_reporting_status is SecReportingStatus.deregistered:
            reasons.append(AvailabilityReason.DEREGISTERED)
        if not counts.tenk and not counts.tenq:
            reasons.append(AvailabilityReason.NO_PERIODIC_IN_WINDOW)

        coverage = expected_coverage(
            filings,
            fye_mmdd=issuer.fiscal_year_end_mmdd,
            category=issuer.filer_category,
            check_date=end,
            rules=self._rules,
            cal=self._cal,
            last_ref=ref,
        )
        reasons.extend(coverage.reasons)

        tests, primary_status, download_reasons = self._download_tests(counts, download_test)
        reasons.extend(download_reasons)

        cf = self._companyfacts(issuer, filings)
        reasons.extend(cf.reasons)

        identity_review = self._identity_review(issuer, filings)
        if issuer.classification is IndustryClassification.review_required:
            reasons.append(AvailabilityReason.CLASSIFICATION_REVIEW)
        if identity_review:
            reasons.append(AvailabilityReason.IDENTITY_REVIEW)

        tier_inputs = TierInputs(
            reporting_status=issuer.sec_reporting_status,
            coverage_status=coverage.coverage.status,
            primary_download=primary_status,
            any_download_ok=any(t.outcome is DownloadTestStatus.ok for t in tests),
            companyfacts=cf.status,
            required_present=cf.required_present,
            period=cf.period,
            unit=cf.unit,
            classification=issuer.classification,
            identity_review=identity_review,
        )
        run_status = "succeeded" if submissions_ok else "failed"
        tier = data_tier(tier_inputs) if run_status == "succeeded" else None
        previous = self._repo.latest_successful_availability(issuer_id)
        last_success = (
            when
            if run_status == "succeeded"
            else (previous.result.check_time if previous else None)
        )
        latest_tracked = _latest(counts.tracked)
        latest_periodic = _latest(
            f
            for f in filings
            if f.form in self._rules.annual_originals | self._rules.quarterly_originals
        )
        result = AvailabilityResult(
            run_id=self._new_id(),
            issuer_id=issuer_id,
            cik=issuer.cik,
            rules_version=self._rules.version,
            check_time=when,
            window_start_date=start,
            window_end_date=end,
            tenk_count=len(counts.tenk),
            tenk_amendment_count=len(counts.tenk_amendments),
            tenq_count=len(counts.tenq),
            tenq_amendment_count=len(counts.tenq_amendments),
            eightk_selected_count=len(counts.eightk_selected),
            tenk_filing_dates=[f.filing_date for f in counts.tenk],
            tenq_filing_dates=[f.filing_date for f in counts.tenq],
            eightk_filing_dates=[f.filing_date for f in counts.eightk_selected],
            latest_tracked=ref(latest_tracked) if latest_tracked else None,
            latest_periodic=ref(latest_periodic) if latest_periodic else None,
            expected_coverage=coverage.coverage,
            primary_download_status=primary_status,
            download_tests=tests,
            companyfacts_status=cf.status,
            core_concept_coverage=cf.coverage,
            xbrl_coverage_ratio=cf.ratio,
            period_consistency_status=cf.period,
            unit_consistency_status=cf.unit,
            data_tier=tier,
            published_tier=published_tier(tier_inputs, tier),
            failure_reasons=_dedupe(reasons),
            run_status=run_status,
            last_success_at=last_success,
            is_stale=self._is_stale(last_success),
        )
        self._repo.save_availability(
            StoredAvailabilityRun(
                result=result,
                batch_id=batch_id,
                submissions_artifact_id=issuer.latest_submissions_artifact_id,
                companyfacts_artifact_id=cf.artifact_id,
            )
        )
        return result

    def _download_tests(
        self, counts: WindowCounts, enabled: bool
    ) -> tuple[list[DownloadTest], DownloadTestStatus, list[AvailabilityReason]]:
        targets = [f for f in (_latest(counts.tenk), _latest(counts.tenq)) if f is not None]
        if not enabled or self._ingestion is None or not targets:
            return [], DownloadTestStatus.not_tested, []
        tests: list[DownloadTest] = []
        reasons: list[AvailabilityReason] = []
        ok = 0
        for filing in targets:
            test: DownloadTest | None = None
            error: CIIError | None = None
            try:
                test = self._ingestion.fetch_and_smoke_test(filing.filing_id)
            except CIIError as exc:
                error = exc
            if test is None:
                url = filing.sec_primary_document_url or filing.sec_filing_index_url
                code = error.code if error is not None else None
                if url is not None:
                    test = DownloadTest(
                        accession_number=filing.accession_number,
                        url=url,
                        outcome=DownloadTestStatus.failed,
                        http_status=None,
                        artifact_id=None,
                        smoke_sections_found=None,
                        error_code=code,
                    )
                parse_failure = code is not None and code.value.startswith("PARSE_")
                reasons.append(
                    AvailabilityReason.PARSE_SMOKE_FAILED
                    if parse_failure
                    else AvailabilityReason.PRIMARY_DOWNLOAD_FAILED
                )
                if test is not None:
                    tests.append(test)
                continue
            tests.append(test)
            if test.outcome is DownloadTestStatus.ok:
                ok += 1
            elif test.outcome is DownloadTestStatus.partial or (
                test.error_code is not None and test.error_code.value.startswith("PARSE_")
            ):
                reasons.append(AvailabilityReason.PARSE_SMOKE_FAILED)
            else:
                reasons.append(AvailabilityReason.PRIMARY_DOWNLOAD_FAILED)
        if ok == len(targets):
            status = DownloadTestStatus.ok
        elif ok:
            status = DownloadTestStatus.partial
        else:
            status = DownloadTestStatus.failed
        return tests, status, reasons

    def _companyfacts(self, issuer: IssuerRecord, filings: Sequence[Filing]) -> _FactsOutcome:
        doc: SecJson[CompanyFactsDoc] | None = None
        error: CIIError | None = None
        try:
            doc = self._sec.get_companyfacts(issuer.cik)
        except CIIError as exc:
            error = exc
        if doc is None:
            not_found = error is not None and error.code is ErrorCode.SEC_HTTP_404
            return _FactsOutcome(
                status=CompanyFactsStatus.not_found if not_found else CompanyFactsStatus.error,
                coverage=[],
                ratio=None,
                period=ConsistencyStatus.not_tested,
                unit=ConsistencyStatus.not_tested,
                required_present=False,
                reasons=(
                    AvailabilityReason.COMPANYFACTS_NOT_FOUND
                    if not_found
                    else AvailabilityReason.COMPANYFACTS_ERROR,
                ),
                artifact_id=None,
            )
        artifact_id = doc.snapshot_artifact_id or self._register_companyfacts(doc, issuer)
        self._load_companyfacts(doc, issuer, artifact_id)
        groups = self._facts.concept_groups()
        names = [*self._rules.required_groups, *self._rules.optional_groups]
        selected = ConceptGroups(
            version=groups.version,
            status=groups.status,
            default_taxonomy=groups.default_taxonomy,
            dimensionless_only=groups.dimensionless_only,
            groups={n: groups.groups[n] for n in names if n in groups.groups},
            cover_facts=[],
        )
        annual = [
            f
            for f in filings
            if f.form in self._rules.annual_originals and f.report_date is not None
        ]
        anchor = max(annual, key=lambda f: (f.report_date, f.filing_date), default=None)
        if anchor is None or anchor.report_date is None:
            coverage = [
                ConceptCoverage(
                    group=n,
                    present=False,
                    tag=None,
                    unit=None,
                    period_start=None,
                    period_end=None,
                    accession_number=None,
                    note="no annual report to anchor the fiscal year",
                )
                for n in names
            ]
            return _FactsOutcome(
                status=CompanyFactsStatus.ok,
                coverage=coverage,
                ratio=Decimal("0.0000"),
                period=ConsistencyStatus.not_tested,
                unit=ConsistencyStatus.not_tested,
                required_present=False,
                reasons=(AvailabilityReason.CORE_CONCEPT_MISSING,),
                artifact_id=artifact_id,
            )
        period = FiscalPeriodRef(
            basis=PeriodBasis.FY,
            period_end=anchor.report_date,
            accession_number=anchor.accession_number,
        )
        by_group = {c.group: c for c in self._facts.coverage(doc.parsed, selected, period)}
        coverage = [
            by_group.get(n)
            or ConceptCoverage(
                group=n,
                present=False,
                tag=None,
                unit=None,
                period_start=None,
                period_end=None,
                accession_number=None,
                note="concept group not configured",
            )
            for n in names
        ]
        present = sum(1 for c in coverage if c.present)
        ratio = (Decimal(present) / Decimal(len(names))).quantize(_RATIO_QUANTUM, ROUND_HALF_EVEN)
        consistency = self._facts.consistency(
            doc.parsed, selected, period, list(self._rules.required_groups)
        )
        required_present = all(
            by_group.get(n) and by_group[n].present for n in self._rules.required_groups
        )
        reasons: list[AvailabilityReason] = []
        if not required_present:
            reasons.append(AvailabilityReason.CORE_CONCEPT_MISSING)
        if consistency.period_status in (ConsistencyStatus.warn, ConsistencyStatus.fail):
            reasons.append(AvailabilityReason.PERIOD_INCONSISTENT)
        if consistency.unit_status is ConsistencyStatus.fail:
            reasons.append(AvailabilityReason.UNIT_INCONSISTENT)
        return _FactsOutcome(
            status=CompanyFactsStatus.ok,
            coverage=coverage,
            ratio=ratio,
            period=consistency.period_status,
            unit=consistency.unit_status,
            required_present=required_present,
            reasons=tuple(reasons),
            artifact_id=artifact_id,
        )

    def _register_companyfacts(
        self, doc: SecJson[CompanyFactsDoc], issuer: IssuerRecord
    ) -> UUID | None:
        if self._artifacts is None:
            return None
        artifact_id: UUID | None = None
        try:
            artifact_id = self._artifacts.register_original(
                doc.download,
                artifact_type=ArtifactType.companyfacts_json,
                filing_id=None,
                issuer_id=issuer.issuer_id,
                document_name=None,
                sec_document_type=None,
            ).artifact_id
        except CIIError:
            artifact_id = None  # coverage is still valid; only the audit link is missing
        return artifact_id

    def _load_companyfacts(
        self, doc: SecJson[CompanyFactsDoc], issuer: IssuerRecord, artifact_id: UUID | None
    ) -> None:
        """Project the snapshot into ``financial_fact`` (only a registered snapshot loads)."""
        if self._projection is None or artifact_id is None:
            return
        registered = doc.model_copy(update={"snapshot_artifact_id": artifact_id})
        try:
            self._facts.load_companyfacts(issuer.issuer_id, registered, self._projection)
        except CIIError as exc:  # coverage is still valid; the facts keep their previous load
            _log.warning("company facts not loaded code=%s", exc.code.value)

    def _identity_review(self, issuer: IssuerRecord, filings: Sequence[Filing]) -> bool:
        for rel in self._repo.list_relationships(issuer.issuer_id):
            if (
                rel.subject_issuer_id == issuer.issuer_id
                and rel.status is RelationshipStatus.proposed
                and rel.relationship_type in _IDENTITY_REVIEW_TYPES
            ):
                return True
        # A Form 25/25-NSE delists ONE class of securities. Exchanges file it routinely when an
        # issuer's notes are redeemed while its common stock stays listed (observed: Eastman
        # Chemical, 25-NSE by the NYSE on 2026-11-23, EMN still listed on NYSE). It only raises an
        # identity question when the latest submissions snapshot no longer shows a listing.
        if issuer.exchange_listing_status is ExchangeListingStatus.listed:
            return False
        periodic = [f.filing_date for f in filings if f.form in _PERIODIC_FOR_DELIST]
        latest_periodic = max(periodic) if periodic else None
        return any(
            f.form in self._rules.delisting_forms
            and (latest_periodic is None or f.filing_date > latest_periodic)
            for f in filings
        )


@dataclass(frozen=True)
class _FactsOutcome:
    status: CompanyFactsStatus
    coverage: list[ConceptCoverage]
    ratio: Decimal | None
    period: ConsistencyStatus
    unit: ConsistencyStatus
    required_present: bool
    reasons: tuple[AvailabilityReason, ...]
    artifact_id: UUID | None


__all__ = [
    "CoverageOutcome",
    "DueDates",
    "NoticeInput",
    "RuleBasedAvailabilityService",
    "TierInputs",
    "WindowCounts",
    "add_months",
    "assess_notices",
    "availability_window",
    "classify_report",
    "data_tier",
    "deadline_class",
    "due_dates",
    "expected_coverage",
    "filing_ref",
    "fiscal_quarter_of",
    "next_fiscal_year_end",
    "published_tier",
    "window_counts",
]
