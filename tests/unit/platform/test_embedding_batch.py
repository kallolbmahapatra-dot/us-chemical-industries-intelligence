"""Batching and bounded retry for the embedding service (fakes only; no network)."""

from __future__ import annotations

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError
from cii.contracts.model_gateway import EmbeddingRequest, EmbeddingResponse, TokenUsage
from cii.platform.models.embedding_batch import (
    DEFAULT_RETRY_DELAYS_S,
    SERVICE_MAX_BATCH,
    BatchingEmbedder,
)
from tests.fakes.embeddings import FakeEmbeddingModel, deterministic_vector


def _capacity_error() -> IndexingError:
    return IndexingError(
        ErrorCode.EMBED_FAILED,
        retryable=True,
        user_message="busy",
        details={"provider": "fake", "failure": "unavailable"},
    )


def _rejected() -> IndexingError:
    return IndexingError(
        ErrorCode.EMBED_FAILED,
        retryable=False,
        user_message="rejected",
        details={"provider": "fake", "failure": "request_rejected"},
    )


def _embedder(model: FakeEmbeddingModel, **kwargs: object) -> tuple[BatchingEmbedder, list[float]]:
    sleeps: list[float] = []
    embedder = BatchingEmbedder(
        model, dimension=model.dimension, sleep=sleeps.append, **kwargs  # type: ignore[arg-type]
    )
    return embedder, sleeps


def test_the_service_batch_limit_is_sixteen() -> None:
    assert SERVICE_MAX_BATCH == 16
    assert DEFAULT_RETRY_DELAYS_S == (1.0, 2.0, 4.0)


def test_inputs_are_split_into_batches_of_at_most_sixteen_in_order() -> None:
    model = FakeEmbeddingModel()
    embedder, _sleeps = _embedder(model)
    texts = [f"input {i}" for i in range(37)]
    result = embedder.embed(texts, purpose="embedding_index")
    assert [len(request.inputs) for request in model.requests] == [16, 16, 5]
    assert model.embedded_texts == texts
    assert result.request_count == 3
    assert result.dimension == 384
    assert [list(vector) for vector in result.vectors] == [
        deterministic_vector(text) for text in texts
    ]
    assert result.usage.completion_tokens == 0
    assert all(request.purpose == "embedding_index" for request in model.requests)


def test_a_smaller_batch_size_can_be_configured_but_never_a_larger_one() -> None:
    model = FakeEmbeddingModel()
    embedder, _sleeps = _embedder(model, max_batch=4)
    embedder.embed([f"t{i}" for i in range(9)], purpose="embedding_index")
    assert [len(request.inputs) for request in model.requests] == [4, 4, 1]
    with pytest.raises(ValueError):
        BatchingEmbedder(model, dimension=384, max_batch=17)
    with pytest.raises(ValueError):
        BatchingEmbedder(model, dimension=384, max_batch=0)


def test_a_capacity_error_is_retried_after_a_short_wait_for_the_same_batch() -> None:
    model = FakeEmbeddingModel(errors=[_capacity_error(), _capacity_error()])
    embedder, sleeps = _embedder(model)
    result = embedder.embed(["a", "b"], purpose="embedding_index")
    assert len(result.vectors) == 2
    assert sleeps == [1.0, 2.0]
    assert [request.inputs for request in model.requests] == [["a", "b"]] * 3


def test_retrying_is_bounded_and_then_the_whole_call_fails() -> None:
    model = FakeEmbeddingModel(errors=[_capacity_error() for _ in range(4)])
    embedder, sleeps = _embedder(model)
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed(["a"], purpose="embedding_index")
    assert excinfo.value.retryable is True
    assert sleeps == [1.0, 2.0, 4.0]
    assert len(model.requests) == 4


def test_a_rejected_input_is_not_retried_and_nothing_partial_is_returned() -> None:
    model = FakeEmbeddingModel(errors=[_rejected()])
    embedder, sleeps = _embedder(model, max_batch=2)
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed(["a", "b", "c"], purpose="embedding_index")
    assert excinfo.value.details["failure"] == "request_rejected"
    assert sleeps == []
    assert len(model.requests) == 1  # later batches are not sent after a permanent failure


def test_an_empty_call_is_refused_before_any_request() -> None:
    model = FakeEmbeddingModel()
    embedder, _sleeps = _embedder(model)
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed([], purpose="embedding_query")
    assert excinfo.value.details["failure"] == "empty_request"
    assert model.requests == []


def test_embed_one_returns_the_single_vector() -> None:
    model = FakeEmbeddingModel()
    embedder, _sleeps = _embedder(model)
    assert list(embedder.embed_one("query", purpose="embedding_query")) == deterministic_vector(
        "query"
    )


class _WrongShapeModel:
    def __init__(self, response: EmbeddingResponse) -> None:
        self._response = response

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        return self._response


def _response(vectors: list[list[float]], *, dimension: int, model_id: str = "m") -> EmbeddingResponse:
    return EmbeddingResponse(
        vectors=vectors, model_id=model_id, dimension=dimension, latency_ms=0,
        usage=TokenUsage(prompt_tokens=1, completion_tokens=0, estimated=True),
    )


def test_a_vector_of_the_wrong_dimension_stops_the_call() -> None:
    embedder = BatchingEmbedder(_WrongShapeModel(_response([[1.0, 0.0]], dimension=2)), dimension=384)
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed(["a"], purpose="embedding_index")
    assert excinfo.value.code is ErrorCode.EMBED_DIM_MISMATCH


def test_a_short_batch_is_refused() -> None:
    embedder = BatchingEmbedder(
        _WrongShapeModel(_response([deterministic_vector("a")], dimension=384)), dimension=384
    )
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed(["a", "b"], purpose="embedding_index")
    assert excinfo.value.details["failure"] == "incomplete_batch"


class _ModelSwitcher:
    def __init__(self) -> None:
        self.calls = 0

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        self.calls += 1
        return _response(
            [deterministic_vector(text) for text in request.inputs],
            dimension=384,
            model_id="model-a" if self.calls == 1 else "model-b",
        )


def test_vectors_of_two_models_are_never_mixed_in_one_call() -> None:
    embedder = BatchingEmbedder(_ModelSwitcher(), dimension=384, max_batch=1)
    with pytest.raises(IndexingError) as excinfo:
        embedder.embed(["a", "b"], purpose="embedding_index")
    assert excinfo.value.details["failure"] == "model_changed"
