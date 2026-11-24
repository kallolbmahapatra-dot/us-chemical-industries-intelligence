"""Typed access to Streamlit session state.

State is per browser session and in memory only (nothing persisted, no credentials). The service bundle is
built once per session; the research session (`SessionState`) is owned by `ResearchAppService`, and the UI
keeps only presentation state: rendered turns (with their progress events), the scope mode and display
preferences.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import streamlit as st

from cii.app_services.bundle import ServiceBundle, ServiceModeError, build_services
from cii.contracts.answers import AnswerEnvelope
from cii.contracts.app_views import ProgressEvent, QueryFilters, ServiceMode, SessionState, SystemStatus
from cii.contracts.errors import CIIError
from cii.contracts.issuer import CatalogueEntry

ScopeMode = Literal["companies", "industry", "catalogue"]

_K = "cii."


@dataclass
class Turn:
    turn_id: str
    question: str
    asked_at: datetime
    events: list[ProgressEvent] = field(default_factory=list)
    envelope: AnswerEnvelope | None = None
    restored: bool = False  # reopened from session history (progress events not available)
    progress_reported: bool = True


def _get(key: str, default):  # type: ignore[no-untyped-def]
    full = _K + key
    if full not in st.session_state:
        st.session_state[full] = default() if callable(default) else default
    return st.session_state[full]


def _set(key: str, value) -> None:  # type: ignore[no-untyped-def]
    st.session_state[_K + key] = value


# ---------------------------------------------------------------------------------------- services
def services() -> ServiceBundle:
    """The app-service bundle for this browser session; stops the page with a clear error if unavailable."""
    if _K + "services" not in st.session_state:
        try:
            st.session_state[_K + "services"] = build_services()
        except ServiceModeError as exc:
            st.error(str(exc), icon=":material/error:")
            st.stop()
    return st.session_state[_K + "services"]


def is_demo() -> bool:
    return services().mode == ServiceMode.DEMO


def system_status() -> SystemStatus | None:
    svc = services().status
    return svc.system_status() if svc is not None else None


def research_session() -> SessionState:
    sid: UUID | None = st.session_state.get(_K + "session_id")
    research = services().research
    if sid is None:
        state = research.open_session("anon:streamlit")
        _set("session_id", state.session_id)
        return state
    history = services().research_history
    if history is not None:
        try:
            return history.get_session(sid)
        except CIIError:
            state = research.open_session("anon:streamlit")
            _set("session_id", state.session_id)
            return state
    return research.open_session("anon:streamlit")


def session_id() -> UUID:
    return research_session().session_id


# ---------------------------------------------------------------------------------------- selection
def selection_ids() -> list[UUID]:
    return list(research_session().selected_issuer_ids)


def filters() -> QueryFilters:
    return research_session().filters


def update_scope(ids: list[UUID] | None = None, flt: QueryFilters | None = None) -> str | None:
    """Persist selection and/or filters through ResearchAppService. Returns a user message on failure."""
    current = research_session()
    try:
        services().research.update_selection(
            current.session_id,
            ids if ids is not None else list(current.selected_issuer_ids),
            flt if flt is not None else current.filters,
        )
    except CIIError as exc:
        return exc.user_message
    return None


def catalogue_index() -> dict[UUID, CatalogueEntry]:
    """All catalogue rows visible to research (core + adjacent, any tier, incl. foreign/inactive)."""
    from cii.contracts.app_views import CatalogueSearch
    from cii.contracts.enums import PublishedTier

    cached = st.session_state.get(_K + "catalogue_index")
    if cached is None:
        page = services().catalogue.search(
            CatalogueSearch(
                include_foreign_domiciled=True,
                include_inactive=True,
                tiers=[PublishedTier.A, PublishedTier.B, PublishedTier.C],
                page_size=200,
            )
        )
        cached = {e.issuer.issuer_id: e for e in page.items}
        _set("catalogue_index", cached)
    return cached


def selected_entries() -> list[CatalogueEntry]:
    idx = catalogue_index()
    return [idx[i] for i in selection_ids() if i in idx]


# ---------------------------------------------------------------------------------------- conversation
def turns() -> list[Turn]:
    return _get("turns", list)


def add_turn(question: str) -> Turn:
    t = Turn(turn_id=uuid4().hex[:10], question=question, asked_at=datetime.now(UTC))
    turns().append(t)
    return t


def new_research() -> None:
    """Start a new conversation thread. Selection and filters stay; history remains on the History page."""
    _set("turns", [])
    _set("pending_question", None)


def pending_question() -> str | None:
    return st.session_state.get(_K + "pending_question")


def set_pending_question(text: str | None) -> None:
    _set("pending_question", text)


# ---------------------------------------------------------------------------------------- preferences
def scope_mode() -> ScopeMode:
    return _get("scope_mode", "companies")


def set_scope_mode(mode: ScopeMode) -> None:
    _set("scope_mode", mode)


def inspector_open() -> bool:
    return _get("inspector_open", True)


def set_inspector_open(value: bool) -> None:
    _set("inspector_open", value)


def reduce_motion() -> bool:
    return _get("reduce_motion", False)


def set_reduce_motion(value: bool) -> None:
    _set("reduce_motion", value)


def flash(message: str | None = None, *, kind: str = "info") -> tuple[str, str] | None:
    """Store (or pop) a one-shot message shown after the next rerun."""
    if message is not None:
        _set("flash", (kind, message))
        return None
    value = st.session_state.pop(_K + "flash", None)
    return value
