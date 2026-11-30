"""ADR-0007 eligibility rules: SIC defaults, hard rules, keyword signals, auto-approval, spot
checks, sticky manual decisions and the all-or-nothing review CSV import (G §4.7, §4.8)."""

from __future__ import annotations

import csv
import io
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest

from cii.catalogue.eligibility import (
    REVIEW_COLUMNS,
    EligibilityInputs,
    evaluate_rules,
    spot_check_selected,
)
from cii.catalogue.models import REASON_SIC_OUTSIDE_RANGE, RelationshipRecord
from cii.contracts.enums import (
    BusinessCategory,
    DecisionBasis,
    DiscoveryPresence,
    IndustryClassification,
    RelationshipStatus,
    RelationshipType,
)
from cii.contracts.errors import ToolInputError
from cii.contracts.issuer import EvidenceRef, ManualDecisionCommand
from tests.unit.catalogue.support import (
    ELIGIBILITY_RULES,
    NOW,
    World,
    cik,
    issuer_record,
    make_world,
)

C = IndustryClassification
B = BusinessCategory
RULES = ELIGIBILITY_RULES


def inputs(
    sic: str | None,
    *,
    name: str = "Synthetic Materials Inc",
    entity: str | None = "operating",
    nominated: bool = False,
    excerpt: str | None = None,
) -> EligibilityInputs:
    return EligibilityInputs(
        issuer_id=UUID(int=1),
        cik="0000000001",
        conformed_name=name,
        sic=sic,
        sic_description=None,
        entity_type=entity,
        nominated=nominated,
        item1_excerpt=excerpt,
    )


def run(sic: str | None, **kwargs: object):  # type: ignore[no-untyped-def]
    return evaluate_rules(inputs(sic, **kwargs), RULES, spot_check_seed="seed")  # type: ignore[arg-type]


# --- SIC defaults -------------------------------------------------------------------------------

SIC_TABLE = [
    ("2800", C.review_required, B.unknown, "GENERIC_CHEMICALS_SIC"),
    ("2810", C.core, B.industrial_inorganic, "SIC_DEFAULT_CORE"),
    ("2820", C.core, B.plastics_resins_elastomers, "SIC_DEFAULT_CORE"),
    ("2821", C.core, B.plastics_resins_elastomers, "SIC_DEFAULT_CORE"),
    ("2840", C.review_required, B.soaps_detergents_cleaning, "CONSUMER_PRODUCTS_POSSIBLE"),
    ("2842", C.review_required, B.soaps_detergents_cleaning, "CONSUMER_PRODUCTS_POSSIBLE"),
    ("2844", C.review_required, B.personal_care_consumer, "CONSUMER_PRODUCTS_LIKELY"),
    ("2851", C.adjacent, B.paints_coatings, "SIC_DEFAULT_ADJACENT"),
    ("2860", C.core, B.industrial_organic, "SIC_DEFAULT_CORE"),
    ("2870", C.core, B.agricultural_chemicals, "SIC_DEFAULT_CORE"),
    ("2890", C.core, B.specialty_chemicals, "SIC_DEFAULT_CORE"),
    ("2891", C.core, B.adhesives_sealants, "SIC_DEFAULT_CORE"),
    ("2899", C.review_required, B.unknown, "SIC_NOT_IN_SEC_LIST"),
    ("2830", C.review_required, B.unknown, "SIC_NOT_IN_SEC_LIST"),
]


@pytest.mark.parametrize(("sic", "classification", "category", "code"), SIC_TABLE)
def test_sic_defaults(sic: str, classification: C, category: B, code: str) -> None:
    outcome = run(sic, name="Synthetic Materials Inc")
    assert (outcome.classification, outcome.business_category) == (classification, category)
    assert code in outcome.reason_codes
    assert outcome.auto_approved is (classification in (C.core, C.adjacent))


def test_every_in_range_sic_is_never_research_eligible_by_itself() -> None:
    eligible = {
        sic
        for sic in (str(n) for n in range(2800, 2900))
        if run(sic).classification in (C.core, C.adjacent)
    }
    assert eligible == {"2810", "2820", "2821", "2851", "2860", "2870", "2890", "2891"}


# --- hard rules ---------------------------------------------------------------------------------


@pytest.mark.parametrize("sic", ["2833", "2834", "2835", "2836"])
def test_hr_sic_pharma_excludes_the_pharma_sics(sic: str) -> None:
    outcome = run(sic)
    assert outcome.classification is C.excluded
    assert outcome.business_category is B.pharma_biotech_diagnostics
    assert outcome.reason_codes[0] == "HR_SIC_PHARMA"


def test_hr_non_operating_excludes_a_reported_non_operating_entity() -> None:
    outcome = run("2821", entity="other")
    assert (outcome.classification, outcome.business_category) == (
        C.excluded,
        B.non_operating_entity,
    )
    assert "HR_NON_OPERATING" in outcome.reason_codes


def test_a_missing_entity_type_is_ambiguous_not_an_exclusion() -> None:
    outcome = run("2821", entity=None)
    assert outcome.classification is C.review_required
    assert outcome.business_category is B.plastics_resins_elastomers
    assert "ENTITY_TYPE_UNKNOWN" in outcome.reason_codes
    trace = {t.rule_id: t.outcome for t in outcome.rule_trace}
    assert trace["HR_NON_OPERATING"] == "entity_type_missing"


def test_sic_missing_or_outside_the_range_is_review_required() -> None:
    assert run(None).classification is C.review_required
    assert "SIC_MISSING" in run(None).reason_codes
    outside = run("7372")
    assert (outside.classification, outside.business_category) == (C.review_required, B.unknown)
    assert "SIC_OUTSIDE_DISCOVERY_RANGE" in outside.reason_codes


# --- keyword signals ----------------------------------------------------------------------------

KEYWORD_TABLE = [
    ("Acme Pharmaceuticals Corp", "KW_PHARMA", C.review_required, None),
    ("Acme Biotechnology Inc", "KW_PHARMA", C.review_required, None),
    (
        "Acme Chemical Distributors Inc",
        "KW_DISTRIBUTOR",
        C.review_required,
        B.chemical_distribution,
    ),
    ("Acme Fragrance Holdings", "KW_CONSUMER", C.review_required, B.personal_care_consumer),
    ("Acme Industrial Gases Inc", "KW_INDUSTRIAL_GAS", C.core, B.industrial_gases),
    ("Acme Coatings Corp", "KW_COATINGS", C.core, B.paints_coatings),
    ("Acme Plastic Products Inc", "KW_CONVERTER", C.review_required, B.plastics_conversion),
    ("Acme Blank Check Corp", "KW_SHELL", C.review_required, None),
]


@pytest.mark.parametrize(("name", "code", "classification", "suggested"), KEYWORD_TABLE)
def test_keyword_signals_only_flag_or_suggest(
    name: str, code: str, classification: C, suggested: B | None
) -> None:
    outcome = run("2821", name=name)
    assert code in outcome.reason_codes
    assert outcome.classification is classification  # never excluded by a keyword
    assert outcome.business_category is B.plastics_resins_elastomers  # SIC default kept
    assert outcome.suggested_category is suggested


def test_keywords_match_at_a_word_start_only() -> None:
    assert "KW_PHARMA" not in run("2821", name="Nonpharmaceutical Resins Inc").reason_codes
    assert "KW_COATINGS" in run("2821", name="ACME COATINGS").reason_codes  # case-insensitive


def test_the_item1_excerpt_is_a_keyword_scope() -> None:
    outcome = run("2810", excerpt="We are a leading distributor of specialty products.")
    assert "KW_DISTRIBUTOR" in outcome.reason_codes and outcome.classification is C.review_required


def test_nomination_and_supplemental_reason_codes() -> None:
    assert "NOMINATED" in run("2821", nominated=True).reason_codes
    rules = replace(RULES, supplemental_sics=frozenset({"3089"}))
    outcome = evaluate_rules(inputs("3089"), rules, spot_check_seed="seed")
    assert (
        "SUPPLEMENTAL_SIC" in outcome.reason_codes and outcome.classification is C.review_required
    )


SUPPLEMENTAL_TABLE = [
    ("2990", B.unknown),
    ("3080", B.plastics_conversion),
    ("3081", B.plastics_conversion),
    ("3086", B.plastics_conversion),
    ("3089", B.plastics_conversion),
    ("5160", B.chemical_distribution),
]


@pytest.mark.parametrize(("sic", "category"), SUPPLEMENTAL_TABLE)
def test_a_supplemental_sic_issuer_is_always_sent_to_review(sic: str, category: B) -> None:
    """D-06: the SIC makes the issuer a candidate; only its own filing can make it eligible."""
    outcome = run(sic, name="Synthetic Materials Inc", excerpt="We manufacture specialty chemicals.")
    assert (outcome.classification, outcome.business_category) == (C.review_required, category)
    assert "SUPPLEMENTAL_SIC" in outcome.reason_codes and not outcome.auto_approved


def test_an_issuer_outside_every_discovery_sic_is_review_required_even_when_nominated() -> None:
    outcome = run("5200", nominated=True)  # e.g. a paint maker SEC lists under retail
    assert (outcome.classification, outcome.business_category) == (C.review_required, B.unknown)
    assert {"NOMINATED", REASON_SIC_OUTSIDE_RANGE} <= set(outcome.reason_codes)
    assert not outcome.auto_approved


def test_consumer_sics_stay_review_required_although_their_category_is_adjacent() -> None:
    """D-05 makes personal-care products adjacent, but never from the SIC code alone."""
    assert RULES.category_to_classification[B.personal_care_consumer] is C.adjacent
    for sic in ("2840", "2842", "2844"):
        outcome = run(sic)
        assert outcome.classification is C.review_required and not outcome.auto_approved


# --- spot check ---------------------------------------------------------------------------------


def test_spot_check_is_deterministic_and_close_to_ten_percent() -> None:
    ciks = [str(n).zfill(10) for n in range(1, 2001)]
    first = [c for c in ciks if spot_check_selected("run-a", c, Decimal("0.10"))]
    again = [c for c in ciks if spot_check_selected("run-a", c, Decimal("0.10"))]
    other = [c for c in ciks if spot_check_selected("run-b", c, Decimal("0.10"))]
    assert first == again
    assert first != other  # the seed (run id) changes the sample
    assert 150 <= len(first) <= 250
    assert not any(spot_check_selected("run-a", c, Decimal(0)) for c in ciks)
    assert all(spot_check_selected("run-a", c, Decimal(1)) for c in ciks)


def test_only_auto_approved_decisions_are_spot_checked() -> None:
    rules = replace(RULES, spot_check_fraction=Decimal(1))
    approved = evaluate_rules(inputs("2821"), rules, spot_check_seed="s")
    review = evaluate_rules(inputs("2800"), rules, spot_check_seed="s")
    assert approved.spot_check and "SPOT_CHECK" in approved.reason_codes
    assert approved.classification is C.core  # the sample keeps the decision
    assert not review.spot_check and "SPOT_CHECK" not in review.reason_codes


# --- service: append-only decisions ------------------------------------------------------------


def seeded(world: World, n: int = 1, **kwargs: object) -> UUID:
    rec = issuer_record(cik(n), **kwargs)  # type: ignore[arg-type]
    world.repo.save_issuer(rec)
    return rec.issuer_id


def test_evaluate_appends_once_and_returns_none_when_nothing_changes() -> None:
    world = make_world()
    issuer_id = seeded(world)
    first = world.eligibility.evaluate(issuer_id)
    assert first is not None and first.decision_basis is DecisionBasis.rule
    assert first.decided_by == f"system:rules@{RULES.version}" == "system:rules@1.2.0"
    assert {e.kind for e in first.evidence} == {"sic"}
    assert world.eligibility.evaluate(issuer_id) is None
    assert len(world.repo.list_decisions(issuer_id)) == 1
    rec = world.repo.get_issuer(issuer_id)
    assert (
        rec is not None
        and rec.classification is C.core
        and rec.current_decision_id == first.decision_id
    )


def test_a_changed_outcome_supersedes_the_previous_decision() -> None:
    world = make_world()
    issuer_id = seeded(world)
    first = world.eligibility.evaluate(issuer_id)
    rec = world.repo.get_issuer(issuer_id)
    assert rec is not None and first is not None
    world.repo.save_issuer(replace(rec, current_sic="2834"))
    second = world.eligibility.evaluate(issuer_id)
    assert second is not None and second.classification is C.excluded
    assert second.supersedes_decision_id == first.decision_id
    assert [d.decision_id for d in world.repo.list_decisions(issuer_id)] == [
        first.decision_id,
        second.decision_id,
    ]


def test_evaluate_rejects_another_rules_version_and_unknown_issuers() -> None:
    world = make_world()
    issuer_id = seeded(world)
    with pytest.raises(ToolInputError):
        world.eligibility.evaluate(issuer_id, rules_version="9.9.9")
    with pytest.raises(ToolInputError):
        world.eligibility.evaluate(UUID(int=77))


# --- manual decisions ---------------------------------------------------------------------------

RATIONALE = "Item 1 describes a coatings business, not resins."


def manual(issuer_id: UUID, **kwargs: object) -> ManualDecisionCommand:
    values: dict[str, object] = {
        "issuer_id": issuer_id,
        "classification": C.adjacent,
        "business_category": B.paints_coatings,
        "rationale": RATIONALE,
        "evidence": [EvidenceRef(kind="reviewer_note", note="10-K Item 1")],
        "reviewer": "alice",
    }
    values.update(kwargs)
    return ManualDecisionCommand(**values)  # type: ignore[arg-type]


def test_manual_decision_is_recorded_and_sticky() -> None:
    world = make_world()
    issuer_id = seeded(world)
    world.eligibility.evaluate(issuer_id)
    decision = world.eligibility.record_manual_decision(manual(issuer_id))
    assert (
        decision.decision_basis is DecisionBasis.manual and decision.decided_by == "reviewer:alice"
    )
    assert world.eligibility.evaluate(issuer_id) is None  # sticky
    rec = world.repo.get_issuer(issuer_id)
    assert rec is not None and rec.classification is C.adjacent


def test_manual_decision_validation() -> None:
    world = make_world()
    issuer_id = seeded(world)
    with pytest.raises(ValueError):
        manual(issuer_id, rationale="too short")
    with pytest.raises(ValueError):
        manual(issuer_id, evidence=[])
    strict = make_world(rules=replace(RULES, rationale_min_chars=60, evidence_min_items=2))
    strict_id = seeded(strict)
    with pytest.raises(ToolInputError):
        strict.eligibility.record_manual_decision(manual(strict_id))
    with pytest.raises(ToolInputError):
        world.eligibility.record_manual_decision(manual(UUID(int=99)))


def test_a_manual_decision_must_be_a_permitted_outcome_of_its_category() -> None:
    """D-03 (rules v1.2): the reviewer decides, within the outcomes the rules allow per category."""
    world = make_world()
    issuer_id = seeded(world)
    world.eligibility.evaluate(issuer_id)
    for classification, category in (
        (C.core, B.paints_coatings),  # coatings are adjacent
        (C.excluded, B.specialty_chemicals),  # a chemical category cannot be excluded
        (C.core, B.plastics_conversion),  # a converter is adjacent or excluded, never core
        (C.adjacent, B.retail),
        (C.review_required, B.specialty_chemicals),  # a review ends in one of three classes
    ):
        with pytest.raises(ToolInputError):
            world.eligibility.record_manual_decision(
                manual(issuer_id, classification=classification, business_category=category)
            )
    assert len(world.repo.list_decisions(issuer_id)) == 1  # nothing was recorded
    for classification, category in (
        (C.adjacent, B.agricultural_chemicals),  # a consumer or diversified business in a core category
        (C.adjacent, B.plastics_conversion),
        (C.excluded, B.plastics_conversion),
        (C.adjacent, B.personal_care_consumer),
        (C.excluded, B.diversified_limited_chemical),
    ):
        decision = world.eligibility.record_manual_decision(
            manual(issuer_id, classification=classification, business_category=category)
        )
        assert (decision.classification, decision.business_category) == (classification, category)


def test_import_rejects_an_outcome_the_rules_do_not_permit(tmp_path: Path) -> None:
    world, generic, _consumer, _resins = review_world()
    out = tmp_path / "review.csv"
    world.eligibility.export_review_queue(out)
    rows = read_csv(out)
    rows[0].update(
        decision_classification="core",
        decision_business_category="personal_care_consumer",
        rationale="A cosmetics maker cannot be a core chemical producer.",
        evidence_note="10-K Item 1",
    )
    summary = world.eligibility.import_reviews(write_csv(tmp_path / "bad.csv", rows), "alice")
    assert summary.imported == 0
    assert summary.errors == ["row 2: core is not a permitted outcome for personal_care_consumer"]
    assert len(world.repo.list_decisions(generic)) == 1


@pytest.mark.parametrize(
    "trigger", ["sic", "entity_type", "merged_into", "duplicate_of", "nomination"]
)
def test_material_change_reopens_a_manual_decision(trigger: str) -> None:
    world = make_world()
    issuer_id = seeded(world)
    world.eligibility.record_manual_decision(manual(issuer_id))
    rec = world.repo.get_issuer(issuer_id)
    assert rec is not None
    triggers: frozenset[str] = frozenset()
    if trigger == "sic":
        world.repo.save_issuer(replace(rec, current_sic="2860"))
    elif trigger == "entity_type":
        world.repo.save_issuer(replace(rec, entity_type="Operating Co"))
    elif trigger in ("merged_into", "duplicate_of"):
        other = seeded(world, 2)
        world.repo.save_relationship(
            RelationshipRecord(
                relationship_id=UUID(int=500),
                subject_issuer_id=issuer_id,
                object_issuer_id=other,
                relationship_type=RelationshipType(trigger),
                status=RelationshipStatus.confirmed,
                basis="manual",
                recorded_by="reviewer:bob",
                recorded_at=NOW + timedelta(days=1),
            )
        )
    else:
        world.repo.save_issuer(replace(rec, discovery_presence=DiscoveryPresence.nominated))
        triggers = frozenset({"nomination_added"})
    decision = world.eligibility.evaluate_issuer(issuer_id, triggers=triggers)
    assert decision is not None
    assert "MATERIAL_CHANGE" in decision.reason_codes
    if trigger == "entity_type":
        assert decision.classification is C.excluded  # hard rule still applies
    else:
        assert decision.classification is C.review_required


def test_a_proposed_relationship_is_not_a_material_change() -> None:
    world = make_world()
    issuer_id = seeded(world)
    world.eligibility.record_manual_decision(manual(issuer_id))
    other = seeded(world, 2)
    world.repo.save_relationship(
        RelationshipRecord(
            relationship_id=UUID(int=501),
            subject_issuer_id=issuer_id,
            object_issuer_id=other,
            relationship_type=RelationshipType.merged_into,
            status=RelationshipStatus.proposed,
            basis="detected",
            recorded_by="system",
            recorded_at=NOW + timedelta(days=1),
        )
    )
    assert world.eligibility.evaluate(issuer_id) is None


# --- review CSV ---------------------------------------------------------------------------------


def read_csv(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(REVIEW_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    return path


def review_world() -> tuple[World, UUID, UUID, UUID]:
    world = make_world(rules=replace(RULES, spot_check_fraction=Decimal(1)))
    generic = seeded(world, 1, current_sic="2800", current_name="Generic Chemicals Co")
    consumer = seeded(world, 2, current_sic="2844", current_name="Beauty Labs Inc")
    resins = seeded(world, 3, current_sic="2821", current_name="Resins Inc")
    for issuer_id in (generic, consumer, resins):
        world.eligibility.evaluate(issuer_id)
    return world, generic, consumer, resins


def test_export_lists_review_required_and_spot_checked_issuers(tmp_path: Path) -> None:
    world, _generic, _consumer, _resins = review_world()
    out = tmp_path / "reviews" / "review.csv"
    assert world.eligibility.export_review_queue(out) == 3
    rows = read_csv(out)
    assert list(rows[0]) == list(REVIEW_COLUMNS)
    assert [(r["cik"], r["spot_check"]) for r in rows] == [
        (cik(1), "false"),
        (cik(2), "false"),
        (cik(3), "true"),
    ]
    assert rows[1]["suggested_category"] == "personal_care_consumer"
    assert "CONSUMER_PRODUCTS_LIKELY" in rows[1]["reason_codes"]
    assert world.eligibility.export_review_queue(out, include_spot_check=False) == 2


def test_import_is_one_transaction_all_or_nothing_and_idempotent(tmp_path: Path) -> None:
    world, generic, consumer, _resins = review_world()
    out = tmp_path / "review.csv"
    world.eligibility.export_review_queue(out)
    rows = read_csv(out)
    rows[0].update(
        decision_classification="core",
        decision_business_category="specialty_chemicals",
        rationale="Specialty additives per 10-K Item 1 review.",
        evidence_note="10-K 2025",
    )
    rows[1].update(
        decision_classification="excluded",
        decision_business_category="retail",
        rationale="short",
        evidence_note="",
    )  # invalid row
    bad = write_csv(tmp_path / "bad.csv", rows)
    summary = world.eligibility.import_reviews(bad, "alice")
    assert summary.imported == 0 and len(summary.errors) == 1 and "row 3" in summary.errors[0]
    assert len(world.repo.list_decisions(generic)) == 1  # nothing written

    rows[1].update(rationale="Retail beauty products, not chemicals.", evidence_note="10-K Item 1")
    good = write_csv(tmp_path / "good.csv", rows)
    summary = world.eligibility.import_reviews(good, "alice")
    assert (summary.rows_read, summary.imported, summary.skipped, summary.errors) == (3, 2, 1, [])
    rec = world.repo.get_issuer(consumer)
    assert (
        rec is not None and rec.classification is C.excluded and rec.business_category is B.retail
    )
    latest = world.repo.list_decisions(generic)[-1]
    assert latest.decision_basis is DecisionBasis.manual and latest.decided_by == "reviewer:alice"

    again = world.eligibility.import_reviews(good, "alice")
    assert (again.imported, again.skipped) == (0, 3)
    assert len(world.repo.list_decisions(generic)) == 2


def test_a_corrected_evidence_note_is_imported_as_a_new_decision(tmp_path: Path) -> None:
    """Same classification, category and rationale, better evidence: the record must carry it."""
    world, generic, _consumer, _resins = review_world()
    out = tmp_path / "review.csv"
    world.eligibility.export_review_queue(out, include_spot_check=False)
    rows = read_csv(out)[:1]
    rows[0].update(
        decision_classification="core",
        decision_business_category="specialty_chemicals",
        rationale="Specialty additives per 10-K Item 1 review.",
        evidence_note='SEC 10-K, Item 1: "We are a leading global company with a broad portfolio."',
    )
    assert world.eligibility.import_reviews(write_csv(tmp_path / "v1.csv", rows), "alice").imported == 1
    first = world.repo.list_decisions(generic)[-1]
    rows[0]["evidence_note"] = 'SEC 10-K, Item 1: "We manufacture surfactants and defoamers at three plants."'
    summary = world.eligibility.import_reviews(write_csv(tmp_path / "v2.csv", rows), "alice")
    assert (summary.imported, summary.skipped) == (1, 0)
    latest = world.repo.list_decisions(generic)[-1]
    assert latest.supersedes_decision_id == first.decision_id
    assert (latest.classification, latest.business_category, latest.rationale) == (
        first.classification, first.business_category, first.rationale,
    )
    assert [e.note for e in latest.evidence] == [rows[0]["evidence_note"]]
    again = world.eligibility.import_reviews(write_csv(tmp_path / "v2.csv", rows), "alice")
    assert (again.imported, again.skipped) == (0, 1)  # unchanged evidence: still idempotent


def test_import_rejects_unknown_ciks_values_and_duplicates(tmp_path: Path) -> None:
    world, *_ = review_world()
    base = dict.fromkeys(REVIEW_COLUMNS, "")
    rows = [
        {
            **base,
            "cik": "999999",
            "decision_classification": "core",
            "decision_business_category": "specialty_chemicals",
            "rationale": "A rationale that is long enough.",
            "evidence_note": "note",
        },
        {
            **base,
            "cik": cik(1),
            "decision_classification": "maybe",
            "decision_business_category": "specialty_chemicals",
            "rationale": "A rationale that is long enough.",
            "evidence_note": "note",
        },
        {
            **base,
            "cik": cik(2),
            "decision_classification": "core",
            "decision_business_category": "not_a_category",
            "rationale": "A rationale that is long enough.",
            "evidence_note": "note",
        },
        {
            **base,
            "cik": "abc",
            "decision_classification": "core",
            "decision_business_category": "specialty_chemicals",
            "rationale": "A rationale that is long enough.",
            "evidence_note": "note",
        },
    ]
    summary = world.eligibility.import_reviews(write_csv(tmp_path / "x.csv", rows), "bob")
    assert summary.imported == 0 and len(summary.errors) == 4
    missing = tmp_path / "missing_columns.csv"
    missing.write_text("cik,name\n0000000001,x\n", encoding="utf-8")
    assert world.eligibility.import_reviews(missing, "bob").errors
    with pytest.raises(ToolInputError):
        world.eligibility.import_reviews(tmp_path / "does_not_exist.csv", "bob")
