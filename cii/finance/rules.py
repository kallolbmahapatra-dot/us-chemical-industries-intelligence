"""Named deterministic rules and cross-check expressions of the metric catalogue (H §11.1, §11.2).

The catalogue's ``{op: rule, name: ...}`` nodes are implemented here, in code, unit-tested and
versioned together with the ``formula_version`` of the metric that uses them. A rule receives the
selected input values by role (``None`` for an absent optional input) and returns its value, the
intermediate steps and the warnings it raises. Rules never treat a missing value as zero.

``CROSS_CHECK_EXPRESSIONS`` maps a ``cross_checks`` group to the expression (over the metric's
input roles) whose value is compared with the reported fact of that group.

Not done here: fact selection, unit or period checks, rounding, persistence.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from cii.contracts.calc import CalcStep, ExpressionNode
from cii.contracts.enums import WarningCode


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    """Result of a rule: ``value`` is ``None`` when the rule cannot produce a value."""

    value: Decimal | None
    steps: list[CalcStep]
    warnings: list[tuple[WarningCode, dict[str, str]]] = field(default_factory=list)
    missing_roles: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    version: str
    roles: frozenset[str]
    apply: Callable[[Mapping[str, Decimal | None]], RuleOutcome]


def debt_v1_rule(values: Mapping[str, Decimal | None]) -> RuleOutcome:
    """``total_debt_v1`` (H §11.2), rule version 1.

    ``LTD_total`` = ``ltd_total`` (LongTermDebt) if reported, else ``ltd_noncurrent`` +
    ``ltd_current``; short-term = ``stb`` (ShortTermBorrowings) if reported, else ``cp``
    (CommercialPaper). Total = LTD_total + short-term.

    * No long-term component at all: no value (the long-term roles are reported missing); debt is
      never assumed to be zero.
    * Only one of ``ltd_noncurrent`` / ``ltd_current`` reported: that one is used and
      ``DEBT_COMPONENTS_PARTIAL`` is raised.
    * Neither ``stb`` nor ``cp`` reported: total = LTD_total with ``DEBT_COMPONENTS_PARTIAL``.

    Lease liabilities are never inputs (the definition excludes them).
    """
    steps: list[CalcStep] = []
    warnings: list[tuple[WarningCode, dict[str, str]]] = []
    used: list[str] = []
    absent: list[str] = []

    ltd_total = values.get("ltd_total")
    noncurrent = values.get("ltd_noncurrent")
    current = values.get("ltd_current")
    long_term: Decimal | None
    long_term_label: str
    if ltd_total is not None:
        long_term, long_term_label = ltd_total, "ltd_total"
        used.append("ltd_total")
    elif noncurrent is not None and current is not None:
        long_term = noncurrent + current
        steps.append(
            CalcStep(op="add", operands=["ltd_noncurrent", "ltd_current"], result=long_term)
        )
        long_term_label = f"#{len(steps)}"
        used += ["ltd_noncurrent", "ltd_current"]
    elif noncurrent is not None or current is not None:
        role = "ltd_noncurrent" if noncurrent is not None else "ltd_current"
        long_term, long_term_label = (noncurrent if noncurrent is not None else current), role
        used.append(role)
        absent.append("ltd_current" if role == "ltd_noncurrent" else "ltd_noncurrent")
    else:
        return RuleOutcome(
            value=None, steps=steps, missing_roles=["ltd_total", "ltd_noncurrent", "ltd_current"]
        )

    stb = values.get("stb")
    cp = values.get("cp")
    short_term: Decimal | None = None
    short_label = ""
    if stb is not None:
        short_term, short_label = stb, "stb"
    elif cp is not None:
        short_term, short_label = cp, "cp"
    else:
        absent += ["stb", "cp"]
    if short_term is not None:
        used.append(short_label)
        assert long_term is not None
        total = long_term + short_term
        steps.append(CalcStep(op="add", operands=[long_term_label, short_label], result=total))
    else:
        assert long_term is not None
        total = long_term
    if absent:
        warnings.append(
            (WarningCode.DEBT_COMPONENTS_PARTIAL, {"absent_components": ",".join(absent)})
        )
    steps.append(CalcStep(op="rule", operands=used, result=total, rule_name="debt_v1_rule"))
    return RuleOutcome(value=total, steps=steps, warnings=warnings)


RULES: Final[dict[str, Rule]] = {
    "debt_v1_rule": Rule(
        name="debt_v1_rule",
        version="1",
        roles=frozenset({"ltd_total", "ltd_noncurrent", "ltd_current", "stb", "cp"}),
        apply=debt_v1_rule,
    ),
}

# H §11.2 gross margin: reported GrossProfit is a cross-check of revenue - cost of revenue only.
CROSS_CHECK_EXPRESSIONS: Final[dict[str, ExpressionNode]] = {
    "gross_profit": ExpressionNode(op="sub", args=["revenue", "cost"]),
}

__all__ = ["CROSS_CHECK_EXPRESSIONS", "RULES", "Rule", "RuleOutcome", "debt_v1_rule"]
