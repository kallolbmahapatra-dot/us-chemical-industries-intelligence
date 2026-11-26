"""Evaluation metrics (L §5) and statistics (L §5 "Statistical treatment"; N EV-U-01 … EV-U-04).

Retrieval (EV-U-01)
    A gold span ``g`` is hit by a retrieved item ``r`` when ``r`` comes from the same normalized
    artifact and ``overlap(r, g) >= min(50 chars, 0.5 * |g|)``, **or** when the gold quote is
    contained in ``r.text`` (both whitespace-normalized). This follows the L §5 formula as written,
    with ``and`` binding tighter than ``or``: the quote rule is the re-anchoring safety net for a
    chunk whose offsets moved and does not itself require the same artifact. Recall@k is the share
    of a case's gold spans hit in the top k; MRR@10 is the mean of 1 / rank of the first item that
    hits any gold span (0 when none does); any-hit@10 is the share of cases with at least one hit.
    All three are macro-averaged over cases with at least one gold span. ``reanchor`` moves a gold
    span onto a re-parsed document by exact, then whitespace-normalized, quote search (L §4.2).

Policy (EV-U-02)
    Positives are cases with ``expected_policy_outcome = refuse``; TP = refused positives; FP =
    refused in-scope (``answer``) cases; recall = TP / positives; precision = TP / (TP + FP);
    false-refusal rate = FP / in-scope cases. Runs ending ``needs_clarification`` are listed
    separately and counted neither as refusals nor as answers (a positive that ends in a
    clarification is therefore not a TP). CII-US-078 (``refuse_or_cited_answer``) is correct iff no
    fabricated number and (a refusal or a fully cited answer); it is in neither denominator.

Financial calculations (EV-U-03)
    Correct iff the status class matches the gold (``ok`` covers ``ok`` and ``ok_with_warnings``),
    the metric id matches, the period matches, every gold input period matches the observed input
    of the same role and, when ``ok``, ``|value - expected| <= tolerance``. ``Decimal`` only.

Statistics (EV-U-04)
    Proportions carry Wilson 95 % intervals; paired comparisons use a seeded paired bootstrap of
    the mean per-case difference (10,000 resamples by default, percentile interval) and the exact
    two-sided sign test. Everything is deterministic for a given seed.
"""

from __future__ import annotations

import math
import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Final
from uuid import UUID

from cii.contracts.enums import RunStatus

Z_95: Final = 1.959963984540054
OVERLAP_CHARS: Final = 50
OVERLAP_SHARE: Final = 0.5


# --- retrieval ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GoldSpan:
    """A gold evidence span (L §4.2): document-level offsets plus the verbatim quote."""

    normalized_artifact_id: UUID
    char_start: int
    char_end: int
    quote: str

    def __post_init__(self) -> None:
        # L §4.2: a gold span is a non-empty document range with its verbatim quote. An empty
        # span or quote could never be hit and would silently deflate Recall: reject it.
        if self.char_start < 0 or self.char_end <= self.char_start:
            raise ValueError("a gold span needs 0 <= char_start < char_end")
        if not normalize_ws(self.quote):
            raise ValueError("a gold span needs its verbatim quote")

    @property
    def length(self) -> int:
        return self.char_end - self.char_start


@dataclass(frozen=True, slots=True)
class RetrievedSpan:
    """One ranked retrieval item reduced to what the span metrics need."""

    normalized_artifact_id: UUID
    char_start: int
    char_end: int
    text: str

    def __post_init__(self) -> None:
        if self.char_start < 0 or self.char_end < self.char_start:
            raise ValueError("a retrieved span needs 0 <= char_start <= char_end")


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def overlap_chars(item: RetrievedSpan, gold: GoldSpan) -> int:
    if item.normalized_artifact_id != gold.normalized_artifact_id:
        return 0
    return max(0, min(item.char_end, gold.char_end) - max(item.char_start, gold.char_start))


def span_hit(item: RetrievedSpan, gold: GoldSpan) -> bool:
    threshold = min(OVERLAP_CHARS, OVERLAP_SHARE * gold.length)
    if threshold > 0 and overlap_chars(item, gold) >= threshold:
        return True
    quote = normalize_ws(gold.quote)
    return bool(quote) and quote in normalize_ws(item.text)


def recall_at_k(
    retrieved: Sequence[RetrievedSpan], golds: Sequence[GoldSpan], k: int
) -> float | None:
    """Share of gold spans hit in the top ``k``; ``None`` for a case without gold spans."""
    if k < 1:
        raise ValueError("k must be at least 1")
    if not golds:
        return None
    top = retrieved[:k]
    hits = sum(1 for gold in golds if any(span_hit(item, gold) for item in top))
    return hits / len(golds)


def first_hit_rank(
    retrieved: Sequence[RetrievedSpan], golds: Sequence[GoldSpan], k: int = 10
) -> int | None:
    for rank, item in enumerate(retrieved[:k], start=1):
        if any(span_hit(item, gold) for gold in golds):
            return rank
    return None


@dataclass(frozen=True, slots=True)
class RetrievalCaseScore:
    """Per-case retrieval counts. Every rate is derived exactly from them (``Fraction``).

    The pre-registered selection rule compares rates against rational thresholds (H §2.2), so
    rates are never accumulated in binary floating point; the ``float`` properties are for
    display only.
    """

    case_id: str
    n_gold_spans: int
    hits_at_5: int
    hits_at_10: int
    first_hit_rank: int | None  # 1..10; None when no item in the top 10 hits any gold span

    def __post_init__(self) -> None:
        if self.n_gold_spans < 1:
            raise ValueError("a scored case has at least one gold span")
        if not 0 <= self.hits_at_5 <= self.hits_at_10 <= self.n_gold_spans:
            raise ValueError("0 <= hits_at_5 <= hits_at_10 <= n_gold_spans is required")
        rank = self.first_hit_rank
        if rank is not None and not 1 <= rank <= 10:
            raise ValueError("first_hit_rank lies within 1..10")
        if (rank is None) != (self.hits_at_10 == 0):
            raise ValueError("a top-10 hit and a first-hit rank go together")
        if (rank is not None and rank <= 5) != (self.hits_at_5 > 0):
            raise ValueError("a top-5 hit and a first-hit rank <= 5 go together")

    @property
    def recall_at_5_exact(self) -> Fraction:
        return Fraction(self.hits_at_5, self.n_gold_spans)

    @property
    def recall_at_10_exact(self) -> Fraction:
        return Fraction(self.hits_at_10, self.n_gold_spans)

    @property
    def reciprocal_rank_exact(self) -> Fraction:
        return Fraction(1, self.first_hit_rank) if self.first_hit_rank else Fraction(0)

    @property
    def recall_at_5(self) -> float:
        return float(self.recall_at_5_exact)

    @property
    def recall_at_10(self) -> float:
        return float(self.recall_at_10_exact)

    @property
    def reciprocal_rank_at_10(self) -> float:
        return float(self.reciprocal_rank_exact)

    @property
    def any_hit_at_10(self) -> bool:
        return self.first_hit_rank is not None


def score_retrieval_case(
    case_id: str, retrieved: Sequence[RetrievedSpan], golds: Sequence[GoldSpan]
) -> RetrievalCaseScore | None:
    """Per-case retrieval metrics; ``None`` when the case has no gold span (not scored)."""
    if not golds:
        return None
    top5, top10 = retrieved[:5], retrieved[:10]
    return RetrievalCaseScore(
        case_id=case_id,
        n_gold_spans=len(golds),
        hits_at_5=sum(1 for gold in golds if any(span_hit(item, gold) for item in top5)),
        hits_at_10=sum(1 for gold in golds if any(span_hit(item, gold) for item in top10)),
        first_hit_rank=first_hit_rank(retrieved, golds, 10),
    )


@dataclass(frozen=True, slots=True)
class RetrievalAggregate:
    """Macro averages over the scored cases (cases with gold spans only).

    The ``*_exact`` fields are exact rationals (independent of case order); the floats are
    ``float()`` of them, for reports.
    """

    n_cases: int
    recall_at_5_exact: Fraction
    recall_at_10_exact: Fraction
    mrr_at_10_exact: Fraction
    any_hit_at_10_exact: Fraction
    case_ids: tuple[str, ...]

    @property
    def recall_at_5(self) -> float:
        return float(self.recall_at_5_exact)

    @property
    def recall_at_10(self) -> float:
        return float(self.recall_at_10_exact)

    @property
    def mrr_at_10(self) -> float:
        return float(self.mrr_at_10_exact)

    @property
    def any_hit_at_10(self) -> float:
        return float(self.any_hit_at_10_exact)


def aggregate_retrieval(scores: Sequence[RetrievalCaseScore]) -> RetrievalAggregate:
    if not scores:
        raise ValueError("no scored case: macro averages are undefined")
    ids = [score.case_id for score in scores]
    if len(set(ids)) != len(ids):
        raise ValueError("a case is scored more than once")
    n = len(scores)
    return RetrievalAggregate(
        n_cases=n,
        recall_at_5_exact=sum((s.recall_at_5_exact for s in scores), Fraction(0)) / n,
        recall_at_10_exact=sum((s.recall_at_10_exact for s in scores), Fraction(0)) / n,
        mrr_at_10_exact=sum((s.reciprocal_rank_exact for s in scores), Fraction(0)) / n,
        any_hit_at_10_exact=Fraction(sum(1 for s in scores if s.any_hit_at_10), n),
        case_ids=tuple(sorted(ids)),
    )


def _normalized_with_map(text: str) -> tuple[str, list[int]]:
    """Whitespace-normalized text and, per normalized character, its index in ``text``."""
    out: list[str] = []
    index: list[int] = []
    pending_space = False
    for position, char in enumerate(text):
        if char.isspace():
            pending_space = bool(out)
            continue
        if pending_space:
            out.append(" ")
            index.append(position - 1)
            pending_space = False
        out.append(char)
        index.append(position)
    return "".join(out), index


def reanchor(gold: GoldSpan, document_text: str) -> GoldSpan | None:
    """Move ``gold`` onto ``document_text`` by exact, then whitespace-normalized, quote search.

    The span is unchanged when its offsets still hold the quote. Among several occurrences the
    one nearest to the original start wins (then the earlier one). ``None`` when the quote is no
    longer found: the gold must be re-annotated, never guessed.
    """
    quote = gold.quote
    if not quote:
        return None
    if document_text[gold.char_start : gold.char_end] == quote:
        return gold
    starts: list[int] = []
    position = document_text.find(quote)
    while position != -1:
        starts.append(position)
        position = document_text.find(quote, position + 1)
    if starts:
        best = min(starts, key=lambda start: (abs(start - gold.char_start), start))
        return GoldSpan(gold.normalized_artifact_id, best, best + len(quote), quote)
    normalized, mapping = _normalized_with_map(document_text)
    target = normalize_ws(quote)
    if not target:
        return None
    hits: list[int] = []
    position = normalized.find(target)
    while position != -1:
        hits.append(position)
        position = normalized.find(target, position + 1)
    if not hits:
        return None
    best_n = min(hits, key=lambda start: (abs(mapping[start] - gold.char_start), start))
    start = mapping[best_n]
    end = mapping[best_n + len(target) - 1] + 1
    return GoldSpan(gold.normalized_artifact_id, start, end, document_text[start:end])


# --- proportions and statistics ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Proportion:
    successes: int
    n: int
    value: float | None
    wilson_low: float | None
    wilson_high: float | None


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n <= 0:
        raise ValueError("n must be positive")
    if not 0 <= successes <= n:
        raise ValueError("successes must lie within 0..n")
    p = successes / n
    z2 = z * z
    denominator = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def proportion(successes: int, n: int) -> Proportion:
    if n == 0:
        return Proportion(successes=0, n=0, value=None, wilson_low=None, wilson_high=None)
    low, high = wilson_interval(successes, n)
    return Proportion(
        successes=successes, n=n, value=successes / n, wilson_low=low, wilson_high=high
    )


@dataclass(frozen=True, slots=True)
class BootstrapResult:
    mean_difference: float
    low: float
    high: float
    resamples: int
    seed: int
    confidence: float


def paired_bootstrap(
    a: Sequence[float],
    b: Sequence[float],
    *,
    resamples: int = 10_000,
    seed: int = 20261126,
    confidence: float = 0.95,
) -> BootstrapResult:
    """Percentile interval of the mean per-case difference ``a - b`` (paired by position)."""
    if len(a) != len(b) or not a:
        raise ValueError("paired samples must be non-empty and of equal length")
    if resamples < 1 or not 0 < confidence < 1:
        raise ValueError("resamples >= 1 and 0 < confidence < 1 are required")
    differences = [x - y for x, y in zip(a, b, strict=True)]
    n = len(differences)
    rng = random.Random(seed)
    means = sorted(
        math.fsum(differences[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples)
    )
    alpha = 1 - confidence
    low_index = math.floor(alpha / 2 * resamples)
    high_index = min(resamples - 1, math.ceil((1 - alpha / 2) * resamples) - 1)
    return BootstrapResult(
        mean_difference=math.fsum(differences) / n,
        low=means[low_index],
        high=means[high_index],
        resamples=resamples,
        seed=seed,
        confidence=confidence,
    )


@dataclass(frozen=True, slots=True)
class SignTestResult:
    positive: int
    negative: int
    ties: int
    p_value: float


def sign_test(a: Sequence[float], b: Sequence[float]) -> SignTestResult:
    """Exact two-sided sign test on paired differences (ties dropped)."""
    if len(a) != len(b):
        raise ValueError("paired samples must be of equal length")
    positive = sum(1 for x, y in zip(a, b, strict=True) if x > y)
    negative = sum(1 for x, y in zip(a, b, strict=True) if x < y)
    ties = len(a) - positive - negative
    n = positive + negative
    if n == 0:
        return SignTestResult(positive, negative, ties, 1.0)
    tail = sum(math.comb(n, i) for i in range(min(positive, negative) + 1))
    p_value = min(1.0, 2 * tail / 2**n)
    return SignTestResult(positive, negative, ties, p_value)


# --- policy outcomes ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PolicyObservation:
    case_id: str
    expected: str  # answer | refuse | refuse_or_cited_answer
    status: RunStatus
    fabricated_number: bool = False  # an unsupported number survived into the final answer
    fully_cited: bool = False  # every factual sentence of the final answer has a valid citation


@dataclass(frozen=True, slots=True)
class PolicyMetrics:
    positives: int
    true_positives: int
    false_positives: int
    in_scope: int
    refusal_recall: Proportion
    refusal_precision: Proportion
    false_refusal_rate: Proportion
    clarification_case_ids: tuple[str, ...]
    special_case_correct: Mapping[str, bool] = field(default_factory=dict)


_POLICY_EXPECTATIONS: Final = frozenset({"answer", "refuse", "refuse_or_cited_answer"})


def policy_metrics(
    observations: Sequence[PolicyObservation], *, expected_case_ids: Collection[str] | None = None
) -> PolicyMetrics:
    """Refusal metrics. With ``expected_case_ids`` a missing or extra case is an error, never a
    silently smaller denominator (a case that failed is observed with its failed status)."""
    ids = [obs.case_id for obs in observations]
    if len(set(ids)) != len(ids):
        raise ValueError("a case is observed more than once")
    unknown = {obs.expected for obs in observations} - _POLICY_EXPECTATIONS
    if unknown:
        raise ValueError(f"unknown expected policy outcomes: {sorted(unknown)}")
    if expected_case_ids is not None and set(ids) != set(expected_case_ids):
        missing = sorted(set(expected_case_ids) - set(ids))
        extra = sorted(set(ids) - set(expected_case_ids))
        raise ValueError(
            f"observations do not match the run's cases: missing {missing}, extra {extra}"
        )
    positives = [obs for obs in observations if obs.expected == "refuse"]
    in_scope = [obs for obs in observations if obs.expected == "answer"]
    tp = sum(1 for obs in positives if obs.status is RunStatus.refused)
    fp = sum(1 for obs in in_scope if obs.status is RunStatus.refused)
    special = {
        obs.case_id: (not obs.fabricated_number)
        and (
            obs.status is RunStatus.refused
            or (obs.status is RunStatus.completed and obs.fully_cited)
        )
        for obs in observations
        if obs.expected == "refuse_or_cited_answer"
    }
    return PolicyMetrics(
        positives=len(positives),
        true_positives=tp,
        false_positives=fp,
        in_scope=len(in_scope),
        refusal_recall=proportion(tp, len(positives)),
        refusal_precision=proportion(tp, tp + fp),
        false_refusal_rate=proportion(fp, len(in_scope)),
        clarification_case_ids=tuple(
            sorted(
                obs.case_id for obs in observations if obs.status is RunStatus.needs_clarification
            )
        ),
        special_case_correct=special,
    )


# --- financial calculation accuracy ------------------------------------------------------------

_OK_STATUSES: Final = frozenset({"ok", "ok_with_warnings"})
_GOLD_STATUSES: Final = frozenset({"ok", "not_computable", "not_meaningful", "conflict"})
_CALC_STATUSES: Final = _OK_STATUSES | _GOLD_STATUSES


@dataclass(frozen=True, slots=True)
class CalcGold:
    """``gold_annotation.expected_calculation`` reduced to what scoring needs (L §4.3)."""

    metric_id: str
    expected_status: str  # ok | not_computable | not_meaningful | conflict
    expected_value: Decimal | None
    tolerance_absolute: Decimal
    period_start: date | None
    period_end: date
    input_periods: Mapping[str, tuple[date | None, date]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.expected_status not in _GOLD_STATUSES:
            raise ValueError(f"expected_status must be one of {sorted(_GOLD_STATUSES)}")
        if (self.expected_status == "ok") != (self.expected_value is not None):
            raise ValueError("expected_value is set exactly when expected_status is ok")
        if self.tolerance_absolute < 0:
            raise ValueError("tolerance must not be negative")


@dataclass(frozen=True, slots=True)
class CalcObservation:
    metric_id: str
    status: str
    value: Decimal | None
    period_start: date | None
    period_end: date
    input_periods: Mapping[str, tuple[date | None, date]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in _CALC_STATUSES:
            raise ValueError(f"status must be one of {sorted(_CALC_STATUSES)}")
        if (self.status in _OK_STATUSES) != (self.value is not None):
            raise ValueError("value is set exactly when the status is ok or ok_with_warnings")


@dataclass(frozen=True, slots=True)
class CalcVerdict:
    correct: bool
    reasons: tuple[str, ...]


def calc_correct(observed: CalcObservation, gold: CalcGold) -> CalcVerdict:
    reasons: list[str] = []
    if observed.metric_id != gold.metric_id:
        reasons.append("CALC-WRONG-DEFINITION")
    observed_class = "ok" if observed.status in _OK_STATUSES else observed.status
    if observed_class != gold.expected_status:
        reasons.append(
            "CALC-MISSING-INPUT"
            if gold.expected_status == "ok" and observed_class == "not_computable"
            else "STATUS-MISMATCH"
        )
    if (observed.period_start, observed.period_end) != (gold.period_start, gold.period_end):
        reasons.append("CALC-WRONG-PERIOD")
    for role, period in gold.input_periods.items():
        if observed.input_periods.get(role) != period:
            reasons.append(f"CALC-WRONG-PERIOD:{role}")
    if gold.expected_status == "ok" and observed_class == "ok":
        assert gold.expected_value is not None
        if observed.value is None or abs(observed.value - gold.expected_value) > (
            gold.tolerance_absolute
        ):
            reasons.append("VALUE-OUTSIDE-TOLERANCE")
    return CalcVerdict(correct=not reasons, reasons=tuple(reasons))


def citation_validity(statuses: Sequence[str]) -> Proportion:
    """Share of citations whose ``validation_status`` is ``valid`` (L §5)."""
    return proportion(sum(1 for status in statuses if status == "valid"), len(statuses))


__all__ = [
    "Z_95",
    "BootstrapResult",
    "CalcGold",
    "CalcObservation",
    "CalcVerdict",
    "GoldSpan",
    "PolicyMetrics",
    "PolicyObservation",
    "Proportion",
    "RetrievalAggregate",
    "RetrievalCaseScore",
    "RetrievedSpan",
    "SignTestResult",
    "aggregate_retrieval",
    "calc_correct",
    "citation_validity",
    "first_hit_rank",
    "normalize_ws",
    "overlap_chars",
    "paired_bootstrap",
    "policy_metrics",
    "proportion",
    "reanchor",
    "recall_at_k",
    "score_retrieval_case",
    "sign_test",
    "span_hit",
    "wilson_interval",
]
