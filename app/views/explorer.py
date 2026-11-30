"""Issuer explorer: searchable, filterable catalogue with ordered multi-select (ADR-0017 D-04)."""

from __future__ import annotations

from datetime import UTC, datetime

import streamlit as st

from api_contract.models import AvailabilityTier, Classification, FormCode, IssuerFilters
from app import state
from app.api.errors import ApiError
from app.components import selection
from app.components.chips import banner, show_provenance
from app.components.format import fmt_utc
from app.components.guard import call, show_error
from app.components.layout import footer, page_header
from app.components.safe import plain
from app.components.tables import ISSUER_COLUMN_CONFIG, issuer_frame
from app.domain.ordering import not_selectable_reason, order_by_recency, plan_research_context

client = state.client()
cap = state.cap()  # explicit selection cap
context_cap = state.context_cap()  # D-04 research-context cap
page_header("Issuer explorer", "Search the US chemical-issuer catalogue and choose companies for research. CIK is the identity; tickers are dated aliases.")

facets = call(lambda: client.get_facets(), what="Catalogue filters", quiet=True)

# ------------------------------------------------------------------------------------------ filters
with st.expander("Filters", expanded=True, icon=":material/filter_alt:"):
    r1 = st.columns([2, 2, 2])
    query = r1[0].text_input("Search", key="cii-ex-q", placeholder="Name, former name, ticker or CIK", max_chars=100)
    classes = r1[1].multiselect(
        "Classification",
        options=[c.value for c in Classification],
        default=[Classification.CORE.value, Classification.ADJACENT.value],
        format_func=lambda v: {"core": "Core", "adjacent": "Adjacent", "review_required": "Review required"}[v],
        key="cii-ex-class",
        help="Core and adjacent issuers are in the research universe. Review-required issuers await classification review.",
    )
    domicile = r1[2].radio(
        "Domicile",
        options=["us", "foreign", "all"],
        format_func=lambda v: {"us": "US-domiciled", "foreign": "Foreign-domiciled, US-listed", "all": "Both"}[v],
        key="cii-ex-dom",
        horizontal=True,
        help="Domicile is where the issuer is incorporated, not where it trades.",
    )
    r2 = st.columns([2, 2, 2, 2])
    cat_options = [f.value for f in facets.data.business_categories] if facets else []
    categories = r2[0].multiselect("Business category", cat_options, key="cii-ex-cat")
    sic_options = {f.value: f.label for f in facets.data.sic_codes} if facets else {}
    sics = r2[1].multiselect("SIC", list(sic_options), format_func=lambda v: sic_options.get(v, v), key="cii-ex-sic")
    tiers = r2[2].multiselect(
        "Data availability",
        [t.value for t in AvailabilityTier],
        format_func=lambda v: {"A": "A · Ready", "B": "B · Partial", "C": "C · Unavailable"}[v],
        key="cii-ex-tier",
    )
    has_forms = r2[3].multiselect(
        "Has filing (365 days)",
        [f.value for f in (FormCode.F_10K, FormCode.F_10Q, FormCode.F_8K)],
        key="cii-ex-forms",
        help="Only issuers with at least one filing of every chosen form in the trailing 365 days.",
    )
    ready_only = st.toggle("Research-ready only", key="cii-ex-ready", help="Parsed, indexed and available to the assistant.")

filters = IssuerFilters(
    q=query or None,
    classification=[Classification(c) for c in classes],
    domicile=domicile,
    research_ready=True if ready_only else None,
    availability_tier=[AvailabilityTier(t) for t in tiers],
    business_category=categories,
    sic=sics,
    has_form=[FormCode(f) for f in has_forms],
)

try:
    rows = client.list_all_issuers(filters)
    total_fetch = client.list_issuers(filters.model_copy(update={"limit": 1}))
except ApiError as exc:
    show_error(exc, what="The issuer catalogue")
    footer()
    st.stop()

show_provenance(total_fetch)

index = state.catalogue_index()
now = datetime.now(UTC)
selected = state.selection()
ready_rows = [i for i in rows if i.research_ready]
st.markdown(
    f"**{len(rows):,}** issuers match · **{len(ready_rows):,}** research-ready · "
    f"**{len(selected)}/{cap}** selected"
    + (f" · catalogue snapshot {plain(fmt_utc(total_fetch.data.snapshot_at))}" if total_fetch.data.snapshot_at else "")
)
if domicile == "us":
    st.caption("Showing US-domiciled issuers. Switch Domicile to include foreign-domiciled issuers listed in the US.")

# ------------------------------------------------------------------------------------------ selection
pickable = [i for i in rows if not_selectable_reason(i) is None]
option_ciks = list(dict.fromkeys([*selected, *[i.cik for i in pickable]]))
labels = {c: selection.label_for(index[c]) for c in option_ciks if c in index}
option_ciks = [c for c in option_ciks if c in labels]
st.session_state[selection.PICKER_KEY] = [c for c in selected if c in labels]  # keep the widget in sync with the ordered state

left, right = st.columns([5, 2], vertical_alignment="bottom")
left.multiselect(
    "Companies for research (type to search; order of selection is kept)",
    options=option_ciks,
    format_func=lambda c: labels.get(c, c),
    key=selection.PICKER_KEY,
    max_selections=cap,
    on_change=selection.on_picker_change,
    placeholder="Search by name, ticker or CIK",
    help=f"At most {cap} companies. Issuers in tier C or under classification review cannot be selected.",
)
with right:
    shown_ready = order_by_recency(i for i in ready_rows if i.cik not in selected)
    room = max(0, cap - len(selected))

    def _add_recent() -> None:
        current = state.selection()
        current.extend(i.cik for i in shown_ready[:room])
        state.set_selection(current)
        selection._push_to_picker()

    st.button(
        f"Add most recent research-ready shown (up to {room})",
        key="cii-ex-add-recent",
        on_click=_add_recent,
        disabled=room == 0 or not shown_ready,
        help="Newest qualifying filing first; ties by CIK ascending (the D-04 rule).",
        width="stretch",
    )

if len(selected) >= cap:
    banner("info", f"<b>Selection limit reached.</b> You can select at most {cap} issuers. Remove one to add another.")

with st.expander("How the research order is decided", icon=":material/low_priority:"):
    st.markdown(
        f"""When more than {context_cap} research-ready issuers could qualify, a question uses them in this order (ADR-0017 D-04):

1. Issuers **you selected**, in the order you selected them.
2. For a question about the whole industry: the research-ready issuers whose filings **match the question best**.
3. Remaining eligible issuers by **most recent qualifying filing date**, newest first.
4. Ties broken by **CIK ascending**.

At most **{context_cap}** research-ready issuers are used. Selected issuers that are not research-ready are kept for financial
pages but left out of research questions."""
    )
    plan = plan_research_context(selected, index.values(), scope=state.scope(), cap=context_cap)
    if plan.effective:
        names = [index[c].name.split(" (")[0] for c in plan.effective if c in index]
        st.caption("Current research order: " + " → ".join(plain(n) for n in names))

# ------------------------------------------------------------------------------------------ table
if not rows:
    banner("warn", "<b>No issuers match these filters.</b> Widen the filters or clear the search.")
else:
    frame = issuer_frame(rows, selected, now)
    st.dataframe(frame, hide_index=True, width="stretch", column_config=ISSUER_COLUMN_CONFIG, height=min(640, 38 + 35 * len(frame)), key="cii-ex-table")
    st.caption("Click a column header to sort. Cells are plain text; 'Order' shows your selection order.")

    open_col, btn_col = st.columns([5, 2], vertical_alignment="bottom")
    chosen = open_col.selectbox(
        "Open issuer detail",
        options=[i.cik for i in rows],
        format_func=lambda c: selection.label_for(next(i for i in rows if i.cik == c)),
        key="cii-ex-open",
        index=None,
        placeholder="Choose an issuer",
    )
    if btn_col.button("Open detail", key="cii-ex-open-btn", disabled=chosen is None, width="stretch") and chosen:
        state.open_issuer(chosen)
        st.switch_page("views/issuer.py")

footer(total_fetch)
