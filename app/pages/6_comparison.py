"""Company comparison — aligned periods, non-comparability flags, never model-filled (J §7)."""

from __future__ import annotations

import streamlit as st

from app.components import state
from app.components.evidence import render_calculation, render_warnings
from app.components.finance_ui import issuer_choices, metric_picker, period_controls, results_csv, traces_json
from app.components.guard import describe, service_call
from app.components.nav import path
from app.components.safe import md_escape, plain
from app.components.shell import footer, page_header
from cii.contracts.calc import ComparisonRequest

page_header(
    "Analysis",
    "Company comparison",
    "Side-by-side metrics for 2–5 companies with fiscal-period alignment notes. Cells that cannot be "
    "computed are explained, never filled in.",
)

bundle = state.services()
metrics_list = (
    service_call(bundle.metrics.list_metrics, fallback=[], what="The metric catalogue") if bundle.metrics else []
)
metrics = {m.metric_id: m for m in metrics_list}
idx = state.catalogue_index()
names = {i: e.issuer.name for i, e in idx.items()}
eligible = issuer_choices(state.selected_entries())

with st.container(key="cii-filter-comparison"):
    if len(eligible) < 2:
        st.markdown(":material/info: **Select at least two companies with financial facts to compare.**")
        st.page_link(path("catalogue"), label="Choose companies in the catalogue", icon=":material/apartment:")
    c1, c2 = st.columns([1.2, 1.8])
    with c1:
        chosen = st.multiselect(
            "Issuers (2–5)",
            [e.issuer.issuer_id for e in eligible],
            default=[e.issuer.issuer_id for e in eligible][:5],
            format_func=lambda i: names[i],
            key="cmp-issuers",
            max_selections=5,
            filter_mode="contains",
            select_all=False,
        )
    with c2:
        picked = metric_picker(
            metrics_list,
            key="cmp-metrics",
            max_n=6,
            default=["revenue_growth_yoy_fy", "operating_margin_fy", "debt_to_equity_v1"],
            help_text="Up to six metrics.",
        )
    period = period_controls("cmp", allow_quarter=True, as_of_limit=state.catalogue_date())
    alignment = st.radio(
        "Alignment",
        ["same_fiscal_year_label", "latest_each"],
        horizontal=True,
        key="cmp-align",
        format_func=lambda a: {
            "same_fiscal_year_label": "Same fiscal-year label",
            "latest_each": "Latest of each issuer",
        }[a],
        help="Fiscal years can end on different dates; both options are flagged when they do.",
    )
    run = st.button(
        "Compare",
        type="primary",
        icon=":material/compare_arrows:",
        key="cmp-run",
        disabled=len(chosen) < 2 or not picked,
    )

inputs_signature = (tuple(chosen), tuple(picked), period.model_dump_json(), alignment)
if run:
    try:
        with st.spinner("Comparing…"):
            st.session_state["cii.cmp_result"] = bundle.finance.compare(
                ComparisonRequest(metric_ids=picked, issuer_ids=chosen, period=period, alignment=alignment)
            )
        st.session_state["cii.cmp_error"] = None
    except Exception as exc:  # CIIError or unexpected: the same message, code or reference (UI-05)
        st.session_state["cii.cmp_result"] = None  # never leave an earlier comparison on screen after a failure
        st.session_state["cii.cmp_error"] = describe(exc, what="comparison").markdown()  # escaped Markdown
    st.session_state["cii.cmp_inputs"] = inputs_signature

if err := st.session_state.get("cii.cmp_error"):
    st.error(f"**The comparison could not be completed.** {err}", icon=":material/error:")

res = st.session_state.get("cii.cmp_result")
if res is not None and st.session_state.get("cii.cmp_inputs") != inputs_signature:
    st.info(
        "The inputs changed since this comparison was run. Select **Compare** to update it.", icon=":material/info:"
    )
if res is not None:
    issuers = list(dict.fromkeys(c.issuer_id for c in res.cells))
    metric_ids = list(dict.fromkeys(c.metric_id for c in res.cells))
    st.markdown("### Side by side")
    header = "| Metric | " + " | ".join(plain(names.get(i, "—"), 40) for i in issuers) + " |"
    lines = [header, "|---|" + "---|" * len(issuers)]
    for mid in metric_ids:
        cells = []
        for iid in issuers:
            c = next((x for x in res.cells if x.metric_id == mid and x.issuer_id == iid), None)
            if c is None:
                cells.append("—")
            elif c.value is None:
                cells.append(f"_{c.status.value.replace('_', ' ')}_")
            else:
                cells.append(f"**{md_escape(c.trace.display_value)}** · {plain(c.period_label)}")
        lines.append(f"| {plain(metrics[mid].name if mid in metrics else mid, 60)} | " + " | ".join(cells) + " |")
    with st.container(key="cii-glass-solid-compare"):
        st.markdown("\n".join(lines))
    if res.alignment_notes:
        st.markdown("### Alignment notes")
        st.markdown("\n".join(f"- {md_escape(n)}" for n in res.alignment_notes))
    render_warnings(res.non_comparability, names, key="cmp-flags", title="Non-comparability")
    with st.container(horizontal=True, key="cii-cmp-downloads"):
        st.download_button(
            "Download CSV",
            results_csv(res.cells, names, metrics),
            file_name="cii-comparison.csv",
            mime="text/csv",
            icon=":material/table_view:",
            on_click="ignore",
            key="cmp-csv",
        )
        st.download_button(
            "Download traces (JSON)",
            traces_json(res.cells),
            file_name="cii-comparison-traces.json",
            mime="application/json",
            icon=":material/data_object:",
            on_click="ignore",
            key="cmp-json",
        )
    st.markdown("### Cell details")
    for n, c in enumerate(res.cells):
        title = (
            f"{names.get(c.issuer_id, '—')} · {metrics[c.metric_id].name if c.metric_id in metrics else c.metric_id}"
        )
        with st.expander(
            f"{plain(title, 110)} — {plain(c.trace.display_value or c.status.value.replace('_', ' '))}",
            icon=":material/functions:",
        ):
            render_calculation(
                c,
                issuer_name=names.get(c.issuer_id, "—"),
                metric=metrics.get(c.metric_id),
                demo=state.is_demo(),
                key=f"cmp-{n}",
            )

footer()
