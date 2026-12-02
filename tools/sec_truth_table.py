"""SEC truth table for the financial engine (6.7, 2026-12-02): independent expected values from SEC data.

Two steps, both offline once the raw files are downloaded:

``fixtures RAW_DIR``
    Reduce downloaded ``submissions_CIK##########.json`` and ``companyfacts_CIK##########.json`` into
    ``tests/fixtures/sec/truth/`` the way ``tests/fixtures/sec/real/README.md`` describes: submissions keep
    the 10-K, 10-K/A and 10-Q rows filed since 2023-01-01 (``files`` emptied); Company Facts keep the us-gaap
    tags named in ``config/concept_groups.v1.0.yaml`` (and the dei cover facts) with periods ending on or
    after 2023-01-01, from 10-K, 10-K/A and 10-Q filings. Values are never edited.

``truth``
    Compute, for each issuer's latest 10-K, every fiscal-year and balance-sheet metric of the approved
    catalogue (``config/metric_catalogue.v1.0.yaml``) and of the reported-value and substitute additions
    (``cii/finance/supplementary*_metrics.v1.yaml``), and write ``tests/fixtures/sec/truth/truth_table.v1.json``.

Independence: this module does NOT import ``cii``. It reads the specification files (concept-group
precedence, which is the approved definition of each input) and applies the documented definitions with
its own code and ``Decimal`` arithmetic:

* basis filing = the latest original 10-K; fiscal year t = its period of report; a fiscal-year fact is a
  duration of 350-380 days ending on that date, reported in the basis filing (latest_annual_report_basis);
  year t-1 values are the comparatives of the basis filing; a balance-sheet fact is an instant on that date
  from the latest annual report (an amendment included) or, when that report has none (a Part III 10-K/A),
  the latest-filed fact for the date (H §10.6 fallback; for Albemarle and Chemours a later 10-Q's
  comparative column, with the same value);
* the first precedence tag that has the fact, else the first variant tag; revenue growth keeps the tag of
  year t for year t-1 when it is reported (same_tag_across_periods_preferred);
* total_debt_v1 follows the debt_v1 rule (LongTermDebt, else noncurrent + current; plus
  ShortTermBorrowings, else CommercialPaper; finance leases are never an input);
* a ratio with a zero or negative denominator is "not_meaningful"; a missing input is "not_available".

The test ``tests/unit/finance/test_truth_table_real_sec.py`` runs the application's own path over the
fixtures and asserts each engine result equals this table.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "tests" / "fixtures" / "sec" / "truth"
CONCEPT_GROUPS = ROOT / "config" / "concept_groups.v1.0.yaml"
FORMS_SUBMISSIONS = {"10-K", "10-K/A", "10-Q"}
FACT_FORMS = {"10-K", "10-K/A", "10-Q"}
SINCE_FILED = "2023-01-01"
SINCE_PERIOD = "2023-01-01"

# What each issuer illustrates (the representative set of the 2026-12-02 remediation)
ISSUERS: dict[str, str] = {
    "0001751788": "diversified; minority interests; finance-lease debt tags; FY2025 loss; no OperatingIncomeLoss",
    "0001666700": "diversified specialty",
    "0001489393": "petrochemicals; Netherlands N.V.; finance-lease debt tags; FY2025 loss",
    "0001262823": "petrochemicals; minority interests",
    "0000915389": "specialty; no OperatingIncomeLoss since FY2018",
    "0001306830": "specialty; FY2025 loss",
    "0000915913": "specialty (lithium); restated comparatives",
    "0000051253": "specialty (flavours and fragrances)",
    "0000002969": "industrial gases; fiscal year ending September",
    "0001707925": "industrial gases; Irish plc",
    "0000074303": "inorganic (chlor-alkali)",
    "0001627223": "inorganic (titanium dioxide, fluoroproducts)",
    "0001530804": "inorganic (titanium dioxide); UK plc",
    "0001324404": "inorganic (nitrogen fertilisers); large minority interests",
    "0001674862": "specialty; fiscal year ending September",
    "0000039368": "adhesives; fiscal year ending late November (52/53 weeks)",
    "0000110621": "coatings; fiscal year ending May",
}

# metric -> (formula text, kind, input roles as (role, group, period))
FY = "fy(t)"
FY_PREV = "fy(t-1)"
INST = "inst(t)"
INST_PREV = "inst(t-1)"
METRICS: dict[str, tuple[str, list[tuple[str, str, str]]]] = {
    "revenue_fy": ("revenue", [("revenue", "revenue", FY)]),
    "cost_of_revenue_fy": ("cost", [("cost", "cost_of_revenue", FY)]),
    "gross_profit_fy": ("gross_profit", [("gross_profit", "gross_profit", FY)]),
    "operating_income_fy": ("op_income", [("op_income", "operating_income", FY)]),
    "pretax_income_fy": ("pretax", [("pretax", "pretax_income", FY)]),
    "net_income_fy": ("ni", [("ni", "net_income", FY)]),
    "operating_cash_flow_fy": ("ocf", [("ocf", "operating_cash_flow", FY)]),
    "capex_fy": ("capex", [("capex", "capex", FY)]),
    "total_assets": ("assets", [("assets", "total_assets", INST)]),
    "total_liabilities": ("liabilities", [("liabilities", "total_liabilities", INST)]),
    "gross_margin_fy": ("(revenue - cost) / revenue", [("revenue", "revenue", FY), ("cost", "cost_of_revenue", FY)]),
    "operating_margin_fy": ("op_income / revenue", [("op_income", "operating_income", FY), ("revenue", "revenue", FY)]),
    "pretax_margin_fy": ("pretax / revenue", [("pretax", "pretax_income", FY), ("revenue", "revenue", FY)]),
    "net_profit_margin_fy": ("ni / revenue", [("ni", "net_income", FY), ("revenue", "revenue", FY)]),
    "operating_cash_flow_margin_fy": ("ocf / revenue", [("ocf", "operating_cash_flow", FY), ("revenue", "revenue", FY)]),
    "free_cash_flow_v1": ("ocf - capex", [("ocf", "operating_cash_flow", FY), ("capex", "capex", FY)]),
    "cash_conversion_fy": ("ocf / ni", [("ocf", "operating_cash_flow", FY), ("ni", "net_income", FY)]),
    "ebitda_oi_plus_da_v1": ("op_income + da", [("op_income", "operating_income", FY), ("da", "d_and_a", FY)]),
    "interest_coverage_oi_v1": ("op_income / interest", [("op_income", "operating_income", FY), ("interest", "interest_expense", FY)]),
    "revenue_growth_yoy_fy": ("rev_t / rev_prev - 1", [("rev_t", "revenue", FY), ("rev_prev", "revenue", FY_PREV)]),
    "operating_income_growth_yoy_fy": ("oi_t / oi_prev - 1", [("oi_t", "operating_income", FY), ("oi_prev", "operating_income", FY_PREV)]),
    "current_ratio": ("ca / cl", [("ca", "current_assets", INST), ("cl", "current_liabilities", INST)]),
    "working_capital": ("ca - cl", [("ca", "current_assets", INST), ("cl", "current_liabilities", INST)]),
    "return_on_assets_avg_fy": ("ni / avg(assets_t, assets_prev)", [("ni", "net_income", FY), ("assets_t", "total_assets", INST), ("assets_prev", "total_assets", INST_PREV)]),
    "total_debt_v1": ("debt_v1_rule", []),
    "debt_to_equity_v1": ("total_debt_v1 / equity", [("equity", "stockholders_equity", INST)]),
}
DIVISOR: dict[str, str] = {
    "gross_margin_fy": "revenue", "operating_margin_fy": "revenue", "pretax_margin_fy": "revenue",
    "net_profit_margin_fy": "revenue", "operating_cash_flow_margin_fy": "revenue", "cash_conversion_fy": "ni",
    "interest_coverage_oi_v1": "interest", "revenue_growth_yoy_fy": "rev_prev",
    "operating_income_growth_yoy_fy": "oi_prev", "current_ratio": "cl", "return_on_assets_avg_fy": "avg",
    "debt_to_equity_v1": "equity",
}


def _groups() -> dict[str, dict[str, Any]]:
    raw = yaml.safe_load(CONCEPT_GROUPS.read_text(encoding="utf-8"))
    return dict(raw["groups"])


def reduce_fixtures(raw_dir: Path, out_dir: Path) -> None:
    groups = _groups()
    tags = {tag for g in groups.values() for tag in [*g.get("precedence", []), *g.get("variants", [])]}
    out_dir.mkdir(parents=True, exist_ok=True)
    for cik in ISSUERS:
        sub = json.loads((raw_dir / f"submissions_CIK{cik}.json").read_text(encoding="utf-8"))
        recent = sub["filings"]["recent"]
        keep = [i for i, form in enumerate(recent["form"]) if form in FORMS_SUBMISSIONS and recent["filingDate"][i] >= SINCE_FILED]
        sub["filings"]["recent"] = {key: [values[i] for i in keep] for key, values in recent.items()}
        sub["filings"]["files"] = []
        (out_dir / f"submissions_CIK{cik}.json").write_text(json.dumps(sub, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
        facts = json.loads((raw_dir / f"companyfacts_CIK{cik}.json").read_text(encoding="utf-8"))
        reduced: dict[str, Any] = {"cik": facts["cik"], "entityName": facts["entityName"], "facts": {}}
        for taxonomy, items in facts["facts"].items():
            for tag, body in items.items():
                if taxonomy == "us-gaap" and tag not in tags:
                    continue
                if taxonomy not in ("us-gaap", "dei"):
                    continue
                units = {}
                for unit, rows in body.get("units", {}).items():
                    kept = [r for r in rows if r.get("end", "") >= SINCE_PERIOD and r.get("form") in FACT_FORMS]
                    if kept:
                        units[unit] = kept
                if units:
                    reduced["facts"].setdefault(taxonomy, {})[tag] = {**{k: v for k, v in body.items() if k != "units"}, "units": units}
        (out_dir / f"companyfacts_CIK{cik}.json").write_text(json.dumps(reduced, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {2 * len(ISSUERS)} fixtures to {out_dir}")


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


class Issuer:
    def __init__(self, cik: str, folder: Path) -> None:
        self.cik = cik
        sub = json.loads((folder / f"submissions_CIK{cik}.json").read_text(encoding="utf-8"))
        self.name = sub["name"]
        recent = sub["filings"]["recent"]
        tenks = [i for i, form in enumerate(recent["form"]) if form == "10-K"]
        latest = max(tenks, key=lambda i: recent["filingDate"][i])
        annual = [i for i, form in enumerate(recent["form"]) if form in ("10-K", "10-K/A")]
        # balance-sheet basis: the latest annual report, an amendment included (a Part III 10-K/A carries
        # no balance sheet, and H §10.6 then falls back to the latest-filed fact for the date)
        self.instant_basis = recent["accessionNumber"][max(annual, key=lambda i: recent["filingDate"][i])]
        self.accession = recent["accessionNumber"][latest]
        self.period_end = recent["reportDate"][latest]
        self.filed = recent["filingDate"][latest]
        self.facts = json.loads((folder / f"companyfacts_CIK{cik}.json").read_text(encoding="utf-8"))["facts"].get("us-gaap", {})
        self.groups = _groups()
        self.fiscal_year = self._fiscal_year()
        self.prev_end = self._prev_end()

    def _rows(self, tag: str, unit: str = "USD") -> list[dict[str, Any]]:
        return [r for r in self.facts.get(tag, {}).get("units", {}).get(unit, []) if r.get("accn") == self.accession]

    def _fiscal_year(self) -> int:
        years = {r["fy"] for tag in self.facts for unit in self.facts[tag]["units"] for r in self.facts[tag]["units"][unit]
                 if r.get("accn") == self.accession and r.get("fp") == "FY" and r.get("fy")}
        return max(years) if years else date.fromisoformat(self.period_end).year

    def _prev_end(self) -> str | None:
        ends = {r["end"] for tag in self.facts for r in self._rows(tag) if r.get("start") and 350 <= _days(r["start"], r["end"]) <= 380
                and _days(r["end"], self.period_end) > 300}
        return max(ends) if ends else None

    def fact(self, group: str, period: str, *, tag: str | None = None) -> dict[str, Any] | None:
        spec = self.groups[group]
        end = self.period_end if period in (FY, INST) else self.prev_end
        if end is None:
            return None
        instant = spec["period_type"] == "instant"
        tags = [tag] if tag else [*spec.get("precedence", []), *spec.get("variants", [])]
        if instant:
            return self._instant(spec, tags, end)
        for candidate in tags:
            for row in self._rows(candidate, spec.get("unit", "USD")):
                if row["end"] != end:
                    continue
                if instant and row.get("start"):
                    continue
                if not instant and not (row.get("start") and 350 <= _days(row["start"], row["end"]) <= 380):
                    continue
                return {"tag": candidate, "value": str(row["val"]), "unit": spec.get("unit", "USD"), "accession": row["accn"],
                        "period_start": row.get("start"), "period_end": row["end"],
                        "variant": candidate in spec.get("variants", [])}
        return None


    def _instant(self, spec: dict[str, Any], tags: list[str], end: str) -> dict[str, Any] | None:
        """A balance-sheet fact on ``end``: the instant basis filing's, else the latest-filed one (H §10.6),
        the first precedence tag that has one, then the variants."""
        unit = spec.get("unit", "USD")
        for candidate in tags:
            rows = [r for r in self.facts.get(candidate, {}).get("units", {}).get(unit, []) if r["end"] == end and not r.get("start")]
            if not rows:
                continue
            basis = [r for r in rows if r.get("accn") == self.instant_basis]
            row = basis[0] if basis else max(rows, key=lambda r: (r["filed"], r["accn"]))
            return {"tag": candidate, "value": str(row["val"]), "unit": unit, "accession": row["accn"],
                    "period_start": None, "period_end": row["end"], "variant": candidate in spec.get("variants", [])}
        return None


def _ratio(numerator: Decimal, denominator: Decimal) -> tuple[str, Decimal | None]:
    if denominator <= 0:
        return "not_meaningful", None
    with localcontext() as ctx:
        ctx.prec = 34
        return "value", numerator / denominator


def _debt(issuer: Issuer) -> tuple[str, Decimal | None, list[dict[str, Any]]]:
    parts = {role: issuer.fact(group, INST) for role, group in (
        ("ltd_total", "long_term_debt_total"), ("ltd_noncurrent", "long_term_debt_noncurrent"),
        ("ltd_current", "long_term_debt_current"), ("stb", "short_term_borrowings"), ("cp", "commercial_paper"))}
    used = []
    if parts["ltd_total"]:
        long_term = Decimal(parts["ltd_total"]["value"])
        used.append(("ltd_total", parts["ltd_total"]))
    elif parts["ltd_noncurrent"] or parts["ltd_current"]:
        long_term = sum((Decimal(parts[r]["value"]) for r in ("ltd_noncurrent", "ltd_current") if parts[r]), Decimal(0))
        used += [(r, parts[r]) for r in ("ltd_noncurrent", "ltd_current") if parts[r]]
    else:
        return "not_available", None, []
    short = parts["stb"] or parts["cp"]
    if short:
        used.append(("stb" if parts["stb"] else "cp", short))
    total = long_term + (Decimal(short["value"]) if short else 0)
    return "value", total, [{"role": role, **fact} for role, fact in used]


def compute(issuer: Issuer) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    debt_status, debt_value, debt_inputs = _debt(issuer)
    for metric, (formula, roles) in METRICS.items():
        inputs: list[dict[str, Any]] = []
        values: dict[str, Decimal] = {}
        missing: list[str] = []
        if metric == "total_debt_v1":
            status, value = debt_status, debt_value
            rows.append(_row(issuer, metric, formula, status, value, debt_inputs, [] if status == "value" else ["long_term_debt"]))
            continue
        if metric == "debt_to_equity_v1":
            if debt_value is None:
                missing.append("total_debt_v1")
            else:
                values["debt"] = debt_value
                inputs += debt_inputs
        same_tag: str | None = None
        for role, group, period in roles:
            fact = issuer.fact(group, period, tag=same_tag) if (same_tag and period == FY_PREV) else None
            fact = fact or issuer.fact(group, period)
            if metric == "revenue_growth_yoy_fy" and role == "rev_t" and fact:
                same_tag = fact["tag"]
            if fact is None:
                missing.append(group if period in (FY, INST) else f"{group}@{period}")
                continue
            values[role] = Decimal(fact["value"])
            inputs.append({"role": role, **fact})
        if missing:
            rows.append(_row(issuer, metric, formula, "not_available", None, inputs, missing))
            continue
        v = values
        status, value = "value", None
        if metric in ("revenue_fy", "cost_of_revenue_fy", "gross_profit_fy", "operating_income_fy", "pretax_income_fy",
                      "net_income_fy", "operating_cash_flow_fy", "capex_fy", "total_assets", "total_liabilities"):
            value = next(iter(v.values()))
        elif metric == "gross_margin_fy":
            status, value = _ratio(v["revenue"] - v["cost"], v["revenue"])
        elif metric in ("operating_margin_fy", "pretax_margin_fy", "net_profit_margin_fy", "operating_cash_flow_margin_fy"):
            numerator = {"operating_margin_fy": "op_income", "pretax_margin_fy": "pretax", "net_profit_margin_fy": "ni",
                         "operating_cash_flow_margin_fy": "ocf"}[metric]
            status, value = _ratio(v[numerator], v["revenue"])
        elif metric == "free_cash_flow_v1":
            value = v["ocf"] - v["capex"]
        elif metric == "cash_conversion_fy":
            status, value = _ratio(v["ocf"], v["ni"])
        elif metric == "ebitda_oi_plus_da_v1":
            value = v["op_income"] + v["da"]
        elif metric == "interest_coverage_oi_v1":
            status, value = _ratio(v["op_income"], v["interest"])
        elif metric == "revenue_growth_yoy_fy":
            status, value = _ratio(v["rev_t"], v["rev_prev"])
            value = value - 1 if value is not None else None
        elif metric == "operating_income_growth_yoy_fy":
            status, value = _ratio(v["oi_t"], v["oi_prev"])
            value = value - 1 if value is not None else None
        elif metric == "current_ratio":
            status, value = _ratio(v["ca"], v["cl"])
        elif metric == "working_capital":
            value = v["ca"] - v["cl"]
        elif metric == "return_on_assets_avg_fy":
            with localcontext() as ctx:
                ctx.prec = 34
                status, value = _ratio(v["ni"], (v["assets_t"] + v["assets_prev"]) / 2)
        elif metric == "debt_to_equity_v1":
            status, value = _ratio(v["debt"], v["equity"])
        rows.append(_row(issuer, metric, formula, status, value, inputs, []))
    return rows


def _row(issuer: Issuer, metric: str, formula: str, status: str, value: Decimal | None, inputs: list[dict[str, Any]],
         missing: list[str]) -> dict[str, Any]:
    acc = issuer.accession.replace("-", "")
    return {
        "cik": issuer.cik, "issuer": issuer.name, "metric": metric, "fiscal_year": issuer.fiscal_year,
        "period_end": issuer.period_end, "basis_accession": issuer.accession, "basis_filed": issuer.filed,
        "status": status, "value": None if value is None else str(value), "formula": formula,
        "inputs": inputs, "missing": missing,
        "source_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{issuer.cik}.json",
        "filing_url": f"https://www.sec.gov/Archives/edgar/data/{int(issuer.cik)}/{acc}/{issuer.accession}-index.html",
    }


def build_truth(folder: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    issuers = []
    for cik, why in ISSUERS.items():
        issuer = Issuer(cik, folder)
        issuers.append({"cik": cik, "name": issuer.name, "illustrates": why, "basis_accession": issuer.accession,
                        "period_end": issuer.period_end, "fiscal_year": issuer.fiscal_year, "filed": issuer.filed})
        rows += compute(issuer)
    return {
        "id": "sec_truth_table", "version": "1", "generated_by": "tools/sec_truth_table.py",
        "sec_data_retrieved": "2026-12-02",
        "method": "independent of cii: latest original 10-K per issuer, fiscal-year facts of 350-380 days ending on its "
                  "period of report as reported in it, instants on that date, precedence then variants of "
                  "config/concept_groups.v1.0.yaml, Decimal arithmetic (34 digits); ratios with a zero or negative "
                  "denominator are not_meaningful, missing inputs not_available",
        "issuers": issuers, "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    fx = sub.add_parser("fixtures")
    fx.add_argument("raw_dir", type=Path)
    sub.add_parser("truth")
    args = parser.parse_args(argv)
    if args.command == "fixtures":
        reduce_fixtures(args.raw_dir, OUT_DIR)
        return 0
    truth = build_truth(OUT_DIR)
    (OUT_DIR / "truth_table.v1.json").write_text(json.dumps(truth, indent=1) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for row in truth["rows"]:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(f"wrote {OUT_DIR / 'truth_table.v1.json'}: {len(truth['rows'])} rows {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
