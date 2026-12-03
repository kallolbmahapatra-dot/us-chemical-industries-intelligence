"""Typed access to Streamlit session state (per browser session, in memory only; nothing persisted).

Keys are namespaced ``cii.`` so a widget key can never collide with application state. No credential is ever
stored here; the anonymous session id is an opaque server token, not a secret.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import streamlit as st

from api_contract.models import (
    Capabilities,
    IssuerFilters,
    IssuerSummary,
    QueryState,
    ResearchAnswer,
    ResearchRequest,
)
from app.api.client import CiiApiClient, Fetched, VisitorSession
from app.api.errors import ApiError
from app.config import UiSettings
from app.domain.ordering import DEFAULT_CAP, Scope
from app.runtime import shared_client, shared_settings

_K = "cii."
CLIENT_KEY = _K + "client"  # tests inject a client here before the first run


def _get(key: str, default: Any) -> Any:
    full = _K + key
    if full not in st.session_state:
        st.session_state[full] = default() if callable(default) else default
    return st.session_state[full]


def _set(key: str, value: Any) -> None:
    st.session_state[_K + key] = value


# ----------------------------------------------------------------------------------------- services
def client() -> CiiApiClient:
    injected = st.session_state.get(CLIENT_KEY)
    return injected if injected is not None else shared_client()


def settings() -> UiSettings:
    return client().settings if st.session_state.get(CLIENT_KEY) is not None else shared_settings()


def capabilities() -> Fetched[Capabilities] | None:
    """Capabilities, or None when they cannot be fetched (pages fall back to documented defaults)."""
    try:
        return client().get_capabilities()
    except ApiError:
        return None


def cap() -> int:
    """How many issuers a visitor may select explicitly (selection panel, explorer picker, comparison).

    The backend reports it as ``max_selected_issuers`` (contract 1.1.0); without it the research-context cap applies.
    """
    caps = capabilities()
    if caps is None:
        return DEFAULT_CAP
    selected = caps.data.max_selected_issuers
    return min(selected, caps.data.max_research_ready_issuers) if selected else caps.data.max_research_ready_issuers


def context_cap() -> int:
    """The D-04 research-context cap (ADR-0017): selected issuers first, then filled by recency, at most this many."""
    caps = capabilities()
    return caps.data.max_research_ready_issuers if caps else DEFAULT_CAP


# ----------------------------------------------------------------------------------------- catalogue
def catalogue_index() -> dict[str, IssuerSummary]:
    """Every issuer visible to the public UI, keyed by CIK (bounded paging; cached by the client)."""
    try:
        items = client().list_all_issuers(IssuerFilters())
    except ApiError:
        return {}
    return {i.cik: i for i in items}


# ----------------------------------------------------------------------------------------- selection
def selection() -> list[str]:
    return list(_get("selection", list))


def set_selection(ciks: list[str]) -> None:
    chosen = list(dict.fromkeys(ciks))
    _set("selection", chosen)
    if not chosen and st.session_state.get(_K + "scope") == "selected":
        _set("scope", None)  # nothing picked any more: fall back to the default below instead of an empty scope


def scope() -> Scope:
    """What a question covers. The visitor's explicit choice wins; without one, the assistant answers from the
    companies they picked, or from every research-ready company when they picked none (so a first question
    never needs a detour through the catalogue)."""
    chosen = st.session_state.get(_K + "scope")
    if chosen in ("selected", "industry"):
        return chosen  # type: ignore[no-any-return]
    return "selected" if selection() else "industry"


def set_scope(value: Scope | None) -> None:
    """Record an explicit choice; ``None`` returns to the default described in :func:`scope`."""
    _set("scope", value)


# ----------------------------------------------------------------------------------------- research
@dataclass
class Turn:
    turn_id: str
    question: str
    asked_at: datetime
    request: ResearchRequest
    answer: ResearchAnswer | None = None
    state: QueryState | None = None
    error: ApiError | None = None
    meta_provenance: str | None = None
    rate_remaining: int | None = None
    rate_limit: int | None = None
    notes: list[str] = field(default_factory=list)


def visitor() -> VisitorSession:
    return _get("visitor", VisitorSession)


def turns() -> list[Turn]:
    return _get("turns", list)


def add_turn(turn: Turn) -> None:
    items = turns()
    items.append(turn)
    del items[:-20]  # bounded: keep the last 20 turns of this browser session


def new_conversation() -> None:
    """Start a fresh chat: no turns, no queued question, and a new conversation id for the backend."""
    _set("turns", [])
    _set("pending_question", None)
    st.session_state.pop(_K + "conversation_id", None)


def conversation_id() -> str:
    return _get("conversation_id", lambda: f"conv-{datetime.now().strftime('%Y%m%d%H%M%S%f')}")


def advisory_accepted(version: str | None) -> bool:
    v = visitor()
    return bool(version) and v.accepted_version == version


def pending_question() -> str | None:
    return st.session_state.get(_K + "pending_question")


def set_pending_question(text: str | None) -> None:
    _set("pending_question", text)


# ----------------------------------------------------------------------------------------- navigation
def open_issuer(cik: str) -> None:
    _set("issuer_cik", cik)


def current_issuer() -> str | None:
    return st.session_state.get(_K + "issuer_cik")


def open_filing(cik: str, accession: str) -> None:
    _set("filing_ref", (cik, accession))


def current_filing() -> tuple[str, str] | None:
    return st.session_state.get(_K + "filing_ref")


def open_trace(trace_id: str) -> None:
    _set("trace_id", trace_id)


def current_trace() -> str | None:
    return st.session_state.get(_K + "trace_id")

