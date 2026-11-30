"""Retrieval and evidence contracts (F §4.7; H §4.3, §5).

Scores are ranking signals, not financial numbers, so they are floats.
"""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel, VerbatimContractModel
from cii.contracts.calc import CalculationResult
from cii.contracts.documents import Locator
from cii.contracts.enums import ChunkContentType, EvidenceKind, FormFamily
from cii.contracts.facts import FinancialFact
from cii.contracts.filing import FilingRef
from cii.contracts.ids import Accession, EvidenceLabel, IndexId, Sha256
from cii.contracts.issuer import CatalogueEntry, IssuerRef


class RetrievalFilters(ContractModel):
    """Map one-to-one onto Qdrant ``must`` conditions (H §4.3). Issuer filters are mandatory."""

    issuer_ids: list[UUID] = Field(min_length=1, max_length=12)
    form_families: list[FormFamily] | None = None
    include_amendments: bool = True
    filing_date_from: date | None = None
    filing_date_to: date | None = None
    report_period_from: date | None = None
    report_period_to: date | None = None
    fiscal_years: list[int] | None = None
    section_codes: list[str] | None = None
    content_types: list[ChunkContentType] | None = None
    accessions: list[Accession] | None = None

    @model_validator(mode="after")
    def _date_ranges_are_ordered(self) -> RetrievalFilters:
        if (
            self.filing_date_from is not None
            and self.filing_date_to is not None
            and self.filing_date_to < self.filing_date_from
        ):
            raise ValueError("filing_date_to must not be before filing_date_from")
        if (
            self.report_period_from is not None
            and self.report_period_to is not None
            and self.report_period_to < self.report_period_from
        ):
            raise ValueError("report_period_to must not be before report_period_from")
        return self


class RetrievalRequest(ContractModel):
    query_text: str = Field(min_length=1, max_length=1000)
    filters: RetrievalFilters
    mode: Literal["hybrid", "dense", "lexical"] = "hybrid"  # RetrieverMode
    dense_k: int = Field(40, ge=1, le=200)
    lexical_k: int = Field(40, ge=1, le=200)
    final_k: int = Field(8, ge=1, le=30)
    rrf_k: int = Field(60, ge=1)
    per_issuer_min: int = Field(0, ge=0, le=5)
    collapse_duplicates: bool = True
    index_id: IndexId | None = None  # None -> serving index


class RetrievalScores(ContractModel):
    dense_rank: int | None
    dense_score: float | None
    lexical_rank: int | None
    lexical_score: float | None
    rrf_score: float
    final_rank: int


class RetrievedChunk(VerbatimContractModel):
    """A retrieved chunk; ``text`` is verbatim or sanitized (``EvidenceSanitizer``), unstripped."""

    chunk_id: UUID
    point_id: UUID
    index_id: IndexId
    text: str
    text_sha256: Sha256
    # attributed issuer = first request-scope issuer contained in the point's issuer_ids
    issuer: IssuerRef
    # other catalogued filers of the same (co-registrant) filing
    co_issuers: list[IssuerRef] = Field(default_factory=list)
    filing: FilingRef
    form_family: FormFamily
    report_period_end: date | None
    fiscal_year: int | None
    section_code: str
    section_title: str | None
    content_type: ChunkContentType
    locator: Locator
    scores: RetrievalScores
    injection_risk: Literal["none", "low", "high"]


class EvidenceSufficiency(ContractModel):
    sufficient: bool
    per_issuer: dict[UUID, bool]
    reasons: list[str]


class RetrievalDiagnostics(ContractModel):
    dense_candidates: int
    lexical_candidates: int
    fused_candidates: int
    collapsed_duplicates: int
    broadened: bool
    latency_ms: int


class RetrievalResult(ContractModel):
    request_hash: Sha256
    index_id: IndexId
    items: list[RetrievedChunk]
    sufficiency: EvidenceSufficiency
    diagnostics: RetrievalDiagnostics


class EvidenceItem(ContractModel):
    """One chunk, fact, calculation or catalogue record made available to the model."""

    label: EvidenceLabel
    kind: EvidenceKind
    chunk: RetrievedChunk | None = None
    fact: FinancialFact | None = None
    calculation: CalculationResult | None = None
    catalogue: CatalogueEntry | None = None

    @model_validator(mode="after")
    def _exactly_one_payload_matching_kind(self) -> EvidenceItem:
        payloads = {
            EvidenceKind.chunk: self.chunk,
            EvidenceKind.fact: self.fact,
            EvidenceKind.calculation: self.calculation,
            EvidenceKind.catalogue: self.catalogue,
        }
        present = [kind for kind, payload in payloads.items() if payload is not None]
        if present != [self.kind]:
            raise ValueError("exactly one payload must be set, and it must match kind")
        return self


__all__ = [
    "EvidenceItem",
    "EvidenceSufficiency",
    "RetrievalDiagnostics",
    "RetrievalFilters",
    "RetrievalRequest",
    "RetrievalResult",
    "RetrievalScores",
    "RetrievedChunk",
]
