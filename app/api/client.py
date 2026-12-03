"""``CiiApiClient`` — the single service layer the pages use.

* One typed method per documented operation; pages never build URLs, parse JSON or catch ``httpx`` errors.
* Public read results are cached with an explicit TTL. Every result is a ``Fetched`` that says where it came from
  (network, client cache, or a stale copy served because a refresh failed) and how old it is.
* The research run is a bounded polling loop: it honours ``poll_after_ms``, never polls faster than the server
  asks, backs off to a ceiling, and stops at the server-declared deadline.
* The identical client runs over ``HttpBackend`` (live) or ``MockBackend`` (fixtures).
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel

from api_contract.models import (
    Advisory,
    AdvisoryAcceptanceRequest,
    Capabilities,
    CatalogueFacets,
    ComparisonRequest,
    ComparisonResult,
    DashboardSummary,
    FilingDetail,
    FilingFilters,
    FilingPageData,
    FinancialSeries,
    Health,
    IssuerDetail,
    IssuerFilters,
    IssuerPageData,
    MetricCatalogue,
    ResponseMeta,
    SectionExcerpt,
    SeriesRequest,
    Session,
    SessionCreateRequest,
    SystemStatus,
)
from api_contract.models.research import (
    QueryAcceptedResponse,
    QueryState,
    QueryStateResponse,
    QueryStatus,
    ResearchRequest,
)
from api_contract.models.traces import TraceDetail, TraceOverview
from api_contract.routes import BY_ID, Operation

from ..config import UiSettings
from .backend import Backend
from .cache import TtlCache
from .errors import (
    GENERIC_MESSAGES,
    ApiConnectionError,
    ApiDeadlineError,
    ApiError,
    ApiServerError,
    ApiSessionExpiredError,
    ApiTimeoutError,
)

log = logging.getLogger("cii.ui.client")

Origin = Literal["network", "client_cache", "client_cache_stale"]
_STALE_OK = (ApiConnectionError, ApiTimeoutError, ApiServerError)


@dataclass(frozen=True)
class Fetched[T]:
    """A value plus where it came from. ``meta`` is the server's provenance; the rest is the client's view."""

    data: T
    meta: ResponseMeta
    fetched_at: datetime
    origin: Origin = "network"
    age_seconds: int = 0
    refresh_error: str | None = None

    @property
    def is_demo(self) -> bool:
        return self.meta.provenance.value == "demo_fixture"

    @property
    def is_stale(self) -> bool:
        return self.origin == "client_cache_stale"


@dataclass
class VisitorSession:
    """Per-browser-session handle: an anonymous server session and the advisory version accepted for it."""

    session_id: str | None = None
    accepted_version: str | None = None
    expires_at: datetime | None = None
    limits: object | None = None


@dataclass
class ResearchRun:
    state: QueryState
    meta: ResponseMeta
    updates: list[QueryState] = field(default_factory=list)


class CiiApiClient:
    def __init__(
        self,
        backend: Backend,
        settings: UiSettings,
        *,
        cache: TtlCache | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._backend = backend
        self.settings = settings
        self._clock = clock
        self._sleep = sleep
        self._monotonic = monotonic
        self._cache = cache or TtlCache(clock=clock)

    # ------------------------------------------------------------------------------------ plumbing
    @property
    def mode(self) -> str:
        return self._backend.mode

    def close(self) -> None:
        self._backend.close()

    def clear_cache(self) -> None:
        self._cache.clear()

    def _ttl(self, op: Operation) -> int:
        if op.operation_id in ("getSystemStatus", "getDashboard"):
            return self.settings.ttl_status_seconds
        if op.operation_id in ("getCapabilities", "getAdvisory", "listMetrics"):
            return self.settings.ttl_static_seconds
        return self.settings.ttl_catalogue_seconds

    @staticmethod
    def _key(op: Operation, path_params: Mapping[str, str] | None, query: BaseModel | None, body: BaseModel | None) -> str:
        parts = [
            op.operation_id,
            json.dumps(dict(path_params or {}), sort_keys=True),
            query.model_dump_json(exclude_none=True) if query else "",
            body.model_dump_json(exclude_none=True) if body else "",
        ]
        return "|".join(parts)

    def _fetch[T: BaseModel](
        self,
        operation_id: str,
        *,
        path_params: Mapping[str, str] | None = None,
        query: BaseModel | None = None,
        body: BaseModel | None = None,
        session_id: str | None = None,
        refresh: bool = False,
    ) -> Fetched[BaseModel]:
        op = BY_ID[operation_id]
        key = self._key(op, path_params, query, body) if op.cacheable else ""
        now = self._clock()
        entry = self._cache.get(key) if op.cacheable else None
        if entry is not None and not refresh:
            age = int((now - entry.stored_at).total_seconds())
            if age <= self._ttl(op):
                return self._wrap(entry.value, entry.stored_at, "client_cache", age)
        try:
            envelope = self._backend.execute(
                op, path_params=path_params, query=query, body=body, session_id=session_id
            )
        except _STALE_OK as exc:
            if entry is not None:
                age = int((now - entry.stored_at).total_seconds())
                if age <= self.settings.max_stale_seconds:
                    log.warning("serving stale cache op=%s age=%ss", operation_id, age)
                    return self._wrap(entry.value, entry.stored_at, "client_cache_stale", age, refresh_error=exc.message)
            raise
        if op.cacheable:
            stored = self._cache.put(key, envelope)
            return self._wrap(envelope, stored.stored_at, "network", 0)
        return self._wrap(envelope, now, "network", 0)

    @staticmethod
    def _wrap(
        envelope: BaseModel,
        fetched_at: datetime,
        origin: Origin,
        age: int,
        *,
        refresh_error: str | None = None,
    ) -> Fetched[BaseModel]:
        return Fetched(
            data=envelope.data,  # type: ignore[attr-defined]
            meta=envelope.meta,  # type: ignore[attr-defined]
            fetched_at=fetched_at,
            origin=origin,
            age_seconds=age,
            refresh_error=refresh_error,
        )

    # ------------------------------------------------------------------------------------ system
    def get_health(self) -> Fetched[Health]:
        return self._fetch("getHealth", refresh=True)  # type: ignore[return-value]

    def get_capabilities(self, *, refresh: bool = False) -> Fetched[Capabilities]:
        return self._fetch("getCapabilities", refresh=refresh)  # type: ignore[return-value]

    def get_system_status(self, *, refresh: bool = False) -> Fetched[SystemStatus]:
        return self._fetch("getSystemStatus", refresh=refresh)  # type: ignore[return-value]

    def get_dashboard(self, *, refresh: bool = False) -> Fetched[DashboardSummary]:
        return self._fetch("getDashboard", refresh=refresh)  # type: ignore[return-value]

    def get_advisory(self) -> Fetched[Advisory]:
        return self._fetch("getAdvisory")  # type: ignore[return-value]

    # ------------------------------------------------------------------------------------ catalogue
    def list_issuers(self, filters: IssuerFilters | None = None, *, refresh: bool = False) -> Fetched[IssuerPageData]:
        return self._fetch("listIssuers", query=filters or IssuerFilters(), refresh=refresh)  # type: ignore[return-value]

    def get_facets(self) -> Fetched[CatalogueFacets]:
        return self._fetch("getCatalogueFacets")  # type: ignore[return-value]

    def get_issuer(self, cik: str, *, refresh: bool = False) -> Fetched[IssuerDetail]:
        return self._fetch("getIssuer", path_params={"cik": cik}, refresh=refresh)  # type: ignore[return-value]

    def list_all_issuers(self, filters: IssuerFilters | None = None, *, max_pages: int = 20) -> list:
        """Follow ``next_cursor`` up to ``max_pages`` pages (bounded; 200 rows per page)."""
        base = (filters or IssuerFilters()).model_copy(update={"limit": 200, "cursor": None})
        items: list = []
        cursor: str | None = None
        for _ in range(max_pages):
            page = self.list_issuers(base.model_copy(update={"cursor": cursor}))
            items.extend(page.data.items)
            cursor = page.data.next_cursor
            if not cursor:
                break
        return items

    # ------------------------------------------------------------------------------------ filings
    def list_filings(self, filters: FilingFilters | None = None) -> Fetched[FilingPageData]:
        return self._fetch("listFilings", query=filters or FilingFilters())  # type: ignore[return-value]

    def get_filing(self, cik: str, accession: str) -> Fetched[FilingDetail]:
        return self._fetch("getFiling", path_params={"cik": cik, "accession": accession})  # type: ignore[return-value]

    def get_section(self, cik: str, accession: str, section_id: str) -> Fetched[SectionExcerpt]:
        return self._fetch(  # type: ignore[return-value]
            "getSectionExcerpt", path_params={"cik": cik, "accession": accession, "section_id": section_id}
        )

    # ------------------------------------------------------------------------------------ analysis
    def list_metrics(self) -> Fetched[MetricCatalogue]:
        return self._fetch("listMetrics")  # type: ignore[return-value]

    def compare(self, request: ComparisonRequest) -> Fetched[ComparisonResult]:
        return self._fetch("compareIssuers", body=request)  # type: ignore[return-value]

    def get_series(self, request: SeriesRequest) -> Fetched[FinancialSeries]:
        return self._fetch("getFinancialSeries", body=request)  # type: ignore[return-value]

    # ------------------------------------------------------------------------------------ session
    def ensure_session(self, visitor: VisitorSession) -> VisitorSession:
        """Create an anonymous session when there is none or it expired. Acceptance is *not* implied."""
        now = self._clock()
        if visitor.session_id and (visitor.expires_at is None or visitor.expires_at > now):
            return visitor
        created = self._fetch("createSession", body=SessionCreateRequest())
        session: Session = created.data  # type: ignore[assignment]
        visitor.session_id = session.session_id
        visitor.expires_at = session.expires_at
        visitor.limits = session.limits
        visitor.accepted_version = session.advisory_version if session.advisory_accepted else None
        return visitor

    def accept_advisory(self, visitor: VisitorSession, advisory_version: str) -> VisitorSession:
        self.ensure_session(visitor)
        assert visitor.session_id is not None
        # ADR-0018: the session token is a bearer credential, sent only in the X-CII-Session header.
        self._fetch(
            "acceptAdvisory",
            body=AdvisoryAcceptanceRequest(advisory_version=advisory_version, accepted=True),
            session_id=visitor.session_id,
        )
        visitor.accepted_version = advisory_version
        return visitor

    # ------------------------------------------------------------------------------------ traces
    def list_traces(self, visitor: VisitorSession) -> Fetched[TraceOverview]:
        """The trace dashboard overview: this visitor's runs and anonymous aggregates (contract 1.4.0)."""
        self.ensure_session(visitor)
        return self._fetch("listTraces", session_id=visitor.session_id)  # type: ignore[return-value]

    def get_trace(self, visitor: VisitorSession, trace_id: str) -> Fetched[TraceDetail]:
        """One of this visitor's runs as a span hierarchy with tool calls, evidence and the answer."""
        self.ensure_session(visitor)
        return self._fetch(  # type: ignore[return-value]
            "getTrace", path_params={"query_id": trace_id}, session_id=visitor.session_id
        )

    # ------------------------------------------------------------------------------------ research
    def _submit(self, visitor: VisitorSession, request: ResearchRequest) -> BaseModel:
        self.ensure_session(visitor)
        return self._backend.execute(BY_ID["submitResearchQuery"], body=request, session_id=visitor.session_id)

    def run_research(
        self,
        visitor: VisitorSession,
        request: ResearchRequest,
        *,
        on_update: Callable[[QueryState], None] | None = None,
        sleep: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> ResearchRun:
        """Submit and poll to a terminal state. Bounded: stops at the server's deadline (ApiDeadlineError).

        A session that expired mid-visit is renewed once and the acceptance already given for the same advisory
        version is re-recorded; the question is then submitted again. A failed run is *returned* (``state.status
        == failed``) so the page can show its structured error; transport problems raise ``ApiError``.
        """
        try:
            first = self._submit(visitor, request)
        except ApiSessionExpiredError:
            accepted = visitor.accepted_version
            visitor.session_id = None
            self.ensure_session(visitor)
            if accepted:
                self.accept_advisory(visitor, accepted)
            first = self._submit(visitor, request)

        sleep = sleep or self._sleep
        monotonic = monotonic or self._monotonic
        updates: list[QueryState] = []
        if isinstance(first, QueryStateResponse):  # synchronous completion
            state, meta = first.data, first.meta
            updates.append(state)
            if on_update:
                on_update(state)
            return ResearchRun(state=state, meta=meta, updates=updates)
        assert isinstance(first, QueryAcceptedResponse)
        accepted_q = first.data
        meta = first.meta
        deadline = monotonic() + accepted_q.deadline_seconds
        interval = accepted_q.poll_after_ms / 1000
        while True:
            sleep(interval)
            polled = self._backend.execute(
                BY_ID["getResearchQuery"],
                path_params={"query_id": accepted_q.query_id},
                session_id=visitor.session_id,
            )
            assert isinstance(polled, QueryStateResponse)
            state, meta = polled.data, polled.meta
            updates.append(state)
            if on_update:
                on_update(state)
            if state.status in (QueryStatus.COMPLETED, QueryStatus.FAILED):
                return ResearchRun(state=state, meta=meta, updates=updates)
            if monotonic() >= deadline:
                raise ApiDeadlineError(
                    GENERIC_MESSAGES[ApiDeadlineError],
                    details={"query_id": accepted_q.query_id},
                )
            interval = min(max(interval * 1.5, 0.25), self.settings.poll_max_interval_seconds)


def error_from_state(state: QueryState) -> ApiError:
    """Turn a failed run's structured error into an ``ApiError`` for uniform display."""
    err = state.error
    assert err is not None
    return ApiError(
        err.message,
        code=err.code,
        retryable=err.retryable,
        retry_after_seconds=err.retry_after_seconds,
        request_id=err.request_id,
    )
