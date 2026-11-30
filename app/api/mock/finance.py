"""The mock backend's stand-in for the deterministic finance engine (metric catalogue, cells and series).

This arithmetic belongs to the *mock backend*, mirroring what the real engine returns. Pages never import it.
Percent values are percentage points as decimal strings ("24.31" = 24.31 %); ratios and multiples are plain
decimals; USD values are whole units.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from api_contract.models import (
    DataWarning,
    FactSource,
    FormCode,
    MetricCell,
    MetricDef,
    PeriodRef,
)

from . import data as d

CATEGORY_ORDER = ("size", "growth", "profitability", "margins", "leverage", "liquidity", "cash_flow", "capital_intensity", "returns")


@dataclass(frozen=True)
class _Calc:
    defn: MetricDef
    concept: str
    fn: Callable[[d.FinancialYear, d.FinancialYear | None], Decimal | None]
    reason_if_none: str = "An input is not reported by the issuer for this period."


def _pct(n: Decimal, den: Decimal) -> Decimal | None:
    return None if den == 0 else d.q(n / den * 100)


def _ratio(n: Decimal, den: Decimal | None) -> Decimal | None:
    return None if not den else d.q(n / den)


def _def(id_: str, label: str, cat: str, unit: str, definition: str, formula: str, note: str | None = None) -> MetricDef:
    return MetricDef(id=id_, label=label, category=cat, unit=unit, definition=definition, formula=formula,  # type: ignore[arg-type]
                     non_equivalence_note=note)


_CALCULATED = "Calculated from reported line items; this is not the issuer's adjusted (non-GAAP) figure."

CALCS: tuple[_Calc, ...] = (
    _Calc(_def("revenue", "Revenue", "size", "usd", "Total revenues for the period.", "Revenues"),
          "us-gaap:Revenues", lambda y, p: y.revenue),
    _Calc(_def("gross_profit", "Gross profit", "profitability", "usd", "Revenue less cost of revenue.", "GrossProfit"),
          "us-gaap:GrossProfit", lambda y, p: y.gross_profit),
    _Calc(_def("operating_income", "Operating income", "profitability", "usd", "Income from operations.", "OperatingIncomeLoss"),
          "us-gaap:OperatingIncomeLoss", lambda y, p: y.operating_income),
    _Calc(_def("net_income", "Net income", "profitability", "usd", "Net income attributable to the parent.", "NetIncomeLoss"),
          "us-gaap:NetIncomeLoss", lambda y, p: y.net_income),
    _Calc(_def("total_assets", "Total assets", "size", "usd", "Total assets at period end.", "Assets"),
          "us-gaap:Assets", lambda y, p: y.total_assets),
    _Calc(_def("total_debt_v1", "Total debt", "leverage", "usd", "Short- and long-term borrowings at period end.",
               "DebtCurrent + LongTermDebtNoncurrent", "Some debt components are not reported separately; total debt may be understated."),
          "derived", lambda y, p: y.total_debt, "Debt components are not reported separately for this period."),
    _Calc(_def("cash_and_equivalents", "Cash and equivalents", "liquidity", "usd", "Cash and cash equivalents at period end.", "CashAndCashEquivalents"),
          "us-gaap:CashAndCashEquivalentsAtCarryingValue", lambda y, p: y.cash),
    _Calc(_def("operating_cash_flow", "Operating cash flow", "cash_flow", "usd", "Net cash provided by operating activities.", "NetCashProvidedByOperatingActivities"),
          "us-gaap:NetCashProvidedByUsedInOperatingActivities", lambda y, p: y.operating_cash_flow),
    _Calc(_def("capex_fy", "Capital expenditure", "capital_intensity", "usd", "Payments to acquire property, plant and equipment.", "PaymentsToAcquirePropertyPlantAndEquipment"),
          "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment", lambda y, p: y.capex),
    _Calc(_def("free_cash_flow_v1", "Free cash flow", "cash_flow", "usd", "Operating cash flow less capital expenditure.", "OperatingCashFlow - Capex", _CALCULATED),
          "derived", lambda y, p: y.operating_cash_flow - y.capex),
    _Calc(_def("revenue_growth_yoy_fy", "Revenue growth (YoY)", "growth", "percent", "Change in revenue versus the prior comparable period.", "(Revenue - PriorRevenue) / PriorRevenue"),
          "derived", lambda y, p: None if p is None else _pct(y.revenue - p.revenue, p.revenue), "No prior comparable period is available."),
    _Calc(_def("gross_margin_fy", "Gross margin", "margins", "percent", "Gross profit as a share of revenue.", "GrossProfit / Revenues", _CALCULATED),
          "derived", lambda y, p: _pct(y.gross_profit, y.revenue)),
    _Calc(_def("operating_margin_fy", "Operating margin", "margins", "percent", "Operating income as a share of revenue.", "OperatingIncomeLoss / Revenues", _CALCULATED),
          "derived", lambda y, p: _pct(y.operating_income, y.revenue)),
    _Calc(_def("net_profit_margin_fy", "Net profit margin", "margins", "percent", "Net income as a share of revenue.", "NetIncomeLoss / Revenues", _CALCULATED),
          "derived", lambda y, p: _pct(y.net_income, y.revenue)),
    _Calc(_def("operating_cash_flow_margin_fy", "Operating cash-flow margin", "cash_flow", "percent", "Operating cash flow as a share of revenue.", "OperatingCashFlow / Revenues"),
          "derived", lambda y, p: _pct(y.operating_cash_flow, y.revenue)),
    _Calc(_def("capex_to_revenue_fy", "Capex intensity", "capital_intensity", "percent", "Capital expenditure as a share of revenue. Proposed metric id: confirm with the backend catalogue.", "Capex / Revenues"),
          "derived", lambda y, p: _pct(y.capex, y.revenue)),
    _Calc(_def("debt_to_equity_v1", "Debt to equity", "leverage", "ratio", "Total debt divided by total stockholders' equity.", "TotalDebt / StockholdersEquity"),
          "derived", lambda y, p: None if y.total_debt is None else _ratio(y.total_debt, y.equity), "Total debt is not available for this period."),
    _Calc(_def("interest_coverage_oi_v1", "Interest coverage", "leverage", "multiple", "Operating income divided by interest expense.", "OperatingIncomeLoss / InterestExpense"),
          "derived", lambda y, p: _ratio(y.operating_income, y.interest_expense)),
    _Calc(_def("current_ratio", "Current ratio", "liquidity", "ratio", "Current assets divided by current liabilities.", "AssetsCurrent / LiabilitiesCurrent"),
          "derived", lambda y, p: _ratio(y.current_assets, y.current_liabilities)),
    _Calc(_def("working_capital", "Working capital", "liquidity", "usd", "Current assets less current liabilities.", "AssetsCurrent - LiabilitiesCurrent"),
          "derived", lambda y, p: y.current_assets - y.current_liabilities),
    _Calc(_def("return_on_assets_avg_fy", "Return on assets", "returns", "percent", "Net income over average total assets.", "NetIncomeLoss / avg(Assets)", _CALCULATED),
          "derived", lambda y, p: None if p is None else _pct(y.net_income, (y.total_assets + p.total_assets) / 2), "Prior-period assets are not available."),
)
BY_METRIC: dict[str, _Calc] = {c.defn.id: c for c in CALCS}
CATALOGUE: tuple[MetricDef, ...] = tuple(c.defn for c in CALCS)


def source_filing(seed: d.Seed, fiscal_year: int, quarter: int | None) -> d.FilingRecord | None:
    recs = d.filings_for(seed.cik)
    if quarter is not None:
        return next((r for r in recs if r.form == FormCode.F_10Q and r.fiscal_year == fiscal_year and r.fiscal_period == f"Q{quarter}"), None)
    tenks = sorted((r for r in recs if r.form == FormCode.F_10K), key=lambda r: r.fiscal_year or 0)
    exact = next((r for r in tenks if r.fiscal_year == fiscal_year), None)
    if exact:
        return exact
    later = next((r for r in tenks if (r.fiscal_year or 0) > fiscal_year), None)  # prior years are comparatives
    return later or (tenks[0] if tenks else None)


def _year_for(cik: str, fiscal_year: int, quarter: int | None) -> d.FinancialYear:
    fy = d.financial_year(cik, fiscal_year)
    if quarter is None:
        return fy
    share = Decimal("0.25") + (d.unit_float(cik, "qs", fiscal_year, quarter) - Decimal("0.5")) * Decimal("0.03")
    scale = lambda v: d.q(v * share, "1")
    return d.FinancialYear(
        fy.fiscal_year, fy.period_end, scale(fy.revenue), scale(fy.gross_profit), scale(fy.operating_income),
        scale(fy.net_income), fy.total_assets, fy.total_debt, fy.cash, fy.equity, fy.current_assets,
        fy.current_liabilities, scale(fy.operating_cash_flow), scale(fy.capex), scale(fy.interest_expense),
    )


def compute_cell(cik: str, metric_id: str, fiscal_year: int, quarter: int | None = None) -> MetricCell:
    seed = d.BY_CIK[cik]
    calc = BY_METRIC[metric_id]
    period = d.period_ref(seed, fiscal_year, quarter)
    cur = _year_for(cik, fiscal_year, quarter)
    prior = _year_for(cik, fiscal_year - 1, quarter)
    rec = source_filing(seed, fiscal_year, quarter)
    currency = seed.currency if calc.defn.unit == "usd" else None
    value = calc.fn(cur, prior)
    if value is None or rec is None:
        return MetricCell(cik=cik, metric_id=metric_id, status="not_computable", reason=calc.reason_if_none, period=period)
    source = FactSource(
        cik=cik, accession=rec.accession, form=rec.form, filing_date=rec.filing_date, concept=calc.concept,
        sec_document_url=None, sec_index_url=None,
    )
    warnings: list[DataWarning] = []
    if calc.defn.non_equivalence_note and calc.concept == "derived":
        warnings.append(DataWarning(code="CALCULATED_NOT_ADJUSTED", severity="info", cik=cik, message=_CALCULATED))
    if seed.currency != "USD" and calc.defn.unit == "usd":
        warnings.append(DataWarning(code="NON_USD_UNITS", cik=cik, message="Values are not reported in USD; no currency conversion is performed."))
    return MetricCell(
        cik=cik, metric_id=metric_id, status="ok_with_warnings" if warnings else "ok", value=str(value),
        unit=calc.defn.unit, currency=currency, period=period, sources=[source], warnings=warnings,  # type: ignore[arg-type]
        calculation_id=f"calc-{metric_id}-{cik[-3:]}-{fiscal_year}{'' if quarter is None else f'q{quarter}'}",
    )


def resolve_period(cik: str, basis: str, fiscal_year: int | None, as_of: date | None) -> tuple[int, int | None]:
    """The fiscal year (and quarter) the mock uses for an issuer under a period selector."""
    seed = d.BY_CIK[cik]
    latest = d.latest_fiscal_year(seed)
    if basis == "fiscal_year" and fiscal_year is not None:
        return fiscal_year, None
    if basis == "as_of" and as_of is not None:
        fy = latest
        while fy > latest - 6 and d.fy_end(seed, fy) > as_of:
            fy -= 1
        return fy, None
    if basis == "latest_quarter":
        qs = [r for r in d.filings_for(cik) if r.form == FormCode.F_10Q]
        if qs:
            r = qs[0]
            return r.fiscal_year or latest, int(r.fiscal_period[1])  # type: ignore[index]
    return latest, None


def period_end_for(cik: str, fiscal_year: int, quarter: int | None) -> PeriodRef:
    return d.period_ref(d.BY_CIK[cik], fiscal_year, quarter)
