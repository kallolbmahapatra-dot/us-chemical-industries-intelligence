"""Roll-up, RRF math and tie-breaks, duplicate collapse and per-issuer selection (H §5; D06)."""

from __future__ import annotations

from statistics import fmean
from uuid import uuid4

import pytest

from cii.contracts.ids import issuer_id_for
from cii.contracts.payload import ScoredPoint
from cii.retrieval.fusion import (
    FusedHit,
    RankedHit,
    collapse_duplicates,
    roll_up,
    rrf_fuse,
    select_final,
)
from tests.unit.retrieval.support import ACME, BETA, payload


def scored(p, score: float, point_id=None) -> ScoredPoint:  # noqa: ANN001
    return ScoredPoint(point_id=point_id or p.chunk_id, score=score, payload=p)


def ranked(hits: list[tuple[object, float]]) -> list[RankedHit]:
    return [
        RankedHit(chunk_id=p.chunk_id, rank=rank, score=score, point=scored(p, score))  # type: ignore[attr-defined]
        for rank, (p, score) in enumerate(hits, start=1)
    ]


A = payload("Alpha text.", char_start=0)
B = payload("Bravo text.", char_start=100)
C = payload("Charlie text.", char_start=200)


def test_roll_up_maps_several_unit_hits_to_one_chunk_with_the_max_score() -> None:
    hits = [scored(A, 0.4, uuid4()), scored(B, 0.7), scored(A, 0.9, uuid4()), scored(A, 0.1, uuid4())]
    rolled = roll_up(hits)
    assert [(h.chunk_id, h.rank, h.score) for h in rolled] == [(A.chunk_id, 1, 0.9), (B.chunk_id, 2, 0.7)]


def test_roll_up_aggregation_is_pluggable() -> None:
    hits = [scored(A, 0.9, uuid4()), scored(A, 0.1, uuid4()), scored(B, 0.7)]
    rolled = roll_up(hits, aggregate=fmean)
    assert [h.chunk_id for h in rolled] == [B.chunk_id, A.chunk_id]
    assert rolled[1].score == pytest.approx(0.5)


def test_roll_up_ties_are_ordered_by_chunk_id() -> None:
    rolled = roll_up([scored(A, 0.5), scored(B, 0.5)])
    assert [str(h.chunk_id) for h in rolled] == sorted([str(A.chunk_id), str(B.chunk_id)])


def test_rrf_scores_follow_the_formula() -> None:
    fused = rrf_fuse(ranked([(A, 0.9), (B, 0.8)]), ranked([(B, 7.0), (C, 5.0)]), k=60)
    by_id = {hit.chunk_id: hit for hit in fused}
    assert by_id[B.chunk_id].rrf_score == pytest.approx(1 / 62 + 1 / 61)
    assert by_id[A.chunk_id].rrf_score == pytest.approx(1 / 61)
    assert by_id[C.chunk_id].rrf_score == pytest.approx(1 / 62)
    assert [hit.chunk_id for hit in fused] == [B.chunk_id, A.chunk_id, C.chunk_id]
    assert (by_id[B.chunk_id].dense_rank, by_id[B.chunk_id].lexical_rank) == (2, 1)
    assert by_id[C.chunk_id].dense_rank is None and by_id[C.chunk_id].lexical_score == 5.0


def test_rrf_ties_prefer_the_dense_rank() -> None:
    # A is dense rank 1 only, C is lexical rank 1 only: equal RRF scores 1/61.
    fused = rrf_fuse(ranked([(A, 0.9)]), ranked([(C, 3.0)]), k=60)
    assert fused[0].rrf_score == fused[1].rrf_score
    assert [hit.chunk_id for hit in fused] == [A.chunk_id, C.chunk_id]


def test_rrf_ties_then_prefer_the_lexical_rank() -> None:
    x, y = FusedHit(A.chunk_id, A, 0.5, lexical_rank=3), FusedHit(B.chunk_id, B, 0.5, lexical_rank=2)
    from cii.retrieval.fusion import fusion_key

    assert sorted([x, y], key=fusion_key) == [y, x]


def test_rrf_ties_then_prefer_the_latest_filing_then_chunk_id() -> None:
    from cii.retrieval.fusion import fusion_key

    old = payload("Same rank old.", char_start=0, filing_date_int=20240101)
    new = payload("Same rank new.", char_start=50, filing_date_int=20250101)
    first, second = sorted(
        [FusedHit(old.chunk_id, old, 0.5), FusedHit(new.chunk_id, new, 0.5)], key=fusion_key
    )
    assert first.chunk_id == new.chunk_id
    p, q = payload("Tie one.", char_start=0), payload("Tie two.", char_start=10)
    ordered = sorted([FusedHit(q.chunk_id, q, 0.5), FusedHit(p.chunk_id, p, 0.5)], key=fusion_key)
    assert [str(h.chunk_id) for h in ordered] == sorted([str(p.chunk_id), str(q.chunk_id)])


def test_rrf_k_must_be_positive() -> None:
    with pytest.raises(ValueError):
        rrf_fuse([], [], k=0)


def _dup(accession: str, filing_date: int, score: float) -> FusedHit:
    p = payload("Identical risk factor text.", accession=accession, filing_date_int=filing_date)
    return FusedHit(p.chunk_id, p, score)


def test_duplicates_collapse_to_the_latest_filing() -> None:
    best_old = _dup("0000012345-24-000001", 20240220, 0.9)
    other = FusedHit(B.chunk_id, B, 0.8)
    latest = _dup("0000012345-25-000001", 20250220, 0.5)
    kept, collapsed = collapse_duplicates([best_old, other, latest], period_filter=False)
    assert collapsed == 1
    assert [hit.chunk_id for hit in kept] == [other.chunk_id, latest.chunk_id]


def test_with_a_period_filter_the_best_ranked_duplicate_is_kept() -> None:
    best_old = _dup("0000012345-24-000001", 20240220, 0.9)
    latest = _dup("0000012345-25-000001", 20250220, 0.5)
    kept, collapsed = collapse_duplicates([best_old, latest], period_filter=True)
    assert collapsed == 1 and [hit.chunk_id for hit in kept] == [best_old.chunk_id]


def test_near_duplicates_are_not_collapsed() -> None:
    kept, collapsed = collapse_duplicates(
        [FusedHit(A.chunk_id, A, 0.9), FusedHit(B.chunk_id, B, 0.8)], period_filter=False
    )
    assert collapsed == 0 and len(kept) == 2


def _issuer_hit(cik: str, text: str, start: int) -> FusedHit:
    p = payload(text, char_start=start, ciks=[cik], accession=f"{cik}-25-000001")
    return FusedHit(p.chunk_id, p, 1.0 - start / 1000)


def test_per_issuer_minimum_reserves_items_for_every_scope_issuer() -> None:
    hits = [_issuer_hit(ACME, f"Acme {i}.", i) for i in range(4)] + [_issuer_hit(BETA, "Beta.", 10)]
    scope = [issuer_id_for(ACME), issuer_id_for(BETA)]
    final = select_final(hits, scope=scope, per_issuer_min=1, final_k=2)
    assert [h.payload.ciks for h in final] == [[ACME], [BETA]]
    plain = select_final(hits, scope=scope, per_issuer_min=0, final_k=2)
    assert [h.payload.ciks for h in plain] == [[ACME], [ACME]]


def test_per_issuer_reservation_is_round_robin_when_final_k_is_small() -> None:
    hits = [_issuer_hit(ACME, f"Acme {i}.", i) for i in range(3)]
    hits += [_issuer_hit(BETA, f"Beta {i}.", 10 + i) for i in range(3)]
    scope = [issuer_id_for(ACME), issuer_id_for(BETA)]
    final = select_final(hits, scope=scope, per_issuer_min=2, final_k=3)
    assert sorted(h.payload.ciks[0] for h in final) == [ACME, ACME, BETA]
