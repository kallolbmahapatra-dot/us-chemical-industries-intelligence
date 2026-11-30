"""Pre-registered, dev-only selection rules (H §2.2 steps 3-6; L §3.2, §3.4; N EV-U-06, EV-U-07).

Retrieval (H §2.2 step 5; ``config/chunking.v1.0.yaml`` ``experiment.selection_rule``)
    Candidates are the **hybrid** configurations of the dev grid: a chunker plus its tuned
    parameters (``rrf_k``, ``dense_k``, ``lexical_k``; step 3). The winner has the highest macro
    Recall@10 on dev cases with gold spans. Differences below
    ``max(0.02, 1 / n_dev_cases_with_gold_spans)`` are ties, broken by Recall@5, then MRR@10,
    then lower embedding cost, then ``chunker_id``, then the canonical parameter string (a total
    order). The selected chunker **and** parameters are what the retrieval freeze records.

Prompting strategy (L §3.2)
    Highest mean factual correctness on answered dev cases; ties (difference <= 0.05) broken by
    citation validity, then by lower mean prompt tokens, then P3 > P2 > P1.

Exact arithmetic. Both thresholds are rational and sit exactly where real results land (e.g.
Recall@10 of 0.3 vs 0.1 with five dev cases differ by exactly 1/5). Every comparison is made on
``Fraction`` values, so binary floating point can never turn a non-tie into a tie or the reverse.

Both rules read **dev cases only**. A cell may carry per-case results of any partition (reports
show dev and held-out side by side), but only scores of dev case ids are read, so replacing every
held-out value cannot change a selection (EV-U-06). Runs named as robustness runs (``qr-``
prefix, any case; QU-D-11 rule H9) are refused, and so are freezes that would list them in
``dev_run_ids`` (EV-U-07). Candidates must cover the same dev cases: means over different case
sets are not comparable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Final

from cii.contracts.enums import ErrorCode, PromptStrategy, RetrieverMode
from cii.contracts.ids import canonical_json
from cii.evaluation.dataset import assert_dev_case_ids
from cii.evaluation.errors import EvaluationError
from cii.evaluation.freeze import is_robustness_run
from cii.evaluation.metrics import RetrievalAggregate, RetrievalCaseScore, aggregate_retrieval

RETRIEVAL_TIE_FLOOR: Final = Fraction(1, 50)  # 0.02
PROMPT_TIE: Final = Fraction(1, 20)  # 0.05
TUNED_PARAMETERS: Final = frozenset({"rrf_k", "dense_k", "lexical_k"})
_STRATEGY_PREFERENCE: Final = {PromptStrategy.P3: 0, PromptStrategy.P2: 1, PromptStrategy.P1: 2}

Params = tuple[tuple[str, int], ...]


def as_params(values: Mapping[str, int] | None) -> Params:
    """Canonical, validated parameter tuple (sorted names; positive integers only)."""
    items = dict(values or {})
    unknown = sorted(set(items) - TUNED_PARAMETERS)
    if unknown:
        raise ValueError(f"unknown retrieval parameters: {unknown}")
    for name, value in items.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    return tuple(sorted(items.items()))


def params_label(params: Params) -> str:
    return canonical_json(dict(params))


def assert_selectable_runs(run_names: Sequence[str]) -> None:
    """Refuse robustness runs in a selection report or a freeze's ``dev_run_ids`` (EV-U-07)."""
    marked = sorted(name for name in run_names if is_robustness_run(name))
    if marked:
        raise EvaluationError(
            ErrorCode.EVAL_SELECTION_INVALID,
            {"failure": "robustness_run_in_selection", "first": marked[0]},
        )


# --- retrieval ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RetrievalCell:
    """Results of one chunker x retriever x parameter cell (one run)."""

    chunker_id: str
    retriever_mode: RetrieverMode
    run_name: str
    case_scores: tuple[RetrievalCaseScore, ...]
    embedding_requests: int
    params: Params = ()


@dataclass(frozen=True, slots=True)
class RankedChunker:
    chunker_id: str
    params: Params
    recall_at_10: float
    recall_at_5: float
    mrr_at_10: float
    embedding_requests: int
    tied_with_best: bool


@dataclass(frozen=True, slots=True)
class RetrievalSelection:
    chunker_id: str
    retriever_mode: RetrieverMode
    params: Params
    tie_threshold: Fraction
    n_dev_cases_with_gold: int
    dev_case_ids: tuple[str, ...]
    ranking: tuple[RankedChunker, ...]
    run_names: tuple[str, ...]

    def frozen_config(self) -> dict[str, str | int]:
        """The selection's part of the retrieval freeze (with the other frozen fields added)."""
        return {
            "chunker_id": self.chunker_id,
            "retriever_mode": self.retriever_mode.value,
            **dict(self.params),
        }


def _dev_scores(cell: RetrievalCell, dev: frozenset[str]) -> list[RetrievalCaseScore]:
    return [score for score in cell.case_scores if score.case_id in dev]


def select_retrieval(
    cells: Sequence[RetrievalCell], *, dev_ids: Sequence[str]
) -> RetrievalSelection:
    if not cells:
        raise ValueError("no retrieval cell to select from")
    assert_selectable_runs([cell.run_name for cell in cells])
    assert_dev_case_ids(dev_ids)
    dev = frozenset(dev_ids)
    hybrid = [cell for cell in cells if cell.retriever_mode is RetrieverMode.hybrid]
    if not hybrid:
        raise ValueError("the selection rule needs hybrid cells")
    keys = [(cell.chunker_id, as_params(dict(cell.params))) for cell in hybrid]
    if len(set(keys)) != len(keys):
        raise ValueError("one hybrid cell per chunker and parameter set is required")
    case_sets = {frozenset(score.case_id for score in _dev_scores(cell, dev)) for cell in hybrid}
    if len(case_sets) != 1:
        raise ValueError("hybrid cells were scored on different dev case sets")
    (case_set,) = case_sets
    if not case_set:
        raise ValueError("no dev case with gold spans was scored")
    n = len(case_set)
    threshold = max(RETRIEVAL_TIE_FLOOR, Fraction(1, n))
    aggregates: dict[tuple[str, Params], RetrievalAggregate] = {}
    costs: dict[tuple[str, Params], int] = {}
    for key, cell in zip(keys, hybrid, strict=True):
        aggregates[key] = aggregate_retrieval(_dev_scores(cell, dev))
        costs[key] = cell.embedding_requests
    best_recall = max(agg.recall_at_10_exact for agg in aggregates.values())

    def tied(key: tuple[str, Params]) -> bool:
        return best_recall - aggregates[key].recall_at_10_exact < threshold

    def order(key: tuple[str, Params]) -> tuple[int, Fraction, Fraction, Fraction, int, str, str]:
        agg = aggregates[key]
        # Tied candidates first, by the tie-breaks; the rest by Recall@10, then the same breaks.
        primary = Fraction(0) if tied(key) else -agg.recall_at_10_exact
        return (
            0 if tied(key) else 1,
            primary,
            -agg.recall_at_5_exact,
            -agg.mrr_at_10_exact,
            costs[key],
            key[0],
            params_label(key[1]),
        )

    ranked = sorted(aggregates, key=order)
    ranking = tuple(
        RankedChunker(
            chunker_id=key[0],
            params=key[1],
            recall_at_10=aggregates[key].recall_at_10,
            recall_at_5=aggregates[key].recall_at_5,
            mrr_at_10=aggregates[key].mrr_at_10,
            embedding_requests=costs[key],
            tied_with_best=tied(key),
        )
        for key in ranked
    )
    return RetrievalSelection(
        chunker_id=ranking[0].chunker_id,
        retriever_mode=RetrieverMode.hybrid,
        params=ranking[0].params,
        tie_threshold=threshold,
        n_dev_cases_with_gold=n,
        dev_case_ids=tuple(sorted(case_set)),
        ranking=ranking,
        run_names=tuple(sorted(cell.run_name for cell in cells)),
    )


# --- prompting strategy ------------------------------------------------------------------------

Score = Fraction | Decimal | float


@dataclass(frozen=True, slots=True)
class PromptCaseResult:
    case_id: str
    # Human-rubric mean; None when the case was not answered. Pass a Fraction (or Decimal) to keep
    # the rubric's exact value; a float is read through its shortest decimal form.
    factual_correctness: Score | None
    citation_validity: Score | None
    prompt_tokens: int


@dataclass(frozen=True, slots=True)
class PromptCell:
    strategy: PromptStrategy
    run_name: str
    case_results: tuple[PromptCaseResult, ...]


@dataclass(frozen=True, slots=True)
class RankedStrategy:
    strategy: PromptStrategy
    factual_correctness: float
    citation_validity: float
    mean_prompt_tokens: float
    answered_dev_cases: int
    tied_with_best: bool


@dataclass(frozen=True, slots=True)
class PromptSelection:
    strategy: PromptStrategy
    ranking: tuple[RankedStrategy, ...]
    run_names: tuple[str, ...]


def _exact(value: Score) -> Fraction:
    return value if isinstance(value, Fraction) else Fraction(str(value))


def _mean(values: Sequence[Fraction]) -> Fraction:
    return sum(values, Fraction(0)) / len(values) if values else Fraction(0)


@dataclass(frozen=True, slots=True)
class _Stats:
    strategy: PromptStrategy
    correctness: Fraction
    validity: Fraction
    tokens: Fraction
    answered: int


def select_prompt_strategy(
    cells: Sequence[PromptCell], *, dev_ids: Sequence[str]
) -> PromptSelection:
    if not cells:
        raise ValueError("no prompt cell to select from")
    assert_selectable_runs([cell.run_name for cell in cells])
    strategies = [cell.strategy for cell in cells]
    if len(set(strategies)) != len(strategies):
        raise ValueError("one cell per strategy is required")
    assert_dev_case_ids(dev_ids)
    dev = frozenset(dev_ids)
    covered = {
        frozenset(r.case_id for r in cell.case_results if r.case_id in dev) for cell in cells
    }
    if len(covered) != 1:
        raise ValueError("strategy cells were run on different dev case sets")
    stats: dict[PromptStrategy, _Stats] = {}
    for cell in cells:
        dev_results = [result for result in cell.case_results if result.case_id in dev]
        answered = [r for r in dev_results if r.factual_correctness is not None]
        if not answered:
            raise ValueError(f"{cell.strategy.value} answered no dev case")
        stats[cell.strategy] = _Stats(
            strategy=cell.strategy,
            correctness=_mean([_exact(r.factual_correctness) for r in answered]),  # type: ignore[arg-type]
            validity=_mean(
                [_exact(r.citation_validity) for r in answered if r.citation_validity is not None]
            ),
            tokens=_mean([Fraction(r.prompt_tokens) for r in dev_results]),
            answered=len(answered),
        )
    best = max(item.correctness for item in stats.values())

    def is_tied(item: _Stats) -> bool:
        return best - item.correctness <= PROMPT_TIE

    def order(item: _Stats) -> tuple[int, Fraction, Fraction, Fraction, int]:
        primary = Fraction(0) if is_tied(item) else -item.correctness
        return (
            0 if is_tied(item) else 1,
            primary,
            -item.validity,
            item.tokens,
            _STRATEGY_PREFERENCE[item.strategy],
        )

    ranked = sorted(stats.values(), key=order)
    ranking = tuple(
        RankedStrategy(
            strategy=item.strategy,
            factual_correctness=float(item.correctness),
            citation_validity=float(item.validity),
            mean_prompt_tokens=float(item.tokens),
            answered_dev_cases=item.answered,
            tied_with_best=is_tied(item),
        )
        for item in ranked
    )
    return PromptSelection(
        strategy=ranking[0].strategy,
        ranking=ranking,
        run_names=tuple(sorted(cell.run_name for cell in cells)),
    )


__all__ = [
    "PROMPT_TIE",
    "RETRIEVAL_TIE_FLOOR",
    "TUNED_PARAMETERS",
    "Params",
    "PromptCaseResult",
    "PromptCell",
    "PromptSelection",
    "RankedChunker",
    "RankedStrategy",
    "RetrievalCell",
    "RetrievalSelection",
    "as_params",
    "assert_selectable_runs",
    "params_label",
    "select_prompt_strategy",
    "select_retrieval",
]
