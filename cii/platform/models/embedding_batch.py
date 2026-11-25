"""Batching and bounded retry for the IIT embedding service (ADR-0017 D-06; spec v2.0.0 §2).

The embedding service is a separate service from chat. Its quickstart documents at most 16 texts
per request and 512 model tokens per text, and says: "If the server returns a capacity error,
wait briefly and retry the batch." Nothing is documented about its rate limits, so none of the
chat limits is assumed here: requests are sent one at a time (the conservative choice) and only
the documented retry advice is implemented.

``BatchingEmbedder`` turns any number of final, already-preprocessed inputs into requests of at
most ``max_batch`` texts, keeps input order, and returns either a vector for every input or an
error for the whole call (no partial result: a canonical chunk is dense-ready only when every one
of its dense units has a validated vector, ADR-0017 D-02 item 5).

This module never tokenizes, truncates or splits an input. An input that the service rejects is
reported as rejected; choosing unit boundaries is the dense-unit planner's job.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError
from cii.contracts.model_gateway import EmbeddingRequest, EmbeddingResponse, TokenUsage
from cii.platform.models.gateway import EmbeddingModel

_log = logging.getLogger(__name__)

SERVICE_MAX_BATCH = 16  # documented service limit; ``EmbeddingRequest`` enforces it too
DEFAULT_RETRY_DELAYS_S: tuple[float, ...] = (1.0, 2.0, 4.0)
_PROVIDER = "iit_bge_embeddings"

EmbeddingPurpose = Literal["embedding_index", "embedding_query", "preflight"]


@dataclass(frozen=True, slots=True)
class EmbeddingBatchResult:
    """Vectors in exactly the order of the inputs, with accumulated usage."""

    vectors: tuple[tuple[float, ...], ...]
    model_id: str
    dimension: int
    usage: TokenUsage
    request_count: int
    latency_ms: int


def _failure(failure: str, message: str, *, retryable: bool = False) -> IndexingError:
    return IndexingError(
        ErrorCode.EMBED_FAILED,
        retryable=retryable,
        user_message=message,
        details={"provider": _PROVIDER, "failure": failure},
    )


class BatchingEmbedder:
    """Sequential, order-preserving, all-or-nothing embedding of many inputs."""

    def __init__(
        self,
        model: EmbeddingModel,
        *,
        dimension: int,
        max_batch: int = SERVICE_MAX_BATCH,
        retry_delays_s: Sequence[float] = DEFAULT_RETRY_DELAYS_S,
        request_timeout_s: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not 1 <= max_batch <= SERVICE_MAX_BATCH:
            raise ValueError(f"max_batch must be between 1 and {SERVICE_MAX_BATCH}")
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        if any(delay <= 0 for delay in retry_delays_s):
            raise ValueError("retry delays must be positive")
        if not 0 < request_timeout_s <= 120:
            raise ValueError("request_timeout_s must be greater than 0 and at most 120")
        self._model = model
        self._dimension = dimension
        self._max_batch = max_batch
        self._retry_delays_s = tuple(retry_delays_s)
        self._request_timeout_s = request_timeout_s
        self._sleep = sleep
        self._lock = threading.Lock()  # one request at a time through this embedder

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def max_batch(self) -> int:
        return self._max_batch

    def embed(self, inputs: Sequence[str], *, purpose: EmbeddingPurpose) -> EmbeddingBatchResult:
        """Embed every input or raise; never returns a partial result."""
        texts = list(inputs)
        if not texts:
            raise _failure("empty_request", "An embedding call needs at least one input.")
        vectors: list[tuple[float, ...]] = []
        prompt_tokens = 0
        estimated = False
        latency_ms = 0
        model_id: str | None = None
        requests = 0
        with self._lock:
            for start in range(0, len(texts), self._max_batch):
                batch = texts[start : start + self._max_batch]
                response = self._embed_batch(batch, purpose)
                requests += 1
                self._check(response, expected=len(batch), model_id=model_id)
                model_id = response.model_id
                vectors.extend(tuple(vector) for vector in response.vectors)
                prompt_tokens += response.usage.prompt_tokens
                estimated = estimated or response.usage.estimated
                latency_ms += response.latency_ms
        assert model_id is not None
        return EmbeddingBatchResult(
            vectors=tuple(vectors),
            model_id=model_id,
            dimension=self._dimension,
            usage=TokenUsage(prompt_tokens=prompt_tokens, completion_tokens=0, estimated=estimated),
            request_count=requests,
            latency_ms=latency_ms,
        )

    def embed_one(self, text: str, *, purpose: EmbeddingPurpose) -> tuple[float, ...]:
        return self.embed([text], purpose=purpose).vectors[0]

    def _embed_batch(self, batch: list[str], purpose: EmbeddingPurpose) -> EmbeddingResponse:
        failures = 0
        while True:
            error: IndexingError | None = None
            try:
                return self._model.embed(
                    EmbeddingRequest(
                        purpose=purpose, inputs=batch, timeout_s=self._request_timeout_s
                    )
                )
            except IndexingError as exc:
                error = exc
            failures += 1
            if not error.retryable or failures > len(self._retry_delays_s):
                raise error
            delay = self._retry_delays_s[failures - 1]
            _log.info(
                "iit_embedding retry attempt=%d delay_s=%.0f failure=%s batch=%d",
                failures,
                delay,
                error.details.get("failure"),
                len(batch),
            )
            self._sleep(delay)

    def _check(self, response: EmbeddingResponse, *, expected: int, model_id: str | None) -> None:
        """Defence in depth behind the adapter: counts, dimension and one model per call."""
        if len(response.vectors) != expected:
            raise _failure(
                "incomplete_batch", "The embedding service returned an incomplete batch."
            )
        if response.dimension != self._dimension or any(
            len(vector) != self._dimension for vector in response.vectors
        ):
            raise IndexingError(
                ErrorCode.EMBED_DIM_MISMATCH,
                retryable=False,
                user_message="The embedding service returned vectors with the wrong dimensions.",
                details={
                    "provider": _PROVIDER,
                    "failure": "dimension_mismatch",
                    "expected_dimensions": self._dimension,
                },
            )
        if model_id is not None and response.model_id != model_id:
            raise _failure(
                "model_changed",
                "The embedding service reported different models within one call.",
            )


__all__ = [
    "DEFAULT_RETRY_DELAYS_S",
    "SERVICE_MAX_BATCH",
    "BatchingEmbedder",
    "EmbeddingBatchResult",
]
