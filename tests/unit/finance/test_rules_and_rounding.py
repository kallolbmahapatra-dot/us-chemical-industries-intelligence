"""Named rules (``debt_v1_rule``) and display rounding (H §11.2, §11.4; conventions §5)."""

from __future__ import annotations

from decimal import Decimal, getcontext, localcontext

import pytest

from cii.contracts.calc import MetricOutput
from cii.contracts.enums import WarningCode
from cii.finance.rounding import arithmetic_context, display_value, round_half_up
from cii.finance.rules import RULES, debt_v1_rule

M = Decimal(1_000_000)


def debt(**values: int) -> dict[str, Decimal | None]:
    roles = ("ltd_total", "ltd_noncurrent", "ltd_current", "stb", "cp")
    return {role: (Decimal(values[role]) * M if role in values else None) for role in roles}


def test_the_rule_registry_versions_the_debt_rule_with_its_roles() -> None:
    rule = RULES["debt_v1_rule"]
    assert rule.version == "1"
    assert rule.roles == {"ltd_total", "ltd_noncurrent", "ltd_current", "stb", "cp"}


def test_long_term_debt_plus_short_term_borrowings() -> None:
    outcome = debt_v1_rule(debt(ltd_total=400, stb=50, cp=30, ltd_noncurrent=1, ltd_current=1))
    assert outcome.value == 450 * M  # CP ignored when STB is present; LTD wins over components
    assert outcome.warnings == [] and outcome.missing_roles == []
    assert outcome.steps[-1].op == "rule" and outcome.steps[-1].rule_name == "debt_v1_rule"
    assert outcome.steps[-1].operands == ["ltd_total", "stb"]


def test_components_replace_long_term_debt_and_commercial_paper_replaces_borrowings() -> None:
    outcome = debt_v1_rule(debt(ltd_noncurrent=380, ltd_current=20, cp=30))
    assert outcome.value == 430 * M
    assert [step.op for step in outcome.steps] == ["add", "add", "rule"]
    assert outcome.steps[0].result == 400 * M and outcome.steps[1].operands == ["#1", "cp"]
    assert outcome.warnings == []


def test_absent_short_term_components_warn_debt_components_partial() -> None:
    outcome = debt_v1_rule(debt(ltd_total=400))
    assert outcome.value == 400 * M
    assert outcome.warnings == [
        (WarningCode.DEBT_COMPONENTS_PARTIAL, {"absent_components": "stb,cp"})
    ]


def test_a_single_long_term_component_is_used_with_a_partial_warning() -> None:
    outcome = debt_v1_rule(debt(ltd_noncurrent=380, stb=10))
    assert outcome.value == 390 * M
    assert outcome.warnings == [
        (WarningCode.DEBT_COMPONENTS_PARTIAL, {"absent_components": "ltd_current"})
    ]


def test_no_long_term_component_gives_no_value_never_zero() -> None:
    outcome = debt_v1_rule(debt(stb=50, cp=20))
    assert outcome.value is None
    assert outcome.missing_roles == ["ltd_total", "ltd_noncurrent", "ltd_current"]
    assert debt_v1_rule(debt()).value is None


def test_zero_reported_debt_is_a_value_not_a_missing_one() -> None:
    outcome = debt_v1_rule(debt(ltd_total=0, stb=0))
    assert outcome.value == Decimal(0) and outcome.warnings == []


def out(display: str, decimals: int) -> MetricOutput:
    unit = "USD" if display.startswith("currency") else "ratio"
    return MetricOutput(unit=unit, display=display, decimals=decimals)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "display", "decimals", "expected"),
    [
        ("0.0125", "percent", 1, "1.3%"),  # half-up (half-even would give 1.2%)
        ("0.0135", "percent", 1, "1.4%"),
        ("-0.0125", "percent", 1, "-1.3%"),  # half away from zero
        ("-0.0004", "percent", 1, "0.0%"),  # no negative zero
        ("0.25", "percent", 1, "25.0%"),
        ("1.445", "ratio", 2, "1.45×"),
        ("1.3", "ratio", 2, "1.30×"),
        ("5", "ratio", 1, "5.0×"),
        ("1234567890.55", "currency_millions", 1, "USD 1,234.6 million"),
        ("-50000", "currency_millions", 1, "USD -0.1 million"),
        ("49999", "currency_millions", 1, "USD 0.0 million"),
        ("1E+9", "currency", 2, "USD 1,000,000,000.00"),
    ],
)
def test_display_rounding_is_half_up_in_the_display_form(
    value: str, display: str, decimals: int, expected: str
) -> None:
    assert display_value(Decimal(value), out(display, decimals)) == expected


def test_display_does_not_depend_on_the_callers_decimal_context() -> None:
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = "ROUND_DOWN"  # type: ignore[assignment]
        assert display_value(Decimal("1234567890.55"), out("currency_millions", 1)) == (
            "USD 1,234.6 million"
        )
        assert round_half_up(Decimal("0.125"), 2) == Decimal("0.13")


def test_the_arithmetic_context_is_fresh_with_precision_34() -> None:
    context = arithmetic_context()
    assert context.prec == 34
    assert context is not getcontext()
    assert context.divide(Decimal(1), Decimal(3)) == Decimal("0." + "3" * 34)
