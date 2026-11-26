"""Pre-registered, dev-only selection rules (H §2.2 steps 5-6; L §3.2, §3.4; N EV-U-06, EV-U-07).

Retrieval (H §2.2 step 5)
    The chunker is chosen by the highest **hybrid** macro Recall@10 on dev cases with gold spans.
    Differences below ``max(0.02, 1 / n_dev_cases_with_gold_spans)`` are ties, broken by hybrid
    Recall@5, then hybrid MRR@10, then lower embedding cost, then ``chunker_id`` (a total order).

Prompting strategy (L §3.2)
    Highest mean factual correctness on answered dev cases; ties (difference <= 0.05) broken by
    citation validity, then by lower mean prompt tokens, then P3 > P2 > P1.

Both rules read **dev cases only**. A cell may carry per-case results of any partition (reports
show dev and held-out side by side), but only scores of dev case ids are read, so replacing every
held-out value cannot change a selection (EV-U-06). Runs named as robustness runs (``qr-`` prefix,
QU-D-11 rule H9) are refused, and so are freezes that would list them in ``dev_run_ids``
(EV-U-07). Every hybrid cell must cover the same dev cases: macro averages over different case
sets are not comparable.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from cii.contracts.enums import ErrorCode, PromptStrategy, RetrieverMode
from cii.evaluation.errors import EvaluationError
from cii.evaluation.freeze import is_robustness_run
from cii.evaluation.metrics import RetrievalCaseScore, aggregate_retrieval

RETRIEVAL_TIE_FLOOR: Final = 0.02
PROMPT_TIE: Final = 0.05
_STRATEGY_PREFERENCE: Final = {PromptStrategy.P3: 0, PromptStrategy.P2: 1, PromptStrategy.P1: 2}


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
    """Results of one chunker x retriever cell (one run)."""

    chunker_id: str
    retriever_mode: RetrieverMode
    run_name: str
    case_scores: tuple[RetrievalCaseScore, ...]
    embedding_requests: int


@dataclass(frozen=True, slots=True)
class RankedChunker:
    chunker_id: str
    recall_at_10: float
    recall_at_5: float
    mrr_at_10: float
    embedding_requests: int
    tied_with_best: bool


@dataclass(frozen=True, slots=True)
class RetrievalSelection:
    chunker_id: str
    retriever_mode: RetrieverMode
    tie_threshold: float
    n_dev_cases_with_gold: int
    dev_case_ids: tuple[str, ...]
    ranking: tuple[RankedChunker, ...]
    run_names: tuple[str, ...]


def _dev_scores(cell: RetrievalCell, dev: frozenset[str]) -> list[RetrievalCaseScore]:
    return [score for score in cell.case_scores if score.case_id in dev]


def select_retrieval(
    cells: Sequence[RetrievalCell], *, dev_ids: Sequence[str]
) -> RetrievalSelection:
    if not cells:
        raise ValueError("no retrieval cell to select from")
    assert_selectable_runs([cell.run_name for cell in cells])
    dev = frozenset(dev_ids)
    hybrid = [cell for cell in cells if cell.retriever_mode is RetrieverMode.hybrid]
    if not hybrid:
        raise ValueError("the selection rule needs hybrid cells")
    chunkers = [cell.chunker_id for cell in hybrid]
    if len(set(chunkers)) != len(chunkers):
        raise ValueError("one hybrid cell per chunker is required")
    case_sets = {frozenset(score.case_id for score in _dev_scores(cell, dev)) for cell in hybrid}
    if len(case_sets) != 1:
        raise ValueError("hybrid cells were scored on different dev case sets")
    (case_set,) = case_sets
    if not case_set:
        raise ValueError("no dev case with gold spans was scored")
    n = len(case_set)
    threshold = max(RETRIEVAL_TIE_FLOOR, 1 / n)
    aggregates = {cell.chunker_id: aggregate_retrieval(_dev_scores(cell, dev)) for cell in hybrid}
    costs = {cell.chunker_id: cell.embedding_requests for cell in hybrid}
    best_recall = max(agg.recall_at_10 for agg in aggregates.values())

    def tied(chunker: str) -> bool:
        return best_recall - aggregates[chunker].recall_at_10 < threshold

    def order(chunker: str) -> tuple[int, float, float, int, str]:
        agg = aggregates[chunker]
        return (
            0 if tied(chunker) else 1,
            -agg.recall_at_5,
            -agg.mrr_at_10,
            costs[chunker],
            chunker,
        )

    # Tied chunkers first (tie-breaks), then the rest by Recall@10, then the same tie-breaks.
    ranked = sorted(
        aggregates,
        key=lambda c: order(c) if tied(c) else (1, -aggregates[c].recall_at_10, *order(c)[1:]),
    )
    ranking = tuple(
        RankedChunker(
            chunker_id=chunker,
            recall_at_10=aggregates[chunker].recall_at_10,
            recall_at_5=aggregates[chunker].recall_at_5,
            mrr_at_10=aggregates[chunker].mrr_at_10,
            embedding_requests=costs[chunker],
            tied_with_best=tied(chunker),
        )
        for chunker in ranked
    )
    return RetrievalSelection(
        chunker_id=ranking[0].chunker_id,
        retriever_mode=RetrieverMode.hybrid,
        tie_threshold=threshold,
        n_dev_cases_with_gold=n,
        dev_case_ids=tuple(sorted(case_set)),
        ranking=ranking,
        run_names=tuple(sorted(cell.run_name for cell in cells)),
    )


# --- prompting strategy ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PromptCaseResult:
    case_id: str
    factual_correctness: float | None  # human rubric mean; None when the case was not answered
    citation_validity: float | None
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


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def select_prompt_strategy(
    cells: Sequence[PromptCell], *, dev_ids: Sequence[str]
) -> PromptSelection:
    if not cells:
        raise ValueError("no prompt cell to select from")
    assert_selectable_runs([cell.run_name for cell in cells])
    strategies = [cell.strategy for cell in cells]
    if len(set(strategies)) != len(strategies):
        raise ValueError("one cell per strategy is required")
    dev = frozenset(dev_ids)
    stats: dict[PromptStrategy, RankedStrategy] = {}
    for cell in cells:
        answered = [
            result
            for result in cell.case_results
            if result.case_id in dev and result.factual_correctness is not None
        ]
        if not answered:
            raise ValueError(f"{cell.strategy.value} answered no dev case")
        dev_results = [result for result in cell.case_results if result.case_id in dev]
        stats[cell.strategy] = RankedStrategy(
            strategy=cell.strategy,
            factual_correctness=_mean([r.factual_correctness or 0.0 for r in answered]),
            citation_validity=_mean(
                [r.citation_validity for r in answered if r.citation_validity is not None]
            ),
            mean_prompt_tokens=_mean([float(r.prompt_tokens) for r in dev_results]),
            answered_dev_cases=len(answered),
            tied_with_best=False,
        )
    best = max(item.factual_correctness for item in stats.values())

    def is_tied(item: RankedStrategy) -> bool:
        return best - item.factual_correctness <= PROMPT_TIE

    def order(item: RankedStrategy) -> tuple[int, float, float, float, int]:
        if is_tied(item):
            return (
                0,
                -item.citation_validity,
                item.mean_prompt_tokens,
                0.0,
                _STRATEGY_PREFERENCE[item.strategy],
            )
        return (
            1,
            -item.factual_correctness,
            -item.citation_validity,
            item.mean_prompt_tokens,
            _STRATEGY_PREFERENCE[item.strategy],
        )

    ranked = sorted(stats.values(), key=order)
    ranking = tuple(
        RankedStrategy(
            strategy=item.strategy,
            factual_correctness=item.factual_correctness,
            citation_validity=item.citation_validity,
            mean_prompt_tokens=item.mean_prompt_tokens,
            answered_dev_cases=item.answered_dev_cases,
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
    "PromptCaseResult",
    "PromptCell",
    "PromptSelection",
    "RankedChunker",
    "RankedStrategy",
    "RetrievalCell",
    "RetrievalSelection",
    "assert_selectable_runs",
    "select_prompt_strategy",
    "select_retrieval",
]
