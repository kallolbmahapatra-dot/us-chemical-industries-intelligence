"""Right-hand research inspector: companies, scope, filing filters, source context and system status."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import streamlit as st

from cii.contracts.agent import INDUSTRY_SCOPE_MAX_ISSUERS, SELECTION_MAX_ISSUERS
from cii.contracts.enums import PublishedTier
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.warning_texts import reason_text

from . import badges, state
from .format import fmt_date, fmt_et
from .nav import path
from .safe import md_escape, plain

# Provisional default for the filing-date range (UI-06). J §5 makes the corpus window the default range; the window
# itself is defined per corpus manifest (conventions glossary, D-11) and no service reports it (UI-GAP-09). 1,825
# dates is the conventions' default and D-11's recommended default — D-11 is OPEN, so this is not an approved value.
PROVISIONAL_CORPUS_DAYS = 1825
WINDOW_HELP = (
    "Defaults to the last 1,825 days up to the catalogue date. This is a provisional corpus window: the services do "
    "not report the actual window yet. Leaving the full default range applies no date filter."
)
SCOPE_LABELS = {"companies": "Selected companies", "industry": "Industry-wide", "catalogue": "Catalogue & help"}
SCOPE_SHORT = {"companies": "Companies", "industry": "Industry", "catalogue": "Catalogue"}


def picker_label(e: CatalogueEntry) -> str:
    """Searchable label: name, ticker, CIK (type-to-search matches any of them)."""
    ticker = f" · {e.tickers[0]}" if e.tickers else ""
    return f"{e.issuer.name}{ticker} · CIK {e.issuer.cik}"


def _on_picker_change() -> None:
    ids = list(st.session_state.get("cii-ctx-picker") or [])
    # The picker lists only issuers the catalogue describes now; selected ones it cannot show stay selected until
    # removed explicitly, instead of being dropped by an unrelated change (UI-06).
    ids += [i for i in state.unresolved_selection() if i not in ids]
    msg = state.update_scope(ids=ids)
    if msg:
        state.flash(msg, kind="warning")  # update_scope returns escaped Markdown


def remove_issuer(issuer_id: UUID) -> None:
    ids = [i for i in state.selection_ids() if i != issuer_id]
    msg = state.update_scope(ids=ids)
    if msg:
        state.flash(msg, kind="warning")  # update_scope returns escaped Markdown


def open_issuer(issuer_id: UUID) -> None:
    st.session_state["cii.issuer_detail"] = issuer_id


def remove_unlisted() -> None:
    """Remove selected issuers that a complete, current catalogue no longer lists."""
    idx = state.catalogue_index()
    msg = state.update_scope(ids=[i for i in state.selection_ids() if i in idx])
    if msg:
        state.flash(msg, kind="warning")  # update_scope returns escaped Markdown


def corpus_window() -> tuple[date, date] | None:
    """The provisional default filing-date range: PROVISIONAL_CORPUS_DAYS dates ending on the catalogue date.

    The end is the catalogue snapshot date the services report; without one, the newest availability check in
    the catalogue (the same information, per issuer). Never the wall clock (UI-06); None when neither is known.
    """
    end = state.catalogue_date()
    if end is None:
        checks = [e.last_success_at for e in state.catalogue_index().values() if e.last_success_at]
        end = max(checks).date() if checks else None
    if end is None:
        return None
    return end - timedelta(days=PROVISIONAL_CORPUS_DAYS - 1), end


def window_fiscal_years(window: tuple[date, date] | None, extra: list[int] | None = None) -> list[int]:
    """Fiscal-year labels for the years the window touches (newest first), plus years already saved, so a saved
    year is never hidden or silently dropped. Which periods actually have data is not exposed yet (UI-GAP-09)."""
    years = set(extra or [])
    if window is not None:
        years |= set(range(window[0].year, window[1].year + 1))
    return sorted(years, reverse=True)


def fiscal_year_options(extra: list[int] | None = None) -> list[int]:
    return window_fiscal_years(corpus_window(), extra)


def _on_filters_change() -> None:
    window = corpus_window()
    rng = tuple(st.session_state.get("cii-ctx-dates") or ())
    current = state.filters()
    date_from, date_to = current.filing_date_from, current.filing_date_to
    if len(rng) == 2:  # a complete range; equal to the default window = no filter
        date_from = None if window and rng[0] == window[0] else rng[0]
        date_to = None if window and rng[1] == window[1] else rng[1]
    elif not rng and window is None:  # cleared, with no default range to fall back to
        date_from = date_to = None
    years = sorted(st.session_state.get("cii-ctx-years") or [])
    # model_copy keeps fields this panel does not edit (e.g. form_families set by the service): a UI change
    # must not reset them to their defaults.
    flt = current.model_copy(
        update={
            "filing_date_from": date_from,
            "filing_date_to": date_to,
            "fiscal_years": years,
            "include_amendments": bool(st.session_state.get("cii-ctx-amend", True)),
        }
    )
    msg = state.update_scope(flt=flt)
    if msg:
        state.flash(msg, kind="warning")  # update_scope returns escaped Markdown


def render_selected_cards(entries: list[CatalogueEntry], key: str) -> None:
    for e in entries:
        with st.container(key=f"cii-sel-card-{key}-{e.issuer.issuer_id.hex[:10]}"):
            top_l, top_r = st.columns([5, 1], vertical_alignment="center")
            with top_l:
                st.markdown(f"**{plain(e.issuer.name, 48)}**")
            with top_r:
                # Icon-only visually; the label stays in the DOM as the button's accessible name (see
                # components.css "icon buttons"), so screen readers announce which company is removed.
                st.button(
                    f"Remove {plain(e.issuer.name)} from the selection",
                    type="tertiary",
                    key=f"cii-iconbtn-close-{key}-{e.issuer.issuer_id.hex}",
                    help=f"Remove {plain(e.issuer.name)} from the selection",
                    on_click=remove_issuer,
                    args=(e.issuer.issuer_id,),
                )
            ticker = f"{plain(e.tickers[0])} · " if e.tickers else ""
            st.caption(f"{ticker}CIK {e.issuer.cik} · {e.business_category.value.replace('_', ' ').capitalize()}")
            st.markdown(f"{badges.TIER[e.published_tier]} {badges.READINESS[e.research_readiness]}")
            notes = []
            if e.is_stale:
                notes.append(":material/schedule: Availability last confirmed over 48 h ago")
            if e.published_tier == PublishedTier.B:
                notes.append(":material/rule: Partial data — some calculations disabled")
            if e.us_domiciled is False:
                notes.append(f":material/public: Incorporated in {plain(e.incorporation_jurisdiction or 'non-US')}")
            if not e.chat_enabled:
                notes.append(":material/search_off: Not indexed for research chat")
            for r in e.failure_reasons[:2]:
                notes.append(f":material/info: {md_escape(reason_text(r))}")
            for n in notes:
                st.caption(n)


def render_inspector(*, last_citations: list | None = None, latest_asked: bool = False) -> None:
    """``last_citations`` are the latest turn's citations; ``latest_asked`` says whether a question was asked."""
    entries = state.selected_entries()
    idx = state.catalogue_index()
    selectable = sorted((e for e in idx.values() if e.selectable), key=lambda e: e.issuer.name)
    with st.container(key="cii-inspector"):
        head_l, head_r = st.columns([5, 1], vertical_alignment="center")
        with head_l:
            st.markdown("**Research context**")
        with head_r:
            st.button(
                "Hide the research context panel",
                type="tertiary",
                key="cii-iconbtn-panel-ctx-close",
                help="Hide the context panel",
                on_click=state.set_inspector_open,
                args=(False,),
            )

        # --- Companies ---------------------------------------------------------------------------
        with st.container(key="cii-sec-title-companies"):
            st.markdown(f"Companies · {len(entries)}/{SELECTION_MAX_ISSUERS}")
        st.session_state["cii-ctx-picker"] = [e.issuer.issuer_id for e in entries]
        st.multiselect(
            "Add companies",
            options=[e.issuer.issuer_id for e in selectable],
            format_func=lambda i: picker_label(idx[i]),
            key="cii-ctx-picker",
            max_selections=SELECTION_MAX_ISSUERS,
            placeholder="Search name, ticker or CIK",
            on_change=_on_picker_change,
            label_visibility="collapsed",
            filter_mode="contains",
            select_all=False,
            help="Only selectable issuers are listed (Tier A or B, active). Former names are searchable in the "
            "Company catalogue.",
        )
        if 0 < len(entries) < SELECTION_MAX_ISSUERS:
            st.caption("Type a name, ticker or CIK above to add another company.")
        elif len(entries) >= SELECTION_MAX_ISSUERS:
            st.caption(f"Maximum of {SELECTION_MAX_ISSUERS} companies selected. Remove one to add another.")
        render_selected_cards(entries, key="ctx")
        if note := unresolved_selection_note():
            st.caption(note)
            if _unresolved_removable():
                st.button(
                    "Remove companies no longer listed",
                    icon=":material/playlist_remove:",
                    key="cii-remove-unlisted",
                    on_click=remove_unlisted,
                    type="tertiary",
                )
        elif not entries:
            st.caption("No company selected. Pick up to five, or switch the scope to industry-wide.")

        # --- Scope -------------------------------------------------------------------------------
        with st.container(key="cii-sec-title-scope"):
            st.markdown("Research scope")
        st.session_state["cii-ctx-scope"] = state.scope_mode()
        st.segmented_control(
            "Research scope",
            options=list(SCOPE_LABELS),
            format_func=SCOPE_SHORT.get,
            key="cii-ctx-scope",
            label_visibility="collapsed",
            required=True,
            on_change=lambda: state.set_scope_mode(st.session_state["cii-ctx-scope"]),
        )
        st.caption(scope_explanation(entries, idx))

        # --- Filings -----------------------------------------------------------------------------
        with st.container(key="cii-sec-title-filings"):
            st.markdown("Filings")
        window = corpus_window()
        flt = state.filters()
        if window is not None:
            start, end = window
            value = (flt.filing_date_from or start, flt.filing_date_to or end)
            st.session_state["cii-ctx-dates"] = value
            st.date_input(
                "Filing date range",
                key="cii-ctx-dates",
                # Widen the bounds to a saved range outside the window instead of raising (which took the panel
                # down) or clamping (which would misstate the filter actually applied).
                min_value=min(start, *value),
                max_value=max(end, *value),
                format="YYYY-MM-DD",
                on_change=_on_filters_change,
                help=WINDOW_HELP,
            )
        else:  # no catalogue date at all: show the saved range only, never one ending on today's date (UI-06)
            saved = tuple(d for d in (flt.filing_date_from, flt.filing_date_to) if d is not None)
            st.session_state["cii-ctx-dates"] = saved if len(saved) == 2 or flt.filing_date_from else ()
            st.date_input(
                "Filing date range",
                key="cii-ctx-dates",
                format="YYYY-MM-DD",
                on_change=_on_filters_change,
                help=WINDOW_HELP,
            )
            st.caption("The catalogue date is not reported, so no default filing-date range is applied.")
            if flt.filing_date_to and not flt.filing_date_from:  # never hide a saved filter the picker cannot show
                st.caption(f"Filter applied: filed on or before {fmt_date(flt.filing_date_to)}.")
        years = sorted(fiscal_year_options(flt.fiscal_years))
        st.session_state["cii-ctx-years"] = list(flt.fiscal_years)
        st.pills(
            "Fiscal years",
            options=years,
            selection_mode="multi",
            format_func=lambda y: f"FY{y}",
            key="cii-ctx-years",
            on_change=_on_filters_change,
            help="None selected = all fiscal years.",
        )
        st.session_state["cii-ctx-amend"] = flt.include_amendments
        st.toggle("Include amended filings (10-K/A, 10-Q/A)", key="cii-ctx-amend", on_change=_on_filters_change)
        if flt.form_families is not None:  # set by the service, not editable here: shown so it is not hidden
            st.caption("Form types limited to " + ", ".join(plain(f.value) for f in flt.form_families) + ".")

        # --- Source context ----------------------------------------------------------------------
        with st.container(key="cii-sec-title-sources"):
            st.markdown("Source context")
        _source_context(entries, last_citations or [], latest_asked=latest_asked)

        # --- System ------------------------------------------------------------------------------
        with st.container(key="cii-sec-title-system"):
            st.markdown("System")
        _system_rows()


def scope_explanation(entries: list[CatalogueEntry], idx: dict[UUID, CatalogueEntry]) -> str:
    mode = state.scope_mode()
    ready_sel = [e for e in entries if e.chat_enabled]
    ready_all = [e for e in idx.values() if e.chat_enabled]
    if mode == "companies":
        if not entries:
            return "Questions apply to the selected companies. Select at least one research-ready company."
        return (
            f"Questions apply to {len(ready_sel)} research-ready of {len(entries)} selected compan"
            f"{'y' if len(entries) == 1 else 'ies'}."
        )
    if mode == "industry":
        if ready_sel:
            return (
                f"Industry questions use your {len(ready_sel)} selected research-ready compan"
                f"{'y' if len(ready_sel) == 1 else 'ies'}. Clear the selection to use all research-ready issuers."
            )
        n = min(len(ready_all), INDUSTRY_SCOPE_MAX_ISSUERS)
        return (
            f"Industry questions run on {n} of {len(ready_all)} research-ready issuers "
            f"(cap {INDUSTRY_SCOPE_MAX_ISSUERS}, at least one passage per issuer where available)."
        )
    return "Ask which companies are available, how research readiness works, or how to use CII."


def unresolved_selection_note() -> str | None:
    """Explains selected companies that cannot be shown, so neither an error nor a catalogue refresh makes the
    selection look smaller than it is (UI-05, UI-06)."""
    missing = state.unresolved_selection()
    if not missing:
        return None
    n = len(missing)
    some = f"{n} selected compan{'y' if n == 1 else 'ies'}"
    if state.catalogue_unavailable():
        return (
            f":material/cloud_off: {some} cannot be shown because the company catalogue is unavailable. "
            "The selection is kept."
        )
    if not state.catalogue_complete():
        return f":material/info: {some} cannot be shown because the catalogue list was not loaded completely."
    names = [state.known_name(i) for i in missing]
    who = ", ".join(plain(x, 48) for x in names if x) or some
    unnamed = sum(x is None for x in names)
    if unnamed and any(names):
        who += f" and {unnamed} other{'s' if unnamed != 1 else ''}"
    verb = "is" if n == 1 else "are"
    return (
        f":material/playlist_remove: {who} {verb} no longer listed in the company catalogue (removed or "
        f"reclassified). {'It stays' if n == 1 else 'They stay'} selected until you remove "
        f"{'it' if n == 1 else 'them'}; research about {'it' if n == 1 else 'them'} may fail."
    )


def _unresolved_removable() -> bool:
    return bool(state.unresolved_selection()) and not state.catalogue_unavailable() and state.catalogue_complete()


def _source_context(entries: list[CatalogueEntry], citations: list, *, latest_asked: bool = False) -> None:
    filings: dict[str, tuple[str, str, date | None]] = {}
    for c in citations:
        if c.accession_number and c.accession_number not in filings:
            filings[c.accession_number] = (c.issuer.name, c.form or "—", c.filing_date)
    if filings:
        st.caption("Filings cited in the latest answer:")
        lines = [
            f"- {badges.form_badge(form)} {plain(name, 30)} · {fmt_date(d)}"
            for name, form, d in list(filings.values())[:6]
        ]
        st.markdown("\n".join(lines))
        if len(filings) > 6:
            st.caption(f"+ {len(filings) - 6} more in the answer's Sources section")
        return
    if latest_asked:
        st.caption("The latest question returned no cited filings.")
    if entries:
        lines = [
            f"- **{plain(e.issuer.name, 30)}** — {plain(e.latest_tracked_form or '—')} filed "
            f"{fmt_date(e.latest_tracked_filing_date)}"
            for e in entries
        ]
        st.markdown("\n".join(lines))
        st.caption("Latest tracked filings of the selected companies.")
    else:
        st.caption("Cited filings appear here after an answer.")


def _system_rows() -> None:
    check = state.status_check()
    status = check.status
    if check.failure is not None:
        st.caption(f":material/cloud_off: System status could not be retrieved. {check.failure.markdown()}")
        return
    if status is None:
        st.caption("System status is not reported by this service.")
        return
    colour = {"available": "green", "degraded": "orange", "unavailable": "red", "not_configured": "gray"}
    text = {
        "available": "available",
        "degraded": "degraded",
        "unavailable": "unavailable",
        "not_configured": "not connected",
    }
    with st.container(key="cii-status-row-ctx"):
        st.markdown(
            f":violet-badge[{status.mode.value.capitalize()} mode] "
            + (":green-badge[Chat available]" if status.chat_available else ":red-badge[Chat disabled]")
        )
        for comp in status.components:
            st.markdown(f":{colour[comp.state]}[●] {plain(comp.label)} — {text[comp.state]}")
        if status.catalogue_as_of:
            st.caption(f"Catalogue as of {fmt_et(status.catalogue_as_of)}")
    st.page_link(path("settings"), label="System status & settings", icon=":material/tune:")
