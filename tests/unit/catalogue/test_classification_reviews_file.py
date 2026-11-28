"""The operator's classification reviews, nominations and issuer relationships are evidence-backed.

``config/classification_reviews.v1.csv`` is imported by the bootstrap as manual eligibility decisions.
Every row must be importable and must say where its evidence is: an SEC accession, the filing date,
a quoted passage of that filing and its SEC URL (the URL may sit in ``latest_10k_url`` when the
note would exceed the 500 characters the importer keeps). Every quote was checked verbatim against
SEC's document on 2026-11-28; the record is docs/verification/classification_review_final_20261128.json
(the record of the first review, classification_review_20261128.json, is kept as history).

``config/issuer_nominations.v1.csv`` names issuers whose SEC SIC is outside every discovery range.
A nomination is a candidate, never an approval, so each one also needs its own review row.
"""

from __future__ import annotations

import csv
import json
import re

import pytest

from cii.catalogue.rules import load_eligibility_rules, load_nominations
from cii.cli.coverage import RELATIONSHIPS_FILE, load_relationships
from cii.contracts.enums import BusinessCategory, IndustryClassification
from tests.helpers import REPO_ROOT

REVIEWS = REPO_ROOT / "config" / "classification_reviews.v1.csv"
RECORD = REPO_ROOT / "docs" / "verification" / "classification_review_final_20261128.json"
PRIOR_SEVEN = {
    "0000031462": ("adjacent", "soaps_detergents_cleaning"),  # Ecolab
    "0000051253": ("adjacent", "specialty_ingredients"),  # IFF
    "0001307954": ("core", "specialty_chemicals"),  # Huntsman
    "0000074303": ("core", "industrial_inorganic"),  # Olin
    "0001627223": ("core", "industrial_inorganic"),  # Chemours
    "0000037785": ("core", "agricultural_chemicals"),  # FMC
    "0000094049": ("adjacent", "surface_active_agents"),  # Stepan
}
_ACCESSION = re.compile(r"\b\d{10}-\d{2}-\d{6}\b")
_SEC_URL = re.compile(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d{18}/\S+")


def _rows() -> list[dict[str, str]]:
    with REVIEWS.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_every_review_is_an_outcome_the_rules_permit_for_its_category() -> None:
    rules = load_eligibility_rules()
    rows = _rows()
    assert len(rows) == len({r["cik"] for r in rows}), "an issuer is reviewed twice"
    for row in rows:
        assert re.fullmatch(r"\d{10}", row["cik"]), row["cik"]
        category = BusinessCategory(row["decision_business_category"])
        classification = IndustryClassification(row["decision_classification"])
        assert rules.manual_outcome_allowed(category, classification), row["name"]
        assert len(row["rationale"].strip()) >= rules.rationale_min_chars, row["name"]


def test_every_review_ends_in_one_of_the_three_classes() -> None:
    """Core, adjacent or excluded: no reviewed issuer is left waiting for a decision."""
    classes = {row["decision_classification"] for row in _rows()}
    assert classes == {"core", "adjacent", "excluded"}


def test_every_review_names_its_sec_filing_and_quotes_it() -> None:
    for row in _rows():
        note = row["evidence_note"]
        assert len(note) <= 500, row["name"]  # the importer keeps 500 characters
        assert _ACCESSION.search(note), row["name"]
        assert re.search(r'"[^"]{40,}"', note), row["name"]  # a quoted passage
        assert _SEC_URL.search(note) or _SEC_URL.fullmatch(row["latest_10k_url"]), row["name"]


def test_the_seven_prior_decisions_keep_their_approved_classification() -> None:
    by_cik = {r["cik"]: r for r in _rows()}
    for cik, (classification, category) in PRIOR_SEVEN.items():
        row = by_cik[cik]
        assert (row["decision_classification"], row["decision_business_category"]) == (classification, category)
        assert "reviewed by the CII operator" not in row["evidence_note"]  # the generic note was replaced


def test_the_verification_record_covers_every_imported_review() -> None:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    by_cik = {r["cik"]: r for r in _rows()}
    imported = {e["cik"] for e in record if e["status"] == "imported"}
    assert imported == set(by_cik)
    for entry in record:
        if entry["status"] == "imported":
            row = by_cik[entry["cik"]]
            assert entry["quote_verified_verbatim"] is True, entry["name"]
            assert entry["evidence_quote"] in row["evidence_note"], entry["name"]
            assert entry["accession"] in row["evidence_note"], entry["name"]
            assert _SEC_URL.fullmatch(entry["evidence_url"]), entry["name"]
            assert (entry["decision_classification"], entry["decision_business_category"]) == (
                row["decision_classification"], row["decision_business_category"],
            )
        else:
            assert entry["reason"], entry["name"]  # every issuer left out says why


def test_the_first_review_decisions_are_preserved_unless_reassessed() -> None:
    """The 115 decisions of the first review: the final ones are kept, the deferred ones decided."""
    first = json.loads((RECORD.parent / "classification_review_20261128.json").read_text(encoding="utf-8"))
    by_cik = {r["cik"]: r for r in _rows()}
    imported = [e for e in first if e["status"] == "imported"]
    assert len(imported) == 115
    for entry in imported:
        row = by_cik[entry["cik"]]  # no reviewed issuer was dropped
        if entry["decision_classification"] == "review_required":
            assert row["decision_classification"] in ("core", "adjacent", "excluded"), entry["name"]
        else:
            assert (row["decision_classification"], row["decision_business_category"]) == (
                entry["decision_classification"], entry["decision_business_category"],
            ), entry["name"]


def test_every_nomination_is_outside_the_discovery_sics_and_has_its_own_review() -> None:
    rules = load_eligibility_rules()
    nominations = load_nominations(rules)
    by_cik = {r["cik"]: r for r in _rows()}
    assert len(nominations) >= 10
    for nomination in nominations:
        assert not rules.is_discovery_candidate(nomination.sec_sic), nomination.name  # else: not needed
        assert _ACCESSION.fullmatch(nomination.evidence_accession), nomination.name
        assert _SEC_URL.fullmatch(nomination.evidence_url), nomination.name
        assert len(nomination.evidence_quote) >= 40, nomination.name
        assert len(nomination.rationale) >= rules.rationale_min_chars, nomination.name
        review = by_cik[nomination.cik]  # the nomination alone decides nothing
        assert review["decision_classification"] in ("core", "adjacent"), nomination.name
        assert nomination.evidence_quote in review["evidence_note"], nomination.name


@pytest.mark.parametrize("relationship", load_relationships(RELATIONSHIPS_FILE), ids=lambda r: r.subject_cik)
def test_relationships_carry_sec_evidence(relationship) -> None:  # type: ignore[no-untyped-def]
    assert relationship.subject_cik != relationship.object_cik
    assert _SEC_URL.fullmatch(relationship.evidence_url)
    assert len(relationship.evidence_quote) >= 40
