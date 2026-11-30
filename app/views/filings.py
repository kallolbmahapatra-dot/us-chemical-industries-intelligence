"""Filing & evidence explorer: filing registry, original-artifact identity (SHA-256), processing stages, sections."""

from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from api_contract.models import FilingFilters, FormCode
from app import state
from app.components import selection
from app.components.chips import banner, chip, render_chips, show_provenance
from app.components.format import fmt_bytes, fmt_date, fmt_et
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import code, paragraph, plain
from app.components.sec_links import is_valid_archive_url
from app.components.tables import FILING_COLUMN_CONFIG, filing_frame

client = state.client()
index = state.catalogue_index()
page_header("Filings & evidence", "Trace every answer back: filing → SEC source URL → original artifact → SHA-256 → parsed sections.")

with st.expander("Filters", expanded=True, icon=":material/filter_alt:"):
    c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
    ciks = c1.multiselect("Issuer", sorted(index, key=lambda c: index[c].name.lower()), format_func=lambda c: selection.label_for(index[c]), key="cii-fl-cik", default=[c for c in state.selection() if c in index][:3])
    forms = c2.multiselect("Form", [FormCode.F_10K.value, FormCode.F_10Q.value, FormCode.F_8K.value], key="cii-fl-form")
    start = c3.date_input("Filed from", value=None, key="cii-fl-from", format="YYYY-MM-DD")
    end = c4.date_input("Filed to", value=None, key="cii-fl-to", format="YYYY-MM-DD")
    proc = st.multiselect("Processing status", ["complete", "partial", "in_progress", "failed", "not_started"], format_func=lambda v: v.replace("_", " ").capitalize(), key="cii-fl-proc")

if start and end and start > end:
    banner("bad", "<b>The date range is reversed.</b> 'Filed from' must not be after 'Filed to'.")
    st.stop()
filters = FilingFilters(cik=ciks, form=[FormCode(f) for f in forms], filed_from=start, filed_to=end, processing=proc, limit=100)  # type: ignore[arg-type]
page = call(lambda: client.list_filings(filters), what="The filing registry")
if page is None:
    footer()
    st.stop()
show_provenance(page)

items = page.data.items
st.markdown(f"**{page.data.total if page.data.total is not None else len(items):,}** filing(s) match" + (f" · showing the first {len(items)}" if page.data.next_cursor else ""))
if not items:
    banner("warn", "<b>No filings match.</b> Widen the filters.")
    footer(page)
    st.stop()
st.dataframe(filing_frame(items), hide_index=True, width="stretch", height=min(420, 38 + 35 * len(items)), key="cii-fl-table",
             column_config=FILING_COLUMN_CONFIG)

by_acc = {f"{f.cik}|{f.accession}": f for f in items}
preselect = state.current_filing()
default_key = f"{preselect[0]}|{preselect[1]}" if preselect and f"{preselect[0]}|{preselect[1]}" in by_acc else None
key = st.selectbox("Inspect a filing", list(by_acc), index=list(by_acc).index(default_key) if default_key else None, format_func=lambda k: f"{by_acc[k].issuer_name.split(' (')[0]} · {by_acc[k].form.value} · filed {fmt_date(by_acc[k].filing_date)} · {by_acc[k].accession}", placeholder="Choose a filing", key="cii-fl-pick")
if key is None:
    st.info("Choose a filing to see its original artifacts, hashes, processing stages and parsed sections.", icon=":material/info:")
    footer(page)
    st.stop()
summary = by_acc[key]
detail = call(lambda: client.get_filing(summary.cik, summary.accession), what="The filing lineage")
if detail is None:
    footer(page)
    st.stop()
f = detail.data

st.subheader(f"{plain(f.issuer_name)} · {plain(f.form.value)} · filed {plain(fmt_date(f.filing_date))}")
render_chips(chip(f"Processing: {f.processing.replace('_', ' ')}", {"complete": "ok", "partial": "warn", "in_progress": "info", "failed": "bad", "not_started": "unavailable"}[f.processing]),
             chip("Index ready" if f.index_ready else "Not indexed", "ok" if f.index_ready else "neutral"),
             chip("Amendment" if f.is_amendment else "Original filing", "warn" if f.is_amendment else "neutral"))
st.html(
    '<dl class="cii-dl">'
    f"<dt>Accession</dt><dd style=\"font-family:var(--cii-mono)\">{escape(f.accession)}</dd>"
    f"<dt>CIK</dt><dd style=\"font-family:var(--cii-mono)\">{escape(f.cik)}</dd>"
    f"<dt>Period of report</dt><dd>{escape(fmt_date(f.period_of_report))}</dd>"
    f"<dt>Primary document</dt><dd>{escape(f.primary_document)}</dd>"
    + (f"<dt>8-K items</dt><dd>{escape(', '.join(f.items))}</dd>" if f.items else "")
    + "</dl>"
)
doc_ok = is_valid_archive_url(f.sec_document_url, accession=f.accession, cik=f.cik)
idx_ok = is_valid_archive_url(f.sec_index_url, accession=f.accession, cik=f.cik)
lc = st.columns(4)
if doc_ok:
    lc[0].link_button("Open on SEC.gov", f.sec_document_url or "", icon=":material/open_in_new:", key="cii-fl-doc")
if idx_ok:
    lc[1].link_button("Filing index", f.sec_index_url or "", icon=":material/folder_open:", key="cii-fl-idx")
if not (doc_ok or idx_ok):
    st.caption("No verified SEC URL is available for this filing (the backend sends a link only when it has verified it).")

left, right = st.columns([3, 2], gap="large")
with left:
    st.markdown("**Original artifacts**")
    st.caption("SHA-256 is computed over the original uncompressed bytes. 'Preserved' means the original is archived in object storage.")
    st.dataframe(
        pd.DataFrame([{"Kind": a.kind.replace("_", " "), "Document": a.document_name, "Type": a.content_type, "Size": fmt_bytes(a.size_bytes), "Preserved": "Yes" if a.preserved else "No", "Retrieved": fmt_et(a.retrieved_at), "SHA-256": a.sha256} for a in f.artifacts]),
        hide_index=True, width="stretch", key="cii-fl-artifacts",
    )
    st.markdown("**Parsed sections**")
    if not f.sections:
        st.caption("No parsed sections yet for this filing.")
    else:
        st.dataframe(pd.DataFrame([{"Section": s.label, "Chunks": s.chunk_count, "Parse confidence": (s.parse_confidence or "—"), "Citation locator": s.locator} for s in f.sections]), hide_index=True, width="stretch", key="cii-fl-sections")
        sec_pick = st.selectbox("Preview a section excerpt", [s.section_id for s in f.sections], format_func=lambda sid: next(s.label for s in f.sections if s.section_id == sid), index=None, placeholder="Choose a section", key="cii-fl-sec")
        if sec_pick:
            ex = call(lambda: client.get_section(f.cik, f.accession, sec_pick), what="The section excerpt")
            if ex is not None:
                with st.container(border=True):
                    st.markdown(paragraph(ex.data.text))
                    st.caption(f"{plain(ex.data.label)} · locator {code(ex.data.locator)}" + (" · excerpt truncated" if ex.data.truncated else "") + (f" · {len(ex.data.chunk_ids)} chunk(s)" if ex.data.chunk_ids else ""))
with right:
    st.markdown("**Processing stages**")
    glyph = {"succeeded": "✓", "partial": "◐", "running": "●", "pending": "○", "failed": "✕", "skipped": "–"}
    st.markdown("\n".join(f"- {glyph[s.state.value]} **{plain(s.stage.replace('_', ' '))}** — {plain(s.state.value)}" + (f" · {plain(fmt_et(s.completed_at))}" if s.completed_at else "") + (f" · {plain(s.message)}" if s.message else "") for s in f.stages))
    st.markdown("**XBRL**")
    st.caption(f"{'Available' if f.xbrl.available else 'Not available'} · {f.xbrl.fact_count:,} fact(s)" + (f" · taxonomy {plain(f.xbrl.taxonomy)}" if f.xbrl.taxonomy else ""))
    st.caption(f"{f.chunk_count:,} canonical chunk(s)")
footer(detail)
