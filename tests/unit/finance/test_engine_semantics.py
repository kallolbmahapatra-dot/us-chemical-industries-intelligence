"""Missing-data and validity semantics (H §11.3), warnings, rounding, determinism, provenance.

N FIN-U-03 (the §11.3 table), FIN-U-04 (unit mismatch), FIN-U-05 (Decimal only), FIN-P-02
(same inputs -> same ``calc_key`` and value).
"""

from __future__ import annotations

import json
import random
from datetime import date
from decimal import Context, Decimal
from typing import Any

import pytest

from cii.contracts.calc import CalculationRequest, CalculationResult
from cii.contracts.enums import (
    CalcStatus,
    ErrorCode,
    FactSelectionPolicy,
    FactStatus,
    WarningCode,
)
from cii.contracts.errors import CalculationError, FactsError, StorageError
from cii.contracts.facts import FactSelection, FactSelectionRequest, PeriodSpec
from cii.contracts.ids import calc_key
from cii.finance.engine import SCOPE_PARAM_PREFIX
from cii.finance.models import ENGINE_VERSION
from cii.finance.repo import InMemoryCalculationRepository
from tests.fakes.finance import FakeFactSelector, make_fact, make_filing
from tests.unit.finance.world import (
    A_10K_2024,
    A_10K_2025,
    A_10Q_2026Q3,
    CIK_A,
    CIK_B,
    FY24,
    FY25,
    ISSUER_A,
    ISSUER_B,
    LATEST_FY,
    LATEST_INSTANT,
    CountingIds,
    World,
    standard_world,
)

K25 = date(2026, 2, 20)
K24 = date(2025, 2, 21)
P34 = Context(prec=34)  # conventions §5: the engine's precision, independent of the default 28


def codes(result: CalculationResult) -> set[WarningCode]:
    return {item.code for item in result.warnings}


def missing_roles(result: CalculationResult) -> list[str]:
    return [str(w.details["role"]) for w in result.warnings if w.code is WarningCode.FACTS_MISSING]


def assert_no_value(
    result: CalculationResult, status: CalcStatus, reasons: list[ErrorCode]
) -> None:
    """No value, the expected status and exactly these reasons in the result and the trace."""
    assert result.status is status
    assert result.value is None
    assert result.trace.raw_value is None
    assert result.trace.display_value is None
    assert result.reasons == reasons
    assert result.trace.reasons == reasons


# --- H §11.3 row 1: required input absent -------------------------------------------------------


def test_a_required_input_absent_in_every_tag_is_not_computable_per_role() -> None:
    world = standard_world()
    world.remove("InterestExpense")
    result = world.calc("interest_coverage_oi_v1")
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_MISSING_INPUT])
    assert missing_roles(result) == ["interest"]
    missing = next(w for w in result.warnings if w.details.get("role") == "interest")
    assert missing.code is WarningCode.FACTS_MISSING
    assert missing.details["concept_group"] == "interest_expense"
    # The partial trace keeps the present input and the absent one with its selection reason.
    by_role = {item.role: item for item in result.trace.inputs}
    assert by_role["op_income"].fact is not None
    assert by_role["interest"].fact is None and by_role["interest"].selection_reason == "missing"
    assert result.trace.steps == []  # nothing evaluated, nothing defaulted to zero


def test_every_missing_role_gets_its_own_warning_and_the_reason_is_listed_once() -> None:
    world = standard_world()
    world.remove("Revenues")
    result = world.calc("revenue_growth_yoy_fy")
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_MISSING_INPUT])
    assert missing_roles(result) == ["rev_t", "rev_prev"]


def test_a_missing_input_is_never_substituted_by_another_concept() -> None:
    world = standard_world()
    world.remove("NetIncomeLoss")  # ProfitLoss is absent too; nothing else may stand in
    result = world.calc("net_profit_margin_fy")
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_MISSING_INPUT])
    assert missing_roles(result) == ["ni"]


# --- row 2: only a variant tag -------------------------------------------------------------------


def test_only_a_variant_tag_present_computes_with_concept_variant_used() -> None:
    world = standard_world()
    world.remove("CostOfRevenue")
    world.duration(
        CIK_A,
        "CostOfGoodsAndServicesSoldExcludingDepreciationDepletionAndAmortization",
        550_000_000,
        FY25,
        A_10K_2025,
        K25,
        fy=2025,
        fp="FY",
    )
    result = world.calc("gross_margin_fy")
    assert result.status is CalcStatus.ok_with_warnings
    assert result.value == Decimal("0.45")  # (1,000 - 550) / 1,000
    variant = next(w for w in result.warnings if w.code is WarningCode.CONCEPT_VARIANT_USED)
    assert variant.details["role"] == "cost"
    assert "CostOfGoodsAndServicesSoldExcludingDepreciation" in variant.message
    assert [w.code for w in result.warnings].count(WarningCode.CONCEPT_VARIANT_USED) == 1


def test_net_income_including_minority_interest_is_only_a_warned_variant() -> None:
    world = standard_world()
    world.remove("NetIncomeLoss")
    world.duration(CIK_A, "ProfitLoss", 95_000_000, FY25, A_10K_2025, K25, fy=2025, fp="FY")
    result = world.calc("net_profit_margin_fy")
    assert result.status is CalcStatus.ok_with_warnings
    assert result.value == Decimal("0.095")
    assert WarningCode.CONCEPT_VARIANT_USED in codes(result)


# --- rows 3 and 4: zero and negative denominators -------------------------------------------------


def test_a_zero_denominator_is_not_meaningful_with_division_by_zero() -> None:
    world = standard_world()
    world.replace("Revenues", 0, end=FY25[1])
    result = world.calc("net_profit_margin_fy")
    assert_no_value(result, CalcStatus.not_meaningful, [ErrorCode.CALC_DIVISION_BY_ZERO])
    assert result.warnings == []  # never NEGATIVE_DENOMINATOR for a zero denominator
    last = result.trace.steps[-1]
    assert last.op == "div" and last.operands == ["ni", "revenue"] and last.result is None
    revenue = next(i for i in result.trace.inputs if i.role == "revenue")
    assert revenue.fact is not None and revenue.fact.value_numeric == 0


def test_zero_denominator_is_not_meaningful_even_without_the_positive_constraint() -> None:
    world = standard_world()
    world.replace("StockholdersEquity", 0, end=FY25[1])
    result = world.calc("debt_to_equity_v1", LATEST_FY)
    assert_no_value(result, CalcStatus.not_meaningful, [ErrorCode.CALC_DIVISION_BY_ZERO])
    assert WarningCode.NEGATIVE_DENOMINATOR not in codes(result)


@pytest.mark.parametrize(
    ("metric_id", "tag", "value", "end", "denominator"),
    [
        ("debt_to_equity_v1", "StockholdersEquity", -10_000_000, FY25[1], "equity"),
        ("operating_income_growth_yoy_fy", "OperatingIncomeLoss", -20_000_000, FY24[1], "oi_prev"),
        ("cash_conversion_fy", "NetIncomeLoss", -5_000_000, FY25[1], "ni"),
        ("gross_margin_fy", "Revenues", -1_000_000, FY25[1], "revenue"),
    ],
)
def test_a_negative_denominator_is_not_meaningful_with_negative_denominator(
    metric_id: str, tag: str, value: int, end: date, denominator: str
) -> None:
    world = standard_world()
    world.replace(tag, value, end=end)
    result = world.calc(metric_id, LATEST_FY)
    assert_no_value(result, CalcStatus.not_meaningful, [ErrorCode.CALC_NOT_MEANINGFUL])
    negative = [w for w in result.warnings if w.code is WarningCode.NEGATIVE_DENOMINATOR]
    assert len(negative) == 1
    assert negative[0].details["denominator"] == denominator


def test_a_negative_numerator_is_a_valid_value() -> None:
    world = standard_world()
    world.replace("OperatingIncomeLoss", -50_000_000, end=FY25[1])
    result = world.calc("operating_margin_fy")
    assert result.status is CalcStatus.ok and result.value == Decimal("-0.05")
    assert result.trace.display_value == "-5.0%"


# --- row 5: units -----------------------------------------------------------------------------


def test_a_non_usd_input_is_not_computable_with_unit_mismatch_and_no_fx() -> None:
    world = standard_world()
    world.remove("Revenues", end=FY25[1])
    world.duration(
        CIK_A, "Revenues", 900_000_000, FY25, A_10K_2025, K25, fy=2025, fp="FY", unit="EUR"
    )
    result = world.calc("net_profit_margin_fy")
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_UNIT_MISMATCH])
    assert [w.code for w in result.warnings] == [WarningCode.NON_USD_UNITS]  # not FACTS_MISSING
    mismatch = result.warnings[0]
    assert mismatch.details["unit"] == "EUR" and mismatch.details["role"] == "revenue"


class _OverridingSelector:
    """Delegates to the H §10.6 fake, replacing the selection of one concept group."""

    def __init__(self, inner: FakeFactSelector, group: str, selection: FactSelection) -> None:
        self._inner, self._group, self._selection = inner, group, selection

    def select(self, req: FactSelectionRequest) -> FactSelection:
        if req.concept_group == self._group:
            return self._selection
        return self._inner.select(req)


def _engine_with(world: World, group: str, selection: FactSelection) -> Any:
    engine = world.engine()
    engine._selector = _OverridingSelector(world.selector, group, selection)  # test seam
    return engine


def test_a_selected_fact_in_another_unit_is_rejected_by_the_engine_itself() -> None:
    world = standard_world()
    eur = make_fact(
        cik=CIK_A,
        tag="Revenues",
        value=900_000_000,
        start=FY25[0],
        end=FY25[1],
        accession=A_10K_2025,
        filed=K25,
        unit="EUR",
    )
    engine = _engine_with(
        world,
        "revenue",
        FactSelection(selected=eur, candidates=[eur], reason="basis_filing", warnings=[]),
    )
    result = world.calc("net_profit_margin_fy", engine=engine)
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_UNIT_MISMATCH])
    assert codes(result) == {WarningCode.NON_USD_UNITS}


# --- row 6: periods -----------------------------------------------------------------------------


def test_a_fact_for_another_period_is_not_computable_with_period_mismatch() -> None:
    world = standard_world()
    ytd = make_fact(
        cik=CIK_A,
        tag="Revenues",
        value=850_000_000,
        start=date(2025, 1, 1),
        end=date(2025, 9, 30),
        accession=A_10K_2025,
        filed=K25,
    )
    engine = _engine_with(
        world,
        "revenue",
        FactSelection(selected=ytd, candidates=[ytd], reason="basis_filing", warnings=[]),
    )
    result = world.calc("net_profit_margin_fy", engine=engine)
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_PERIOD_MISMATCH])
    assert result.warnings == []  # never FACTS_MISSING for a period mismatch
    revenue = next(i for i in result.trace.inputs if i.role == "revenue")
    assert revenue.fact is not None and revenue.fact.duration_days == 273  # shown in the trace
    assert (result.trace.period_start, result.trace.period_end) == FY25


def test_inputs_of_the_same_period_must_align_with_each_other() -> None:
    world = standard_world()
    # Each fact is within the 10-day tolerance of the requested year, but 18 days apart.
    world.remove("Revenues", end=FY25[1])
    world.remove("NetIncomeLoss", end=FY25[1])
    world.duration(
        CIK_A, "Revenues", 1_000_000_000, (date(2024, 12, 23), date(2025, 12, 22)), A_10K_2025, K25
    )
    world.duration(
        CIK_A, "NetIncomeLoss", 90_000_000, (date(2025, 1, 10), date(2026, 1, 9)), A_10K_2025, K25
    )
    result = world.calc("net_profit_margin_fy")
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.CALC_PERIOD_MISMATCH])
    assert result.warnings == []


# --- row 7: conflicts -----------------------------------------------------------------------------


def test_conflicting_values_for_the_chosen_key_give_status_conflict() -> None:
    world = standard_world()
    world.duration(CIK_A, "OperatingIncomeLoss", 155_000_000, FY25, A_10K_2025, K25)
    world.facts.facts[-1] = world.facts.facts[-1].model_copy(
        update={"fact_id": world.facts.facts[-1].fact_id.__class__(int=99)}
    )
    result = world.calc("operating_margin_fy")
    assert_no_value(result, CalcStatus.conflict, [ErrorCode.FACTS_CONFLICT])
    assert result.warnings == []  # never FACTS_MISSING for a conflict
    assert next(i for i in result.trace.inputs if i.role == "op_income").selection_reason == (
        "conflict"
    )


def test_facts_marked_conflicted_by_xbrl_give_conflict_not_missing() -> None:
    world = standard_world()
    world.remove("InterestExpense", end=FY25[1])
    world.duration(
        CIK_A, "InterestExpense", 30_000_000, FY25, A_10K_2025, K25, status=FactStatus.conflicted
    )
    result = world.calc("interest_coverage_oi_v1")
    assert_no_value(result, CalcStatus.conflict, [ErrorCode.FACTS_CONFLICT])
    assert WarningCode.FACTS_MISSING not in codes(result)


def test_every_reason_is_listed_and_the_strongest_status_wins() -> None:
    world = standard_world()
    world.duration(CIK_A, "OperatingIncomeLoss", 155_000_000, FY25, A_10K_2025, K25)
    world.facts.facts[-1] = world.facts.facts[-1].model_copy(
        update={"fact_id": world.facts.facts[-1].fact_id.__class__(int=99)}
    )
    world.remove("Revenues", end=FY25[1])
    result = world.calc("operating_margin_fy")
    assert_no_value(
        result, CalcStatus.conflict, [ErrorCode.FACTS_CONFLICT, ErrorCode.CALC_MISSING_INPUT]
    )
    assert missing_roles(result) == ["revenue"]


class _FailingSelector:
    """A fact selector that reports an error for one concept group."""

    def __init__(self, inner: FakeFactSelector, group: str, error: Exception) -> None:
        self._inner, self._group, self._error = inner, group, error

    def select(self, req: FactSelectionRequest) -> FactSelection:
        if req.concept_group == self._group:
            raise self._error
        return self._inner.select(req)


def _engine_failing(world: World, group: str, error: Exception) -> Any:
    engine = world.engine()
    engine._selector = _FailingSelector(world.selector, group, error)  # test seam
    return engine


def test_facts_not_available_from_the_selector_is_a_reason_with_facts_missing() -> None:
    world = standard_world()
    error = FactsError(
        ErrorCode.FACTS_NOT_AVAILABLE, retryable=False, user_message="No facts loaded."
    )
    result = world.calc("net_profit_margin_fy", engine=_engine_failing(world, "revenue", error))
    assert_no_value(result, CalcStatus.not_computable, [ErrorCode.FACTS_NOT_AVAILABLE])
    assert missing_roles(result) == ["revenue"]
    revenue = next(i for i in result.trace.inputs if i.role == "revenue")
    assert revenue.fact is None and revenue.selection_reason == "missing"


def test_a_conflict_reported_by_the_selector_gives_status_conflict() -> None:
    world = standard_world()
    error = FactsError(ErrorCode.FACTS_CONFLICT, retryable=False, user_message="Conflict.")
    result = world.calc("net_profit_margin_fy", engine=_engine_failing(world, "net_income", error))
    assert_no_value(result, CalcStatus.conflict, [ErrorCode.FACTS_CONFLICT])
    assert result.warnings == []


def test_retryable_or_other_selector_errors_are_not_turned_into_reasons() -> None:
    world = standard_world()
    for error in (
        FactsError(ErrorCode.FACTS_NOT_AVAILABLE, retryable=True, user_message="Try again."),
        StorageError(ErrorCode.STORE_READ_FAILED, retryable=False, user_message="Broken."),
    ):
        with pytest.raises(type(error)):
            world.calc("net_profit_margin_fy", engine=_engine_failing(world, "revenue", error))


def test_values_have_no_reasons_and_warnings_never_borrow_reason_codes() -> None:
    world = standard_world()
    for metric_id in ("gross_margin_fy", "ebitda_oi_plus_da_v1", "capex_fy"):
        result = world.calc(metric_id)
        assert result.reasons == [] and result.trace.reasons == []
        assert all("reason_code" not in w.details for w in result.warnings)


# --- row 8: recast ---------------------------------------------------------------------------


def test_recast_values_warn_with_both_values_and_follow_the_basis_filing() -> None:
    world = standard_world()
    world.replace("Revenues", 790_000_000, end=FY24[1], accession=A_10K_2024)
    result = world.calc("revenue_growth_yoy_fy")
    assert result.status is CalcStatus.ok_with_warnings
    assert result.value == Decimal("0.25")  # basis filing value 800m, not 790m
    recast = [w for w in result.warnings if w.code is WarningCode.RECAST_VALUES]
    assert len(recast) == 1
    details = recast[0].details
    assert details["role"] == "rev_prev"
    assert (details["selected_value"], details["selected_accession"]) == ("800000000", A_10K_2025)
    assert (details["other_value"], details["other_accession"]) == ("790000000", A_10K_2024)
    assert "latest_annual_report_basis" in recast[0].message


def test_as_originally_reported_takes_the_earliest_filing() -> None:
    world = standard_world()
    world.replace("Revenues", 790_000_000, end=FY24[1], accession=A_10K_2024)
    result = world.calc("revenue_growth_yoy_fy", policy=FactSelectionPolicy.as_originally_reported)
    # 1,000 / 790 - 1, at precision 34
    assert result.value == P34.subtract(P34.divide(Decimal(1_000_000_000), Decimal(790_000_000)), 1)
    assert result.value == Decimal("0.265822784810126582278481012658228")
    assert result.trace.selection_policy is FactSelectionPolicy.as_originally_reported
    prev = next(i for i in result.trace.inputs if i.role == "rev_prev")
    assert prev.fact.accession_number == A_10K_2024 and prev.selection_reason == "earliest_filed"


# --- other warnings ------------------------------------------------------------------------------


def test_a_tag_switch_between_the_two_years_warns() -> None:
    world = standard_world()
    world.remove("Revenues", end=FY24[1])
    world.duration(
        CIK_A,
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        800_000_000,
        FY24,
        A_10K_2025,
        K25,
    )
    result = world.calc("revenue_growth_yoy_fy")
    assert result.status is CalcStatus.ok_with_warnings and result.value == Decimal("0.25")
    switch = next(w for w in result.warnings if w.code is WarningCode.TAG_SWITCH)
    assert "rev_t: Revenues" in switch.message
    assert "rev_prev: RevenueFromContractWithCustomerExcludingAssessedTax" in switch.message


def test_gross_profit_cross_check_beyond_half_a_percent_warns_with_both_values() -> None:
    world = standard_world()
    world.replace("GrossProfit", 410_000_000, end=FY25[1])
    result = world.calc("gross_margin_fy")
    assert result.status is CalcStatus.ok_with_warnings and result.value == Decimal("0.4")
    mismatch = next(w for w in result.warnings if w.code is WarningCode.GROSS_PROFIT_MISMATCH)
    assert mismatch.details["computed_value"] == "400000000"
    assert mismatch.details["reported_value"] == "410000000"
    assert mismatch.details["tolerance_ratio"] == "0.005"
    cross = next(i for i in result.trace.inputs if i.role == "cross_check.gross_profit")
    assert cross.fact.value_numeric == Decimal(410000000)
    ratio = result.trace.steps[-1]
    assert ratio.op == "div"
    assert ratio.result == P34.divide(Decimal(-10_000_000), Decimal(410_000_000))


def test_gross_profit_within_tolerance_does_not_warn() -> None:
    world = standard_world()
    world.replace("GrossProfit", 401_000_000, end=FY25[1])  # 0.25 % apart
    result = world.calc("gross_margin_fy")
    assert result.status is CalcStatus.ok and result.warnings == []


def test_calculated_not_adjusted_is_always_attached_to_ebitda() -> None:
    world = standard_world()
    assert codes(world.calc("ebitda_oi_plus_da_v1")) == {WarningCode.CALCULATED_NOT_ADJUSTED}
    world.remove("DepreciationDepletionAndAmortization")
    missing = world.calc("ebitda_oi_plus_da_v1")
    assert missing.status is CalcStatus.not_computable
    assert WarningCode.CALCULATED_NOT_ADJUSTED in codes(missing)


def test_debt_components_partial_when_short_term_components_are_absent() -> None:
    world = standard_world()
    world.remove("ShortTermBorrowings")
    result = world.calc("total_debt_v1", LATEST_FY)
    assert result.status is CalcStatus.ok_with_warnings
    assert result.value == Decimal(400000000)
    partial = next(w for w in result.warnings if w.code is WarningCode.DEBT_COMPONENTS_PARTIAL)
    assert partial.details["absent_components"] == "stb,cp"
    # ... and it travels to debt-to-equity, which is computed from that total.
    ratio = world.calc("debt_to_equity_v1", LATEST_FY)
    assert ratio.value == Decimal("0.5") and WarningCode.DEBT_COMPONENTS_PARTIAL in codes(ratio)


def test_no_debt_component_at_all_is_not_computable_never_zero_debt() -> None:
    world = standard_world()
    for tag in ("LongTermDebt", "ShortTermBorrowings"):
        world.remove(tag)
    debt = world.calc("total_debt_v1", LATEST_FY)
    assert_no_value(debt, CalcStatus.not_computable, [ErrorCode.CALC_MISSING_INPUT])
    assert missing_roles(debt) == ["ltd_total", "ltd_noncurrent", "ltd_current"]
    ratio = world.calc("debt_to_equity_v1", LATEST_FY)
    assert_no_value(ratio, CalcStatus.not_computable, [ErrorCode.CALC_MISSING_INPUT])
    assert "debt.ltd_total" in missing_roles(ratio)  # the input metric's warnings travel along


# --- rounding --------------------------------------------------------------------------------


def test_display_rounds_half_up_while_the_value_stays_unrounded() -> None:
    world = standard_world()
    world.replace("OperatingIncomeLoss", 12_500_000, end=FY25[1])  # 1.25 % exactly
    result = world.calc("operating_margin_fy")
    assert result.value == Decimal("0.0125")
    assert result.trace.display_value == "1.3%"  # ROUND_HALF_EVEN would show 1.2%
    assert result.trace.rounding.mode == "ROUND_HALF_UP" and result.trace.rounding.decimals == 1


def test_values_carry_34_significant_digits_unrounded() -> None:
    world = standard_world()
    world.replace("NetIncomeLoss", 333_333_333, end=FY25[1])
    world.replace("Revenues", 999_999_999, end=FY25[1])
    result = world.calc("net_profit_margin_fy")
    assert result.value == Decimal("0.3333333333333333333333333333333333")
    assert len(result.value.as_tuple().digits) == 34
    assert result.trace.display_value == "33.3%"


# --- determinism, calc_key, persistence --------------------------------------------------------


def _recomputed_key(result: CalculationResult, params: dict[str, str] | None = None) -> str:
    refs: list[tuple[str, object]] = []
    for item in result.trace.inputs:
        if "." in item.role:
            continue  # embedded, companion and cross-check inputs are not definition inputs
        ref = (
            item.input_calc_key
            if item.input_metric_id
            else (item.fact.fact_id if item.fact else None)
        )
        refs.append((item.role, ref))
    return calc_key(
        metric_id=result.metric_id,
        formula_version=result.trace.formula_version,
        engine_version=result.trace.engine_version,
        selection_policy=result.trace.selection_policy.value,
        inputs=refs,  # type: ignore[arg-type]
        params=params,
    )


def test_calc_key_follows_conventions_2_2_from_the_trace() -> None:
    world = standard_world()
    for metric_id, period in [
        ("operating_margin_fy", LATEST_FY),
        ("debt_to_equity_v1", LATEST_INSTANT),
        ("gross_margin_fy", LATEST_FY),
    ]:
        result = world.calc(metric_id, period)
        assert result.trace.engine_version == ENGINE_VERSION
        assert result.calc_key == _recomputed_key(result)


def test_recomputation_reproduces_value_and_calc_key_property() -> None:
    rng = random.Random(20261125)
    for _ in range(25):
        world = standard_world()
        revenue = rng.randint(1, 10**12)
        income = rng.randint(-(10**11), 10**11)
        world.replace("Revenues", revenue, end=FY25[1])
        world.replace("OperatingIncomeLoss", income, end=FY25[1])
        first = world.calc("operating_margin_fy", engine=world.engine(ids=CountingIds(1)))
        second = world.calc("operating_margin_fy", engine=world.engine(ids=CountingIds(500)))
        assert first.calc_key == second.calc_key
        assert first.value == second.value == P34.divide(Decimal(income), Decimal(revenue))
        assert str(first.value) == str(second.value)
        assert first.trace.steps == second.trace.steps
        assert first.calc_key == _recomputed_key(first)


def test_repeated_calls_return_the_same_stored_row() -> None:
    world = standard_world()
    repository = InMemoryCalculationRepository()
    engine = world.engine(repository=repository)
    first = world.calc("debt_to_equity_v1", LATEST_INSTANT, engine=engine)
    world.clock.advance(date(2026, 11, 26) - date(2026, 11, 25))
    second = world.calc("debt_to_equity_v1", LATEST_INSTANT, engine=engine)
    assert second.calc_id == first.calc_id
    assert second == first  # including computed_at of the first insert and the citations
    assert len(repository) == 2  # debt-to-equity and the embedded total_debt_v1
    links = repository.inputs(first.calc_id)
    debt = world.calc("total_debt_v1", LATEST_INSTANT, engine=engine)
    assert {(link.role, link.input_calc_id) for link in links if link.input_calc_id} == {
        ("debt", debt.calc_id)
    }
    assert {link.role for link in links if link.fact_id} == {"equity"}


def test_different_facts_give_a_different_calc_key() -> None:
    world = standard_world()
    engine = world.engine()
    before = world.calc("net_profit_margin_fy", engine=engine)
    world.replace("NetIncomeLoss", 91_000_000, end=FY25[1])
    world.facts.facts = [
        f.model_copy(update={"fact_id": f.fact_id.__class__(int=4242)})
        if f.tag == "NetIncomeLoss" and f.period_end == FY25[1]
        else f
        for f in world.facts.facts
    ]
    after = world.calc("net_profit_margin_fy", engine=engine)
    assert after.calc_key != before.calc_key and after.calc_id != before.calc_id


def test_results_without_any_bound_input_never_share_a_row_across_issuers() -> None:
    world = World()
    for cik in (CIK_A, CIK_B):
        world.filing(cik, f"{cik}-26-000010", "10-K", K25, FY25[1])
    engine = world.engine()
    a = world.calc("net_profit_margin_fy", issuer_id=ISSUER_A, engine=engine)
    b = world.calc("net_profit_margin_fy", issuer_id=ISSUER_B, engine=engine)
    assert a.status is b.status is CalcStatus.not_computable
    assert a.calc_key != b.calc_key and a.issuer_id == ISSUER_A and b.issuer_id == ISSUER_B
    assert a.calc_key == _recomputed_key(
        a,
        {
            f"{SCOPE_PARAM_PREFIX}issuer_id": str(ISSUER_A),
            f"{SCOPE_PARAM_PREFIX}basis": "FY",
            f"{SCOPE_PARAM_PREFIX}period_start": "",
            f"{SCOPE_PARAM_PREFIX}period_end": "2025-12-31",
        },
    )


def test_request_params_may_not_use_the_reserved_scope_prefix() -> None:
    world = standard_world()
    with pytest.raises(CalculationError) as excinfo:
        world.engine().calculate(
            CalculationRequest(
                metric_id="net_profit_margin_fy",
                issuer_id=ISSUER_A,
                period=LATEST_FY,
                params={f"{SCOPE_PARAM_PREFIX}x": "y"},
            )
        )
    assert excinfo.value.retryable is False


def test_params_are_part_of_the_calc_key() -> None:
    world = standard_world()
    engine = world.engine()
    plain = engine.calculate(
        CalculationRequest(metric_id="capex_fy", issuer_id=ISSUER_A, period=LATEST_FY)
    )
    with_param = engine.calculate(
        CalculationRequest(
            metric_id="capex_fy", issuer_id=ISSUER_A, period=LATEST_FY, params={"k": "v"}
        )
    )
    assert plain.calc_key != with_param.calc_key and plain.value == with_param.value


def test_unknown_metric_raises_calc_unknown_metric_not_retryable() -> None:
    with pytest.raises(CalculationError) as excinfo:
        standard_world().calc("ebit_margin")
    assert excinfo.value.code is ErrorCode.CALC_UNKNOWN_METRIC
    assert excinfo.value.retryable is False


# --- provenance and citations ------------------------------------------------------------------


def test_every_input_carries_full_fact_provenance_and_the_sec_filing_url() -> None:
    result = standard_world().calc("gross_margin_fy")
    revenue = next(i for i in result.trace.inputs if i.role == "revenue")
    fact = revenue.fact
    assert fact is not None
    assert (fact.taxonomy, fact.tag, fact.unit) == ("us-gaap", "Revenues", "USD")
    assert (fact.form, fact.filed_date, fact.accession_number) == ("10-K", K25, A_10K_2025)
    assert revenue.concept_group == "revenue" and revenue.candidates_considered == 1
    assert revenue.sec_filing_url == (
        "https://www.sec.gov/Archives/edgar/data/900001/000090000126000010/"
        "0000900001-26-000010-index.html"
    )
    assert [c.accession_number for c in result.citations] == [A_10K_2025]
    assert result.citations[0].archive_cik == CIK_A


def test_an_unregistered_filing_gives_no_url_and_no_citation() -> None:
    world = standard_world()
    world.registry.hidden.add(A_10K_2025)  # listed, but get_filing says not found
    result = world.calc("net_profit_margin_fy")
    assert result.status is CalcStatus.ok  # the facts themselves are still valid
    assert all(item.sec_filing_url is None for item in result.trace.inputs)
    assert result.citations == []


def test_an_unverified_filing_is_cited_without_any_sec_url() -> None:
    world = standard_world()
    world.registry.filings = [
        make_filing(
            cik=CIK_A,
            accession=f.accession_number,
            form=f.form,
            filed=f.filing_date,
            report=f.report_date,
            verified=False,
        )
        for f in world.registry.filings
    ]
    result = world.calc("net_profit_margin_fy")
    assert all(item.sec_filing_url is None for item in result.trace.inputs)
    assert [c.accession_number for c in result.citations] == [A_10K_2025]
    citation = result.citations[0]
    assert citation.archive_cik is None and citation.sec_filing_index_url is None
    assert citation.sec_primary_document_url is None


def test_a_retryable_registry_failure_propagates_instead_of_dropping_citations() -> None:
    world = standard_world()
    engine = world.engine()
    world.registry.fail_with = StorageError(
        ErrorCode.STORE_READ_FAILED, retryable=True, user_message="Database unavailable."
    )
    with pytest.raises(StorageError):
        world.calc("net_profit_margin_fy", engine=engine)


def test_instant_metrics_cite_the_latest_balance_sheet_filing() -> None:
    result = standard_world().calc("working_capital", LATEST_INSTANT)
    assert [c.accession_number for c in result.citations] == [A_10Q_2026Q3]
    assert result.trace.period_start is None
    assert result.trace.period_end.isoformat() == "2026-09-30"


# --- no binary float anywhere -------------------------------------------------------------------


def _walk(value: Any) -> list[Any]:
    found = [value]
    if isinstance(value, dict):
        for item in value.values():
            found.extend(_walk(item))
    elif isinstance(value, list | tuple):
        for item in value:
            found.extend(_walk(item))
    return found


def _no_float(text: str) -> Any:
    def refuse(token: str) -> Any:
        raise AssertionError(f"binary float in JSON: {token}")

    return json.loads(text, parse_float=refuse)


@pytest.mark.parametrize(
    ("metric_id", "period"),
    [
        ("operating_margin_fy", LATEST_FY),
        ("debt_to_equity_v1", LATEST_INSTANT),
        ("gross_margin_fy", LATEST_FY),
        ("revenue_growth_yoy_fy", LATEST_FY),
        ("ebitda_oi_plus_da_v1", LATEST_FY),
    ],
)
def test_no_float_appears_in_results_or_traces(metric_id: str, period: PeriodSpec) -> None:
    world = standard_world()
    world.replace("GrossProfit", 410_000_000, end=FY25[1])  # adds ratio details
    result = world.calc(metric_id, period)
    assert not any(isinstance(item, float) for item in _walk(result.model_dump(mode="python")))
    _no_float(result.model_dump_json())
    _no_float(result.trace.model_dump_json())
    assert isinstance(result.value, Decimal)
