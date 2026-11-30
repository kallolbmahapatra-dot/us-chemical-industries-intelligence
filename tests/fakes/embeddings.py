"""``FakeEmbeddingModel``: deterministic ``EmbeddingModel`` for unit tests (N §1).

Vectors are a pure function of the input text (a SHA-256-seeded unit vector), so the same text
always embeds to the same vector and different texts embed to different ones. They carry no
semantic meaning: tests that need a particular similarity ordering pass explicit ``vectors``.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence

from cii.contracts.errors import IndexingError
from cii.contracts.model_gateway import EmbeddingRequest, EmbeddingResponse, TokenUsage

DEFAULT_DIMENSION = 384
DEFAULT_MODEL_ID = "BAAI/bge-small-en-v1.5"


def deterministic_vector(text: str, dimension: int = DEFAULT_DIMENSION) -> list[float]:
    values: list[float] = []
    counter = 0
    while len(values) < dimension:
        digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
        values.extend((byte - 127.5) / 127.5 for byte in digest)
        counter += 1
    values = values[:dimension]
    norm = math.sqrt(math.fsum(value * value for value in values))
    return [value / norm for value in values]


class FakeEmbeddingModel:
    """Returns deterministic vectors, explicit vectors per text, or raises scripted errors."""

    def __init__(
        self,
        *,
        dimension: int = DEFAULT_DIMENSION,
        model_id: str = DEFAULT_MODEL_ID,
        vectors: Mapping[str, Sequence[float]] | None = None,
        errors: Sequence[IndexingError] = (),
        max_batch: int = 16,
    ) -> None:
        self.dimension = dimension
        self.model_id = model_id
        self._vectors = {text: list(vector) for text, vector in (vectors or {}).items()}
        self._errors = list(errors)
        self._max_batch = max_batch
        self.requests: list[EmbeddingRequest] = []

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        self.requests.append(request)
        if self._errors:
            raise self._errors.pop(0)
        if len(request.inputs) > self._max_batch:
            raise AssertionError("the caller exceeded the embedding batch limit")
        vectors = [
            self._vectors.get(text) or deterministic_vector(text, self.dimension)
            for text in request.inputs
        ]
        return EmbeddingResponse(
            vectors=vectors,
            model_id=self.model_id,
            dimension=self.dimension,
            latency_ms=0,
            usage=TokenUsage(
                prompt_tokens=math.ceil(sum(len(text) for text in request.inputs) / 4),
                completion_tokens=0,
                estimated=True,
            ),
        )

    @property
    def embedded_texts(self) -> list[str]:
        return [text for request in self.requests for text in request.inputs]
