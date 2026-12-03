"""Trace dashboard (Track B): how each answer was produced, step by step.

Every research run is a trace. Its spans are the graph nodes the run executed (ingress, policy gate, planner,
executor, synthesizer, critic, finalize), each with its duration, status, language-model calls and tool calls;
then the evidence the answer could cite, with its SEC provenance and citation check, the critic's verdict, the
token usage and the final answer. Everything shown comes from the run records the backend stores (contract 1.4.0).

Privacy: a visitor sees the full traces of their own session only. The "All visitors" panel shows anonymous
aggregates (counts and timings), never another visitor's question, answer, companies or run id.
"""

from __future__ import annotations

from datetime import UTC, datetime

import altair as alt
import pandas as pd
import streamlit as st

from app import state
from app.components.charts import FONT, GRID, INK, MUTED, SURFACE
from app.components.chips import banner, chip, render_chips, show_provenance
from app.components.format import relative
from app.components.guard import call
from app.components.layout import footer, page_header
from app.components.safe import code, paragraph, plain
from app.components.sec_links import is_sec_url

STATUS_KIND = {
    "completed": "good", "succeeded": "good", "ok": "good", "pass": "good",
    "abstained": "warn", "needs_clarification": "warn", "partial": "warn", "skipped": "neutral", "repair": "warn",
    "refused": "info", "running": "info",
    "failed": "bad", "timed_out": "bad", "budget_exhausted": "bad", "error": "bad", "timeout": "bad",
    "abstain": "warn", "refuse": "info",
}
NODE_COLOR = {
    "ingress": "#8a94a6", "policy_gate": "#6c5dd3", "planner": "#257de0", "executor": "#0f9d8a",
    "synthesizer": "#e07b25", "critic": "#3d5a80", "finalize": "#566477",
}
FAILED_COLOR = "#d93025"


def _kind(value: str | None) -> str:
    return STATUS_KIND.get((value or "").lower(), "neutral")


def _ms(value: int | None) -> str:
    if value is None:
        return "—"
    return f"{value / 1000:.1f} s" if value >= 1000 else f"{value} ms"


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _timeline(detail) -> alt.LayerChart:  # type: ignore[no-untyped-def]
    rows = []
    total = max((span.offset_ms + span.duration_ms for span in detail.spans), default=0)
    sliver = max(1.0, total * 0.006)  # a step faster than the chart's resolution still shows as a visible sliver
    for span in detail.spans:
        label = f"{span.step_no}. {span.node}"
        failed = span.status != "succeeded"
        rows.append({
            "span": label, "start": span.offset_ms, "end": span.offset_ms + max(float(span.duration_ms), sliver),
            "duration": _ms(span.duration_ms) + (f" · {span.status.replace('_', ' ')}" if failed else ""),
            "status": span.status, "node": span.node,
            "color": FAILED_COLOR if failed else NODE_COLOR.get(span.node, "#257de0"),
            "tools": ", ".join(f"{t.tool} ({t.status}, {_ms(t.duration_ms)})" for t in span.tool_calls) or "—",
            "llm": span.llm_calls,
        })
    df = pd.DataFrame(rows)
    order = [r["span"] for r in rows]
    base = alt.Chart(df).encode(
        y=alt.Y("span:N", sort=order, title=None,
                axis=alt.Axis(labelFont=FONT, labelColor=INK, labelFontSize=12, labelOverlap=False, labelLimit=180)),
    )
    bars = base.mark_bar(cornerRadius=3, height=18).encode(
        x=alt.X("start:Q", title="Milliseconds from the first step", axis=alt.Axis(grid=True, format=",.0f", tickMinStep=1),
                scale=alt.Scale(domain=[0, max(10.0, total * 1.12)], nice=False)),  # room for the duration labels
        x2="end:Q",
        color=alt.Color("color:N", scale=None, legend=None),
        tooltip=[
            alt.Tooltip("span:N", title="Step"), alt.Tooltip("status:N", title="Status"),
            alt.Tooltip("duration:N", title="Duration"), alt.Tooltip("llm:Q", title="Model calls"),
            alt.Tooltip("tools:N", title="Tool calls"),
        ],
    )
    text = base.mark_text(align="left", dx=4, color=MUTED, fontSize=11, font=FONT).encode(
        x="end:Q", text="duration:N"
    )
    return (
        (bars + text)
        .properties(height=alt.Step(30), background=SURFACE)
        .configure_view(strokeWidth=0)
        .configure_axis(gridColor=GRID, labelColor=MUTED, titleColor=MUTED, labelFont=FONT, titleFont=FONT)
    )


def _render_detail(detail) -> None:  # type: ignore[no-untyped-def]
    s = detail.summary
    st.markdown(f"#### Trace {code(s.trace_id)}")
    render_chips(
        chip(s.status.replace("_", " "), _kind(s.status)),
        chip(f"Model {s.model_id or 'none'}", "neutral"),
        chip(f"Latency {_ms(s.latency_ms)}", "neutral"),
        chip(f"{_n(s.step_count, 'step')} · {_n(s.tool_call_count, 'tool call')}", "neutral"),
        chip(f"Tokens {s.prompt_tokens:,} in / {s.completion_tokens:,} out", "neutral"),
        chip(f"Plan: {(s.plan_source or 'none').replace('_', ' ')}", "neutral"),
    )
    if s.question:
        st.markdown(f"**Question:** {plain(s.question, 600)}")
    meta = [
        f"Intent {code(s.intent or '—')}",
        f"Policy {code(s.policy_decision or '—')}",
        f"Graph {code(detail.graph_version)}",
        f"Prompt strategy {code(detail.prompt_strategy or '—')}",
        f"Index {code(detail.index_id or 'none (no retrieval in this run)')}",
        f"Repairs {detail.repair_count}",
    ]
    if s.companies:
        meta.append("Companies " + ", ".join(plain(c, 80) for c in s.companies))
    st.caption(" · ".join(meta))
    if detail.error_code:
        banner("bad", f"<b>Run error {plain(detail.error_code)}.</b> {plain(detail.error_message or '', 280)}")

    st.markdown("##### 1 · Execution timeline (span hierarchy)")
    st.caption(
        "Each bar is one graph node of this run, in execution order: the run is the parent span and every node "
        "span is its child; tool calls are listed inside the node that made them. A step that did not succeed is red and labelled with its status."
    )
    if detail.spans:
        st.altair_chart(_timeline(detail), width="stretch", key="cii-trace-timeline")
        rows = []
        for span in detail.spans:
            rows.append({
                "Step": span.step_no, "Node (agent)": span.node, "Status": span.status, "Start +ms": span.offset_ms,
                "Duration": _ms(span.duration_ms), "Model calls": span.llm_calls,
                "Tool calls": len(span.tool_calls), "Error": span.error_code or "", "Responsibility": span.role,
            })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", key="cii-trace-spans")
    else:
        st.info("This run recorded no steps.", icon=":material/info:")

    st.markdown("##### 2 · Tool calls")
    tool_rows = [
        {"Node": span.node, "Call": t.call_id, "Tool": t.tool, "Status": t.status, "Duration": _ms(t.duration_ms),
         "Error": t.error_code or ""}
        for span in detail.spans for t in span.tool_calls
    ]
    if detail.plan:
        st.caption("Planned steps: " + " → ".join(f"{code(p.call_id)} {plain(p.tool)}" for p in detail.plan))
    if tool_rows:
        st.dataframe(pd.DataFrame(tool_rows), hide_index=True, width="stretch", key="cii-trace-tools")
    else:
        st.caption("No tool was called (the run ended before the executor, e.g. a refusal or a clarification).")

    st.markdown("##### 3 · Evidence and provenance")
    if detail.evidence:
        ev_rows = []
        for e in detail.evidence:
            ev_rows.append({
                "Label": e.label, "Kind": e.kind, "Cited": "yes" if e.cited else "no",
                "Citation check": e.validation_status or "—", "Company": e.company or "",
                "Form": e.form or "", "Filed": e.filing_date.isoformat() if e.filing_date else "",
                "Period end": e.period_end.isoformat() if e.period_end else "", "Section": e.section or "",
                "Accession": e.accession or "",
                "SEC document": e.sec_url if e.sec_url and is_sec_url(e.sec_url) else None,
            })
        st.dataframe(
            pd.DataFrame(ev_rows), hide_index=True, width="stretch", key="cii-trace-evidence",
            column_config={"SEC document": st.column_config.LinkColumn("SEC document", display_text="sec.gov")},
        )
    else:
        st.caption("No evidence items were recorded for this run.")

    st.markdown("##### 4 · Validation and model usage")
    c1, c2 = st.columns(2)
    with c1:
        render_chips(chip(f"Critic verdict: {detail.critic_verdict or 'not reached'}", _kind(detail.critic_verdict)))
        for v in detail.citation_violations:
            st.markdown(f"- Citation issue {code(v)}")
        for f in detail.critic_findings:
            st.markdown(f"- {plain(f, 200)}")
        for w in detail.warnings:
            st.markdown(f"- Warning {code(w.code)}: {plain(w.message, 240)}")
        if not (detail.citation_violations or detail.critic_findings or detail.warnings):
            st.caption("No critic findings, citation issues or warnings.")
    with c2:
        if detail.tokens:
            st.dataframe(
                pd.DataFrame([
                    {"Stage": t.stage, "Calls": t.calls, "Prompt tokens": t.prompt_tokens,
                     "Completion tokens": t.completion_tokens, "Estimated": t.estimated}
                    for t in detail.tokens
                ]),
                hide_index=True, width="stretch", key="cii-trace-tokens",
            )
        else:
            st.caption("No language-model call in this run.")
        if detail.prompt_versions:
            st.caption("Prompt versions: " + ", ".join(f"{plain(k)} {code(v)}" for k, v in detail.prompt_versions.items()))

    st.markdown("##### 5 · Final answer")
    if detail.answer_markdown:
        with st.expander("Answer as recorded", icon=":material/article:"):
            st.markdown(paragraph(detail.answer_markdown, 6000))
    else:
        st.caption("No answer text was recorded (refused, clarification or failed run).")


def _render_aggregate(agg) -> None:  # type: ignore[no-untyped-def]
    if agg.runs == 0:
        st.caption("No research runs have been recorded yet.")
        return
    window = ""
    if agg.since and agg.until:
        window = f" between {agg.since:%Y-%m-%d %H:%M} and {agg.until:%Y-%m-%d %H:%M} UTC"
    st.caption(f"The {agg.runs} most recent runs of all visitors{window}. Counts and timings only.")
    k = st.columns(4)
    completed = agg.status_counts.get("completed", 0)
    k[0].metric("Runs", f"{agg.runs}")
    k[1].metric("Completed", f"{completed} ({completed * 100 // max(agg.runs, 1)}%)")
    k[2].metric("Latency p50 / p95", f"{_ms(agg.latency_p50_ms)} / {_ms(agg.latency_p95_ms)}")
    k[3].metric("Model calls · tokens", f"{agg.llm_calls} · {agg.prompt_tokens + agg.completion_tokens:,}")
    c1, c2 = st.columns(2)
    with c1:
        if agg.nodes:
            df = pd.DataFrame([{"Node": n.node, "Spans": n.spans, "Failed": n.failed, "Mean ms": n.mean_ms, "p95 ms": n.p95_ms} for n in agg.nodes])
            chart = (
                alt.Chart(df).mark_bar(cornerRadius=3, color="#257de0")
                .encode(y=alt.Y("Node:N", sort=list(df["Node"]), title=None, axis=alt.Axis(labelOverlap=False)),
                        x=alt.X("Mean ms:Q", title="Mean duration (ms)",
                                axis=alt.Axis(format=",.0f", tickMinStep=1),
                                scale=alt.Scale(domain=[0, max(10, int(df["Mean ms"].max()))])),
                        tooltip=["Node", "Spans", "Failed", "Mean ms", "p95 ms"])
                .properties(height=alt.Step(28), title="Mean time per graph node", background=SURFACE)
                .configure_view(strokeWidth=0)
                .configure_axis(gridColor=GRID, labelColor=MUTED, titleColor=MUTED, labelFont=FONT, titleFont=FONT)
                .configure_title(font=FONT, color=INK, fontSize=13, anchor="start")
            )
            st.altair_chart(chart, width="stretch", key="cii-trace-agg-nodes")
            st.dataframe(df, hide_index=True, width="stretch", key="cii-trace-agg-nodes-table")
    with c2:
        st.dataframe(
            pd.DataFrame([{"Outcome": k_, "Runs": v} for k_, v in sorted(agg.status_counts.items(), key=lambda kv: -kv[1])]),
            hide_index=True, width="stretch", key="cii-trace-agg-status",
        )
        if agg.tools:
            st.dataframe(
                pd.DataFrame([{"Tool": t.tool, "Calls": t.calls, "Failed": t.failed, "Mean ms": t.mean_ms} for t in agg.tools]),
                hide_index=True, width="stretch", key="cii-trace-agg-tools",
            )
        if agg.error_codes:
            st.caption("Most frequent error codes: " + ", ".join(f"{code(c)} × {n}" for c, n in agg.error_codes.items()))
        if agg.model_ids:
            st.caption("Models: " + ", ".join(code(m) for m in agg.model_ids))


# ------------------------------------------------------------------------------------------ page
client = state.client()
visitor = state.visitor()
cols = st.columns([6, 1])
refresh = cols[1].button("Refresh", key="cii-traces-refresh", icon=":material/refresh:")
adv = call(lambda: client.get_advisory(), what="Visitor advisory", quiet=True)
accepted = adv is not None and state.advisory_accepted(adv.data.version)
page_header(
    "Trace dashboard",
    "How each answer was produced: the agent steps, tool calls, evidence, validation and model usage of every "
    "research run, from the records the backend stores.",
)
if not accepted:
    if adv is not None:
        show_provenance(adv)
    banner("info", "<b>Accept the visitor advisory on the Assistant page first.</b> Traces belong to your session, "
                   "which starts when you accept the advisory and ask a question.")
    st.page_link("views/research.py", label="Go to the Assistant", icon=":material/forum:")
    footer(adv)
    st.stop()

overview = call(lambda: client.list_traces(visitor), what="Traces")
if overview is None:
    st.button("Try again", key="cii-traces-retry")
    footer()
    st.stop()
show_provenance(overview)
data = overview.data
now = datetime.now(UTC)

with st.expander("How a research run flows (the agent graph)", icon=":material/account_tree:", expanded=False):
    st.caption(
        "A bounded state graph: each node may end the run early (a refusal, a clarification, nothing usable, a "
        "timeout); the critic may send a draft back to the synthesizer once for repair. Nodes do not all run for "
        "every question."
    )
    st.dataframe(
        pd.DataFrame([{"From": e.source, "To": e.target, "When": e.condition} for e in data.graph]),
        hide_index=True, width="stretch", key="cii-trace-graph",
    )
    st.dataframe(
        pd.DataFrame([{"Node": k, "Responsibility": v} for k, v in data.node_roles.items()]),
        hide_index=True, width="stretch", key="cii-trace-roles",
    )

tab_mine, tab_all = st.tabs(["Your traces", "All visitors (anonymous)"])
with tab_mine:
    if not data.runs:
        st.info("You have not asked a question in this session yet. Ask one on the Assistant page, then come back.",
                icon=":material/info:")
        st.page_link("views/research.py", label="Ask a question", icon=":material/forum:")
    else:
        labels = {
            r.trace_id: f"{relative(r.created_at, now)} · {r.status.replace('_', ' ')} · {plain(r.question or '(no text)', 70)}"
            for r in data.runs
        }
        ids = list(labels)
        wanted = state.current_trace()
        index = ids.index(wanted) if wanted in ids else 0
        chosen = st.selectbox("Trace", ids, index=index, format_func=lambda i: labels[i], key="cii-trace-pick")
        state.open_trace(chosen)
        table = pd.DataFrame([
            {"When (UTC)": r.created_at.strftime("%Y-%m-%d %H:%M:%S"), "Status": r.status, "Intent": r.intent or "",
             "Steps": r.step_count, "Tool calls": r.tool_call_count, "Latency": _ms(r.latency_ms),
             "Tokens": r.prompt_tokens + r.completion_tokens, "Trace id": r.trace_id}
            for r in data.runs
        ])
        with st.expander(f"All {_n(len(data.runs), 'trace')} of this session", icon=":material/list:"):
            st.dataframe(table, hide_index=True, width="stretch", key="cii-trace-list")
        detail = call(lambda: client.get_trace(visitor, chosen), what="Trace")
        if detail is not None:
            _render_detail(detail.data)
with tab_all:
    _render_aggregate(data.aggregate)
footer(overview)
