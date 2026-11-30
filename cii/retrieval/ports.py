"""Ports ``cii.retrieval`` consumes besides other modules' public APIs.

* ``QueryEmbedder``: what retrieval needs from ``BatchingEmbedder`` (purpose ``embedding_query``).
* ``IssuerDirectory``: display names of issuers. ``cii.catalogue`` is in the same layer as
  ``cii.retrieval`` (M §3), so retrieval cannot import it; the composition root adapts
  ``CatalogueQuery`` to this Protocol. Names from the verified filing header are preferred.
* ``ChunkUrlIndex``: the chunk-level ``sec_document_url`` of the payloads retrieval returned
  (``RetrievedChunk`` has no such field yet — contract candidate). The retriever records it and
  ``CitationBuilderImpl`` reads it, so a citation links the chunk's own document (primary
  document or exhibit), never a URL written by a model. Bounded, thread-safe, in-process.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Sequence
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.issuer import IssuerRef
from cii.platform.models.embedding_batch import EmbeddingBatchResult, EmbeddingPurpose


@runtime_checkable
class QueryEmbedder(Protocol):
    def embed(
        self, inputs: Sequence[str], *, purpose: EmbeddingPurpose
    ) -> EmbeddingBatchResult: ...


@runtime_checkable
class IssuerDirectory(Protocol):
    def refs(self, issuer_ids: Sequence[UUID]) -> dict[UUID, IssuerRef]:
        """Known issuers among ``issuer_ids``; unknown ones are omitted."""
        ...


class ChunkUrlIndex:
    """chunk_id -> sec_document_url of a validated payload (LRU, at most ``capacity`` entries)."""

    def __init__(self, capacity: int = 4096) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._urls: OrderedDict[UUID, str] = OrderedDict()
        self._lock = threading.Lock()

    def record(self, chunk_id: UUID, sec_document_url: str) -> None:
        with self._lock:
            self._urls[chunk_id] = sec_document_url
            self._urls.move_to_end(chunk_id)
            while len(self._urls) > self._capacity:
                self._urls.popitem(last=False)

    def get(self, chunk_id: UUID) -> str | None:
        with self._lock:
            return self._urls.get(chunk_id)


__all__ = ["ChunkUrlIndex", "IssuerDirectory", "QueryEmbedder"]
