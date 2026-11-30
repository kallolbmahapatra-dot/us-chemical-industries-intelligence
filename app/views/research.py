"""Research workspace: scope, filters, question, progress, structured answer and evidence panel."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import streamlit as st
from pydantic import ValidationError

from api_contract.models import FormCode, QueryState, QueryStatus, ResearchFilters, ResearchRequest
from app import state
from app.api.client import error_from_state
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiDeadlineError,
    ApiError,
    ApiRateLimitedError,
)
from app.components.advisory import render_gate
from app.components.answer import render_answer, render_evidence_panel
from app.components.chips import banner, chip, render_chips
from app.components.format import fmt_utc
from app.components.guard import call, describe, show_error
from app.components.layout import footer, page_header
from app.components.safe import plain
from app.domain.ordering import plan_research_context

client = state.client()
caps = call(lambda: client.get_capabilities(), what="Research capabilities")
if caps is None:
    page_header("Research workspace", "Ask cited questions about US chemical issuers' SEC filings.")
    st.button("Try again", key="cii-res-retry")
    footer()
    st.stop()
cap = caps.data

page_header("Research workspace", "Ask cited questions about the selected companies' SEC filings. Evidence first; uncertainty shown.", fetched=caps)
index = state.catalogue_index()
adv = call(lambda: client.get_advisory(), what="The visitor advisory")


def ask(text: str) -> None:
    state.set_pending_question(text)


# ------------------------------------------------------------------------------------------ scope
sel = state.selection()
scope_label = {"selected": "Selected companies only", "industry": "Industry-wide: selected first, then fill by most recent filing"}
scope = st.radio(
    "Research scope",
    options=["selected", "industry"],
    format_func=lambda v: scope_label[v],
    index=0 if state.scope() == "selected" else 1,
    horizontal=True,
    key="cii-res-scope",
    help=f"Industry-wide fills up to {cap.max_research_ready_issuers} research-ready issuers: yours first (in your order), then most recent qualifying filing, ties by CIK.",
)
state.set_scope(scope)  # type: ignore[arg-type]
plan = plan_research_context(sel, index.values(), scope=scope, cap=cap.max_research_ready_issuers)  # type: ignore[arg-type]

with st.container(key="cii-panel-context"):
    if plan.is_empty:
        banner("warn", "<b>No research-ready company in scope.</b> Select companies in the Issuer explorer, or switch to industry-wide scope.")
    else:
        st.html(
            '<div class="cii-chips">'
            + "".join(
                chip(f"{n}. {index[c].name.split(' (')[0]}" if c in index else f"{n}. CIK {c}", "info" if c in plan.user_selected else "neutral")
                for n, c in enumerate(plan.effective, start=1)
            )
            + "</div>"
        )
        st.caption(
            f"{len(plan.user_selected)} selected by you · {len(plan.added_by_recency)} added by most recent filing · cap {plan.cap}."
            + (f" {len(plan.not_research_ready)} selected issuer(s) are not research-ready and will be left out." if plan.not_research_ready else "")
            + (f" {len(plan.over_cap)} selected issuer(s) exceed the cap." if plan.over_cap else "")
        )

# ------------------------------------------------------------------------------------------ filters
with st.expander("Period, filing and mode filters", icon=":material/tune:"):
    c1, c2, c3 = st.columns(3)
    filed_from = c1.date_input("Filed from", value=None, key="cii-res-from", format="YYYY-MM-DD", max_value=date.today())
    filed_to = c2.date_input("Filed to", value=None, key="cii-res-to", format="YYYY-MM-DD", max_value=date.today())
    this_year = datetime.now(UTC).year
    years = c3.multiselect("Fiscal years", list(range(this_year, this_year - 7, -1)), key="cii-res-fy")
    d1, d2, d3 = st.columns(3)
    forms = d1.multiselect(
        "Filing types",
        [f.code for f in cap.filing_forms],
        format_func=lambda f: next(o.label for o in cap.filing_forms if o.code == f),
        key="cii-res-forms",
    )
    amendments = d2.toggle("Include amendments", value=True, key="cii-res-amend")
    modes = [m for m in cap.research_modes if m.available]
    mode_id = d3.selectbox("Research mode", [m.id for m in modes], format_func=lambda i: next(m.label for m in modes if m.id == i), key="cii-res-mode") if modes else None
    if mode_id:
        st.caption(plain(next(m.description for m in modes if m.id == mode_id)))
    for m in cap.research_modes:
        if not m.available:
            st.caption(f"Not available: {plain(m.label)} — {plain(m.unavailable_reason or 'not enabled')}")

# ------------------------------------------------------------------------------------------ advisory
accepted = bool(adv and render_gate(adv.data, key="cii-adv-res"))

# ------------------------------------------------------------------------------------------ layout
with st.container(key="cii-research-split"):  # stacks on tablets (see components.css)
    main, side = st.columns([3, 2], gap="large")
evidence_slot = side.container()

now = datetime.now(UTC)
until: datetime | None = st.session_state.get("cii.rate_limited_until")
waiting = until is not None and now < until

with main:
    suggestions = [q for q in cap.suggested_questions if scope == "industry" or not q.needs_selection or sel]
    if not state.turns() and suggestions:
        st.markdown("**Suggested questions**")
        cols = st.columns(2)
        for n, q in enumerate(suggestions[:6]):
            cols[n % 2].button(q.text, key=f"cii-sugg-{q.id}", on_click=ask, args=(q.text,), disabled=not accepted or plan.is_empty or waiting, icon=":material/lightbulb:")

    history = st.container()  # the conversation renders here, above the composer, once we know whether a run starts
    question = state.pending_question()
    state.set_pending_question(None)
    typed = st.chat_input(
        "Ask about risks, disclosures or financial metrics…",
        max_chars=cap.question_max_chars,
        disabled=not accepted or plan.is_empty or waiting,
        key="cii-composer",
    )
    question = typed or question
    will_run = bool(question and accepted and not plan.is_empty and not waiting)
    with history:
        last_turn = state.turns()[-1] if state.turns() else None
        for turn in state.turns():
            with st.chat_message("user", avatar=":material/person:"):
                st.markdown(plain(turn.question))
            with st.chat_message("assistant", avatar=":material/science:"):
                if turn.answer:
                    # Follow-ups belong to the newest answer only; a run that starts now supersedes this one.
                    render_answer(turn.answer, key=f"cii-ans-{turn.turn_id}", on_ask=ask, is_latest=turn is last_turn and not will_run)
                elif turn.error:
                    text, _ = describe(turn.error)
                    st.error(text, icon=":material/error:")
                    st.button("Ask again", key=f"cii-retry-{turn.turn_id}", on_click=ask, args=(turn.question,), disabled=not turn.error.retryable or waiting)
    if not accepted:
        st.caption("Accept the visitor advisory above to enable questions.")
    elif waiting and until:
        st.info(f"Rate limit reached. You can ask again after {fmt_utc(until)}.", icon=":material/timer:")
        st.button("Check again", key="cii-rate-check")
    st.caption(
        f"Limits: {cap.limits.queries_per_minute} question{'s' if cap.limits.queries_per_minute != 1 else ''} per minute, one at a time; questions up to {cap.question_max_chars:,} characters. "
        "Your question is processed by an external inference provider — do not include personal or confidential information. "
        "Each question is answered on its own: earlier questions in this conversation are not used as context."
    )

    if will_run:
        question = (question or "").strip()[: cap.question_max_chars]
        last = state.turns()[-1] if state.turns() else None
        try:
            request = ResearchRequest(
                question=question,
                selected_ciks=sel,
                scope=scope,  # type: ignore[arg-type]
                filters=ResearchFilters(
                    filed_from=filed_from, filed_to=filed_to, fiscal_years=years, forms=[FormCode(f) for f in forms], include_amendments=amendments
                ),
                mode=mode_id,
                conversation_id=state.conversation_id(),
                follow_up_of=(last.state.query_id if last and last.state else None),
            )
        except ValidationError:
            st.error("Those filters are not valid (check the date range).", icon=":material/error:")
            request = None
        if request is not None:
            turn = state.Turn(turn_id=f"{len(state.turns()) + 1}-{int(now.timestamp())}", question=question, asked_at=now, request=request)
            with history, st.chat_message("user", avatar=":material/person:"):
                st.markdown(plain(question))
            with history, st.chat_message("assistant", avatar=":material/science:"):
                status = st.status("Researching…", expanded=True)
                progress = status.empty()

                def on_update(qs: QueryState) -> None:
                    marks = {"done": "✓", "running": "●", "pending": "○", "skipped": "–"}
                    lines = [f"{marks[s.state]} {plain(s.label)}" for s in qs.steps]
                    if qs.status == QueryStatus.QUEUED:
                        lines.insert(0, "Waiting in line" + (f" (position {qs.queue_position})" if qs.queue_position else "") + "…")
                    progress.markdown("  \n".join(lines))

                try:
                    run = client.run_research(state.visitor(), request, on_update=on_update)
                    turn.state = run.state
                    if run.meta.rate_limit:
                        turn.rate_remaining = run.meta.rate_limit.remaining
                    if run.state.status == QueryStatus.COMPLETED and run.state.result:
                        turn.answer = run.state.result
                        status.update(label="Done", state="complete", expanded=False)
                        render_answer(turn.answer, key=f"cii-ans-{turn.turn_id}", on_ask=ask)
                    else:
                        turn.error = error_from_state(run.state)
                        status.update(label="The run failed", state="error", expanded=False)
                        text, _ = describe(turn.error)
                        st.error(text, icon=":material/error:")
                except ApiRateLimitedError as exc:
                    turn.error = exc
                    wait_s = exc.retry_after_seconds or 30
                    st.session_state["cii.rate_limited_until"] = datetime.now(UTC) + timedelta(seconds=wait_s)
                    status.update(label="Rate limited", state="error", expanded=False)
                    st.error(describe(exc)[0], icon=":material/timer:")
                except ApiAdvisoryRequiredError as exc:
                    turn.error = exc
                    state.visitor().accepted_version = None
                    status.update(label="Advisory required", state="error", expanded=False)
                    st.error(describe(exc)[0], icon=":material/gavel:")
                except ApiDeadlineError as exc:
                    turn.error = exc
                    status.update(label="Taking too long", state="error", expanded=False)
                    st.error(describe(exc)[0], icon=":material/hourglass_top:")
                except ApiError as exc:
                    turn.error = exc
                    status.update(label="Could not complete", state="error", expanded=False)
                    show_error(exc, what="The research service")
            state.add_turn(turn)
            if turn.rate_remaining is not None:
                st.caption(f"Questions left in this window: {turn.rate_remaining} of {cap.limits.queries_per_minute}.")
            if turn.error is not None:
                st.rerun()

# ------------------------------------------------------------------------------------------ evidence
answered = [t for t in state.turns() if t.answer]
with evidence_slot:
    if len(answered) > 1:
        picked = st.selectbox(
            "Show evidence for", range(len(answered)), index=len(answered) - 1, format_func=lambda n: plain(f"Q{n + 1}: {answered[n].question}", 70), key="cii-res-evidence-pick"
        )
        active = answered[picked]
    else:
        active = answered[0] if answered else None
    render_evidence_panel(active.answer if active else None, key=f"cii-ev-{active.turn_id if active else 'none'}")
    if state.turns():
        st.button("Clear conversation", key="cii-res-clear", on_click=state.clear_turns)

render_chips(chip("Answers separate filing facts, calculations and model interpretation", "info"))
footer(caps)
