"""Financial analysis: multi-period trends from the backend's deterministic engine (no UI arithmetic)."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from api_contract.models import SeriesRequest
from app import state
from app.components import charts, selection
from app.components.chips import banner, chip, render_chips, show_provenance
from app.components.format import EM_DASH, fmt_date, fmt_metric
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import plain
from app.components.sec_links import is_valid_archive_url

client = state.client()
index = state.catalogue_index()
metrics = call(lambda: client.list_metrics(), what="The metric catalogue")
page_header("Financial analysis", "Growth, margins, leverage, liquidity, cash flow and capital intensity over time — every point cites its filing.")
if metrics is None or not index:
    footer()
    st.stop()

GROUPS = [
    ("Growth", ("growth",)),
    ("Profitability & margins", ("profitability", "margins")),
    ("Leverage", ("leverage",)),
    ("Liquidity", ("liquidity",)),
    ("Cash flow", ("cash_flow",)),
    ("Capital intensity", ("capital_intensity",)),
    ("Returns & size", ("returns", "size")),
]
pickable = [c for c, i in index.items() if i.availability_tier.value != "C" and i.classification.value != "review_required"]
preferred = st.session_state.get("cii.fin_cik") or next((c for c in state.selection() if c in pickable), None)
c1, c2, c3 = st.columns([4, 1, 1])
cik = c1.selectbox("Company", pickable, index=pickable.index(preferred) if preferred in pickable else None, format_func=lambda c: selection.label_for(index[c]), placeholder="Choose a company", key="cii-fin-cik")
frequency = c2.radio("Frequency", ["annual", "quarterly"], horizontal=True, format_func=str.capitalize, key="cii-fin-freq")
periods = c3.slider("Periods", 3, 8, 5, key="cii-fin-periods")
if cik is None:
    show_provenance(metrics)
    banner("info", "<b>Choose a company</b> to see its financial trends.")
    footer(metrics)
    st.stop()
state_cik = cik

all_ids = [m.id for m in metrics.data.metrics]
with st.spinner("Loading series…"):
    series = call(lambda: client.get_series(SeriesRequest(cik=state_cik, metric_ids=all_ids, frequency=frequency, periods=periods)), what="The financial series")  # type: ignore[arg-type]
if series is None:
    footer(metrics)
    st.stop()
show_provenance(series)
data = series.data
st.subheader(plain(data.issuer_name))
for note in data.notes:
    banner({"info": "info", "caution": "warn", "critical": "bad"}[note.severity], f"<b>{escape(note.code.replace('_', ' ').title())}.</b> {escape(note.message)}")

tabs = st.tabs([name for name, _ in GROUPS])
for tab, (name, cats) in zip(tabs, GROUPS, strict=True):
    with tab:
        group = [s for s in data.series if s.metric.category in cats]
        if not group:
            st.caption("No metrics in this group.")
            continue
        grid = st.columns(2)
        for n, s in enumerate(group):
            unit = s.metric.unit
            cur = None
            recs = []
            for p in s.points:
                recs.append({"Period": p.period.label, "Value": charts.to_float(p.value), "Label": fmt_metric(p.value, p.unit, currency=cur) if p.value is not None else EM_DASH})
            # Explicit columns: a metric the backend could not compute for any period has no points at all.
            df = pd.DataFrame(recs, columns=["Period", "Value", "Label"])
            with grid[n % 2], st.container(key=f"cii-panel-fin-{s.metric.id}"):
                st.markdown(f"**{plain(s.metric.label)}**")
                st.caption(plain(s.metric.definition))
                if df["Value"].notna().sum() == 0:
                    st.caption("No computable values for these periods.")
                else:
                    axis_fmt = "$.2s" if unit == "usd" else None
                    charts.chart_with_table(
                        charts.line_series(df, "Period", "Value", title="", y_title=s.metric.label, text_col="Label", axis_format=axis_fmt, height=190),
                        df[["Period", "Label"]].rename(columns={"Label": s.metric.label}),
                        caption=f"Latest: {plain(df.dropna(subset=['Value']).iloc[-1]['Label'])} ({plain(df.dropna(subset=['Value']).iloc[-1]['Period'])}).",
                        key=f"cii-fin-{s.metric.id}",
                    )
                gaps = [p for p in s.points if p.value is None]
                for p in gaps:
                    st.caption(f"▲ {plain(p.period.label)}: {plain(p.reason or 'not available')}")
                if s.metric.non_equivalence_note:
                    st.caption(plain(s.metric.non_equivalence_note))

# ------------------------------------------------------------------------------------------ comparison across periods
st.subheader("Historical period comparison")
# Every period any metric reports, oldest first (a metric may have fewer periods, or none, than another).
period_ends: dict[str, object] = {}
for s in data.series:
    for p in s.points:
        period_ends.setdefault(p.period.label, p.period.end)
labels = [label for label, _end in sorted(period_ends.items(), key=lambda item: str(item[1]))]
rows = []
for s in data.series:
    row = {"Metric": s.metric.label, **{label: EM_DASH for label in labels}}
    for p in s.points:
        row[p.period.label] = fmt_metric(p.value, p.unit) if p.value is not None else EM_DASH
    rows.append(row)
st.dataframe(pd.DataFrame(rows, columns=["Metric", *labels]), hide_index=True, width="stretch", key="cii-fin-matrix")
st.caption(f"Periods shown: {', '.join(plain(label) for label in labels)}. Values are exactly as computed by the backend.")

src = []
for s in data.series:
    for p in s.points:
        for so in p.sources or [None]:
            src.append({"Metric": s.metric.label, "Period": p.period.label, "Value": fmt_metric(p.value, p.unit) if p.value is not None else EM_DASH, "Form": so.form.value if so else EM_DASH, "Filed": fmt_date(so.filing_date) if so else EM_DASH, "Accession": so.accession if so else EM_DASH, "Concept": so.concept if so else (p.reason or "Not available"), "SEC link": so.sec_document_url if so and is_valid_archive_url(so.sec_document_url, accession=so.accession, cik=so.cik) else None})
with st.expander("Sources for every value", icon=":material/fact_check:"):
    st.dataframe(pd.DataFrame(src), hide_index=True, width="stretch", height=360, key="cii-fin-sources", column_config={"SEC link": st.column_config.LinkColumn("SEC link", display_text="Open on SEC.gov")})
render_chips(chip("Calculated by the backend finance engine; the UI only formats and draws", "info"))
footer(series)
