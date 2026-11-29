"""Deterministic issuer-name enforcement (live finding L02, 2026-11-29)."""

from __future__ import annotations

import pytest

from cii.agents.issuer_names import IssuerNameGuard, display_name

SCOPE = [
    "ECOLAB INC.", "EASTMAN CHEMICAL CO", "OLIN CORP", "CHEMOURS CO", "CELANESE CORP", "DOW INC.",
    "DOW CHEMICAL CO /DE/", "AIR PRODUCTS & CHEMICALS, INC.", "Westlake Chemical Partners LP", "WESTLAKE CORP",
    "KRONOS WORLDWIDE INC", "VALHI INC /DE/", "CF INDUSTRIES HOLDINGS, INC.",
]


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Ecology Lab Inc. describes CERCLA obligations.", "Ecolab Inc. describes CERCLA obligations."),
        ("Eastmann Chemical Co reports reserves.", "Eastman Chemical Co reports reserves."),
        ("Celenese Corp outlines liabilities.", "Celanese Corp outlines liabilities."),
    ],
)
def test_a_misnamed_in_scope_issuer_gets_its_canonical_name(written: str, expected: str) -> None:
    text, replacements = IssuerNameGuard(SCOPE).enforce(written)
    assert text == expected and len(replacements) == 1


@pytest.mark.parametrize(
    "written",
    [
        "Eastman Chemical Co describes reserves.",
        "The Dow Chemical Company reports.",  # TDCC, a separate in-scope issuer
        "Dow Inc. reported a loss.",
        "Air Products Inc. accrued.",  # a short form that is a prefix of the conformed name
        "Kronos Worldwide Inc. and Valhi Inc. are counted once.",
        "DuPont de Nemours, Inc. retains liabilities.",  # 'Nemours' resembles 'Chemours': not touched
        "Corteva, Inc. shares the costs.",  # another company the filing names
        "Global Water Inc. is not a company here.",
        "CF Industries Holdings, Inc. uses natural gas.",
        "In 2025, Ecolab Inc. acquired Ovivo's electronics business.",
    ],
)
def test_correct_names_and_other_companies_are_left_unchanged(written: str) -> None:
    text, replacements = IssuerNameGuard(SCOPE).enforce(written)
    assert text == written and replacements == []


def test_an_ambiguous_resemblance_is_not_rewritten() -> None:
    # equally close to two in-scope issuers: the guard does not guess
    guard = IssuerNameGuard(["ALPHA CHEM INC", "ALPHA CHEN INC"])
    assert guard.enforce("Alpha Chex Inc. reports.") == ("Alpha Chex Inc. reports.", [])


def test_a_character_prefix_is_not_a_short_form() -> None:
    # "Downing" starts with "Dow" but is not a word-level short form of DOW INC.: it is not an in-scope
    # name, and it is not close enough to rewrite either
    assert IssuerNameGuard(["DOW INC."]).enforce("Downing Inc. said so.") == ("Downing Inc. said so.", [])
    assert IssuerNameGuard(["DOW INC."]).enforce("Dowe Inc. said so.")[0] == "Dow Inc. said so."


def test_no_scope_means_no_change() -> None:
    assert IssuerNameGuard([]).enforce("Ecology Lab Inc. reports.") == ("Ecology Lab Inc. reports.", [])


def test_display_names() -> None:
    assert display_name("ECOLAB INC.") == "Ecolab Inc."
    assert display_name("DOW CHEMICAL CO /DE/") == "Dow Chemical Co"
    assert display_name("CF INDUSTRIES HOLDINGS, INC.") == "CF Industries Holdings, Inc."
    assert display_name("Qnity Electronics, Inc.") == "Qnity Electronics, Inc."


# --- independent review of 2026-11-30 -----------------------------------------------------------

REVIEW_SCOPE = ["ECOLAB INC.", "MOSAIC CO", "EASTMAN CHEMICAL CO", "ASHLAND INC.", "OLIN CORP", "CHEMOURS CO", "STEPAN CO"]


@pytest.mark.parametrize(
    ("written", "cited"),
    [
        ("Most Mosaic Company facilities are in Florida.", ["MOSAIC CO"]),  # 'Most' must survive
        ("Each Eastman Chemical Company segment reports.", ["EASTMAN CHEMICAL CO"]),
        ("As Ashland Inc. reported, demand fell.", ["ASHLAND INC."]),
        ("Old Olin Corporation plants closed.", ["OLIN CORP"]),
        ("Chemtura Corporation was acquired by Lanxess.", ["OLIN CORP"]),  # another company
        ("The Stephan Co. makes hair care products.", ["ECOLAB INC."]),  # a separate registrant
        ("Ecology Lab Inc. describes obligations.", ["OLIN CORP"]),  # not the cited issuer: no guess
    ],
)
def test_legitimate_text_and_uncited_issuers_are_never_rewritten(written: str, cited: list[str]) -> None:
    assert IssuerNameGuard(REVIEW_SCOPE).enforce(written, targets=cited) == (written, [])


def test_only_the_misnamed_words_are_replaced() -> None:
    text, replacements = IssuerNameGuard(REVIEW_SCOPE).enforce("Most Ecology Lab Inc. sites.", targets=["ECOLAB INC."])
    assert text == "Most Ecolab Inc. sites." and len(replacements) == 1
