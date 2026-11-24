"""Financial analysis — deterministic metrics with full traces (J §7)."""

from __future__ import annotations

import streamlit as st

from app.components import state
from app.components.evidence import render_calculation
from app.components.finance_ui import (
    issuer_choices,
    metric_picker,
    period_controls,
    policy_control,
    results_csv,
    summary_rows,
    traces_json,
)
from app.components.guard import describe, service_call
from app.components.nav import path
from app.components.safe import code, md_escape, plain
from app.components.shell import footer, page_header
from cii.contracts.calc import CalculationRequest

page_header(
    "Analysis",
    "Financial analysis",
    "Deterministic metrics computed from reported XBRL values — never estimated by a model. Every value "
    "shows its formula, inputs, period and source filings.",
)

bundle = state.services()
metrics_list = (
    service_call(bundle.metrics.list_metrics, fallback=[], what="The metric catalogue") if bundle.metrics else []
)
metrics = {m.metric_id: m for m in metrics_list}
idx = state.catalogue_index()
names = {i: e.issuer.name for i, e in idx.items()}
eligible = issuer_choices(state.selected_entries())

with st.container(key="cii-filter-financials"):
    if not eligible:
        st.markdown(
            ":material/info: **Select companies with financial facts to calculate metrics.** "
            "Research-ready and facts-only issuers qualify."
        )
        st.page_link(path("catalogue"), label="Choose companies in the catalogue", icon=":material/apartment:")
    c1, c2 = st.columns([1.2, 1.8])
    with c1:
        chosen = st.multiselect(
            "Issuers",
            [e.issuer.issuer_id for e in eligible],
            default=[e.issuer.issuer_id for e in eligible],
            format_func=lambda i: names[i],
            key="fin-issuers",
            filter_mode="contains",
            select_all=False,
            help="From your research selection (facts-enabled only).",
        )
    with c2:
        picked = metric_picker(
            metrics_list,
            key="fin-metrics",
            default=["gross_margin_fy", "operating_margin_fy", "current_ratio"],
            help_text="Definitions are listed below. Ratios use exact decimal arithmetic.",
        )
    period = period_controls("fin", as_of_limit=state.catalogue_date())
    policy = policy_control("fin-policy")
    run = st.button(
        "Calculate", type="primary", icon=":material/calculate:", key="fin-run", disabled=not (chosen and picked)
    )

inputs_signature = (tuple(chosen), tuple(picked), period.model_dump_json(), policy)
if run:
    st.session_state["cii.fin_inputs"] = inputs_signature
    results, errors = [], []
    with st.spinner("Calculating…"):
        for iid in chosen:
            for mid in picked:
                try:
                    results.append(
                        bundle.finance.calculate(
                            CalculationRequest(metric_id=mid, issuer_id=iid, period=period, selection_policy=policy)
                        )
                    )
                except Exception as exc:  # any failure is reported per cell; other results are kept (UI-05)
                    failure = describe(exc, what="calculation")
                    metric_name = metrics[mid].name if mid in metrics else mid
                    errors.append(
                        f"**{plain(names.get(iid, 'Issuer'), 60)} · {plain(metric_name)}:** {failure.markdown()}"
                    )
    st.session_state["cii.fin_results"] = results
    st.session_state["cii.fin_errors"] = errors  # escaped Markdown

results = st.session_state.get("cii.fin_results") or []
for msg in st.session_state.get("cii.fin_errors") or []:
    st.error(msg, icon=":material/error:")

if results and st.session_state.get("cii.fin_inputs") != inputs_signature:
    st.info(
        "The inputs changed since these results were calculated. Select **Calculate** to update them.",
        icon=":material/info:",
    )
if results:
    st.markdown(f"### Results · {len(results)}")
    st.dataframe(
        summary_rows(results, names, metrics),
        hide_index=True,
        key="fin-table",
        column_config={"Issuer": st.column_config.TextColumn(pinned=True)},
    )
    with st.container(horizontal=True, key="cii-fin-downloads"):
        st.download_button(
            "Download CSV",
            results_csv(results, names, metrics),
            file_name="cii-metrics.csv",
            mime="text/csv",
            icon=":material/table_view:",
            on_click="ignore",
            key="fin-csv",
        )
        st.download_button(
            "Download traces (JSON)",
            traces_json(results),
            file_name="cii-traces.json",
            mime="application/json",
            icon=":material/data_object:",
            on_click="ignore",
            key="fin-json",
        )
        if state.is_demo():
            st.caption(":material/science: Synthetic demo values — not real company data.")
    st.markdown("### Calculation details")
    for n, r in enumerate(results):
        label = (
            f"{names.get(r.issuer_id, '—')} · {metrics[r.metric_id].name if r.metric_id in metrics else r.metric_id}"
        )
        value = r.trace.display_value or r.status.value.replace("_", " ")
        with st.expander(f"{plain(label, 110)} — {plain(value)}", expanded=n == 0, icon=":material/functions:"):
            render_calculation(
                r,
                issuer_name=names.get(r.issuer_id, "—"),
                metric=metrics.get(r.metric_id),
                demo=state.is_demo(),
                key=f"fin-{n}",
            )
elif eligible:
    with st.container(key="cii-glass-secondary-fin-empty"):
        st.markdown(":material/calculate: Choose issuers, metrics and a period, then select **Calculate**.")

with st.expander("Metric catalogue · definitions and non-equivalence notes", icon=":material/menu_book:"):
    for m in metrics_list:
        st.markdown(f"**{md_escape(m.name)}** · {code(m.formula)}  \n{md_escape(m.definition)}")
        if m.not_equivalent_to:
            st.caption("Not equivalent to: " + "; ".join(md_escape(x) for x in m.not_equivalent_to))

footer()
