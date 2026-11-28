"""Filing registry models: the filing list, per-filing lineage (artifact hash, parse and index state) and the
section excerpts used for source preview."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from .common import CIK, Accession, ApiModel, Envelope, FormCode, Page, RequestModel, Sha256


class StageState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    # Some but not all of the filing's chunks are searchable (the stage message gives the counts).
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class ProcessingStage(ApiModel):
    """One step of the chain: retrieved -> archived -> parsed -> xbrl -> chunked -> embedded -> indexed."""

    stage: Literal["retrieved", "archived", "parsed", "xbrl_extracted", "chunked", "embedded", "indexed"]
    state: StageState
    completed_at: datetime | None = None
    message: str | None = Field(default=None, max_length=200)


class FilingSummary(ApiModel):
    cik: CIK
    issuer_name: str = Field(max_length=200)
    accession: Accession
    form: FormCode
    filing_date: date
    period_of_report: date | None = None
    primary_document: str = Field(max_length=200)
    is_amendment: bool = False
    items: list[str] = Field(default_factory=list, description="8-K item numbers, e.g. ['2.02', '9.01'].")
    sec_document_url: str | None = Field(
        default=None,
        max_length=500,
        description="https://www.sec.gov/Archives/... URL of the primary document; None when not verified.",
    )
    sec_index_url: str | None = Field(default=None, max_length=500)
    processing: Literal["complete", "partial", "in_progress", "failed", "not_started"]


class FilingFilters(RequestModel):
    cik: list[CIK] = Field(default_factory=list)
    form: list[FormCode] = Field(default_factory=list)
    filed_from: date | None = None
    filed_to: date | None = None
    processing: list[Literal["complete", "partial", "in_progress", "failed", "not_started"]] = Field(
        default_factory=list
    )
    limit: int = Field(default=50, ge=1, le=200)
    cursor: str | None = Field(default=None, max_length=200)


class FilingPageData(Page):
    items: list[FilingSummary]


class FilingPageResponse(Envelope):
    data: FilingPageData


class ArtifactView(ApiModel):
    """An original artifact preserved byte-for-byte. The digest is over the original uncompressed bytes."""

    artifact_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{6,64}$")
    kind: Literal["primary_document", "exhibit", "xbrl_instance", "financial_report", "index", "other"]
    document_name: str = Field(max_length=200)
    content_type: str = Field(max_length=80)
    size_bytes: int = Field(ge=0)
    sha256: Sha256
    preserved: bool = Field(description="True when the original bytes are archived in object storage.")
    retrieved_at: datetime | None = None
    sec_url: str | None = Field(default=None, max_length=500)


class SectionView(ApiModel):
    section_id: str = Field(pattern=r"^[A-Za-z0-9_.\-]{1,80}$")
    label: str = Field(max_length=160, description="e.g. 'Item 1A — Risk Factors'.")
    item: str | None = Field(default=None, max_length=20)
    chunk_count: int = Field(ge=0)
    parse_confidence: Literal["high", "medium", "low"] | None = None
    locator: str = Field(max_length=200, description="Stable citation locator for the section.")


class XbrlSummary(ApiModel):
    available: bool
    fact_count: int = Field(ge=0)
    taxonomy: str | None = Field(default=None, max_length=40)


class FilingDetail(FilingSummary):
    stages: list[ProcessingStage]
    artifacts: list[ArtifactView]
    sections: list[SectionView]
    xbrl: XbrlSummary
    chunk_count: int = Field(ge=0)
    index_ready: bool


class FilingDetailResponse(Envelope):
    data: FilingDetail


class SectionExcerpt(ApiModel):
    section_id: str
    label: str = Field(max_length=160)
    text: str = Field(max_length=6000, description="Plain text, bounded; never HTML.")
    truncated: bool
    locator: str = Field(max_length=200)
    chunk_ids: list[str] = Field(default_factory=list)


class SectionExcerptResponse(Envelope):
    data: SectionExcerpt
