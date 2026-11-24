"""Session history — this browser session's questions with status and trace ID (J §5)."""

from __future__ import annotations

import streamlit as st

from app.components import badges, state
from app.components.format import fmt_et
from app.components.guard import service_call
from app.components.nav import path
from app.components.safe import code, plain
from app.components.shell import footer, page_header

page_header(
    "Research",
    "Session history",
    "Questions asked in this browser session. History is kept in memory only and disappears when the "
    "session ends — nothing is persisted.",
)

hist_svc = state.services().research_history
if hist_svc is None:
    st.info("Session history is not available from the configured services.")
    footer()
    st.stop()

runs = service_call(lambda: hist_svc.history(state.session_id()), fallback=[], what="Session history")


def reopen(query_run_id) -> None:  # type: ignore[no-untyped-def]
    env = service_call(
        lambda: hist_svc.answer(state.session_id(), query_run_id), fallback=None, what="This answer", quiet=True
    )
    run = next((r for r in runs if r.query_run_id == query_run_id), None)
    if env is None or run is None:
        return
    state.new_research()
    turn = state.add_turn(run.question)
    turn.envelope = env
    turn.restored = True
    turn.progress_reported = False
    turn.asked_at = run.asked_at


if not runs:
    with st.container(key="cii-glass-secondary-hist-empty"):
        st.markdown(":material/history: **No questions yet.** Your questions and their outcomes appear here.")
    st.page_link(path("research"), label="Go to research chat", icon=":material/forum:")
else:
    k1, k2, k3 = st.columns(3)
    with k1, st.container(key="cii-kpi-h-total"):
        st.metric("Questions", len(runs))
    with k2, st.container(key="cii-kpi-h-done"):
        st.metric("Completed", sum(r.status.value == "completed" for r in runs))
    with k3, st.container(key="cii-kpi-h-other"):
        st.metric("Refused / clarification", sum(r.status.value in ("refused", "needs_clarification") for r in runs))
    for n, r in enumerate(runs):
        with st.container(key=f"cii-glass-primary-run-{n}"):
            top, act = st.columns([5, 1.3], vertical_alignment="center")
            with top:
                st.markdown(f"**{plain(r.question, 220)}**")
                scope = ", ".join(plain(s.name, 32) for s in r.scope[:4]) + (" …" if len(r.scope) > 4 else "")
                st.caption(
                    f"{fmt_et(r.asked_at)} · scope: {scope or 'none'} · {r.citation_count} citations · "
                    f"{r.calculation_count} calculations · {r.warning_count} warnings · trace "
                    f"{code(r.trace_id or '—')}"
                )
                st.markdown(badges.RUN[r.status])
            with act:
                if st.button(
                    "Open",
                    icon=":material/open_in_full:",
                    key=f"hist-open-{n}",
                    on_click=reopen,
                    args=(r.query_run_id,),
                    help="Reopen this answer in the research view.",
                ):
                    st.switch_page(path("research"))

footer()
