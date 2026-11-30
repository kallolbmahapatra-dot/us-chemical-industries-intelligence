"""C-05 — Rule 12b-25 late-notice classification (AV-U-05, AV-U-06; G §5.3.1, §5.3.2).

Boundary vectors TV-NT-01 … TV-NT-28. TV-NT-01 … 15 restate the 0.9.2 vectors with the 0.9.3 status
values and an explicit check date / report filing date (their date arithmetic is unchanged); TV-NT-16 … 28
are new and cover incomplete, contradictory and misleading evidence.
"""

import hashlib
import itertools
from datetime import date

import pytest
import yaml

from cii_ref import SPECS
from cii_ref.business_calendar import BusinessCalendar
from cii_ref.rule_12b25 import Notice, assess_late_notice, due_dates, rules

CAL = BusinessCalendar.load()
D = date.fromisoformat


def nt(filed, rep, period="2024-01-31", form="NT 10-K", acc=None):
    acc = acc or "0000000000-24-" + str(int(hashlib.sha256(f"{filed}|{rep}|{form}".encode()).hexdigest(), 16) % 999999).zfill(6)
    return Notice(acc, form, D(filed),
                  None if period is None else D(period), rep)


def run(form, period_end, dclass, notices, check, filed=None, **kw):
    d = due_dates(form, D(period_end), dclass, CAL)
    return d, assess_late_notice(notices, form, D(period_end), d, D(check), None if filed is None else D(filed), **kw)


# ---- business calendar (AV-U-05; spec test vectors) ------------------------------------------------
def test_calendar_vectors_from_spec():
    tv = yaml.safe_load((SPECS / "edgar_business_calendar.v1.0.yaml").read_text())["test_vectors"]
    assert sorted(CAL.observed_holidays(2026)) == [D(x) for x in tv["observed_holidays_2026"]]
    assert D(tv["saturday_new_year"]["observed"]) in CAL.observed_holidays(2028)   # 2028 rule, observed in 2027
    assert not CAL.is_business_day(D(tv["saturday_new_year"]["observed"]))
    assert CAL.on_or_next_business_day(D(tv["closure_roll_forward"]["due"])) == D(tv["closure_roll_forward"]["adjusted"])
    assert CAL.next_business_day(D(tv["multi_day_closure"]["after"])) == D(tv["multi_day_closure"]["next_business_day"])


# ---- TV-NT-01 … TV-NT-15 (0.9.2 vectors restated) --------------------------------------------------
# (id, form, period_end, class, statutory, adjusted, notice_deadline, extended, notice filed, rep, check, report filed,
#  expected outcome, expected regulatory due)
VECTORS = [
    ("TV-NT-01", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "both_marked", "2024-04-10", None, "extension_pending", "2024-04-16"),
    ("TV-NT-02", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-03", "both_marked", "2024-04-10", None, "notice_late", "2024-04-01"),
    ("TV-NT-03", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "neither", "2024-04-10", None, "representations_not_made", "2024-04-01"),
    ("TV-NT-04", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "undetermined", "2024-04-10", None, "evidence_undetermined", "2024-04-01"),
    ("TV-NT-04r", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "manual_both_made", "2024-04-10", None, "extension_pending", "2024-04-16"),
    ("TV-NT-05", "10-Q", "2026-03-31", "large_accelerated", "2026-05-10", "2026-05-11", "2026-05-12", "2026-05-18",
     "2026-05-12", "both_marked", "2026-05-13", None, "extension_pending", "2026-05-18"),
    ("TV-NT-06", "10-Q", "2025-11-30", "other", "2026-01-14", "2026-01-14", "2026-01-15", "2026-01-20",
     "2026-01-15", "both_marked", "2026-01-16", None, "extension_pending", "2026-01-20"),
    ("TV-NT-07", "10-Q", "2025-11-08", "other", "2025-12-23", "2025-12-23", "2025-12-29", "2025-12-29",
     "2025-12-29", "both_marked", "2025-12-29", None, "extension_pending", "2025-12-29"),
    ("TV-NT-11", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "both_marked", "2024-04-10", None, "extension_pending", "2024-04-16"),
    ("TV-NT-12", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "partial", "2024-04-10", None, "representations_partial", "2024-04-01"),
    ("TV-NT-14", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "neither", "2024-04-10", None, "representations_not_made", "2024-04-01"),
    ("TV-NT-15", "10-K", "2024-01-31", "large_accelerated", "2024-03-31", "2024-04-01", "2024-04-02", "2024-04-16",
     "2024-04-02", "undetermined", "2024-04-10", None, "evidence_undetermined", "2024-04-01"),
]


@pytest.mark.parametrize("v", VECTORS, ids=[v[0] for v in VECTORS])
def test_restated_vectors(v):
    vid, form, pe, dc, stat, adj, nd, ext, nfiled, rep, check, filed, outcome, reg = v
    d, a = run(form, pe, dc, [nt(nfiled, rep, period=pe, form="NT " + form)], check, filed)
    assert (d.statutory_due, d.adjusted_due, d.notice_deadline, d.extended_due) == (D(stat), D(adj), D(nd), D(ext))
    assert a.outcome == outcome and a.regulatory_due_date == D(reg)
    assert a.extension_applied == (outcome in ("extension_pending", "extension_satisfied"))


def test_tv_nt_08_09_due_date_on_edgar_closure():
    # 10-Q (40 d) for period 2024-11-30 is due Thu 2025-01-09 (EDGAR closed) -> adjusted Fri 2025-01-10
    d = due_dates("10-Q", D("2024-11-30"), "large_accelerated", CAL)
    assert (d.statutory_due, d.adjusted_due, d.notice_deadline, d.extended_due) == \
        (D("2025-01-09"), D("2025-01-10"), D("2025-01-13"), D("2025-01-15"))
    ok = assess_late_notice([nt("2025-01-13", "both_marked", "2024-11-30", "NT 10-Q")], "10-Q", D("2024-11-30"), d,
                            D("2025-01-14"), None)
    late = assess_late_notice([nt("2025-01-14", "both_marked", "2024-11-30", "NT 10-Q")], "10-Q", D("2024-11-30"), d,
                              D("2025-01-14"), None)
    assert ok.outcome == "extension_pending" and ok.regulatory_due_date == D("2025-01-15")
    assert late.outcome == "notice_late" and late.regulatory_due_date == D("2025-01-10")


def test_tv_nt_10_notice_for_other_period_is_ignored():
    d, a = run("10-K", "2024-01-31", "large_accelerated", [nt("2024-04-02", "both_marked", period="2023-10-31")], "2024-04-10")
    assert a is None


def test_tv_nt_13_only_filing_within_marked():
    d, a = run("10-K", "2024-01-31", "large_accelerated", [nt("2024-04-02", "partial")], "2024-04-10")
    assert a.outcome == "representations_partial" and a.availability_reason == "NT_PARTIAL_REPRESENTATION"


# ---- TV-NT-16 … TV-NT-28: incomplete, contradictory, misleading -------------------------------------
BASE = ("10-K", "2024-01-31", "large_accelerated")


def test_tv_nt_16_report_filed_within_extension_satisfies():
    d, a = run(*BASE, [nt("2024-04-02", "both_marked")], "2024-04-20", filed="2024-04-15")
    assert a.outcome == "extension_satisfied" and a.report_outcome == "filed_within_extension"
    assert a.extension_applied and a.regulatory_due_date == D("2024-04-16") and a.availability_reason is None


def test_tv_nt_17_misleading_representation_report_filed_after_extension():
    d, a = run(*BASE, [nt("2024-04-02", "both_marked")], "2024-04-30", filed="2024-04-17")
    assert a.representation_established and a.outcome == "extension_not_satisfied"
    assert not a.extension_applied and a.regulatory_due_date == D("2024-04-01")
    assert a.availability_reason == "NT_EXTENSION_NOT_APPLIED"


def test_tv_nt_18_misleading_representation_report_never_filed():
    d, a = run(*BASE, [nt("2024-04-02", "both_marked")], "2024-04-17")
    assert a.report_outcome == "not_filed_extension_expired" and a.outcome == "extension_not_satisfied"
    assert a.regulatory_due_date == D("2024-04-01")
    assert a.operational_anchor_date == D("2024-04-16")      # grace (10 d) -> overdue only after 2024-04-26


def test_operational_anchor_never_extends_without_established_timely_notice():
    for rep, ndate in (("neither", "2024-04-02"), ("both_marked", "2024-04-03"), ("undetermined", "2024-04-02")):
        d, a = run(*BASE, [nt(ndate, rep)], "2024-04-30")
        assert a.operational_anchor_date == a.regulatory_due_date == D("2024-04-01")


def test_tv_nt_19_report_filed_on_time_notice_irrelevant():
    d, a = run(*BASE, [nt("2024-04-02", "both_marked")], "2024-04-10", filed="2024-04-01")
    assert a.outcome == "not_needed_filed_on_time" and not a.extension_applied


def test_tv_nt_20_representation_not_assessed_is_incomplete():
    d, a = run(*BASE, [nt("2024-04-02", "not_assessed")], "2024-04-10")
    assert a.outcome == "evidence_undetermined" and a.evidence_completeness == "incomplete"
    assert "representation_not_assessed" in a.evidence_gaps


def test_tv_nt_21_period_unknown_is_incomplete():
    d, a = run(*BASE, [nt("2024-04-02", "both_marked", period=None)], "2024-04-10")
    assert a.outcome == "period_unknown" and a.evidence_gaps == ["period_of_report_unknown"]
    assert not a.extension_applied


def test_tv_nt_22_conflicting_timely_notices_are_contradictory():
    notices = [nt("2024-04-01", "both_marked", acc="0000000000-24-000001"),
               nt("2024-04-02", "neither", form="NT 10-K/A", acc="0000000000-24-000002")]
    d, a = run(*BASE, notices, "2024-04-10")
    assert a.outcome == "evidence_contradictory" and not a.extension_applied
    assert "conflicting_representation_evidence" in a.evidence_gaps


def test_tv_nt_23_parser_contradictory_evidence():
    d, a = run(*BASE, [nt("2024-04-02", "contradictory")], "2024-04-10")
    assert a.outcome == "evidence_contradictory" and a.regulatory_due_date == D("2024-04-01")


def test_tv_nt_24_single_box_requires_review_by_default():
    d, a = run(*BASE, [nt("2024-04-02", "group_marked")], "2024-04-10")
    assert a.outcome == "evidence_undetermined" and "single_box_requires_review" in a.evidence_gaps


def test_tv_nt_25_single_box_with_owner_auto_accept_d39():
    d, a = run(*BASE, [nt("2024-04-02", "group_marked")], "2024-04-10", single_box_auto_accept=True)
    assert a.outcome == "extension_pending"


def test_tv_nt_26_late_amendment_cannot_cure_late_notice():
    notices = [nt("2024-04-03", "both_marked", acc="0000000000-24-000003"),
               nt("2024-04-05", "manual_both_made", form="NT 10-K/A", acc="0000000000-24-000004")]
    d, a = run(*BASE, notices, "2024-04-10")
    assert a.outcome == "notice_late" and a.notice_accession == "0000000000-24-000003"


def test_tv_nt_27_notice_before_period_end_is_not_timely():
    d, a = run(*BASE, [nt("2024-01-30", "both_marked")], "2024-04-10")
    assert a.outcome == "notice_late"


def test_tv_nt_28_unknown_period_notice_next_to_same_period_notice():
    notices = [nt("2024-04-02", "both_marked", acc="0000000000-24-000005"),
               nt("2024-04-02", "neither", period=None, acc="0000000000-24-000006")]
    d, a = run(*BASE, notices, "2024-04-10")
    assert a.outcome == "evidence_undetermined"
    assert "notice_with_unknown_period_in_notice_window" in a.evidence_gaps


# ---- properties: a notice alone never establishes an extension ---------------------------------------
STATUSES = ["not_assessed", "both_marked", "group_marked", "partial", "neither", "undetermined", "contradictory",
            "manual_both_made", "manual_not_both_made"]
REPORTS = [None, "2024-03-29", "2024-04-01", "2024-04-10", "2024-04-16", "2024-04-17", "2024-05-01"]
CHECKS = ["2024-04-02", "2024-04-16", "2024-04-17", "2024-06-01"]
NOTICE_DATES = ["2024-01-15", "2024-02-01", "2024-04-02", "2024-04-03"]


@pytest.mark.parametrize("status,report,check,ndate",
                         [c for c in itertools.product(STATUSES, REPORTS, CHECKS, NOTICE_DATES)
                          if c[1] is None or c[1] <= c[2]])
def test_property_extension_requires_every_condition(status, report, check, ndate):
    d, a = run(*BASE, [nt(ndate, status)], check, filed=report)
    if a.extension_applied:
        assert a.timely and a.representation_established
        assert status in ("both_marked", "manual_both_made")
        assert a.report_outcome in ("filed_within_extension", "not_filed_extension_open")
        assert a.regulatory_due_date == d.extended_due
    else:
        assert a.regulatory_due_date == d.adjusted_due
    # determinism
    assert run(*BASE, [nt(ndate, status)], check, filed=report)[1] == a


def test_spec_outcome_and_reason_tables_are_complete():
    cls = rules()["late_filing_notices"]["classification"]
    members = [s for group in cls["representation_classes"].values() for s in group]
    assert sorted(members) == sorted(STATUSES)
    outcomes = {row["outcome"] for row in cls["precedence"]} - {None}
    assert set(cls["availability_reason"]) <= outcomes
