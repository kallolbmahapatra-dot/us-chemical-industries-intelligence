"""Comparisons (H §11.5; N FIN-U-06): alignment modes, notes and non-comparability flags."""

from __future__ import annotations

from datetime import date
from decimal import Context, Decimal

import pytest
from pydantic import ValidationError

from cii.contracts.calc import ComparisonRequest
from cii.contracts.enums import CalcStatus, ErrorCode, WarningCode
from cii.contracts.errors import CalculationError
from cii.contracts.facts import PeriodSpec
from tests.unit.finance.world import (
    CIK_B,
    ISSUER_A,
    ISSUER_B,
    ISSUER_C,
    LATEST_FY,
    LATEST_Q,
    World,
    add_standard_issuer,
    standard_world,
)

B_10K_2025 = "0000900002-25-000050"
B_10K_2024 = "0000900002-24-000050"


def add_issuer_b(
    world: World,
    *,
    september_year_end: bool = False,
    revenue_tag: str = "Revenues",
    with_interest: bool = True,
    latest_year: int = 2025,
) -> None:
    """Issuer B: revenue 2,000m (prior 1,600m), operating income 200m (prior 150m), interest
    40m; one 10-K per year for ``latest_year`` and the year before, each with comparatives."""

    def fiscal_year(year: int) -> tuple[date, date]:
        if september_year_end:
            return date(year - 1, 10, 1), date(year, 9, 30)
        return date(year, 1, 1), date(year, 12, 31)

    for year, accession in ((latest_year, B_10K_2025), (latest_year - 1, B_10K_2024)):
        current, prior = fiscal_year(year), fiscal_year(year - 1)
        filed = date(year, 11, 20) if september_year_end else date(year + 1, 2, 20)
        world.filing(CIK_B, accession, "10-K", filed, current[1], name="Other Synthetic Co")
        values = {
            "OperatingIncomeLoss": (200_000_000, 150_000_000),
            revenue_tag: (2_000_000_000, 1_600_000_000),
        }
        if with_interest:
            values["InterestExpense"] = (40_000_000, 35_000_000)
        for tag, (this_year, last_year) in values.items():
            world.duration(CIK_B, tag, this_year, current, accession, filed)
            world.duration(CIK_B, tag, last_year, prior, accession, filed)


def compare(
    world: World,
    metric_ids: list[str],
    issuers: list[object],
    period: PeriodSpec = LATEST_FY,
    alignment: str = "same_fiscal_year_label",
):
    return world.engine().compare(
        ComparisonRequest(
            metric_ids=metric_ids,
            issuer_ids=issuers,
            period=period,  # type: ignore[arg-type]
            alignment=alignment,
        )  # type: ignore[arg-type]
    )


def test_each_metric_is_computed_per_issuer_with_the_same_period() -> None:
    world = standard_world()
    add_issuer_b(world)
    result = compare(world, ["operating_margin_fy", "revenue_growth_yoy_fy"], [ISSUER_A, ISSUER_B])
    cells = [(c.metric_id, c.issuer_id, c.value, c.period_label) for c in result.cells]
    assert cells == [
        ("operating_margin_fy", ISSUER_A, Decimal("0.15"), "FY2025"),
        ("operating_margin_fy", ISSUER_B, Decimal("0.1"), "FY2025"),
        ("revenue_growth_yoy_fy", ISSUER_A, Decimal("0.25"), "FY2025"),
        ("revenue_growth_yoy_fy", ISSUER_B, Decimal("0.25"), "FY2025"),
    ]
    assert result.non_comparability == []
    assert result.alignment_notes == ["All issuers aligned on FY2025."]


def test_fiscal_year_ends_more_than_31_days_apart_are_flagged_with_both_ranges() -> None:
    world = standard_world()
    add_issuer_b(world, september_year_end=True)
    result = compare(world, ["operating_margin_fy"], [ISSUER_A, ISSUER_B])
    assert [c.period_label for c in result.cells] == ["FY2025", "FY2025"]
    flagged = [
        w for w in result.non_comparability if w.code is WarningCode.NON_ALIGNED_FISCAL_PERIODS
    ]
    assert len(flagged) == 1
    assert "FY2025 2025-01-01..2025-12-31" in flagged[0].message
    assert "FY2025 2024-10-01..2025-09-30" in flagged[0].message
    assert flagged[0].details["metric_id"] == "operating_margin_fy"


def test_different_tags_for_the_same_group_are_listed_as_non_comparable() -> None:
    world = standard_world()
    add_issuer_b(world, revenue_tag="RevenueFromContractWithCustomerExcludingAssessedTax")
    result = compare(world, ["operating_margin_fy"], [ISSUER_A, ISSUER_B])
    tags = [w for w in result.non_comparability if w.code is WarningCode.TAG_SWITCH]
    assert len(tags) == 1
    assert tags[0].details["concept_group"] == "revenue"
    assert "us-gaap:Revenues" in tags[0].details["tags"]
    assert "RevenueFromContractWithCustomerExcludingAssessedTax" in tags[0].details["tags"]
    assert all(c.status is CalcStatus.ok for c in result.cells)  # computed, but flagged


def test_not_computable_cells_are_shown_as_such_and_never_filled() -> None:
    world = standard_world()
    add_issuer_b(world, with_interest=False)
    result = compare(world, ["interest_coverage_oi_v1"], [ISSUER_A, ISSUER_B])
    a, b = result.cells
    assert a.status is CalcStatus.ok and a.value == Decimal(5)
    assert b.status is CalcStatus.not_computable and b.value is None
    assert any(
        f"issuer {ISSUER_B} is not_computable" in note and "CALC_MISSING_INPUT" in note
        for note in result.alignment_notes
    )


def test_same_label_alignment_uses_the_latest_year_every_issuer_reported() -> None:
    world = standard_world()
    add_issuer_b(world, latest_year=2024)
    result = compare(world, ["operating_margin_fy"], [ISSUER_A, ISSUER_B])
    assert [c.period_label for c in result.cells] == ["FY2024", "FY2024"]
    a = result.cells[0]
    assert a.value == Decimal("0.125")  # issuer A's FY2024: 100 / 800, from its FY2024 10-K
    assert result.alignment_notes[0].startswith("Aligned on FY2024")
    assert f"{ISSUER_A} FY2025" in result.alignment_notes[0]


def test_latest_each_keeps_each_issuers_latest_period_and_flags_the_gap() -> None:
    world = standard_world()
    add_issuer_b(world, latest_year=2024)
    result = compare(world, ["operating_margin_fy"], [ISSUER_A, ISSUER_B], alignment="latest_each")
    assert [c.period_label for c in result.cells] == ["FY2025", "FY2024"]
    assert any(w.code is WarningCode.NON_ALIGNED_FISCAL_PERIODS for w in result.non_comparability)


def test_quarter_alignment_on_the_latest_common_fiscal_quarter() -> None:
    world = World()
    add_standard_issuer(world)  # latest quarter Q3 FY2026
    # Issuer B's latest 10-Q is Q2 FY2026.
    accession = "0000900002-26-000200"
    world.filing(CIK_B, accession, "10-Q", date(2026, 8, 5), date(2026, 6, 30))
    for value, period in (
        (500, (date(2026, 4, 1), date(2026, 6, 30))),
        (400, (date(2025, 4, 1), date(2025, 6, 30))),
    ):
        world.duration(
            CIK_B,
            "Revenues",
            value,
            period,
            accession,
            date(2026, 8, 5),
            form="10-Q",
            fy=2026,
            fp="Q2",
        )
    result = compare(world, ["revenue_growth_yoy_quarter"], [ISSUER_A, ISSUER_B], period=LATEST_Q)
    assert [c.period_label for c in result.cells] == ["Q2 FY2026", "Q2 FY2026"]
    p34 = Context(prec=34)
    expected_a = p34.subtract(p34.divide(Decimal(280_000_000), Decimal(220_000_000)), 1)
    assert [c.value for c in result.cells] == [expected_a, Decimal("0.25")]
    assert result.alignment_notes[0].startswith("Aligned on Q2 FY2026")


def test_an_issuer_without_reports_is_noted_not_invented() -> None:
    world = standard_world()
    result = compare(world, ["operating_margin_fy"], [ISSUER_A, ISSUER_C])
    assert [c.issuer_id for c in result.cells] == [ISSUER_A]
    missing = [w for w in result.non_comparability if w.issuer_id == ISSUER_C]
    assert missing[0].code is WarningCode.FACTS_MISSING
    assert missing[0].details["reason"] == "no_annual_report"
    assert "reason_code" not in missing[0].details
    assert any(
        str(ISSUER_C) in note and "no result" in note and ErrorCode.CALC_MISSING_INPUT.value in note
        for note in result.alignment_notes
    )


def test_a_period_kind_the_metric_cannot_use_is_noted_without_a_missing_data_flag() -> None:
    world = standard_world()
    add_issuer_b(world)
    result = compare(world, ["revenue_growth_yoy_quarter"], [ISSUER_A, ISSUER_B])
    assert result.cells == []
    assert result.non_comparability == []  # a period mismatch is not missing data
    assert all(
        "CALC_PERIOD_MISMATCH, q4_not_supported" in note for note in result.alignment_notes[1:]
    )
    assert len(result.alignment_notes) == 3


def test_unknown_metrics_fail_the_whole_comparison() -> None:
    with pytest.raises(CalculationError) as excinfo:
        compare(standard_world(), ["operating_margin_fy", "ebit_margin"], [ISSUER_A, ISSUER_B])
    assert excinfo.value.code is ErrorCode.CALC_UNKNOWN_METRIC


@pytest.mark.parametrize(
    ("metric_ids", "issuers"),
    [
        (["operating_margin_fy"], [ISSUER_A]),
        (["operating_margin_fy"], [ISSUER_A] * 6),
        ([], [ISSUER_A, ISSUER_B]),
        (["operating_margin_fy"] * 7, [ISSUER_A, ISSUER_B]),
    ],
)
def test_the_contract_limits_issuers_to_two_to_five_and_metrics_to_one_to_six(
    metric_ids: list[str], issuers: list[object]
) -> None:
    with pytest.raises(ValidationError):
        ComparisonRequest(metric_ids=metric_ids, issuer_ids=issuers, period=LATEST_FY)  # type: ignore[arg-type]
