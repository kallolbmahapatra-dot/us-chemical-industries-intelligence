"""Concept-group configuration (H §10.4; ``config/concept_groups.v1.0.yaml``).

Guarantees: the YAML is validated into ``cii.contracts.facts.ConceptGroups``; every group has a
non-empty precedence list and no tag appears twice within a group. ``default_projection`` is the
H §10.3 projection set (every precedence and variant tag of every group under the default
taxonomy, plus the ``cover_facts`` dei tags).

It does not decide which tags an issuer actually uses (the M4 concept-coverage report does) and it
never substitutes a variant for a precedence tag (``FactSelector`` warns ``CONCEPT_VARIANT_USED``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from cii.config import ConfigurationError
from cii.contracts.facts import ConceptGroup, ConceptGroups, ConceptProjection

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONCEPT_GROUPS_PATH = REPOSITORY_ROOT / "config" / "concept_groups.v1.0.yaml"


def load_concept_groups(path: Path | None = None) -> ConceptGroups:
    """Read and validate the concept-group spec (default ``config/concept_groups.v1.0.yaml``)."""
    source = path or DEFAULT_CONCEPT_GROUPS_PATH
    raw: Any = None
    readable = True
    try:
        raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        readable = False
    if not readable:
        raise ConfigurationError(f"cannot read the concept-group spec {source.name}")
    return concept_groups_from_mapping(raw)


def concept_groups_from_mapping(raw: Any) -> ConceptGroups:
    groups: ConceptGroups | None = None
    try:
        groups = ConceptGroups.model_validate(raw)
    except ValidationError:
        groups = None
    if groups is None:
        raise ConfigurationError("invalid concept-group spec")
    for name, group in groups.groups.items():
        tags = [*group.precedence, *group.variants]
        if len(set(tags)) != len(tags):
            raise ConfigurationError(f"concept group {name!r} lists a tag twice")
    return groups


def default_projection(groups: ConceptGroups) -> ConceptProjection:
    """H §10.3: the ``taxonomy -> tags`` set projected from Company Facts."""
    tags: dict[str, list[str]] = {}
    for group in groups.groups.values():
        bucket = tags.setdefault(groups.default_taxonomy, [])
        for tag in (*group.precedence, *group.variants):
            if tag not in bucket:
                bucket.append(tag)
    for cover in groups.cover_facts:
        bucket = tags.setdefault(cover.taxonomy, [])
        if cover.tag not in bucket:
            bucket.append(cover.tag)
    return ConceptProjection(version=groups.version, tags=tags)


def tag_rank(group: ConceptGroup, tag: str) -> int:
    """Precedence tags first in list order, then variants in list order (H §10.6 ``tag_rank``)."""
    if tag in group.precedence:
        return group.precedence.index(tag)
    if tag in group.variants:
        return len(group.precedence) + group.variants.index(tag)
    return len(group.precedence) + len(group.variants)


__all__ = [
    "DEFAULT_CONCEPT_GROUPS_PATH",
    "concept_groups_from_mapping",
    "default_projection",
    "load_concept_groups",
    "tag_rank",
]
