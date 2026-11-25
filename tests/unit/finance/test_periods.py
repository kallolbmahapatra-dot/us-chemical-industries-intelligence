"""Period resolution (H §10.5; conventions §4 label rule and duration windows)."""

from __future__ import annotations

from datetime import date

import pytest

from cii.contracts.enums import CalcStatus, ErrorCode, PeriodBasis
from cii.contracts.errors import CalculationError
from cii.contracts.facts import PeriodSpec, ResolvedPeriod
from cii.finance.api import PeriodResolver
from cii.finance.periods import (
    BasisAwarePeriodResolver,
    fy_label,
    natural_basis,
    parse_quarter_label,
    shift_years,
)
from tests.unit.finance.world import (
    A_10K_2024,
    A_10K_2025,
    A_10Q_2026Q3,
    CIK_A,
    CIK_B,
    FY25,
    ISSUER_A,
    ISSUER_B,
    LATEST_FY,
    LATEST_INSTANT,
    LATEST_Q,
    World,
    standard_world,
)


def resolve(
    world: World, spec: PeriodSpec, basis: PeriodBasis | None = None, issuer: object = ISSUER_A
) -> ResolvedPeriod:
    resolver = world.resolver()
    if basis is None:
        return resolver.resolve(issuer, spec)  # type: ignore[arg-type]
    return resolver.resolve_for_basis(issuer, spec, basis)  # type: ignore[arg-type]


def test_the_resolver_implements_the_public_and_the_extended_protocol() -> None:
    resolver = standard_world().resolver()
    assert isinstance(resolver, PeriodResolver)
    assert isinstance(resolver, BasisAwarePeriodResolver)


def test_latest_fy_is_the_latest_10k_with_start_from_the_basis_facts() -> None:
    period = resolve(standard_world(), LATEST_FY)
    assert period == ResolvedPeriod(
        basis=PeriodBasis.FY,
        period_label="FY2025",
        period_start=FY25[0],
        period_end=FY25[1],
        basis_accession=A_10K_2025,
    )


def test_fiscal_year_n_is_the_year_whose_end_falls_in_calendar_year_n() -> None:
    period = resolve(standard_world(), PeriodSpec(kind="fiscal_year", fiscal_year=2024))
    assert (period.period_label, period.period_end, period.basis_accession) == (
        "FY2024",
        date(2024, 12, 31),
        A_10K_2024,
    )


def _non_calendar_issuer(fy_ends: list[tuple[date, date, str]]) -> World:
    world = World()
    for start, end, accession in fy_ends:
        filed = date(end.year + (1 if end.month > 10 else 0), (end.month % 12) + 1, 15)
        world.filing(CIK_B, accession, "10-K", filed, end)
        world.duration(CIK_B, "Revenues", 100, (start, end), accession, filed)
    return world


def test_a_fiscal_year_across_calendar_years_takes_the_calendar_year_of_its_end() -> None:
    world = _non_calendar_issuer([(date(2024, 10, 1), date(2025, 9, 30), "0000900002-25-000050")])
    period = resolve(world, LATEST_FY, issuer=ISSUER_B)
    assert period.period_label == "FY2025"
    assert (period.period_start, period.period_end) == (date(2024, 10, 1), date(2025, 9, 30))
    by_year = resolve(world, PeriodSpec(kind="fiscal_year", fiscal_year=2025), issuer=ISSUER_B)
    assert by_year == period


def test_a_52_53_week_year_ending_in_january_is_labelled_by_that_january() -> None:
    # Fiscal year 2025-01-04 .. 2026-01-03 (365 days): label FY2026, never the issuer's "2025".
    world = _non_calendar_issuer([(date(2025, 1, 4), date(2026, 1, 3), "0000900002-26-000020")])
    period = resolve(world, LATEST_FY, issuer=ISSUER_B)
    assert period.period_label == "FY2026"
    with pytest.raises(CalculationError):
        resolve(world, PeriodSpec(kind="fiscal_year", fiscal_year=2025), issuer=ISSUER_B)


def test_without_facts_the_start_is_the_previous_fiscal_year_end_plus_one_day() -> None:
    world = World()
    world.filing(CIK_A, A_10K_2025, "10-K", date(2026, 2, 20), date(2025, 12, 31))
    world.filing(CIK_A, A_10K_2024, "10-K", date(2025, 2, 21), date(2024, 12, 31))
    period = resolve(world, LATEST_FY)
    assert period.period_start == date(2025, 1, 1)
    alone = World()
    alone.filing(CIK_A, A_10K_2025, "10-K", date(2026, 2, 20), date(2025, 12, 31))
    assert resolve(alone, LATEST_FY).period_start is None  # never invented


def test_amendments_are_never_the_basis_unless_they_carry_facts() -> None:
    world = standard_world()
    amendment = "0000900001-26-000020"
    world.filing(CIK_A, amendment, "10-K/A", date(2026, 4, 1), FY25[1])
    assert resolve(world, LATEST_FY).basis_accession == A_10K_2025
    world.duration(
        CIK_A, "Revenues", 1_000_000_000, FY25, amendment, date(2026, 4, 1), form="10-K/A"
    )
    assert resolve(world, LATEST_FY).basis_accession == amendment


def test_transition_reports_are_never_a_basis() -> None:
    world = standard_world()
    world.filing(CIK_A, "0000900001-26-000400", "10-KT", date(2026, 11, 1), date(2026, 6, 30))
    assert resolve(world, LATEST_FY).basis_accession == A_10K_2025


def test_latest_quarter_uses_the_reported_fp_and_fy_of_the_10q() -> None:
    period = resolve(standard_world(), LATEST_Q)
    assert period == ResolvedPeriod(
        basis=PeriodBasis.Q,
        period_label="Q3 FY2026",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        basis_accession=A_10Q_2026Q3,
    )


def test_fiscal_quarter_finds_the_10q_whose_facts_carry_that_fy_and_fp() -> None:
    period = resolve(
        standard_world(), PeriodSpec(kind="fiscal_quarter", fiscal_year=2026, fiscal_quarter=2)
    )
    assert (period.period_label, period.period_end) == ("Q2 FY2026", date(2026, 6, 30))
    assert (period.period_start, period.basis_accession) == (
        date(2026, 4, 1),
        "0000900001-26-000200",
    )
    with pytest.raises(CalculationError) as excinfo:
        resolve(
            standard_world(), PeriodSpec(kind="fiscal_quarter", fiscal_year=2024, fiscal_quarter=1)
        )
    assert excinfo.value.code is ErrorCode.CALC_MISSING_INPUT


def test_latest_instant_is_the_later_of_the_latest_10q_and_10k() -> None:
    period = resolve(standard_world(), LATEST_INSTANT)
    assert period == ResolvedPeriod(
        basis=PeriodBasis.INSTANT,
        period_label="as of 2026-09-30",
        period_start=None,
        period_end=date(2026, 9, 30),
        basis_accession=A_10Q_2026Q3,
    )
    world = World()  # an issuer whose 10-K is newer than its last 10-Q
    world.filing(CIK_A, A_10K_2025, "10-K", date(2026, 2, 20), FY25[1])
    world.filing(CIK_A, "0000900001-25-000300", "10-Q", date(2025, 10, 30), date(2025, 9, 30))
    assert resolve(world, LATEST_INSTANT).basis_accession == A_10K_2025


def test_as_of_is_the_latest_balance_sheet_on_or_before_the_date() -> None:
    world = standard_world()
    period = resolve(world, PeriodSpec(kind="as_of", as_of=date(2026, 8, 15)))
    assert (period.period_end, period.period_label) == (date(2026, 6, 30), "as of 2026-06-30")
    annual = resolve(world, PeriodSpec(kind="as_of", as_of=date(2026, 8, 15)), PeriodBasis.FY)
    assert (annual.period_label, annual.basis_accession) == ("FY2025", A_10K_2025)


def test_instant_metrics_with_a_fiscal_year_spec_read_the_fiscal_year_end_balance_sheet() -> None:
    period = resolve(standard_world(), LATEST_FY, PeriodBasis.INSTANT)
    assert period == ResolvedPeriod(
        basis=PeriodBasis.INSTANT,
        period_label="FY2025",
        period_start=None,
        period_end=FY25[1],
        basis_accession=A_10K_2025,
    )
    quarter = resolve(standard_world(), LATEST_Q, PeriodBasis.INSTANT)
    assert (quarter.period_label, quarter.period_end) == ("Q3 FY2026", date(2026, 9, 30))


def test_quarterly_metrics_reject_fiscal_years_because_q4_is_not_supported() -> None:
    with pytest.raises(CalculationError) as excinfo:
        resolve(standard_world(), LATEST_FY, PeriodBasis.Q)
    assert excinfo.value.code is ErrorCode.CALC_PERIOD_MISMATCH
    assert excinfo.value.details["reason"] == "q4_not_supported"
    with pytest.raises(CalculationError) as annual:
        resolve(standard_world(), LATEST_Q, PeriodBasis.FY)
    assert annual.value.code is ErrorCode.CALC_PERIOD_MISMATCH


def test_the_engine_surfaces_q4_not_supported_as_an_error() -> None:
    with pytest.raises(CalculationError) as excinfo:
        standard_world().calc("revenue_growth_yoy_quarter", LATEST_FY)
    assert excinfo.value.details["reason"] == "q4_not_supported"


def test_an_issuer_without_periodic_reports_cannot_resolve_any_period() -> None:
    world = World()
    for spec in (LATEST_FY, LATEST_Q, LATEST_INSTANT):
        with pytest.raises(CalculationError) as excinfo:
            resolve(world, spec)
        assert excinfo.value.code is ErrorCode.CALC_MISSING_INPUT
        assert excinfo.value.retryable is False


@pytest.mark.parametrize(
    ("expression", "basis", "label", "start", "end"),
    [
        ("fy(t)", PeriodBasis.FY, "FY2025", date(2025, 1, 1), date(2025, 12, 31)),
        ("fy(t-1)", PeriodBasis.FY, "FY2024", date(2024, 1, 1), date(2024, 12, 31)),
        ("inst(fy_end t)", PeriodBasis.INSTANT, "FY2025", None, date(2025, 12, 31)),
        ("inst(fy_end t-1)", PeriodBasis.INSTANT, "FY2024", None, date(2024, 12, 31)),
    ],
)
def test_relative_fiscal_year_expressions_share_the_basis_filing(
    expression: str, basis: PeriodBasis, label: str, start: date | None, end: date
) -> None:
    world = standard_world()
    anchor = resolve(world, LATEST_FY)
    period = world.resolver().relative(ISSUER_A, anchor, expression)
    assert (period.basis, period.period_label, period.period_start, period.period_end) == (
        basis,
        label,
        start,
        end,
    )
    assert period.basis_accession == A_10K_2025


def test_relative_quarter_expressions_give_the_same_quarter_a_year_earlier() -> None:
    world = standard_world()
    anchor = resolve(world, LATEST_Q)
    assert world.resolver().relative(ISSUER_A, anchor, "q(t)") == anchor
    prior = world.resolver().relative(ISSUER_A, anchor, "q(t-4)")
    assert (prior.period_label, prior.period_start, prior.period_end) == (
        "Q3 FY2025",
        date(2025, 7, 1),
        date(2025, 9, 30),
    )
    assert prior.basis_accession == A_10Q_2026Q3


def test_inst_latest_is_the_anchor_balance_sheet() -> None:
    world = standard_world()
    anchor = resolve(world, LATEST_INSTANT)
    assert world.resolver().relative(ISSUER_A, anchor, "inst(latest)") == anchor


def test_unknown_period_expressions_raise() -> None:
    world = standard_world()
    with pytest.raises(CalculationError):
        world.resolver().relative(ISSUER_A, resolve(world, LATEST_FY), "fy(t+1)")


def test_label_and_date_helpers() -> None:
    assert fy_label(date(2026, 1, 3)) == "FY2026"
    assert parse_quarter_label("Q2 FY2026") == (2026, 2)
    assert parse_quarter_label("FY2026") is None
    assert shift_years(date(2024, 2, 29), -1) == date(2023, 2, 28)
    assert natural_basis(PeriodSpec(kind="as_of", as_of=date(2026, 1, 1))) is PeriodBasis.INSTANT


def test_results_show_the_label_with_the_actual_dates() -> None:
    world = _non_calendar_issuer([(date(2024, 10, 1), date(2025, 9, 30), "0000900002-25-000050")])
    result = world.calc("revenue_fy", issuer_id=ISSUER_B)
    assert result.status is CalcStatus.ok and result.period_label == "FY2025"
    assert (result.trace.period_start, result.trace.period_end) == (
        date(2024, 10, 1),
        date(2025, 9, 30),
    )
