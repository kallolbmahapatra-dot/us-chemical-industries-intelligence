"""Research chat — the primary workspace (J §5)."""

from __future__ import annotations

import streamlit as st

from app.components import state
from app.components.answer import render_assistant, render_user, run_live
from app.components.context_panel import SCOPE_LABELS, render_inspector, scope_explanation
from app.components.guard import service_call
from app.components.safe import plain
from app.components.shell import footer, page_header
from cii.contracts.agent import QUESTION_MAX_CHARS

SCOPE_ICONS = {
    "companies": ":material/apartment:",
    "industry": ":material/factory:",
    "catalogue": ":material/menu_book:",
}

SUGGESTIONS: dict[str, list[tuple[str, str]]] = {
    # Example questions drawn from the frozen evaluation categories (docs/evaluation/evaluation_dataset.json).
    "companies": [
        ("Company facts", "Describe the issuer's principal chemical products and end markets using its latest 10-K."),
        (
            "Financial analysis",
            "Calculate gross margin for the latest annual period and show revenue and cost-of-sales inputs.",
        ),
        ("Risk & regulatory", "What raw-material, energy-cost and supply-chain risks are identified?"),
        (
            "Financial analysis",
            "Calculate operating margin for the latest annual period and compare it with the prior year.",
        ),
        (
            "Company comparison",
            "Compare two selected chemical issuers on revenue growth and operating margin for matched annual periods.",
        ),
        ("Risk & regulatory", "What PFAS-related disclosures appear in the selected filings, if any?"),
    ],
    "industry": [
        (
            "Industry research",
            "What evidence do filings provide about energy and feedstock costs affecting chemical manufacturers?",
        ),
        ("Industry research", "Which selected issuers disclose capacity additions, plant closures or idling, and why?"),
        (
            "Industry research",
            "What do recent filings say about inventory levels, customer destocking and demand normalization?",
        ),
        ("Industry research", "Which issuers disclose restructuring or cost-reduction programs?"),
        ("Industry research", "Summarize capital expenditure priorities across selected chemical manufacturers."),
        ("Industry research", "What recurring environmental and process-safety themes appear across the corpus?"),
    ],
    "catalogue": [
        ("Catalogue", "Which companies are research-ready?"),
        ("Help", "What can CII do?"),
        ("Catalogue", "How many issuers are in the catalogue, and which tiers are they in?"),
    ],
}


def ask(question: str) -> None:
    state.set_pending_question(question)


def composer_state() -> tuple[bool, str]:
    """(disabled, placeholder) for the chat composer — J §5 and J §10. The same gate applies to the suggestion
    buttons, Retry and any pending question (UI-05)."""
    check = state.status_check()
    if check.failure is not None:  # availability unknown: do not present chat as available
        return True, state.STATUS_UNKNOWN
    status = check.status
    if status is not None and not status.chat_available:
        return True, status.chat_unavailable_reason or "Research chat is unavailable."
    mode = state.scope_mode()
    if mode == "companies":
        if state.catalogue_unavailable() and state.selection_ids():
            return True, (
                "The company catalogue is unavailable, so the selected companies cannot be checked. "
                "Try again in a moment, or switch the scope to Catalogue & help."
            )
        ready = [e for e in state.selected_entries() if e.chat_enabled or e.calc_enabled]
        if not ready:
            return True, "Select a research-ready company, or switch the scope to Industry-wide or Catalogue & help"
    return False, {
        "companies": "Ask about the selected companies — filings, risks, metrics or comparisons",
        "industry": "Ask an industry-wide question across research-ready issuers",
        "catalogue": "Ask about the catalogue or how to use CII",
    }[mode]


def header_actions() -> None:
    if state.inspector_open():
        st.button(
            "Hide context",
            icon=":material/right_panel_close:",
            key="cii-hdr-ctx",
            on_click=state.set_inspector_open,
            args=(False,),
        )
    else:
        st.button(
            "Show context",
            icon=":material/right_panel_open:",
            key="cii-hdr-ctx",
            on_click=state.set_inspector_open,
            args=(True,),
        )
    if state.turns():
        st.button("New research", icon=":material/add_comment:", key="cii-hdr-new", on_click=state.new_research)


page_header(
    "Research workspace",
    "Research chat",
    "Ask cited questions about US chemical-industry issuers. Every statement links to a filing; every "
    "number shows its formula and inputs.",
    actions=header_actions,
)

idx = state.catalogue_index()
names = {i: e.issuer.name for i, e in idx.items()}
metrics_svc = state.services().metrics
metric_list = (
    service_call(metrics_svc.list_metrics, fallback=[], what="Metric definitions", quiet=True) if metrics_svc else []
)
metrics = {m.metric_id: m for m in metric_list}

if state.inspector_open():
    main, side = st.columns([2.85, 1.05], gap="large")
else:
    main, side = st.container(), None

with main:
    disabled, placeholder = composer_state()  # one gate decision per run (composer, suggestions, Retry, pending)
    entries = state.selected_entries()
    with st.container(horizontal=True, vertical_alignment="center", key="cii-scope-summary"):
        mode = state.scope_mode()
        st.markdown(f"{SCOPE_ICONS[mode]} **{SCOPE_LABELS[mode]}**")
        if mode != "catalogue":
            for e in entries:
                st.markdown(
                    f":violet-badge[{plain(e.tickers[0] if e.tickers else e.issuer.name[:18])}]",
                    help=plain(e.issuer.name),
                )
        st.caption(scope_explanation(entries, idx))

    turns = state.turns()
    pending = state.pending_question()
    if not turns and not pending:
        with st.container(key="cii-hero"):
            with st.container(key="cii-display-title"):
                st.markdown("What would you like to research?")
            st.caption(
                "Choose a starting point or type your own question below. Answers cite the underlying "
                "filings, and calculations are deterministic and traceable."
            )
            options = SUGGESTIONS[state.scope_mode()]
            cols = st.columns(3)
            for n, (cat, q) in enumerate(options):
                with cols[n % 3], st.container(key=f"cii-suggest-{n}"):
                    st.button(
                        f"**{cat}** · {q}",
                        key=f"cii-sugg-btn-{n}",
                        on_click=ask,
                        args=(q,),
                        disabled=disabled,
                        width="stretch",
                    )
            if disabled and state.scope_mode() == "companies":
                st.caption(
                    ":material/info: Select a research-ready company in the context panel (or the "
                    "Company catalogue) to use these, or switch the scope to Industry-wide."
                )

    with st.container(key="cii-thread"):
        for turn in turns:
            with st.container(key=f"cii-turn-{turn.turn_id}"):
                render_user(turn)
                render_assistant(
                    turn, names=names, metrics=metrics, on_retry=ask, retry_block=placeholder if disabled else None
                )

        if pending and disabled:  # e.g. a suggestion or Retry clicked just before chat became unavailable
            state.set_pending_question(None)
            st.warning(f"Your question was not sent: {plain(placeholder)}", icon=":material/block:")
        elif pending:
            state.set_pending_question(None)
            turn = state.add_turn(pending)
            with st.container(key=f"cii-turn-{turn.turn_id}"):
                render_user(turn)
                sid = state.session_id()
                bundle = state.services()
                stream = bundle.research_stream
                run_live(
                    turn,
                    (lambda: stream.ask_stream(sid, pending)) if stream else None,
                    lambda: bundle.research.ask(sid, pending),
                )
            st.rerun()

    with st.container(key="cii-composer-dock"):
        prompt = st.chat_input(placeholder, max_chars=QUESTION_MAX_CHARS, disabled=disabled, key="cii-composer")
        st.caption(
            f"Up to {QUESTION_MAX_CHARS:,} characters · Enter to send, Shift+Enter for a new line · "
            "Factual analysis of SEC filings. Not investment advice."
        )
    if prompt:
        ask(prompt)
        st.rerun()
    footer()

if side is not None:
    with side:
        # Only the latest turn: a partial, refused or failed run — including one that returned no envelope at all —
        # must not show an older answer's sources as if they were "cited in the latest answer" (UI-DEF-03, UI-05).
        latest = state.turns()[-1] if state.turns() else None
        render_inspector(
            last_citations=latest.envelope.citations if latest and latest.envelope else [],
            latest_asked=latest is not None,
        )
