"""``ChunkTextReader`` over ``chunk_set`` artifacts (F §2.3; H §4.2 "the database stores no text").

``read`` looks the chunks up through a ``ChunkQuery`` (the document repository), opens each
distinct chunk-set artifact once through ``ArtifactRegistry.open_bytes`` and returns the texts in
the requested order. Every text is verified against the chunk row: ``text_sha256`` and
``embed_text_sha256`` must match, otherwise ``STORE_HASH_MISMATCH``. Unknown chunk ids are
omitted; a chunk whose row exists but whose text is missing from its artifact raises
``STORE_NOT_FOUND``. Artifact reads are bounded.

``ChunkQuery`` itself is implemented by the document repositories in ``cii.ingestion.repo``.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from cii.contracts.documents import ChunkText
from cii.contracts.enums import ErrorCode
from cii.contracts.ids import sha256_hex
from cii.ingestion.api import ChunkQuery
from cii.ingestion.chunking.chunk_set import MAX_CHUNK_SET_BYTES, parse_chunk_set
from cii.ingestion.errors import storage_error
from cii.registry.api import ArtifactRegistry


class ArtifactChunkTextReader:
    def __init__(
        self,
        chunks: ChunkQuery,
        artifacts: ArtifactRegistry,
        *,
        max_artifact_bytes: int = MAX_CHUNK_SET_BYTES,
    ) -> None:
        if max_artifact_bytes < 1:
            raise ValueError("max_artifact_bytes must be positive")
        self._chunks = chunks
        self._artifacts = artifacts
        self._max_bytes = max_artifact_bytes

    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]:
        chunks = self._chunks.get_chunks(chunk_ids)
        sets: dict[UUID, dict[UUID, ChunkText]] = {}
        texts: dict[UUID, ChunkText] = {}
        for chunk in chunks:
            if chunk.chunk_set_artifact_id not in sets:
                sets[chunk.chunk_set_artifact_id] = self._load(chunk.chunk_set_artifact_id)
            text = sets[chunk.chunk_set_artifact_id].get(chunk.chunk_id)
            if text is None:
                raise storage_error(
                    ErrorCode.STORE_NOT_FOUND,
                    "A chunk text is missing from its chunk set.",
                    reason="chunk_text_missing",
                )
            if (
                sha256_hex(text.text) != chunk.text_sha256
                or sha256_hex(text.embed_text) != chunk.embed_text_sha256
            ):
                raise storage_error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    "A chunk text does not match its registered hash.",
                    reason="chunk_text_mismatch",
                )
            texts[chunk.chunk_id] = text
        return [texts[chunk_id] for chunk_id in dict.fromkeys(chunk_ids) if chunk_id in texts]

    def _load(self, artifact_id: UUID) -> dict[UUID, ChunkText]:
        stream = self._artifacts.open_bytes(artifact_id, verify=False)
        try:
            data = stream.read(self._max_bytes + 1)
        finally:
            stream.close()
        if len(data) > self._max_bytes:
            raise storage_error(
                ErrorCode.STORE_READ_FAILED,
                "A stored chunk set is larger than the reader accepts.",
                reason="chunk_set_too_large",
            )
        return parse_chunk_set(data)


__all__ = ["ArtifactChunkTextReader"]
