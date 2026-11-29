"""Indexing-local shapes (contract candidates; F §2.7, spec v2.0.0 §7, migration 0015).

``cii.contracts.indexing`` mirrors ``index_manifest`` without the additive ``dense_config``
column of migration 0015, and has no row model of ``chunk_index_entry``. Until the contracts owner
adds them, these shapes live here and are reported as contract candidates:

* ``DenseConfig``: the index-generation identity of spec v2.0.0 §7 (provider, exact model id,
  dimension, preprocessing / serializer / planner versions, pinned tokenizer, physical layout,
  generation). Vectors of different generations are never mixed (register §6).
* ``IndexManifest``: an ``IndexManifestRecord`` together with its ``DenseConfig``.
* ``ChunkIndexEntry`` / ``EntryResult``: a ``chunk_index_entry`` row and a build outcome.
* ``CorpusReadinessCounts``: the G §6.5 measurement before it becomes a ``CorpusReadiness``.

The physical layout is an OPEN owner gate (ADR-0017 D-02 item 8): ``DenseConfig.layout`` records
which candidate an index was built with; neither candidate is approved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.enums import ChunkIndexStatus
from cii.contracts.ids import IndexId
from cii.contracts.indexing import IndexManifestRecord
from cii.platform.vectorstore.search_port import DenseLayout

COLLECTION_CONTRACT: Final = "qdrant-collection-spec v2.0.0 (proposed, not normative)"


class DenseConfig(ContractModel):
    """``index_manifest.dense_config`` (migration 0015; spec v2.0.0 §7)."""

    provider: str = Field(min_length=1)  # e.g. "iit"
    model_id: str = Field(min_length=1)  # exact canonical model identity
    dimension: int = Field(gt=0)
    preprocessing_version: str = Field(min_length=1)
    serializer_version: str = Field(min_length=1)
    planner_version: str = Field(min_length=1)
    tokenizer_id: str | None  # '{artifact}@{revision}#{sha256}' when pinned
    layout: DenseLayout
    # "selected": chosen by the D06 offline benchmark under the owner's delegation (ADR-0019 §2;
    # docs/decisions/D06_BENCHMARK_DECISION_20261130.md). "open_owner_gate" is what manifests
    # written before that decision (c2_v1_e1) record; both read back.
    layout_status: Literal["open_owner_gate", "selected"] = "selected"
    generation: int = Field(ge=1)
    # The dense-unit token budget the plans of this index were made with (added 2026-11-30; the
    # c2_v1_e1 manifest predates it and reads as None). Plans record it too; build refuses a plan
    # whose budget differs, so two generations that differ only in budget are never mixed.
    token_budget: int | None = Field(default=None, ge=1)
    score_aggregation: str = "max"  # dense-unit roll-up rule; an open gate (D06 item 6)
    collection_contract: str = COLLECTION_CONTRACT


class IndexManifest(ContractModel):
    """One ``index_manifest`` row including ``dense_config``."""

    record: IndexManifestRecord
    dense_config: DenseConfig

    @property
    def index_id(self) -> IndexId:
        return self.record.index_id

    @property
    def collection(self) -> str:
        return self.record.qdrant_collection

    @model_validator(mode="after")
    def _model_identity_agrees(self) -> IndexManifest:
        if (
            self.dense_config.model_id != self.record.embedding_model_id
            or self.dense_config.dimension != self.record.embedding_dim
        ):
            raise ValueError("dense_config must name the manifest's embedding model and dimension")
        return self


class ChunkIndexEntry(ContractModel):
    """Row of ``chunk_index_entry`` (E §3.9)."""

    index_id: IndexId
    chunk_id: UUID
    point_id: UUID
    status: ChunkIndexStatus
    attempts: int = Field(ge=0)
    error_code: str | None
    indexed_at: AwareDatetime | None

    @model_validator(mode="after")
    def _point_is_chunk(self) -> ChunkIndexEntry:
        if self.point_id != self.chunk_id:  # E §3.9 / AMB-08 D04
            raise ValueError("point_id must equal chunk_id")
        return self


class EntryResult(ContractModel):
    """The outcome of one build attempt for one chunk (``attempts`` is incremented)."""

    chunk_id: UUID
    status: ChunkIndexStatus
    error_code: str | None = None
    indexed_at: datetime | None = None


class CorpusReadinessCounts(ContractModel):
    """G §6.5 measured for one index over its corpus manifest."""

    corpus_manifest_id: UUID
    verified_documents: int = Field(ge=0)
    retrieval_ready_documents: int = Field(ge=0)
    not_ready: list[UUID]


__all__ = [
    "COLLECTION_CONTRACT",
    "ChunkIndexEntry",
    "CorpusReadinessCounts",
    "DenseConfig",
    "EntryResult",
    "IndexManifest",
]
