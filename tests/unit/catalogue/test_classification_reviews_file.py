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


# --- PR #31 review, Correction C: evidence that substantiates the decision ----------------------

RECONCILIATION = RECORD.parent / "classification_evidence_reconciliation_20261129.json"


def test_the_committed_reviews_import_cleanly_and_idempotently(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """The bootstrap's import over a catalogue that holds every reviewed issuer: no row is refused."""
    from cii.catalogue.eligibility import RuleBasedEligibilityService
    from cii.catalogue.repo import InMemoryCatalogueRepository
    from tests.unit.catalogue.support import US_CODES, issuer_record

    rows = _rows()
    repo = InMemoryCatalogueRepository(US_CODES)
    for row in rows:
        repo.save_issuer(issuer_record(row["cik"], row["name"], current_sic=row["current_sic"] or None))
    service = RuleBasedEligibilityService(repo, load_eligibility_rules())
    summary = service.import_reviews(REVIEWS, "cii-operator")
    assert summary.errors == []
    assert (summary.rows_read, summary.imported) == (len(rows), len(rows))
    for row in rows:
        issuer = repo.find_issuer_by_cik(row["cik"])
        assert issuer is not None and issuer.current_decision_id is not None
        decision = repo.get_decision(issuer.current_decision_id)
        assert decision is not None
        assert (decision.classification.value, decision.business_category.value) == (
            row["decision_classification"], row["decision_business_category"],
        )
        assert [e.note for e in decision.evidence] == [row["evidence_note"]]  # kept whole (<= 500)
    again = service.import_reviews(REVIEWS, "cii-operator")
    assert (again.imported, again.skipped, again.errors) == (0, len(rows), [])


def test_the_evidence_reconciliation_matches_the_review_rows() -> None:
    """The seven decisions the review named, and six more found by a keyword scan: precise quotes of
    the same filing, decision unchanged."""
    reconciliation = json.loads(RECONCILIATION.read_text(encoding="utf-8"))["decisions"]
    by_cik = {r["cik"]: r for r in _rows()}
    record = {e["cik"]: e for e in json.loads(RECORD.read_text(encoding="utf-8"))}
    nominations = {n.cik: n for n in load_nominations(load_eligibility_rules())}
    assert {d["company"] for d in reconciliation} == {
        "CSW INDUSTRIALS, INC.", "COMPASS MINERALS INTERNATIONAL INC", "Purebase Corp",
        "TETRA TECHNOLOGIES INC", "Mativ Holdings, Inc.", "BIOLARGO, INC.", "ASP Isotopes Inc.",
        "ECOLAB INC.", "DOW CHEMICAL CO /DE/", "VALHI INC /DE/", "Westlake Chemical Partners LP",
        "ENTEGRIS INC", "Qnity Electronics, Inc.",
    }
    for decision in reconciliation:
        row = by_cik[decision["cik"]]
        assert (decision["classification"], decision["business_category"]) == (
            row["decision_classification"], row["decision_business_category"],
        )
        assert decision["sec_accession"] in row["evidence_note"]
        assert decision["sec_filing_url"] == row["latest_10k_url"] == record[decision["cik"]]["evidence_url"]
        assert decision["verification_result"].startswith("verified verbatim")
        quotes = [q["quote"] for q in decision["verified_quotes"]]
        assert all(len(q) >= 40 and f'"{q}"' in row["evidence_note"] for q in quotes), decision["company"]
        assert record[decision["cik"]]["evidence_quote"] == quotes[0]
        assert record[decision["cik"]]["supporting_quotes"] == quotes[1:]
        assert decision["previous_quote"] != quotes[0]  # the broad quote no longer carries the decision
        if decision["cik"] in nominations:
            assert nominations[decision["cik"]].evidence_quote == quotes[0]


def test_the_corrected_rows_supersede_the_earlier_decisions_and_a_reimport_changes_nothing(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """A catalogue that imported the reviews before the evidence corrections imports the current file.

    The earlier file is rebuilt from the reconciliation record (each corrected row's previous note and,
    where it changed, previous rationale). Exactly the corrected rows are imported again; each new
    decision supersedes the earlier one with the same classification and category; the earlier
    decisions are kept (append-only); a further import changes nothing.
    """
    from cii.catalogue.eligibility import RuleBasedEligibilityService
    from cii.catalogue.repo import InMemoryCatalogueRepository
    from tests.unit.catalogue.support import US_CODES, issuer_record

    rows = _rows()
    corrected = {d["cik"]: d for d in json.loads(RECONCILIATION.read_text(encoding="utf-8"))["decisions"]}
    earlier_rows = []
    for row in rows:
        earlier = dict(row)
        if row["cik"] in corrected:
            earlier["evidence_note"] = corrected[row["cik"]]["previous_note"]
            if corrected[row["cik"]]["previous_rationale"] is not None:
                earlier["rationale"] = corrected[row["cik"]]["previous_rationale"]
            assert earlier != row
        earlier_rows.append(earlier)
    earlier_file = tmp_path / "reviews_before_the_corrections.csv"
    with earlier_file.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(earlier_rows)

    repo = InMemoryCatalogueRepository(US_CODES)
    for row in rows:
        repo.save_issuer(issuer_record(row["cik"], row["name"], current_sic=row["current_sic"] or None))
    service = RuleBasedEligibilityService(repo, load_eligibility_rules())

    def current(cik: str):  # type: ignore[no-untyped-def]
        issuer = repo.find_issuer_by_cik(cik)
        assert issuer is not None and issuer.current_decision_id is not None
        decision = repo.get_decision(issuer.current_decision_id)
        assert decision is not None
        return decision

    first = service.import_reviews(earlier_file, "cii-operator")
    assert (first.imported, first.errors) == (len(rows), [])
    before = {row["cik"]: current(row["cik"]) for row in rows}

    second = service.import_reviews(REVIEWS, "cii-operator")
    assert (second.imported, second.skipped, second.errors) == (len(corrected), len(rows) - len(corrected), [])
    evidence_only = set()
    for row in rows:
        old, new = before[row["cik"]], current(row["cik"])
        if row["cik"] not in corrected:
            assert new.decision_id == old.decision_id  # untouched
            continue
        assert new.decision_id != old.decision_id and new.supersedes_decision_id == old.decision_id
        assert (new.classification, new.business_category) == (old.classification, old.business_category)
        assert [e.note for e in new.evidence] == [row["evidence_note"]] != [e.note for e in old.evidence]
        assert new.rationale == row["rationale"]
        if corrected[row["cik"]]["previous_rationale"] is None:
            assert new.rationale == old.rationale
            evidence_only.add(row["cik"])
        issuer = repo.find_issuer_by_cik(row["cik"])
        assert issuer is not None
        assert [d.decision_id for d in repo.list_decisions(issuer.issuer_id)] == [old.decision_id, new.decision_id]
    assert len(corrected) == 13 and len(evidence_only) == 10  # three also had their rationale reworded

    third = service.import_reviews(REVIEWS, "cii-operator")
    assert (third.imported, third.skipped, third.errors) == (0, len(rows), [])
    assert all(current(row["cik"]).decision_id != before[row["cik"]].decision_id for row in rows if row["cik"] in corrected)


# --- owner decisions of 2026-11-29 (docs/verification/OWNER_DECISIONS_20261129.md) ----------------

ASP_ISOTOPES, VALHI = "0001921865", "0000059255"
ADDITIONAL_SIX = {
    "0000031462": "ECOLAB INC.",
    "0000029915": "DOW CHEMICAL CO /DE/",
    "0000059255": "VALHI INC /DE/",
    "0001604665": "Westlake Chemical Partners LP",
    "0001101302": "ENTEGRIS INC",
    "0002058873": "Qnity Electronics, Inc.",
}


def _reconciliation() -> dict[str, dict]:  # type: ignore[type-arg]
    return {d["cik"]: d for d in json.loads(RECONCILIATION.read_text(encoding="utf-8"))["decisions"]}


def test_valhi_principal_rests_on_the_recorded_segment_figures() -> None:
    """'Principal' was restored on the owner's direction only because the 10-K's segment table
    supports it: the figures recorded from Note 2 reconcile to consolidated net sales, the Chemicals
    Segment is about 90% of them, and the review row cites exactly those figures."""
    row = {r["cik"]: r for r in _rows()}[VALHI]
    entry = _reconciliation()[VALHI]
    assert (row["decision_classification"], row["decision_business_category"]) == ("core", "industrial_inorganic")
    assert "principal consolidated operating business, by net sales" in row["rationale"]
    assert "majority control of Kronos Worldwide" in row["rationale"]
    assert row["rationale"].startswith("Valhi is a holding company")
    assert entry["rationale"] == row["rationale"]

    years = entry["segment_net_sales"]["years"]
    assert set(years) == {"2023", "2024", "2025"}
    for year, sales in years.items():
        segments = sales["chemicals"] + sales["component_products"] + sales["real_estate_management_and_development"]
        assert segments == pytest.approx(sales["total_net_sales"], abs=0.05), year  # the table reconciles
        assert sales["chemicals"] / sales["total_net_sales"] > 0.85, year  # the dominant segment every year
    share = years["2025"]["chemicals"] / years["2025"]["total_net_sales"]
    assert round(share * 100) == 90 and "about 90% of 2025 consolidated net sales" in row["rationale"]
    assert entry["segment_net_sales"]["chemicals_share_of_2025_net_sales"] == pytest.approx(share, abs=1e-4)
    # the row cites the 2025 figures the claim rests on
    assert entry["evidence_figures"] in row["evidence_note"]
    for figure in ("1,859.4", "158.3", "59.3", "2,077.0"):
        assert figure in row["evidence_note"], figure
    # the limit of the claim is on record: the segment's 2025 operating result was a loss
    assert entry["segment_operating_income"]["years"]["2025"]["chemicals"] < 0


def test_owner_decisions_are_recorded_for_every_corrected_decision() -> None:
    """ASP Isotopes is retained by owner decision; the six additional corrections stay pending; no
    decision of the owner changed a classification or a category."""
    by_cik = {r["cik"]: r for r in _rows()}
    recon = _reconciliation()
    record = {e["cik"]: e for e in json.loads(RECORD.read_text(encoding="utf-8"))}
    assert all("owner_decision" in entry for entry in recon.values())

    asp = recon[ASP_ISOTOPES]
    assert asp["owner_decision"]["status"] == "approved"
    assert asp["owner_decision"]["decision"] == "retain adjacent / industrial_gases"
    assert (by_cik[ASP_ISOTOPES]["decision_classification"], by_cik[ASP_ISOTOPES]["decision_business_category"]) == (
        "adjacent", "industrial_gases",
    )
    rationale = by_cik[ASP_ISOTOPES]["rationale"]
    assert "acquired January 2026" in rationale  # Renergen is not presented as part of fiscal 2025
    assert "has not yet produced commercial quantities of isotopes" in rationale  # the limitation is kept
    assert "we have not yet produced any commercial quantities of isotopes" in by_cik[ASP_ISOTOPES]["evidence_note"]
    assert "2026-01-06" in " ".join(asp["owner_decision"]["temporal_distinction"])
    assert "OWNER DECISION 2026-11-29: APPROVED" in record[ASP_ISOTOPES]["review"]
    assert "owner decision required" not in asp["verification_result"]

    # The six individually reviewed recommendations were approved as recommended on 2026-11-30
    # (ADR-0019 §1): nothing is left pending, and no classification or category changed.
    pending = {cik for cik, entry in recon.items() if entry["owner_decision"]["status"] == "pending owner approval"}
    assert pending == set()
    for cik, name in ADDITIONAL_SIX.items():
        decision = recon[cik]["owner_decision"]
        assert by_cik[cik]["name"] == name
        assert decision["status"] == "approved"
        assert decision["date"] == "2026-11-30"
        assert decision["decision"] == f"approve {recon[cik]['classification']} / {recon[cik]['business_category']}"
        assert "ADR-0019" in decision["note"]
        assert "OWNER DECISION 2026-11-30: APPROVED" in record[cik]["review"]
        assert "pending owner approval" not in record[cik]["review"]
        assert (recon[cik]["classification"], recon[cik]["business_category"]) == (
            by_cik[cik]["decision_classification"], by_cik[cik]["decision_business_category"],
        )
    # The qualifications the owner accepted stay on record with the approval.
    assert "Global Water" in recon["0000031462"]["owner_decision"]["qualification"]
    assert "89.5%" in recon[VALHI]["owner_decision"]["qualification"]
    assert "not by operating result" in recon[VALHI]["owner_decision"]["qualification"]
    assert asp["owner_decision"]["date"] != "2026-11-30"  # the ASP Isotopes decision is not altered
