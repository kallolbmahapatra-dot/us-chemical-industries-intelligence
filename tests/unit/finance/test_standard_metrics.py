"""The issuer financials read helper (``StandardMetrics.financial_summary``)."""

from __future__ import annotations

from decimal import Decimal

from cii.contracts.enums import CalcStatus, PeriodBasis
from cii.finance.standard_metrics import (
    CALCULATED_METRICS,
    REPORTED_METRICS,
    SUMMARY_METRICS,
    StandardMetrics,
)
from tests.unit.finance.world import (
    ISSUER_A,
    LATEST_FY,
    LATEST_INSTANT,
    LATEST_Q,
    catalogue,
    standard_world,
)


def summary(world, period):  # type: ignore[no-untyped-def]
    return StandardMetrics(world.engine(), catalogue()).financial_summary(ISSUER_A, period)


def test_every_summary_metric_is_in_the_catalogue_and_reported_values_are_identities() -> None:
    for metric_id in SUMMARY_METRICS:
        catalogue().get(metric_id)
    for metric_id in REPORTED_METRICS:
        assert catalogue().get(metric_id).expression.op == "identity"
    assert not set(REPORTED_METRICS) & set(CALCULATED_METRICS)


def test_a_fiscal_year_summary_has_reported_values_and_fy_and_balance_sheet_metrics() -> None:
    results = summary(standard_world(), LATEST_FY)
    by_id = {result.metric_id: result for result in results}
    assert "revenue_growth_yoy_quarter" not in by_id  # quarterly metric, fiscal-year period
    assert {r.period_basis for r in results} == {PeriodBasis.FY, PeriodBasis.INSTANT}
    assert by_id["revenue_fy"].value == Decimal(1_000_000_000)
    assert by_id["cost_of_revenue_fy"].value == Decimal(600_000_000)
    assert by_id["gross_profit_fy"].value == Decimal(400_000_000)
    assert by_id["operating_income_fy"].value == Decimal(150_000_000)
    assert by_id["net_income_fy"].value == Decimal(90_000_000)
    assert by_id["operating_cash_flow_fy"].value == Decimal(180_000_000)
    assert by_id["total_assets"].value == Decimal(1_600_000_000)
    assert by_id["total_liabilities"].value == Decimal(800_000_000)
    assert by_id["total_debt_v1"].value == Decimal(450_000_000)  # not total liabilities
    assert by_id["gross_margin_fy"].trace.display_value == "40.0%"
    assert all(r.period_label == "FY2025" for r in results)
    assert all(r.status in (CalcStatus.ok, CalcStatus.ok_with_warnings) for r in results)


def test_missing_values_stay_in_the_summary_with_their_reason() -> None:
    world = standard_world()
    world.remove("InterestExpense")
    by_id = {r.metric_id: r for r in summary(world, LATEST_FY)}
    assert by_id["interest_coverage_oi_v1"].status is CalcStatus.not_computable
    assert by_id["interest_coverage_oi_v1"].value is None


def test_quarter_and_instant_summaries_run_only_metrics_of_a_fitting_basis() -> None:
    quarter = summary(standard_world(), LATEST_Q)
    assert {r.period_basis for r in quarter} == {PeriodBasis.Q, PeriodBasis.INSTANT}
    growth = next(r for r in quarter if r.metric_id == "revenue_growth_yoy_quarter")
    assert growth.value == Decimal("0.25") and growth.period_label == "Q3 FY2026"
    instant = summary(standard_world(), LATEST_INSTANT)
    assert {r.period_basis for r in instant} == {PeriodBasis.INSTANT}
    assert [r.metric_id for r in instant] == [
        "total_assets",
        "total_liabilities",
        "current_ratio",
        "working_capital",
        "total_debt_v1",
        "debt_to_equity_v1",
    ]
    assert all(r.period_label == "as of 2026-09-30" for r in instant)
