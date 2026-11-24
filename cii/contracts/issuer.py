"""Issuer contracts (F §4.2) and availability coverage (F §4.4)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from cii.contracts.enums import (
    AvailabilityReason,
    BusinessCategory,
    DataTier,
    ExchangeListingStatus,
    IndustryClassification,
    PublishedTier,
    SecReportingStatus,
)
from cii.contracts.ids import CIK, SIC, Accession, ContractModel, Ticker

ResearchReadiness = Literal["indexed", "facts_only", "metadata_only"]


class NameAlias(ContractModel):
    alias_type: Literal["current_name", "former_name"]
    name: str
    sec_valid_from: date | None
    sec_valid_to: date | None
    first_observed_at: datetime
    last_observed_at: datetime


class TickerObservation(ContractModel):
    ticker: Ticker
    exchange: str | None
    source: Literal["submissions_api", "bulk_submissions_zip", "company_tickers_exchange", "cover_page_xbrl"]
    first_observed_at: datetime
    last_observed_at: datetime
    is_current: bool


class SicObservation(ContractModel):
    sic: SIC
    sic_description: str | None
    source: Literal["submissions_api", "bulk_submissions_zip", "filing_header"]
    first_observed_at: datetime
    last_observed_at: datetime
    is_current: bool


class IssuerRef(ContractModel):
    issuer_id: UUID
    cik: CIK
    name: str


class ConceptCoverage(ContractModel):
    group: str
    present: bool
    tag: str | None
    unit: str | None
    period_start: date | None
    period_end: date | None
    accession_number: Accession | None
    note: str | None


class CatalogueEntry(ContractModel):
    """One row of `v_catalogue` plus computed flags (F §4.2)."""

    issuer: IssuerRef
    tickers: list[Ticker]
    exchanges: list[str]
    classification: IndustryClassification
    business_category: BusinessCategory
    us_domiciled: bool | None
    incorporation_jurisdiction: str | None
    incorporation_country: str | None
    sec_reporting_status: SecReportingStatus
    exchange_listing_status: ExchangeListingStatus
    published_tier: PublishedTier | None
    data_tier: DataTier | None
    latest_tracked_form: str | None
    latest_tracked_filing_date: date | None
    tenk_count: int
    tenk_amendment_count: int
    tenq_count: int
    tenq_amendment_count: int
    eightk_selected_count: int
    tenk_filing_dates: list[date]
    tenq_filing_dates: list[date]
    eightk_filing_dates: list[date]
    xbrl_coverage_ratio: Decimal | None
    core_concept_coverage: list[ConceptCoverage]
    last_success_at: datetime | None
    last_attempt_status: Literal["succeeded", "failed"] | None
    is_stale: bool
    research_readiness: ResearchReadiness
    selectable: bool
    chat_enabled: bool
    calc_enabled: bool
    failure_reasons: list[AvailabilityReason] = Field(default_factory=list)
