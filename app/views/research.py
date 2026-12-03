"""CII Assistant: the chat, and the application's landing page.

Top to bottom: a slim header; one toolbar line (what a question covers, the scope and filter menu, new chat); the
conversation (a greeting and starter questions when it is empty, the advisory gate until it is accepted, then the
visitor's questions and the assistant's cited answers with their sources underneath); and the composer, pinned to
the bottom of the viewport on every screen size.

A question never needs a detour: with no company picked it covers every research-ready issuer (D-04 order), and
companies can be picked from the toolbar without leaving the chat.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import streamlit as st
from pydantic import ValidationError

from api_contract.models import (
    FormCode,
    Provenance,
    QueryState,
    QueryStatus,
    ResearchFilters,
    ResearchRequest,
)
from app import state
from app.api.client import error_from_state
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiDeadlineError,
    ApiError,
    ApiRateLimitedError,
)
from app.components import selection
from app.components.advisory import render_gate
from app.components.answer import render_answer
from app.components.chips import banner, chip
from app.components.format import fmt_question_limit, fmt_utc
from app.components.guard import call, describe, show_error
from app.components.layout import DISCLAIMER, footer, page_header
from app.components.safe import plain
from app.domain.ordering import ContextPlan, plan_research_context

TITLE = "CII Assistant"
SUBTITLE = "Ask about US chemical companies' SEC filings. Every answer cites its source; uncertainty is shown, not hidden."
USER_AVATAR = ":material/person:"
BOT_AVATAR = ":material/science:"
SCOPE_KEY = "cii-res-scope"
SCOPE_LABEL = {"industry": "All research-ready companies", "selected": "Only the companies I pick"}
STARTERS = 4  # starter questions on the empty chat: two rows on a desktop, four short rows on a phone

client = state.client()
caps = call(lambda: client.get_capabilities(), what="The assistant")
if caps is None:
    page_header(TITLE, SUBTITLE)
    st.button("Try again", key="cii-res-retry")
    footer()
    st.stop()
cap = caps.data

# The sidebar says on every page whether the data is live or a demo. The chat repeats provenance only when it limits
# how far an answer can be trusted: demo fixtures, or capabilities served from a stale copy.
degraded = caps.meta.provenance == Provenance.DEMO_FIXTURE or caps.refresh_error is not None or caps.origin == "client_cache_stale"
page_header(TITLE, SUBTITLE, fetched=caps, chips=degraded)
index = state.catalogue_index()
adv = call(lambda: client.get_advisory(), what="The visitor advisory")


def ask(text: str) -> None:
    state.set_pending_question(text)


def short_name(cik: str) -> str:
    return index[cik].name.split(" (")[0] if cik in index else f"CIK {cik}"


# ------------------------------------------------------------------------------------------ what a question covers
sel = state.selection()
scope = state.scope()
plan = plan_research_context(sel, index.values(), scope=scope, cap=cap.max_research_ready_issuers)
accepted = adv is not None and state.advisory_accepted(adv.data.version)
now = datetime.now(UTC)
until: datetime | None = st.session_state.get("cii.rate_limited_until")
waiting = until is not None and now < until
can_ask = accepted and not plan.is_empty and not waiting

# ------------------------------------------------------------------------------------------ composer (pinned)
if adv is None:
    placeholder = "Questions are unavailable until the visitor advisory loads"
elif not accepted:
    placeholder = "Accept the notice above to ask"
elif plan.is_empty:
    placeholder = "Pick a company to ask"
elif waiting:
    placeholder = "Rate limit reached. One moment"
else:
    placeholder = "Ask about SEC filings…"  # short enough for one line on a phone
question = state.pending_question()
state.set_pending_question(None)
# Called at the top level of the page (in no container), so Streamlit pins it to the bottom of the viewport.
typed = st.chat_input(placeholder, max_chars=cap.question_max_chars, disabled=not can_ask, key="cii-composer")
question = typed or question
will_run = bool(question and can_ask)


# ------------------------------------------------------------------------------------------ toolbar
def scope_chip(p: ContextPlan) -> str:
    if p.is_empty:
        return chip("No company in scope", "warn")
    names = [short_name(c) for c in p.effective]
    if p.scope == "industry":
        picked = len(p.user_selected)
        label = f"All research-ready companies · {len(names)}" if not picked else f"{picked} picked + {len(names) - picked} more"
        return chip(label, "info", title=", ".join(names))
    return chip(", ".join(names[:2]) + (f" +{len(names) - 2}" if len(names) > 2 else ""), "info", title=", ".join(names))


def active_filters() -> int:
    """How many filters differ from their defaults, read from the widgets' own state (they render in the menu below)."""
    ss = st.session_state
    available = [m.id for m in cap.research_modes if m.available]
    return sum(
        [
            bool(ss.get("cii-res-from")),
            bool(ss.get("cii-res-to")),
            bool(ss.get("cii-res-fy")),
            bool(ss.get("cii-res-forms")),
            ss.get("cii-res-amend", True) is False,
            bool(available) and ss.get("cii-res-mode", available[0]) != available[0],
        ]
    )


def on_scope_change() -> None:
    state.set_scope(st.session_state[SCOPE_KEY])


with st.container(key="cii-chat-toolbar", horizontal=True, vertical_alignment="center"):
    n_filters = active_filters()
    st.html(
        '<div class="cii-scope-line"><span class="cii-scope-label">Answering from</span>'
        + scope_chip(plan)
        + (chip(f"{n_filters} filter{'s' if n_filters != 1 else ''}", "neutral") if n_filters else "")
        + "</div>"
    )
    with st.popover("Scope & filters", icon=":material/tune:", key="cii-res-menu"):
        st.session_state[SCOPE_KEY] = scope  # the control follows the default until the visitor chooses
        st.radio(
            "Answer from",
            options=["industry", "selected"],
            format_func=lambda v: SCOPE_LABEL[v],
            key=SCOPE_KEY,
            on_change=on_scope_change,
            help=(
                f"A question covers at most {cap.max_research_ready_issuers} research-ready companies: the ones you pick first "
                "(in your order). 'All' then fills the rest: when more companies are research-ready than fit, with the ones "
                "whose filings match your question best; otherwise by most recent qualifying filing, ties by CIK."
            ),
        )
        selection.render_chat_picker(index)
        if plan.is_empty:
            st.caption("Pick at least one research-ready company, or answer from all research-ready companies.")
        else:
            st.html(
                '<div class="cii-chips">'
                + "".join(chip(f"{n}. {short_name(c)}", "info" if c in plan.user_selected else "neutral") for n, c in enumerate(plan.effective, start=1))
                + "</div>"
            )
            st.caption(
                f"{len(plan.user_selected)} selected by you · {len(plan.added_by_recency)} added by most recent filing · cap {plan.cap}."
                + (f" {len(plan.not_research_ready)} selected issuer(s) are not research-ready and will be left out." if plan.not_research_ready else "")
                + (f" {len(plan.over_cap)} selected issuer(s) exceed the cap." if plan.over_cap else "")
            )
            ready_total = sum(1 for issuer in index.values() if issuer.research_ready)
            if scope == "industry" and ready_total > plan.cap:
                st.caption(
                    f"{ready_total} companies are research-ready. For each question the assistant searches all of them and "
                    "replaces the added ones above with the companies whose filings match the question best; the answer "
                    "lists the companies it used."
                )
        st.divider()
        st.markdown("**Filters**")
        c1, c2 = st.columns(2)
        filed_from = c1.date_input("Filed from", value=None, key="cii-res-from", format="YYYY-MM-DD", max_value=date.today())
        filed_to = c2.date_input("Filed to", value=None, key="cii-res-to", format="YYYY-MM-DD", max_value=date.today())
        this_year = now.year
        years = st.multiselect("Fiscal years", list(range(this_year, this_year - 7, -1)), key="cii-res-fy")
        forms = st.multiselect(
            "Filing types",
            [f.code for f in cap.filing_forms],
            format_func=lambda f: next(o.label for o in cap.filing_forms if o.code == f),
            key="cii-res-forms",
        )
        amendments = st.toggle("Include amendments", value=True, key="cii-res-amend")
        modes = [m for m in cap.research_modes if m.available]
        mode_id = (
            st.selectbox("Research mode", [m.id for m in modes], format_func=lambda i: next(m.label for m in modes if m.id == i), key="cii-res-mode")
            if modes
            else None
        )
        if mode_id:
            st.caption(plain(next(m.description for m in modes if m.id == mode_id)))
        for m in cap.research_modes:
            if not m.available:
                st.caption(f"Not available: {plain(m.label)} — {plain(m.unavailable_reason or 'not enabled')}")
    st.button(
        "New chat",
        key="cii-res-clear",
        icon=":material/add_comment:",
        on_click=state.new_conversation,
        disabled=not (state.turns() or will_run),
        help="Clear this conversation and start again.",
    )


# ------------------------------------------------------------------------------------------ messages
def user_message(text: str, turn_id: str) -> None:
    # The keyed wrapper is the styling hook for the right-aligned visitor bubble (see components.css).
    with st.container(key=f"cii-msg-user-{turn_id}"), st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(plain(text))


def _open_trace(trace_id: str) -> None:
    state.open_trace(trace_id)


def trace_link(turn) -> None:  # type: ignore[no-untyped-def]
    """A link from an answer to its trace (Trace dashboard, contract 1.4.0): how this answer was produced."""
    query_id = turn.state.query_id if turn.state else None
    if not query_id:
        return
    if st.button("How was this answer produced? Open its trace", key=f"cii-trace-{turn.turn_id}",
                 icon=":material/timeline:", type="tertiary", on_click=_open_trace, args=(query_id,)):
        st.switch_page("views/traces.py")


def run(text: str) -> None:
    """Ask one question: show it, stream the run's progress, then the answer or a precise failure."""
    text = text.strip()[: cap.question_max_chars]
    last = state.turns()[-1] if state.turns() else None
    try:
        request = ResearchRequest(
            question=text,
            selected_ciks=sel,
            scope=scope,
            filters=ResearchFilters(
                filed_from=filed_from, filed_to=filed_to, fiscal_years=years, forms=[FormCode(f) for f in forms], include_amendments=amendments
            ),
            mode=mode_id,
            # Only send conversation fields when the backend can use them (contract 1.2.0): otherwise
            # every question is answered on its own and the UI says so under the composer.
            conversation_id=state.conversation_id() if cap.conversation_context else None,
            follow_up_of=(last.state.query_id if last and last.state else None) if cap.conversation_context else None,
        )
    except ValidationError:
        st.error("Those filters are not valid (check the date range under Scope & filters).", icon=":material/error:")
        return
    turn = state.Turn(turn_id=f"{len(state.turns()) + 1}-{int(now.timestamp())}", question=text, asked_at=now, request=request)
    user_message(text, turn.turn_id)
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        status = st.status("Researching…", expanded=True)
        progress = status.empty()

        def on_update(qs: QueryState) -> None:
            marks = {"done": "✓", "running": "●", "pending": "○", "skipped": "–"}
            lines = [f"{marks[s.state]} {plain(s.label)}" for s in qs.steps]
            if qs.status == QueryStatus.QUEUED:
                lines.insert(0, "Waiting in line" + (f" (position {qs.queue_position})" if qs.queue_position else "") + "…")
            progress.markdown("  \n".join(lines))

        try:
            result = client.run_research(state.visitor(), request, on_update=on_update)
            turn.state = result.state
            if result.meta.rate_limit:
                turn.rate_remaining = result.meta.rate_limit.remaining
                turn.rate_limit = result.meta.rate_limit.limit
            if result.state.status == QueryStatus.COMPLETED and result.state.result:
                turn.answer = result.state.result
                status.update(label="Done", state="complete", expanded=False)
                render_answer(turn.answer, key=f"cii-ans-{turn.turn_id}", on_ask=ask)
                trace_link(turn)
            else:
                turn.error = error_from_state(result.state)
                status.update(label="The run failed", state="error", expanded=False)
                st.error(describe(turn.error)[0], icon=":material/error:")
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
        total = turn.rate_limit if turn.rate_limit is not None else (cap.limits.queries_per_hour or cap.limits.queries_per_minute)
        st.caption(f"Questions left in this window: {turn.rate_remaining} of {total}.")
    if turn.error is not None:
        st.rerun()


# ------------------------------------------------------------------------------------------ conversation
# The page opens scrolled to its end, next to the composer (Streamlit does this for a pinned composer). So whatever
# the visitor must act on comes last: the newest answer, or on a first visit the advisory gate.
with st.container(key="cii-chat"):
    fresh = not state.turns() and not will_run
    if fresh:
        st.html(
            '<div class="cii-welcome"><div class="cii-welcome-mark" aria-hidden="true">CII</div>'
            "<h2>What would you like to know?</h2>"
            "<p>Ask about risks, disclosures or financial metrics. Answers come from SEC filings and label filing facts, "
            "calculated values and model interpretation separately, each with its source.</p></div>"
        )
        # Starter questions appear once the advisory is accepted: before that the gate is the only thing to act on,
        # and a first visit should fit on one screen.
        starters = [q for q in cap.suggested_questions if scope == "industry" or not q.needs_selection or sel][:STARTERS] if accepted else []
        if starters:
            st.caption("Try one of these")
            cols = st.columns(2)
            for n, q in enumerate(starters):
                cols[n % 2].button(q.text, key=f"cii-sugg-{q.id}", on_click=ask, args=(q.text,), disabled=not can_ask, icon=":material/lightbulb:", width="stretch")

    last_turn = state.turns()[-1] if state.turns() else None
    for turn in state.turns():
        user_message(turn.question, turn.turn_id)
        with st.chat_message("assistant", avatar=BOT_AVATAR):
            if turn.answer:
                # Follow-ups belong to the newest answer only; a run that starts now supersedes this one.
                render_answer(turn.answer, key=f"cii-ans-{turn.turn_id}", on_ask=ask, is_latest=turn is last_turn and not will_run)
                trace_link(turn)
            elif turn.error:
                st.error(describe(turn.error)[0], icon=":material/error:")
                st.button("Ask again", key=f"cii-retry-{turn.turn_id}", on_click=ask, args=(turn.question,), disabled=not turn.error.retryable or waiting)
    if will_run and question:
        run(question)

    # Why the composer is off, said next to it, with the way out.
    if adv is not None and not accepted:
        with st.chat_message("assistant", avatar=BOT_AVATAR):
            render_gate(adv.data, key="cii-adv-res", compact=True)
    elif accepted and plan.is_empty:
        banner("warn", "<b>No research-ready company in scope.</b> Pick companies under Scope &amp; filters, or answer from all research-ready companies.")
        if scope == "selected" and any(i.research_ready for i in index.values()):
            st.button("Answer from all research-ready companies", key="cii-res-use-all", on_click=state.set_scope, args=("industry",), icon=":material/public:")
    elif waiting and until:
        st.info(f"Rate limit reached. You can ask again after {fmt_utc(until)}.", icon=":material/timer:")
        st.button("Check again", key="cii-rate-check")

    with st.container(key="cii-chat-foot"):
        st.caption(
            f"{DISCLAIMER} Your question is processed by an external inference provider — do not include personal or confidential "
            f"information. Limits: {fmt_question_limit(cap.limits)}, one at a time; up to {cap.question_max_chars:,} characters each."
            + ("" if cap.conversation_context else " Each question is answered on its own: earlier questions in this chat are not used as context.")
        )
        if accepted and adv is not None:
            st.page_link("views/advisory.py", label=f"Visitor advisory accepted (version {plain(adv.data.version)})", icon=":material/verified_user:")
