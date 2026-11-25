"""App-service view types: the shapes ``app/`` and ``cii.cli`` consume (F §2.10; J).

F §2.10 references ``CatalogueSearch``, ``Page``, ``IssuerProfile``, ``QueryFilters``,
``SessionState``, ``JobRef`` and ``PreflightReport`` without defining them. The UI also needs
shapes for progress events, session history, the metric picker, the filing lineage browser and
system status. Their fields are inferred from J (UI information architecture), E §3.10
(``chat_session``, ``query_run``), E §3.2 (``integration_preflight_run``) and F §4, and match
what the Streamlit UI already consumes field for field.

``QueryFilters`` is defined in ``cii.contracts.agent`` and ``JobRef`` in ``cii.contracts.jobs``;
both are re-exported here.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue

from cii.contracts.agent import (
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    CapabilityFlags,
    QueryFilters,
)
from cii.contracts.base import ContractModel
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
    PreflightStatus,
    PublishedTier,
    RunStatus,
    StageStatus,
)
from cii.contracts.filing import FilingRef
from cii.contracts.ids import Accession, Sha256
from cii.contracts.issuer import (
    CatalogueEntry,
    IssuerRef,
    NameAlias,
    ResearchReadiness,
    SicObservation,
    TickerObservation,
)
from cii.contracts.jobs import JobRef

# --- F §2.10 referenced, not defined ---------------------------------------------------------


class CatalogueSearch(ContractModel):
    """Catalogue filters (J §3.1).

    Defaults follow J: Core + Adjacent, US-domiciled, tiers A + B, active.
    """

    # name, former name, ticker or CIK (case-insensitive)
    text: str | None = Field(None, max_length=100)
    classifications: list[IndustryClassification] = Field(
        default_factory=lambda: [IndustryClassification.core, IndustryClassification.adjacent]
    )
    business_categories: list[BusinessCategory] = Field(default_factory=list)  # empty = all
    include_foreign_domiciled: bool = False
    tiers: list[PublishedTier] = Field(default_factory=lambda: [PublishedTier.A, PublishedTier.B])
    include_inactive: bool = False
    readiness: list[ResearchReadiness] = Field(default_factory=list)  # empty = all
    page: int = Field(1, ge=1)
    page_size: int = Field(50, ge=1, le=200)


class Page[T](ContractModel):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)


class EligibilitySummary(ContractModel):
    """Subset of ``EligibilityDecision`` shown on the issuer page (J §4 Eligibility panel)."""

    classification: IndustryClassification
    business_category: BusinessCategory
    decision_basis: DecisionBasis
    rules_version: str
    rationale: str | None
    decided_by: str
    decided_at: AwareDatetime
    reason_codes: list[str]


class AvailabilitySummary(ContractModel):
    """Subset of ``AvailabilityResult`` shown on the issuer page (J §4 Availability panel)."""

    check_time: AwareDatetime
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


class SessionState(ContractModel):
    """Row of ``chat_session`` as the UI sees it (E §3.10)."""

    session_id: UUID
    status: ChatSessionStatus
    selected_issuer_ids: list[UUID] = Field(max_length=SELECTION_MAX_ISSUERS)
    filters: QueryFilters
    created_at: AwareDatetime
    last_active_at: AwareDatetime


class PreflightCheckResult(ContractModel):
    """One entry of ``integration_preflight_run.results``: ``{outcome, measurements, evidence}``.

    Every check ends as passed, failed or not_supported, never unknown (preflight spec).
    """

    outcome: Literal["passed", "failed", "not_supported"]
    measurements: dict[str, JsonValue] = Field(default_factory=dict)
    evidence: JsonValue = None


class PreflightReport(ContractModel):
    """Row of ``integration_preflight_run`` (E §3.2); result of ``preflight_report()``.

    ``environment`` is the DDL value (``dev`` / ``ci`` / ``prod``) as text: the ``Environment``
    enumeration is not defined in the contracts yet (open owner item, AMB-08 register §7).
    """

    preflight_id: UUID
    spec_version: str
    environment: str
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    status: PreflightStatus
    results: dict[str, PreflightCheckResult]  # check_id -> result
    capabilities: CapabilityFlags
    config_hash: Sha256
    report_artifact_id: UUID | None


# --- UI extensions (cii.app_services) --------------------------------------------------------


class ServiceMode(StrEnum):
    demo = "demo"  # deterministic synthetic data; no provider, database or SEC access
    live = "live"  # real application services


class ProgressStage(StrEnum):
    """User-facing research progress stages (J §5), in order."""

    checking_scope = "checking_scope"  # ingress + policy_gate
    planning = "planning"  # planner
    retrieving_evidence = "retrieving_evidence"  # executor: retrieval / lookup tools
    calculating = "calculating"  # executor: calculate_metric / compare_metrics
    writing = "writing"  # synthesizer
    verifying_citations = "verifying_citations"  # critic


PROGRESS_LABELS: dict[ProgressStage, str] = {
    ProgressStage.checking_scope: "Checking scope",
    ProgressStage.planning: "Planning",
    ProgressStage.retrieving_evidence: "Retrieving evidence",
    ProgressStage.calculating: "Calculating",
    ProgressStage.writing: "Writing",
    ProgressStage.verifying_citations: "Verifying citations",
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
    asked_at: AwareDatetime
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
    checked_at: AwareDatetime | None


class SystemStatus(ContractModel):
    mode: ServiceMode
    components: list[ComponentStatus]
    chat_available: bool
    chat_unavailable_reason: str | None = Field(None, max_length=300)
    calculations_available: bool
    catalogue_as_of: AwareDatetime | None
    contract_version: str


__all__ = [
    "PROGRESS_LABELS",
    "ArtifactView",
    "AvailabilitySummary",
    "CatalogueSearch",
    "ComponentStatus",
    "EligibilitySummary",
    "FilingLineageView",
    "FilingSearch",
    "IssuerProfile",
    "JobRef",
    "MetricSummary",
    "Page",
    "PreflightCheckResult",
    "PreflightReport",
    "ProgressEvent",
    "ProgressStage",
    "QueryFilters",
    "QueryRunSummary",
    "ServiceMode",
    "SessionState",
    "SystemStatus",
]
