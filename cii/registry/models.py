"""Registry-internal row types and the local shapes the F §2.4 contracts do not provide.

``FilingRow`` mirrors every column of ``cii.filing`` (E §3.4, ``0004_registry.sql``) that the
registry reads or writes; ``FilingIssuerRow`` and ``HeaderFilerRow`` mirror ``filing_issuer`` and
``filing_header_filer``. They never leave the module: callers receive the contract ``Filing``.

Contract candidates (defined here because ``cii/contracts`` has no such shape yet):

* ``ArchiveUrlBuilder`` — the three ``SecUrls`` methods the registry needs. ``cii.registry`` and
  ``cii.sec`` are independent modules of one layer (M §3), so the registry cannot import
  ``cii.sec.api``; the composition root passes ``cii.sec.urls.EdgarUrls``, which satisfies this
  Protocol structurally. ``SecUrls`` itself would ideally live in ``cii.contracts``.
* ``FilingProcessingState`` — the stage bookkeeping of G §7.4 that ``Filing`` does not carry
  (retry count, quarantine, first/last seen, archive provenance).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from pydantic import AwareDatetime

from cii.contracts.base import ContractModel
from cii.contracts.enums import (
    AmendsLinkBasis,
    ArchiveCikStatus,
    ErrorCode,
    FilingIssuerEvidence,
    FormFamily,
    LastSuccessfulStage,
    SecPresence,
    StageStatus,
)
from cii.contracts.filing import ArchiveCandidatePlan, ArchiveProbe, ProcessingVersions
from cii.contracts.sec_payloads import HeaderFiler


@runtime_checkable
class ArchiveUrlBuilder(Protocol):
    """The ``SecUrls`` subset used to build a verified filing's Archive URLs (G §2.1)."""

    def filing_directory(self, cik: str, accession: str) -> str: ...

    def filing_index_page(self, cik: str, accession: str) -> str: ...

    def document(self, cik: str, accession: str, document_name: str) -> str: ...


@dataclass(frozen=True, slots=True)
class FilingRow:
    filing_id: UUID
    accession_number: str
    form: str
    form_family: FormFamily
    is_amendment: bool
    filing_date: date
    report_date: date | None
    acceptance_datetime_raw: str | None
    act: str | None
    file_number: str | None
    film_number: str | None
    items: tuple[str, ...]
    sec_reported_size: int | None
    is_xbrl: bool | None
    is_inline_xbrl: bool | None
    primary_document: str | None
    primary_doc_description: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    submitter_is_filer: bool | None = None
    archive_cik: str | None = None
    archive_cik_status: ArchiveCikStatus = ArchiveCikStatus.unresolved
    archive_cik_verified_at: datetime | None = None
    archive_header_artifact_id: UUID | None = None
    archive_resolution_attempts: tuple[ArchiveProbe, ...] = ()
    archive_candidates: ArchiveCandidatePlan | None = None
    sec_filing_index_url: str | None = None
    sec_primary_document_url: str | None = None
    sec_filing_directory_url: str | None = None
    sec_presence: SecPresence = SecPresence.listed
    amends_filing_id: UUID | None = None
    amends_link_basis: AmendsLinkBasis | None = None
    fetch_status: StageStatus = StageStatus.not_requested
    parse_status: StageStatus = StageStatus.not_requested
    validate_status: StageStatus = StageStatus.not_requested
    index_status: StageStatus = StageStatus.not_requested
    last_successful_stage: LastSuccessfulStage = LastSuccessfulStage.none
    processing_versions: ProcessingVersions = field(default_factory=ProcessingVersions)
    quarantined_at: datetime | None = None
    quarantine_reason: str | None = None
    retry_count: int = 0
    last_error_code: ErrorCode | None = None
    last_error_at: datetime | None = None

    @property
    def submitter_cik(self) -> str:
        return self.accession_number[:10]

    def metadata(self) -> tuple[Any, ...]:
        """The columns copied from SEC submissions (what an upsert may change)."""
        return (
            self.form,
            self.form_family,
            self.is_amendment,
            self.filing_date,
            self.report_date,
            self.acceptance_datetime_raw,
            self.act,
            self.file_number,
            self.film_number,
            self.items,
            self.sec_reported_size,
            self.is_xbrl,
            self.is_inline_xbrl,
            self.primary_document,
            self.primary_doc_description,
        )


@dataclass(frozen=True, slots=True)
class FilingIssuerRow:
    filing_id: UUID
    issuer_id: UUID
    cik: str
    evidence: FilingIssuerEvidence
    header_filer_ordinal: int | None
    first_seen_at: datetime


@dataclass(frozen=True, slots=True)
class HeaderFilerRow:
    filing_id: UUID
    filer: HeaderFiler
    issuer_id: UUID | None
    header_artifact_id: UUID


class FilingProcessingState(ContractModel):
    """Stage bookkeeping of one filing (G §7.4) and its archive-resolution provenance (G §2.1)."""

    filing_id: UUID
    retry_count: int
    last_error_code: ErrorCode | None
    last_error_at: AwareDatetime | None
    quarantined_at: AwareDatetime | None
    quarantine_reason: str | None
    first_seen_at: AwareDatetime
    last_seen_at: AwareDatetime
    amends_link_basis: AmendsLinkBasis | None
    archive_cik_verified_at: AwareDatetime | None
    archive_header_artifact_id: UUID | None
    archive_candidates: ArchiveCandidatePlan | None
    archive_resolution_attempts: list[ArchiveProbe]


@dataclass(frozen=True, slots=True)
class FormRollup:
    """Filings of one form linked to any of the requested issuers (one dashboard row)."""

    form: str
    filings: int
    indexed: int  # index_status == succeeded
    issuer_ciks: frozenset[str]  # requested issuers linked to at least one such filing


@dataclass(frozen=True, slots=True)
class FilingRollup:
    """Dashboard aggregate over the filings of a set of issuers, computed without loading them.

    Live acceptance 2026-11-30: building the dashboard by loading every registered filing (27,981
    on production) as a model added ~176 MB to the process and, on the 512 MiB Render instance,
    ended in an out-of-memory restart.
    """

    forms: tuple[FormRollup, ...]
    parsed_ciks: frozenset[str]  # requested issuers linked to a filing whose parse succeeded


@dataclass(frozen=True, slots=True)
class FilingSlice:
    """Filters of the public filing list beyond ``FilingQuery`` (applied in the store).

    ``index_requested``: ``True`` keeps filings whose index stage was requested (any status but
    ``not_requested``), ``False`` the others. ``unindexed_processing`` keeps a filing without an index
    stage only if ``unindexed_processing_of`` gives one of the listed states; filings with an index
    stage always pass, because their state also depends on the serving index (checked by the caller).
    """

    forms: tuple[str, ...] | None = None
    index_requested: bool | None = None
    unindexed_processing: tuple[str, ...] | None = None


def unindexed_processing_of(fetch: StageStatus, parse: StageStatus, validate: StageStatus) -> str:
    """Processing state of a filing whose index stage was never requested.

    The same rule as ``cii.api.public_v1.mapping.processing`` for such a filing (no index
    completeness exists for it): failed > in_progress > partial > not_started. The PostgreSQL store
    evaluates the same rule in SQL.
    """
    stages = (fetch, parse, validate)
    if StageStatus.failed in stages:
        return "failed"
    if StageStatus.running in stages:
        return "in_progress"
    if StageStatus.succeeded in stages:
        return "partial"
    return "not_started"


__all__ = [
    "ArchiveUrlBuilder",
    "FilingIssuerRow",
    "FilingProcessingState",
    "FilingRollup",
    "FilingRow",
    "FilingSlice",
    "FormRollup",
    "HeaderFilerRow",
    "unindexed_processing_of",
]
