"""PROVISIONAL app-service view types.

F §2.10 (`cii.app_services`) references `CatalogueSearch`, `Page[T]`, `IssuerProfile`, `QueryFilters`,
`SessionState` and `JobRef`, but package v0.9.3 does not define them. UI-01 also needs a few shapes for the
**proposed** extensions declared in `cii/app_services/api.py` (progress events, session history, metric list,
filing lineage, system status).

Every type in this module is PROVISIONAL: shapes are inferred from J (UI information architecture), E §3.10
(`chat_session`, `query_run`) and F §4, and must be confirmed or replaced by the contracts owner (F §8) before
the real services are implemented. They are kept in one module so the gap is visible and easy to review.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import Field

from cii.contracts.agent import QUESTION_MAX_CHARS, SELECTION_MAX_ISSUERS
from cii.contracts.enums import (
    ArtifactStatus,
    ArtifactType,
    BusinessCategory,
    ChatSessionStatus,
    CompanyFactsStatus,
    ConsistencyStatus,
    DecisionBasis,
    DownloadTestStatus,
    ExpectedCoverageStatus,
    FormFamily,
    IndustryClassification,
    JobStatus,
    JobType,
    PublishedTier,
    RunStatus,
    StageStatus,
)
from cii.contracts.filing import FilingRef
from cii.contracts.ids import CIK, Accession, ContractModel
from cii.contracts.issuer import (
    CatalogueEntry,
    IssuerRef,
    NameAlias,
    ResearchReadiness,
    SicObservation,
    TickerObservation,
)

T = TypeVar("T")


# ---- F §2.10 referenced, undefined ----------------------------------------------------------------
class CatalogueSearch(ContractModel):
    """Catalogue filters (J §3.1). Defaults follow J: Core + Adjacent, US-domiciled, tiers A + B, active."""

    text: str | None = Field(None, max_length=100)  # name, former name, ticker or CIK (case-insensitive)
    classifications: list[IndustryClassification] = Field(
        default_factory=lambda: [IndustryClassification.CORE, IndustryClassification.ADJACENT]
    )
    business_categories: list[BusinessCategory] = Field(default_factory=list)  # empty = all
    include_foreign_domiciled: bool = False
    tiers: list[PublishedTier] = Field(default_factory=lambda: [PublishedTier.A, PublishedTier.B])
    include_inactive: bool = False
    readiness: list[ResearchReadiness] = Field(default_factory=list)  # empty = all
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)


class Page(ContractModel, Generic[T]):  # noqa: UP046 — Pydantic generic model
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class EligibilitySummary(ContractModel):
    """Subset of `EligibilityDecision` shown on the issuer page (J §4 Eligibility panel)."""

    classification: IndustryClassification
    business_category: BusinessCategory
    decision_basis: DecisionBasis
    rules_version: str
    rationale: str | None
    decided_by: str
    decided_at: datetime
    reason_codes: list[str]


class AvailabilitySummary(ContractModel):
    """Subset of `AvailabilityResult` shown on the issuer page (J §4 Availability panel)."""

    check_time: datetime
    window_start_date: date
    window_end_date: date
    expected_coverage_status: ExpectedCoverageStatus
    expected_next_form: str | None
    expected_period_end: date | None
    statutory_due: date | None
    adjusted_due: date | None
    operational_due: date | None
    primary_download_status: DownloadTestStatus
    companyfacts_status: CompanyFactsStatus
    period_consistency_status: ConsistencyStatus
    unit_consistency_status: ConsistencyStatus


class IssuerProfile(ContractModel):
    entry: CatalogueEntry
    former_names: list[NameAlias]
    ticker_observations: list[TickerObservation]
    sic_observations: list[SicObservation]
    filer_category: str | None
    fiscal_year_end_mmdd: str | None
    business_address_country: str | None
    eligibility: EligibilitySummary | None
    availability: AvailabilitySummary | None
    indexed_filings: list[FilingRef]
    indexed_document_count: int


class QueryFilters(ContractModel):
    """Research scope controls (J §5 scope bar; persisted in `chat_session.filters`)."""

    filing_date_from: date | None = None
    filing_date_to: date | None = None
    fiscal_years: list[int] = Field(default_factory=list)  # empty = all in the corpus window
    include_amendments: bool = True
    form_families: list[FormFamily] | None = None  # None = all corpus forms (10-K, 10-Q, 8-K)


class SessionState(ContractModel):
    session_id: UUID
    status: ChatSessionStatus
    selected_issuer_ids: list[UUID] = Field(max_length=SELECTION_MAX_ISSUERS)
    filters: QueryFilters
    created_at: datetime
    last_active_at: datetime


class JobRef(ContractModel):
    job_id: UUID
    job_type: JobType
    status: JobStatus
    enqueued_at: datetime
    deduplicated: bool  # True when an equivalent job was already queued (idempotency key)


# ---- Proposed extensions (cii/app_services/api.py) ------------------------------------------------
class ServiceMode(StrEnum):
    DEMO = "demo"  # deterministic synthetic data; no provider, database or SEC access
    LIVE = "live"  # real application services (not implemented yet)


class ProgressStage(StrEnum):
    """User-facing research progress stages (J §5), in order."""

    CHECKING_SCOPE = "checking_scope"  # ingress + policy_gate
    PLANNING = "planning"  # planner
    RETRIEVING_EVIDENCE = "retrieving_evidence"  # executor: retrieval / lookup tools
    CALCULATING = "calculating"  # executor: calculate_metric / compare_metrics
    WRITING = "writing"  # synthesizer
    VERIFYING_CITATIONS = "verifying_citations"  # critic


PROGRESS_LABELS: dict[ProgressStage, str] = {
    ProgressStage.CHECKING_SCOPE: "Checking scope",
    ProgressStage.PLANNING: "Planning",
    ProgressStage.RETRIEVING_EVIDENCE: "Retrieving evidence",
    ProgressStage.CALCULATING: "Calculating",
    ProgressStage.WRITING: "Writing",
    ProgressStage.VERIFYING_CITATIONS: "Verifying citations",
}


class ProgressEvent(ContractModel):
    stage: ProgressStage
    state: Literal["started", "completed", "skipped", "failed"]
    detail: str | None = Field(None, max_length=200)
    elapsed_ms: int = Field(ge=0)


class QueryRunSummary(ContractModel):
    """One entry of the session history (J §5: question, status, trace ID)."""

    query_run_id: UUID
    question: str = Field(max_length=QUESTION_MAX_CHARS)
    asked_at: datetime
    status: RunStatus
    trace_id: str | None
    scope: list[IssuerRef]
    citation_count: int
    calculation_count: int
    warning_count: int


class MetricSummary(ContractModel):
    """Metric catalogue entry for the financial-analysis picker (J §7)."""

    metric_id: str
    name: str
    definition: str
    formula: str
    unit: str
    display: Literal["percent", "currency_millions", "ratio", "currency"]
    basis: Literal["FY", "Q", "INSTANT"]
    not_equivalent_to: list[str]


class ArtifactView(ContractModel):
    artifact_type: ArtifactType
    document_name: str | None
    sha256_prefix: str = Field(pattern=r"^[0-9a-f]{12}$")  # full hashes are admin-only (J §8)
    size_bytes: int = Field(ge=0)
    revision: int = Field(ge=1)
    status: ArtifactStatus


class FilingLineageView(ContractModel):
    """One filing in the read-only registry browser (J §8)."""

    filing: FilingRef
    issuer: IssuerRef
    form_family: FormFamily
    is_amendment: bool
    fiscal_year: int | None
    fetch_status: StageStatus
    parse_status: StageStatus
    validate_status: StageStatus
    index_status: StageStatus
    artifacts: list[ArtifactView]
    section_count: int
    chunk_count: int
    in_serving_index: bool


class FilingSearch(ContractModel):
    issuer_ids: list[UUID] = Field(default_factory=list)  # empty = all catalogued
    form_families: list[FormFamily] = Field(default_factory=list)
    fiscal_years: list[int] = Field(default_factory=list)
    accession: Accession | None = None
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)


class ComponentStatus(ContractModel):
    component: Literal["database", "vector_store", "model_endpoint", "sec_worker", "object_store"]
    label: str
    state: Literal["available", "degraded", "unavailable", "not_configured"]
    detail: str = Field(max_length=300)
    checked_at: datetime | None


class SystemStatus(ContractModel):
    mode: ServiceMode
    components: list[ComponentStatus]
    chat_available: bool
    chat_unavailable_reason: str | None = Field(None, max_length=300)
    calculations_available: bool
    catalogue_as_of: datetime | None
    contract_version: str


class DemoNotice(ContractModel):
    """Machine-readable demo labelling surfaced by every demo service."""

    mode: ServiceMode
    headline: str
    detail: str
    synthetic_cik_range: tuple[CIK, CIK] | None = None
