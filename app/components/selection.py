"""The global "Selected companies" panel (sidebar) and the shared selection callbacks.

Selection order is meaningful (ADR-0017 D-04: user-selected issuers come first, in the order chosen), so the
selection is an ordered list kept in ``st.session_state`` and every widget that edits it goes through a callback
here. Callbacks run before the next script run, which is the one moment a widget's own state may be set.
"""

from __future__ import annotations

from html import escape

import streamlit as st

from api_contract.models import IssuerSummary
from app import state
from app.domain.ordering import apply_selection, plan_research_context

PICKER_KEY = "cii-picker"


def _push_to_picker() -> None:
    if PICKER_KEY in st.session_state:
        st.session_state[PICKER_KEY] = state.selection()


def on_picker_change() -> None:
    """Merge the multiselect's value into the ordered selection (keeps order, enforces the cap)."""
    desired = list(st.session_state.get(PICKER_KEY, []))
    state.set_selection(apply_selection(state.selection(), desired, cap=state.cap()))
    _push_to_picker()


def toggle(cik: str) -> None:
    current = state.selection()
    if cik in current:
        current.remove(cik)
    elif len(current) < state.cap():
        current.append(cik)
    state.set_selection(current)
    _push_to_picker()


def remove(cik: str) -> None:
    state.set_selection([c for c in state.selection() if c != cik])
    _push_to_picker()


def clear() -> None:
    state.set_selection([])
    _push_to_picker()


def label_for(issuer: IssuerSummary) -> str:
    ticker = issuer.tickers[0].ticker if issuer.tickers else "—"
    return f"{issuer.name} · {ticker} · CIK {issuer.cik}"


def render_panel(index: dict[str, IssuerSummary]) -> None:
    """Sidebar panel: the ordered selection, per-issuer remove buttons, and what a question would cover."""
    sel = state.selection()
    cap = state.cap()
    st.markdown(f"**Selected companies** · {len(sel)}/{cap}")
    if not sel:
        st.caption("None yet. Choose companies in the Issuer explorer, or ask an industry-wide question.")
        return
    for n, cik in enumerate(sel, start=1):
        issuer = index.get(cik)
        name = issuer.name.split(" (")[0] if issuer else f"CIK {cik}"
        ticker = issuer.tickers[0].ticker if issuer and issuer.tickers else ""
        ready = "" if issuer and issuer.research_ready else " · not research-ready"
        left, right = st.columns([5, 1], vertical_alignment="center")
        left.html(
            f'<div class="cii-sel-item"><span class="cii-sel-n">{n:02d}</span><span>{escape(name)}'
            f' <span class="cii-sel-tk">{escape(ticker)}{escape(ready)}</span></span></div>'
        )
        right.button(f"Remove {name} from the selection", key=f"cii-remove-{cik}", on_click=remove, args=(cik,), icon=":material/close:")
    st.button("Clear selection", key="cii-clear-selection", on_click=clear, width="stretch")
    plan = plan_research_context(sel, index.values(), scope=state.scope(), cap=state.context_cap())
    st.caption(
        f"A question would cover {len(plan.effective)} research-ready issuer(s)"
        + (f"; {len(plan.not_research_ready)} selected not research-ready are left out." if plan.not_research_ready else ".")
    )
