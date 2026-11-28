"""Dashboard, system-status and visitor-session models.

Nothing here carries a credential, a provider URL, a connection string or an internal host name: the public
status page shows *whether* a component works, never *how it is configured*.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from .common import (
    CIK,
    Accession,
    ApiModel,
    Envelope,
    FormCode,
    Measure,
    OpaqueId,
    RequestModel,
    unavailable,
)
from .filings import FilingSummary
from .research import ServiceLimits

HealthState = Literal["ok", "degraded", "down", "unknown"]


class ComponentHealth(ApiModel):
    id: Literal[
        "sec_edgar",
        "iit_chat",
        "iit_embeddings",
        "qdrant",
        "postgres",
        "object_storage",
        "api",
    ]
    label: str = Field(max_length=80)
    state: HealthState
    checked_at: datetime | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    detail: str | None = Field(default=None, max_length=200, description="Safe, non-sensitive summary.")


# ---------------------------------------------------------------------------------------- dashboard


_NOT_REPORTED = "Not reported by this API version."


class CatalogueCounts(ApiModel):
    total_discovered: Measure = Field(
        description="Issuers found by SEC discovery (census, seed list or nomination), whatever their SEC status "
        "and classification. The catalogue pages list only the active issuers of a public classification."
    )
    research_ready: Measure
    partial: Measure
    unavailable: Measure
    review_required: Measure
    last_refresh_at: datetime | None = Field(
        default=None, description="The latest successful availability check of any listed issuer."
    )
    # Company counts at each step of the corpus, reported separately (glossary §7). Defaults keep a
    # newer UI working against an older API: the count is shown as unavailable, never as zero.
    eligible: Measure = Field(
        default_factory=lambda: unavailable(_NOT_REPORTED),
        description="Selectable issuers: core or adjacent, SEC-active and availability tier A or B.",
    )
    ingested: Measure = Field(
        default_factory=lambda: unavailable(_NOT_REPORTED),
        description="Eligible issuers with at least one filing fetched and parsed.",
    )
    searchable: Measure = Field(
        default_factory=lambda: unavailable(_NOT_REPORTED),
        description="Eligible issuers with at least one filing in the serving search index.",
    )


class FormCoverage(ApiModel):
    form: FormCode
    filings_tracked: Measure
    filings_indexed: Measure
    issuers_with_filing: Measure


class JobSummary(ApiModel):
    job_id: OpaqueId
    kind: Literal["catalogue_refresh", "availability_check", "filing_ingest", "xbrl_extract", "index_build"]
    status: Literal["queued", "running", "succeeded", "failed"]
    cik: CIK | None = None
    accession: Accession | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_code: str | None = Field(default=None, max_length=64)
    message: str | None = Field(default=None, max_length=200)


class IngestionActivity(ApiModel):
    last_activity_at: datetime | None = None
    running: Measure
    queued: Measure
    failed_24h: Measure
    recent: list[JobSummary] = Field(default_factory=list)


class DailyCount(ApiModel):
    day: date
    count: int = Field(ge=0)


class ResearchActivity(ApiModel):
    """Aggregate, privacy-safe usage: counts only — no questions, no visitor identifiers."""

    window_days: int = Field(ge=1, le=90)
    queries: Measure
    answered: Measure
    abstained: Measure
    refused: Measure
    failed: Measure
    by_day: list[DailyCount] = Field(default_factory=list)


class DashboardSummary(ApiModel):
    catalogue: CatalogueCounts
    coverage: list[FormCoverage]
    ingestion: IngestionActivity
    latest_filings: list[FilingSummary]
    research_activity: ResearchActivity
    health: list[ComponentHealth]


class DashboardResponse(Envelope):
    data: DashboardSummary


# ---------------------------------------------------------------------------------------- status


class RefreshTimes(ApiModel):
    catalogue_at: datetime | None = None
    availability_at: datetime | None = None
    ingestion_at: datetime | None = None
    sec_probe_at: datetime | None = None


class FailureSummary(ApiModel):
    occurred_at: datetime
    stage: Literal["retrieve", "archive", "parse", "xbrl", "chunk", "embed", "index", "other"]
    cik: CIK | None = None
    accession: Accession | None = None
    error_code: str = Field(max_length=64)
    message: str = Field(max_length=200)


class ComponentReadiness(ApiModel):
    ready: bool
    detail: str | None = Field(default=None, max_length=200)


class EmbeddingReadiness(ComponentReadiness):
    model: str = Field(max_length=80)
    dimensions: int = Field(ge=1)
    chunks_embedded: Measure
    chunks_total: Measure


class IndexReadiness(ComponentReadiness):
    schema_version: str | None = Field(default=None, max_length=40)
    points: Measure


class SystemStatus(ApiModel):
    overall: HealthState
    checked_at: datetime
    refresh: RefreshTimes
    components: list[ComponentHealth]
    ingestion: IngestionActivity
    failures: list[FailureSummary] = Field(default_factory=list)
    embeddings: EmbeddingReadiness
    index: IndexReadiness
    retrieval: ComponentReadiness
    limits: ServiceLimits | None = None


class SystemStatusResponse(Envelope):
    data: SystemStatus


# ---------------------------------------------------------------------------------------- advisory/session


class AdvisorySection(ApiModel):
    heading: str = Field(max_length=100)
    body: str = Field(max_length=1200)
    bullets: list[str] = Field(default_factory=list, max_length=12)


class DataProcessor(ApiModel):
    name: str = Field(max_length=100)
    role: str = Field(max_length=200)
    receives: str = Field(max_length=300, description="What data this processor can receive.")


class Advisory(ApiModel):
    """Visitor advisory and data-handling notice. Owned by the backend, which knows what is logged (D-01)."""

    version: str = Field(max_length=40)
    status: Literal["draft", "final"] = Field(
        description="'draft' until logging and retention behaviour is verified (ADR-0017 D-01)."
    )
    title: str = Field(max_length=120)
    summary: str = Field(max_length=500)
    sections: list[AdvisorySection]
    processors: list[DataProcessor]
    collected_data: list[str] = Field(description="What the service itself processes about a visit.")
    retention: str | None = Field(default=None, max_length=400, description="None when not yet documented.")
    retention_verified: bool = False
    acceptance_label: str = Field(max_length=200)


class AdvisoryResponse(Envelope):
    data: Advisory


class SessionCreateRequest(RequestModel):
    client_name: Literal["cii-streamlit-ui"] = "cii-streamlit-ui"


class Session(ApiModel):
    session_id: OpaqueId = Field(
        description="Opaque bearer token. Send only in X-CII-Session; never include in URLs, query strings or logs."
    )
    created_at: datetime
    expires_at: datetime
    advisory_version: str = Field(max_length=40)
    advisory_accepted: bool = False
    limits: ServiceLimits


class SessionResponse(Envelope):
    data: Session


class AdvisoryAcceptanceRequest(RequestModel):
    advisory_version: str = Field(max_length=40)
    accepted: Literal[True]


class AdvisoryAcceptance(ApiModel):
    accepted_at: datetime
    advisory_version: str = Field(max_length=40)


class AdvisoryAcceptanceResponse(Envelope):
    data: AdvisoryAcceptance


class Health(ApiModel):
    status: Literal["ok"]
    api_version: str
    server_time: datetime

    @model_validator(mode="after")
    def _aware(self) -> Health:
        if self.server_time.tzinfo is None:
            raise ValueError("server_time must be timezone-aware")
        return self


class HealthResponse(Envelope):
    data: Health
