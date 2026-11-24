"""Citation contracts (F §4.7)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.enums import CitationValidationStatus, ErrorCode, EvidenceKind
from cii.contracts.ids import Accession, ArchiveUrl, ContractModel, EvidenceLabel
from cii.contracts.issuer import IssuerRef


class CitationValidation(ContractModel):
    status: CitationValidationStatus
    checks: dict[str, bool]
    errors: list[ErrorCode]


class Citation(ContractModel):
    citation_no: int = Field(ge=1)
    evidence_label: EvidenceLabel
    kind: EvidenceKind
    issuer: IssuerRef
    accession_number: Accession | None
    form: str | None
    filing_date: date | None
    report_period_end: date | None
    section_code: str | None
    section_title: str | None
    sec_document_url: ArchiveUrl | None
    sec_filing_index_url: ArchiveUrl | None
    anchor_id: str | None
    page_hint: str | None
    quote_excerpt: str | None = Field(None, max_length=300)
    chunk_id: UUID | None
    fact_id: UUID | None
    calc_id: UUID | None
    catalogue_checked_at: datetime | None = None
    joint_filers: list[IssuerRef] = Field(default_factory=list)
    validation: CitationValidation

    @model_validator(mode="after")
    def _kind_requirements(self) -> Citation:
        if self.kind in (EvidenceKind.CHUNK, EvidenceKind.FACT, EvidenceKind.CALCULATION) and (
            self.accession_number is None or self.form is None or self.filing_date is None
        ):
            raise ValueError("chunk/fact/calculation citations need accession_number, form and filing_date")
        if self.kind == EvidenceKind.CATALOGUE and self.catalogue_checked_at is None:
            raise ValueError("catalogue citations need catalogue_checked_at")
        if self.kind == EvidenceKind.CATALOGUE and (self.sec_document_url or self.sec_filing_index_url):
            raise ValueError("catalogue citations carry no SEC URL")
        if self.quote_excerpt is not None and self.kind != EvidenceKind.CHUNK:
            raise ValueError("quote_excerpt is only allowed for chunk citations")
        return self
