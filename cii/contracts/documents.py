"""Documents, chunks, ingestion operation models and dense units (F §4.6, F §2.3; E §3.6).

Text-bearing shapes (``ChunkText``, ``DenseUnit``) derive from ``VerbatimContractModel``: their
strings are never stripped, because chunk text is addressed by character offsets and verified by
SHA-256.

Dense units are PROPOSED: ADR-0017 D-02 approves the design defaults (units derive from canonical
chunks, deterministic identity, reason-coded failure instead of truncation), but the tokenizer
artifact, the numeric token budget, the serializer/identity format and the reason-code catalogue
are still open D06 gates.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel, VerbatimContractModel
from cii.contracts.enums import (
    ChunkContentType,
    Confidence,
    DenseUnitReason,
    ErrorCode,
    LastSuccessfulStage,
    SectionExtractionMethod,
)
from cii.contracts.filing import StageStatusSet
from cii.contracts.ids import Sha256

SECTION_TITLE_MAX_CHARS = 300  # DDL CHECK on document_section.section_title


class Locator(ContractModel):
    section_code: str
    section_title: str | None
    heading_path: list[str]
    anchor_id: str | None
    page_hint: str | None
    table_index: int | None
    char_start: int = Field(ge=0)
    char_end: int
    crosses_section: bool = False


class DocumentSection(ContractModel):
    """Row of ``document_section`` (E §3.6)."""

    section_id: UUID
    filing_id: UUID
    source_artifact_id: UUID
    normalized_artifact_id: UUID
    section_code: str
    section_title: str | None = Field(max_length=SECTION_TITLE_MAX_CHARS)
    ordinal: int = Field(ge=0)
    char_start: int = Field(ge=0)
    char_end: int
    anchor_id: str | None
    page_hint: str | None
    heading_path: list[str]
    text_sha256: Sha256
    char_count: int
    token_estimate: int
    extraction_method: SectionExtractionMethod
    extraction_confidence: Confidence
    flags: list[str]
    parser_name: str
    parser_version: str

    @model_validator(mode="after")
    def _offsets_are_ordered(self) -> DocumentSection:
        if self.char_end <= self.char_start:  # DDL CHECK (char_end > char_start)
            raise ValueError("char_end must be greater than char_start")
        return self


class Chunk(ContractModel):
    """Row of ``document_chunk`` (E §3.6); the text lives in the chunk-set artifact."""

    chunk_id: UUID
    section_id: UUID
    filing_id: UUID
    source_artifact_id: UUID
    normalized_artifact_id: UUID
    chunk_set_artifact_id: UUID
    chunker_id: str
    ordinal_in_section: int
    char_start: int
    char_end: int
    content_type: ChunkContentType
    text_sha256: Sha256
    embed_text_sha256: Sha256
    token_estimate: int
    locator: Locator
    duplicate_of_chunk_id: UUID | None

    @model_validator(mode="after")
    def _offsets_are_ordered(self) -> Chunk:
        if self.char_end <= self.char_start:  # DDL CHECK (char_end > char_start)
            raise ValueError("char_end must be greater than char_start")
        return self


class ChunkText(VerbatimContractModel):
    """One JSONL line in a ``chunk_set`` artifact. The text is kept verbatim (never stripped)."""

    chunk_id: UUID
    text: str
    embed_text: str


# --- Ingestion operation models (F §2.3) -----------------------------------------------------


class IngestOptions(ContractModel):
    chunker_ids: list[str] = Field(
        default_factory=lambda: [
            "c1_fixed_window_v1",
            "c2_section_recursive_v1",
            "c3_section_paragraph_table_v1",
        ]
    )
    # applied with the rules in G §7.2 / the corpus_selection spec
    exhibit_type_patterns: list[str] = Field(
        default_factory=lambda: [r"^EX-99(\.[0-9]+)?$", r"^EX-13$"]
    )
    force_refetch: bool = False


class ChunkSetSummary(ContractModel):
    """Result of ``ChunkingService.chunk_filing`` (not defined in F).

    One ``chunk_set`` artifact per normalized document of the filing (G §7.1 stage ``chunk``).
    """

    filing_id: UUID
    chunker_id: str
    chunk_set_artifact_ids: list[UUID]
    chunk_count: int = Field(ge=0)


class IngestOutcome(ContractModel):
    """Result of ``IngestionPipeline.ingest_filing`` / ``reparse`` (not defined in F).

    The filing's stage columns after the run (``filing.*_status``, ``last_successful_stage``,
    ``last_error_code``) and the artifacts the run produced or confirmed (G §7.1).
    """

    filing_id: UUID
    stage_status: StageStatusSet
    last_successful_stage: LastSuccessfulStage
    original_artifact_ids: list[UUID]
    normalized_artifact_ids: list[UUID]
    chunk_sets: list[ChunkSetSummary]
    error_code: ErrorCode | None


# --- Dense units (PROPOSED; ADR-0017 D-02, AMB-08 D06) ---------------------------------------


class DenseUnit(VerbatimContractModel):
    """One embedding input derived from a canonical chunk (proposed; D06 gates open).

    ``span_start``/``span_end`` are half-open character offsets into the canonical chunk text.
    ``input_text`` is the final serialized text sent to the embedding model (it may repeat
    context such as a table header that lies outside the span); ``input_sha256`` is its SHA-256
    and ``token_count`` its length measured with the pinned tokenizer.
    """

    dense_unit_id: UUID
    chunk_id: UUID
    ordinal: int = Field(ge=0)
    planner_version: str
    span_start: int = Field(ge=0)
    span_end: int
    input_text: str
    input_sha256: Sha256
    token_count: int = Field(ge=0)

    @model_validator(mode="after")
    def _span_is_not_empty(self) -> DenseUnit:
        if self.span_end <= self.span_start:
            raise ValueError("span_end must be greater than span_start (half-open span)")
        return self


class DenseUnitPlan(ContractModel):
    """The dense units of one canonical chunk, or the reason there are none.

    Proposed; D06 gates open. A chunk is dense-ready only when the plan is ``planned`` and every
    unit has a validated vector (ADR-0017 D-02 item 5: no partial readiness), so an
    ``unprocessable`` plan carries a reason and no units, never a truncated subset.
    """

    chunk_id: UUID
    planner_version: str
    serializer_version: str
    tokenizer_id: str | None
    token_budget: int | None = Field(ge=1)
    status: Literal["planned", "unprocessable"]
    reason: DenseUnitReason
    units: list[DenseUnit]

    @model_validator(mode="after")
    def _status_matches_units(self) -> DenseUnitPlan:
        if self.status == "unprocessable":
            if self.reason is DenseUnitReason.ok or self.units:
                raise ValueError("an unprocessable plan has a reason other than ok and no units")
            return self
        if self.reason is not DenseUnitReason.ok or not self.units:
            raise ValueError("a planned plan has reason ok and at least one unit")
        if [unit.ordinal for unit in self.units] != list(range(len(self.units))):
            raise ValueError("unit ordinals must be 0..n-1 in order")
        for unit in self.units:
            if unit.chunk_id != self.chunk_id or unit.planner_version != self.planner_version:
                raise ValueError("every unit belongs to the plan's chunk and planner version")
        for previous, unit in zip(self.units, self.units[1:], strict=False):
            if unit.span_start != previous.span_end:
                raise ValueError("unit spans must be contiguous and must not overlap")
        return self


__all__ = [
    "SECTION_TITLE_MAX_CHARS",
    "Chunk",
    "ChunkSetSummary",
    "ChunkText",
    "DenseUnit",
    "DenseUnitPlan",
    "DocumentSection",
    "IngestOptions",
    "IngestOutcome",
    "Locator",
]
