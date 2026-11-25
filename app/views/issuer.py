"""Issuer detail: identity, eligibility rationale, form availability, Company Facts coverage, quality, sources."""

from __future__ import annotations

from datetime import UTC, datetime
from html import escape

import pandas as pd
import streamlit as st

from app import state
from app.api.models import FilingFilters
from app.components import selection
from app.components.chips import banner, chip, class_chip, readiness_chip, render_chips, tier_chip
from app.components.format import fmt_date, fmt_et, relative
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import code, paragraph, plain
from app.components.sec_links import is_sec_url
from app.components.tables import FILING_COLUMN_CONFIG, filing_frame

client = state.client()
index = state.catalogue_index()
cik = state.current_issuer() or st.query_params.get("cik")

if not index:
    page_header("Issuer detail", "Identity, eligibility, availability and sources for one issuer.")
    banner("bad", "<b>The catalogue is unavailable.</b> Try again shortly.")
    footer()
    st.stop()

options = sorted(index.values(), key=lambda i: i.name.lower())
default = next((n for n, i in enumerate(options) if i.cik == cik), None)
chosen = st.selectbox("Issuer", [i.cik for i in options], index=default, format_func=lambda c: selection.label_for(index[c]), placeholder="Choose an issuer", key="cii-iss-pick")
if chosen is None:
    page_header("Issuer detail", "Identity, eligibility, availability and sources for one issuer.")
    st.info("Choose an issuer above, or open one from the Issuer explorer.", icon=":material/info:")
    footer()
    st.stop()
state.open_issuer(chosen)
fetched = call(lambda: client.get_issuer(chosen), what="The issuer record")
if fetched is None:
    page_header("Issuer detail", "Identity, eligibility, availability and sources for one issuer.")
    footer()
    st.stop()
i = fetched.data
page_header(i.name, f"CIK {i.cik} · {i.sic_description} (SIC {i.sic})", fetched=fetched)
render_chips(tier_chip(i.availability_tier), class_chip(i.classification), readiness_chip(i.readiness, ready=i.research_ready), chip(i.domicile.label, "neutral"))
for w in i.warnings:
    banner({"info": "info", "caution": "warn", "critical": "bad"}[w.severity], f"<b>{escape(w.code.replace('_', ' ').title())}.</b> {escape(w.message)}")

a, b, c = st.columns([2, 1, 1])
in_sel = i.cik in state.selection()
a.button(("Remove from research selection" if in_sel else "Add to research selection"), key="cii-iss-toggle", on_click=selection.toggle, args=(i.cik,), disabled=(not in_sel and i.classification.value == "review_required") or (i.availability_tier.value == "C"), icon=":material/playlist_add:")
if b.button("Ask about this company", key="cii-iss-ask", icon=":material/forum:", disabled=not i.research_ready, help=None if i.research_ready else "Not research-ready."):
    state.set_selection([i.cik])
    st.switch_page("views/research.py")
if c.button("Financial analysis", key="cii-iss-fin", icon=":material/query_stats:"):
    state.set_selection(list(dict.fromkeys([*state.selection(), i.cik]))[: state.cap()])
    st.session_state["cii.fin_cik"] = i.cik
    st.switch_page("views/financials.py")

left, right = st.columns([3, 2], gap="large")
with left:
    with st.container(key="cii-panel-identity"):
        st.subheader("Identity")
        tickers = "; ".join(f"{t.ticker} ({t.exchange or 'exchange n/a'}) {'since ' + fmt_date(t.observed_from) if t.observed_from else ''}{' until ' + fmt_date(t.observed_to) if t.observed_to else ''}".strip() for t in i.tickers) or "—"
        former = "; ".join(f"{n.name} ({fmt_date(n.from_date)} – {fmt_date(n.to_date)})" for n in i.former_names) or "—"
        st.html(
            '<dl class="cii-dl">'
            f"<dt>Company</dt><dd>{escape(i.name)}</dd><dt>CIK</dt><dd style=\"font-family:var(--cii-mono)\">{escape(i.cik)}</dd>"
            f"<dt>Ticker aliases</dt><dd>{escape(tickers)} <span class=\"cii-kpi-note\">(observed aliases; CIK is the identity)</span></dd>"
            f"<dt>Former names</dt><dd>{escape(former)}</dd>"
            f"<dt>Business category</dt><dd>{escape(i.business_category)}</dd>"
            f"<dt>SIC</dt><dd>{escape(i.sic)} · {escape(i.sic_description)}</dd>"
            f"<dt>Domicile</dt><dd>{escape(i.domicile.label)}</dd>"
            f"<dt>Filer category</dt><dd>{escape(i.filer_category or '—')}</dd>"
            f"<dt>Fiscal year end</dt><dd>{escape((i.fiscal_year_end[:2] + '-' + i.fiscal_year_end[2:]) if i.fiscal_year_end else '—')}</dd>"
            f"<dt>Latest reporting period</dt><dd>{escape(i.latest_reporting_period.label if i.latest_reporting_period else '—')}"
            f"{' · ends ' + fmt_date(i.latest_reporting_period.end) if i.latest_reporting_period else ''}</dd>"
            "</dl>"
        )
        if i.business_description:
            st.markdown("**Business description**")
            st.markdown(paragraph(i.business_description))
            st.caption(f"Source: {plain(i.business_description_source or 'not stated')}")
    with st.container(key="cii-panel-elig"):
        st.subheader("Eligibility")
        e = i.eligibility
        st.markdown(f"**{plain(e.classification.value.replace('_', ' ').title())}** · decided by {plain(e.basis)} · rules {code(e.rules_version)}")
        st.markdown(paragraph(e.rationale))
        if e.reason_codes:
            st.caption("Reason codes: " + ", ".join(code(r) for r in e.reason_codes))
with right:
    with st.container(key="cii-panel-avail"):
        st.subheader("Availability")
        st.caption(f"Last availability check: {plain(fmt_et(i.last_availability_check_at))} ({plain(relative(i.last_availability_check_at, datetime.now(UTC)))})")
        fa = pd.DataFrame([{"Form": f.form.value, "Filings (365 d)": f.count_365d, "Latest": fmt_date(f.latest_filing_date), "Status": f.status.replace("_", " ").capitalize()} for f in i.form_availability])
        st.dataframe(fa, hide_index=True, width="stretch", key="cii-iss-forms")
        cf = i.company_facts
        render_chips(chip(f"Company Facts: {cf.status.replace('_', ' ')}", {"available": "ok", "partial": "warn", "missing": "bad", "not_checked": "unavailable"}[cf.status]))
        st.caption(f"{cf.concepts_present} of {cf.concepts_required} required concepts present · fetched {plain(fmt_et(cf.last_fetched_at))}")
        if cf.concepts:
            st.dataframe(pd.DataFrame([{"Concept": k.concept, "Present": "Yes" if k.present else "No", "Tag": k.tag_used or "—", "Latest period": fmt_date(k.latest_period_end)} for k in cf.concepts]), hide_index=True, width="stretch", key="cii-iss-concepts")
    with st.container(key="cii-panel-quality"):
        st.subheader("Data quality & ingestion")
        dq = i.data_quality
        render_chips(chip(f"Ingestion: {dq.ingestion_status.replace('_', ' ')}", {"complete": "ok", "partial": "warn", "in_progress": "info", "failed": "bad", "not_started": "unavailable"}[dq.ingestion_status]))
        st.caption(f"{dq.indexed_filings} of {dq.total_tracked_filings} tracked filings indexed · last ingestion {plain(fmt_et(dq.last_ingestion_at))}")
        for q in dq.issues:
            st.caption(f"{'▲' if q.severity != 'info' else 'ℹ'} {plain(q.message)} ({code(q.code)})")
    with st.container(key="cii-panel-sources"):
        st.subheader("Source references")
        for n, ref in enumerate(i.source_references):
            if ref.url and is_sec_url(ref.url):
                st.link_button(ref.label, ref.url, icon=":material/open_in_new:", key=f"cii-ref-{n}")
            else:
                st.caption(f"{plain(ref.label)} — no link")

st.subheader("Filing history")
filings = call(lambda: client.list_filings(FilingFilters(cik=[i.cik], limit=100)), what="The filing history")
if filings is not None:
    if not filings.data.items:
        st.caption("No filings tracked for this issuer.")
    else:
        st.dataframe(filing_frame(filings.data.items), hide_index=True, width="stretch", key="cii-iss-filings",
                     column_config=FILING_COLUMN_CONFIG)
        opts = {f.accession: f for f in filings.data.items}
        pick = st.selectbox("Inspect filing lineage", list(opts), format_func=lambda a: f"{opts[a].form.value} · filed {fmt_date(opts[a].filing_date)} · {a}", index=None, placeholder="Choose a filing", key="cii-iss-filing-pick")
        if st.button("Open in Filings & evidence", disabled=pick is None, key="cii-iss-open-filing", icon=":material/description:") and pick:
            state.open_filing(i.cik, pick)
            st.switch_page("views/filings.py")
footer(fetched)
