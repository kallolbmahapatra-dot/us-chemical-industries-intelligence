"""Demo metric catalogue and a small deterministic Decimal evaluator.

`METRICS` mirrors `architecture-design/v0.9.3/specs/metric_catalogue.v1.0.yaml` (ids, names, definitions,
inputs, expressions, output rules, constraints and warnings); `tests/unit/test_demo_metrics.py` fails if they
drift. The evaluator is a stand-in for `cii.finance.CalculationEngine` so the UI can render real calculation
traces over the synthetic facts. It is NOT the production engine: period resolution and fact selection are
simplified to the synthetic dataset's shape.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any
from uuid import uuid5

from cii.contracts.agent import DataWarning
from cii.contracts.calc import CalcInput, CalcStep, CalculationResult, CalculationTrace, RoundingRule
from cii.contracts.enums import CalcStatus, FactSelectionPolicy, PeriodBasis, WarningCode
from cii.contracts.facts import FinancialFact, PeriodSpec
from cii.contracts.filing import FilingRef
from cii.contracts.ids import NS_CII
from cii.contracts.warning_texts import warning

from .dataset import DemoDataset, DemoFiling, DemoIssuer, FactKey, IssuerFacts, build_fact, fy_end

ENGINE_VERSION = "demo-engine/1 (stand-in for cii.finance.engine/1)"

_I = "inst(latest)"
METRICS: dict[str, dict[str, Any]] = {
    "revenue_growth_yoy_fy": {
        "name": "Revenue growth, fiscal year over prior fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "Revenue of fiscal year t divided by revenue of fiscal year t-1, minus 1; both years "
        "from the basis 10-K",
        "inputs": [("rev_t", "revenue", "fy(t)"), ("rev_prev", "revenue", "fy(t-1)")],
        "expression": {
            "op": "sub",
            "args": [{"op": "div", "args": ["rev_t", "rev_prev"]}, {"op": "const", "value": "1"}],
        },
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive", "same_tag_across_periods_preferred"],
    },
    "gross_margin_fy": {
        "name": "Gross margin, fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "(Revenue - cost of revenue) / revenue for fiscal year t; reported GrossProfit used only "
        "as a cross-check",
        "inputs": [("revenue", "revenue", "fy(t)"), ("cost", "cost_of_revenue", "fy(t)")],
        "expression": {"op": "div", "args": [{"op": "sub", "args": ["revenue", "cost"]}, "revenue"]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
        "cross_checks": [{"group": "gross_profit", "tolerance_ratio": "0.005", "warning": "GROSS_PROFIT_MISMATCH"}],
    },
    "operating_margin_fy": {
        "name": "Operating margin, fiscal year (operating-income based)",
        "formula_version": "1",
        "basis": "FY",
        "definition": "OperatingIncomeLoss / Revenue for the same fiscal year, both from the basis filing",
        "inputs": [("op_income", "operating_income", "fy(t)"), ("revenue", "revenue", "fy(t)")],
        "expression": {"op": "div", "args": ["op_income", "revenue"]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
        "not_equivalent_to": ["EBIT margin — CII does not define EBIT as operating income"],
    },
    "current_ratio": {
        "name": "Current ratio",
        "formula_version": "1",
        "basis": "INSTANT",
        "definition": "AssetsCurrent / LiabilitiesCurrent at the latest balance-sheet date",
        "inputs": [("ca", "current_assets", _I), ("cl", "current_liabilities", _I)],
        "expression": {"op": "div", "args": ["ca", "cl"]},
        "output": {"unit": "ratio", "display": "ratio", "decimals": 2},
        "constraints": ["denominator_positive"],
    },
    "total_debt_v1": {
        "name": "Total debt (reported borrowings, definition v1)",
        "formula_version": "1",
        "basis": "INSTANT",
        "definition": "LTD_total + ShortTermBorrowings + CommercialPaper (CommercialPaper only if "
        "ShortTermBorrowings is absent), where LTD_total = LongTermDebt if reported, else "
        "LongTermDebtNoncurrent + LongTermDebtCurrent. Excludes operating and finance lease liabilities. Debt "
        "is NOT total liabilities.",
        "inputs": [
            ("ltd_total", "long_term_debt_total", _I, True),
            ("ltd_noncurrent", "long_term_debt_noncurrent", _I, True),
            ("ltd_current", "long_term_debt_current", _I, True),
            ("stb", "short_term_borrowings", _I, True),
            ("cp", "commercial_paper", _I, True),
        ],
        "expression": {"op": "rule", "name": "debt_v1_rule"},
        "output": {"unit": "USD", "display": "currency_millions", "decimals": 1},
        "warnings_on": ["DEBT_COMPONENTS_PARTIAL"],
        "not_equivalent_to": ["total liabilities (us-gaap:Liabilities)"],
    },
    "debt_to_equity_v1": {
        "name": "Debt-to-equity (debt definition v1, parent equity)",
        "formula_version": "1",
        "basis": "INSTANT",
        "definition": "total_debt_v1 / StockholdersEquity (attributable to parent) at the latest balance-sheet date",
        "inputs": [("debt", "metric:total_debt_v1", _I), ("equity", "stockholders_equity", _I)],
        "expression": {"op": "div", "args": ["debt", "equity"]},
        "output": {"unit": "ratio", "display": "ratio", "decimals": 2},
        "constraints": ["denominator_positive"],
    },
    "operating_cash_flow_margin_fy": {
        "name": "Operating cash-flow margin, fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "NetCashProvidedByUsedInOperatingActivities / Revenue for fiscal year t",
        "inputs": [("ocf", "operating_cash_flow", "fy(t)"), ("revenue", "revenue", "fy(t)")],
        "expression": {"op": "div", "args": ["ocf", "revenue"]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
    },
    "ebitda_oi_plus_da_v1": {
        "name": "EBITDA, calculated (operating income + depreciation and amortization), fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "OperatingIncomeLoss + depreciation, depletion and amortization (cash-flow statement "
        "tag) for fiscal year t",
        "inputs": [("op_income", "operating_income", "fy(t)"), ("da", "d_and_a", "fy(t)")],
        "expression": {"op": "add", "args": ["op_income", "da"]},
        "output": {"unit": "USD", "display": "currency_millions", "decimals": 1},
        "always_warn": ["CALCULATED_NOT_ADJUSTED"],
        "not_equivalent_to": [
            "issuer-reported adjusted EBITDA (non-GAAP)",
            "EBIT plus D&A where EBIT includes non-operating items",
        ],
    },
    "revenue_growth_yoy_quarter": {
        "name": "Revenue growth, latest quarter vs same quarter prior year",
        "formula_version": "1",
        "basis": "Q",
        "definition": "Three-month revenue of the latest 10-Q quarter divided by the same quarter of the prior "
        "year (comparative in the same 10-Q), minus 1",
        "inputs": [("rev_q", "revenue", "q(t)"), ("rev_q_prev", "revenue", "q(t-4)")],
        "expression": {
            "op": "sub",
            "args": [{"op": "div", "args": ["rev_q", "rev_q_prev"]}, {"op": "const", "value": "1"}],
        },
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive", "three_month_duration", "q4_not_supported"],
    },
    "free_cash_flow_v1": {
        "name": "Free cash flow (operating cash flow minus capital expenditures), fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "NetCashProvidedByUsedInOperatingActivities - PaymentsToAcquirePropertyPlantAndEquipment "
        "for fiscal year t",
        "inputs": [("ocf", "operating_cash_flow", "fy(t)"), ("capex", "capex", "fy(t)")],
        "expression": {"op": "sub", "args": ["ocf", "capex"]},
        "output": {"unit": "USD", "display": "currency_millions", "decimals": 1},
        "not_equivalent_to": ["operating cash flow"],
    },
    "return_on_assets_avg_fy": {
        "name": "Return on average assets, fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "NetIncomeLoss of fiscal year t / average of total assets at the ends of fiscal years t "
        "and t-1 (both from the basis 10-K)",
        "inputs": [
            ("ni", "net_income", "fy(t)"),
            ("assets_t", "total_assets", "inst(fy_end t)"),
            ("assets_prev", "total_assets", "inst(fy_end t-1)"),
        ],
        "expression": {"op": "div", "args": ["ni", {"op": "avg", "args": ["assets_t", "assets_prev"]}]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
    },
    "net_profit_margin_fy": {
        "name": "Net profit margin, fiscal year (net income attributable to parent)",
        "formula_version": "1",
        "basis": "FY",
        "definition": "NetIncomeLoss (attributable to parent) / Revenue for fiscal year t",
        "inputs": [("ni", "net_income", "fy(t)"), ("revenue", "revenue", "fy(t)")],
        "expression": {"op": "div", "args": ["ni", "revenue"]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
    },
    "working_capital": {
        "name": "Working capital",
        "formula_version": "1",
        "basis": "INSTANT",
        "definition": "AssetsCurrent - LiabilitiesCurrent at the latest balance-sheet date",
        "inputs": [("ca", "current_assets", _I), ("cl", "current_liabilities", _I)],
        "expression": {"op": "sub", "args": ["ca", "cl"]},
        "output": {"unit": "USD", "display": "currency_millions", "decimals": 1},
    },
    "interest_coverage_oi_v1": {
        "name": "Interest coverage (operating income / interest expense), fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "OperatingIncomeLoss / interest expense (first tag present in the interest_expense group, "
        "recorded in the trace) for fiscal year t",
        "inputs": [("op_income", "operating_income", "fy(t)"), ("interest", "interest_expense", "fy(t)")],
        "expression": {"op": "div", "args": ["op_income", "interest"]},
        "output": {"unit": "ratio", "display": "ratio", "decimals": 1},
        "constraints": ["denominator_positive"],
        "not_equivalent_to": ["EBIT / interest expense"],
    },
    "operating_income_growth_yoy_fy": {
        "name": "Operating income growth, fiscal year over prior fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "OperatingIncomeLoss of fiscal year t / OperatingIncomeLoss of fiscal year t-1, minus 1; "
        "both from the basis 10-K",
        "inputs": [("oi_t", "operating_income", "fy(t)"), ("oi_prev", "operating_income", "fy(t-1)")],
        "expression": {
            "op": "sub",
            "args": [{"op": "div", "args": ["oi_t", "oi_prev"]}, {"op": "const", "value": "1"}],
        },
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
        "constraints": ["denominator_positive"],
    },
    "cash_conversion_fy": {
        "name": "Cash conversion (operating cash flow / net income), fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "NetCashProvidedByUsedInOperatingActivities / NetIncomeLoss for fiscal year t; not "
        "meaningful when net income <= 0",
        "inputs": [("ocf", "operating_cash_flow", "fy(t)"), ("ni", "net_income", "fy(t)")],
        "expression": {"op": "div", "args": ["ocf", "ni"]},
        "output": {"unit": "ratio", "display": "ratio", "decimals": 2},
        "constraints": ["denominator_positive"],
    },
    "capex_fy": {
        "name": "Capital expenditures (reported), fiscal year",
        "formula_version": "1",
        "basis": "FY",
        "definition": "PaymentsToAcquirePropertyPlantAndEquipment as reported for fiscal year t (no arithmetic)",
        "inputs": [("capex", "capex", "fy(t)")],
        "expression": {"op": "identity", "args": ["capex"]},
        "output": {"unit": "USD", "display": "currency_millions", "decimals": 1},
    },
}

KEYWORD_MAP: dict[str, list[str]] = {
    "revenue_growth_yoy_fy": ["revenue growth", "sales growth"],
    "revenue_growth_yoy_quarter": ["comparable quarter", "quarter revenue growth", "same quarter"],
    "gross_margin_fy": ["gross margin"],
    "operating_margin_fy": ["operating margin"],
    "current_ratio": ["current ratio"],
    "debt_to_equity_v1": ["debt-to-equity", "debt to equity", "leverage"],
    "operating_cash_flow_margin_fy": ["operating cash-flow margin", "operating cash flow margin"],
    "ebitda_oi_plus_da_v1": ["ebitda"],
    "free_cash_flow_v1": ["free cash flow"],
    "return_on_assets_avg_fy": ["return on assets", "roa"],
    "net_profit_margin_fy": ["net profit margin", "net margin"],
    "working_capital": ["working capital"],
    "interest_coverage_oi_v1": ["interest coverage"],
    "operating_income_growth_yoy_fy": ["operating income growth"],
    "cash_conversion_fy": ["cash conversion"],
    "capex_fy": ["capital expenditure", "capex"],
}

FORMULA_TEXT: dict[str, str] = {
    "revenue_growth_yoy_fy": "rev_t ÷ rev_prev − 1",
    "gross_margin_fy": "(revenue − cost) ÷ revenue",
    "operating_margin_fy": "op_income ÷ revenue",
    "current_ratio": "ca ÷ cl",
    "total_debt_v1": "LTD_total + stb + cp (cp only if stb absent)",
    "debt_to_equity_v1": "total_debt_v1 ÷ equity",
    "operating_cash_flow_margin_fy": "ocf ÷ revenue",
    "ebitda_oi_plus_da_v1": "op_income + da",
    "revenue_growth_yoy_quarter": "rev_q ÷ rev_q_prev − 1",
    "free_cash_flow_v1": "ocf − capex",
    "return_on_assets_avg_fy": "ni ÷ avg(assets_t, assets_prev)",
    "net_profit_margin_fy": "ni ÷ revenue",
    "working_capital": "ca − cl",
    "interest_coverage_oi_v1": "op_income ÷ interest",
    "operating_income_growth_yoy_fy": "oi_t ÷ oi_prev − 1",
    "cash_conversion_fy": "ocf ÷ ni",
    "capex_fy": "capex (as reported)",
}


def match_metrics(text: str) -> list[str]:
    """Metric ids whose keywords occur in `text` (longest phrases first, no double counting)."""
    low = f" {text.lower()} "
    found: list[str] = []
    pairs = sorted(((kw, mid) for mid, kws in KEYWORD_MAP.items() for kw in kws), key=lambda p: -len(p[0]))
    for kw, mid in pairs:
        needle = f" {kw} " if len(kw) <= 4 else kw
        if needle in low.replace("?", " ").replace(",", " ").replace(".", " ") and mid not in found:
            found.append(mid)
            low = low.replace(kw, " ")
    return found


def _canonical(obj: Any) -> str:
    def default(o: Any) -> str:
        if isinstance(o, Decimal | date | datetime):
            return str(o)
        raise TypeError(type(o))

    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=default)


def _sha(obj: Any) -> str:
    return hashlib.sha256(_canonical(obj).encode()).hexdigest()


def format_value(raw: Decimal | None, display: str, decimals: int) -> str | None:
    if raw is None:
        return None
    q = Decimal(1).scaleb(-decimals)
    if display == "percent":
        return f"{(raw * 100).quantize(q, rounding=ROUND_HALF_UP)}%".replace("-", "−")
    if display == "ratio":
        return f"{raw.quantize(q, rounding=ROUND_HALF_UP)}×".replace("-", "−")
    if display == "currency_millions":
        v = (raw / Decimal(1_000_000)).quantize(q, rounding=ROUND_HALF_UP)
        sign = "−" if v < 0 else ""
        return f"{sign}${abs(v):,} million"
    return f"${raw.quantize(q, rounding=ROUND_HALF_UP):,}"


# ---------------------------------------------------------------------------------------------------
# Period resolution
# ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ResolvedPeriod:
    basis: PeriodBasis
    label: str
    fy: int | None
    q: int | None
    start: date | None
    end: date
    instant: date | None


class PeriodError(Exception):
    pass


def _require_fy(rp: ResolvedPeriod) -> None:
    if rp.fy is None:
        raise PeriodError("A fiscal-year based input needs a fiscal-year period.")


def _latest_10q(filings: tuple[DemoFiling, ...]) -> DemoFiling | None:
    return max((f for f in filings if f.form == "10-Q"), key=lambda f: f.filing_date, default=None)


def _instants(facts: IssuerFacts) -> list[date]:
    return sorted({k.instant for k in facts.values if k.kind == "I" and k.instant is not None})


def resolve_period(ds: DemoDataset, iss: DemoIssuer, basis: str, spec: PeriodSpec) -> ResolvedPeriod:
    from .dataset import fy_start, quarter_end, quarter_start

    facts = ds.facts[iss.issuer_id]
    filings = ds.filings[iss.issuer_id]
    if basis == "FY":
        if spec.kind == "latest_fy":
            fy = iss.latest_fy
        elif spec.kind == "fiscal_year" and spec.fiscal_year:
            fy = spec.fiscal_year
        else:
            raise PeriodError("This metric is defined for fiscal years; choose 'Latest fiscal year' or a fiscal year.")
        return ResolvedPeriod(PeriodBasis.FY, f"FY{fy}", fy, None, fy_start(iss, fy), fy_end(iss, fy), None)
    if basis == "Q":
        if spec.kind == "latest_quarter":
            f = _latest_10q(filings)
            if f is None or f.fiscal_year is None or f.fiscal_quarter is None:
                raise PeriodError("No quarterly report is available for this issuer.")
            fy, q = f.fiscal_year, f.fiscal_quarter
        elif spec.kind == "fiscal_quarter" and spec.fiscal_year and spec.fiscal_quarter:
            fy, q = spec.fiscal_year, spec.fiscal_quarter
        else:
            raise PeriodError("This metric is defined for quarters; choose 'Latest quarter'.")
        return ResolvedPeriod(
            PeriodBasis.Q, f"Q{q} FY{fy}", fy, q, quarter_start(iss, fy, q), quarter_end(iss, fy, q), None
        )
    # INSTANT
    instants = _instants(facts)
    if not instants:
        raise PeriodError("No balance-sheet values are available for this issuer.")
    if spec.kind in ("latest_instant", "latest_quarter", "latest_fy"):
        # 'inst(latest)': the latest balance-sheet date among the latest 10-Q and 10-K (metric spec).
        inst = instants[-1]
    elif spec.kind == "fiscal_year" and spec.fiscal_year:
        inst = fy_end(iss, spec.fiscal_year)
    elif spec.kind == "as_of" and spec.as_of:
        eligible = [d for d in instants if d <= spec.as_of]
        if not eligible:
            raise PeriodError(f"No balance sheet dated on or before {spec.as_of.isoformat()}.")
        inst = eligible[-1]
    else:
        raise PeriodError("Unsupported period for a balance-sheet metric.")
    return ResolvedPeriod(PeriodBasis.INSTANT, f"As of {inst.isoformat()}", None, None, None, inst, inst)


# ---------------------------------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------------------------------
@dataclass
class _Ctx:
    values: dict[str, Decimal | None]
    steps: list[CalcStep] = field(default_factory=list)
    nonpositive_denominator: bool = False


def _eval(node: Any, ctx: _Ctx) -> tuple[Decimal | None, str]:
    if isinstance(node, str):
        return ctx.values.get(node), node
    op = node["op"]
    if op == "const":
        return Decimal(node["value"]), node["value"]
    evaluated = [_eval(a, ctx) for a in node["args"]]
    vals = [v for v, _ in evaluated]
    labels = [lbl for _, lbl in evaluated]
    result: Decimal | None
    if any(v is None for v in vals):
        result = None
    elif op == "add":
        result = sum(vals, Decimal(0))  # type: ignore[arg-type]
    elif op == "sub":
        result = vals[0] - vals[1]  # type: ignore[operator]
    elif op == "mul":
        result = vals[0] * vals[1]  # type: ignore[operator]
    elif op == "div":
        if vals[1] <= 0:  # type: ignore[operator]
            ctx.nonpositive_denominator = True
            result = None
        else:
            result = vals[0] / vals[1]  # type: ignore[operator]
    elif op == "avg":
        result = sum(vals, Decimal(0)) / len(vals)  # type: ignore[arg-type]
    elif op == "neg":
        result = -vals[0]  # type: ignore[operator]
    elif op == "identity":
        result = vals[0]
    else:  # pragma: no cover - guarded by METRICS
        raise ValueError(op)
    label = f"step{len(ctx.steps) + 1}"
    ctx.steps.append(CalcStep(op=op, operands=labels, result=result))
    return result, label


@dataclass
class CalcOutcome:
    result: CalculationResult
    facts_used: list[FinancialFact]


class DemoCalculator:
    def __init__(self, ds: DemoDataset, clock: Callable[[], datetime]) -> None:
        self._ds = ds
        self._clock = clock

    def _fact_key(self, iss: DemoIssuer, group: str, period_expr: str, rp: ResolvedPeriod) -> FactKey | None:
        facts = self._ds.facts[iss.issuer_id]
        if period_expr.startswith("fy("):
            _require_fy(rp)
            return FactKey(group, "FY", rp.fy - (1 if "t-1" in period_expr else 0))
        if period_expr.startswith("q("):
            _require_fy(rp)
            return FactKey(group, "Q", rp.fy - (1 if "t-4" in period_expr else 0), q=rp.q)
        if period_expr == "inst(latest)":
            target = rp.instant or rp.end
        elif period_expr == "inst(fy_end t)":
            _require_fy(rp)
            target = fy_end(iss, rp.fy)
        elif period_expr == "inst(fy_end t-1)":
            _require_fy(rp)
            target = fy_end(iss, rp.fy - 1)
        else:  # pragma: no cover
            raise ValueError(period_expr)
        return next((k for k in facts.values if k.group == group and k.kind == "I" and k.instant == target), None)

    def calculate(
        self, metric_id: str, iss: DemoIssuer, spec: PeriodSpec, policy: FactSelectionPolicy | None = None
    ) -> CalculationResult:
        m = METRICS[metric_id]
        ds = self._ds
        facts = ds.facts[iss.issuer_id]
        out_rule = m["output"]
        rounding = RoundingRule(display=out_rule["display"], decimals=out_rule["decimals"], mode="ROUND_HALF_UP")
        policy = policy or (
            FactSelectionPolicy.LATEST_QUARTERLY_REPORT_BASIS
            if m["basis"] in ("Q", "INSTANT")
            else FactSelectionPolicy.LATEST_ANNUAL_REPORT_BASIS
        )
        warnings: list[DataWarning] = []
        try:
            rp = resolve_period(ds, iss, m["basis"], spec)
        except PeriodError as exc:
            return self._not_computable(metric_id, iss, m, rounding, policy, str(exc), spec)

        inputs: list[CalcInput] = []
        values: dict[str, Decimal | None] = {}
        used: list[FinancialFact] = []
        citations: dict[str, FilingRef] = {}
        missing: list[str] = []
        recast = False
        tags_by_group: dict[str, set[str]] = {}
        for spec_in in m["inputs"]:
            role, group, period_expr = spec_in[0], spec_in[1], spec_in[2]
            optional = len(spec_in) > 3 and spec_in[3]
            if group.startswith("metric:"):
                sub_id = group.split(":", 1)[1]
                sub = self.calculate(sub_id, iss, spec, policy)
                values[role] = sub.value
                inputs.append(
                    CalcInput(
                        role=role,
                        concept_group=None,
                        fact=None,
                        input_metric_id=sub_id,
                        input_calc_key=sub.calc_key,
                        candidates_considered=0,
                        selection_reason=f"output of {sub_id} ({sub.status.value})",
                        sec_filing_url=None,
                    )
                )
                warnings.extend(w for w in sub.warnings if w.code != WarningCode.FACTS_MISSING)
                for c in sub.citations:
                    citations[c.accession_number] = c
                if sub.value is None:
                    missing.append(role)
                continue
            key = self._fact_key(iss, group, period_expr, rp)
            fact = build_fact(iss, facts, key) if key else None
            values[role] = fact.value_numeric if fact else None
            basis_filing = facts.basis.get(key) if key else None
            if fact is None and not optional:
                missing.append(role)
            if fact is not None and key is not None:
                used.append(fact)
                tags_by_group.setdefault(group, set()).add(fact.tag)
                if key in facts.recast:
                    recast = True
                if basis_filing is not None:
                    citations[basis_filing.accession] = basis_filing.ref()
            inputs.append(
                CalcInput(
                    role=role,
                    concept_group=group,
                    fact=fact,
                    candidates_considered=(2 if key in facts.recast else 1) if fact else 0,
                    selection_reason="basis_filing" if fact else "missing",
                    sec_filing_url=basis_filing.index_url() if basis_filing else None,
                )
            )

        ctx = _Ctx(values=values)
        status = CalcStatus.OK
        raw: Decimal | None
        with localcontext() as lc:
            lc.prec = 34
            if m["expression"]["op"] == "rule":
                raw = self._debt_rule(values, ctx, warnings, iss)
                if raw is None:
                    missing = (
                        [r for r in values if values[r] is None] if all(v is None for v in values.values()) else []
                    )
            else:
                raw, _ = _eval(m["expression"], ctx)

        for group, tags in tags_by_group.items():
            if len(tags) > 1:
                warnings.append(
                    warning(WarningCode.TAG_SWITCH, issuer_id=iss.issuer_id, tag=" → ".join(sorted(tags)), group=group)
                )
        if recast:
            warnings.append(
                warning(WarningCode.RECAST_VALUES, issuer_id=iss.issuer_id, policy=policy.value.replace("_", " "))
            )
            warnings.append(warning(WarningCode.AMENDMENT_EVIDENCE, issuer_id=iss.issuer_id, form="10-K/A"))
        if raw is not None:
            for code in m.get("always_warn", []):
                warnings.append(warning(WarningCode(code), issuer_id=iss.issuer_id))
        for check in m.get("cross_checks", []):
            reported = build_fact(iss, facts, FactKey(check["group"], "FY", rp.fy)) if rp.fy else None
            rev, cost = values.get("revenue"), values.get("cost")
            if reported is not None and rev is not None and cost is not None and reported.value_numeric:
                diff = abs((rev - cost) - reported.value_numeric) / abs(reported.value_numeric)
                if diff > Decimal(check["tolerance_ratio"]):
                    warnings.append(
                        warning(
                            WarningCode(check["warning"]),
                            issuer_id=iss.issuer_id,
                            reported=str(reported.value_numeric),
                            computed=str(rev - cost),
                        )
                    )

        if missing:
            status = CalcStatus.NOT_COMPUTABLE
            warnings.insert(0, warning(WarningCode.FACTS_MISSING, issuer_id=iss.issuer_id, missing=", ".join(missing)))
            raw = None
        elif ctx.nonpositive_denominator:
            status = CalcStatus.NOT_MEANINGFUL
            warnings.insert(0, warning(WarningCode.NEGATIVE_DENOMINATOR, issuer_id=iss.issuer_id))
            raw = None
        elif warnings:
            status = CalcStatus.OK_WITH_WARNINGS
        warnings = _dedupe(warnings)

        display = format_value(raw, rounding.display, rounding.decimals)
        calc_key = _sha(
            {
                "metric_id": metric_id,
                "formula_version": m["formula_version"],
                "engine_version": ENGINE_VERSION,
                "selection_policy": policy.value,
                "inputs": [[i.role, str(i.fact.fact_id) if i.fact else (i.input_calc_key or None)] for i in inputs],
                "params": {},
            }
        )
        trace = CalculationTrace(
            metric_id=metric_id,
            formula_version=m["formula_version"],
            definition_hash=_sha(m),
            engine_version=ENGINE_VERSION,
            period_label=rp.label,
            period_start=rp.start,
            period_end=rp.end,
            selection_policy=policy,
            inputs=inputs,
            steps=ctx.steps,
            raw_value=raw,
            rounding=rounding,
            display_value=display,
            warnings=warnings,
            computed_at=self._clock(),
        )
        return CalculationResult(
            calc_id=uuid5(NS_CII, "calc:" + calc_key),
            calc_key=calc_key,
            metric_id=metric_id,
            issuer_id=iss.issuer_id,
            period_basis=rp.basis,
            period_label=rp.label,
            value=raw,
            unit=out_rule["unit"],
            status=status,
            warnings=warnings,
            trace=trace,
            citations=sorted(citations.values(), key=lambda c: c.filing_date, reverse=True),
        )

    def _debt_rule(
        self, v: dict[str, Decimal | None], ctx: _Ctx, warnings: list[DataWarning], iss: DemoIssuer
    ) -> Decimal | None:
        ltd = v.get("ltd_total")
        partial = False
        if ltd is None:
            nc, cur = v.get("ltd_noncurrent"), v.get("ltd_current")
            if nc is None and cur is None:
                ltd = None
            else:
                partial = nc is None or cur is None
                ltd = (nc or Decimal(0)) + (cur or Decimal(0))
        stb, cp = v.get("stb"), v.get("cp")
        short = stb if stb is not None else cp
        if ltd is None and short is None:
            ctx.steps.append(CalcStep(op="rule", operands=[], result=None, rule_name="debt_v1_rule"))
            return None
        total = (ltd or Decimal(0)) + (short or Decimal(0))
        ctx.steps.append(
            CalcStep(
                op="rule", operands=[k for k, x in v.items() if x is not None], result=total, rule_name="debt_v1_rule"
            )
        )
        if partial:
            warnings.append(warning(WarningCode.DEBT_COMPONENTS_PARTIAL, issuer_id=iss.issuer_id))
        return total

    def _not_computable(
        self,
        metric_id: str,
        iss: DemoIssuer,
        m: dict[str, Any],
        rounding: RoundingRule,
        policy: FactSelectionPolicy,
        reason: str,
        spec: PeriodSpec,
    ) -> CalculationResult:
        w = [warning(WarningCode.FACTS_MISSING, issuer_id=iss.issuer_id, missing="period", reason=reason)]
        end = fy_end(iss, iss.latest_fy)
        calc_key = _sha(
            {"metric_id": metric_id, "issuer": iss.cik, "spec": spec.model_dump(mode="json"), "reason": reason}
        )
        basis = {"FY": PeriodBasis.FY, "Q": PeriodBasis.Q}.get(m["basis"], PeriodBasis.INSTANT)
        trace = CalculationTrace(
            metric_id=metric_id,
            formula_version=m["formula_version"],
            definition_hash=_sha(m),
            engine_version=ENGINE_VERSION,
            period_label="—",
            period_start=None,
            period_end=end,
            selection_policy=policy,
            inputs=[],
            steps=[],
            raw_value=None,
            rounding=rounding,
            display_value=None,
            warnings=w,
            computed_at=self._clock(),
        )
        return CalculationResult(
            calc_id=uuid5(NS_CII, "calc:" + calc_key),
            calc_key=calc_key,
            metric_id=metric_id,
            issuer_id=iss.issuer_id,
            period_basis=basis,
            period_label="—",
            value=None,
            unit=m["output"]["unit"],
            status=CalcStatus.NOT_COMPUTABLE,
            warnings=w,
            trace=trace,
            citations=[],
        )


def _dedupe(ws: list[DataWarning]) -> list[DataWarning]:
    seen: set[tuple[str, str]] = set()
    out = []
    for w in ws:
        k = (w.code.value, w.message)
        if k not in seen:
            seen.add(k)
            out.append(w)
    return out
