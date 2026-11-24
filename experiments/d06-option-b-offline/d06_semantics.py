"""Offline semantic reference model for D06 dense-unit retrieval experiments.

This is deliberately independent of Qdrant and IIT. It validates the mathematical
contract used by the experiment plan; it does NOT validate Qdrant API/client behavior.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
from typing import Iterable, Sequence

Vector = tuple[float, ...]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        raise ValueError("vectors must have the same non-zero dimension")
    na = sqrt(sum(x * x for x in a))
    nb = sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        raise ValueError("zero vectors are not valid cosine inputs")
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def maxsim(query_rows: Sequence[Vector], document_rows: Sequence[Vector]) -> float:
    """Qdrant-style MaxSim: sum over query rows of max similarity to doc rows."""
    query_rows = tuple(query_rows)
    document_rows = tuple(document_rows)
    if not query_rows or not document_rows:
        raise ValueError("query and document must each contain at least one row")
    dim = len(query_rows[0])
    if any(len(row) != dim for row in query_rows + document_rows):
        raise ValueError("all vectors must have a common dimension")
    return sum(max(cosine(q, d) for d in document_rows) for q in query_rows)


def one_row_maxsim(query: Vector, document_rows: Sequence[Vector]) -> float:
    return maxsim((query,), document_rows)


@dataclass(frozen=True)
class Point:
    point_id: str
    dense_units: tuple[Vector, ...]
    # Optional single-vector representation used only by B2 prefetch.
    prefetch_vector: Vector


def b1_direct_maxsim(query: Vector, points: Iterable[Point]) -> list[tuple[str, float]]:
    """B1: score every point by one-row MaxSim, then rank all points."""
    return sorted(
        ((p.point_id, one_row_maxsim(query, p.dense_units)) for p in points),
        key=lambda item: (-item[1], item[0]),
    )


def b2_prefetch_rerank(
    query: Vector, points: Iterable[Point], prefetch_k: int
) -> list[tuple[str, float]]:
    """B2: cosine prefetch on one vector, then MaxSim rerank only those candidates."""
    if prefetch_k < 1:
        raise ValueError("prefetch_k must be >= 1")
    all_points = list(points)
    candidates = sorted(
        all_points,
        key=lambda p: (-cosine(query, p.prefetch_vector), p.point_id),
    )[:prefetch_k]
    return sorted(
        ((p.point_id, one_row_maxsim(query, p.dense_units)) for p in candidates),
        key=lambda item: (-item[1], item[0]),
    )


def option_a_named_slots(
    query: Vector, points: Iterable[Point], k_slots: int
) -> list[tuple[str, float]]:
    """Comparator: fixed K slot vectors; each point score is max over populated slots."""
    if k_slots < 1:
        raise ValueError("k_slots must be >= 1")
    scored = []
    for point in points:
        slots = point.dense_units[:k_slots]
        if slots:
            scored.append((point.point_id, max(cosine(query, v) for v in slots)))
    return sorted(scored, key=lambda item: (-item[1], item[0]))


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: set[str], k: int) -> float:
    if not relevant_ids:
        raise ValueError("relevant_ids must not be empty")
    return len(set(ranked_ids[:k]) & relevant_ids) / len(relevant_ids)
