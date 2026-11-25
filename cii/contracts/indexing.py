"""Index contracts (F §2.7; E §3.9; H §4; AMB-08 register).

F §2.7 references ``IndexSpec``, ``IndexManifestRecord``, ``IndexScope``, ``IndexBuildSummary``
and ``IndexVerification`` without defining them. ``IndexManifestRecord`` mirrors the
``index_manifest`` table column for column; the others carry the minimum fields the
``IndexService`` signatures and H §4.4 imply.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.enums import IndexPurpose, IndexStatus, LexicalMode, VectorDistance
from cii.contracts.filing import CorpusReadiness
from cii.contracts.ids import IndexId, Sha256


class IndexSpec(ContractModel):
    """Input of ``IndexService.create_index``: what the caller decides about a new index.

    The remaining ``index_manifest`` columns are measured or derived when the index is created
    (collection name, Qdrant server version) or later (status, counts, timestamps).
    """

    index_id: IndexId
    purpose: IndexPurpose
    chunker_id: str
    corpus_manifest_id: UUID | None = None
    embedding_model_id: str
    embedding_dim: int = Field(gt=0)  # measured at preflight, never assumed
    embedding_canary_hash: Sha256
    distance: VectorDistance = VectorDistance.cosine
    lexical_mode: LexicalMode = LexicalMode.qdrant_fulltext_bm25
    lexical_config: dict[str, JsonValue]  # tokenizer, stemmer, stopwords, k, b, term hash
    payload_schema_version: str = "payload.v1"


class IndexManifestRecord(ContractModel):
    """Row of ``index_manifest`` (E §3.9)."""

    index_id: IndexId
    qdrant_collection: str
    purpose: IndexPurpose
    chunker_id: str
    corpus_manifest_id: UUID | None
    embedding_model_id: str
    embedding_dim: int = Field(gt=0)
    embedding_canary_hash: Sha256
    distance: VectorDistance
    lexical_mode: LexicalMode
    lexical_config: dict[str, JsonValue]
    payload_schema_version: str
    qdrant_server_version: str
    status: IndexStatus
    is_serving_active: bool
    point_count: int | None
    corpus_documents_total: int | None
    corpus_documents_ready: int | None
    coverage_measured_at: AwareDatetime | None
    created_at: AwareDatetime
    ready_at: AwareDatetime | None
    retired_at: AwareDatetime | None

    @model_validator(mode="after")
    def _row_constraints(self) -> IndexManifestRecord:
        if self.is_serving_active and not (
            self.status is IndexStatus.ready and self.purpose is IndexPurpose.serving
        ):
            raise ValueError("only a ready serving index can be the active serving index")
        if self.corpus_documents_ready is not None and (
            self.corpus_documents_total is None
            or not 0 <= self.corpus_documents_ready <= self.corpus_documents_total
        ):
            raise ValueError("corpus_documents_ready must lie within 0..corpus_documents_total")
        return self


class IndexScope(ContractModel):
    """What ``IndexService.build`` embeds and upserts: the index's corpus, or the given filings.

    ``filing_ids`` empty = every counted document of the index's corpus manifest.
    """

    filing_ids: list[UUID] = Field(default_factory=list)


class IndexBuildSummary(ContractModel):
    """Result of ``IndexService.build`` (resumable): ``chunk_index_entry`` status counts."""

    index_id: IndexId
    filings: int = Field(ge=0)
    chunks_total: int = Field(ge=0)
    upserted: int = Field(ge=0)
    failed: int = Field(ge=0)
    pending: int = Field(ge=0)


class IndexVerification(ContractModel):
    """Result of ``IndexService.verify`` (H §4.4).

    Point count against chunk count for the scope, a payload sample compared with the registry
    (metadata and ``text_sha256``), and the corpus retrieval readiness of G §6.5.
    """

    index_id: IndexId
    point_count: int = Field(ge=0)
    expected_point_count: int = Field(ge=0)
    sampled_points: int = Field(ge=0)
    payload_mismatches: int = Field(ge=0)
    text_hash_mismatches: int = Field(ge=0)
    readiness: CorpusReadiness | None  # None for an index without a corpus manifest
    ok: bool
    verified_at: AwareDatetime


__all__ = [
    "IndexBuildSummary",
    "IndexManifestRecord",
    "IndexScope",
    "IndexSpec",
    "IndexVerification",
]
