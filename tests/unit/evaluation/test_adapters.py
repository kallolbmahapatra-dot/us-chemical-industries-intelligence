"""``HybridRankedRetriever``: the production ranked retriever of the experiment grid (L §3.1).

The wrapped retriever is a recording fake returning synthetic chunks; the grid run at the end is a
harness check on synthetic ids, never a corpus-quality result.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID, uuid5

import pytest

from cii.contracts.enums import ErrorCode, RetrieverMode
from cii.contracts.ids import NS_CII
from cii.contracts.retrieval import RetrievalRequest, RetrievalResult
from cii.evaluation.adapters import CaseScope, HybridRankedRetriever
from cii.evaluation.errors import EvaluationError
from cii.evaluation.metrics import GoldSpan
from cii.evaluation.retrieval_experiment import RetrievalExperimentCase, run_dev_grid
from tests.fakes.agents import DEFAULT_TEXT, DOW, chunk, retrieval_result

NORMALIZED = uuid5(NS_CII, "synthetic-normalized-dow-10k")
CHUNKERS = ("c1_fixed_window_v1", "c2_section_recursive_v1", "c3_section_paragraph_table_v1")
INDEXES = {name: f"exp_{name[:2]}_v1" for name in CHUNKERS}


@dataclass(frozen=True)
class _Chunk:
    chunk_id: UUID
    normalized_artifact_id: UUID


class _Retriever:
    def __init__(self) -> None:
        self.requests: list[RetrievalRequest] = []
        self.items = [
            chunk(DOW, DEFAULT_TEXT[DOW.cik], rank=1),
            chunk(DOW, "Unrelated synthetic boilerplate about governance.", rank=2),
        ]

    def retrieve(self, req: RetrievalRequest) -> RetrievalResult:
        self.requests.append(req)
        return retrieval_result(list(self.items))


class _Chunks:
    def __init__(self, known: dict[UUID, UUID]) -> None:
        self.known = known
        self.calls = 0

    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[_Chunk]:
        self.calls += 1
        return [_Chunk(cid, self.known[cid]) for cid in chunk_ids if cid in self.known]


def _adapter(retriever: _Retriever, *, known_all: bool = True) -> tuple[HybridRankedRetriever, _Chunks]:
    first, second = (item.chunk_id for item in retriever.items)
    chunks = _Chunks({first: NORMALIZED, **({second: NORMALIZED} if known_all else {})})
    adapter = HybridRankedRetriever(
        retriever,
        chunks,  # type: ignore[arg-type]
        index_for_chunker=INDEXES,
        scopes={"SYN-DEV-1": CaseScope(issuer_ids=(DOW.issuer_id,), accessions=("0001751788-26-000001",))},
    )
    return adapter, chunks


CASE = RetrievalExperimentCase(
    case_id="SYN-DEV-1",
    query_text="feedstock price volatility",
    golds=(GoldSpan(NORMALIZED, 0, len(DEFAULT_TEXT[DOW.cik]), DEFAULT_TEXT[DOW.cik]),),
)


def test_the_request_carries_the_binding_scope_the_chunker_index_and_the_tuned_parameters() -> None:
    retriever = _Retriever()
    adapter, _ = _adapter(retriever)
    output = adapter.rank(
        CASE, chunker_id=CHUNKERS[1], mode=RetrieverMode.hybrid, k=10,
        params={"rrf_k": 30, "dense_k": 50, "lexical_k": 20},
    )
    (request,) = retriever.requests
    assert request.index_id == INDEXES[CHUNKERS[1]]
    assert (request.mode, request.final_k) == ("hybrid", 10)
    assert (request.rrf_k, request.dense_k, request.lexical_k) == (30, 50, 20)
    assert request.filters.issuer_ids == [DOW.issuer_id]
    assert request.filters.accessions == ["0001751788-26-000001"]
    assert request.query_text == CASE.query_text
    assert output.embedding_requests == 1
    assert [span.normalized_artifact_id for span in output.items] == [NORMALIZED, NORMALIZED]
    assert output.items[0].text == DEFAULT_TEXT[DOW.cik]


def test_lexical_runs_make_no_embedding_request_and_unknown_chunks_get_the_nil_artifact() -> None:
    retriever = _Retriever()
    adapter, chunks = _adapter(retriever, known_all=False)
    output = adapter.rank(CASE, chunker_id=CHUNKERS[0], mode=RetrieverMode.lexical, k=10, params={})
    assert output.embedding_requests == 0
    assert output.items[1].normalized_artifact_id == UUID(int=0)
    adapter.rank(CASE, chunker_id=CHUNKERS[0], mode=RetrieverMode.lexical, k=10, params={})
    assert chunks.calls == 1  # artifact lookups are cached per chunk


def test_misconfigured_calls_are_refused() -> None:
    adapter, _ = _adapter(_Retriever())
    with pytest.raises(ValueError, match="no experiment index"):
        adapter.rank(CASE, chunker_id="c9_unknown", mode=RetrieverMode.dense, k=10, params={})
    with pytest.raises(ValueError, match="unsupported"):
        adapter.rank(CASE, chunker_id=CHUNKERS[0], mode=RetrieverMode.dense, k=10, params={"tau": 1})
    with pytest.raises(ValueError, match="k must"):
        adapter.rank(CASE, chunker_id=CHUNKERS[0], mode=RetrieverMode.dense, k=31, params={})
    unbound = RetrievalExperimentCase(case_id="SYN-DEV-2", query_text="q", golds=())
    with pytest.raises(EvaluationError) as raised:
        adapter.rank(unbound, chunker_id=CHUNKERS[0], mode=RetrieverMode.dense, k=10, params={})
    assert raised.value.code is ErrorCode.EVAL_SELECTION_INVALID
    with pytest.raises(ValueError, match="own experiment index"):
        HybridRankedRetriever(_Retriever(), _Chunks({}), index_for_chunker={"a": "x", "b": "x"}, scopes={})  # type: ignore[arg-type]


def test_the_dev_grid_runs_over_the_adapter_and_scores_the_synthetic_gold() -> None:
    retriever = _Retriever()
    adapter, _ = _adapter(retriever)
    grid = run_dev_grid(
        [CASE], dev_ids=["SYN-DEV-1"], chunker_ids=CHUNKERS, retriever=adapter,
        run_prefix="syn-grid", provenance="synthetic_fixture",
        param_grid=({"rrf_k": 60}, {"rrf_k": 30}),
    )
    assert len(grid.cells) == 3 * 3 * 2
    assert len(retriever.requests) == len(grid.cells)
    assert {request.index_id for request in retriever.requests} == set(INDEXES.values())
    for cell in grid.cells:
        (score,) = cell.case_scores
        assert (score.first_hit_rank, score.hits_at_10, score.n_gold_spans) == (1, 1, 1)
    assert grid.provenance == "synthetic_fixture"
