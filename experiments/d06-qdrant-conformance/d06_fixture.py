"""Deterministic SYNTHETIC fixtures for D06 conformance planning. Stdlib only.

Nothing here is CII corpus data, BGE output, or an M3 measurement. The row-count distribution and
geometry are placeholders chosen to exercise mechanisms (variable rows, later-unit evidence,
non-unit norms); they are not predictions of real chunk or embedding statistics.

Reproducibility: only random.Random.random() is used (Python guarantees its sequence for a given
integer seed across versions), the normal variate is an Irwin-Hall sum of explicit float additions,
and sums use math.fsum / explicit loops, so the fixture digest is independent of Python version
and platform libm. UUIDs use a TEST-ONLY namespace and are not a proposed CII identity formula.
"""
from __future__ import annotations

import hashlib
import math
import random
import struct
import uuid
from dataclasses import dataclass
from typing import Sequence

from d06_oracle import Row, f32

FIXTURE_VERSION = "d06-synthetic-fixture-v1"
DEFAULT_SEED = 20261124
DEFAULT_DIM = 384  # BGE-small-en-v1.5 output size per the owner confirmation; not verified here.

# TEST-ONLY namespace. Not a CII namespace; D06 unit-identity formula is still open.
_TEST_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "urn:d06-conformance-fixture:v1")

# Placeholder units-per-chunk distribution (rows, probability). NOT an M3 measurement.
ROW_COUNT_DISTRIBUTION: tuple[tuple[int, float], ...] = (
    (1, 0.70), (2, 0.18), (3, 0.07), (4, 0.03), (6, 0.015), (9, 0.005),
)


class DetRng:
    """Tiny deterministic generator over random.Random.random() only."""

    def __init__(self, label: str) -> None:
        seed = int.from_bytes(hashlib.sha256(label.encode("utf-8")).digest()[:8], "big")
        self._r = random.Random(seed)

    def u(self) -> float:
        return self._r.random()

    def gauss(self) -> float:
        s = 0.0
        for _ in range(12):  # explicit loop: builtin sum() changed float summation in Python 3.12
            s += self.u()
        return s - 6.0

    def pick(self, n: int) -> int:
        return min(int(self.u() * n), n - 1)

    def direction(self, dim: int) -> tuple[float, ...]:
        v = [self.gauss() for _ in range(dim)]
        n = math.sqrt(math.fsum(x * x for x in v))
        return tuple(x / n for x in v)

    def draw_count(self, dist: Sequence[tuple[int, float]]) -> int:
        x, acc = self.u(), 0.0
        for count, p in dist:
            acc += p
            if x < acc:
                return count
        return dist[-1][0]


def _unit(parts: Sequence[tuple[float, Sequence[float]]]) -> tuple[float, ...]:
    dim = len(parts[0][1])
    v = [math.fsum(c * vec[i] for c, vec in parts) for i in range(dim)]
    n = math.sqrt(math.fsum(x * x for x in v))
    return tuple(x / n for x in v)


@dataclass(frozen=True)
class SyntheticPoint:
    point_id: str                  # canonical lowercase hyphenated UUID text (stands in for chunk_id)
    unit_ids: tuple[str, ...]      # sidecar identity of each row, in row order (test-only formula)
    rows: tuple[Row, ...]          # RAW rows, float32-representable, deliberately NOT unit norm


@dataclass(frozen=True)
class SyntheticQuery:
    query_id: str
    row: Row                       # one query row (float32-representable)
    target_point_id: str           # the single relevant point (planted needle)
    target_row_index: int          # which of its rows the query was built from
    kind: str                      # "head" (row 0) or "tail" (row >= 1: evidence only in a later unit)


@dataclass(frozen=True)
class Fixture:
    version: str
    seed: int
    dim: int
    points: tuple[SyntheticPoint, ...]
    queries: tuple[SyntheticQuery, ...]


def _shuffled(rng: DetRng, items: Sequence[int]) -> list[int]:
    return [i for _, i in sorted((rng.u(), i) for i in items)]


def build_fixture(
    *,
    seed: int = DEFAULT_SEED,
    n_points: int = 400,
    n_queries: int = 120,
    dim: int = DEFAULT_DIM,
    n_clusters: int = 12,
    row_count_distribution: Sequence[tuple[int, float]] = ROW_COUNT_DISTRIBUTION,
    query_noise: float = 1.0,
) -> Fixture:
    """Planted-needle fixture: each query is derived from one specific row of one specific point.

    Rows = 0.6 * (shared cluster direction) + 0.8 * (row-specific facet), random positive scale in
    [0.5, 3.0] (so cosine normalisation is exercised). Query = unit(target_row + query_noise * noise).
    """
    rng = DetRng(f"{FIXTURE_VERSION}/{seed}/{dim}")
    clusters = [rng.direction(dim) for _ in range(n_clusters)]
    points: list[SyntheticPoint] = []
    for i in range(n_points):
        pid = str(uuid.uuid5(_TEST_NAMESPACE, f"point/{seed}/{i}"))
        n_rows = rng.draw_count(row_count_distribution)
        rows: list[Row] = []
        for _ in range(n_rows):
            cluster = clusters[rng.pick(n_clusters)]
            unit = _unit([(0.6, cluster), (0.8, rng.direction(dim))])
            scale = 0.5 + 2.5 * rng.u()
            rows.append(tuple(f32(scale * x) for x in unit))
        unit_ids = tuple(str(uuid.uuid5(_TEST_NAMESPACE, f"unit/{pid}/{j}")) for j in range(n_rows))
        points.append(SyntheticPoint(pid, unit_ids, tuple(rows)))

    def make_query(qid: str, point: SyntheticPoint, row_index: int, kind: str) -> SyntheticQuery:
        target = _unit([(1.0, point.rows[row_index])])
        q = _unit([(1.0, target), (query_noise, rng.direction(dim))])
        return SyntheticQuery(qid, tuple(f32(x) for x in q), point.point_id, row_index, kind)

    n_head = n_queries // 2
    n_tail = n_queries - n_head
    head_order = _shuffled(rng, range(n_points))
    multi = [i for i, p in enumerate(points) if len(p.rows) > 1]
    if n_tail and not multi:
        raise ValueError("no multi-row points: cannot build tail queries")
    tail_order = _shuffled(rng, multi) if multi else []
    queries: list[SyntheticQuery] = []
    for k in range(n_head):
        queries.append(make_query(f"q-head-{k:03d}", points[head_order[k % n_points]], 0, "head"))
    for k in range(n_tail):
        p = points[tail_order[k % len(tail_order)]]
        queries.append(make_query(f"q-tail-{k:03d}", p, 1 + rng.pick(len(p.rows) - 1), "tail"))
    return Fixture(FIXTURE_VERSION, seed, dim, tuple(points), tuple(queries))


def fixture_digest(fx: Fixture) -> str:
    """SHA-256 over a canonical byte serialisation (float32 big-endian), for drift detection."""
    h = hashlib.sha256()

    def feed(s: str) -> None:
        h.update(s.encode("utf-8"))
        h.update(b"\0")

    feed(fx.version), feed(str(fx.seed)), feed(str(fx.dim))
    for p in fx.points:
        feed(p.point_id), feed(",".join(p.unit_ids))
        for r in p.rows:
            h.update(struct.pack(f">{len(r)}f", *r))
    for q in fx.queries:
        feed(q.query_id), feed(q.target_point_id), feed(str(q.target_row_index)), feed(q.kind)
        h.update(struct.pack(f">{len(q.row)}f", *q.row))
    return h.hexdigest()


# --------------------------------------------------------------------------- analytic cases
@dataclass(frozen=True)
class AnalyticCase:
    case_id: str
    doc_rows: tuple[Row, ...]
    query_rows: tuple[Row, ...]
    expected_score: float          # derived by hand from the documented formula, not from any code
    note: str


def _axis(index: int, dim: int, value: float = 1.0) -> Row:
    return tuple(f32(value) if i == index else 0.0 for i in range(dim))


def _two_axes(i: int, j: int, dim: int) -> Row:
    return tuple(1.0 if k in (i, j) else 0.0 for k in range(dim))


def analytic_cases(dim: int = DEFAULT_DIM) -> tuple[AnalyticCase, ...]:
    """Hand-computable cases over axis-aligned vectors. Expected values come from the documented
    formula score = sum_i max_j Sim(query_i, doc_j) with Sim = cosine; they do not depend on the
    oracle, so they can validate the oracle AND (later) a live server."""
    e = lambda i, v=1.0: _axis(i, dim, v)  # noqa: E731
    neg = lambda i: _axis(i, dim, -1.0)  # noqa: E731
    root_half = math.sqrt(0.5)
    return (
        AnalyticCase("A01", (e(0),), (e(0),), 1.0, "one-row doc, one-row query, identical"),
        AnalyticCase("A02", (e(1), e(2), e(0)), (e(0),), 1.0, "variable rows; winner is the LAST row"),
        AnalyticCase("A03", (e(1), e(2)), (e(0),), 0.0, "query orthogonal to every row"),
        AnalyticCase("A04", (e(0),), (_two_axes(0, 1, dim),), root_half, "45 degrees: cos = 1/sqrt(2)"),
        AnalyticCase("A05", (e(0, 5.0),), (e(0, f32(0.1)),), 1.0, "scale invariance under Cosine"),
        AnalyticCase("A06", (e(0), e(1)), (e(0), e(1)), 2.0, "two-row query: scores SUM"),
        AnalyticCase("A07", (e(0), e(1)), (e(0), e(0)), 2.0, "repeated query row counts twice"),
        AnalyticCase("A08", (e(0),), (e(0), e(1)), 1.0, "two-row query, one row matches (1 + 0)"),
        AnalyticCase("A09", (neg(0),), (e(0),), -1.0, "negative similarity is not clamped"),
        AnalyticCase("A10", (e(0), neg(0)), (e(0),), 1.0, "max over doc rows, not mean (0.0) or sum (0.0)"),
        AnalyticCase("A11", (e(0), e(0)), (e(0),), 1.0, "duplicate doc rows do not add (sum would be 2.0)"),
        AnalyticCase("A12", (e(0), e(0), e(1)), (e(0),), 1.0, "max, not sum (2.0) and not mean (0.667)"),
        AnalyticCase("A13", (e(0), e(1)), (e(1), e(0)), 2.0, "query-row order does not matter"),
        AnalyticCase("A14", (e(0), e(1), e(2)), (e(0), e(1), e(3)), 2.0, "three query rows, one has no match"),
    )
