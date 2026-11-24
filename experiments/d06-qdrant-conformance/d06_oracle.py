"""Independent score oracle for D06 Option B / Option A conformance planning.

Stdlib only. No network, no Qdrant/IIT/SEC/Supabase imports, no application imports.

This module is deliberately written WITHOUT importing the PR #13 harness
(experiments/d06-option-b-offline) so the two implementations can be cross-checked.
Numerics differ on purpose:

* rows are L2-normalised once and rounded to IEEE float32, which is what the vendor documents the
  server to store for Cosine ("Cosine similarity is implemented as dot-product over normalized
  vectors. Vectors are automatically normalized during upload");
* every sum uses math.fsum (exactly rounded float64), so the oracle's own rounding error is
  negligible next to float32 server-side arithmetic.

Scope: this validates the *mathematical contract* only. It says nothing about what a Qdrant
server or client actually does; that is what the live-conformance gate in the plan is for.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Mapping, Sequence

Row = tuple[float, ...]

# Vendor-documented hard limit: number_of_sub_vectors * vector_size < 1,048,576 (strictly less).
SUBVECTOR_PRODUCT_LIMIT = 1_048_576


# --------------------------------------------------------------------------- numerics
def f32(x: float) -> float:
    """Round a Python float to the nearest IEEE-754 float32 value (returned as float)."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def l2_norm(row: Sequence[float]) -> float:
    return math.sqrt(math.fsum(x * x for x in row))


def normalize_f32(row: Sequence[float]) -> Row:
    """Cosine storage form: L2-normalised, rounded to float32. Zero/non-finite rows are invalid."""
    n = l2_norm(row)
    if not math.isfinite(n) or n == 0.0:
        raise ValueError("zero-norm or non-finite row cannot be cosine-normalised")
    return tuple(f32(x / n) for x in row)


def store_rows(rows: Sequence[Sequence[float]]) -> tuple[Row, ...]:
    return tuple(normalize_f32(r) for r in rows)


def store_points(points: Mapping[str, Sequence[Sequence[float]]]) -> dict[str, tuple[Row, ...]]:
    return {pid: store_rows(rows) for pid, rows in points.items()}


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise ValueError(f"dimension mismatch: {len(a)} != {len(b)}")
    return math.fsum(x * y for x, y in zip(a, b))


def dot_f32_sequential(a: Sequence[float], b: Sequence[float]) -> float:
    """Naive sequential float32 accumulation. Used ONLY to estimate a numeric noise floor.

    Real servers use SIMD lanes / different association, so this is a reference point for
    choosing a tolerance, not a model of any particular server.
    """
    acc = 0.0
    for x, y in zip(a, b):
        acc = f32(acc + f32(x * y))
    return acc


# --------------------------------------------------------------------------- limits & validation
def max_rows_for_dim(dim: int) -> int:
    """Largest row count allowed by the documented strict inequality rows * dim < 1,048,576."""
    if dim < 1:
        raise ValueError("dim must be >= 1")
    return (SUBVECTOR_PRODUCT_LIMIT - 1) // dim


def matrix_defects(rows: Sequence[Sequence[float]], dim: int) -> list[str]:
    """Client-side pre-write validation codes for one document matrix. Empty list == valid.

    Codes are stable strings so a live runner can assert 'server rejects exactly when oracle flags'.
    """
    if len(rows) == 0:
        return ["EMPTY_MATRIX"]
    found: set[str] = set()
    if any(len(r) == 0 for r in rows):
        found.add("EMPTY_ROW")
    if any(len(r) != dim for r in rows):
        found.add("WRONG_DIM")
    if any(not math.isfinite(x) for r in rows for x in r):
        found.add("NON_FINITE")
    if len(rows) * dim >= SUBVECTOR_PRODUCT_LIMIT:
        found.add("ROW_LIMIT_EXCEEDED")
    if not found.intersection({"EMPTY_ROW", "WRONG_DIM", "NON_FINITE"}):
        if any(l2_norm(r) == 0.0 for r in rows):
            found.add("ZERO_ROW")
    return sorted(found)


def unit_mapping_defects(
    expected_unit_ids: Sequence[str],
    rows: Sequence[Sequence[float]],
    observed_unit_ids: Sequence[str] | None = None,
) -> list[str]:
    """Detect missing / extra / duplicated / reordered dense-unit rows against a sidecar mapping.

    A multivector row has no identity of its own; the server cannot know a row is missing. The
    expected unit list (from the deterministic planner) and an observed list read back from the
    payload are the only way to detect it, so this is a client-side check by construction.
    """
    found: set[str] = set()
    if len(set(expected_unit_ids)) != len(expected_unit_ids):
        found.add("DUPLICATE_EXPECTED_UNIT_ID")
    if len(rows) < len(expected_unit_ids):
        found.add("MISSING_ROWS")
    elif len(rows) > len(expected_unit_ids):
        found.add("EXTRA_ROWS")
    if observed_unit_ids is not None:
        if len(set(observed_unit_ids)) != len(observed_unit_ids):
            found.add("DUPLICATE_OBSERVED_UNIT_ID")
        if list(observed_unit_ids) != list(expected_unit_ids):
            same_set = sorted(observed_unit_ids) == sorted(expected_unit_ids)
            found.add("ROW_ORDER_MISMATCH" if same_set else "UNIT_ID_SET_MISMATCH")
    stored: list[Row] = []
    for r in rows:
        try:
            stored.append(normalize_f32(r))
        except ValueError:
            found.add("ZERO_ROW")
    if len(set(stored)) != len(stored):
        found.add("DUPLICATE_ROW_VECTOR")
    return sorted(found)


# --------------------------------------------------------------------------- MaxSim
@dataclass(frozen=True)
class MaxSimResult:
    score: float
    per_query_row: tuple[float, ...]
    # Index of the best document row per query row (lowest index wins exact ties).
    # DIAGNOSTIC ONLY: vendor docs say MaxSim "returns a single combined score per point, not per
    # subvector", so a live server cannot be expected to return this.
    winners: tuple[int, ...]


def maxsim(query_rows: Sequence[Sequence[float]], doc_rows: Sequence[Sequence[float]]) -> MaxSimResult:
    """Documented max_sim over RAW rows: sum over query rows of the max similarity to doc rows.

    Both sides are normalised exactly as Cosine storage does. Raises on empty / ragged / zero rows.
    """
    if not query_rows or not doc_rows:
        raise ValueError("query and document matrices must each contain at least one row")
    q = store_rows(query_rows)
    d = store_rows(doc_rows)
    per_row: list[float] = []
    winners: list[int] = []
    for qr in q:
        sims = [dot(qr, dr) for dr in d]
        best = max(sims)
        per_row.append(best)
        winners.append(sims.index(best))
    return MaxSimResult(math.fsum(per_row), tuple(per_row), tuple(winners))


# --------------------------------------------------------------------------- B1 / B2 / A
def row_dots(
    stored_points: Mapping[str, Sequence[Row]], stored_query_row: Row
) -> dict[str, tuple[float, ...]]:
    """Dot product of ONE stored query row with every stored row of every point (the shared primitive)."""
    return {pid: tuple(dot(stored_query_row, r) for r in rows) for pid, rows in stored_points.items()}


def rank(scores: Mapping[str, float]) -> list[tuple[str, float]]:
    """Descending score; ties broken by point id. The tie rule is the ORACLE's, not the server's:
    vendor docs do not specify server tie order, so conformance uses topk_equivalent(), not equality."""
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def b1_scores(dots: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """B1: direct one-query-row MaxSim over every point == max over that point's row dots."""
    return {pid: max(d) for pid, d in dots.items()}


def b2_ranking(
    b1: Mapping[str, float], prefetch_dots: Mapping[str, float], depth: int
) -> tuple[list[tuple[str, float]], list[str]]:
    """B2: top-`depth` points by the prefetch vector, then re-scored with MaxSim.

    Returns (reranked candidates, candidate ids in prefetch order). A relevant point outside the
    candidate list cannot appear in the result: the candidate-recall ceiling.
    """
    if depth < 1:
        raise ValueError("depth must be >= 1")
    cand = [pid for pid, _ in rank(prefetch_dots)[:depth]]
    return rank({pid: b1[pid] for pid in cand}), cand


def option_a_ranking(
    dots: Mapping[str, Sequence[float]],
    k_slots: int,
    *,
    overflow: str,
    slot_limit: int | None = None,
) -> tuple[list[tuple[str, float]], list[str]]:
    """Option A comparator: fixed K named slots, max over slots, client-side merge.

    overflow="fail_closed": a point with more than K units is EXCLUDED and reported (the owner's
        'explicit over-limit handling' direction).
    overflow="truncate": slots beyond K are silently dropped. This is the FAILURE MODE the PR #13
        harness models; it is kept only to quantify what silent truncation would cost.
    slot_limit: each slot is queried separately and returns only its top `slot_limit` points
        (a per-slot candidate ceiling); None means unlimited.
    Returns (ranking, excluded point ids).
    """
    if k_slots < 1:
        raise ValueError("k_slots must be >= 1")
    if overflow not in ("fail_closed", "truncate"):
        raise ValueError("overflow must be 'fail_closed' or 'truncate'")
    excluded = sorted(pid for pid, d in dots.items() if len(d) > k_slots)
    live = {
        pid: tuple(d[:k_slots])
        for pid, d in dots.items()
        if overflow == "truncate" or len(d) <= k_slots
    }
    merged: dict[str, float] = {}
    for slot in range(k_slots):
        per_slot = {pid: d[slot] for pid, d in live.items() if len(d) > slot}
        entries = rank(per_slot)
        if slot_limit is not None:
            entries = entries[:slot_limit]
        for pid, s in entries:
            if pid not in merged or s > merged[pid]:
                merged[pid] = s
    return rank(merged), (excluded if overflow == "fail_closed" else [])


# --------------------------------------------------------------------------- metrics
def recall_at_k(ranked_ids: Sequence[str], relevant: set[str], k: int) -> float:
    if not relevant:
        raise ValueError("relevant set must not be empty")
    return len(set(ranked_ids[:k]) & relevant) / len(relevant)


def reciprocal_rank(ranked_ids: Sequence[str], relevant: set[str]) -> float:
    for i, pid in enumerate(ranked_ids, start=1):
        if pid in relevant:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevant: set[str], k: int) -> float:
    if not relevant:
        raise ValueError("relevant set must not be empty")
    dcg = math.fsum(1.0 / math.log2(i + 1) for i, pid in enumerate(ranked_ids[:k], start=1) if pid in relevant)
    ideal = math.fsum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
    return dcg / ideal


def candidate_recall(candidate_ids: Sequence[str], relevant: set[str]) -> float:
    """Fraction of relevant points that survived the candidate stage (the B2 ceiling)."""
    if not relevant:
        raise ValueError("relevant set must not be empty")
    return len(set(candidate_ids) & relevant) / len(relevant)


# --------------------------------------------------------------------------- conformance comparators
def max_abs_score_diff(oracle: Mapping[str, float], observed: Sequence[tuple[str, float]]) -> float:
    """Largest |observed - oracle| over the observed ids. Unknown ids are an error, not a zero."""
    worst = 0.0
    for pid, s in observed:
        if pid not in oracle:
            raise KeyError(f"observed point id not in oracle: {pid}")
        worst = max(worst, abs(s - oracle[pid]))
    return worst


def topk_equivalent(
    oracle: Mapping[str, float], observed_ids: Sequence[str], k: int, tol: float
) -> tuple[bool, list[str]]:
    """Tolerance-aware top-k check for ids returned by a system under test.

    Passes when the observed list is a valid top-k of the oracle scores up to `tol`: right length,
    no duplicates or unknown ids, no omitted point beats an included one by more than `tol`, and
    the observed order is non-increasing in oracle score within `tol`. Exact-id equality is NOT
    required, because near-ties may legitimately swap under float32 arithmetic.
    """
    issues: list[str] = []
    k_eff = min(k, len(oracle))
    obs = list(observed_ids[:k_eff])
    if len(obs) < k_eff:
        issues.append("TOO_FEW_RESULTS")
    if len(set(obs)) != len(obs):
        issues.append("DUPLICATE_RESULT_ID")
    if any(pid not in oracle for pid in obs):
        issues.append("UNKNOWN_ID")
        return False, issues
    if obs:
        worst_in = min(oracle[p] for p in obs)
        best_out = max((s for p, s in oracle.items() if p not in set(obs)), default=-math.inf)
        if best_out > worst_in + tol:
            issues.append("OMITTED_BETTER_POINT")
        if any(oracle[b] > oracle[a] + tol for a, b in zip(obs, obs[1:])):
            issues.append("ORDER_VIOLATION")
    return not issues, issues
