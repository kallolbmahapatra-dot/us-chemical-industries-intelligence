"""Company comparison: deterministic metrics side by side, with period, unit and currency consistency shown."""

from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from api_contract.models import ComparisonRequest, PeriodSelector
from app import state
from app.components import charts, selection
from app.components.chips import banner, chip, render_chips, show_provenance
from app.components.format import EM_DASH, fmt_date, fmt_metric
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import plain
from app.components.sec_links import is_valid_archive_url
from app.domain.ordering import order_by_recency

client = state.client()
index = state.catalogue_index()
metrics = call(lambda: client.list_metrics(), what="The metric catalogue")
page_header("Company comparison", "Side-by-side figures from the backend's deterministic finance engine. Every value cites its filing.")
if metrics is None or not index:
    footer()
    st.stop()
catalogue = {m.id: m for m in metrics.data.metrics}

DEFAULT_METRICS = [
    "revenue", "gross_profit", "gross_margin_fy", "operating_income", "operating_margin_fy", "net_income", "net_profit_margin_fy",
    "total_assets", "total_debt_v1", "cash_and_equivalents", "operating_cash_flow", "capex_fy", "debt_to_equity_v1", "current_ratio",
]
pickable = [c for c, i in index.items() if i.availability_tier.value != "C" and i.classification.value != "review_required"]
cap = state.cap()


def _quick_pick() -> None:
    recent = order_by_recency(i for i in index.values() if i.research_ready)
    st.session_state["cii-cmp-ciks"] = [i.cik for i in recent[:3]]


with st.container(key="cii-panel-compare-controls"):
    default = [c for c in state.selection() if c in pickable][:cap]
    ciks = st.multiselect(f"Companies to compare (2–{cap})", pickable, default=default, format_func=lambda c: selection.label_for(index[c]), max_selections=cap, key="cii-cmp-ciks")
    r = st.columns([2, 1, 1])
    basis = r[0].selectbox("Period", ["latest_fy", "fiscal_year", "latest_quarter", "as_of"], format_func=lambda b: {"latest_fy": "Each issuer's latest fiscal year", "fiscal_year": "A specific fiscal year", "latest_quarter": "Each issuer's latest quarter", "as_of": "As of a date"}[b], key="cii-cmp-basis")
    # Only the input the chosen basis needs is shown (a dimmed, disabled control is both noise and low contrast).
    fy = r[1].number_input("Fiscal year", min_value=2015, max_value=date.today().year, value=date.today().year - 1, step=1, key="cii-cmp-fy") if basis == "fiscal_year" else None
    as_of = r[2].date_input("As of", value=date.today(), key="cii-cmp-asof", format="YYYY-MM-DD") if basis == "as_of" else None
    chosen = st.multiselect("Metrics", list(catalogue), default=[m for m in DEFAULT_METRICS if m in catalogue], format_func=lambda m: f"{catalogue[m].label} · {catalogue[m].category.replace('_', ' ')}", key="cii-cmp-metrics")

if len(ciks) < 2 or not chosen:
    show_provenance(metrics)
    banner("info", "<b>Choose at least two companies and one metric</b> to compare. Selected companies from the sidebar are pre-filled.")
    st.button("Compare the 3 most recently filed research-ready companies", key="cii-cmp-quick", on_click=_quick_pick, icon=":material/bolt:")
    footer(metrics)
    st.stop()

selector = PeriodSelector(basis=basis, fiscal_year=int(fy) if fy is not None else None, as_of=as_of)  # type: ignore[arg-type]
with st.spinner("Comparing…"):
    result = call(lambda: client.compare(ComparisonRequest(ciks=ciks, metric_ids=chosen, period=selector)), what="The comparison")
if result is None:
    footer(metrics)
    st.stop()
data = result.data
st.divider()
show_provenance(result)

# ------------------------------------------------------------------------------------------ consistency
cons = data.consistency
render_chips(
    chip("Periods aligned" if cons.periods_aligned else "Periods differ", "ok" if cons.periods_aligned else "warn"),
    chip("Units consistent" if cons.units_consistent else "Units differ", "ok" if cons.units_consistent else "bad"),
    chip("Currency consistent" if cons.currency_consistent else "Currencies differ", "ok" if cons.currency_consistent else "bad"),
    chip("Comparable" if cons.comparable else "Not directly comparable", "ok" if cons.comparable else "bad"),
)
for note in cons.notes:
    banner({"info": "info", "caution": "warn", "critical": "bad"}[note.severity], f"<b>{escape(note.code.replace('_', ' ').title())}.</b> {escape(note.message)}")
st.markdown("**Reporting periods used**")
st.dataframe(pd.DataFrame([{"Company": c.name, "Fiscal year end (MM-DD)": f"{c.fiscal_year_end[:2]}-{c.fiscal_year_end[2:]}" if c.fiscal_year_end else EM_DASH, "Period end used": fmt_date(c.period_end)} for c in data.columns]), hide_index=True, width="stretch", key="cii-cmp-periods")

# ------------------------------------------------------------------------------------------ matrix
cells = {(c.cik, c.metric_id): c for c in data.cells}
names = {c.cik: c.name.split(" (")[0] for c in data.columns}
rows = []
for m in data.metrics:
    row = {"Metric": m.label}
    for col in data.columns:
        cell = cells.get((col.cik, m.id))
        row[names[col.cik]] = fmt_metric(cell.value, cell.unit, currency=cell.currency) if cell and cell.value is not None else EM_DASH
    rows.append(row)
st.subheader("Comparison table")
st.caption("A dash means the value is not available for that period; the reason is listed under 'Sources and reasons'.")
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", key="cii-cmp-matrix")

# ------------------------------------------------------------------------------------------ charts
st.subheader("Charts")
show = True
if not cons.comparable:
    show = st.toggle("Show charts anyway — the values are not directly comparable", key="cii-cmp-force")
if show:
    chart_metrics = st.multiselect("Chart metrics", [m.id for m in data.metrics], default=[m.id for m in data.metrics if m.id in ("revenue", "gross_margin_fy", "operating_margin_fy", "net_profit_margin_fy")][:4], format_func=lambda m: catalogue[m].label, key="cii-cmp-chart-metrics")
    grid = st.columns(2)
    for n, mid in enumerate(chart_metrics):
        mdef = catalogue[mid]
        recs = []
        for col in data.columns:
            cell = cells.get((col.cik, mid))
            if cell and cell.value is not None:
                recs.append({"Issuer": names[col.cik], "Value": charts.to_float(cell.value), "Label": fmt_metric(cell.value, cell.unit, currency=cell.currency)})
        with grid[n % 2]:
            if not recs:
                st.caption(f"{plain(mdef.label)}: no values available.")
                continue
            df = pd.DataFrame(recs)
            charts.chart_with_table(
                charts.ranked_bars(df, "Issuer", "Value", title=mdef.label, value_title=mdef.label, text_col="Label", axis_format="$.2s" if mdef.unit == "usd" else None),
                df[["Issuer", "Label"]].rename(columns={"Label": mdef.label}),
                caption=f"{plain(mdef.label)}: highest {plain(df.loc[df['Value'].idxmax(), 'Issuer'])}, lowest {plain(df.loc[df['Value'].idxmin(), 'Issuer'])}. As reported by the backend.",
                key=f"cii-cmp-chart-{n}",
            )

# ------------------------------------------------------------------------------------------ sources
st.subheader("Sources and reasons")
st.caption("Every value above comes from a filing. Derived metrics list the filing their inputs came from.")
src = []
for col in data.columns:
    for m in data.metrics:
        cell = cells.get((col.cik, m.id))
        if cell is None:
            continue
        if cell.sources:
            for s in cell.sources:
                src.append({"Company": names[col.cik], "Metric": m.label, "Value": fmt_metric(cell.value, cell.unit, currency=cell.currency), "Period": cell.period.label if cell.period else EM_DASH, "Form": s.form.value, "Filed": fmt_date(s.filing_date), "Accession": s.accession, "Concept": s.concept, "SEC link": s.sec_document_url if is_valid_archive_url(s.sec_document_url, accession=s.accession, cik=s.cik) else None})
        else:
            src.append({"Company": names[col.cik], "Metric": m.label, "Value": EM_DASH, "Period": cell.period.label if cell.period else EM_DASH, "Form": EM_DASH, "Filed": EM_DASH, "Accession": EM_DASH, "Concept": cell.reason or "Not available", "SEC link": None})
st.dataframe(pd.DataFrame(src), hide_index=True, width="stretch", height=360, key="cii-cmp-sources", column_config={"Company": st.column_config.TextColumn("Company", width=190), "Metric": st.column_config.TextColumn("Metric", width=170), "Value": st.column_config.TextColumn("Value", width=90), "Period": st.column_config.TextColumn("Period", width=85), "Form": st.column_config.TextColumn("Form", width=65), "Filed": st.column_config.TextColumn("Filed", width=100), "Accession": st.column_config.TextColumn("Accession", width=180), "Concept": st.column_config.TextColumn("Concept", width=260), "SEC link": st.column_config.LinkColumn("SEC link", display_text="Open on SEC.gov")})
warns = [(names[c.cik], w.message) for c in data.cells for w in c.warnings]
if warns:
    with st.expander(f"{len({w for _, w in warns})} cell warning(s)"):
        for who, msg in dict.fromkeys(warns):
            st.caption(f"▲ {plain(who)}: {plain(msg)}")
footer(result)
