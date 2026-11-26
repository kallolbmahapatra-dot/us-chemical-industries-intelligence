"""Retrieval experiment protocol (L §3.1; H §2.2 steps 3-7; O §3.1).

``run_dev_grid`` scores every chunker x retriever cell on **dev** cases with gold spans; a case
outside the dev subset makes it fail with ``EVAL_HELDOUT_LOCKED`` before any retrieval is made.
``run_heldout_confirmation`` runs the single frozen configuration once under a retrieval freeze
(it may include held-out cases; without a matching freeze it refuses to run). Selection itself is
``selection.select_retrieval``; ``render_selection_report`` writes the dev-only report committed
before the freeze (``reports/retrieval_selection_<date>.md``).

The grid runner is retriever-agnostic: a ``RankedRetriever`` returns ranked spans for a case,
chunker and mode. The production adapter wraps ``HybridRetriever`` over the experiment index of a
chunker (``spans_from_result`` maps ``RetrievedChunk`` items onto normalized-artifact spans). A
report states its data provenance: results on synthetic fixtures are labelled as such and are
never corpus-quality evidence.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.enums import ErrorCode, EvaluationFreezeKind, RetrieverMode
from cii.contracts.evaluation import EvaluationFreezeRecord
from cii.contracts.retrieval import RetrievalResult
from cii.evaluation.errors import EvaluationError
from cii.evaluation.metrics import (
    GoldSpan,
    RetrievalCaseScore,
    RetrievedSpan,
    aggregate_retrieval,
    score_retrieval_case,
)
from cii.evaluation.selection import RetrievalCell, RetrievalSelection, assert_selectable_runs

DataProvenance = Literal["synthetic_fixture", "frozen_corpus"]
ALL_MODES: tuple[RetrieverMode, ...] = (
    RetrieverMode.dense,
    RetrieverMode.lexical,
    RetrieverMode.hybrid,
)


@dataclass(frozen=True, slots=True)
class RetrievalExperimentCase:
    case_id: str
    query_text: str
    golds: tuple[GoldSpan, ...]


@dataclass(frozen=True, slots=True)
class RankedOutput:
    items: tuple[RetrievedSpan, ...]
    embedding_requests: int = 0


@runtime_checkable
class RankedRetriever(Protocol):
    def rank(
        self, case: RetrievalExperimentCase, *, chunker_id: str, mode: RetrieverMode, k: int
    ) -> RankedOutput: ...


@dataclass(frozen=True, slots=True)
class GridResult:
    cells: tuple[RetrievalCell, ...]
    unscored_case_ids: tuple[str, ...]  # cases without gold spans (not part of the macro mean)
    provenance: DataProvenance


def _score_cell(
    cases: Sequence[RetrievalExperimentCase],
    retriever: RankedRetriever,
    *,
    chunker_id: str,
    mode: RetrieverMode,
    k: int,
) -> tuple[list[RetrievalCaseScore], int]:
    scores: list[RetrievalCaseScore] = []
    requests = 0
    for case in cases:
        output = retriever.rank(case, chunker_id=chunker_id, mode=mode, k=k)
        requests += output.embedding_requests
        score = score_retrieval_case(case.case_id, output.items[:k], case.golds)
        if score is not None:
            scores.append(score)
    return scores, requests


def run_dev_grid(
    cases: Sequence[RetrievalExperimentCase],
    *,
    dev_ids: Sequence[str],
    chunker_ids: Sequence[str],
    retriever: RankedRetriever,
    run_prefix: str,
    provenance: DataProvenance,
    modes: Sequence[RetrieverMode] = ALL_MODES,
    final_k: int = 10,
) -> GridResult:
    if final_k < 10:
        raise ValueError("Recall@10 and MRR@10 need final_k >= 10")
    dev = set(dev_ids)
    outside = sorted(case.case_id for case in cases if case.case_id not in dev)
    if outside:
        raise EvaluationError(
            ErrorCode.EVAL_HELDOUT_LOCKED, {"heldout_selected": len(outside), "first": outside[0]}
        )
    if len(chunker_ids) < 3:
        raise ValueError("the protocol compares at least three chunking strategies (L §3.1)")
    cells: list[RetrievalCell] = []
    for chunker_id in chunker_ids:
        for mode in modes:
            scores, requests = _score_cell(
                cases, retriever, chunker_id=chunker_id, mode=mode, k=final_k
            )
            cells.append(
                RetrievalCell(
                    chunker_id=chunker_id,
                    retriever_mode=mode,
                    run_name=f"{run_prefix}-{chunker_id}-{mode.value}",
                    case_scores=tuple(scores),
                    embedding_requests=requests,
                )
            )
    assert_selectable_runs([cell.run_name for cell in cells])
    unscored = tuple(sorted(case.case_id for case in cases if not case.golds))
    return GridResult(cells=tuple(cells), unscored_case_ids=unscored, provenance=provenance)


def run_heldout_confirmation(
    cases: Sequence[RetrievalExperimentCase],
    *,
    freeze: EvaluationFreezeRecord | None,
    retriever: RankedRetriever,
    run_name: str,
    final_k: int = 10,
) -> RetrievalCell:
    """One run of the frozen configuration (H §2.2 step 7); refuses to run without the freeze."""
    if freeze is None:
        raise EvaluationError(ErrorCode.EVAL_HELDOUT_LOCKED, {"failure": "no_retrieval_freeze"})
    if freeze.freeze_kind is not EvaluationFreezeKind.retrieval:
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "freeze_kind"})
    chunker = freeze.frozen_config.get("chunker_id")
    mode = freeze.frozen_config.get("retriever_mode")
    if not isinstance(chunker, str) or not isinstance(mode, str):
        raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "frozen_fields"})
    assert_selectable_runs([run_name])
    retriever_mode = RetrieverMode(mode)
    scores, requests = _score_cell(
        cases, retriever, chunker_id=chunker, mode=retriever_mode, k=final_k
    )
    return RetrievalCell(
        chunker_id=chunker,
        retriever_mode=retriever_mode,
        run_name=run_name,
        case_scores=tuple(scores),
        embedding_requests=requests,
    )


def spans_from_result(
    result: RetrievalResult, artifact_of: Callable[[UUID], UUID | None]
) -> tuple[RetrievedSpan, ...]:
    """Ranked spans of a ``RetrievalResult``; ``artifact_of`` maps chunk_id -> normalized artifact.

    An item whose chunk has no known normalized artifact keeps its text (the quote rule can still
    hit) but gets the nil UUID, so the offset rule can never match it by accident.
    """
    nil = UUID(int=0)
    spans: list[RetrievedSpan] = []
    for item in sorted(result.items, key=lambda chunk: chunk.scores.final_rank):
        artifact = artifact_of(item.chunk_id) or nil
        spans.append(
            RetrievedSpan(
                normalized_artifact_id=artifact,
                char_start=item.locator.char_start,
                char_end=max(item.locator.char_start, item.locator.char_end),
                text=item.text,
            )
        )
    return tuple(spans)


def render_selection_report(
    grid: GridResult,
    selection: RetrievalSelection,
    *,
    title: str,
    corpus_label: str,
) -> str:
    """The dev-only selection report (L §3.1); held-out results never appear in it."""
    banner = (
        "> **SYNTHETIC FIXTURE RESULT — harness verification only. Not corpus-quality evidence; "
        "no selection or freeze may be based on it.**"
        if grid.provenance == "synthetic_fixture"
        else "> Frozen-corpus dev results. Held-out cases are excluded by construction."
    )
    lines = [
        f"# {title}",
        "",
        banner,
        "",
        f"* Corpus: {corpus_label}",
        (
            f"* Dev cases with gold spans: {selection.n_dev_cases_with_gold} "
            f"({', '.join(selection.dev_case_ids)})"
        ),
        f"* Dev cases without gold spans (not scored): {len(grid.unscored_case_ids)}",
        f"* Tie threshold: max(0.02, 1/n) = {selection.tie_threshold:.4f}",
        "",
        "## Dev metrics per chunker x retriever",
        "",
        "| Chunker | Retriever | Recall@5 | Recall@10 | MRR@10 | any-hit@10 | Embedding requests |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    dev = set(selection.dev_case_ids)
    for cell in grid.cells:
        scores = [score for score in cell.case_scores if score.case_id in dev]
        if not scores:
            lines.append(
                f"| {cell.chunker_id} | {cell.retriever_mode.value} | – | – | – | – | "
                f"{cell.embedding_requests} |"
            )
            continue
        agg = aggregate_retrieval(scores)
        lines.append(
            f"| {cell.chunker_id} | {cell.retriever_mode.value} | {agg.recall_at_5:.3f} | "
            f"{agg.recall_at_10:.3f} | {agg.mrr_at_10:.3f} | {agg.any_hit_at_10:.3f} | "
            f"{cell.embedding_requests} |"
        )
    lines += [
        "",
        "## Selection (hybrid, dev only)",
        "",
        "| Rank | Chunker | Recall@10 | Recall@5 | MRR@10 | Cost | Tied with best |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]
    for rank, item in enumerate(selection.ranking, start=1):
        lines.append(
            f"| {rank} | {item.chunker_id} | {item.recall_at_10:.3f} | {item.recall_at_5:.3f} | "
            f"{item.mrr_at_10:.3f} | {item.embedding_requests} | "
            f"{'yes' if item.tied_with_best else 'no'} |"
        )
    lines += [
        "",
        f"**Selected:** `{selection.chunker_id}` with `{selection.retriever_mode.value}`.",
        "",
    ]
    return "\n".join(lines)


__all__ = [
    "ALL_MODES",
    "DataProvenance",
    "GridResult",
    "RankedOutput",
    "RankedRetriever",
    "RetrievalExperimentCase",
    "render_selection_report",
    "run_dev_grid",
    "run_heldout_confirmation",
    "spans_from_result",
]
