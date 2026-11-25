"""Issuer catalogue models: summaries for the explorer, full detail for the issuer page, and facets."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field

from .common import (
    CIK,
    SIC,
    Accession,
    ApiModel,
    DataWarning,
    Envelope,
    FormCode,
    Page,
    PeriodRef,
    RequestModel,
)


class Classification(StrEnum):
    """Eligibility classification (spec §3.2). ``excluded`` issuers are never returned to the public UI."""

    CORE = "core"
    ADJACENT = "adjacent"
    REVIEW_REQUIRED = "review_required"


class AvailabilityTier(StrEnum):
    """Data availability tier (spec §5.1): A Ready, B Partial, C Unavailable."""

    A = "A"
    B = "B"
    C = "C"


class Readiness(StrEnum):
    INDEXED = "indexed"  # filings parsed, chunked and in the retrieval index
    FACTS_ONLY = "facts_only"  # XBRL facts available, no text index
    METADATA_ONLY = "metadata_only"  # identity and filing list only
    NOT_AVAILABLE = "not_available"


class Domicile(ApiModel):
    us_domiciled: bool
    jurisdiction: str = Field(max_length=80, description="State or country of incorporation, e.g. 'Delaware'.")
    label: str = Field(max_length=120, description="Display text, e.g. 'Incorporated in Ireland · US-listed'.")


class TickerAlias(ApiModel):
    """A dated alias: the ticker is observed, never the issuer's identity (CIK is canonical)."""

    ticker: str = Field(pattern=r"^[A-Z0-9.\-]{1,12}$")
    exchange: str | None = Field(default=None, max_length=24)
    observed_from: date | None = None
    observed_to: date | None = Field(default=None, description="None means current.")


class LatestFiling(ApiModel):
    form: FormCode
    filing_date: date
    accession: Accession


class IssuerSummary(ApiModel):
    cik: CIK
    name: str = Field(max_length=200)
    tickers: list[TickerAlias] = Field(default_factory=list)
    business_category: str = Field(max_length=80)
    sic: SIC
    sic_description: str = Field(max_length=120)
    domicile: Domicile
    classification: Classification
    availability_tier: AvailabilityTier
    readiness: Readiness
    research_ready: bool = Field(
        description="Authoritative flag computed by the backend. The UI never derives readiness itself."
    )
    last_availability_check_at: datetime | None = None
    latest_filing: LatestFiling | None = None
    latest_qualifying_filing_date: date | None = Field(
        default=None,
        description="Most recent qualifying filing date used by the D-04 issuer ordering (ADR-0017).",
    )
    filing_counts_365d: dict[str, int] = Field(
        default_factory=dict, description="Count of filings by form in the trailing 365 days."
    )
    warnings: list[DataWarning] = Field(default_factory=list)


class IssuerFilters(RequestModel):
    q: str | None = Field(default=None, max_length=100, description="Name, former name, ticker or CIK.")
    classification: list[Classification] = Field(default_factory=list)
    domicile: Literal["us", "foreign", "all"] = "all"
    research_ready: bool | None = None
    availability_tier: list[AvailabilityTier] = Field(default_factory=list)
    business_category: list[str] = Field(default_factory=list)
    sic: list[SIC] = Field(default_factory=list)
    has_form: list[FormCode] = Field(
        default_factory=list, description="Only issuers with a filing of every listed form in the last 365 days."
    )
    limit: int = Field(default=50, ge=1, le=200)
    cursor: str | None = Field(default=None, max_length=200)


class IssuerPageData(Page):
    items: list[IssuerSummary]
    snapshot_at: datetime | None = Field(default=None, description="When availability was last computed.")


class IssuerPageResponse(Envelope):
    data: IssuerPageData


class FacetValue(ApiModel):
    value: str = Field(max_length=80)
    label: str = Field(max_length=120)
    count: int = Field(ge=0)


class CatalogueFacets(ApiModel):
    business_categories: list[FacetValue]
    sic_codes: list[FacetValue]
    classifications: list[FacetValue]
    availability_tiers: list[FacetValue]


class FacetsResponse(Envelope):
    data: CatalogueFacets


# ---------------------------------------------------------------------------------------------- detail
class FormerName(ApiModel):
    name: str = Field(max_length=200)
    from_date: date | None = None
    to_date: date | None = None


class SicObservation(ApiModel):
    sic: SIC
    description: str = Field(max_length=120)
    source: str = Field(max_length=80)
    observed_on: date | None = None


class EligibilityDecision(ApiModel):
    classification: Classification
    basis: Literal["rule", "manual"]
    rules_version: str = Field(max_length=40)
    rationale: str = Field(max_length=800, description="Why the issuer is in (or out of) the core universe.")
    reason_codes: list[str] = Field(default_factory=list)
    reviewer: str | None = Field(default=None, max_length=80)
    decided_at: datetime | None = None


class FormAvailability(ApiModel):
    form: FormCode
    count_365d: int = Field(ge=0)
    latest_filing_date: date | None = None
    latest_accession: Accession | None = None
    next_expected_due: date | None = None
    status: Literal["current", "overdue", "none_expected", "unknown"] = "unknown"


class ConceptCoverage(ApiModel):
    concept: str = Field(max_length=80, description="Standard concept group, e.g. 'Revenue'.")
    present: bool
    tag_used: str | None = Field(default=None, max_length=120, description="XBRL element used.")
    latest_period_end: date | None = None


class CompanyFactsCoverage(ApiModel):
    status: Literal["available", "partial", "missing", "not_checked"]
    concepts_required: int = Field(ge=0)
    concepts_present: int = Field(ge=0)
    last_fetched_at: datetime | None = None
    concepts: list[ConceptCoverage] = Field(default_factory=list)


class QualityIssue(ApiModel):
    code: str = Field(max_length=64)
    severity: Literal["info", "caution", "critical"]
    message: str = Field(max_length=300)


class DataQuality(ApiModel):
    ingestion_status: Literal["complete", "partial", "in_progress", "failed", "not_started"]
    last_ingestion_at: datetime | None = None
    indexed_filings: int = Field(ge=0)
    total_tracked_filings: int = Field(ge=0)
    issues: list[QualityIssue] = Field(default_factory=list)


class SourceReference(ApiModel):
    label: str = Field(max_length=120)
    kind: Literal["submissions", "company_facts", "filing_index", "company_page", "other"]
    url: str | None = Field(default=None, max_length=500, description="https://www.sec.gov or data.sec.gov only.")


class IssuerDetail(IssuerSummary):
    former_names: list[FormerName] = Field(default_factory=list)
    business_description: str | None = Field(default=None, max_length=2000)
    business_description_source: str | None = Field(
        default=None, max_length=200, description="Filing the description was taken from."
    )
    sic_observations: list[SicObservation] = Field(default_factory=list)
    eligibility: EligibilityDecision
    filer_category: str | None = Field(default=None, max_length=60)
    fiscal_year_end: str | None = Field(default=None, pattern=r"^[0-9]{4}$", description="MMDD.")
    form_availability: list[FormAvailability] = Field(default_factory=list)
    latest_reporting_period: PeriodRef | None = None
    company_facts: CompanyFactsCoverage
    data_quality: DataQuality
    source_references: list[SourceReference] = Field(default_factory=list)


class IssuerDetailResponse(Envelope):
    data: IssuerDetail
