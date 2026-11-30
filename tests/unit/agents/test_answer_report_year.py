"""``correct_report_years``: a statement must not call a cited recent 10-K an older year's report (L09)."""

from __future__ import annotations

import pytest

from cii.agents.answer import correct_report_years

L09 = (
    "Westlake's 2018 annual report, filed as a 10-K for the period ending 2025-12-31, identified several main "
    "risk factors."
)


def test_the_live_l09_sentence_names_the_cited_report() -> None:
    text, changed = correct_report_years(L09, {2025})
    assert changed and text.startswith("Westlake's fiscal 2025 annual report, filed as a 10-K")
    assert "2018" not in text


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("The fiscal 2018 10-K lists risks.", "The fiscal 2025 10-K lists risks."),
        ("The FY2018 Form 10-K lists risks.", "The fiscal 2025 Form 10-K lists risks."),
        ("The annual report for fiscal 2018 says so.", "The annual report for fiscal 2025 says so."),
    ],
)
def test_other_phrasings(written: str, expected: str) -> None:
    assert correct_report_years(written, {2025}) == (expected, True)


@pytest.mark.parametrize(
    ("written", "cited"),
    [
        ("The 2025 annual report says so.", {2025}),  # already the cited year
        ("The 2018 annual report says so.", {2025, 2024}),  # two cited years: ambiguous, kept
        ("The 2018 annual report says so.", set()),  # nothing annual cited: kept (the period note covers it)
        ("Revenue rose in 2018 compared with 2017.", {2025}),  # a year that is not a report is never touched
        # a 10-K referring to an earlier report: two report-year phrases, nothing rewritten
        ("The 2025 10-K says the matter was first disclosed in the 2024 annual report.", {2025}),
    ],
)
def test_unchanged_when_not_a_clear_misattribution(written: str, cited: set[int]) -> None:
    assert correct_report_years(written, cited) == (written, False)
