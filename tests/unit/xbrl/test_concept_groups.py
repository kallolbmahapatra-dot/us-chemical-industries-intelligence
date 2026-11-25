"""Concept-group configuration (H §10.4)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
import yaml

from cii.config import ConfigurationError
from cii.xbrl.concept_groups import (
    DEFAULT_CONCEPT_GROUPS_PATH,
    concept_groups_from_mapping,
    default_projection,
    load_concept_groups,
    tag_rank,
)


def raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(DEFAULT_CONCEPT_GROUPS_PATH.read_text(encoding="utf-8"))
    return data


def test_the_spec_loads_with_all_21_groups() -> None:
    groups = load_concept_groups()
    assert groups.default_taxonomy == "us-gaap" and groups.dimensionless_only
    assert len(groups.groups) == 21
    assert groups.groups["net_income"].variants == ["ProfitLoss"]


def test_default_projection_contains_every_group_tag_and_the_cover_facts() -> None:
    groups = load_concept_groups()
    projection = default_projection(groups)
    assert projection.version == groups.version
    assert "Revenues" in projection.tags["us-gaap"] and "ProfitLoss" in projection.tags["us-gaap"]
    assert projection.tags["dei"] == ["EntityCommonStockSharesOutstanding", "EntityPublicFloat"]
    assert len(projection.tags["us-gaap"]) == len(set(projection.tags["us-gaap"]))


def test_tag_rank_puts_precedence_before_variants() -> None:
    group = load_concept_groups().groups["cost_of_revenue"]
    ranks = [tag_rank(group, t) for t in (*group.precedence, *group.variants)]
    assert ranks == sorted(ranks) == list(range(4))
    assert tag_rank(group, "Unknown") == 4


def test_a_tag_listed_twice_in_one_group_is_rejected() -> None:
    data = copy.deepcopy(raw())
    data["groups"]["revenue"]["variants"] = ["Revenues"]
    with pytest.raises(ConfigurationError):
        concept_groups_from_mapping(data)


def test_an_empty_precedence_list_is_rejected() -> None:
    data = copy.deepcopy(raw())
    data["groups"]["revenue"]["precedence"] = []
    with pytest.raises(ConfigurationError):
        concept_groups_from_mapping(data)
