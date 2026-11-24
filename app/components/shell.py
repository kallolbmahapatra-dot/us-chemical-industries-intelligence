"""Application shell: left navigation rail, demo banner, page header and footer."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from cii.contracts import CONTRACT_VERSION
from cii.contracts.agent import DISCLAIMER, SELECTION_MAX_ISSUERS

from . import state
from .badges import TIER_TEXT
from .format import fmt_et
from .nav import PAGES, path
from .safe import md_escape, plain

# Static brand mark (code-owned constant; contains no data).
BRAND_HTML = """
<div class="cii-brand">
  <div class="cii-brand-mark" role="img" aria-label="CII"></div>
  <div>
    <div class="cii-brand-name">CII</div>
    <div class="cii-brand-sub">Chemical Industries Intelligence</div>
  </div>
</div>
"""


def render_rail(current_slug: str) -> None:
    with st.sidebar:
        st.html(BRAND_HTML)
        with st.container(key="cii-rail-new"):
            if st.button(
                "New research",
                icon=":material/add_comment:",
                type="primary",
                key="cii-new-research",
                help="Start a new conversation. Your company selection and scope are kept.",
            ):
                state.new_research()
                st.switch_page(path("research"))
        group = None
        for p in PAGES:
            if not p.in_rail:
                continue
            if p.group != group:
                group = p.group
                with st.container(key=f"cii-rail-label-{group.lower()}"):
                    st.markdown(group)
            active = p.slug == current_slug or (current_slug == "issuer" and p.slug == "catalogue")
            with st.container(key=f"cii-nav-{p.slug}{'--active' if active else ''}"):
                st.page_link(p.path, label=p.title, icon=p.icon)
        _rail_selection()


def _rail_selection() -> None:
    entries = state.selected_entries()
    with st.container(key="cii-rail-selection"):
        missing = state.unresolved_selection()
        st.markdown(f"**Selected companies** · {len(entries) + len(missing)}/{SELECTION_MAX_ISSUERS}")
        if missing:  # an error or a catalogue refresh must not make the selection look smaller (UI-05, UI-06)
            from .context_panel import unresolved_selection_note

            st.caption(unresolved_selection_note() or "")
        elif not entries:
            st.caption("None selected. Use the catalogue or the research context panel.")
        if entries:
            st.markdown(
                " ".join(f":violet-badge[{plain(e.tickers[0] if e.tickers else e.issuer.name[:12])}]" for e in entries),
                help="; ".join(f"{plain(e.issuer.name)} — {TIER_TEXT[e.published_tier]}" for e in entries),
            )
        if state.is_demo():
            st.markdown(":violet-badge[:material/science: Demo · synthetic data]")


def demo_banner() -> None:
    notice = state.demo_notice()
    if notice is None:
        return
    with st.container(key="cii-demo-banner"):
        st.markdown(
            ":material/science: **Demo mode** · Synthetic data — all companies, filings and figures are fictional. "
            "No SEC, database, vector-store or model connections are made.",
            help=md_escape(notice.detail),
        )


def _catalogue_banner() -> None:
    """The one place a catalogue load failure is reported (UI-06), whichever panels needed the catalogue."""
    failure = state.catalogue_failure()
    if failure is None:
        return
    if since := state.catalogue_stale_since():
        st.warning(
            f"**The company catalogue could not be refreshed.** Data loaded {fmt_et(since)} is shown, so tiers, "
            f"readiness and freshness may be out of date. {failure.markdown()}",
            icon=":material/history:",
        )
    else:
        st.error(f"**The company catalogue is unavailable.** {failure.markdown()}", icon=":material/cloud_off:")


def page_header(
    eyebrow: str, title: str, subtitle: str | None = None, actions: Callable[[], None] | None = None
) -> None:
    demo_banner()
    _catalogue_banner()
    flashed = state.flash()
    with st.container(key="cii-page-header"):
        if actions is None:
            _header_text(eyebrow, title, subtitle)
        else:
            left, right = st.columns([5, 2], vertical_alignment="bottom")
            with left:
                _header_text(eyebrow, title, subtitle)
            with right, st.container(horizontal=True, horizontal_alignment="right", key="cii-header-actions"):
                actions()
    if flashed:
        kind, message = flashed
        (st.success if kind == "success" else st.warning if kind == "warning" else st.info)(message)


def _header_text(eyebrow: str, title: str, subtitle: str | None) -> None:
    with st.container(key=f"cii-eyebrow-{eyebrow.lower().replace(' ', '-')}"):
        st.markdown(eyebrow)
    st.title(title, anchor=False)
    if subtitle:
        with st.container(key="cii-subtitle"):
            st.markdown(subtitle)


def section_label(text: str, key: str) -> None:
    with st.container(key=f"cii-sec-title-{key}"):
        st.markdown(text)


def footer() -> None:
    status = state.system_status()
    as_of = fmt_et(status.catalogue_as_of) if status and status.catalogue_as_of else "unknown"
    demo = " (synthetic demo catalogue)" if state.is_demo() else ""
    with st.container(key="cii-footer"):
        st.markdown(f"**{DISCLAIMER}**")
        st.markdown(
            f"Catalogue availability as of {as_of}{demo} · contracts v{CONTRACT_VERSION} · CII research workspace"
        )
