"""Filing reference (F §4.3)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import Field

from cii.contracts.ids import CIK, Accession, ArchiveUrl, ContractModel
from cii.contracts.issuer import IssuerRef


class FilingRef(ContractModel):
    filing_id: UUID
    accession_number: Accession
    form: str
    filing_date: date
    report_date: date | None
    archive_cik: CIK | None
    sec_primary_document_url: ArchiveUrl | None  # None until the archive CIK is verified
    sec_filing_index_url: ArchiveUrl | None
    joint_filers: list[IssuerRef] = Field(default_factory=list)  # other catalogued header filers
