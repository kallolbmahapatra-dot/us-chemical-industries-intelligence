"""Sources & lineage — read-only filing registry browser (J §8)."""

from __future__ import annotations

import streamlit as st

from app.components import badges, state
from app.components.context_panel import fiscal_year_options
from app.components.evidence import sec_links
from app.components.format import fmt_bytes, fmt_date
from app.components.guard import service_call
from app.components.safe import code, plain
from app.components.shell import footer, page_header
from cii.contracts.app_views import FilingSearch
from cii.contracts.enums import FormFamily
from cii.contracts.ids import ACCESSION_RE

page_header(
    "Data",
    "Sources & lineage",
    "Every filing CII knows about, with its processing stages and stored artifacts. Read-only; storage "
    "locations and full hashes are shown only to administrators.",
)

lineage = state.services().lineage
if lineage is None:
    st.info("The filing registry browser is not available from the configured services.")
    footer()
    st.stop()

idx = state.catalogue_index()
names = {i: e.issuer.name for i, e in idx.items()}
selected = state.selection_ids()

with st.container(key="cii-filter-sources"):
    c1, c2, c3, c4 = st.columns([2, 1.3, 1, 1.4])
    with c1:
        issuers = st.multiselect(
            "Issuers",
            sorted(idx, key=lambda i: names[i]),
            default=[i for i in selected if i in idx],  # a selected issuer the catalogue no longer lists (UI-06)
            format_func=lambda i: names[i],
            key="src-issuers",
            placeholder="All issuers",
            filter_mode="contains",
            select_all=False,
        )
    with c2:
        forms = st.multiselect(
            "Form",
            [FormFamily.TEN_K, FormFamily.TEN_Q, FormFamily.EIGHT_K],
            format_func=lambda f: f.value,
            key="src-forms",
            placeholder="All forms",
        )
    with c3:
        years = st.multiselect(
            "Fiscal year", fiscal_year_options(), format_func=lambda y: f"FY{y}", key="src-years", placeholder="All"
        )
    with c4:
        acc = st.text_input("Accession", placeholder="0000000000-00-000000", key="src-acc", max_chars=20)

# Validate before building the request: an invalid value used to raise a Pydantic error that replaced the page
# (and logged the typed text). A partial or malformed value is not applied and says why (UI-DEF-04).
acc_text = (acc or "").strip()
acc_value = acc_text if ACCESSION_RE.match(acc_text) else None
if acc_text and acc_value is None:
    st.warning(
        "The accession filter is not applied: enter the full accession number in the form "
        "`0000000000-00-000000` (10 digits, 2 digits, 6 digits).",
        icon=":material/edit_note:",
    )
search = FilingSearch(issuer_ids=issuers, form_families=forms, fiscal_years=years, accession=acc_value, page_size=200)
with st.spinner("Loading filings…"):
    listing = service_call(
        lambda: state.fetch_all(
            lambda n: lineage.list_filings(search.model_copy(update={"page": n})),
            key=lambda r: (r.filing.accession_number, r.issuer.issuer_id),
        ),
        fallback=None,
        what="The filing registry",
    )
if listing is None:
    footer()
    st.stop()
rows = listing.items
# Never a total above a truncated list (UI-DEF-08, UI-06): "N of M" with the reason when paging stopped early.
note = state.listing_note(listing, "filings")
st.markdown(f"### Filings · {len(rows):,} of {listing.total:,}" if note else f"### Filings · {len(rows)}")
if note:
    st.caption(note)
if not rows:
    with st.container(key="cii-glass-secondary-src-empty"):
        st.markdown(":material/search_off: No filings match these filters.")
    footer()
    st.stop()

table = [
    {
        "Filed": fmt_date(r.filing.filing_date),
        "Issuer": r.issuer.name,
        "Form": r.filing.form,
        "Period": fmt_date(r.filing.report_date),
        "Accession": r.filing.accession_number,
        "Fetch": r.fetch_status.value.replace("_", " "),
        "Parse": r.parse_status.value.replace("_", " "),
        "Validate": r.validate_status.value.replace("_", " "),
        "Index": r.index_status.value.replace("_", " "),
        "Sections": r.section_count,
        "Chunks": r.chunk_count,
        "Serving index": "Yes" if r.in_serving_index else "No",
    }
    for r in rows
]
event = st.dataframe(
    table,
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    key="src-table",
    height=min(44 + 35 * len(rows), 460),
    column_config={"Issuer": st.column_config.TextColumn(pinned=True, width="medium")},
)

sel = event.selection.rows if event else []
if not sel:
    st.caption(":material/touch_app: Select a filing to see its artifacts, stages and SEC links.")
else:
    r = rows[sel[0]]
    with st.container(key="cii-glass-primary-filing"):
        st.markdown(
            f"{badges.form_badge(r.filing.form)} **{plain(r.issuer.name)}** · filed "
            f"{fmt_date(r.filing.filing_date)} · period {fmt_date(r.filing.report_date)}"
        )
        st.caption(
            f"Accession {code(r.filing.accession_number)} · archive CIK "
            f"{r.filing.archive_cik or 'unverified'} · fiscal year "
            f"{('FY' + str(r.fiscal_year)) if r.fiscal_year else '—'}"
        )
        sec_links(
            r.filing.sec_primary_document_url,
            r.filing.sec_filing_index_url,
            accession=r.filing.accession_number,
            archive_cik=r.filing.archive_cik,
            demo=state.is_demo(),
            key="src-sel",
        )
        stages = " → ".join(
            f"{name} {badges.STAGE[s]}"
            for name, s in (
                ("Fetch", r.fetch_status),
                ("Parse", r.parse_status),
                ("Validate", r.validate_status),
                ("Index", r.index_status),
            )
        )
        st.markdown(stages)
        st.markdown(f"**Artifacts** · {len(r.artifacts)} · {r.section_count} sections · {r.chunk_count} chunks")
        lines = ["| Type | Document | SHA-256 (prefix) | Size | Revision | Status |", "|---|---|---|---|---|---|"]
        for a in r.artifacts:
            lines.append(
                f"| {a.artifact_type.value.replace('_', ' ')} | {plain(a.document_name or '—')} | "
                f"`{a.sha256_prefix}…` | {fmt_bytes(a.size_bytes)} | {a.revision} | {a.status.value} |"
            )
        st.markdown("\n".join(lines))

footer()
