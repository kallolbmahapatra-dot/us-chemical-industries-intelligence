"""SEC registrants outside the CII catalogue, recognised in a question (2026-12-02).

Live acceptance 2026-12-02: "What was Apple's revenue in fiscal 2025?" was read as an industry-wide question
and answered with passages from twelve chemical companies.
"""

from __future__ import annotations

import json

import pytest

from cii.catalogue.registrants import DEFAULT_SNAPSHOT, Registrant, SecRegistrantDirectory

CATALOGUED = {"0001751788", "0000915389", "0001489393", "0001707925"}  # Dow, Eastman Chemical, LyondellBasell, Linde

REGISTRANTS = [
    Registrant("0000320193", "Apple Inc.", ("AAPL",)),
    Registrant("0001418121", "Apple Hospitality REIT, Inc.", ("APLE",)),
    Registrant("0001318605", "Tesla, Inc.", ("TSLA",)),
    Registrant("0000027419", "TARGET CORP", ("TGT",)),
    Registrant("0000031235", "EASTMAN KODAK CO", ("KODK",)),
    Registrant("0000915389", "EASTMAN CHEMICAL CO", ("EMN",)),
    Registrant("0001751788", "DOW INC.", ("DOW",)),
    Registrant("0001707925", "LINDE PLC", ("LIN",)),
    Registrant("0000066740", "3M CO", ("MMM",)),
    Registrant("0000310158", "Merck & Co., Inc.", ("MRK",)),
    Registrant("0001018724", "AMAZON COM INC", ("AMZN",)),
    Registrant("0002115436", "ExxonMobil Holdings Corp", ("XOM",)),
    Registrant("0000040545", "GENERAL ELECTRIC CO", ("GE",)),
    Registrant("0009999991", "CHINA COMMERCIAL HOLDINGS LTD", ("CCH",)),
    Registrant("0009999992", "Gulf Coast Ultra Deep Royalty Trust", ("GULTU",)),
]


@pytest.fixture(scope="module")
def directory() -> SecRegistrantDirectory:
    return SecRegistrantDirectory(REGISTRANTS, is_catalogued=lambda cik: cik in CATALOGUED)


def names(directory: SecRegistrantDirectory, text: str) -> list[tuple[str, str]]:
    return [(m.matched_text, m.name) for m in directory.find(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What was Apple's revenue in fiscal 2025?", [("Apple", "Apple Inc.")]),
        ("What was the revenue of Apple in 2025?", [("Apple", "Apple Inc.")]),
        ("What did Apple Hospitality REIT report?", [("Apple Hospitality REIT", "Apple Hospitality REIT, Inc.")]),
        ("Show me $AAPL revenue", [("$AAPL", "Apple Inc.")]),
        ("Compare Dow and Tesla revenue.", [("Tesla", "Tesla, Inc.")]),
        ("What was Eastman Kodak's revenue?", [("Eastman Kodak", "EASTMAN KODAK CO")]),
        ("What was 3M's revenue?", [("3M", "3M CO")]),
        ("What were the revenues of Pfizer and Merck?", [("Merck", "Merck & Co., Inc.")]),
        ("What was Amazon's net income?", [("Amazon", "AMAZON COM INC")]),
        ("What did ExxonMobil report?", [("ExxonMobil", "ExxonMobil Holdings Corp")]),
        ("What was General Electric's revenue?", [("General Electric", "GENERAL ELECTRIC CO")]),
        ("What was Target's revenue?", [("Target", "TARGET CORP")]),
    ],
)
def test_companies_outside_the_catalogue_are_recognised(directory: SecRegistrantDirectory, text: str, expected: list) -> None:
    assert names(directory, text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "What do chemical companies say about China tariffs?",  # a place, not "China Commercial Holdings"
        "How does China's slowdown affect chemical demand?",
        "Which companies mention Gulf Coast hurricanes?",
        "What are Target operating margins for chemical companies?",  # a capital at the start of a sentence
        "Is the target margin for apple growers relevant?",  # not written as proper nouns
        "What was Eastman's revenue?",  # the catalogue's Eastman Chemical, resolved by the catalogue
        "What was Dow's revenue? And $DOW?",  # catalogued: never an outside company
        "Summarise Linde's results (LIN).",
        "Apple. Revenue fell.",  # a capital after a full stop is no company cue
        "What risks does Dow face in Q3 FY2025 per its 10-K?",
    ],
)
def test_industry_questions_places_and_catalogued_issuers_are_not_outside_companies(
    directory: SecRegistrantDirectory, text: str
) -> None:
    assert names(directory, text) == []


def test_the_committed_snapshot_loads_and_knows_apple_but_reports_no_catalogued_issuer() -> None:
    raw = json.loads(DEFAULT_SNAPSHOT.read_text(encoding="utf-8"))
    assert raw["source"] == "https://www.sec.gov/files/company_tickers_exchange.json"
    assert raw["count"] == len(raw["data"]) > 5000
    full = SecRegistrantDirectory.load(is_catalogued=lambda cik: cik in CATALOGUED)
    assert names(full, "What was Apple's revenue?") == [("Apple", "Apple Inc.")]
    assert names(full, "What was Dow's revenue?") == []
