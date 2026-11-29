"""Shared builders for the catalogue unit tests: an in-memory composition with fixed time."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from cii.catalogue.availability import RuleBasedAvailabilityService
from cii.catalogue.business_calendar import BusinessCalendar
from cii.catalogue.discovery import RuleBasedDiscoveryService
from cii.catalogue.eligibility import RuleBasedEligibilityService
from cii.catalogue.models import IssuerRecord, LocationCode
from cii.catalogue.query import RepositoryCatalogueQuery
from cii.catalogue.readmodel import InMemoryCatalogueReadModel
from cii.catalogue.repo import InMemoryCatalogueRepository
from cii.catalogue.rules import (
    AvailabilityRules,
    EligibilityRules,
    load_availability_rules,
    load_eligibility_rules,
)
from cii.contracts.availability import AvailabilityResult, ExpectedCoverage
from cii.contracts.enums import (
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DownloadTestStatus,
    ExpectedCoverageStatus,
    PublishedTier,
)
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import FixedClock
from cii.xbrl.concept_groups import load_concept_groups
from cii.xbrl.repo import InMemoryFactRepository
from cii.xbrl.service import CompanyFactsService
from tests.fakes.catalogue import (
    FakeArtifactRegistry,
    FakeFilingRegistry,
    FakeIngestionPipeline,
    FakeSecClient,
)

# 2026-11-23 10:00 in New York (EST, UTC-5).
NOW = datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
TODAY_ET = date(2026, 11, 23)

US_CODES = (
    LocationCode("DE", "Delaware", "US", True, False),
    LocationCode("TX", "Texas", "US", True, False),
    LocationCode("NY", "New York", "US", True, False),
    LocationCode("PR", "Puerto Rico", "PR", False, True),
)

ELIGIBILITY_RULES: EligibilityRules = load_eligibility_rules()
AVAILABILITY_RULES: AvailabilityRules = load_availability_rules()
CALENDAR = BusinessCalendar.load()
GROUPS = load_concept_groups()


class SequentialIds:
    """Deterministic UUID factory for tests (no randomness)."""

    def __init__(self, start: int = 1) -> None:
        self._next = start

    def __call__(self) -> UUID:
        value = UUID(int=self._next)
        self._next += 1
        return value


def cik(n: int) -> str:
    return str(n).zfill(10)


@dataclass
class World:
    clock: FixedClock
    ids: SequentialIds
    repo: InMemoryCatalogueRepository
    sec: FakeSecClient
    filings: FakeFilingRegistry
    artifacts: FakeArtifactRegistry
    ingestion: FakeIngestionPipeline
    facts: CompanyFactsService
    eligibility: RuleBasedEligibilityService
    discovery: RuleBasedDiscoveryService
    availability: RuleBasedAvailabilityService
    query: RepositoryCatalogueQuery
    candidates: list[str] = field(default_factory=list)


def make_world(
    *,
    now: datetime = NOW,
    rules: EligibilityRules = ELIGIBILITY_RULES,
    candidates: list[str] | None = None,
    track_inactive_filings: bool = True,
) -> World:
    clock = FixedClock(now)
    ids = SequentialIds()
    repo = InMemoryCatalogueRepository(US_CODES)
    sec = FakeSecClient()
    filings = FakeFilingRegistry()
    artifacts = FakeArtifactRegistry()
    ingestion = FakeIngestionPipeline(filings)
    facts = CompanyFactsService(
        InMemoryFactRepository(), filings=filings, clock=clock, groups=GROUPS
    )
    eligibility = RuleBasedEligibilityService(
        repo, rules, clock=clock, filings=filings, id_factory=ids
    )
    candidate_list = candidates if candidates is not None else []
    discovery = RuleBasedDiscoveryService(
        repo=repo,
        sec=sec,
        filings=filings,
        artifacts=artifacts,
        eligibility=eligibility,
        eligibility_rules=rules,
        availability_rules=AVAILABILITY_RULES,
        clock=clock,
        candidate_ciks=lambda: candidate_list,
        id_factory=ids,
        track_inactive_filings=track_inactive_filings,
    )
    availability = RuleBasedAvailabilityService(
        repo=repo,
        rules=AVAILABILITY_RULES,
        filings=filings,
        sec=sec,
        facts=facts,
        artifacts=artifacts,
        ingestion=ingestion,
        calendar=CALENDAR,
        clock=clock,
        id_factory=ids,
    )
    query = RepositoryCatalogueQuery(
        read_model=InMemoryCatalogueReadModel(repo, filings=filings, facts=facts),
        repo=repo,
        filings=filings,
        clock=clock,
        stale_after_hours=AVAILABILITY_RULES.stale_after_hours,
    )
    return World(
        clock=clock,
        ids=ids,
        repo=repo,
        sec=sec,
        filings=filings,
        artifacts=artifacts,
        ingestion=ingestion,
        facts=facts,
        eligibility=eligibility,
        discovery=discovery,
        availability=availability,
        query=query,
        candidates=candidate_list,
    )


def issuer_record(
    cik_value: str, name: str = "Synthetic Chemical Co", **kwargs: object
) -> IssuerRecord:
    values: dict[str, object] = {
        "issuer_id": issuer_id_for(cik_value),
        "cik": cik_value,
        "current_name": name,
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "entity_type": "operating",
        "current_sic": "2821",
        "current_sic_description": "Plastics Materials",
    }
    values.update(kwargs)
    return IssuerRecord(**values)  # type: ignore[arg-type]


def availability_result(
    issuer_id: UUID,
    cik_value: str,
    *,
    run_id: UUID,
    check_time: datetime = NOW,
    run_status: str = "succeeded",
    tier: PublishedTier = PublishedTier.A,
) -> AvailabilityResult:
    end = check_time.date()
    return AvailabilityResult(
        run_id=run_id,
        issuer_id=issuer_id,
        cik=cik_value,
        rules_version=AVAILABILITY_RULES.version,
        check_time=check_time,
        window_start_date=date.fromordinal(end.toordinal() - 364),
        window_end_date=end,
        tenk_count=1,
        tenk_amendment_count=0,
        tenq_count=3,
        tenq_amendment_count=0,
        eightk_selected_count=2,
        tenk_filing_dates=[date(2026, 2, 20)],
        tenq_filing_dates=[date(2026, 5, 1), date(2026, 8, 1), date(2026, 11, 1)],
        eightk_filing_dates=[date(2026, 3, 1), date(2026, 6, 1)],
        latest_tracked=None,
        latest_periodic=None,
        expected_coverage=ExpectedCoverage(
            status=ExpectedCoverageStatus.current,
            deadline_class="large_accelerated",
            last_periodic=None,
            next_expected_form="10-K",
            next_expected_period_end=date(2026, 12, 31),
            statutory_due_date=date(2027, 3, 1),
            adjusted_due_date=date(2027, 3, 1),
            late_notice=None,
            regulatory_due_date=date(2027, 3, 1),
            operational_due_date=date(2027, 3, 11),
            grace_calendar_days=10,
            calendar_version="1.0.0",
            calendar_coverage="rules_only",
            explanation="synthetic",
        ),
        primary_download_status=DownloadTestStatus.ok,
        download_tests=[],
        companyfacts_status=CompanyFactsStatus.ok,
        core_concept_coverage=[],
        xbrl_coverage_ratio=Decimal("0.9524"),
        period_consistency_status=ConsistencyStatus.passed,
        unit_consistency_status=ConsistencyStatus.passed,
        data_tier=DataTier(tier.value)
        if run_status == "succeeded" and tier.value in "ABC"
        else (DataTier.C if run_status == "succeeded" else None),
        published_tier=tier,
        failure_reasons=[],
        run_status=run_status,  # type: ignore[arg-type]
        last_success_at=check_time if run_status == "succeeded" else None,
        is_stale=False,
    )
