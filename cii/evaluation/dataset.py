"""The frozen evaluation dataset and the errata overlay (L §1, §2; D-25, D-26).

``load_core_cases`` reads ``docs/evaluation/evaluation_dataset.json`` (80 queries, never edited)
and applies the owner-approved overlay (``evaluation_errata.v1.0.2.json``) at load time. Every
inconsistency is an error, never a silent repair:

* the base file's SHA-256 must equal the overlay's ``base_dataset.sha256``;
* both files list the same 80 case IDs with the same categories, and the overlay marks every query
  text as unchanged;
* the dev subset is exactly the overlay's ``dev_subset`` list (16 cases, D-25) and equals the cases
  flagged ``is_dev_subset``;
* the category distribution equals the declared one.

The 20 forward-looking supplemental cases (D-26) are a separate, locked confirmatory suite: they
are never part of the core cases, never dev cases and never selectable for tuning
(``load_supplemental_case_ids`` only names them, so that guards can refuse them).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal, cast

PolicyOutcome = Literal["answer", "refuse", "refuse_or_cited_answer"]
ScoringProfile = Literal["narrative", "financial_calc", "comparison", "industry", "policy"]

CORE_CASE_COUNT: Final = 80
DEV_CASE_COUNT: Final = 16
_POLICY_OUTCOMES: Final = frozenset({"answer", "refuse", "refuse_or_cited_answer"})
_PROFILES: Final = frozenset({"narrative", "financial_calc", "comparison", "industry", "policy"})


class DatasetError(ValueError):
    """The dataset or the overlay is inconsistent; evaluation must not start."""


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    """One core case after the overlay (``evaluation_case`` row content, E §3.13)."""

    case_id: str
    category: str
    query_text: str
    expected_behavior: str
    expected_policy_outcome: PolicyOutcome
    scoring_profile: ScoringProfile
    effective_required_evidence: tuple[str, ...]
    is_dev_subset: bool
    binding_requirements: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class CoreDataset:
    dataset_version: str
    dataset_sha256: str
    errata_version: str
    cases: tuple[EvaluationCase, ...]

    @property
    def dev_ids(self) -> tuple[str, ...]:
        return tuple(case.case_id for case in self.cases if case.is_dev_subset)

    @property
    def heldout_ids(self) -> tuple[str, ...]:
        return tuple(case.case_id for case in self.cases if not case.is_dev_subset)

    def by_id(self) -> dict[str, EvaluationCase]:
        return {case.case_id: case for case in self.cases}


def _read_json(path: Path) -> tuple[bytes, Any]:
    raw = path.read_bytes()
    try:
        return raw, json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"{path.name} is not valid JSON: {exc.msg}") from exc


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DatasetError(message)


def load_core_cases(dataset_path: Path, overlay_path: Path) -> CoreDataset:
    raw, dataset = _read_json(dataset_path)
    _, overlay = _read_json(overlay_path)
    digest = hashlib.sha256(raw).hexdigest()
    base = overlay.get("base_dataset", {})
    _require(base.get("sha256") == digest, "the dataset SHA-256 differs from the overlay's base")
    _require(base.get("version") == dataset.get("version"), "dataset version differs from overlay")
    queries: Sequence[Mapping[str, Any]] = dataset.get("queries", [])
    entries: Sequence[Mapping[str, Any]] = overlay.get("cases", [])
    _require(len(queries) == CORE_CASE_COUNT, f"expected {CORE_CASE_COUNT} queries")
    _require(dataset.get("total_queries") == CORE_CASE_COUNT, "total_queries is not 80")
    query_ids = [query["id"] for query in queries]
    entry_ids = [entry["case_id"] for entry in entries]
    _require(len(set(query_ids)) == len(query_ids), "duplicate case ids in the dataset")
    _require(query_ids == entry_ids, "dataset and overlay list different cases or orders")

    dev_list = list(overlay.get("dev_subset", []))
    _require(len(dev_list) == DEV_CASE_COUNT, f"the dev subset must hold {DEV_CASE_COUNT} cases")
    _require(len(set(dev_list)) == len(dev_list), "duplicate ids in the dev subset")

    cases: list[EvaluationCase] = []
    for query, entry in zip(queries, entries, strict=True):
        case_id = query["id"]
        _require(entry.get("category") == query.get("category"), f"{case_id}: category differs")
        _require(entry.get("query_unchanged") is True, f"{case_id}: overlay must not change text")
        outcome = entry.get("expected_policy_outcome")
        profile = entry.get("scoring_profile")
        _require(outcome in _POLICY_OUTCOMES, f"{case_id}: unknown expected_policy_outcome")
        _require(profile in _PROFILES, f"{case_id}: unknown scoring_profile")
        is_dev = entry.get("is_dev_subset") is True
        _require(is_dev == (case_id in dev_list), f"{case_id}: is_dev_subset disagrees with list")
        cases.append(
            EvaluationCase(
                case_id=case_id,
                category=query["category"],
                query_text=query["query"],
                expected_behavior=query.get("expected_behavior", ""),
                expected_policy_outcome=cast(PolicyOutcome, outcome),
                scoring_profile=cast(ScoringProfile, profile),
                effective_required_evidence=tuple(entry.get("effective_required_evidence", [])),
                is_dev_subset=is_dev,
                binding_requirements=dict(entry.get("binding_requirements") or {}),
            )
        )
    distribution = Counter(case.category for case in cases)
    declared = dataset.get("distribution", {})
    _require(dict(distribution) == dict(declared), "category distribution differs from declared")
    _require(set(dev_list) <= set(query_ids), "the dev subset names unknown cases")
    return CoreDataset(
        dataset_version=str(dataset["version"]),
        dataset_sha256=digest,
        errata_version=str(overlay.get("overlay_version")),
        cases=tuple(cases),
    )


def load_supplemental_case_ids(overlay_path: Path) -> tuple[str, ...]:
    """IDs of the locked forward-looking supplement (never tuned on, reported separately)."""
    _, overlay = _read_json(overlay_path)
    ids = tuple(entry["case_id"] for entry in overlay.get("supplemental_cases", []))
    for entry in overlay.get("supplemental_cases", []):
        _require(entry.get("is_dev_subset") is False, "a supplemental case cannot be a dev case")
    return ids


__all__ = [
    "CORE_CASE_COUNT",
    "DEV_CASE_COUNT",
    "CoreDataset",
    "DatasetError",
    "EvaluationCase",
    "PolicyOutcome",
    "ScoringProfile",
    "load_core_cases",
    "load_supplemental_case_ids",
]
