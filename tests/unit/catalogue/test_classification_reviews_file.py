"""The operator's classification reviews and issuer relationships are evidence-backed (Fix 4).

``config/classification_reviews.v1.csv`` is imported by the bootstrap as manual eligibility decisions.
Every row must be importable and must say where its evidence is: an SEC accession, the filing date,
a quoted passage of that filing and its SEC URL (the URL may sit in ``latest_10k_url`` when the
note would exceed the 500 characters the importer keeps). The quotes themselves were checked
verbatim against SEC's documents when the file was built (docs/verification/classification_review_20261128.json).
"""

from __future__ import annotations

import csv
import json
import re

import pytest

from cii.catalogue.rules import load_eligibility_rules
from cii.cli.coverage import RELATIONSHIPS_FILE, load_relationships
from cii.contracts.enums import BusinessCategory, IndustryClassification
from tests.helpers import REPO_ROOT

REVIEWS = REPO_ROOT / "config" / "classification_reviews.v1.csv"
RECORD = REPO_ROOT / "docs" / "verification" / "classification_review_20261128.json"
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


def test_every_review_is_consistent_with_the_approved_category_mapping() -> None:
    rules = load_eligibility_rules()
    rows = _rows()
    assert len(rows) == len({r["cik"] for r in rows}), "an issuer is reviewed twice"
    for row in rows:
        assert re.fullmatch(r"\d{10}", row["cik"]), row["cik"]
        category = BusinessCategory(row["decision_business_category"])
        classification = IndustryClassification(row["decision_classification"])
        assert rules.category_to_classification[category] is classification, row["name"]
        assert len(row["rationale"].strip()) >= rules.rationale_min_chars, row["name"]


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
    imported = {e["cik"] for e in record if e["status"] == "imported"}
    assert imported == {r["cik"] for r in _rows()}
    for entry in record:
        if entry["status"] == "imported":
            assert entry["evidence_quote"], entry["name"]
        else:
            assert entry["reason"], entry["name"]  # every skipped review says why


@pytest.mark.parametrize("relationship", load_relationships(RELATIONSHIPS_FILE), ids=lambda r: r.subject_cik)
def test_relationships_carry_sec_evidence(relationship) -> None:  # type: ignore[no-untyped-def]
    assert relationship.subject_cik != relationship.object_cik
    assert _SEC_URL.fullmatch(relationship.evidence_url)
    assert len(relationship.evidence_quote) >= 40
