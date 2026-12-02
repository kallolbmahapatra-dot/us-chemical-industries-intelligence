"""Issuer contracts and catalogue operation models (F §4.2, F §2.1; E §3.3).

Models F references without defining them (``RuleTraceEntry``, ``IssuerMention``,
``DiscoverySource``, ``DiscoveryRunSummary``, ``IssuerSnapshot``, ``ManualDecisionCommand``,
``ReviewImportSummary``) carry the minimum fields the F §2.1 signatures and the DDL imply.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.enums import (
    AvailabilityReason,
    BusinessCategory,
    DataTier,
    DecisionBasis,
    DiscoveryPresence,
    DiscoverySourceKind,
    ExchangeListingStatus,
    IndustryClassification,
    PublishedTier,
    RunLifecycleStatus,
    SecReportingStatus,
)
from cii.contracts.facts import ConceptCoverage
from cii.contracts.ids import CIK, SIC, Accession, Ticker

ResearchReadiness = Literal["indexed", "facts_only", "metadata_only"]

MANUAL_RATIONALE_MIN_CHARS = 20  # DDL ck_manual_rationale; eligibility rules manual_decisions


class NameAlias(ContractModel):
    alias_type: Literal["current_name", "former_name"]
    name: str
    sec_valid_from: date | None
    sec_valid_to: date | None
    first_observed_at: AwareDatetime
    last_observed_at: AwareDatetime


class TickerObservation(ContractModel):
    ticker: Ticker
    exchange: str | None
    source: Literal[
        "submissions_api", "bulk_submissions_zip", "company_tickers_exchange", "cover_page_xbrl"
    ]
    first_observed_at: AwareDatetime
    last_observed_at: AwareDatetime
    is_current: bool


class SicObservation(ContractModel):
    sic: SIC
    sic_description: str | None
    source: Literal["submissions_api", "bulk_submissions_zip", "filing_header"]
    first_observed_at: AwareDatetime
    last_observed_at: AwareDatetime
    is_current: bool


class EvidenceRef(ContractModel):
    kind: Literal[
        "sic",
        "keyword",
        "filing_excerpt",
        "submissions_snapshot",
        "reviewer_note",
        "shared_accession",
    ]
    artifact_id: UUID | None = None
    accession_number: Accession | None = None
    section_code: str | None = None
    note: str = Field(max_length=500)


class RuleTraceEntry(ContractModel):
    """One element of ``issuer_eligibility_decision.rule_trace``: ``{rule_id, inputs, outcome}``."""

    rule_id: str
    inputs: dict[str, JsonScalar] = Field(default_factory=dict)
    outcome: str


class EligibilityDecision(ContractModel):
    decision_id: UUID
    issuer_id: UUID
    classification: IndustryClassification
    business_category: BusinessCategory
    decision_basis: DecisionBasis
    rules_version: str
    rule_trace: list[RuleTraceEntry]
    reason_codes: list[str]
    evidence: list[EvidenceRef]
    rationale: str | None
    decided_by: str
    decided_at: AwareDatetime
    supersedes_decision_id: UUID | None

    @model_validator(mode="after")
    def _manual_needs_rationale_and_evidence(self) -> EligibilityDecision:
        if self.decision_basis is DecisionBasis.manual and (
            self.rationale is None
            or len(self.rationale) < MANUAL_RATIONALE_MIN_CHARS
            or not self.evidence
        ):
            raise ValueError(
                "a manual decision needs a rationale of at least 20 characters and at least one "
                "evidence item"
            )
        return self


class Issuer(ContractModel):
    issuer_id: UUID
    cik: CIK
    current_name: str
    aliases: list[NameAlias]
    tickers: list[TickerObservation]
    sic_history: list[SicObservation]
    entity_type: str | None
    current_sic: SIC | None
    current_sic_description: str | None
    filer_category: str | None
    fiscal_year_end_mmdd: str | None
    incorporation_code: str | None
    incorporation_jurisdiction: str | None
    incorporation_country: str | None
    business_address_country: str | None
    us_domiciled: bool | None
    domicile_rule_version: str | None
    sec_reporting_status: SecReportingStatus
    last_periodic_filing_date: date | None
    exchange_listing_status: ExchangeListingStatus
    classification: IndustryClassification
    business_category: BusinessCategory
    current_decision: EligibilityDecision | None
    discovery_presence: DiscoveryPresence
    first_seen_at: AwareDatetime
    last_seen_at: AwareDatetime


class IssuerRef(ContractModel):
    issuer_id: UUID
    cik: CIK
    name: str


class CatalogueEntry(ContractModel):
    """One row of ``v_catalogue`` plus computed flags (F §4.2)."""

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
    last_success_at: AwareDatetime | None
    last_attempt_status: Literal["succeeded", "failed"] | None
    is_stale: bool
    research_readiness: ResearchReadiness
    selectable: bool
    chat_enabled: bool
    calc_enabled: bool
    # F §4.2 has no default; the default keeps the shape the UI already constructs.
    failure_reasons: list[AvailabilityReason] = Field(default_factory=list)


# --- Catalogue operation models (F §2.1; not defined in F) -----------------------------------


class IssuerMention(ContractModel):
    """One issuer found in user text by deterministic alias matching (I §4.2).

    Offsets are characters in the text passed to ``CatalogueQuery.resolve_mentions``. Two
    mentions with the same span and different issuers are an ambiguous mention.
    """

    issuer: IssuerRef
    matched_text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)


class RegistrantMention(ContractModel):
    """A company named in user text that is an SEC registrant outside the CII catalogue (2026-12-02).

    Recognised from SEC's registrant list (``config/sec_registrants.v1.json``), never by a model. It is
    a name only: CII holds no filings or financial data for it.
    """

    cik: CIK
    name: str = Field(max_length=200)
    tickers: list[str] = Field(default_factory=list, max_length=12)
    matched_text: str = Field(max_length=200)
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)


class DiscoverySource(ContractModel):
    """Where a discovery run reads candidates from (``discovery_run.source_kind``)."""

    kind: DiscoverySourceKind


class DiscoveryRunSummary(ContractModel):
    """Row of ``discovery_run`` as returned by ``DiscoveryService.run_discovery``."""

    run_id: UUID
    source_kind: DiscoverySourceKind
    status: RunLifecycleStatus
    rules_version: str
    dry_run: bool
    started_at: AwareDatetime
    finished_at: AwareDatetime | None
    counts: dict[str, int | dict[str, int]]  # scanned, candidates, new, changed, missing, by_sic
    candidate_manifest_artifact_id: UUID | None


class IssuerSnapshot(ContractModel):
    """The issuer as stored after a refresh or a nomination.

    ``latest_submissions_artifact_id`` mirrors the ``issuer`` column of that name: the
    submissions snapshot the state was read from (None for a nomination not yet refreshed).
    """

    issuer: Issuer
    latest_submissions_artifact_id: UUID | None


class ManualDecisionCommand(ContractModel):
    """Input of ``EligibilityService.record_manual_decision`` (DDL ck_manual_rationale)."""

    issuer_id: UUID
    classification: IndustryClassification
    business_category: BusinessCategory
    rationale: str = Field(min_length=MANUAL_RATIONALE_MIN_CHARS)
    evidence: list[EvidenceRef] = Field(min_length=1)
    reviewer: str = Field(min_length=1)


class ReviewImportSummary(ContractModel):
    """Result of a review CSV import (eligibility or NT reviews); the import is one transaction."""

    rows_read: int = Field(ge=0)
    imported: int = Field(ge=0)
    skipped: int = Field(ge=0)
    errors: list[str] = Field(default_factory=list)


__all__ = [
    "MANUAL_RATIONALE_MIN_CHARS",
    "CatalogueEntry",
    "ConceptCoverage",
    "DiscoveryRunSummary",
    "DiscoverySource",
    "EligibilityDecision",
    "EvidenceRef",
    "Issuer",
    "IssuerMention",
    "IssuerRef",
    "IssuerSnapshot",
    "ManualDecisionCommand",
    "NameAlias",
    "RegistrantMention",
    "ResearchReadiness",
    "ReviewImportSummary",
    "RuleTraceEntry",
    "SicObservation",
    "TickerObservation",
]
