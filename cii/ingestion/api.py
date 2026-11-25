"""Public interface of ``cii.ingestion`` (F §2.3): pipeline, chunking, chunk texts, dense units.

Ingestion never writes to Qdrant, never computes financial metrics and never builds an Archive
URL from an unverified CIK. It owns ``chunker_config``, ``document_section``, ``document_chunk``
and the dense-unit tables of migration 0015.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.availability import DownloadTest
from cii.contracts.documents import (
    Chunk,
    ChunkSetSummary,
    ChunkText,
    DenseUnitPlan,
    DocumentSection,
    IngestOptions,
    IngestOutcome,
)
from cii.contracts.filing import ArchiveCikResolution, PrimaryDocumentRef


@runtime_checkable
class IngestionPipeline(Protocol):
    def resolve_archive_cik(self, filing_id: UUID) -> ArchiveCikResolution:
        """G §2.1: probes candidates in order, accepts only header evidence; idempotent."""
        ...

    def ingest_filing(
        self, filing_id: UUID, *, options: IngestOptions | None = None
    ) -> IngestOutcome: ...

    def fetch_and_smoke_test(self, filing_id: UUID) -> DownloadTest: ...

    def fetch_primary(self, filing_id: UUID) -> PrimaryDocumentRef: ...

    def reparse(self, filing_id: UUID, *, parser_version: str) -> IngestOutcome: ...


@runtime_checkable
class ChunkingService(Protocol):
    def chunk_filing(self, filing_id: UUID, chunker_id: str) -> ChunkSetSummary: ...


@runtime_checkable
class ChunkTextReader(Protocol):
    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]:
        """Texts from the ``chunk_set`` artifacts; the database stores no chunk text."""
        ...


@runtime_checkable
class ChunkQuery(Protocol):
    """Read side of chunk and section metadata (citation validation, indexing, lineage)."""

    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]: ...

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]: ...

    def sections_for_filing(self, filing_id: UUID) -> list[DocumentSection]: ...


@runtime_checkable
class DenseUnitPlanner(Protocol):
    """AMB-08 D06 (proposed): derive dense units from canonical chunks; never truncates.

    A chunk whose serialized input fits the approved token budget yields one unit; an oversized
    chunk is split at paragraph and sentence boundaries (tables by row groups with the header
    repeated). When no budget is approved, no tokenizer is pinned or no safe split exists, the
    plan is ``unprocessable`` with a reason code.
    """

    def plan(self, chunk: Chunk, text: ChunkText) -> DenseUnitPlan: ...

    def plans_for(self, chunk_ids: Sequence[UUID]) -> list[DenseUnitPlan]:
        """Stored plans of the current planner version (missing chunks are omitted)."""
        ...


__all__ = [
    "ChunkQuery",
    "ChunkTextReader",
    "ChunkingService",
    "DenseUnitPlanner",
    "IngestionPipeline",
]
