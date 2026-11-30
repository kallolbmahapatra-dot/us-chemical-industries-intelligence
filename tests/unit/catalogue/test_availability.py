"""Availability (G §5): window, counts, expected coverage, late notices, download test, Company
Facts coverage, tiers, reasons, staleness and persistence."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from cii.catalogue.availability import (
    RuleBasedAvailabilityService,
    add_months,
    availability_window,
    deadline_class,
    fiscal_quarter_of,
    next_fiscal_year_end,
)
from cii.catalogue.models import NotImplementedInPhaseError, RelationshipRecord
from cii.contracts.availability import AvailabilityScope
from cii.contracts.enums import (
    AvailabilityReason as R,
)
from cii.contracts.enums import (
    BusinessCategory,
    CompanyFactsStatus,
    ConsistencyStatus,
    DataTier,
    DownloadTestStatus,
    ErrorCode,
    ExpectedCoverageStatus,
    IndustryClassification,
    LateNoticeOutcome,
    PublishedTier,
    RelationshipStatus,
    RelationshipType,
)
from cii.contracts.errors import FactsError, ParseError, SecError, ToolInputError
from cii.contracts.facts import FactLoadSummary, FactQuery
from cii.contracts.ids import filing_id_for
from cii.contracts.issuer import EvidenceRef, ManualDecisionCommand
from cii.xbrl.concept_groups import default_projection
from cii.xbrl.service import CompanyFactsService
from tests.fakes.catalogue import FilingSpec, accession_for, sec_unavailable, submissions_doc
from tests.fakes.xbrl import CompanyFactsBuilder, FactItem
from tests.unit.catalogue.support import (
    AVAILABILITY_RULES,
    CALENDAR,
    GROUPS,
    NOW,
    World,
    cik,
    issuer_record,
    make_world,
)

RULES = AVAILABILITY_RULES
FY_END = date(2025, 12, 31)


def history() -> list[FilingSpec]:
    return [
        FilingSpec("10-K", date(2026, 2, 20), FY_END),
        FilingSpec("10-Q", date(2026, 5, 1), date(2026, 3, 31)),
        FilingSpec("10-Q", date(2026, 8, 1), date(2026, 6, 30)),
        FilingSpec("10-Q", date(2026, 11, 1), date(2026, 9, 30)),
        FilingSpec("8-K", date(2026, 3, 3), None, ("2.02", "9.01")),
        FilingSpec("8-K", date(2026, 3, 4), None, ("5.07",)),
        FilingSpec("8-K/A", date(2026, 3, 5), None, ("1.01",)),
        FilingSpec("10-K/A", date(2026, 4, 1), FY_END),
        FilingSpec("10-Q", date(2025, 11, 23), date(2025, 9, 30)),  # one day before the window
    ]


def full_facts(c: str, accession: str) -> CompanyFactsBuilder:
    def flow(tag: str) -> FactItem:
        return FactItem(
            "us-gaap",
            tag,
            "USD",
            FY_END,
            Decimal(100),
            accession,
            date(2026, 2, 20),
            start=date(2025, 1, 1),
        )

    def stock(tag: str) -> FactItem:
        return FactItem("us-gaap", tag, "USD", FY_END, Decimal(100), accession, date(2026, 2, 20))

    return CompanyFactsBuilder(c).add(
        flow("Revenues"),
        flow("NetIncomeLoss"),
        flow("NetCashProvidedByUsedInOperatingActivities"),
        stock("Assets"),
        stock("StockholdersEquity"),
        flow("GrossProfit"),
    )


def ready_issuer(
    world: World,
    n: int = 1,
    *,
    filings: list[FilingSpec] | None = None,
    facts: bool = True,
    **submissions: object,
) -> UUID:
    c = cik(n)
    world.sec.submissions[c] = submissions_doc(c, filings=filings or history(), **submissions)  # type: ignore[arg-type]
    if facts:
        world.sec.companyfacts[c] = full_facts(c, accession_for(c, 1)).doc()
    return world.discovery.refresh_issuer(c).issuer.issuer_id


# --- pure date helpers --------------------------------------------------------------------------


def test_window_is_365_dates_in_new_york_time() -> None:
    assert availability_window(NOW, RULES) == (date(2025, 11, 24), date(2026, 11, 23))
    late_evening_et = datetime(2026, 11, 24, 3, 0, tzinfo=UTC)  # 22:00 ET on 2026-11-23
    assert availability_window(late_evening_et, RULES)[1] == date(2026, 11, 23)
    leap = datetime(2028, 2, 29, 17, 0, tzinfo=UTC)
    start, end = availability_window(leap, RULES)
    assert (start, end) == (date(2027, 3, 2), date(2028, 2, 29))
    assert (end - start).days == 364
    with pytest.raises(ValueError):
        availability_window(datetime(2026, 11, 23, 12, 0), RULES)


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("Large accelerated filer", "large_accelerated"),
        ("Accelerated filer", "accelerated"),
        ("Non-accelerated filer", "other"),
        ("Smaller reporting company", "other"),
        ("Non-accelerated filer | Smaller reporting company", "other"),
        ("", "unknown"),
        (None, "unknown"),
    ],
)
def test_deadline_class_mapping(category: str | None, expected: str) -> None:
    assert deadline_class(category, RULES) == expected


def test_month_arithmetic_and_fiscal_quarters() -> None:
    assert add_months(date(2024, 1, 31), 3) == date(2024, 4, 30)
    assert add_months(date(2024, 2, 29), 3) == date(2024, 5, 31)  # month end stays month end
    assert add_months(date(2024, 9, 28), 3) == date(2024, 12, 28)
    assert add_months(date(2025, 11, 30), 3) == date(2026, 2, 28)
    assert fiscal_quarter_of(date(2026, 3, 31), "1231", 10) == 1
    assert fiscal_quarter_of(date(2026, 9, 30), "1231", 10) == 3
    assert fiscal_quarter_of(date(2026, 3, 28), "0627", 10) == 3  # 52/53-week June year
    assert next_fiscal_year_end(date(2026, 9, 30), "1231") == date(2026, 12, 31)
    assert next_fiscal_year_end(date(2026, 3, 28), "0627") == date(2026, 6, 27)


# --- counts and tier A --------------------------------------------------------------------------


def test_tier_a_issuer_with_counts_and_coverage() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    result = world.availability.evaluate(issuer_id)
    assert (result.window_start_date, result.window_end_date) == (
        date(2025, 11, 24),
        date(2026, 11, 23),
    )
    assert (result.tenk_count, result.tenk_amendment_count) == (1, 1)
    assert (result.tenq_count, result.tenq_amendment_count) == (3, 0)
    assert result.eightk_selected_count == 2  # 2.02 and 8-K/A 1.01; 5.07 is not selected
    assert result.tenq_filing_dates == [date(2026, 5, 1), date(2026, 8, 1), date(2026, 11, 1)]
    assert result.latest_tracked is not None and result.latest_tracked.form == "10-Q"
    assert result.latest_periodic is not None and result.latest_periodic.filing_date == date(
        2026, 11, 1
    )
    cov = result.expected_coverage
    assert cov.status is ExpectedCoverageStatus.current
    assert (cov.next_expected_form, cov.next_expected_period_end) == ("10-K", date(2026, 12, 31))
    assert cov.statutory_due_date == date(2027, 3, 1) and cov.adjusted_due_date == date(2027, 3, 1)
    assert cov.operational_due_date == date(2027, 3, 11) and cov.late_notice is None
    assert cov.deadline_class == "large_accelerated" and cov.calendar_coverage == "rules_only"
    assert (
        result.primary_download_status is DownloadTestStatus.ok and len(result.download_tests) == 2
    )
    assert result.companyfacts_status is CompanyFactsStatus.ok
    assert result.xbrl_coverage_ratio == Decimal("0.2857")  # 6 of 21 groups
    assert result.period_consistency_status is ConsistencyStatus.passed
    assert result.unit_consistency_status is ConsistencyStatus.passed
    assert (result.data_tier, result.published_tier) == (DataTier.A, PublishedTier.A)
    assert result.failure_reasons == [] and result.run_status == "succeeded"
    assert result.last_success_at == NOW and not result.is_stale
    stored = world.repo.latest_availability(issuer_id)
    assert stored is not None and stored.result == result
    assert (
        stored.submissions_artifact_id is not None and stored.companyfacts_artifact_id is not None
    )


def test_window_bounds_are_inclusive() -> None:
    world = make_world()
    issuer_id = ready_issuer(
        world,
        filings=[
            FilingSpec("10-K", date(2025, 11, 24), date(2025, 9, 30)),
            FilingSpec("10-Q", date(2025, 11, 23), date(2025, 6, 30)),
            FilingSpec("10-Q", date(2026, 11, 23), date(2026, 9, 30)),
        ],
    )
    result = world.availability.evaluate(issuer_id, download_test=False)
    assert result.tenk_filing_dates == [date(2025, 11, 24)]
    assert result.tenq_filing_dates == [date(2026, 11, 23)]


# --- tiers B, C and published REVIEW_REQUIRED -------------------------------------------------


def test_tier_b_when_company_facts_are_missing() -> None:
    world = make_world()
    issuer_id = ready_issuer(world, facts=False)
    result = world.availability.evaluate(issuer_id)
    assert result.companyfacts_status is CompanyFactsStatus.not_found
    assert (result.data_tier, result.published_tier) == (DataTier.B, PublishedTier.B)
    assert result.failure_reasons == [R.COMPANYFACTS_NOT_FOUND]


def test_company_facts_error_and_missing_core_concepts() -> None:
    world = make_world()
    issuer_id = ready_issuer(world, facts=False)
    world.sec.companyfacts[cik(1)] = sec_unavailable()
    assert world.availability.evaluate(issuer_id).failure_reasons == [R.COMPANYFACTS_ERROR]
    world.sec.companyfacts[cik(1)] = (
        CompanyFactsBuilder(cik(1))
        .add(
            FactItem(
                "us-gaap",
                "Revenues",
                "USD",
                FY_END,
                Decimal(1),
                accession_for(cik(1), 1),
                date(2026, 2, 20),
                start=date(2025, 1, 1),
            )
        )
        .doc()
    )
    result = world.availability.evaluate(issuer_id)
    assert R.CORE_CONCEPT_MISSING in result.failure_reasons and result.data_tier is DataTier.B
    missing = {c.group for c in result.core_concept_coverage if not c.present}
    assert {"net_income", "total_assets"} <= missing


def test_period_and_unit_inconsistency_reasons() -> None:
    world = make_world()
    issuer_id = ready_issuer(world, facts=False)
    c = cik(1)
    builder = full_facts(c, accession_for(c, 1))
    builder.items = [i for i in builder.items if i.tag not in ("Revenues", "Assets")]
    builder.add(
        FactItem(
            "us-gaap",
            "Revenues",
            "USD",
            date(2024, 12, 31),
            Decimal(1),
            f"{c}-25-000099",
            date(2025, 2, 20),
            start=date(2024, 1, 1),
        ),
        FactItem(
            "us-gaap", "Assets", "EUR", FY_END, Decimal(1), accession_for(c, 1), date(2026, 2, 20)
        ),
    )
    world.sec.companyfacts[c] = builder.doc()
    result = world.availability.evaluate(issuer_id)
    assert result.period_consistency_status is ConsistencyStatus.warn
    assert result.unit_consistency_status is ConsistencyStatus.fail
    assert result.failure_reasons == [
        R.CORE_CONCEPT_MISSING,
        R.PERIOD_INCONSISTENT,
        R.UNIT_INCONSISTENT,
    ]


@pytest.mark.parametrize(
    ("outcome", "reason", "status"),
    [
        (DownloadTestStatus.failed, R.PRIMARY_DOWNLOAD_FAILED, DownloadTestStatus.failed),
        (DownloadTestStatus.partial, R.PARSE_SMOKE_FAILED, DownloadTestStatus.failed),
    ],
)
def test_failed_downloads_give_tier_c(
    outcome: DownloadTestStatus, reason: R, status: DownloadTestStatus
) -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    for filing in world.filings.filings.values():
        world.ingestion.outcomes[filing.filing_id] = outcome
    result = world.availability.evaluate(issuer_id)
    assert result.primary_download_status is status
    assert result.data_tier is DataTier.C and reason in result.failure_reasons


def test_one_successful_download_is_partial_and_tier_b() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    tenq = filing_id_for(accession_for(cik(1), 4))
    world.ingestion.outcomes[tenq] = ParseError(
        ErrorCode.PARSE_SECTION_LOW_CONFIDENCE, retryable=False, user_message="Low confidence."
    )
    result = world.availability.evaluate(issuer_id)
    assert result.primary_download_status is DownloadTestStatus.partial
    assert R.PARSE_SMOKE_FAILED in result.failure_reasons
    assert result.data_tier is DataTier.B


def test_download_test_disabled_records_not_tested() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    result = world.availability.evaluate(issuer_id, download_test=False)
    assert result.primary_download_status is DownloadTestStatus.not_tested
    assert world.ingestion.calls == [] and result.data_tier is DataTier.C


def test_inactive_and_deregistered_issuers_are_tier_c() -> None:
    old = [
        FilingSpec("10-K", date(2024, 3, 1), date(2023, 12, 31)),
        FilingSpec("10-Q", date(2024, 5, 1), date(2024, 3, 31)),
    ]
    world = make_world()
    inactive = ready_issuer(world, 1, filings=old)
    result = world.availability.evaluate(inactive)
    assert result.data_tier is DataTier.C
    assert R.REPORTING_INACTIVE in result.failure_reasons
    assert R.NO_PERIODIC_IN_WINDOW in result.failure_reasons
    assert R.QUARTERLY_OVERDUE in result.failure_reasons
    dereg = ready_issuer(world, 2, filings=[*history(), FilingSpec("15-12B", date(2026, 11, 10))])
    assert R.DEREGISTERED in world.availability.evaluate(dereg).failure_reasons


def test_review_required_classification_publishes_review_required() -> None:
    world = make_world()
    issuer_id = ready_issuer(world, sic="2800", sic_description="Chemicals & Allied Products")
    result = world.availability.evaluate(issuer_id)
    assert result.data_tier is DataTier.A and result.published_tier is PublishedTier.REVIEW_REQUIRED
    assert result.failure_reasons == [R.CLASSIFICATION_REVIEW]


def test_classification_affects_availability_only_through_review_required() -> None:
    """Core, adjacent and excluded issuers get the same availability result; business category and
    domicile are not inputs at all. Only ``review_required`` changes it, and only in the published
    tier and the ``CLASSIFICATION_REVIEW`` reason. The incremental worker relies on exactly this when
    it decides whether a stored availability run still stands (``JobHandlers._publishable``)."""
    world = make_world()
    issuer_id = ready_issuer(world)

    def evaluate(classification: IndustryClassification, category: str, us: bool | None) -> dict[str, Any]:
        # the classification belongs to the decisions (save_issuer never overwrites it)
        world.eligibility.record_manual_decision(
            ManualDecisionCommand(
                issuer_id=issuer_id,
                classification=classification,
                business_category=BusinessCategory(category),
                rationale="A reviewed classification for the availability comparison.",
                evidence=[EvidenceRef(kind="reviewer_note", note="synthetic")],
                reviewer="test",
            )
        )
        issuer = world.repo.get_issuer(issuer_id)
        assert issuer is not None and issuer.classification is classification
        world.repo.save_issuer(replace(issuer, us_domiciled=us))
        saved = world.repo.get_issuer(issuer_id)
        assert saved is not None and saved.us_domiciled is us
        return world.availability.evaluate(issuer_id).model_dump(exclude={"run_id"})

    C = IndustryClassification
    core = evaluate(C.core, "plastics_resins_elastomers", True)
    assert (core["data_tier"], core["published_tier"]) == (DataTier.A, PublishedTier.A)
    assert core["failure_reasons"] == []
    assert evaluate(C.adjacent, "paints_coatings", False) == core  # core <-> adjacent: no difference
    assert evaluate(C.excluded, "diversified_limited_chemical", None) == core

    review = evaluate(C.review_required, "unknown", True)
    assert review["published_tier"] is PublishedTier.REVIEW_REQUIRED
    assert review["failure_reasons"] == [R.CLASSIFICATION_REVIEW]
    differing = {key for key in core if core[key] != review[key]}
    assert differing == {"published_tier", "failure_reasons"}  # the data tier and every check agree


def test_identity_review_from_a_delisting_or_a_proposed_relationship() -> None:
    world = make_world()
    delisted = ready_issuer(
        world,
        1,
        filings=[*history(), FilingSpec("25-NSE", date(2026, 11, 5))],
        tickers=(),
        exchanges=(),
    )
    result = world.availability.evaluate(delisted)
    assert result.published_tier is PublishedTier.REVIEW_REQUIRED
    assert R.IDENTITY_REVIEW in result.failure_reasons
    merged = ready_issuer(world, 2)
    world.repo.save_relationship(
        RelationshipRecord(
            relationship_id=UUID(int=9),
            subject_issuer_id=merged,
            object_issuer_id=delisted,
            relationship_type=RelationshipType.merged_into,
            status=RelationshipStatus.proposed,
            basis="detected",
            recorded_by="system",
            recorded_at=NOW,
        )
    )
    assert world.availability.evaluate(merged).published_tier is PublishedTier.REVIEW_REQUIRED


def test_a_25_nse_for_another_security_class_of_a_still_listed_issuer_needs_no_review() -> None:
    # Exchanges file 25-NSE when notes are redeemed; the common stock stays listed.
    world = make_world()
    listed = ready_issuer(world, 3, filings=[*history(), FilingSpec("25-NSE", date(2026, 11, 5))])
    result = world.availability.evaluate(listed)
    assert R.IDENTITY_REVIEW not in result.failure_reasons
    assert result.published_tier is PublishedTier.A


# --- expected coverage --------------------------------------------------------------------------


def test_quarterly_report_overdue_after_the_operational_grace() -> None:
    filings = [f for f in history() if f.report_date != date(2026, 9, 30)]
    world = make_world()
    issuer_id = ready_issuer(world, filings=filings)
    cov = world.availability.evaluate(issuer_id).expected_coverage
    assert (cov.next_expected_form, cov.next_expected_period_end) == ("10-Q", date(2026, 9, 30))
    assert cov.statutory_due_date == date(2026, 11, 9) and cov.operational_due_date == date(
        2026, 11, 19
    )
    assert cov.status is ExpectedCoverageStatus.overdue
    on_grace_day = make_world(now=datetime(2026, 11, 19, 15, 0, tzinfo=UTC))
    grace_id = ready_issuer(on_grace_day, filings=filings)
    assert on_grace_day.availability.evaluate(grace_id).expected_coverage.status is (
        ExpectedCoverageStatus.current
    )


def test_annual_report_overdue() -> None:
    filings = [
        FilingSpec("10-Q", date(2025, 11, 5), date(2025, 9, 30)),
        FilingSpec("10-Q", date(2025, 8, 5), date(2025, 6, 30)),
    ]
    world = make_world(now=datetime(2026, 4, 1, 15, 0, tzinfo=UTC))
    issuer_id = ready_issuer(world, filings=filings, facts=False)
    result = world.availability.evaluate(issuer_id)
    cov = result.expected_coverage
    assert (cov.next_expected_form, cov.adjusted_due_date) == ("10-K", date(2026, 3, 2))
    assert (
        cov.status is ExpectedCoverageStatus.overdue and R.ANNUAL_OVERDUE in result.failure_reasons
    )


def test_single_periodic_report_is_insufficient_history() -> None:
    world = make_world()
    issuer_id = ready_issuer(
        world, filings=[FilingSpec("10-Q", date(2026, 11, 1), date(2026, 9, 30))]
    )
    cov = world.availability.evaluate(issuer_id).expected_coverage
    assert cov.status is ExpectedCoverageStatus.insufficient_history


def test_unsupported_form_family_and_not_periodic_filer() -> None:
    world = make_world()
    foreign = ready_issuer(
        world, 1, filings=[FilingSpec("20-F", date(2026, 4, 1), FY_END)], facts=False
    )
    result = world.availability.evaluate(foreign)
    assert result.expected_coverage.status is ExpectedCoverageStatus.unsupported_form_family
    assert R.UNSUPPORTED_FORM_FAMILY in result.failure_reasons and result.data_tier is DataTier.C
    none = ready_issuer(
        world, 2, filings=[FilingSpec("8-K", date(2026, 4, 1), None, ("8.01",))], facts=False
    )
    assert world.availability.evaluate(none).expected_coverage.status is (
        ExpectedCoverageStatus.not_periodic_filer
    )


# --- Rule 12b-25 notices are never treated as an extension ------------------------------------

NO_Q3 = [f for f in history() if f.report_date != date(2026, 9, 30)]


def test_a_timely_notice_is_not_an_extension_without_assessed_representations() -> None:
    world = make_world()
    issuer_id = ready_issuer(
        world, filings=[*NO_Q3, FilingSpec("NT 10-Q", date(2026, 11, 10), date(2026, 9, 30))]
    )
    result = world.availability.evaluate(issuer_id)
    cov = result.expected_coverage
    notice = cov.late_notice
    assert notice is not None
    assert notice.outcome is LateNoticeOutcome.evidence_undetermined
    assert notice.extension_applied is False and notice.timely is True
    assert "representation_not_assessed" in notice.evidence_gaps
    assert cov.regulatory_due_date == cov.adjusted_due_date == date(2026, 11, 9)
    assert notice.extended_due_date == date(2026, 11, 16)
    assert cov.status is ExpectedCoverageStatus.overdue
    assert R.NT_EXTENSION_NOT_APPLIED in result.failure_reasons
    assert R.NT_FILED_PENDING not in result.failure_reasons


def test_late_unknown_period_and_irrelevant_notices() -> None:
    world = make_world()
    late = ready_issuer(
        world, 1, filings=[*NO_Q3, FilingSpec("NT 10-Q", date(2026, 11, 11), date(2026, 9, 30))]
    )
    assert world.availability.evaluate(late).expected_coverage.late_notice.outcome is (  # type: ignore[union-attr]
        LateNoticeOutcome.notice_late
    )
    unknown = ready_issuer(
        world, 2, filings=[*NO_Q3, FilingSpec("NT 10-Q", date(2026, 11, 10), None)]
    )
    notice = world.availability.evaluate(unknown).expected_coverage.late_notice
    assert notice is not None and notice.outcome is LateNoticeOutcome.period_unknown
    other = ready_issuer(
        world, 3, filings=[*NO_Q3, FilingSpec("NT 10-K", date(2026, 11, 10), date(2025, 12, 31))]
    )
    assert world.availability.evaluate(other).expected_coverage.late_notice is None


def test_a_report_filed_on_time_makes_the_notice_irrelevant() -> None:
    world = make_world()
    filings = [*history(), FilingSpec("NT 10-Q", date(2026, 11, 2), date(2026, 9, 30))]
    issuer_id = ready_issuer(world, filings=filings)
    notice = world.availability.evaluate(issuer_id).expected_coverage.late_notice
    # the next expected report is the FY2026 10-K: the old NT 10-Q is not for it
    assert notice is None


def test_late_notice_machinery_is_not_implemented_in_this_phase(tmp_path) -> None:  # type: ignore[no-untyped-def]
    world = make_world()
    for call in (
        lambda: world.availability.assess_late_notice(UUID(int=1)),
        lambda: world.availability.export_nt_review_queue(tmp_path / "nt.csv"),
        lambda: world.availability.import_nt_reviews(tmp_path / "nt.csv", "alice"),
    ):
        with pytest.raises(NotImplementedInPhaseError) as caught:
            call()
        assert caught.value.retryable is False


# --- persistence, staleness, batches ------------------------------------------------------------


def test_latest_recomputes_staleness_after_48_hours() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    assert world.availability.latest(issuer_id) is None
    world.availability.evaluate(issuer_id)
    assert world.availability.latest(issuer_id) is not None
    world.clock.advance(timedelta(hours=48))
    latest = world.availability.latest(issuer_id)
    assert latest is not None and not latest.is_stale
    world.clock.advance(timedelta(minutes=1))
    latest = world.availability.latest(issuer_id)
    assert latest is not None and latest.is_stale and latest.last_success_at == NOW
    assert world.availability.latest(UUID(int=12345)) is None


def test_an_issuer_without_a_submissions_snapshot_is_a_failed_run() -> None:
    world = make_world()
    rec = issuer_record(cik(77), classification=IndustryClassification.core)
    world.repo.save_issuer(rec)
    result = world.availability.evaluate(rec.issuer_id)
    assert result.run_status == "failed" and result.data_tier is None
    assert result.published_tier is PublishedTier.C
    assert R.SUBMISSIONS_FETCH_FAILED in result.failure_reasons
    assert result.is_stale and result.last_success_at is None


def test_evaluate_rejects_unknown_issuers_and_naive_check_times() -> None:
    world = make_world()
    with pytest.raises(ToolInputError):
        world.availability.evaluate(UUID(int=5))
    issuer_id = ready_issuer(world)
    with pytest.raises(ToolInputError):
        world.availability.evaluate(issuer_id, check_time=datetime(2026, 11, 23, 12, 0))


def test_refresh_batch_covers_research_eligible_issuers() -> None:
    world = make_world()
    a = ready_issuer(world, 1)
    b = ready_issuer(world, 2, facts=False)
    ready_issuer(world, 3, sic="2800")  # review_required: not research-eligible
    summary = world.availability.refresh_batch(AvailabilityScope())
    assert summary.issuers_total == 2 and summary.succeeded == 2 and summary.failed == 0
    assert summary.by_published_tier == {PublishedTier.A: 1, PublishedTier.B: 1}
    for issuer_id in (a, b):
        stored = world.repo.latest_availability(issuer_id)
        assert stored is not None and stored.batch_id == summary.batch_id
    explicit = world.availability.refresh_batch(AvailabilityScope(issuer_ids=[a, UUID(int=404)]))
    assert (explicit.issuers_total, explicit.succeeded, explicit.failed) == (2, 1, 1)


def test_sec_errors_are_not_raised_by_evaluate() -> None:
    world = make_world()
    issuer_id = ready_issuer(world, facts=False)
    world.sec.companyfacts[cik(1)] = SecError(
        ErrorCode.SEC_TIMEOUT, retryable=True, user_message="x"
    )
    assert world.availability.evaluate(issuer_id).companyfacts_status is CompanyFactsStatus.error


# --- Company Facts projection (open issue E-12: the refresh covers companyfacts_refresh) -------


class _FailingLoads:
    """``FactService`` whose ``load_companyfacts`` fails; everything else is the real service."""

    def __init__(self, inner: CompanyFactsService) -> None:
        self._inner = inner

    def load_companyfacts(self, *_args: object, **_kwargs: object) -> FactLoadSummary:
        raise FactsError(
            ErrorCode.FACTS_NOT_AVAILABLE, retryable=True, user_message="Synthetic load failure."
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _loading(world: World, facts: Any = None) -> RuleBasedAvailabilityService:
    """The service as the composition root builds it: with the H §10.3 projection."""
    return RuleBasedAvailabilityService(
        repo=world.repo,
        rules=RULES,
        filings=world.filings,
        sec=world.sec,
        facts=facts if facts is not None else world.facts,
        artifacts=world.artifacts,
        ingestion=world.ingestion,
        calendar=CALENDAR,
        clock=world.clock,
        id_factory=world.ids,
        fact_projection=default_projection(GROUPS),
    )


def test_evaluation_loads_the_registered_company_facts_snapshot() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    assert world.facts.query(FactQuery(issuer_id=issuer_id)) == []
    result = _loading(world).evaluate(issuer_id)
    loaded = world.facts.query(FactQuery(issuer_id=issuer_id))
    stored = world.repo.latest_availability(issuer_id)
    assert stored is not None and stored.companyfacts_artifact_id is not None
    assert {fact.tag for fact in loaded} == {
        "Revenues",
        "NetIncomeLoss",
        "NetCashProvidedByUsedInOperatingActivities",
        "Assets",
        "StockholdersEquity",
        "GrossProfit",
    }
    assert {fact.source_artifact_id for fact in loaded} == {stored.companyfacts_artifact_id}
    assert (result.data_tier, result.failure_reasons) == (DataTier.A, [])
    assert world.query.get_entry(issuer_id).calc_enabled  # metrics need loaded facts


def test_nothing_is_loaded_without_a_projection_or_a_registered_snapshot() -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    world.availability.evaluate(issuer_id)  # built without a projection
    assert world.facts.query(FactQuery(issuer_id=issuer_id)) == []
    world.artifacts.fail = True  # load_companyfacts refuses an unregistered snapshot
    result = _loading(world).evaluate(issuer_id)
    assert result.companyfacts_status is CompanyFactsStatus.ok
    assert world.facts.query(FactQuery(issuer_id=issuer_id)) == []


def test_a_failed_load_is_logged_and_changes_neither_the_result_nor_the_tier(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = make_world()
    issuer_id = ready_issuer(world)
    expected = world.availability.evaluate(issuer_id)
    with caplog.at_level("WARNING", logger="cii.catalogue.availability"):
        result = _loading(world, _FailingLoads(world.facts)).evaluate(issuer_id)
    assert result.model_dump(exclude={"run_id"}) == expected.model_dump(exclude={"run_id"})
    assert "company facts not loaded code=FACTS_NOT_AVAILABLE" in caplog.text
    assert world.facts.query(FactQuery(issuer_id=issuer_id)) == []
