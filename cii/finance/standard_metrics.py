"""The fixed metric set of the issuer financials view (read helper over ``CalculationEngine``).

``StandardMetrics.financial_summary(issuer_id, period)`` calculates a fixed list of metrics for
one issuer and one period spec and returns every result -- including ``not_computable`` ones, so
the view can show each missing value with its reason instead of hiding or filling it.

The list keeps reported and calculated values apart (H §11.2 non-equivalences): reported line
items come from the supplementary ``identity`` metrics (``supplementary_metrics.v1.yaml``,
pending owner approval under D-19) and the calculated ones from the normative v1.0 catalogue.
Debt is ``total_debt_v1`` (never total liabilities), operating income is never called EBIT,
EBITDA is the calculated ``ebitda_oi_plus_da_v1`` (always flagged ``CALCULATED_NOT_ADJUSTED``) and
free cash flow is never operating cash flow.

Which metrics run depends on the period kind: fiscal-year specs run the FY and INSTANT metrics
(INSTANT metrics read the balance sheet at that fiscal-year end), quarter specs the quarterly and
INSTANT metrics, balance-sheet specs (``latest_instant``, ``as_of``) the INSTANT metrics. A period
that cannot be resolved at all raises the engine's ``CalculationError``.
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

from cii.contracts.calc import CalculationRequest, CalculationResult
from cii.contracts.enums import PeriodBasis
from cii.contracts.facts import PeriodSpec
from cii.finance.api import CalculationEngine, MetricCatalogue
from cii.finance.periods import natural_basis

# Reported values (supplementary catalogue), then calculated metrics (normative catalogue).
REPORTED_METRICS: Final = (
    "revenue_fy",
    "cost_of_revenue_fy",
    "gross_profit_fy",
    "operating_income_fy",
    "net_income_fy",
    "operating_cash_flow_fy",
    "capex_fy",
    "total_assets",
    "total_liabilities",
)
CALCULATED_METRICS: Final = (
    "revenue_growth_yoy_fy",
    "revenue_growth_yoy_quarter",
    "gross_margin_fy",
    "operating_margin_fy",
    "net_profit_margin_fy",
    "operating_income_growth_yoy_fy",
    "ebitda_oi_plus_da_v1",
    "return_on_assets_avg_fy",
    "current_ratio",
    "working_capital",
    "total_debt_v1",
    "debt_to_equity_v1",
    "interest_coverage_oi_v1",
    "operating_cash_flow_margin_fy",
    "free_cash_flow_v1",
    "cash_conversion_fy",
)
SUMMARY_METRICS: Final = REPORTED_METRICS + CALCULATED_METRICS

_BASES_FOR: Final[dict[PeriodBasis, frozenset[PeriodBasis]]] = {
    PeriodBasis.FY: frozenset({PeriodBasis.FY, PeriodBasis.INSTANT}),
    PeriodBasis.Q: frozenset({PeriodBasis.Q, PeriodBasis.INSTANT}),
    PeriodBasis.INSTANT: frozenset({PeriodBasis.INSTANT}),
}


class StandardMetrics:
    """Read helper for the issuer financials endpoint."""

    def __init__(self, engine: CalculationEngine, catalogue: MetricCatalogue) -> None:
        self._engine = engine
        self._catalogue = catalogue

    def metric_ids_for(self, period: PeriodSpec) -> list[str]:
        """The summary metrics whose basis fits the period kind, in display order."""
        bases = _BASES_FOR[natural_basis(period)]
        return [
            metric_id
            for metric_id in SUMMARY_METRICS
            if self._catalogue.get(metric_id).basis in bases
        ]

    def financial_summary(self, issuer_id: UUID, period: PeriodSpec) -> list[CalculationResult]:
        return [
            self._engine.calculate(
                CalculationRequest(metric_id=metric_id, issuer_id=issuer_id, period=period)
            )
            for metric_id in self.metric_ids_for(period)
        ]


__all__ = ["CALCULATED_METRICS", "REPORTED_METRICS", "SUMMARY_METRICS", "StandardMetrics"]
