"""Reconcile the finance engine's results with SEC source data (Fix 5: financial accuracy).

For each company and fiscal year this tool

1. computes every metric through the application's own path (``FinanceAppService.calculate``,
   the code behind the Financial analysis page and the comparison endpoint);
2. downloads the company's Company Facts JSON from data.sec.gov **independently** (plain JSON,
   no CII parsing) and checks every input fact the engine used: same tag, unit, period and
   accession, same value -- and whether SEC reports a different value for the same period in
   another filing (restatement / conflicting context);
3. recomputes each metric from the SEC values with the metric's own formula and compares;
4. cross-checks revenue independently: the engine's chosen revenue against the value of each
   common revenue tag that SEC reports for the same fiscal-year period.

Usage (needs a database with the issuers' Company Facts loaded, e.g. a local bootstrap run)::

    python tools/reconcile_financials.py --db <database> --cik 0001751788 --cik 0000915389 \
        --out docs/verification/financial_reconciliation.json

It reads only; it never writes to SEC or to any CII store except calculation_result rows that
the engine records for every calculation it performs.
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

METRICS = (
    "revenue_fy",
    "cost_of_revenue_fy",
    "gross_profit_fy",
    "operating_income_fy",
    "net_income_fy",
    "total_assets",
    "total_liabilities",
    "operating_cash_flow_fy",
    "capex_fy",
    "free_cash_flow_v1",
    "revenue_growth_yoy_fy",
    "operating_income_growth_yoy_fy",
    "gross_margin_fy",
    "operating_margin_fy",
    "net_profit_margin_fy",
    "operating_cash_flow_margin_fy",
    "current_ratio",
    "working_capital",
    "return_on_assets_avg_fy",
    "cash_conversion_fy",
)
REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
TOLERANCE = Decimal("1e-9")


@dataclass
class SecFacts:
    doc: dict[str, Any]

    def entries(self, taxonomy: str, tag: str, unit: str) -> list[dict[str, Any]]:
        concept = self.doc.get("facts", {}).get(taxonomy, {}).get(tag, {})
        return list(concept.get("units", {}).get(unit, []))

    def matching(
        self, taxonomy: str, tag: str, unit: str, start: str | None, end: str
    ) -> list[dict[str, Any]]:
        return [
            e
            for e in self.entries(taxonomy, tag, unit)
            if e.get("end") == end and (e.get("start") == start)
        ]


def fetch_companyfacts(cik: str, user_agent: str) -> SecFacts:
    ca = os.environ.get("SSL_CERT_FILE") or "/root/.ccr/ca-bundle.crt"
    context = ssl.create_default_context(cafile=ca) if Path(ca).exists() else True
    proxy = os.environ.get("HTTPS_PROXY")
    with httpx.Client(proxy=proxy, verify=context, timeout=60) as client:
        response = client.get(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
            headers={"User-Agent": user_agent},
        )
        response.raise_for_status()
        return SecFacts(response.json())


def _recompute(steps: list[dict[str, Any]], inputs: dict[str, Decimal]) -> Decimal | None:
    """Recompute from the SEC input values with the engine's recorded step operations.

    Operands are input roles, literal numbers, or ``#n`` (the result of step n, 1-based).
    """
    results: list[Decimal] = []

    def operand(name: str) -> Decimal | None:
        if name.startswith("#") and name[1:].isdigit():
            index = int(name[1:]) - 1
            return results[index] if 0 <= index < len(results) else None
        if name in inputs:
            return inputs[name]
        return Decimal(name) if _is_number(name) else None

    for step in steps:
        values = [operand(o) for o in step["operands"]]
        if any(v is None for v in values):
            return None
        a = [v for v in values if v is not None]
        last: Decimal | None
        match step["op"]:
            case "identity" | "const":
                last = a[0]
            case "add":
                last = sum(a, Decimal(0))
            case "sub":
                last = a[0] - a[1]
            case "mul":
                last = a[0] * a[1]
            case "div":
                last = a[0] / a[1] if a[1] != 0 else None
            case "avg":
                last = sum(a, Decimal(0)) / len(a)
            case _:
                return None
        if last is None:
            return None
        results.append(last)
    return results[-1] if results else None


def _evaluate(node: Any, inputs: dict[str, Decimal]) -> Decimal | None:
    """Evaluate a catalogue ``ExpressionNode`` (or a role name) over SEC input values."""
    if isinstance(node, str):
        return inputs.get(node, Decimal(node) if _is_number(node) else None)
    op = node.op
    if op == "const":
        return Decimal(str(node.value))
    if op == "rule":
        return None  # rule-based metrics (total_debt_v1) are checked through their inputs only
    args = [_evaluate(a, inputs) for a in node.args]
    if any(a is None for a in args):
        return None
    a = [x for x in args if x is not None]
    if op == "identity":
        return a[0]
    if op == "add":
        return sum(a, Decimal(0))
    if op == "sub":
        return a[0] - a[1]
    if op == "mul":
        return a[0] * a[1]
    if op == "div":
        return a[0] / a[1] if a[1] != 0 else None
    if op == "avg":
        return sum(a, Decimal(0)) / len(a)
    return None


def _is_number(text: str) -> bool:
    try:
        Decimal(text)
    except Exception:  # noqa: BLE001
        return False
    return True


def reconcile(app: Any, cik: str, years: list[int], sec: SecFacts) -> list[dict[str, Any]]:
    from cii.contracts.calc import PeriodSpec

    rows: list[dict[str, Any]] = []
    for year in years:
        for metric in METRICS:
            try:
                result = app.finance.calculate(cik, [metric], PeriodSpec(kind="fiscal_year", fiscal_year=year))[0]
            except Exception as exc:  # noqa: BLE001 - recorded, never hidden
                rows.append(
                    {"cik": cik, "year": year, "metric": metric, "status": "error", "error": type(exc).__name__,
                     "error_detail": str(getattr(exc, "user_message", "") or exc)[:200], "inputs": [], "value": None}
                )
                continue
            trace = result.trace
            inputs: list[dict[str, Any]] = []
            sec_values: dict[str, Decimal] = {}
            source_ok = True
            for item in trace.inputs:
                fact = item.fact
                if fact is None:
                    inputs.append({"role": item.role, "fact": None, "reason": item.selection_reason})
                    continue
                start = fact.period_start.isoformat() if fact.period_start else None
                matches = sec.matching(fact.taxonomy, fact.tag, fact.unit, start, fact.period_end.isoformat())
                same_accession = [m for m in matches if m.get("accn") == fact.accession_number]
                sec_value = Decimal(str(same_accession[0]["val"])) if same_accession else None
                distinct = sorted({str(Decimal(str(m["val"]))) for m in matches})
                agrees = sec_value is not None and sec_value == fact.value_numeric
                source_ok = source_ok and agrees
                if sec_value is not None:
                    sec_values[item.role] = sec_value
                inputs.append(
                    {
                        "role": item.role,
                        "tag": f"{fact.taxonomy}:{fact.tag}",
                        "unit": fact.unit,
                        "period": f"{start or ''}..{fact.period_end.isoformat()}",
                        "accession": fact.accession_number,
                        "form": fact.form,
                        "engine_value": str(fact.value_numeric),
                        "sec_value": str(sec_value) if sec_value is not None else None,
                        "agrees": agrees,
                        "values_reported_for_period": distinct,
                        "sec_filing_url": item.sec_filing_url,
                    }
                )
            steps = [s.model_dump(mode="json") for s in trace.steps]
            definition = app.metrics.get(metric)
            recomputed = _evaluate(definition.expression, sec_values)
            raw = trace.raw_value
            calc_ok = (
                raw is not None and recomputed is not None and abs(raw - recomputed) <= TOLERANCE * max(Decimal(1), abs(raw))
            )
            rows.append(
                {
                    "cik": cik,
                    "year": year,
                    "metric": metric,
                    "status": result.status.value,
                    "period": f"{trace.period_label} ({trace.period_start}..{trace.period_end})",
                    "value": str(result.value) if result.value is not None else None,
                    "raw_value": str(raw) if raw is not None else None,
                    "unit": result.unit,
                    "reasons": [r.value for r in result.reasons],
                    "inputs": inputs,
                    "source_reconciles": source_ok and bool(sec_values),
                    "recomputed_from_sec": str(recomputed) if recomputed is not None else None,
                    "calculation_reconciles": calc_ok,
                    "steps": steps,
                }
            )
    return rows


def revenue_crosscheck(rows: list[dict[str, Any]], sec: SecFacts) -> list[dict[str, Any]]:
    """Every common revenue tag SEC reports for the engine's revenue period, from 10-K filings."""
    out: list[dict[str, Any]] = []
    for row in rows:
        if row["metric"] != "revenue_fy" or not row.get("inputs") or not row["inputs"][0].get("period"):
            continue
        start, end = row["inputs"][0]["period"].split("..")
        reported: dict[str, list[str]] = {}
        for tag in REVENUE_TAGS:
            values = sorted(
                {
                    str(Decimal(str(e["val"])))
                    for e in sec.matching("us-gaap", tag, "USD", start or None, end)
                    if str(e.get("form", "")).startswith("10-K")
                }
            )
            if values:
                reported[tag] = values
        out.append({"cik": row["cik"], "year": row["year"], "engine_revenue": row["value"], "engine_tag": row["inputs"][0].get("tag"), "sec_revenue_tags": reported})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, help="local PostgreSQL database name (harness)")
    parser.add_argument("--cik", action="append", required=True)
    parser.add_argument("--years", default="2025,2024")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    from sqlalchemy.engine import make_url

    from cii.app_services.catalogue import FinanceAppService
    from cii.app_services.composition import Overrides, build_application
    from cii.config import Settings
    from cii.platform.db import DatabaseConfig, SqlAlchemyDatabase
    from tests.integration import pg

    url = make_url("postgresql://postgres@127.0.0.1:5432/postgres").set(drivername="postgresql+psycopg")
    engine = pg.PgDatabase(name=args.db, superuser_url=url).engine("cii_app")
    database = SqlAlchemyDatabase(
        DatabaseConfig(url="postgresql://cii_app:x@db.invalid.example:5432/postgres"),
        engine_factory=lambda *a, **k: engine,
    )
    # SEC fair access: the operator's contact details, from the same variables the application uses.
    org = os.environ.get("CII_SEC_USER_AGENT_ORG", "cii-reconciliation")
    email = os.environ.get("CII_SEC_USER_AGENT_EMAIL", "").strip()
    if not email:
        raise SystemExit("set CII_SEC_USER_AGENT_EMAIL (the SEC fair-access contact) before running this tool")
    env = {"CII_ENVIRONMENT": "local", "CII_SEC_USER_AGENT_ORG": org, "CII_SEC_USER_AGENT_EMAIL": email}
    application = build_application(Settings.from_env(env), overrides=Overrides(database=database))
    application.finance = FinanceAppService(  # type: ignore[attr-defined]
        application.engine, application.metrics, application.catalogue, summary=application.standard_metrics
    )
    user_agent = f"{org} {email}"
    years = [int(y) for y in args.years.split(",")]
    report: dict[str, Any] = {"companies": []}
    for cik in args.cik:
        sec = fetch_companyfacts(cik, user_agent)
        rows = reconcile(application, cik, years, sec)
        report["companies"].append(
            {"cik": cik, "entity": sec.doc.get("entityName"), "metrics": rows, "revenue_crosscheck": revenue_crosscheck(rows, sec)}
        )
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    totals = {"computed": 0, "source_ok": 0, "calc_ok": 0, "no_value": 0, "errors": 0}
    for company in report["companies"]:
        for row in company["metrics"]:
            if row.get("status") == "error":
                totals["errors"] += 1  # an exception is reported, never counted as "no value"
                continue
            if row.get("value") is None:
                totals["no_value"] += 1
                continue
            totals["computed"] += 1
            totals["source_ok"] += int(row["source_reconciles"])
            totals["calc_ok"] += int(row["calculation_reconciles"])
    print(json.dumps(totals))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
