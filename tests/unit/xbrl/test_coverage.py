"""G §5.5 coverage and consistency for the latest fiscal year."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from cii.contracts.enums import ConsistencyStatus, PeriodBasis
from cii.contracts.facts import ConceptCoverage, FiscalPeriodRef
from cii.xbrl.concept_groups import load_concept_groups
from cii.xbrl.coverage import VARIANT_NOTE, consistency, coverage
from tests.fakes.xbrl import CompanyFactsBuilder, FactItem

CIK = "0000012345"
ACC = f"{CIK}-26-000010"
OLD = f"{CIK}-25-000005"
FYE = date(2025, 12, 31)
PERIOD = FiscalPeriodRef(basis=PeriodBasis.FY, period_end=FYE, accession_number=ACC)
GROUPS = load_concept_groups()
REQUIRED = ["revenue", "net_income", "total_assets", "stockholders_equity", "operating_cash_flow"]


def flow(
    tag: str,
    value: int = 100,
    *,
    unit: str = "USD",
    start: date = date(2025, 1, 1),
    end: date = FYE,
    accn: str = ACC,
) -> FactItem:
    return FactItem("us-gaap", tag, unit, end, Decimal(value), accn, date(2026, 2, 15), start=start)


def stock(tag: str, value: int = 100, *, unit: str = "USD", end: date = FYE) -> FactItem:
    return FactItem("us-gaap", tag, unit, end, Decimal(value), ACC, date(2026, 2, 15))


def complete() -> CompanyFactsBuilder:
    return CompanyFactsBuilder(CIK).add(
        flow("Revenues"),
        flow("NetIncomeLoss"),
        stock("Assets"),
        stock("StockholdersEquity"),
        flow("NetCashProvidedByUsedInOperatingActivities"),
    )


def by_group(doc: CompanyFactsBuilder) -> dict[str, ConceptCoverage]:
    return {c.group: c for c in coverage(doc.doc(), GROUPS, PERIOD)}


def test_required_groups_present_for_the_latest_fiscal_year() -> None:
    cov = by_group(complete())
    assert len(cov) == 21
    revenue = cov["revenue"]
    assert revenue.present and revenue.tag == "Revenues" and revenue.unit == "USD"
    assert revenue.accession_number == ACC and revenue.note is None
    assert cov["total_assets"].present and cov["total_assets"].period_start is None
    assert not cov["gross_profit"].present
    result = consistency(complete().doc(), GROUPS, PERIOD, REQUIRED)
    assert result.period_status is ConsistencyStatus.passed
    assert result.unit_status is ConsistencyStatus.passed


def test_end_within_ten_days_matches_a_52_53_week_year() -> None:
    doc = CompanyFactsBuilder(CIK).add(
        flow("Revenues", start=date(2024, 12, 29), end=date(2025, 12, 27))
    )
    assert by_group(doc)["revenue"].present
    late = CompanyFactsBuilder(CIK).add(
        flow("Revenues", start=date(2025, 1, 15), end=date(2026, 1, 15))
    )
    assert not by_group(late)["revenue"].present


def test_a_variant_counts_only_with_the_variant_note() -> None:
    doc = CompanyFactsBuilder(CIK).add(flow("ProfitLoss"))
    net = by_group(doc)["net_income"]
    assert net.present and net.tag == "ProfitLoss" and net.note == VARIANT_NOTE


def test_precedence_tag_wins_over_a_variant() -> None:
    doc = CompanyFactsBuilder(CIK).add(flow("ProfitLoss"), flow("NetIncomeLoss"))
    assert by_group(doc)["net_income"].tag == "NetIncomeLoss"


def test_prior_year_only_is_lagging_and_warns() -> None:
    doc = complete()
    doc.items = [i for i in doc.items if i.tag != "Revenues"]
    doc.add(flow("Revenues", start=date(2024, 1, 1), end=date(2024, 12, 31), accn=OLD))
    cov = by_group(doc)["revenue"]
    assert not cov.present and "2024-12-31" in (cov.note or "")
    result = consistency(doc.doc(), GROUPS, PERIOD, REQUIRED)
    assert result.period_status is ConsistencyStatus.warn
    assert result.details["revenue"] == "prior_fiscal_year_only"


def test_only_quarterly_durations_for_an_annual_concept_fail() -> None:
    doc = complete()
    doc.items = [i for i in doc.items if i.tag != "Revenues"]
    doc.add(flow("Revenues", start=date(2025, 10, 1), end=FYE))
    result = consistency(doc.doc(), GROUPS, PERIOD, REQUIRED)
    assert result.period_status is ConsistencyStatus.fail
    assert result.details["revenue"] == "non_annual_durations_only"


def test_a_required_group_only_in_another_currency_fails_unit_consistency() -> None:
    doc = complete()
    doc.items = [i for i in doc.items if i.tag != "Assets"]
    doc.add(stock("Assets", unit="EUR"))
    cov = by_group(doc)["total_assets"]
    assert not cov.present and "EUR" in (cov.note or "")
    result = consistency(doc.doc(), GROUPS, PERIOD, REQUIRED)
    assert result.unit_status is ConsistencyStatus.fail
    assert result.period_status is ConsistencyStatus.passed


def test_no_required_facts_is_not_tested() -> None:
    result = consistency(CompanyFactsBuilder(CIK).doc(), GROUPS, PERIOD, REQUIRED)
    assert result.period_status is ConsistencyStatus.not_tested
    assert result.unit_status is ConsistencyStatus.not_tested
    assert set(result.details.values()) == {"missing"}


def test_the_basis_accession_is_preferred_among_matching_facts() -> None:
    restated = f"{CIK}-26-000099"
    doc = CompanyFactsBuilder(CIK).add(
        FactItem(
            "us-gaap",
            "Revenues",
            "USD",
            FYE,
            Decimal(1),
            restated,
            date(2026, 8, 1),
            start=date(2025, 1, 1),
        ),
        flow("Revenues"),
    )
    assert by_group(doc)["revenue"].accession_number == ACC
