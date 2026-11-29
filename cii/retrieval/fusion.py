"""Chunk-level fusion steps of hybrid retrieval (H §5; AMB-08 D06 roll-up; ADR-0017 D-02 item 6).

Pure, deterministic functions over validated hits:

1. ``roll_up``: dense-unit hits are rolled up to their canonical chunk BEFORE fusion and
   deduplication. The aggregation is pluggable (default ``max_score``), selected by the D06 offline
   benchmark of 2026-11-30 against mean, top-2 sum and log-count alternatives and unit-count bias
   (docs/decisions/D06_BENCHMARK_DECISION_20261130.md). The
   ``multivector_maxsim`` layout already returns one MaxSim score per chunk; it still goes through
   this step so that every layout shares one code path.
2. ``rrf_fuse``: reciprocal rank fusion ``score(d) = Σ_r 1 / (k + rank_r(d))``, ranks from 1. Ties
   are broken by dense rank, then lexical rank (missing ranks last), then filing date descending,
   then ``chunk_id`` (a total order, so results are deterministic).
3. ``collapse_duplicates``: identical text (``text_sha256``) is collapsed to one item: the latest
   filing, unless a period filter applies, in which case the best-ranked item is kept (H §9). The
   kept item stays at its own position.
4. ``select_final``: ``per_issuer_min`` items per scope issuer where available (round-robin in
   request order), then the best remaining items, cut to ``final_k``, returned in fused order.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from cii.contracts.payload import PayloadV1, ScoredPoint

ScoreAggregator = Callable[[Sequence[float]], float]


def max_score(scores: Sequence[float]) -> float:
    """Dense-unit aggregation: max (D06 item 6, selected by the offline benchmark of 2026-11-30;
    mean, top-2 sum and log-count normalisation did not beat it on the dev set)."""
    return max(scores)


@dataclass(frozen=True, slots=True)
class RankedHit:
    chunk_id: UUID
    rank: int  # 1-based
    score: float
    point: ScoredPoint


def roll_up(
    hits: Sequence[ScoredPoint], *, aggregate: ScoreAggregator = max_score
) -> list[RankedHit]:
    """One ranked hit per canonical chunk (``payload.chunk_id``), scores aggregated."""
    groups: dict[UUID, list[ScoredPoint]] = {}
    for hit in hits:
        groups.setdefault(hit.payload.chunk_id, []).append(hit)
    scored = []
    for chunk_id, members in groups.items():
        best = max(members, key=lambda member: member.score)
        scored.append((aggregate([member.score for member in members]), chunk_id, best))
    scored.sort(key=lambda item: (-item[0], str(item[1])))
    return [
        RankedHit(chunk_id=chunk_id, rank=rank, score=score, point=point)
        for rank, (score, chunk_id, point) in enumerate(scored, start=1)
    ]


@dataclass(frozen=True, slots=True)
class FusedHit:
    chunk_id: UUID
    payload: PayloadV1
    rrf_score: float
    dense_rank: int | None = None
    dense_score: float | None = None
    lexical_rank: int | None = None
    lexical_score: float | None = None


def fusion_key(hit: FusedHit) -> tuple[float, float, float, int, str]:
    return (
        -hit.rrf_score,
        hit.dense_rank if hit.dense_rank is not None else math.inf,
        hit.lexical_rank if hit.lexical_rank is not None else math.inf,
        -hit.payload.filing_date_int,
        str(hit.chunk_id),
    )


def rrf_fuse(dense: Sequence[RankedHit], lexical: Sequence[RankedHit], *, k: int) -> list[FusedHit]:
    if k < 1:
        raise ValueError("rrf k must be at least 1")
    merged: dict[UUID, FusedHit] = {}
    for hit in dense:
        merged[hit.chunk_id] = FusedHit(
            chunk_id=hit.chunk_id,
            payload=hit.point.payload,
            rrf_score=1.0 / (k + hit.rank),
            dense_rank=hit.rank,
            dense_score=hit.score,
        )
    for hit in lexical:
        current = merged.get(hit.chunk_id)
        contribution = 1.0 / (k + hit.rank)
        if current is None:
            merged[hit.chunk_id] = FusedHit(
                chunk_id=hit.chunk_id,
                payload=hit.point.payload,
                rrf_score=contribution,
                lexical_rank=hit.rank,
                lexical_score=hit.score,
            )
        else:
            merged[hit.chunk_id] = FusedHit(
                chunk_id=hit.chunk_id,
                payload=current.payload,
                rrf_score=current.rrf_score + contribution,
                dense_rank=current.dense_rank,
                dense_score=current.dense_score,
                lexical_rank=hit.rank,
                lexical_score=hit.score,
            )
    return sorted(merged.values(), key=fusion_key)


def collapse_duplicates(
    fused: Sequence[FusedHit], *, period_filter: bool
) -> tuple[list[FusedHit], int]:
    """One item per ``text_sha256``: the kept items (fused order) and the number removed."""
    groups: dict[str, list[tuple[int, FusedHit]]] = {}
    for position, hit in enumerate(fused):
        groups.setdefault(hit.payload.text_sha256, []).append((position, hit))
    keep: set[int] = set()
    for members in groups.values():
        if period_filter:
            position, _ = members[0]  # best-ranked
        else:
            position, _ = max(members, key=lambda item: (item[1].payload.filing_date_int, -item[0]))
        keep.add(position)
    kept = [hit for position, hit in enumerate(fused) if position in keep]
    return kept, len(fused) - len(kept)


def select_final(
    fused: Sequence[FusedHit],
    *,
    scope: Sequence[UUID],
    per_issuer_min: int,
    final_k: int,
) -> list[FusedHit]:
    """``per_issuer_min`` items per scope issuer where available, then the best remaining items.

    Reservation is round-robin over the scope (request order): every issuer gets its first item
    before any issuer gets a second, so a ``final_k`` smaller than the reservations still keeps
    the earliest scope issuers covered. A co-registrant item counts for every scope issuer it
    names.
    """
    reserved: list[int] = []
    for level in range(per_issuer_min):
        for issuer in scope:
            have = sum(1 for position in reserved if issuer in fused[position].payload.issuer_ids)
            if have > level:
                continue
            for position, hit in enumerate(fused):
                if position not in reserved and issuer in hit.payload.issuer_ids:
                    reserved.append(position)
                    break
    chosen = reserved[:final_k]
    for position in range(len(fused)):
        if len(chosen) >= final_k:
            break
        if position not in chosen:
            chosen.append(position)
    return [fused[position] for position in sorted(chosen)]


__all__ = [
    "FusedHit",
    "RankedHit",
    "ScoreAggregator",
    "collapse_duplicates",
    "fusion_key",
    "max_score",
    "roll_up",
    "rrf_fuse",
    "select_final",
]
