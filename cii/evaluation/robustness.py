"""Custody and partition controls of the 220-case robustness suite (owner decision QU-D-11).

Owner decision (``docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md``): create the 220-case
suite with the proposed allocation **28 dev-seeded / 60 seedless development / 132 seedless
final**, preserve partition isolation, keep it separate from the 80-case core M8 evaluation, and
neither add nor weaken M8 exit criteria. The detailed rules come from the question-understanding
proposal (``ROBUSTNESS_EVALUATION_PLAN.md`` §4-§6, PR #6; still a proposal except for QU-D-11).

What this module enforces (the suite content itself does not exist yet: it needs catalogue roles
from M2/M5, an author, a reviewer and a custodian who does not implement the layer, QU-D-17):

* the planned allocation per category, tier and partition (§6); a category may be **reduced** and
  reported, never padded (§4.3);
* tier D cases are dev-partition variants of one of the **16 dev** cases only, in categories 1-4,
  at most one variant per seed per variant set; tier S cases are independent (no seed);
* rule H1: no case names or seeds a held-out or supplemental case id, and no rendered text
  contains the (whitespace- and case-normalized) wording of a held-out or supplemental query
  when those texts are supplied. Paraphrase cannot be detected mechanically: the reviewer's
  check for every case (§4.3) remains required;
* rules H3/H4: the final partition runs only when its bytes hash to the committed SHA-256 and an
  agent freeze is recorded, exactly once; a later run is labelled *post-exposure*;
* rule H7: robustness results are never pooled with the core 80 or the supplemental 20;
* QU-D-02: the multi-turn categories need conversational context, which stays OFF by default;
  with the flag off they are reported as "not applicable — feature not enabled", not as failures.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal
from uuid import UUID

from cii.evaluation.dataset import assert_dev_case_ids

Tier = Literal["D", "S"]
Partition = Literal["dev", "final"]

PLANNED_TOTALS: Final[Mapping[str, int]] = {"D": 28, "S_dev": 60, "S_final": 132}
SUITE_TOTAL: Final = 220

# Category prefix -> (tier D, S dev, S final), ROBUSTNESS_EVALUATION_PLAN.md §6.
PLANNED_ALLOCATION: Final[Mapping[str, tuple[int, int, int]]] = {
    "TYP": (8, 4, 12),
    "PAR": (12, 6, 12),
    "ABB": (4, 4, 8),
    "ELB": (4, 2, 6),
    "AMI": (0, 6, 14),
    "AMP": (0, 5, 11),
    "MET": (0, 8, 16),
    "CMP": (0, 5, 11),
    "MTF": (0, 6, 14),
    "CTX": (0, 4, 8),
    "OOD": (0, 4, 8),
    "INJ": (0, 6, 12),
}
CONTEXT_CATEGORIES: Final = frozenset({"MTF", "CTX"})
_CASE_REF = re.compile(r"CII-US-\d{3}")
_CASE_ID = re.compile(r"^CII-QR-(?P<cat>[A-Z]{3})-\d{3}$")
_MIN_FORBIDDEN_CHARS = 20  # shorter strings would match ordinary phrases


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


class RobustnessSuiteError(ValueError):
    """The suite or a run request breaks a QU-D-11 custody or partition rule."""


@dataclass(frozen=True, slots=True)
class RobustnessCase:
    """The fields of a suite record (§4.4) that the custody rules read."""

    case_id: str
    category: str
    tier: Tier
    partition: Partition
    seed_case_id: str | None
    wording_source: str
    variant_set: str
    texts: tuple[str, ...]  # rendered turn texts and notes: scanned for case references (H1)


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise RobustnessSuiteError(message)


def planned_totals() -> dict[str, int]:
    d = sum(v[0] for v in PLANNED_ALLOCATION.values())
    s_dev = sum(v[1] for v in PLANNED_ALLOCATION.values())
    s_final = sum(v[2] for v in PLANNED_ALLOCATION.values())
    return {"D": d, "S_dev": s_dev, "S_final": s_final}


def validate_cases(
    cases: Sequence[RobustnessCase],
    *,
    core_dev_ids: Sequence[str],
    core_heldout_ids: Sequence[str],
    supplemental_ids: Sequence[str],
    forbidden_texts: Sequence[str] = (),
) -> dict[str, dict[str, int]]:
    """Check every custody rule a file can show; return the counts per category and bucket."""
    # forbidden_texts: query texts of the held-out and supplemental cases (rule H1, verbatim).
    assert_dev_case_ids(core_dev_ids)
    dev = set(core_dev_ids)
    forbidden = set(core_heldout_ids) | set(supplemental_ids)
    _check(not dev & forbidden, "the core dev subset overlaps held-out or supplemental ids")
    wording = [_norm(t) for t in forbidden_texts if len(_norm(t)) >= _MIN_FORBIDDEN_CHARS]
    ids = [case.case_id for case in cases]
    _check(len(set(ids)) == len(ids), "duplicate robustness case ids")
    seeds_per_set: Counter[tuple[str, str]] = Counter()
    counts: dict[str, Counter[str]] = {}
    for case in cases:
        match = _CASE_ID.match(case.case_id)
        _check(match is not None, f"{case.case_id}: id must look like CII-QR-<CAT>-NNN")
        assert match is not None
        _check(match["cat"] == case.category, f"{case.case_id}: id prefix differs from category")
        _check(case.category in PLANNED_ALLOCATION, f"{case.case_id}: unknown category")
        referenced = set(_CASE_REF.findall(" ".join(case.texts)))
        if case.seed_case_id:
            referenced.add(case.seed_case_id)
        leaked = sorted(referenced & forbidden)
        _check(
            not leaked, f"{case.case_id}: references held-out/supplemental case {leaked[:1]} (H1)"
        )
        rendered = _norm(" ".join(case.texts))
        _check(
            not any(text in rendered for text in wording),
            f"{case.case_id}: contains the wording of a held-out/supplemental query (H1)",
        )
        if case.tier == "D":
            _check(case.partition == "dev", f"{case.case_id}: tier D is always dev")
            _check(
                case.seed_case_id is not None and case.seed_case_id in dev,
                f"{case.case_id}: a tier D seed must be one of the 16 dev cases",
            )
            assert case.seed_case_id is not None
            _check(
                PLANNED_ALLOCATION[case.category][0] > 0,
                f"{case.case_id}: tier D exists only for categories TYP, PAR, ABB, ELB",
            )
            _check(
                case.wording_source == f"dev:{case.seed_case_id[-3:]}",
                f"{case.case_id}: tier D wording_source must be dev:NNN of its seed",
            )
            seeds_per_set[(case.variant_set, case.seed_case_id)] += 1
            bucket = "D"
        else:
            _check(case.seed_case_id is None, f"{case.case_id}: tier S has no seed")
            _check(case.wording_source == "independent", f"{case.case_id}: tier S is independent")
            bucket = "S_dev" if case.partition == "dev" else "S_final"
        counts.setdefault(case.category, Counter())[bucket] += 1
    repeated = [key for key, n in seeds_per_set.items() if n > 1]
    _check(not repeated, f"more than one variant per seed in a variant set: {repeated[:1]}")
    for category, bucket_counts in counts.items():
        planned = dict(zip(("D", "S_dev", "S_final"), PLANNED_ALLOCATION[category], strict=True))
        for bucket, n in bucket_counts.items():
            _check(
                n <= planned[bucket],
                f"{category} {bucket}: {n} cases exceed the planned {planned[bucket]} (no padding)",
            )
    return {category: dict(bucket_counts) for category, bucket_counts in counts.items()}


@dataclass(frozen=True, slots=True)
class FinalRunAuthorization:
    agent_freeze_id: UUID
    final_sha256: str
    post_exposure: bool


def authorize_final_run(
    final_bytes: bytes,
    *,
    committed_sha256: str | None,
    agent_freeze_id: UUID | None,
    previous_exposures: int,
    allow_post_exposure: bool = False,
) -> FinalRunAuthorization:
    """Rules H3/H4: one run of the custodian's final file, after the agent freeze."""
    _check(committed_sha256 is not None, "no final-partition SHA-256 has been committed")
    _check(agent_freeze_id is not None, "the final partition runs only after the agent freeze")
    digest = hashlib.sha256(final_bytes).hexdigest()
    _check(digest == committed_sha256, "the final file differs from the committed SHA-256")
    assert agent_freeze_id is not None
    if previous_exposures > 0:
        _check(
            allow_post_exposure,
            "the final partition is spent; a re-run must be explicitly labelled post-exposure",
        )
    return FinalRunAuthorization(
        agent_freeze_id=agent_freeze_id,
        final_sha256=digest,
        post_exposure=previous_exposures > 0,
    )


def category_status(category: str, *, context_enabled: bool) -> str:
    """Reporting status of a category under QU-D-02 (context flag OFF by default)."""
    if category in CONTEXT_CATEGORIES and not context_enabled:
        return "not applicable — feature not enabled"
    return "scored"


def assert_not_pooled(robustness_case_ids: Sequence[str], core_case_ids: Sequence[str]) -> None:
    """Rule H7: a report denominator never mixes robustness and core/supplemental cases."""
    mixed = set(robustness_case_ids) & set(core_case_ids)
    _check(not mixed, "robustness results are never pooled with core or supplemental cases")
    _check(
        not any(case_id.startswith("CII-US-") for case_id in robustness_case_ids),
        "a core or supplemental case id appears among robustness results",
    )


__all__ = [
    "CONTEXT_CATEGORIES",
    "PLANNED_ALLOCATION",
    "PLANNED_TOTALS",
    "SUITE_TOTAL",
    "FinalRunAuthorization",
    "Partition",
    "RobustnessCase",
    "RobustnessSuiteError",
    "Tier",
    "assert_not_pooled",
    "authorize_final_run",
    "category_status",
    "planned_totals",
    "validate_cases",
]
