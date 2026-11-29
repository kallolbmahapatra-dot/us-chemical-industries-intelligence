"""Rule-file loading (ADR-0007, ADR-0015) and G §4.2 name normalization."""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

import pytest
import yaml

from cii.catalogue.normalize import core_name_tokens, normalized_name, text_tokens
from cii.catalogue.rules import (
    BASELINE_ELIGIBILITY_RULES_PATH,
    DEFAULT_AVAILABILITY_RULES_PATH,
    DEFAULT_ELIGIBILITY_RULES_PATH,
    availability_rules_from_mapping,
    eligibility_rules_from_mapping,
    load_availability_rules,
    load_eligibility_rules,
    load_nominations,
)
from cii.config import ConfigurationError
from cii.contracts.enums import BusinessCategory, IndustryClassification


def raw(path: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def test_eligibility_rules_are_read_from_the_current_file() -> None:
    rules = load_eligibility_rules()
    assert rules.version == "1.2.0" and rules.decided_by == "system:rules@1.2.0"
    assert (rules.sic_from, rules.sic_to) == (2800, 2899)
    assert rules.hard_exclusions == frozenset({"2833", "2834", "2835", "2836"})
    assert rules.spot_check_fraction == Decimal("0.10")
    assert rules.sic_in_range("2821") and not rules.sic_in_range("2834")
    assert not rules.sic_in_range("3089") and not rules.sic_in_range(None)
    assert rules.is_discovery_candidate("2899")
    # D-06: the supplemental SICs are discovered, pharmaceuticals and unrelated SICs are not
    assert rules.supplemental_sics == frozenset({"2990", "3080", "3081", "3086", "3089", "5160"})
    assert all(rules.is_discovery_candidate(sic) for sic in rules.supplemental_sics)
    assert not rules.is_discovery_candidate("2834") and not rules.is_discovery_candidate("5200")
    assert rules.nominations_file == "config/issuer_nominations.v1.csv"


def test_the_sealed_proposal_still_loads_and_is_the_baseline() -> None:
    baseline = load_eligibility_rules(BASELINE_ELIGIBILITY_RULES_PATH)
    current = load_eligibility_rules()
    assert baseline.version == "1.1.0-proposed" and baseline.supplemental_sics == frozenset()
    assert baseline.manual_review_outcomes is None  # v1.1 does not restrict manual decisions
    assert baseline.manual_outcome_allowed(BusinessCategory.retail, IndustryClassification.core)
    assert raw(DEFAULT_ELIGIBILITY_RULES_PATH)["baseline_reference"].startswith(
        "config/eligibility_rules.v1.1.proposed.yaml@"
    )
    # v1.2 changes scope and review outcomes, not the engine: the same range, hard rules, keyword
    # signals, auto-approval requirements, manual-decision rules and SIC defaults inside the range.
    for field in (
        "sic_from", "sic_to", "hard_exclusions", "hard_rules", "keyword_scope", "keyword_signals",
        "spot_check_fraction", "rationale_min_chars", "evidence_min_items", "sticky_manual",
        "material_change_triggers", "domicile_rule_version", "reason_codes", "other_in_range",
    ):
        assert getattr(current, field) == getattr(baseline, field), field
    for sic, default in baseline.sic_defaults.items():
        assert current.sic_defaults[sic].business_category is default.business_category, sic
        assert current.sic_defaults[sic].default is default.default, sic


def test_a_supplemental_sic_is_a_candidate_but_never_a_research_class_by_itself() -> None:
    rules = load_eligibility_rules()
    for sic in rules.supplemental_sics:
        default = rules.sic_default(sic)
        assert default is not None and default.default is IndustryClassification.review_required, sic
    assert rules.sic_default("3089").business_category is BusinessCategory.plastics_conversion  # type: ignore[union-attr]
    assert rules.sic_default("5160").business_category is BusinessCategory.chemical_distribution  # type: ignore[union-attr]
    assert rules.sic_default("5200") is None  # outside every range: only a nomination reaches it


def test_manual_review_outcomes_cover_every_category_and_keep_three_final_classes() -> None:
    rules = load_eligibility_rules()
    outcomes = rules.manual_review_outcomes
    assert outcomes is not None and set(outcomes) == set(BusinessCategory)
    core, adjacent, excluded = (
        IndustryClassification.core, IndustryClassification.adjacent, IndustryClassification.excluded,
    )
    # a core category may be adjacent (a diversified or consumer business), never excluded
    assert outcomes[BusinessCategory.specialty_chemicals] == (core, adjacent)
    assert rules.manual_outcome_allowed(BusinessCategory.agricultural_chemicals, adjacent)
    assert not rules.manual_outcome_allowed(BusinessCategory.agricultural_chemicals, excluded)
    # D-05: consumer chemical products are adjacent; a converter is adjacent or excluded on review
    assert outcomes[BusinessCategory.personal_care_consumer] == (adjacent,)
    assert outcomes[BusinessCategory.plastics_conversion] == (adjacent, excluded)
    assert not rules.manual_outcome_allowed(BusinessCategory.plastics_conversion, core)
    assert outcomes[BusinessCategory.diversified_limited_chemical] == (excluded,)
    assert outcomes[BusinessCategory.unknown] == (IndustryClassification.review_required,)
    # the default mapping (the only outcome a rule decides) is one of the permitted outcomes
    for category, default in rules.category_to_classification.items():
        if default is not IndustryClassification.review_required:
            assert rules.manual_outcome_allowed(category, default), category
    incomplete = raw(DEFAULT_ELIGIBILITY_RULES_PATH)
    del incomplete["manual_review_outcomes"]["retail"]
    with pytest.raises(ConfigurationError):
        eligibility_rules_from_mapping(incomplete)


_NOMINATION_HEADER = "cik,name,sec_sic,rationale,evidence_accession,evidence_url,evidence_quote,reviewer,date\n"


def _nominations(tmp_path: Any, body: str) -> Any:
    path = tmp_path / "config" / "issuer_nominations.v1.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_NOMINATION_HEADER + body, encoding="utf-8")
    return tmp_path


def test_nominations_are_loaded_with_their_evidence(tmp_path: Any) -> None:
    rules = load_eligibility_rules()
    root = _nominations(
        tmp_path,
        "89800,Synthetic Paint Co,5200,Makes paint,0000089800-26-000008,https://www.sec.gov/x,A quoted passage,cii-operator,2026-11-28\n",
    )
    (nomination,) = load_nominations(rules, root=root)
    assert nomination.cik == "0000089800" and nomination.sec_sic == "5200"
    assert nomination.reviewer == "cii-operator" and nomination.evidence_quote == "A quoted passage"
    assert load_nominations(rules, root=tmp_path / "nowhere") == ()  # no file: no nominations
    assert load_nominations(load_eligibility_rules(BASELINE_ELIGIBILITY_RULES_PATH)) == ()


@pytest.mark.parametrize(
    "body",
    [
        "x1,Name,5200,Why,acc,https://www.sec.gov/x,Quote,op,2026-11-28\n",  # not a CIK
        "1,Name,5200,,acc,https://www.sec.gov/x,Quote,op,2026-11-28\n",  # no rationale
        "1,Name,5200,Why,acc,,Quote,op,2026-11-28\n",  # no evidence URL
        "1,Name,5200,Why,acc,https://www.sec.gov/x,,op,2026-11-28\n",  # no quote
        "1,A,5200,Why,acc,https://www.sec.gov/x,Q,op,d\n01,B,5200,Why,acc,https://www.sec.gov/x,Q,op,d\n",  # twice
    ],
)
def test_an_untraceable_nomination_fails_loudly(tmp_path: Any, body: str) -> None:
    with pytest.raises(ConfigurationError):
        load_nominations(load_eligibility_rules(), root=_nominations(tmp_path, body))


def test_a_nominations_file_without_the_required_columns_fails_loudly(tmp_path: Any) -> None:
    path = tmp_path / "config" / "issuer_nominations.v1.csv"
    path.parent.mkdir(parents=True)
    path.write_text("cik,name\n1,Name\n", encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_nominations(load_eligibility_rules(), root=tmp_path)


def test_unknown_hard_rules_or_keyword_effects_fail_loudly() -> None:
    base = raw(DEFAULT_ELIGIBILITY_RULES_PATH)
    extra_rule = copy.deepcopy(base)
    extra_rule["hard_rules"].append(
        {
            "id": "HR_NEW",
            "when": "x",
            "then": {"classification": "excluded", "business_category": "retail"},
        }
    )
    with pytest.raises(ConfigurationError):
        eligibility_rules_from_mapping(extra_rule)
    bad_effect = copy.deepcopy(base)
    bad_effect["keyword_signals"]["signals"][0]["effect"] = "exclude"
    with pytest.raises(ConfigurationError):
        eligibility_rules_from_mapping(bad_effect)
    changed_requirements = copy.deepcopy(base)
    changed_requirements["auto_approval"]["requires"] = ["anything"]
    with pytest.raises(ConfigurationError):
        eligibility_rules_from_mapping(changed_requirements)


def test_availability_rules_are_read_from_the_file() -> None:
    rules = load_availability_rules()
    assert rules.version == "1.1.0" and rules.timezone == "America/New_York"
    assert rules.window_start_offset_days == 364 and rules.stale_after_hours == 48
    assert rules.active_if_periodic_within_dates == 548
    assert rules.deadlines_days["10-Q"]["accelerated"] == 40
    assert len(rules.required_groups) + len(rules.optional_groups) == 21
    assert "NT 10-K/A" in rules.tracked_forms and "4" not in rules.tracked_forms
    assert rules.business_calendar_path.name == "edgar_business_calendar.v1.0.yaml"
    broken = raw(DEFAULT_AVAILABILITY_RULES_PATH)
    del broken["window"]
    with pytest.raises(ConfigurationError):
        availability_rules_from_mapping(broken)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Alpha Polymers, Inc.", "ALPHA POLYMERS INC"),
        ("Alpha Polymers Incorporated /DE/", "ALPHA POLYMERS INC"),
        ("Smith & Jones Chemical Company", "SMITH AND JONES CHEMICAL CO"),
        ("Beta Holdings Public Limited Company", "BETA HOLDINGS PLC"),
        ("Gamma N.V.", "GAMMA NV"),
        ("Delta Chemie A.G.", "DELTA CHEMIE AG"),
        ("Epsilon L.L.C.", "EPSILON LLC"),
        ("Zeta Partners Limited Partnership", "ZETA PARTNERS LP"),
        ("Eta-Theta  Resins Corporation", "ETA THETA RESINS CORP"),
    ],
)
def test_normalized_name(name: str, expected: str) -> None:
    assert normalized_name(name) == expected


def test_core_tokens_drop_suffixes_and_a_leading_the() -> None:
    assert core_name_tokens("The Norden Chemical Company") == ("NORDEN", "CHEMICAL")
    assert core_name_tokens("Gamma N.V.") == ("GAMMA",)
    assert text_tokens("A&B's resin") == [
        ("A", 0, 1),
        ("AND", 1, 2),
        ("BS", 2, 5),
        ("RESIN", 6, 11),
    ]
