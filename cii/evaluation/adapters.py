"""Production ``RankedRetriever`` for the retrieval experiment grid (L §3.1; H §2.2).

``HybridRankedRetriever`` runs the real ``HybridRetriever`` (dense, BM25 or RRF hybrid over the
D06 roll-up) against the **experiment index of each chunker** and reduces the result to the
ranked spans the L §5 metrics score. Per case, the scope comes from the case's binding (the
"selected issuers" and, when the binding names them, the bound filings' accessions); nothing is
inferred from the question.

The grid's tuned parameters map onto the request: ``rrf_k``, ``dense_k`` and ``lexical_k`` (H §2.2
step 3). ``final_k`` is the grid's ``k`` (10 for Recall@10 / MRR@10). The adapter counts one
query-embedding request for every dense or hybrid call it makes (an upper bound: the retriever's
in-process query cache may answer repeats without a request).

Span offsets: a chunk's ``locator.char_start`` / ``char_end`` are offsets in its normalized
document, so the span metric compares them with gold spans of the same normalized artifact
(``spans_from_result`` maps ``chunk_id`` to ``normalized_artifact_id`` through the document
repository).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol
from uuid import UUID

from cii.contracts.documents import Chunk
from cii.contracts.enums import ErrorCode, RetrieverMode
from cii.contracts.ids import Accession
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest, RetrievalResult
from cii.evaluation.errors import EvaluationError
from cii.evaluation.retrieval_experiment import (
    RankedOutput,
    RetrievalExperimentCase,
    spans_from_result,
)

MAX_FINAL_K: Final = 30  # RetrievalRequest bound
_REQUEST_PARAMETERS: Final = frozenset({"rrf_k", "dense_k", "lexical_k"})


class Retriever(Protocol):
    def retrieve(self, req: RetrievalRequest) -> RetrievalResult: ...


class ChunkLookup(Protocol):
    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]: ...


@dataclass(frozen=True, slots=True)
class CaseScope:
    """The binding of one case reduced to retrieval filters."""

    issuer_ids: tuple[UUID, ...]
    accessions: tuple[Accession, ...] = ()


class HybridRankedRetriever:
    """``RankedRetriever`` over ``HybridRetrieverImpl`` and one experiment index per chunker."""

    def __init__(
        self,
        retriever: Retriever,
        chunks: ChunkLookup,
        *,
        index_for_chunker: Mapping[str, str],
        scopes: Mapping[str, CaseScope],
    ) -> None:
        if len(set(index_for_chunker.values())) != len(index_for_chunker):
            raise ValueError("each chunker needs its own experiment index")
        self._retriever = retriever
        self._chunks = chunks
        self._indexes = dict(index_for_chunker)
        self._scopes = dict(scopes)
        self._artifacts: dict[UUID, UUID | None] = {}

    def _artifact_of(self, chunk_id: UUID) -> UUID | None:
        return self._artifacts.get(chunk_id)

    def _resolve(self, result: RetrievalResult) -> None:
        unknown = [item.chunk_id for item in result.items if item.chunk_id not in self._artifacts]
        if not unknown:
            return
        found = {chunk.chunk_id: chunk.normalized_artifact_id for chunk in self._chunks.get_chunks(unknown)}
        for chunk_id in unknown:
            self._artifacts[chunk_id] = found.get(chunk_id)

    def rank(
        self,
        case: RetrievalExperimentCase,
        *,
        chunker_id: str,
        mode: RetrieverMode,
        k: int,
        params: Mapping[str, int],
    ) -> RankedOutput:
        index_id = self._indexes.get(chunker_id)
        if index_id is None:
            raise ValueError(f"no experiment index is configured for chunker {chunker_id}")
        scope = self._scopes.get(case.case_id)
        if scope is None or not scope.issuer_ids:
            raise EvaluationError(
                ErrorCode.EVAL_SELECTION_INVALID, {"failure": "case_without_binding_scope"}
            )
        unknown = set(params) - _REQUEST_PARAMETERS
        if unknown:
            raise ValueError(f"unsupported retrieval parameters: {sorted(unknown)}")
        if not 1 <= k <= MAX_FINAL_K:
            raise ValueError(f"k must lie within 1..{MAX_FINAL_K}")
        request = RetrievalRequest(
            query_text=case.query_text,
            filters=RetrievalFilters(
                issuer_ids=list(scope.issuer_ids),
                accessions=list(scope.accessions) or None,
            ),
            mode=mode.value,
            final_k=k,
            index_id=index_id,
            **{name: int(value) for name, value in params.items()},
        )
        result = self._retriever.retrieve(request)
        self._resolve(result)
        return RankedOutput(
            items=spans_from_result(result, self._artifact_of),
            embedding_requests=0 if mode is RetrieverMode.lexical else 1,
        )


__all__ = ["CaseScope", "ChunkLookup", "HybridRankedRetriever", "Retriever"]
