"""Conversation rendering: user messages, assistant answers, research progress and answer actions."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

import streamlit as st

from cii.contracts.answers import AnswerEnvelope
from cii.contracts.app_views import PROGRESS_LABELS, MetricSummary, ProgressEvent, ProgressStage
from cii.contracts.enums import RunStatus

from . import badges, state
from .evidence import archive_cik_for, render_calculation, render_citations, render_freshness, render_warnings
from .format import fmt_time
from .guard import describe
from .safe import code, md_escape, sanitize_answer_markdown, to_plain_text

PARTIAL_NOTE = (
    ":material/info: This run ended before a complete answer was written. The sources and calculations below are "
    "what the research service returned; each shows its own validation status."
)

STAGE_ICON = {
    "completed": ":material/check_circle:",
    "skipped": ":material/remove:",
    "failed": ":material/cancel:",
    "started": ":material/progress_activity:",
}


# ------------------------------------------------------------------------------------------ progress
def final_stage_states(events: list[ProgressEvent]) -> dict[ProgressStage, ProgressEvent]:
    last: dict[ProgressStage, ProgressEvent] = {}
    for e in events:
        last[e.stage] = e
    return last


def render_trail(turn: state.Turn) -> None:
    """Compact, truthful record of the six research stages for a finished turn."""
    if not turn.progress_reported or not turn.events:
        st.caption(
            ":material/history: Reopened from session history — stage-level progress was not recorded."
            if turn.restored
            else ":material/info: This service did not report stage-level progress."
        )
        return
    last = final_stage_states(turn.events)
    with st.container(horizontal=True, key=f"cii-trail-{turn.turn_id}"):
        for stage in ProgressStage:
            ev = last.get(stage)
            st_state = ev.state if ev else "skipped"
            cls = {"completed": "done", "skipped": "skip", "failed": "fail"}.get(st_state, "skip")
            with st.container(key=f"cii-step-{cls}-{turn.turn_id}-{stage.value}"):
                st.markdown(f"{STAGE_ICON.get(st_state, '')} {PROGRESS_LABELS[stage]}")
    total = turn.events[-1].elapsed_ms if turn.events else 0
    with st.expander(f"Research steps · {total:,} ms", icon=":material/timeline:"):
        lines = []
        for stage in ProgressStage:
            ev = last.get(stage)
            if ev is None:
                continue
            lines.append(
                f"- {STAGE_ICON.get(ev.state, '')} **{PROGRESS_LABELS[stage]}** — {ev.state}"
                + (f": {md_escape(ev.detail)}" if ev.detail else "")
                + f" · {ev.elapsed_ms:,} ms"
            )
        st.markdown("\n".join(lines))
        if state.is_demo():
            st.caption("Stages ran over the synthetic demo dataset; timings are real measurements of that run.")


def run_live(turn: state.Turn, ask_stream: Callable[[], object] | None, ask: Callable[[], AnswerEnvelope]) -> None:
    """Execute a question, showing each stage as the service reports it (never simulated)."""
    with st.status("Checking scope…", expanded=True) as status:
        try:
            if ask_stream is None:
                turn.progress_reported = False
                st.write("Waiting for the research service (stage-level progress is not reported).")
                turn.envelope = ask()
            else:
                for item in ask_stream():  # type: ignore[attr-defined]
                    if isinstance(item, ProgressEvent):
                        turn.events.append(item)
                        label = PROGRESS_LABELS[item.stage]
                        if item.state == "started":
                            status.update(label=f"{label}…")
                        elif item.state in ("completed", "failed"):
                            st.markdown(
                                f"{STAGE_ICON[item.state]} **{label}**"
                                + (f" — {md_escape(item.detail)}" if item.detail else "")
                            )
                    elif isinstance(item, AnswerEnvelope):
                        turn.envelope = item
        except Exception as exc:  # a failing service must not take the whole page down (F §6 rule 5)
            failure = describe(exc, what="research run")
            turn.error = failure.markdown()
            turn.retryable = failure.retryable
            st.markdown(f":material/error: {turn.error}")
        env = turn.envelope
        failed = env is None or env.status in (RunStatus.FAILED, RunStatus.TIMED_OUT)
        status.update(
            label="Research finished" if not failed else "Research ended with an error",
            state="error" if failed else "complete",
            expanded=False,
        )


# ------------------------------------------------------------------------------------------ turns
def render_user(turn: state.Turn) -> None:
    with st.container(key=f"cii-msg-user-{turn.turn_id}"):
        st.markdown(md_escape(turn.question))
    st.caption(f"You · {fmt_time(turn.asked_at)}" + (" · reopened" if turn.restored else ""), text_alignment="right")


def render_assistant(
    turn: state.Turn,
    *,
    names: dict[UUID, str],
    metrics: dict[str, MetricSummary],
    on_retry: Callable[[str], None],
    retry_block: str | None = None,
) -> None:
    """``retry_block`` is why a new run cannot start right now (the composer's gate), or None (UI-05)."""
    env = turn.envelope
    demo = state.is_demo()
    with st.container(key=f"cii-msg-assistant-{turn.turn_id}"):
        with st.container(horizontal=True, vertical_alignment="center", key=f"cii-assistant-head-{turn.turn_id}"):
            st.markdown(":material/auto_awesome: **CII Research**")
            if env is not None:
                st.markdown(badges.RUN[env.status])
            if demo:
                st.markdown(
                    badges.DEMO,
                    help="Generated by the deterministic demo service from fictional data. Not real research.",
                )
        render_trail(turn)
        if env is None:
            with st.container(key=f"cii-glass-secondary-error-{turn.turn_id}"):
                st.markdown(
                    f":material/error: **The research run did not complete.** "
                    f"{turn.error or 'The research service returned no answer.'}"
                )
                st.caption(
                    "Nothing was answered for this question."
                    + (" Use Retry to start a new run." if can_retry(turn) and not retry_block else "")
                )
        elif env.refusal is not None:
            _refusal(env)
        elif env.status != RunStatus.COMPLETED:
            with st.container(key=f"cii-glass-secondary-status-{turn.turn_id}"):
                st.markdown(
                    sanitize_answer_markdown(env.answer_markdown, style_markers=False)
                    or "The run ended without an answer."
                )
                if env.citations or env.calculations:
                    st.caption(PARTIAL_NOTE)
        else:
            with st.container(key=f"cii-answer-body-{turn.turn_id}"):
                st.markdown(sanitize_answer_markdown(env.answer_markdown))
        if env is not None:
            _evidence(env, turn_id=turn.turn_id, names=names, metrics=metrics, demo=demo)
        if env is not None:
            with st.container(key=f"cii-disclaimer-{turn.turn_id}"):
                st.markdown(md_escape(env.disclaimer))
        _actions(turn, on_retry, retry_block)


def _evidence(
    env: AnswerEnvelope, *, turn_id: str, names: dict[UUID, str], metrics: dict[str, MetricSummary], demo: bool
) -> None:
    """Calculations, sources, warnings and per-issuer freshness — for every run status, not only `completed`.

    J §10: a stale-availability warning is attached to every answer; I §4.7: `finalize` always builds warnings
    and freshness; ADR-0011: an overrun returns whatever validated content exists. Each source keeps its own
    validation badge, so partial evidence is never presented as more than it is.
    """
    if env.calculations:
        st.markdown(f"### Calculations · {len(env.calculations)}")
        for n, c in enumerate(env.calculations):
            render_calculation(
                c,
                issuer_name=names.get(c.issuer_id, "Unknown issuer"),
                metric=metrics.get(c.metric_id),
                demo=demo,
                key=f"{turn_id}-{n}",
            )
    render_citations(env.citations, demo=demo, key=turn_id, archive_ciks=citation_archive_ciks(env))
    render_warnings(env.warnings, names, key=turn_id)
    render_freshness(env.freshness, key=turn_id)


def citation_archive_ciks(env: AnswerEnvelope) -> dict[str, str | None]:
    """Archive CIK per cited accession, from the filing metadata the UI can see: the ``FilingRef``s carried by
    the answer's calculations and the filing registry (P-UI-04). Never the cited issuer's CIK (UI-04)."""
    linked = [c for c in env.citations if c.sec_document_url or c.sec_filing_index_url]
    accessions = [c.accession_number for c in linked if c.accession_number]
    if not accessions:
        return {}
    refs = [r for calc in env.calculations for r in calc.citations]
    registry = state.registry_archive_ciks(accessions)
    return {acc: archive_cik_for(acc, refs, registry) for acc in accessions}


def _refusal(env: AnswerEnvelope) -> None:
    info = env.refusal
    if info is None:
        return
    with st.container(key=f"cii-glass-secondary-refusal-{env.query_run_id.hex[:8]}"):
        icon = ":material/help:" if env.status == RunStatus.NEEDS_CLARIFICATION else ":material/shield:"
        st.markdown(f"{icon} {md_escape(info.message)}")
        if info.suggestion:
            st.caption(md_escape(info.suggestion))


# Statuses for which running the same question again can give a different outcome. `failed` is included because
# the envelope carries no `retryable` flag (UI-GAP-05). Refusals, clarifications, abstentions, completed answers
# and the rate limit (`budget_exhausted`) are deterministic for the same question and scope (UI-DEF-17).
RETRYABLE_STATUSES = frozenset({RunStatus.FAILED, RunStatus.TIMED_OUT})


def can_retry(turn: state.Turn) -> bool:
    if turn.envelope is None:
        return turn.retryable  # from the raised error; unexpected errors count as retryable
    return turn.envelope.status in RETRYABLE_STATUSES


def _actions(turn: state.Turn, on_retry: Callable[[str], None], retry_block: str | None = None) -> None:
    env = turn.envelope
    with st.container(horizontal=True, vertical_alignment="center", key=f"cii-actions-{turn.turn_id}"):
        if env is not None and (env.answer_markdown or env.refusal):
            with st.popover("Copy", icon=":material/content_copy:", key=f"cii-copy-{turn.turn_id}"):
                st.caption("Plain-text answer — use the copy icon in the top-right corner of the box.")
                body = to_plain_text(env.answer_markdown) if env.answer_markdown else env.refusal.message  # type: ignore[union-attr]
                st.code(body + "\n\n" + (env.disclaimer if env else ""), language=None, wrap_lines=True)
        if can_retry(turn):
            # Retry starts a new run, so it is gated exactly like the composer (chat unavailable, status unknown,
            # no research-ready company in scope): shown, but disabled with the reason.
            st.button(
                "Retry",
                icon=":material/refresh:",
                key=f"cii-retry-{turn.turn_id}",
                on_click=on_retry,
                args=(turn.question,),
                disabled=retry_block is not None,
                help=f"Retry is unavailable: {md_escape(retry_block)}"
                if retry_block
                else "Starts a new research run for this question with the current scope.",
            )
            if retry_block:
                st.caption(f"Retry is unavailable: {md_escape(retry_block)}")
        if env is not None and env.trace_id:
            st.caption(f"Trace {code(env.trace_id)}")
