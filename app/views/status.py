"""System & data status: component health, refresh times, ingestion, failures and retrieval readiness.

Public and non-sensitive: shows whether things work, never how they are configured (no keys, hosts or settings).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import streamlit as st

from app import state
from app.components.chips import banner, chip, health_chip, measure_text, render_chips
from app.components.format import fmt_et, fmt_question_limit, job_kind, relative
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import code, plain

client = state.client()
c = st.columns([6, 1])
refresh = c[1].button("Refresh", key="cii-status-refresh", icon=":material/refresh:")
status = call(lambda: client.get_system_status(refresh=refresh), what="System status")
page_header("System & data status", "Is the data fresh, and is research available? Status of SEC access, ingestion, indexing and providers.", fetched=status)
if status is None:
    st.button("Try again", key="cii-status-retry")
    footer()
    st.stop()
s = status.data
now = datetime.now(UTC)

render_chips(health_chip(s.overall), chip(f"Checked {relative(s.checked_at, now)}", "neutral"))
if s.overall != "ok":
    banner("warn" if s.overall in ("degraded", "unknown") else "bad", f"<b>Overall status: {s.overall}.</b> Some components are degraded or have not been checked; see below.")

st.subheader("Providers and components")
cols = st.columns(4)
for n, comp in enumerate(s.components):
    with cols[n % 4], st.container(key=f"cii-panel-comp-{comp.id}"):
        render_chips(health_chip(comp.state))
        st.markdown(f"**{plain(comp.label)}**")
        bits = []
        if comp.latency_ms is not None:
            bits.append(f"{comp.latency_ms} ms")
        if comp.checked_at:
            bits.append(f"checked {relative(comp.checked_at, now)}")
        st.caption(" · ".join(bits) if bits else "Not checked")
        if comp.detail:
            st.caption(plain(comp.detail))

st.subheader("Last successful refresh")
r = s.refresh
with st.container(key="cii-pairs-refresh"):  # two across on a phone (see components.css)
    m = st.columns(4)
for col, (label, ts) in zip(m, [("Catalogue", r.catalogue_at), ("Availability", r.availability_at), ("Ingestion", r.ingestion_at), ("SEC probe", r.sec_probe_at)], strict=True):
    col.metric(label, relative(ts, now) if ts else "Never", help=fmt_et(ts))

left, right = st.columns(2, gap="large")
with left:
    st.subheader("Ingestion jobs")
    ing = s.ingestion
    with st.container(key="cii-metrics-status-jobs"):  # three across on a phone
        k = st.columns(3)
    k[0].metric("Running", measure_text(ing.running))
    k[1].metric("Queued", measure_text(ing.queued))
    k[2].metric("Failed (24 h)", measure_text(ing.failed_24h))
    if ing.recent:
        st.dataframe(pd.DataFrame([{"Job": job_kind(j.kind), "Status": j.status.capitalize(), "Started": fmt_et(j.started_at), "Finished": fmt_et(j.finished_at), "Error": j.error_code or "", "Note": j.message or ""} for j in ing.recent]), hide_index=True, width="stretch", key="cii-status-jobs")
with right:
    st.subheader("Processing failures")
    if not s.failures:
        st.caption("No processing failures reported.")
    else:
        st.dataframe(pd.DataFrame([{"When": fmt_et(f.occurred_at), "Stage": f.stage, "CIK": f.cik or "", "Accession": f.accession or "", "Code": f.error_code, "Message": f.message} for f in s.failures]), hide_index=True, width="stretch", key="cii-status-failures")

st.subheader("Embedding, index and retrieval readiness")
e, i, rt = s.embeddings, s.index, s.retrieval
cc = st.columns(3)
with cc[0], st.container(key="cii-panel-embed"):
    render_chips(chip("Ready" if e.ready else "Not ready", "ok" if e.ready else "bad"))
    st.markdown("**Embeddings**")
    st.caption(f"Model {code(e.model)} · {e.dimensions} dimensions")
    st.caption(f"Chunks embedded: {measure_text(e.chunks_embedded)} of {measure_text(e.chunks_total)}")
    if e.detail:
        st.caption(plain(e.detail))
with cc[1], st.container(key="cii-panel-index"):
    render_chips(chip("Ready" if i.ready else "Not ready", "ok" if i.ready else "warn"))
    st.markdown("**Vector index**")
    st.caption(f"Schema {code(i.schema_version) if i.schema_version else 'not reported'} · points {measure_text(i.points)}")
    if i.points.reason:
        st.caption(plain(i.points.reason))
    if i.detail:
        st.caption(plain(i.detail))
with cc[2], st.container(key="cii-panel-retrieval"):
    render_chips(chip("Ready" if rt.ready else "Not ready", "ok" if rt.ready else "bad"))
    st.markdown("**Retrieval**")
    st.caption(plain(rt.detail or ("Research questions can be answered." if rt.ready else "Research questions cannot be answered right now.")))
    if s.limits:
        st.caption(f"Limits: {fmt_question_limit(s.limits)} per visitor · {s.limits.concurrent_queries} at a time.")
footer(status)
