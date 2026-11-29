"""Research dashboard: catalogue counts, filing coverage, ingestion, research activity and health."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app import state
from app.components import charts
from app.components.chips import banner, chip, health_chip, measure_text, render_chips
from app.components.format import fmt_et, job_kind, relative
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import plain
from app.components.tables import FILING_COLUMN_CONFIG, filing_frame

client = state.client()
dash = call(lambda: client.get_dashboard(), what="The dashboard")
if dash is None:
    page_header("Research dashboard", "Coverage, freshness and activity across the US chemical-issuer corpus.")
    if st.button("Try again", key="cii-dash-retry"):
        st.rerun()
    footer()
    st.stop()

data = dash.data
page_header("Research dashboard", "Coverage, freshness and activity across the US chemical-issuer corpus.", fetched=dash)

# ------------------------------------------------------------------------------------------ KPI row
cat = data.catalogue
# Company universe, one step at a time: each count is a subset of the one before it, so a gap between
# "eligible" and "searchable" is visible rather than hidden behind a single readiness number.
universe = [
    ("Discovered issuers", "discovered", cat.total_discovered, "Every SEC registrant discovery found, any status"),
    # Issuers (CIKs), not companies: co-registrants of one 10-K are counted separately here, as in
    # "Discovered issuers"; the coverage report gives the distinct-company count.
    ("Eligible issuers", "eligible", cat.eligible, "Core or adjacent, SEC-active, tier A or B"),
    ("Ingested", "ingested", cat.ingested, "Eligible, with at least one filing parsed"),
    ("Searchable", "searchable", cat.searchable, "Eligible, with filings in the search index"),
]
tiers = [
    ("Research-ready", "research", cat.research_ready, "Parsed, indexed and answerable"),
    ("Partial (tier B)", "partial", cat.partial, "Some forms or concepts missing"),
    ("Unavailable (tier C)", "unavailable", cat.unavailable, "Not offered for research"),
    ("Review required", "review", cat.review_required, "Awaiting classification review"),
]
for name, row in (("universe", universe), ("tiers", tiers)):
    with st.container(key=f"cii-tiles-{name}"):  # two across on a phone (see components.css)
        cols = st.columns(len(row))
    for col, (label, key, measure, note) in zip(cols, row, strict=True):
        with col, st.container(key=f"cii-kpi-{key}"):
            value = measure_text(measure)
            cls = "cii-kpi-value" if measure.value is not None else "cii-kpi-na"
            reason = f" — {plain(measure.reason)}" if measure.reason else ""
            st.html(f'<div class="cii-kpi-label">{label}</div><div class="{cls}">{value}</div><div class="cii-kpi-note">{note}{reason}</div>')

freshness = st.columns(3)
freshness[0].markdown(f"**Latest catalogue refresh**  \n{plain(fmt_et(cat.last_refresh_at))} · {plain(relative(cat.last_refresh_at, dash.meta.generated_at))}")
freshness[1].markdown(
    f"**Latest ingestion activity**  \n{plain(fmt_et(data.ingestion.last_activity_at))} · "
    f"{plain(relative(data.ingestion.last_activity_at, dash.meta.generated_at))}"
)
freshness[2].markdown(f"**Data generated**  \n{plain(fmt_et(dash.meta.generated_at))}")

# ------------------------------------------------------------------------------------------ coverage & filings
left, right = st.columns([2, 3], gap="large")
with left:
    st.subheader("Filing coverage")
    st.caption("Trailing 365 days. 'Indexed' filings are searchable by the assistant.")
    cov = pd.DataFrame(
        [
            {"Form": c.form.value, "Tracked": c.filings_tracked.value, "Indexed": c.filings_indexed.value, "Issuers with filing": c.issuers_with_filing.value}
            for c in data.coverage
        ]
    )
    st.dataframe(cov, hide_index=True, width="stretch", key="cii-dash-coverage")
    if any(m.availability.value == "unavailable" for c in data.coverage for m in (c.filings_tracked, c.filings_indexed, c.issuers_with_filing)):
        banner("warn", "<b>Some coverage figures are unavailable</b> and are left empty rather than shown as zero.")
with right:
    st.subheader("Latest SEC filings")
    st.caption("Most recent filings tracked by CII.")
    frame = filing_frame(data.latest_filings)
    st.dataframe(
        frame, hide_index=True, width="stretch", key="cii-dash-latest",
        column_config=FILING_COLUMN_CONFIG,
    )

# ------------------------------------------------------------------------------------------ ingestion & activity
left, right = st.columns([2, 3], gap="large")
with left:
    st.subheader("Ingestion")
    ing = data.ingestion
    with st.container(key="cii-metrics-ingestion"):
        m = st.columns(3)
    m[0].metric("Running", measure_text(ing.running))
    m[1].metric("Queued", measure_text(ing.queued))
    m[2].metric("Failed (24 h)", measure_text(ing.failed_24h))
    if ing.recent:
        jobs = pd.DataFrame(
            [{"Job": job_kind(j.kind), "Status": j.status.capitalize(), "Started": fmt_et(j.started_at), "Note": j.message or j.error_code or ""} for j in ing.recent]
        )
        st.dataframe(jobs, hide_index=True, width="stretch", key="cii-dash-jobs")
with right:
    act = data.research_activity
    st.subheader(f"Research activity · last {act.window_days} days")
    st.caption("Aggregate counts only. No questions or visitor identifiers are shown or stored here.")
    with st.container(key="cii-metrics-activity"):
        a = st.columns(5)
    for col, (label, measure) in zip(a, [("Questions", act.queries), ("Answered", act.answered), ("Abstained", act.abstained), ("Refused", act.refused), ("Failed", act.failed)], strict=True):
        col.metric(label, measure_text(measure), help=measure.reason)
    if act.by_day:
        df = pd.DataFrame({"Day": [d.day.strftime("%b %d") for d in act.by_day], "Questions": [d.count for d in act.by_day]})
        charts.chart_with_table(
            charts.column_chart(df, "Day", "Questions", title="Questions per day", y_title="Questions"),
            df,
            caption=f"Peak day: {int(df['Questions'].max())} questions.",
            key="cii-dash-activity",
        )

# ------------------------------------------------------------------------------------------ health
st.subheader("System health")
st.caption("A component marked 'Not checked' has not been probed; that is different from healthy.")
with st.container(key="cii-health"):
    health_cols = st.columns(4)
for n, comp in enumerate(data.health):
    with health_cols[n % 4]:
        render_chips(health_chip(comp.state))
        st.markdown(f"**{plain(comp.label)}**")
        if comp.detail:
            st.caption(plain(comp.detail))
        elif comp.checked_at:
            st.caption(f"Checked {plain(relative(comp.checked_at, dash.meta.generated_at))}")
render_chips(chip("Details on the System & data status page", "info"))
footer(dash)
