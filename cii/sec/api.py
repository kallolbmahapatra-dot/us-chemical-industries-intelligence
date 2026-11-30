"""Public interface of ``cii.sec`` (F §2.2): the SEC connector and the only URL builder.

Only the worker process uses ``SecClient`` (ADR-0014); ``cii.agents``, ``cii.retrieval`` and the
HTTP layer never import this module. Every request passes the egress gate
(``Settings.sec_egress_authorized``), the shared token bucket and the circuit breaker (G §3).
Payload types live in ``cii.contracts.sec_payloads`` so that other modules can type their
signatures without importing ``cii.sec``.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Protocol, runtime_checkable

from cii.contracts.ids import CIK, Accession, ArchiveUrl, DocumentName, SecUrl
from cii.contracts.sec_payloads import (
    CompanyConceptDoc,
    CompanyFactsDoc,
    FilingDirectoryIndex,
    FilingDocumentList,
    SecDownload,
    SecJson,
    SecParsed,
    SubmissionsDoc,
    SubmissionsPage,
)


@runtime_checkable
class SecClient(Protocol):
    def get_submissions(
        self, cik: CIK, *, max_age: timedelta | None = None
    ) -> SecJson[SubmissionsDoc]: ...

    def get_submissions_page(self, file_name: str) -> SecJson[SubmissionsPage]:
        """``file_name`` comes from ``filings.files[]`` of a submissions document."""
        ...

    def get_companyfacts(
        self, cik: CIK, *, max_age: timedelta | None = None
    ) -> SecJson[CompanyFactsDoc]: ...

    def get_companyconcept(
        self, cik: CIK, taxonomy: str, tag: str
    ) -> SecJson[CompanyConceptDoc]: ...

    def get_filing_document_list(
        self, cik: CIK, accession: Accession
    ) -> SecParsed[FilingDocumentList]:
        """``{accession}-index-headers.html`` under ``cik`` (an archive candidate or the verified
        archive CIK, G §2.1; never assumed)."""
        ...

    def get_filing_index(self, cik: CIK, accession: Accession) -> SecJson[FilingDirectoryIndex]: ...

    def download_document(
        self, cik: CIK, accession: Accession, document_name: DocumentName, *, max_bytes: int
    ) -> SecDownload:
        """``cik`` must be the filing's verified ``archive_cik``."""
        ...

    def download_bulk_submissions(self, dest_dir: Path) -> SecDownload: ...


@runtime_checkable
class SecUrls(Protocol):
    """Pure functions; the only place where SEC URLs are built (K §3 T-09)."""

    def submissions(self, cik: CIK) -> SecUrl: ...

    def submissions_page(self, file_name: str) -> SecUrl: ...

    def companyfacts(self, cik: CIK) -> SecUrl: ...

    def companyconcept(self, cik: CIK, taxonomy: str, tag: str) -> SecUrl: ...

    def filing_directory(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...

    def filing_index_headers(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...

    def filing_index_json(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...

    def filing_index_page(self, cik: CIK, accession: Accession) -> ArchiveUrl: ...

    def document(
        self, cik: CIK, accession: Accession, document_name: DocumentName
    ) -> ArchiveUrl: ...


__all__ = ["SecClient", "SecUrls"]
