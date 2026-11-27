"""Reference model of the Rule 12b-25 late-notice classification (C-05, package 0.9.3).

Normative source: G §5.3 / §5.3.1 and specs/availability_rules.v1.1.yaml (due_date_rules,
late_filing_notices.classification). This is an EVIDENCE CLASSIFICATION used to compute
availability due dates; it is not a legal determination of compliance.

The classification keeps six dimensions separate (asserted by tests/test_rule_12b25.py):
  1. notice existence          -> notice_presence
  2. effort representation     -> representation (joint status built from REP_EFFORT ...)
  3. filing-within representation  ... and REP_FILING_WITHIN, never inferred from notice existence
  4. evidence completeness     -> evidence_completeness + evidence_gaps
  5. actual report filing      -> report_outcome (Rule 12b-25(b)(2)(iii): the report must actually be
                                  filed within the extension period; a representation alone is not enough)
  6. final classification      -> outcome (+ extension_applied, regulatory_due_date)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

import yaml

from . import SPECS
from .business_calendar import BusinessCalendar

SPEC_FILE = "availability_rules.v1.1.yaml"


@lru_cache(maxsize=1)
def rules() -> dict:
    return yaml.safe_load((SPECS / SPEC_FILE).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Notice:
    accession: str
    form: str                       # NT 10-K, NT 10-K/A, NT 10-Q, NT 10-Q/A
    filing_date: date
    period_of_report: date | None
    representation_status: str      # NtRepresentationStatus (parser or manual value)

    @property
    def target_form_family(self) -> str:
        return rules()["late_filing_notices"]["target_form_family"][self.form]


@dataclass(frozen=True)
class DueDates:
    statutory_due: date
    adjusted_due: date
    notice_deadline: date
    extended_due: date


@dataclass
class LateNoticeAssessment:
    notice_presence: str            # same_report | period_unknown   (None is returned when no relevant notice exists)
    notice_accession: str | None
    notice_filing_date: date | None
    notice_deadline: date
    timely: bool | None
    representation: str | None      # joint NtRepresentationStatus of the governing notice(s)
    representation_established: bool
    report_outcome: str             # ReportFilingOutcome
    evidence_completeness: str      # complete | incomplete
    evidence_gaps: list[str] = field(default_factory=list)
    outcome: str = ""               # LateNoticeOutcome
    extension_applied: bool = False
    extended_due_date: date | None = None
    regulatory_due_date: date | None = None
    operational_anchor_date: date | None = None   # date the CII operational grace runs from (G §5.3)
    availability_reason: str | None = None


def due_dates(form: str, period_end: date, deadline_class: str, cal: BusinessCalendar) -> DueDates:
    r = rules()
    statutory = period_end + timedelta(days=r["deadlines_days"][form][deadline_class])
    adjusted = cal.on_or_next_business_day(statutory)
    notice_deadline = cal.next_business_day(adjusted)
    extended = cal.on_or_next_business_day(adjusted + timedelta(days=r["due_date_rules"]["nt_extension_days"][form]))
    return DueDates(statutory, adjusted, notice_deadline, extended)


def classify_report(report_filed_date: date | None, d: DueDates, check_date: date) -> str:
    if report_filed_date is not None:
        if report_filed_date <= d.adjusted_due:
            return "filed_by_adjusted_due"
        if report_filed_date <= d.extended_due:
            return "filed_within_extension"
        return "filed_after_extension"
    return "not_filed_extension_open" if check_date <= d.extended_due else "not_filed_extension_expired"


def representation_class(status: str, single_box_auto_accept: bool) -> str:
    cls = rules()["late_filing_notices"]["classification"]["representation_classes"]
    if status == "group_marked" and single_box_auto_accept:
        return "established"
    for name, members in cls.items():
        if status in members:
            return name
    raise ValueError(f"unknown NtRepresentationStatus {status!r}")


def assess_late_notice(notices: list[Notice], next_form: str, next_period_end: date, d: DueDates,
                       check_date: date, report_filed_date: date | None,
                       *, single_box_auto_accept: bool | None = None) -> LateNoticeAssessment | None:
    r = rules()
    lfn = r["late_filing_notices"]
    if single_box_auto_accept is None:
        single_box_auto_accept = bool(lfn["representation_parser"]["single_box_auto_accept"])
    tol = timedelta(days=lfn["period_matching_tolerance_days"])
    reasons = lfn["classification"]["availability_reason"]

    family = [n for n in notices if n.target_form_family == next_form]
    same = [n for n in family if n.period_of_report is not None and abs(n.period_of_report - next_period_end) <= tol]
    unknown = [n for n in family if n.period_of_report is None and next_period_end < n.filing_date <= d.notice_deadline]
    report_outcome = classify_report(report_filed_date, d, check_date)

    def result(outcome: str, **kw) -> LateNoticeAssessment:
        ext = outcome in ("extension_pending", "extension_satisfied")
        # The operational grace absorbs dissemination/refresh lag after the last date on which the issuer was entitled to
        # rely on its notice: extended_due for a timely notice with established representations (also when the extension
        # was then not satisfied), else the regulatory due date. It never changes the classification.
        relied = outcome in ("extension_pending", "extension_satisfied", "extension_not_satisfied")
        a = LateNoticeAssessment(notice_deadline=d.notice_deadline, report_outcome=report_outcome,
                                 outcome=outcome, extension_applied=ext, extended_due_date=d.extended_due,
                                 regulatory_due_date=d.extended_due if ext else d.adjusted_due,
                                 operational_anchor_date=d.extended_due if relied else d.adjusted_due,
                                 availability_reason=reasons.get(outcome), **kw)
        return a

    # Dimension 1 — notice existence. No notice for this report: nothing to assess.
    if not same and not unknown:
        return None
    if not same:
        n = min(unknown, key=lambda x: (x.filing_date, x.accession))
        return result("period_unknown", notice_presence="period_unknown", notice_accession=n.accession,
                      notice_filing_date=n.filing_date, timely=None, representation=n.representation_status,
                      representation_established=False, evidence_completeness="incomplete",
                      evidence_gaps=["period_of_report_unknown"])

    timely = sorted((n for n in same if next_period_end < n.filing_date <= d.notice_deadline),
                    key=lambda x: (x.filing_date, x.accession))
    first = timely[0] if timely else min(same, key=lambda x: (x.filing_date, x.accession))
    base = dict(notice_presence="same_report", notice_accession=first.accession, notice_filing_date=first.filing_date)

    # The report was filed by the (Rule 0-3 adjusted) due date: the notice has no effect on timeliness.
    if report_outcome == "filed_by_adjusted_due":
        return result("not_needed_filed_on_time", **base, timely=bool(timely), representation=first.representation_status,
                      representation_established=False, evidence_completeness="complete")
    # Notice timeliness (Rule 12b-25(b)(1)).
    if not timely:
        return result("notice_late", **base, timely=False, representation=first.representation_status,
                      representation_established=False, evidence_completeness="complete")

    # Dimensions 2-4 — the representations of every timely notice, evaluated jointly per notice.
    classes = {representation_class(n.representation_status, single_box_auto_accept) for n in timely}
    gaps: list[str] = []
    if unknown:
        gaps.append("notice_with_unknown_period_in_notice_window")
    if any(n.representation_status == "group_marked" for n in timely) and not single_box_auto_accept:
        gaps.append("single_box_requires_review")
    if any(n.representation_status == "not_assessed" for n in timely):
        gaps.append("representation_not_assessed")
    if any(n.representation_status == "undetermined" for n in timely):
        gaps.append("part2_evidence_undetermined")
    common = dict(**base, timely=True, representation=first.representation_status)

    if len(classes) > 1 or classes == {"contradictory"}:
        return result("evidence_contradictory", **common, representation_established=False,
                      evidence_completeness="incomplete", evidence_gaps=gaps + ["conflicting_representation_evidence"])
    cls = classes.pop()
    if cls == "undetermined" or gaps:
        return result("evidence_undetermined", **common, representation_established=False,
                      evidence_completeness="incomplete", evidence_gaps=gaps or ["part2_evidence_undetermined"])
    if cls == "not_made":
        return result("representations_not_made", **common, representation_established=False,
                      evidence_completeness="complete")
    if cls == "partial":
        return result("representations_partial", **common, representation_established=False,
                      evidence_completeness="complete")

    # Dimension 5 — both representations established; the extension holds only if the report is
    # actually filed within it (Rule 12b-25(b)(2)(iii)). A representation is never proof of filing.
    assert cls == "established"
    outcome = {"filed_within_extension": "extension_satisfied",
               "not_filed_extension_open": "extension_pending",
               "filed_after_extension": "extension_not_satisfied",
               "not_filed_extension_expired": "extension_not_satisfied"}[report_outcome]
    return result(outcome, **common, representation_established=True, evidence_completeness="complete")
