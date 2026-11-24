"""Typed access to Streamlit session state.

State is per browser session and in memory only (nothing persisted, no credentials). The service bundle is
built once per session; the research session (`SessionState`) is owned by `ResearchAppService`, and the UI
keeps only presentation state: rendered turns (with their progress events), the scope mode and display
preferences.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID, uuid4

import streamlit as st

from cii.app_services.bundle import ServiceBundle, ServiceModeError, build_services
from cii.contracts.answers import AnswerEnvelope
from cii.contracts.app_views import (
    DemoNotice,
    Page,
    ProgressEvent,
    QueryFilters,
    ServiceMode,
    SessionState,
    SystemStatus,
)
from cii.contracts.enums import ChatSessionStatus
from cii.contracts.errors import CIIError
from cii.contracts.issuer import CatalogueEntry

from .guard import ServiceFailure, describe, service_call

ScopeMode = Literal["companies", "industry", "catalogue"]
MAX_PAGES = 50  # bounded paging: at most 50 requests per list (10,000 rows at the provisional page size of 200)
CATALOGUE_TTL_S = 300  # J §11: catalogue data is cached for 5 minutes
# After a failed catalogue load, ask again only after this many seconds: one request (and one report) per page run
# instead of one per panel. An internal UI throttle, not a product setting (UI-06).
CATALOGUE_RETRY_S = 5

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
    error: str | None = None  # user-safe Markdown when the service raised instead of answering
    retryable: bool = True  # from the raised error (CIIError.retryable); unexpected errors count as retryable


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


@dataclass(frozen=True)
class StatusCheck:
    """Outcome of asking the status extension (proposed P-UI-05).

    ``provided`` is False when no status service is configured (F §2.10 alone): there is nothing to gate on.
    ``failure`` is set when the service is configured but the check failed: availability is then *unknown*,
    which is not the same as "not reported" (UI-05).
    """

    status: SystemStatus | None
    provided: bool
    failure: ServiceFailure | None = None


STATUS_UNKNOWN = "System status could not be checked, so research chat is paused. Try again in a moment."


def status_check() -> StatusCheck:
    svc = services().status
    if svc is None:
        return StatusCheck(None, provided=False)
    try:
        return StatusCheck(svc.system_status(), provided=True)
    except Exception as exc:  # logged with a reference by describe(); the page keeps working
        return StatusCheck(None, provided=True, failure=describe(exc, what="System status"))


def system_status() -> SystemStatus | None:
    """Non-privileged status (proposed P-UI-05); None when not provided or when the check failed."""
    return status_check().status


def catalogue_date() -> date | None:
    """Calendar date of the catalogue's availability snapshot, as reported by the services (None if unknown)."""
    status = system_status()
    return status.catalogue_as_of.date() if status and status.catalogue_as_of else None


def demo_notice() -> DemoNotice | None:
    svc = services().status
    if svc is None:
        return None
    return service_call(svc.demo_notice, fallback=None, what="Demo notice", quiet=True)


def _remember(session: SessionState) -> SessionState:
    _set("session_id", session.session_id)
    _set("session_state", session)
    return session


def _announce_new_session(reason: str) -> None:
    previous: SessionState | None = st.session_state.get(_K + "session_state")
    lost = bool(previous and (previous.selected_issuer_ids or previous.filters != QueryFilters()))
    flash(
        "Your previous research session is no longer available, so a new one was started"
        + (" — your company selection and filing filters were cleared." if lost else ".")
        + (f" {reason}" if reason else ""),
        kind="warning",
    )


def research_session() -> SessionState:
    """The current research session.

    Uses the proposed history extension (P-UI-02) as the source of truth when available; otherwise the last
    ``SessionState`` returned by the F §2.10 calls (``open_session`` / ``update_selection``) is reused, so a
    service without the extension does not get a new session on every call.

    Only an actual end of the session starts a new one (UI-05): the service reports the session ``expired`` or
    ``closed``, or rejects it with a non-retryable ``CIIError``. A transient failure (an unexpected exception or
    a retryable error) keeps the last known session, selection and filters and says so.
    """
    research = services().research
    history = services().research_history
    sid: UUID | None = st.session_state.get(_K + "session_id")
    cached: SessionState | None = st.session_state.get(_K + "session_state")
    if sid is not None:
        if history is not None:
            try:
                current = history.get_session(sid)
            except Exception as exc:
                failure = describe(exc, what="research session")
                if isinstance(exc, CIIError) and not exc.retryable:  # the service says this session is gone
                    _announce_new_session(failure.markdown())
                elif cached is not None and cached.session_id == sid:
                    flash(
                        "Your research session could not be refreshed, so the last known company selection and "
                        f"filters are shown. {failure.markdown()}",
                        kind="warning",
                    )
                    return cached
            else:
                if current.status == ChatSessionStatus.ACTIVE:
                    return _remember(current)
                _announce_new_session(f"The service reports the session as {current.status.value}.")
        elif cached is not None and cached.session_id == sid:
            return cached
    try:
        return _remember(research.open_session("anon:streamlit"))
    except Exception as exc:
        failure = describe(exc, what="open research session")
        st.error(f"**The research service is unavailable.** {failure.markdown()}", icon=":material/cloud_off:")
        st.stop()
        raise  # pragma: no cover - st.stop() raises


def session_id() -> UUID:
    return research_session().session_id


# ---------------------------------------------------------------------------------------- selection
def selection_ids() -> list[UUID]:
    return list(research_session().selected_issuer_ids)


def filters() -> QueryFilters:
    return research_session().filters


def update_scope(ids: list[UUID] | None = None, flt: QueryFilters | None = None) -> str | None:
    """Persist selection and/or filters through ResearchAppService. Returns user-safe Markdown on failure."""
    current = research_session()
    try:
        updated = services().research.update_selection(
            current.session_id,
            ids if ids is not None else list(current.selected_issuer_ids),
            flt if flt is not None else current.filters,
        )
    except Exception as exc:
        return describe(exc, what="update research scope").markdown()
    _remember(updated)
    return None


StopReason = Literal["complete", "bounded", "repeated", "short"]


@dataclass(frozen=True)
class Listing[T]:
    items: list[T]
    total: int
    stop_reason: StopReason = "complete"

    @property
    def truncated(self) -> bool:
        return len(self.items) < self.total


def fetch_all[T](fetch: Callable[[int], Page[T]], key: Callable[[T], object] | None = None) -> Listing[T]:
    """Request pages 1, 2, … until every row reported by ``total`` is loaded (bounded by MAX_PAGES).

    The page size is the service's; the UI asks for the next page number until nothing is left (UI-DEF-08:
    lists used to stop after the first 200 rows while headings showed the full total). Rows are de-duplicated by
    ``key`` and loading stops when a page brings nothing new or is not the page asked for — a service that ignores
    the page number used to have its first page listed over and over (UI-06). ``stop_reason`` says why a list is
    shorter than its total: ``bounded`` (MAX_PAGES), ``repeated`` (repeated rows) or ``short`` (the service ran
    out of rows before its total).
    """
    ident = key or (lambda item: item)
    items: list[T] = []
    seen: set[object] = set()
    page_no, total, reason = 1, 0, "complete"
    while page_no <= MAX_PAGES:
        page = fetch(page_no)
        total = page.total
        if page_no > 1 and page.page != page_no:  # the service served another page than the one asked for
            reason = "repeated"
            break
        fresh = [item for item in page.items if (k := ident(item)) not in seen and not seen.add(k)]
        items.extend(fresh)
        if not page.items or len(items) >= total:
            break
        if not fresh:
            reason = "repeated"
            break
        page_no += 1
    else:
        reason = "bounded"
    if reason == "complete" and len(items) < total:
        reason = "short"
    return Listing(items, total, reason)  # type: ignore[arg-type]


def listing_note(listing: Listing, noun: str) -> str | None:
    """Why a list shows fewer rows than its total, or None when it is complete."""
    if not listing.truncated:
        return None
    n, total = len(listing.items), listing.total
    if listing.stop_reason == "bounded":
        return f"Showing the first {n:,} of {total:,} {noun}; narrow the filters to see the rest."
    if listing.stop_reason == "repeated":
        return (
            f"Showing {n:,} of {total:,} {noun}: the service repeated rows it had already sent, so loading stopped. "
            "Duplicates are not shown."
        )
    return f"Showing {n:,} of {total:,} {noun}: the service returned fewer rows than it reported."


def catalogue_snapshot() -> datetime | None:
    """The catalogue snapshot time the services report (`SystemStatus.catalogue_as_of`), or None. Asked at most
    every CATALOGUE_RETRY_S seconds, because the catalogue index is consulted by many panels in one run."""
    memo = st.session_state.get(_K + "catalogue_snapshot_memo")
    if memo is not None and time.monotonic() - memo[0] < CATALOGUE_RETRY_S:
        return memo[1]
    status = system_status()
    snapshot = status.catalogue_as_of if status else None
    _set("catalogue_snapshot_memo", (time.monotonic(), snapshot))
    return snapshot


def catalogue_index() -> dict[UUID, CatalogueEntry]:
    """All catalogue rows visible to research (core + adjacent, any tier, incl. foreign/inactive).

    Cached per session for CATALOGUE_TTL_S (J §11) instead of for the whole session (UI-DEF-09). J §11 also
    invalidates the cache when an availability batch completes; no service exposes a catalogue version or that
    signal (UI-GAP-08), so the UI uses the snapshot time it is given instead: when `SystemStatus.catalogue_as_of`
    changes, the index is reloaded before the TTL (UI-06).

    Loading is quiet: a failure is stored and reported once, at the top of the page (`shell.page_header`), instead
    of by every panel that needs the index (the research page used to request it seven times in one run and show
    seven identical errors). After a failure the service is asked again after CATALOGUE_RETRY_S; a failed refresh
    keeps the last index and marks it possibly out of date.
    """
    from cii.contracts.app_views import CatalogueSearch
    from cii.contracts.enums import PublishedTier

    cached = st.session_state.get(_K + "catalogue_index")
    failed_at = st.session_state.get(_K + "catalogue_failed_at")
    if failed_at is not None and time.monotonic() - failed_at < CATALOGUE_RETRY_S:
        return cached or {}
    loaded_at = st.session_state.get(_K + "catalogue_index_at")
    snapshot = catalogue_snapshot()
    expired = (
        loaded_at is None
        or time.monotonic() - loaded_at > CATALOGUE_TTL_S
        or (snapshot is not None and snapshot != st.session_state.get(_K + "catalogue_index_snapshot"))
    )
    if cached is not None and not expired:
        return cached
    query = CatalogueSearch(
        include_foreign_domiciled=True,
        include_inactive=True,
        tiers=[PublishedTier.A, PublishedTier.B, PublishedTier.C],
        page_size=200,
    )
    try:
        listing = fetch_all(
            lambda n: services().catalogue.search(query.model_copy(update={"page": n})),
            key=lambda e: e.issuer.issuer_id,
        )
    except Exception as exc:  # reported by page_header; the last index (if any) stays in use
        _set("catalogue_failure", describe(exc, what="The company catalogue"))
        _set("catalogue_failed_at", time.monotonic())
        if cached is None:
            _set("catalogue_unavailable", True)
            return {}
        return cached
    cached = {e.issuer.issuer_id: e for e in listing.items}
    _set("catalogue_index", cached)
    _set("catalogue_index_at", time.monotonic())
    _set("catalogue_index_loaded", datetime.now(UTC))
    _set("catalogue_index_snapshot", snapshot)
    _set("catalogue_index_complete", not listing.truncated)
    _set("catalogue_unavailable", False)
    _set("catalogue_failure", None)
    _set("catalogue_failed_at", None)
    names = _get("catalogue_known_names", dict)
    names.update({i: e.issuer.name for i, e in cached.items()})
    return cached


def catalogue_failure() -> ServiceFailure | None:
    """The last catalogue load failure, until a load succeeds."""
    catalogue_index()
    return st.session_state.get(_K + "catalogue_failure")


def catalogue_stale_since() -> datetime | None:
    """When the index shown was loaded, if refreshing it has failed since (else None)."""
    if catalogue_failure() is None or not st.session_state.get(_K + "catalogue_index"):
        return None
    return st.session_state.get(_K + "catalogue_index_loaded")


def catalogue_complete() -> bool:
    catalogue_index()
    return bool(st.session_state.get(_K + "catalogue_index_complete", True))


def known_name(issuer_id: UUID) -> str | None:
    """The last name the catalogue reported for an issuer it may no longer list."""
    return st.session_state.get(_K + "catalogue_known_names", {}).get(issuer_id)


def catalogue_unavailable() -> bool:
    """True when no catalogue index could be loaded (the last attempt failed and nothing is cached)."""
    catalogue_index()
    return bool(st.session_state.get(_K + "catalogue_unavailable"))


def unresolved_selection() -> list[UUID]:
    """Selected issuer IDs that the catalogue index cannot describe right now. They stay selected in the research
    session: an error must not make the selection look empty or silently drop it (UI-05)."""
    idx = catalogue_index()
    return [i for i in selection_ids() if i not in idx]


def registry_archive_ciks(accessions: Iterable[str]) -> dict[str, frozenset[str]]:
    """Archive CIKs that the filing registry (proposed P-UI-04) reports for each accession, for SEC link
    validation of citations (UI-04; `Citation` carries no archive CIK, UI-GAP-06).

    Results are cached per accession for CATALOGUE_TTL_S so a rerun does not query the registry again. A missing
    registry, an unknown accession or a failing call yields no entry, and the link is then withheld.
    """
    from cii.contracts.app_views import FilingSearch
    from cii.contracts.ids import ACCESSION_RE

    lineage = services().lineage
    cache: dict[str, tuple[float, frozenset[str]]] = _get("archive_cik_cache", dict)
    out: dict[str, frozenset[str]] = {}
    for acc in dict.fromkeys(accessions):
        if not ACCESSION_RE.match(acc or ""):
            continue
        hit = cache.get(acc)
        if hit is not None and time.monotonic() - hit[0] <= CATALOGUE_TTL_S:
            out[acc] = hit[1]
            continue
        if lineage is None:
            continue
        try:
            page = lineage.list_filings(FilingSearch(accession=acc, page_size=50))
        except Exception as exc:  # logged with a reference; the link is withheld, the answer still renders
            describe(exc, what="filing registry lookup")
            continue
        found = frozenset(
            r.filing.archive_cik for r in page.items if r.filing.accession_number == acc and r.filing.archive_cik
        )
        cache[acc] = (time.monotonic(), found)
        out[acc] = found
    return out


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
