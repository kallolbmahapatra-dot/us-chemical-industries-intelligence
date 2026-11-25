"""Rule-file loading (ADR-0007, ADR-0015) and G §4.2 name normalization."""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

import pytest
import yaml

from cii.catalogue.normalize import core_name_tokens, normalized_name, text_tokens
from cii.catalogue.rules import (
    DEFAULT_AVAILABILITY_RULES_PATH,
    DEFAULT_ELIGIBILITY_RULES_PATH,
    availability_rules_from_mapping,
    eligibility_rules_from_mapping,
    load_availability_rules,
    load_eligibility_rules,
)
from cii.config import ConfigurationError


def raw(path: Any) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def test_eligibility_rules_are_read_from_the_proposed_file() -> None:
    rules = load_eligibility_rules()
    assert rules.version == "1.1.0-proposed" and rules.decided_by == "system:rules@1.1.0-proposed"
    assert (rules.sic_from, rules.sic_to) == (2800, 2899)
    assert rules.hard_exclusions == frozenset({"2833", "2834", "2835", "2836"})
    assert rules.spot_check_fraction == Decimal("0.10")
    assert rules.sic_in_range("2821") and not rules.sic_in_range("2834")
    assert not rules.sic_in_range("3089") and not rules.sic_in_range(None)
    assert rules.is_discovery_candidate("2899")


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
