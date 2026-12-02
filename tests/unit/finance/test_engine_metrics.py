"""Every v1 metric on the hand-computed reference issuer (N FIN-G-01; H §11.2).

The expected values are computed by hand from the facts in ``world.add_standard_issuer``:

FY2025 (10-K basis): revenue 1,000m (FY2024 800m), cost 600m, gross profit 400m, operating
income 150m (FY2024 100m), net income 90m, operating cash flow 180m, capex 70m, D&A 50m,
interest 30m, assets 1,600m (FY2024 1,400m), current assets 500m, current liabilities 250m,
equity 800m, LongTermDebt 400m, ShortTermBorrowings 50m.
Latest 10-Q (Q3 FY2026, 2026-09-30): quarter revenue 300m (Q3 FY2025 240m), current assets 520m,
current liabilities 400m, equity 860m, LongTermDebtNoncurrent 380m + LongTermDebtCurrent 20m,
CommercialPaper 30m (no ShortTermBorrowings).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from cii.contracts.enums import CalcStatus, PeriodBasis, WarningCode
from cii.contracts.facts import PeriodSpec
from tests.unit.finance.world import (
    A_10K_2025,
    A_10Q_2026Q3,
    LATEST_FY,
    LATEST_INSTANT,
    LATEST_Q,
    standard_world,
)

# metric id, period, expected value, expected display, expected unit, expected period label
CASES: list[tuple[str, PeriodSpec, Decimal, str, str, str]] = [
    # (1,000 / 800) - 1
    ("revenue_growth_yoy_fy", LATEST_FY, Decimal("0.25"), "25.0%", "ratio", "FY2025"),
    # (1,000 - 600) / 1,000
    ("gross_margin_fy", LATEST_FY, Decimal("0.4"), "40.0%", "ratio", "FY2025"),
    # 150 / 1,000
    ("operating_margin_fy", LATEST_FY, Decimal("0.15"), "15.0%", "ratio", "FY2025"),
    # 520 / 400 at the latest balance sheet (10-Q)
    ("current_ratio", LATEST_INSTANT, Decimal("1.3"), "1.30×", "ratio", "as of 2026-09-30"),
    # 500 / 250 at the FY2025 year end (INSTANT metric, fiscal-year spec)
    ("current_ratio", LATEST_FY, Decimal(2), "2.00×", "ratio", "FY2025"),
    # (380 + 20) + 30 (CommercialPaper because ShortTermBorrowings is absent)
    (
        "total_debt_v1",
        LATEST_INSTANT,
        Decimal(430000000),
        "USD 430.0 million",
        "USD",
        "as of 2026-09-30",
    ),
    # 400 + 50
    ("total_debt_v1", LATEST_FY, Decimal(450000000), "USD 450.0 million", "USD", "FY2025"),
    # 430 / 860
    ("debt_to_equity_v1", LATEST_INSTANT, Decimal("0.5"), "0.50×", "ratio", "as of 2026-09-30"),
    # 450 / 800 = 0.5625 -> 0.56 (half-up at the third decimal 2)
    ("debt_to_equity_v1", LATEST_FY, Decimal("0.5625"), "0.56×", "ratio", "FY2025"),
    # 180 / 1,000
    ("operating_cash_flow_margin_fy", LATEST_FY, Decimal("0.18"), "18.0%", "ratio", "FY2025"),
    # 150 + 50
    ("ebitda_oi_plus_da_v1", LATEST_FY, Decimal(200000000), "USD 200.0 million", "USD", "FY2025"),
    # (300 / 240) - 1
    ("revenue_growth_yoy_quarter", LATEST_Q, Decimal("0.25"), "25.0%", "ratio", "Q3 FY2026"),
    # 180 - 70
    ("free_cash_flow_v1", LATEST_FY, Decimal(110000000), "USD 110.0 million", "USD", "FY2025"),
    # 90 / ((1,600 + 1,400) / 2)
    ("return_on_assets_avg_fy", LATEST_FY, Decimal("0.06"), "6.0%", "ratio", "FY2025"),
    # 90 / 1,000
    ("net_profit_margin_fy", LATEST_FY, Decimal("0.09"), "9.0%", "ratio", "FY2025"),
    # 520 - 400
    (
        "working_capital",
        LATEST_INSTANT,
        Decimal(120000000),
        "USD 120.0 million",
        "USD",
        "as of 2026-09-30",
    ),
    # 150 / 30
    ("interest_coverage_oi_v1", LATEST_FY, Decimal(5), "5.0×", "ratio", "FY2025"),
    # (150 / 100) - 1
    ("operating_income_growth_yoy_fy", LATEST_FY, Decimal("0.5"), "50.0%", "ratio", "FY2025"),
    # 180 / 90
    ("cash_conversion_fy", LATEST_FY, Decimal(2), "2.00×", "ratio", "FY2025"),
    # reported, no arithmetic
    ("capex_fy", LATEST_FY, Decimal(70000000), "USD 70.0 million", "USD", "FY2025"),
]


@pytest.mark.parametrize(
    ("metric_id", "period", "expected", "display", "unit", "label"),
    CASES,
    ids=[f"{case[0]}-{case[1].kind}" for case in CASES],
)
def test_every_v1_metric_matches_the_hand_computed_value(
    metric_id: str, period: PeriodSpec, expected: Decimal, display: str, unit: str, label: str
) -> None:
    result = standard_world().calc(metric_id, period)
    assert result.value == expected
    assert result.trace.raw_value == expected
    assert result.trace.display_value == display
    assert result.unit == unit
    assert result.period_label == label
    always = {WarningCode.CALCULATED_NOT_ADJUSTED} if metric_id == "ebitda_oi_plus_da_v1" else set()
    assert {w.code for w in result.warnings} == always
    assert result.status is (CalcStatus.ok_with_warnings if always else CalcStatus.ok)
    assert result.reasons == [] and result.trace.reasons == []


def test_every_v1_catalogue_metric_has_a_happy_path_case() -> None:
    from tests.unit.finance.world import catalogue

    normative = {m.id for m in catalogue().list() if catalogue().catalogue_version(m.id) == "1.0.0"}
    supplementary = {
        "revenue_fy",
        "cost_of_revenue_fy",
        "gross_profit_fy",
        "operating_income_fy",
        "net_income_fy",
        "operating_cash_flow_fy",
        "total_assets",
        "total_liabilities",
        # substitute metrics (supplementary_substitute_metrics.v1.yaml): test_substitute_metrics below
        "pretax_income_fy",
        "pretax_margin_fy",
    }
    assert {case[0] for case in CASES} == normative - supplementary


def test_substitute_metrics_use_income_before_income_taxes() -> None:
    """Pre-tax income (reported) and pre-tax margin, the substitutes shown when an issuer reports no
    operating income line (Dow Inc., Eastman Chemical: SEC Company Facts 2026-12-02)."""
    from tests.unit.finance.world import A_10K_2024, A_10K_2025, CIK_A, FY24, FY25

    world = standard_world()
    c = CIK_A
    tag = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
    k25, k24 = date(2026, 2, 20), date(2025, 2, 21)
    world.duration(c, tag, -125_000_000, FY25, A_10K_2025, k25, fy=2025, fp="FY")
    world.duration(c, tag, 40_000_000, FY24, A_10K_2025, k25, fy=2025, fp="FY")
    world.duration(c, tag, 40_000_000, FY24, A_10K_2024, k24, fy=2024, fp="FY")
    income = world.calc("pretax_income_fy", LATEST_FY)
    assert income.value == Decimal(-125_000_000) and income.status is CalcStatus.ok
    assert income.trace.display_value == "USD -125.0 million"
    margin = world.calc("pretax_margin_fy", LATEST_FY)
    assert margin.value == Decimal("-0.125")  # -125 / 1,000: a negative numerator is meaningful
    assert margin.trace.display_value == "-12.5%" and margin.period_label == "FY2025"


def test_fiscal_year_metrics_report_the_fiscal_year_dates_and_basis() -> None:
    result = standard_world().calc("operating_margin_fy")
    assert result.period_basis is PeriodBasis.FY
    assert (result.trace.period_start.isoformat(), result.trace.period_end.isoformat()) == (
        "2025-01-01",
        "2025-12-31",
    )
    assert [ref.accession_number for ref in result.citations] == [A_10K_2025]


def test_prior_year_comparatives_come_from_the_same_basis_filing() -> None:
    result = standard_world().calc("revenue_growth_yoy_fy")
    by_role = {item.role: item for item in result.trace.inputs}
    assert by_role["rev_t"].fact.accession_number == A_10K_2025
    assert by_role["rev_prev"].fact.accession_number == A_10K_2025  # not the FY2024 10-K
    assert by_role["rev_prev"].fact.period_end.isoformat() == "2024-12-31"
    assert by_role["rev_prev"].selection_reason == "basis_filing"


def test_quarter_growth_uses_three_month_facts_from_the_same_10q_never_the_ytd_fact() -> None:
    result = standard_world().calc("revenue_growth_yoy_quarter", LATEST_Q)
    facts = {item.role: item.fact for item in result.trace.inputs}
    assert facts["rev_q"].duration_days == 92 and facts["rev_q_prev"].duration_days == 92
    assert {f.accession_number for f in facts.values()} == {A_10Q_2026Q3}


def test_return_on_assets_averages_both_balance_sheets_of_the_basis_10k() -> None:
    result = standard_world().calc("return_on_assets_avg_fy")
    facts = {item.role: item.fact for item in result.trace.inputs}
    assert facts["assets_t"].period_end.isoformat() == "2025-12-31"
    assert facts["assets_prev"].period_end.isoformat() == "2024-12-31"
    assert facts["assets_prev"].accession_number == A_10K_2025
    avg = [step for step in result.trace.steps if step.op == "avg"]
    assert avg[0].result == Decimal(1500000000)


def test_operating_margin_records_the_companion_prior_value_and_change_in_points() -> None:
    result = standard_world().calc("operating_margin_fy")
    steps = result.trace.steps
    # main: div; companion: div (100 / 800 = 0.125), sub (0.025), const 100, mul (2.5 pp)
    assert [step.op for step in steps] == ["div", "div", "sub", "const", "mul"]
    assert steps[1].operands == ["companion.op_income", "companion.revenue"]
    assert steps[1].result == Decimal("0.125")
    assert steps[2].operands == ["#1", "#2"] and steps[2].result == Decimal("0.025")
    assert steps[4].result == Decimal("2.5")
    roles = [item.role for item in result.trace.inputs]
    assert roles == ["op_income", "revenue", "companion.op_income", "companion.revenue"]
    # The companion never changes the value or the status.
    assert result.value == Decimal("0.15") and result.status is CalcStatus.ok


def test_debt_to_equity_embeds_the_total_debt_calculation_with_its_provenance() -> None:
    world = standard_world()
    engine = world.engine()
    debt = world.calc("total_debt_v1", LATEST_INSTANT, engine=engine)
    ratio = world.calc("debt_to_equity_v1", LATEST_INSTANT, engine=engine)
    debt_input = next(item for item in ratio.trace.inputs if item.role == "debt")
    assert debt_input.input_metric_id == "total_debt_v1"
    assert debt_input.input_calc_key == debt.calc_key
    assert debt_input.concept_group is None and debt_input.fact is None
    embedded = {item.role: item for item in ratio.trace.inputs if item.role.startswith("debt.")}
    assert embedded["debt.ltd_noncurrent"].fact.tag == "LongTermDebtNoncurrent"
    assert embedded["debt.cp"].fact.tag == "CommercialPaper"
    assert embedded["debt.stb"].fact is None and embedded["debt.ltd_total"].fact is None
    rule = next(step for step in ratio.trace.steps if step.op == "rule")
    assert rule.rule_name == "debt_v1_rule" and rule.result == Decimal(430000000)
    assert ratio.trace.steps[-1].operands == ["debt", "equity"]


def test_reported_values_and_calculated_metrics_stay_distinct() -> None:
    world = standard_world()
    engine = world.engine()
    liabilities = world.calc("total_liabilities", LATEST_FY, engine=engine)
    debt = world.calc("total_debt_v1", LATEST_FY, engine=engine)
    assert liabilities.value == Decimal(800000000) and debt.value == Decimal(450000000)
    oi = world.calc("operating_income_fy", engine=engine)
    ebitda = world.calc("ebitda_oi_plus_da_v1", engine=engine)
    assert oi.value == Decimal(150000000) and ebitda.value == Decimal(200000000)
    assert WarningCode.CALCULATED_NOT_ADJUSTED in {w.code for w in ebitda.warnings}
    ocf = world.calc("operating_cash_flow_fy", engine=engine)
    fcf = world.calc("free_cash_flow_v1", engine=engine)
    assert ocf.value == Decimal(180000000) and fcf.value == Decimal(110000000)
