"""Display labels of calculation results that say what the engine actually used.

The net income concept group (``config/concept_groups.v1.0.yaml``, sealed) falls back to the variant
``us-gaap:ProfitLoss`` -- net income *including* noncontrolling interests -- when an issuer reports no
``NetIncomeLoss`` fact, with the warning ``CONCEPT_VARIANT_USED``. The metric names still say
"attributable to parent", so an answer read "Net income attributable to parent ... DOW INC., FY2025:
USD -2,444.0 million" although Dow Inc.'s net loss attributable to Dow Inc. was USD 2,623 million and
-2,444 is the consolidated figure (SEC Company Facts, checked 2026-12-02). ``result_label`` keeps the
metric name when the preferred tag was used and names the variant when it was not; the value, the
trace and the warning are unchanged.
"""

from __future__ import annotations

from typing import Final

from cii.contracts.calc import CalculationResult

# Shown instead of a metric the issuer cannot have because it reports no operating income line
# (cii.agents.nodes.executor; cii/finance/supplementary_substitute_metrics.v1.yaml).
SUBSTITUTES: Final[dict[str, str]] = {
    "operating_margin_fy": "pretax_margin_fy",
    "operating_income_fy": "pretax_income_fy",
}
OPERATING_INCOME_GROUP: Final = "operating_income"
NET_INCOME_GROUP: Final = "net_income"
NCI_INCLUSIVE_TAG: Final = "ProfitLoss"
NET_INCOME_INCLUDING_NCI: Final = "Net income including noncontrolling interests (reported), fiscal year"


def lacks_operating_income(calc: CalculationResult) -> bool:
    """Whether ``calc`` has no value because the issuer reports no operating income for the period."""
    return calc.value is None and any(
        item.fact is None and item.concept_group == OPERATING_INCOME_GROUP for item in calc.trace.inputs
    )


def uses_net_income_including_nci(calc: CalculationResult) -> bool:
    """Whether a net income input of ``calc`` is ``us-gaap:ProfitLoss`` (the NCI-inclusive variant)."""
    return any(
        item.concept_group == NET_INCOME_GROUP
        and item.fact is not None
        and item.fact.tag == NCI_INCLUSIVE_TAG
        for item in calc.trace.inputs
    )


def result_label(calc: CalculationResult, metric_name: str) -> str:
    """``metric_name``, or a name that says the net income used includes noncontrolling interests."""
    if not uses_net_income_including_nci(calc):
        return metric_name
    if calc.metric_id == "net_income_fy":
        return NET_INCOME_INCLUDING_NCI
    return f"{metric_name} [uses net income including noncontrolling interests]"


__all__ = [
    "NET_INCOME_INCLUDING_NCI",
    "OPERATING_INCOME_GROUP",
    "SUBSTITUTES",
    "lacks_operating_income",
    "result_label",
    "uses_net_income_including_nci",
]
