"""``period_gap_note``: a fiscal year the question names that no cited annual report covers."""

from __future__ import annotations

from datetime import date

from cii.agents.answer import _annual_fiscal_year, period_gap_note
from cii.contracts.enums import EvidenceKind


class _Cite:
    """The three fields ``period_gap_note`` reads (duck-typed stand-in for ``Citation``)."""

    def __init__(self, kind: str, form: str | None, end: date | None) -> None:
        self.kind = EvidenceKind(kind)
        self.form = form
        self.report_period_end = end


def note(question: str, *cites: _Cite) -> str | None:
    return period_gap_note(question, list(cites))  # type: ignore[arg-type]


FY25 = _Cite("chunk", "10-K", date(2025, 12, 31))


def test_only_explicit_fiscal_years_count() -> None:
    assert note("fiscal 2018 revenue", FY25) is not None
    assert note("FY2018 risks", FY25) is not None
    assert note("the 2018 fiscal year", FY25) is not None
    assert note("the 2018 annual report", FY25) is not None
    assert note("its 2018 10-K", FY25) is not None
    assert note("its 2030 climate targets", FY25) is None
    assert note("risks since 2018", FY25) is None


def test_a_covered_year_needs_no_note_and_only_missing_years_are_named() -> None:
    assert note("fiscal 2025 risks", FY25) is None
    text = note("fiscal 2018 versus fiscal 2025", FY25)
    assert text is not None and "fiscal 2018" in text and "fiscal 2018 and fiscal 2025" not in text


def test_only_annual_report_text_citations_are_read() -> None:
    assert note("fiscal 2018", _Cite("calculation", None, None)) is None  # no filing text cited
    assert note("fiscal 2018", _Cite("chunk", "10-Q", date(2018, 9, 30))) is None  # quarterly: ambiguous FY
    assert note("fiscal 2018", _Cite("chunk", "10-K", date(2018, 12, 31))) is None


def test_with_calculated_metrics_the_note_speaks_of_the_filing_text_only() -> None:
    """Deployment readiness pass 2026-11-29: calculated metrics come from XBRL facts, which exist for
    years whose annual report is not indexed; "Statements above describe those reports, not fiscal
    2018" was false next to a calculated fiscal 2018 revenue."""
    plain = note("fiscal 2018 revenue", FY25)
    assert plain is not None and plain.endswith("Statements above describe those reports, not fiscal 2018.")
    mixed = period_gap_note("fiscal 2018 revenue", [FY25], with_calculations=True)  # type: ignore[list-item]
    assert mixed is not None
    assert "no cited annual report covers it" in mixed and "the fiscal year ended 2025-12-31" in mixed
    assert "Statements above describe" not in mixed
    assert mixed.endswith(
        "The filing text cited above describes those reports, not fiscal 2018; calculated metrics state their own periods."
    )
    assert period_gap_note("fiscal 2025 revenue", [FY25], with_calculations=True) is None  # type: ignore[list-item]


def test_fiscal_year_of_an_annual_period_end() -> None:
    assert _annual_fiscal_year(date(2026, 9, 30)) == 2026  # September year end
    assert _annual_fiscal_year(date(2026, 1, 2)) == 2025  # 52/53-week year ending early January
