"""Decimal arithmetic context and display rounding (H §11.4; conventions §5).

All engine arithmetic runs in ``ARITHMETIC_CONTEXT``: a fresh ``decimal.Context`` with precision
34, so a caller's thread-local context can never change a result. Rounding happens only when a
value is DISPLAYED: ``ROUND_HALF_UP`` to the metric's ``output.decimals`` in its
``output.display`` form. The stored value is never rounded.

Display forms:

* ``percent`` -- the ratio times 100, e.g. ``"18.4%"``;
* ``ratio`` -- e.g. ``"1.45×"`` (conventions §5);
* ``currency_millions`` -- USD millions with thousands separators, e.g. ``"USD 1,234.5 million"``;
* ``currency`` -- USD with thousands separators, e.g. ``"USD 1,234.50"``.

A rounded zero is shown without a sign (``"0.0%"``, never ``"-0.0%"``). No binary float is used.
"""

from __future__ import annotations

from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
)
from typing import Final

from cii.contracts.calc import DisplayForm, MetricOutput, RoundingRule

PRECISION: Final = 34
_HUNDRED: Final = Decimal(100)
_MILLION: Final = Decimal(1_000_000)


def arithmetic_context() -> Context:
    """A fresh context for engine arithmetic: precision 34, errors trapped."""
    return Context(
        prec=PRECISION,
        rounding=ROUND_HALF_EVEN,
        traps=[InvalidOperation, DivisionByZero, Overflow],
    )


def rounding_rule(output: MetricOutput) -> RoundingRule:
    return RoundingRule(display=output.display, decimals=output.decimals, mode="ROUND_HALF_UP")


def round_half_up(value: Decimal, decimals: int) -> Decimal:
    """``value`` rounded half-up to ``decimals`` places; a rounded zero loses its sign."""
    context = arithmetic_context()
    rounded = value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP, context=context)
    return rounded.copy_abs() if rounded.is_zero() else rounded


def scaled_for_display(value: Decimal, display: DisplayForm) -> Decimal:
    """The number a display form shows before rounding (percent ×100, millions ÷10^6)."""
    context = arithmetic_context()
    if display == "percent":
        return context.multiply(value, _HUNDRED)
    if display == "currency_millions":
        return context.divide(value, _MILLION)
    return value


def display_value(value: Decimal, output: MetricOutput | RoundingRule) -> str:
    """The display string of ``value`` (H §11.4). Pure; used for ``trace.display_value``."""
    display = output.display
    shown = round_half_up(scaled_for_display(value, display), output.decimals)
    if display == "percent":
        return f"{shown:f}%"
    if display == "ratio":
        return f"{shown:f}×"
    if display == "currency_millions":
        return f"USD {shown:,f} million"
    return f"USD {shown:,f}"


__all__ = [
    "PRECISION",
    "arithmetic_context",
    "display_value",
    "round_half_up",
    "rounding_rule",
    "scaled_for_display",
]
