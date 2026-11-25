"""Module-local models of ``cii.catalogue`` (rows of its tables and of ``v_catalogue``).

The records mirror the DDL of ``0003_catalogue.sql`` / ``0005_availability.sql`` (column names
and value sets are the tie-breaker, conventions §3) and never leave this module: other modules see
the ``cii.contracts`` shapes built from them.

**Contract candidates** (shapes or codes that would cross a module boundary; reported to the owner
of ``cii.contracts`` instead of being added there):

* ``NotImplementedInPhaseError`` uses ``ErrorCode.TOOL_FAILED`` with
  ``details.reason = "not_implemented_in_this_phase"``; a dedicated ``ErrorCode`` (for example
  ``NOT_IMPLEMENTED``) would be clearer.
* ``DiscoverySource`` has no field for the explicit candidate CIK list of a ``submissions_api``
  run; the list is injected into ``RuleBasedDiscoveryService`` instead (candidate field
  ``DiscoverySource.candidate_ciks: list[CIK]``).
* ``EXTRA_REASON_CODES``: eligibility reason codes used for ambiguous inputs the proposed rules
  file does not name (missing entity type, missing SIC, SIC outside the discovery range).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from cii.contracts.availability import AvailabilityResult
from cii.contracts.enums import (
    AvailabilityReason,
    BusinessCategory,
    CompanyFactsStatus,
    DataTier,
    DiscoveryPresence,
    DiscoverySourceKind,
    ErrorCode,
    ExchangeListingStatus,
    IndustryClassification,
    PublishedTier,
    RelationshipStatus,
    RelationshipType,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.facts import ConceptCoverage
from cii.contracts.issuer import EligibilityDecision

# Reason codes for ambiguous inputs that the proposed rules file does not name (contract candidate).
REASON_ENTITY_TYPE_UNKNOWN = "ENTITY_TYPE_UNKNOWN"
REASON_SIC_MISSING = "SIC_MISSING"
REASON_SIC_OUTSIDE_RANGE = "SIC_OUTSIDE_DISCOVERY_RANGE"
EXTRA_REASON_CODES = frozenset(
    {REASON_ENTITY_TYPE_UNKNOWN, REASON_SIC_MISSING, REASON_SIC_OUTSIDE_RANGE}
)


class NotImplementedInPhaseError(CIIError):
    """A catalogue operation that this implementation phase deliberately does not provide."""

    def __init__(self, operation: str) -> None:
        super().__init__(
            ErrorCode.TOOL_FAILED,
            retryable=False,
            user_message="This operation is not available in this phase.",
            details={"reason": "not_implemented_in_this_phase", "operation": operation},
        )


@dataclass(frozen=True)
class IssuerRecord:
    """Row of ``cii.issuer``."""

    issuer_id: UUID
    cik: str
    current_name: str
    first_seen_at: datetime
    last_seen_at: datetime
    entity_type: str | None = None
    current_sic: str | None = None
    current_sic_description: str | None = None
    filer_category: str | None = None
    fiscal_year_end_mmdd: str | None = None
    incorporation_code: str | None = None
    incorporation_jurisdiction: str | None = None
    incorporation_country: str | None = None
    business_address_country: str | None = None
    us_domiciled: bool | None = None
    domicile_rule_version: str | None = None
    sec_reporting_status: SecReportingStatus = SecReportingStatus.unknown
    last_periodic_filing_date: date | None = None
    exchange_listing_status: ExchangeListingStatus = ExchangeListingStatus.unknown
    classification: IndustryClassification = IndustryClassification.review_required
    business_category: BusinessCategory = BusinessCategory.unknown
    current_decision_id: UUID | None = None
    discovery_presence: DiscoveryPresence = DiscoveryPresence.present
    first_discovery_run_id: UUID | None = None
    last_seen_run_id: UUID | None = None
    latest_submissions_artifact_id: UUID | None = None


@dataclass(frozen=True)
class AliasRecord:
    """Row of ``cii.issuer_alias`` (unique by issuer, type, normalized name, SEC valid-from)."""

    issuer_id: UUID
    alias_type: str  # current_name | former_name
    name: str
    normalized_name: str
    sec_valid_from: date | None
    sec_valid_to: date | None
    source: str  # submissions_api | bulk_submissions_zip
    first_observed_at: datetime
    last_observed_at: datetime


@dataclass(frozen=True)
class TickerObservationRecord:
    """Row of ``cii.issuer_ticker_observation`` (G §4.3)."""

    observation_id: UUID
    issuer_id: UUID
    ticker: str
    exchange: str | None
    source: str
    first_observed_at: datetime
    last_observed_at: datetime
    is_current: bool


@dataclass(frozen=True)
class SicObservationRecord:
    """Row of ``cii.issuer_sic_observation`` (G §4.3)."""

    observation_id: UUID
    issuer_id: UUID
    sic: str
    sic_description: str | None
    source: str
    first_observed_at: datetime
    last_observed_at: datetime
    first_run_id: UUID | None
    last_run_id: UUID | None
    is_current: bool


@dataclass(frozen=True)
class TickerPlan:
    """G §4.3 interval update for one source: touch, close and insert observations."""

    touch: tuple[UUID, ...]
    close: tuple[UUID, ...]
    insert: tuple[TickerObservationRecord, ...]
    observed_at: datetime


@dataclass(frozen=True)
class SicPlan:
    touch: tuple[UUID, ...]
    close: tuple[UUID, ...]
    insert: tuple[SicObservationRecord, ...]
    observed_at: datetime
    run_id: UUID | None


@dataclass(frozen=True)
class RelationshipRecord:
    """Row of ``cii.issuer_relationship``."""

    relationship_id: UUID
    subject_issuer_id: UUID
    object_issuer_id: UUID
    relationship_type: RelationshipType
    status: RelationshipStatus
    basis: str  # detected | manual
    recorded_by: str
    recorded_at: datetime
    effective_date: date | None = None
    evidence: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class LocationCode:
    """Row of ``cii.ref_edgar_location_code``."""

    code: str
    name: str
    iso_country: str | None
    is_us_state_or_dc: bool
    is_us_territory: bool


@dataclass(frozen=True)
class DiscoveryRunRecord:
    """Row of ``cii.discovery_run``."""

    run_id: UUID
    source_kind: DiscoverySourceKind
    status: RunLifecycleStatus
    rules_version: str
    started_at: datetime
    discovery_config: dict[str, Any]
    finished_at: datetime | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, Any] = field(default_factory=dict)
    candidate_manifest_artifact_id: UUID | None = None
    error: dict[str, Any] | None = None


@dataclass(frozen=True)
class DecisionWrite:
    """One append to ``issuer_eligibility_decision`` plus the denormalized issuer columns."""

    decision: EligibilityDecision
    discovery_run_id: UUID | None = None


@dataclass(frozen=True)
class StoredAvailabilityRun:
    """Row of ``cii.availability_run``: the contract result plus the audit columns."""

    result: AvailabilityResult
    batch_id: UUID | None = None
    submissions_artifact_id: UUID | None = None
    companyfacts_artifact_id: UUID | None = None


@dataclass(frozen=True)
class CatalogueRow:
    """Row of ``cii.v_catalogue`` (E §3.12); flags are computed by ``CatalogueQuery``."""

    issuer_id: UUID
    cik: str
    current_name: str
    classification: IndustryClassification
    business_category: BusinessCategory
    us_domiciled: bool | None
    incorporation_jurisdiction: str | None
    incorporation_country: str | None
    business_address_country: str | None
    sec_reporting_status: SecReportingStatus
    exchange_listing_status: ExchangeListingStatus
    filer_category: str | None
    fiscal_year_end_mmdd: str | None
    tickers: tuple[str, ...]
    exchanges: tuple[str, ...]
    published_tier: PublishedTier | None
    data_tier: DataTier | None
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    last_attempt_status: str | None
    latest_tracked_form: str | None
    latest_tracked_filing_date: date | None
    tenk_count: int
    tenk_amendment_count: int
    tenq_count: int
    tenq_amendment_count: int
    eightk_selected_count: int
    tenk_filing_dates: tuple[date, ...]
    tenq_filing_dates: tuple[date, ...]
    eightk_filing_dates: tuple[date, ...]
    xbrl_coverage_ratio: Decimal | None
    companyfacts_status: CompanyFactsStatus | None
    core_concept_coverage: tuple[ConceptCoverage, ...]
    failure_reasons: tuple[AvailabilityReason, ...]
    indexed_filing_count: int
    active_fact_count: int
    research_readiness: str  # indexed | facts_only | metadata_only


def research_readiness_of(indexed_filing_count: int, active_fact_count: int) -> str:
    """The ``v_catalogue.research_readiness`` CASE expression."""
    if indexed_filing_count > 0:
        return "indexed"
    if active_fact_count > 0:
        return "facts_only"
    return "metadata_only"


__all__ = [
    "EXTRA_REASON_CODES",
    "REASON_ENTITY_TYPE_UNKNOWN",
    "REASON_SIC_MISSING",
    "REASON_SIC_OUTSIDE_RANGE",
    "AliasRecord",
    "CatalogueRow",
    "DecisionWrite",
    "DiscoveryRunRecord",
    "IssuerRecord",
    "LocationCode",
    "NotImplementedInPhaseError",
    "RelationshipRecord",
    "SicObservationRecord",
    "SicPlan",
    "StoredAvailabilityRun",
    "TickerObservationRecord",
    "TickerPlan",
    "research_readiness_of",
]
