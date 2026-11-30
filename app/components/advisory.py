"""Visitor advisory and explicit data-handling acceptance (ADR-0017 D-01).

The text comes from the backend (``GET /advisory``) because only the backend knows what it logs, retains and shares
with inference providers. The UI never claims that no visitor data is processed. A 'draft' notice (logging and
retention not yet verified) is labelled as a draft on screen.
"""

from __future__ import annotations

from html import escape

import streamlit as st

from api_contract.models import Advisory
from app import state
from app.api.errors import ApiError

from .chips import banner, chip, render_chips
from .guard import show_error
from .safe import paragraph, plain


def render_processors(adv: Advisory) -> None:
    st.markdown("**What may be processed, and by whom**")
    st.markdown("\n".join(f"- **{plain(p.name)}** — {plain(p.role)} *Receives:* {plain(p.receives)}" for p in adv.processors))
    st.markdown("**What the service itself processes about a visit**")
    st.markdown("\n".join(f"- {plain(item)}" for item in adv.collected_data))
    if adv.retention:
        st.markdown(f"**Retention.** {plain(adv.retention)}")
    else:
        banner("warn", "<b>Retention is not yet documented.</b> Do not assume visitor data is deleted on any schedule.")
    if not adv.retention_verified:
        st.caption("Logging and retention behaviour has not yet been independently verified.")


def render_sections(adv: Advisory) -> None:
    for section in adv.sections:
        st.markdown(f"**{plain(section.heading)}**")
        st.markdown(paragraph(section.body))
        if section.bullets:
            st.markdown("\n".join(f"- {plain(b)}" for b in section.bullets))


def render_notice(adv: Advisory) -> None:
    """The full notice: status, summary, sections and processors."""
    render_chips(
        chip(f"Version {adv.version}", "neutral"),
        chip("Draft — retention not yet verified", "warn") if adv.status == "draft" else chip("Final", "ok"),
    )
    st.markdown(f"##### {plain(adv.title)}")
    st.markdown(paragraph(adv.summary))
    render_sections(adv)
    render_processors(adv)


def render_gate(adv: Advisory, *, key: str, compact: bool = False) -> bool:
    """Show the notice and an acceptance control. Returns True when this session has accepted the advisory.

    ``compact`` is the chat's form: the warning, who processes a question and how long it is kept stay in view, the
    itemised detail sits one tap away, and the acceptance control stays on screen (also on a phone). The advisory
    page keeps the full notice open.
    """
    client = state.client()
    visitor = state.visitor()
    if state.advisory_accepted(adv.version):
        with st.expander(f"Visitor advisory accepted (version {plain(adv.version)}) — view", icon=":material/verified_user:"):
            render_notice(adv)
        return True
    with st.container(border=True, key=f"cii-panel-{key}"):
        st.markdown("### Before your first question")
        banner("info", "<b>Read this first.</b> Your question is sent to an external inference service. Do not enter personal, confidential or sensitive information.")
        render_chips(
            chip(f"Version {adv.version}", "neutral"),
            chip("Draft — retention not yet verified", "warn") if adv.status == "draft" else chip("Final", "ok"),
        )
        if compact:
            who = ", ".join(plain(p.name) for p in adv.processors) or "not listed"
            kept = plain(adv.retention) if adv.retention else "not yet documented. Do not assume visitor data is deleted on any schedule."
            st.markdown(f"**Processed by:** {who}.  \n**Retention:** {kept}")
            with st.expander("What is processed, and by whom", icon=":material/article:"):
                render_processors(adv)
                render_sections(adv)
        else:
            render_processors(adv)
            with st.expander("Read the full notice", icon=":material/article:"):
                render_sections(adv)
        agreed = st.checkbox(adv.acceptance_label, key=f"{key}-agree")
        if st.button("Accept and continue", key=f"{key}-accept", type="primary", disabled=not agreed, icon=":material/check:"):
            try:
                client.accept_advisory(visitor, adv.version)
            except ApiError as exc:
                show_error(exc, what="Recording your acceptance")
                return False
            st.rerun()
    return False


def short_notice() -> str:
    return escape("Questions are processed by an external inference provider. Do not enter personal or confidential information.")
