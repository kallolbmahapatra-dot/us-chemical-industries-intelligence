"""Company catalogue — search, filters, results and selection (J §3)."""

from __future__ import annotations

import streamlit as st

from app.components import badges, state
from app.components.context_panel import render_selected_cards
from app.components.format import fmt_date, fmt_et
from app.components.guard import service_call
from app.components.nav import path
from app.components.safe import md_escape, plain
from app.components.shell import footer, page_header
from cii.contracts.agent import SELECTION_MAX_ISSUERS
from cii.contracts.app_views import CatalogueSearch
from cii.contracts.enums import BusinessCategory, ExchangeListingStatus, IndustryClassification, PublishedTier
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.warning_texts import reason_text

READINESS_OPTIONS = ["indexed", "facts_only", "metadata_only"]

page_header(
    "Data",
    "Company catalogue",
    "US chemical-industry issuers discovered from SEC data, with tier, research readiness and freshness. "
    "A catalogue entry alone never means an issuer is supported — check its tier and readiness.",
)

with st.container(key="cii-filter-catalogue"):
    c1, c2, c3 = st.columns([2.2, 1.2, 1.2])
    with c1:
        text = st.text_input(
            "Search", placeholder="Company name, former name, ticker or CIK", key="cat-q", max_chars=100
        )
    with c2:
        classes = st.multiselect(
            "Category",
            [IndustryClassification.CORE, IndustryClassification.ADJACENT],
            default=[IndustryClassification.CORE, IndustryClassification.ADJACENT],
            format_func=lambda c: c.value.capitalize(),
            key="cat-class",
        )
    with c3:
        tiers = st.multiselect(
            "Availability tier",
            [PublishedTier.A, PublishedTier.B, PublishedTier.C],
            default=[PublishedTier.A, PublishedTier.B],
            format_func=badges.TIER_TEXT.get,
            key="cat-tier",
        )
    c4, c5, c6, c7 = st.columns([1.6, 1.4, 1, 1], vertical_alignment="bottom")
    with c4:
        cats = st.multiselect(
            "Business category",
            list(BusinessCategory),
            format_func=lambda c: c.value.replace("_", " ").capitalize(),
            key="cat-bc",
            placeholder="All categories",
        )
    with c5:
        readiness = st.multiselect(
            "Research readiness",
            READINESS_OPTIONS,
            format_func=badges.READINESS_TEXT.get,
            key="cat-ready",
            placeholder="All",
        )
    with c6:
        foreign = st.toggle(
            "Foreign-domiciled",
            key="cat-foreign",
            help="Include issuers incorporated outside the US that are listed on a US exchange.",
        )
    with c7:
        inactive = st.toggle("Inactive", key="cat-inactive", help="Include inactive or deregistered issuers.")


def domicile(e: CatalogueEntry) -> str:
    """J §3.2: "Delaware, US" or "Incorporated in Ireland · US-listed"; unknown stays unknown (F §4.2)."""
    if e.us_domiciled is None:
        return "Unknown"
    if e.us_domiciled:
        return f"{e.incorporation_jurisdiction}, US" if e.incorporation_jurisdiction else "US"
    where = e.incorporation_jurisdiction or e.incorporation_country or "a non-US jurisdiction"
    listed = " · US-listed" if e.exchange_listing_status == ExchangeListingStatus.LISTED else ""
    return f"Incorporated in {where}{listed}"


# An emptied required filter shows no rows (with the reason) instead of being silently replaced by another
# value: the rows shown always correspond to the widgets (UI-DEF-05).
empty_filters = [label for label, value in (("Category", classes), ("Availability tier", tiers)) if not value]
if empty_filters:
    rows, total, listing = [], 0, None
else:
    query = CatalogueSearch(
        text=text or None,
        classifications=classes,
        business_categories=cats,
        include_foreign_domiciled=foreign,
        tiers=tiers,
        include_inactive=inactive,
        readiness=readiness,
        page_size=200,
    )
    with st.spinner("Searching the catalogue…"):
        listing = service_call(
            lambda: state.fetch_all(
                lambda n: state.services().catalogue.search(query.model_copy(update={"page": n})),
                key=lambda e: e.issuer.issuer_id,
            ),
            fallback=None,
            what="The catalogue search",
        )
    if listing is None:
        footer()
        st.stop()
    rows, total = listing.items, listing.total
note = state.listing_note(listing, "matching issuers") if listing is not None else None

k1, k2, k3, k4 = st.columns(4)
for col, key, label, value, help_ in (
    # The rows shown, never the service's total above a truncated list (UI-06); the note below says why.
    (
        k1,
        "shown",
        "Issuers shown",
        len(rows),
        f"{len(rows):,} of {total:,} matching issuers are shown." if note else "Matching the current filters.",
    ),
    (k2, "ready", "Research-ready", sum(e.chat_enabled for e in rows), "Indexed filings and financial facts."),
    (
        k3,
        "partial",
        "Partial (Tier B)",
        sum(e.published_tier == PublishedTier.B for e in rows),
        "Some forms, periods or concepts are missing.",
    ),
    (k4, "stale", "Stale availability", sum(e.is_stale for e in rows), "Last confirmed more than 48 hours ago."),
):
    with col, st.container(key=f"cii-kpi-{key}"):
        st.metric(label, value, help=help_)

table = [
    {
        "Company": e.issuer.name,
        "Ticker": ", ".join(e.tickers) or "—",
        "CIK": e.issuer.cik,
        "Category": f"{e.classification.value.capitalize()} · {e.business_category.value.replace('_', ' ')}",
        "Domicile": domicile(e),
        "Tier": badges.TIER_TEXT[e.published_tier],
        "Latest filing": f"{e.latest_tracked_form or '—'} · {fmt_date(e.latest_tracked_filing_date)}",
        "10-K": e.tenk_count,
        "10-K/A": e.tenk_amendment_count,
        "10-Q": e.tenq_count,
        "10-Q/A": e.tenq_amendment_count,
        "8-K": e.eightk_selected_count,
        "XBRL coverage": float(e.xbrl_coverage_ratio) if e.xbrl_coverage_ratio is not None else None,
        "Research": badges.READINESS_TEXT[e.research_readiness],
        "Last checked": fmt_et(e.last_success_at) + ("  · stale" if e.is_stale else ""),
        "Issues": len(e.failure_reasons),
        "Selectable": "Yes" if e.selectable else "No",
    }
    for e in rows
]

st.markdown(f"### Results · {len(rows)}")
if note:  # paging stopped early: bounded, repeated rows or a short service listing
    st.caption(note)
if empty_filters:
    with st.container(key="cii-glass-secondary-empty"):
        st.markdown(
            f":material/filter_alt_off: **No issuers are shown because {' and '.join(empty_filters)} "
            f"{'has' if len(empty_filters) == 1 else 'have'} no value selected.** Choose at least one value."
        )
    event = None
elif not rows:
    with st.container(key="cii-glass-secondary-empty"):
        st.markdown(
            ":material/search_off: **No issuers match these filters.** Try a shorter search, include Tier C, "
            "or turn on foreign-domiciled and inactive issuers."
        )
    event = None
else:
    event = st.dataframe(
        table,
        key="cat-table",
        hide_index=True,
        on_select="rerun",
        selection_mode="multi-row",
        height=min(44 + 35 * len(rows), 520),
        column_config={
            "Company": st.column_config.TextColumn(width="large", pinned=True),
            "CIK": st.column_config.TextColumn(width=104),
            "XBRL coverage": st.column_config.ProgressColumn(
                format="percent", min_value=0, max_value=1, help="Required financial concepts present"
            ),
            "10-K": st.column_config.NumberColumn(help="10-K filed in the last 365 days"),
            "10-K/A": st.column_config.NumberColumn(help="10-K/A amendments filed in the last 365 days"),
            "10-Q": st.column_config.NumberColumn(help="10-Q filed in the last 365 days"),
            "10-Q/A": st.column_config.NumberColumn(help="10-Q/A amendments filed in the last 365 days"),
            "8-K": st.column_config.NumberColumn(help="Selected 8-K filed in the last 365 days"),
            "Issues": st.column_config.NumberColumn(help="Availability reasons; see issuer details"),
        },
    )

picked = [rows[i] for i in (event.selection.rows if event else [])]
with st.container(horizontal=True, vertical_alignment="center", key="cii-cat-actions"):
    current = state.selection_ids()
    addable = [e for e in picked if e.selectable and e.issuer.issuer_id not in current]
    blocked = [e for e in picked if not e.selectable]
    if st.button(
        f"Add {len(addable)} to research" if addable else "Add to research",
        type="primary",
        icon=":material/playlist_add:",
        disabled=not addable,
        key="cat-add",
    ):
        ids = current + [e.issuer.issuer_id for e in addable]
        if len(ids) > SELECTION_MAX_ISSUERS:
            st.warning(f"At most {SELECTION_MAX_ISSUERS} companies can be selected; remove some first.")
        else:
            msg = state.update_scope(ids=ids)
            state.flash(
                msg or f"Added {len(addable)} compan{'y' if len(addable) == 1 else 'ies'} to the research selection.",
                kind="warning" if msg else "success",
            )
            st.rerun()
    if st.button(
        "View details",
        icon=":material/domain:",
        disabled=len(picked) != 1,
        key="cat-details",
        help="Select exactly one row to open its availability, identity and eligibility details.",
    ):
        st.session_state["cii.issuer_detail"] = picked[0].issuer.issuer_id
        st.switch_page(path("issuer"))
    st.caption(f"Select rows in the table, then add them to the research selection (max {SELECTION_MAX_ISSUERS}).")
for e in blocked:
    reasons = "; ".join(reason_text(r) for r in e.failure_reasons) or "Not selectable in its current state."
    st.warning(
        f"**{plain(e.issuer.name)}** cannot be selected ({badges.TIER_TEXT[e.published_tier]}): {md_escape(reasons)}",
        icon=":material/block:",
    )

st.markdown(f"### Selected for research · {len(state.selected_entries())}/{SELECTION_MAX_ISSUERS}")
sel = state.selected_entries()
if sel:
    cols = st.columns(min(len(sel), 3))
    for n, e in enumerate(sel):
        with cols[n % len(cols)]:
            render_selected_cards([e], key=f"cat{n}")
    st.page_link(path("research"), label="Continue to research chat", icon=":material/forum:")
else:
    st.caption("No companies selected yet.")

footer()
