"""Shared controls and tables for the financial-analysis and comparison pages (J §7)."""

from __future__ import annotations

import csv
import io
import json
from datetime import date

import streamlit as st

from cii.contracts.app_views import MetricSummary
from cii.contracts.calc import CalculationResult
from cii.contracts.enums import FactSelectionPolicy
from cii.contracts.facts import PeriodSpec
from cii.contracts.issuer import CatalogueEntry

PERIOD_LABELS = {
    "latest_fy": "Latest fiscal year",
    "fiscal_year": "Fiscal year",
    "latest_quarter": "Latest quarter",
    "as_of": "As of date",
}


def metric_picker(
    metrics: list[MetricSummary], *, key: str, default: list[str], max_n: int | None = None, help_text: str
) -> list[str]:
    by_id = {m.metric_id: m for m in metrics}
    return st.multiselect(
        "Metrics",
        options=list(by_id),
        default=[d for d in default if d in by_id],
        format_func=lambda i: by_id[i].name,
        key=key,
        max_selections=max_n,
        help=help_text,
    )


def period_controls(key: str, *, allow_quarter: bool = True, as_of_limit: date | None = None) -> PeriodSpec:
    """Period picker (J §7). Stacked rather than in columns so every option stays visible on narrow widths.

    ``as_of_limit`` is the catalogue date reported by the services; fiscal-year choices and the as-of default are
    derived from it instead of being hard-coded.
    """
    today = as_of_limit or date.today()
    kinds = [k for k in PERIOD_LABELS if allow_quarter or k != "latest_quarter"]
    kind = st.segmented_control(
        "Period", kinds, format_func=PERIOD_LABELS.get, default="latest_fy", required=True, key=f"{key}-kind"
    )
    if kind == "fiscal_year":
        years = [today.year - n for n in range(4)]
        fy = st.selectbox("Fiscal year", years, index=1, format_func=lambda y: f"FY{y}", key=f"{key}-fy")
        return PeriodSpec(kind="fiscal_year", fiscal_year=fy)
    if kind == "as_of":
        d = st.date_input(
            "Balance sheet on or before", value=today, max_value=today, format="YYYY-MM-DD", key=f"{key}-asof"
        )
        return PeriodSpec(kind="as_of", as_of=d)
    st.caption(
        "Fiscal-year metrics use each issuer's latest 10-K; balance-sheet metrics its latest balance sheet."
        if kind == "latest_fy"
        else "Quarterly metrics use the latest 10-Q; balance-sheet metrics the latest balance sheet."
    )
    return PeriodSpec(kind=kind)  # type: ignore[arg-type]


def policy_control(key: str) -> FactSelectionPolicy | None:
    with st.expander("Advanced: fact selection policy", icon=":material/tune:"):
        choice = st.selectbox(
            "Selection policy",
            ["default", *[p.value for p in FactSelectionPolicy]],
            key=key,
            format_func=lambda v: "Metric default" if v == "default" else v.replace("_", " ").capitalize(),
            help="Which filing's reported value is used when an issuer reported the same period more than once.",
        )
        return None if choice == "default" else FactSelectionPolicy(choice)


def issuer_choices(entries: list[CatalogueEntry]) -> list[CatalogueEntry]:
    return [e for e in entries if e.calc_enabled]


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value: object) -> object:
    """Neutralize spreadsheet formula injection (CWE-1236) in a text cell: a value that a spreadsheet would read
    as a formula gets a leading apostrophe. Numbers (including negative ones) are written unchanged."""
    if not isinstance(value, str) or not value.startswith(_FORMULA_START):
        return value
    try:
        float(value)
    except ValueError:
        return "'" + value
    return value


def results_csv(results: list[CalculationResult], names: dict, metrics: dict[str, MetricSummary]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "issuer",
            "cik",
            "metric_id",
            "metric",
            "period",
            "period_start",
            "period_end",
            "value",
            "display_value",
            "unit",
            "status",
            "warnings",
            "calc_key",
        ]
    )
    for r in results:
        row = [
            names.get(r.issuer_id, ""),
            next((i.fact.cik for i in r.trace.inputs if i.fact), ""),
            r.metric_id,
            metrics[r.metric_id].name if r.metric_id in metrics else "",
            r.period_label,
            r.trace.period_start or "",
            r.trace.period_end,
            "" if r.value is None else str(r.value),
            r.trace.display_value or "",
            r.unit or "",
            r.status.value,
            "; ".join(w_.code.value for w_ in r.warnings),
            r.calc_key,
        ]
        w.writerow([csv_cell(v) for v in row])
    return buf.getvalue()


def traces_json(results: list[CalculationResult]) -> str:
    return json.dumps([json.loads(r.model_dump_json()) for r in results], indent=2)


def summary_rows(results: list[CalculationResult], names: dict, metrics: dict[str, MetricSummary]) -> list[dict]:
    return [
        {
            "Issuer": names.get(r.issuer_id, "—"),
            "Metric": metrics[r.metric_id].name if r.metric_id in metrics else r.metric_id,
            "Value": r.trace.display_value or "—",
            "Period": r.period_label,
            "Period dates": (
                f"{r.trace.period_start} → {r.trace.period_end}"
                if r.trace.period_start
                else f"as of {r.trace.period_end}"
            )
            if r.period_label != "—"
            else "—",
            "Status": r.status.value.replace("_", " "),
            "Warnings": ", ".join(w.code.value.replace("_", " ").lower() for w in r.warnings) or "—",
        }
        for r in results
    ]
