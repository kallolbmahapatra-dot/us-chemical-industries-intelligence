"""Issuer details — identity, eligibility, availability and corpus (J §4)."""

from __future__ import annotations

import streamlit as st

from app.components import badges, state
from app.components.format import fmt_date, fmt_et
from app.components.guard import service_call
from app.components.nav import path
from app.components.safe import code, md_escape, plain
from app.components.shell import footer, page_header
from cii.contracts.agent import SELECTION_MAX_ISSUERS
from cii.contracts.errors import CIIError
from cii.contracts.warning_texts import reason_text

idx = state.catalogue_index()
issuer_id = st.session_state.get("cii.issuer_detail")
if issuer_id is None or issuer_id not in idx:
    page_header("Data", "Issuer details", "Choose an issuer in the Company catalogue to see its details.")
    st.page_link(path("catalogue"), label="Open the Company catalogue", icon=":material/apartment:")
    footer()
    st.stop()

with st.spinner("Loading issuer details…"):
    prof = service_call(lambda: state.services().catalogue.profile(issuer_id), fallback=None, what="Issuer details")
if prof is None:
    page_header("Data", "Issuer details")
    st.page_link(path("catalogue"), label="Back to the Company catalogue", icon=":material/arrow_back:")
    footer()
    st.stop()
e = prof.entry


def actions() -> None:
    selected = state.selection_ids()
    if issuer_id in selected:
        st.button("Selected", icon=":material/check:", disabled=True, key="iss-selected")
    else:
        if st.button(
            "Add to research",
            type="primary",
            icon=":material/playlist_add:",
            key="iss-add",
            disabled=not e.selectable or len(selected) >= SELECTION_MAX_ISSUERS,
            help=None if e.selectable else "This issuer is not selectable in its current tier or status.",
        ):
            msg = state.update_scope(ids=[*selected, issuer_id])
            state.flash(
                md_escape(msg) if msg else f"Added {plain(e.issuer.name)} to the research selection.",
                kind="warning" if msg else "success",
            )
            st.rerun()
    st.page_link(path("catalogue"), label="Back to catalogue", icon=":material/arrow_back:")


page_header(
    "Issuer details",
    plain(e.issuer.name),
    f"CIK {e.issuer.cik} · {e.classification.value.capitalize()} · "
    f"{e.business_category.value.replace('_', ' ').capitalize()}",
    actions=actions,
)

st.markdown(
    f"{badges.TIER[e.published_tier]} {badges.READINESS[e.research_readiness]}"
    + (" :orange-badge[Stale availability]" if e.is_stale else "")
    + (" :blue-badge[Foreign-domiciled]" if e.us_domiciled is False else "")
)
for r in e.failure_reasons:
    st.warning(md_escape(reason_text(r)), icon=":material/info:")

left, right = st.columns(2, gap="medium")
with left:
    with st.container(key="cii-glass-primary-identity"):
        st.markdown("### Identity")
        rows = [
            "| Field | Value |",
            "|---|---|",
            f"| CIK | `{e.issuer.cik}` |",
            f"| Tickers (observed) | {plain(', '.join(e.tickers) or 'not listed')} |",
            f"| Exchanges (observed) | {plain(', '.join(e.exchanges) or '—')} |",
            f"| Filer category | {plain(prof.filer_category or '—')} |",
            f"| Fiscal year end | {plain(prof.fiscal_year_end_mmdd or '—')} (MMDD) |",
            f"| Incorporation | {plain(e.incorporation_jurisdiction or '—')} "
            f"({plain(e.incorporation_country or '—')}) |",
            f"| Reporting status | {e.sec_reporting_status.value} |",
        ]
        st.markdown("\n".join(rows))
        if prof.former_names:
            st.markdown("**Former names**")
            st.markdown(
                "\n".join(
                    f"- {plain(n.name)} — SEC {fmt_date(n.sec_valid_from)} → {fmt_date(n.sec_valid_to)}"
                    for n in prof.former_names
                )
            )
        for s in prof.sic_observations:
            st.caption(
                f"SIC {s.sic} — {plain(s.sic_description or '')} · source {s.source.replace('_', ' ')} · "
                f"observed {fmt_date(s.first_observed_at.date())} → {fmt_date(s.last_observed_at.date())}"
            )
        for t in prof.ticker_observations:
            st.caption(
                f"Ticker {plain(t.ticker)} on {plain(t.exchange or '—')} · observed "
                f"{fmt_date(t.first_observed_at.date())} → {fmt_date(t.last_observed_at.date())}"
            )
    if prof.eligibility:
        el = prof.eligibility
        with st.container(key="cii-glass-primary-eligibility"):
            st.markdown("### Eligibility")
            st.markdown(
                f"**{el.classification.value.capitalize()}** · "
                f"{el.business_category.value.replace('_', ' ')} · decided by {el.decision_basis.value}"
            )
            st.caption(f"Rules {plain(el.rules_version)} · {plain(el.decided_by)} · {fmt_et(el.decided_at)}")
            if el.rationale:
                st.markdown("> " + md_escape(el.rationale))
            if el.reason_codes:
                st.caption("Reason codes: " + ", ".join(f"{code(c)}" for c in el.reason_codes))

with right:
    av = prof.availability
    with st.container(key="cii-glass-primary-availability"):
        st.markdown("### Availability")
        if av:
            st.caption(
                f"Window {fmt_date(av.window_start_date)} → {fmt_date(av.window_end_date)} (365 dates, ET) · "
                f"checked {fmt_et(av.check_time)}"
            )
            a, b, c = st.columns(3)
            a.metric("10-K / 10-K/A", f"{e.tenk_count} / {e.tenk_amendment_count}")
            b.metric("10-Q", e.tenq_count)
            c.metric("8-K (selected)", e.eightk_selected_count)
            rows = [
                "| Check | Result |",
                "|---|---|",
                f"| Latest tracked filing | {plain(e.latest_tracked_form or '—')} · "
                f"{fmt_date(e.latest_tracked_filing_date)} |",
                f"| Expected next report | {plain(av.expected_next_form or '—')} for period ending "
                f"{fmt_date(av.expected_period_end)} |",
                f"| Statutory / adjusted due | {fmt_date(av.statutory_due)} / {fmt_date(av.adjusted_due)} |",
                f"| Flagged overdue after | {fmt_date(av.operational_due)} |",
                f"| Expected coverage | {av.expected_coverage_status.value.replace('_', ' ')} |",
                f"| Primary document download | {av.primary_download_status.value.replace('_', ' ')} |",
                f"| Company Facts (XBRL) | {av.companyfacts_status.value.replace('_', ' ')} |",
                f"| Period / unit consistency | {av.period_consistency_status.value} / "
                f"{av.unit_consistency_status.value} |",
            ]
            st.markdown("\n".join(rows))
        if e.core_concept_coverage:
            st.markdown("**Required financial concepts**")
            cov = ["| Concept | Present | Tag | Period end |", "|---|---|---|---|"]
            for cc in e.core_concept_coverage:
                cov.append(
                    f"| {plain(cc.group.replace('_', ' '))} | {'Yes' if cc.present else '**No**'} | "
                    f"{code(cc.tag) if cc.tag else '—'} | {fmt_date(cc.period_end)} |"
                )
            st.markdown("\n".join(cov))
        if st.button(
            "Request refresh",
            icon=":material/sync:",
            key="iss-refresh",
            help="Queues an availability refresh job (15-minute cool-down).",
        ):
            try:
                job = state.services().catalogue.request_refresh(issuer_id, requested_by="ui")
                st.success(f"Refresh queued (job {job.job_id.hex[:8]}).")
            except CIIError as exc:
                st.info(exc.user_message, icon=":material/info:")
    with st.container(key="cii-glass-primary-corpus"):
        st.markdown("### Corpus")
        if prof.indexed_filings:
            st.caption(f"{prof.indexed_document_count} documents in the serving index")
            lines = ["| Form | Period | Filed | Accession |", "|---|---|---|---|"]
            for f in sorted(prof.indexed_filings, key=lambda f: f.filing_date, reverse=True):
                lines.append(
                    f"| {badges.form_badge(f.form)} | {fmt_date(f.report_date)} | {fmt_date(f.filing_date)} | "
                    f"{code(f.accession_number)} |"
                )
            st.markdown("\n".join(lines))
            st.page_link(path("sources"), label="Browse lineage in Sources & lineage", icon=":material/account_tree:")
        else:
            st.caption("No filings of this issuer are indexed for research.")

footer()
