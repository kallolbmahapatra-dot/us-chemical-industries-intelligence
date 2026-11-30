"""FastAPI application of the CII HTTP API v1.

``create_app(container)`` builds the application around an already-composed
``ServiceContainer``; it reads no environment variables and creates no provider client itself.
``cii.api.main`` composes the container from ``Settings`` for ``uvicorn``.

Middleware order (outermost first): request id → security headers → CORS (exact origins only) →
per-client rate limit → request timeout → body size limit → routes. Health probes are exempt from
the rate limit. Every error leaves through the single envelope of ``cii.api.errors``.

Two route sets (ADR-0018):

* ``/api/v1`` — the canonical public API v1 of ``docs/api/cii-api-v1.yaml``, served by
  ``cii.api.public_v1`` with the contract's own wire models. This is what the UI calls.
* ``/api/internal/v1`` — the backend's original routes (one-step session, SSE progress, jobs),
  kept as an internal implementation surface during the transition. They pass the same
  middleware and session controls; ``ServiceContainer.internal_routes_enabled`` (off in production
  by default) decides whether they are mounted at all.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyHeader
from fastapi.sse import format_sse_event
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response, StreamingResponse

from cii import __version__
from cii.api import API_PREFIX, API_VERSION
from cii.api.errors import (
    ApiErrorCode,
    api_error_response,
    cii_error_response,
    error_responses,
)
from cii.api.public_v1.router import (
    HEALTH_PATH,
    is_public_path,
    public_session_error,
    register_public_routes,
)
from cii.api.schemas import (
    AdvisoryDocument,
    CompareRequest,
    FinancialAnalysisRequest,
    FinancialAnalysisResponse,
    FinancialSummary,
    LiveStatus,
    OpenedSession,
    OpenSessionRequest,
    Readiness,
    ResearchAccepted,
    ResearchRequestBody,
    ResearchRun,
    SelectionRequest,
)
from cii.api.security import (
    BodySizeLimitMiddleware,
    ClientKeyer,
    ClientRateLimitMiddleware,
    RequestContextMiddleware,
    RequestTimeoutMiddleware,
    SecurityHeadersMiddleware,
    request_id_of,
)
from cii.app_services.catalogue import issuer_id_of_cik
from cii.app_services.container import ServiceContainer
from cii.app_services.research import ResearchUnavailable
from cii.app_services.sessions import SessionAccessError, SessionRecord
from cii.contracts.app_views import (
    CatalogueSearch,
    FilingLineageView,
    IssuerProfile,
    MetricSummary,
    Page,
    QueryRunSummary,
    SessionState,
    SystemStatus,
)
from cii.contracts.availability import AvailabilityResult
from cii.contracts.calc import ComparisonResult
from cii.contracts.enums import (
    BusinessCategory,
    FormFamily,
    IndustryClassification,
    PublishedTier,
)
from cii.contracts.errors import CIIError
from cii.contracts.facts import PeriodSpec
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.jobs import JobRef, JobStatusView
from cii.platform.ratelimit import FixedWindowLimiter

_log = logging.getLogger(__name__)
# CIIError detail keys whose (already redacted) slug values may be written to the server log.
_LOGGED_DETAIL_KEYS = frozenset(
    {"component", "failure", "sqlstate", "provider", "operation", "reason", "status", "kind"}
)

SESSION_HEADER = "X-CII-Session"
HEALTH_PATHS = frozenset({"/health/live", "/health/ready", HEALTH_PATH})
_EVENTS_SUFFIX = "/events"
_session_header = APIKeyHeader(name=SESSION_HEADER, auto_error=False, scheme_name="VisitorSession")

CikPath = Annotated[str, Path(pattern=r"^[0-9]{1,10}$", description="SEC CIK (1-10 digits).")]


def _container(request: Request) -> ServiceContainer:
    container: ServiceContainer = request.app.state.container
    return container


Container = Annotated[ServiceContainer, Depends(_container)]


def _session(
    request: Request, token: Annotated[str | None, Depends(_session_header)]
) -> SessionRecord:
    # A session opened through the public API's two-step flow may not have accepted the advisory
    # yet; the internal routes never serve such a session.
    return _container(request).sessions.resolve_accepted(token)


Session = Annotated[SessionRecord, Depends(_session)]


def _catalogue_search(
    text: Annotated[str | None, Query(max_length=100)] = None,
    classification: Annotated[list[IndustryClassification] | None, Query()] = None,
    business_category: Annotated[list[BusinessCategory] | None, Query()] = None,
    include_foreign_domiciled: bool = False,
    tier: Annotated[list[PublishedTier] | None, Query()] = None,
    include_inactive: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> CatalogueSearch:
    values: dict[str, Any] = {
        "text": text,
        "include_foreign_domiciled": include_foreign_domiciled,
        "include_inactive": include_inactive,
        "page": page,
        "page_size": page_size,
    }
    if classification:
        values["classifications"] = classification
    if business_category:
        values["business_categories"] = business_category
    if tier:
        values["tiers"] = tier
    return CatalogueSearch.model_validate(values)


def _period(
    period: Annotated[
        str,
        Query(pattern="^(latest_fy|fiscal_year|latest_quarter|fiscal_quarter|latest_instant)$"),
    ] = "latest_fy",
    fiscal_year: Annotated[int | None, Query(ge=1990, le=2100)] = None,
    fiscal_quarter: Annotated[int | None, Query(ge=1, le=3)] = None,
) -> PeriodSpec:
    return PeriodSpec.model_validate(
        {"kind": period, "fiscal_year": fiscal_year, "fiscal_quarter": fiscal_quarter}
    )


def _issuer_ids(ciks: list[str] | None) -> list[UUID] | None:
    return None if ciks is None else [issuer_id_of_cik(cik)[1] for cik in ciks]


def _register_handlers(app: FastAPI) -> None:
    @app.exception_handler(CIIError)
    async def _cii_error(request: Request, exc: CIIError) -> Response:
        response = cii_error_response(exc, request_id=request_id_of(request.scope))
        if response.status_code >= 500:
            # The visitor sees only the user message; the operator needs the classified cause
            # (component, failure slug, SQLSTATE) to diagnose it. Allowlisted slugs only.
            _log.error(
                "API error request_id=%s code=%s status=%s %s",
                request_id_of(request.scope),
                exc.code.value,
                response.status_code,
                " ".join(
                    f"{key}={value}"
                    for key, value in sorted(exc.details.items())
                    if key in _LOGGED_DETAIL_KEYS and isinstance(value, (str, int, bool))
                ),
            )
        return response

    @app.exception_handler(SessionAccessError)
    async def _session_error(request: Request, exc: SessionAccessError) -> Response:
        if is_public_path(request.url.path):
            return public_session_error(request, exc)
        code = (
            ApiErrorCode.advisory_not_accepted
            if exc.reason == "advisory_not_accepted"
            else ApiErrorCode.session_invalid
        )
        return api_error_response(code, request_id=request_id_of(request.scope))

    @app.exception_handler(ResearchUnavailable)
    async def _research_unavailable(request: Request, exc: ResearchUnavailable) -> Response:
        # The reason names configuration gaps; it is shown on /status, not echoed here.
        return api_error_response(
            ApiErrorCode.service_unavailable,
            request_id=request_id_of(request.scope),
            retryable=False,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> Response:
        # Only the location of the first problem is returned; input values are never echoed.
        errors = exc.errors()
        location = ".".join(str(part) for part in errors[0]["loc"]) if errors else ""
        public = is_public_path(request.url.path)
        return api_error_response(
            ApiErrorCode.validation_error if public else ApiErrorCode.request_invalid,
            request_id=request_id_of(request.scope),
            details={"field": location[:120]} if location else None,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> Response:
        code = {
            404: ApiErrorCode.not_found,
            405: ApiErrorCode.method_not_allowed,
            413: ApiErrorCode.payload_too_large,
            415: ApiErrorCode.unsupported_media_type,
        }.get(exc.status_code, ApiErrorCode.request_invalid)
        return api_error_response(code, request_id=request_id_of(request.scope))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> Response:
        _log.error(
            "unhandled API error request_id=%s exception_type=%s",
            request_id_of(request.scope),
            type(exc).__name__,
        )
        return api_error_response(
            ApiErrorCode.internal_error, request_id=request_id_of(request.scope)
        )


def _register_health(app: FastAPI) -> None:
    """Process probes for orchestrators; always mounted, exempt from the rate limit."""

    @app.get("/health/live", response_model=LiveStatus, tags=["health"])
    def live() -> LiveStatus:
        """Liveness: the process answers. Checks nothing else."""
        return LiveStatus()

    @app.get(
        "/health/ready", response_model=Readiness, tags=["health"], responses=error_responses(503)
    )
    def ready(container: Container) -> Response:
        """Readiness: the database (if configured) answers. Never spends provider quota."""
        ok, status = container.status.ready()
        body = Readiness(
            ready=ok, components=[c.model_dump(mode="json") for c in status.components]
        )
        return JSONResponse(body.model_dump(mode="json"), status_code=200 if ok else 503)


def _register_routes(app: FastAPI) -> None:
    common = error_responses(422, 429, 500, 503)
    api = API_PREFIX

    @app.get(f"{api}/advisory", response_model=AdvisoryDocument, tags=["session"])
    def advisory(container: Container) -> AdvisoryDocument:
        """The visitor advisory and data-handling notice that must be accepted."""
        return AdvisoryDocument.model_validate(container.advisory.public_view())

    @app.post(
        f"{api}/sessions",
        response_model=OpenedSession,
        status_code=201,
        tags=["session"],
        responses={**common, **error_responses(403)},
    )
    def open_session(body: OpenSessionRequest, container: Container) -> OpenedSession:
        """Open an anonymous session by accepting the current advisory (no account needed)."""
        opened = container.sessions.open(
            accepted=body.accept_data_handling, advisory_version=body.advisory_version
        )
        return OpenedSession(
            session_token=opened.token,
            expires_at=opened.record.expires_at,
            session=opened.record.state(),
        )

    @app.get(
        f"{api}/sessions/current",
        response_model=SessionState,
        tags=["session"],
        responses=error_responses(401),
    )
    def current_session(session: Session) -> SessionState:
        return session.state()

    @app.put(
        f"{api}/sessions/current/selection",
        response_model=SessionState,
        tags=["session"],
        responses={**common, **error_responses(401)},
    )
    def update_selection(
        body: SelectionRequest, session: Session, container: Container
    ) -> SessionState:
        """Select up to five companies and default filters for research questions."""
        issuer_ids = _issuer_ids(body.issuer_ciks) or []
        return container.research.update_selection(session, issuer_ids, body.filters)

    @app.delete(
        f"{api}/sessions/current", status_code=204, tags=["session"], responses=error_responses(401)
    )
    def close_session(session: Session, container: Container) -> Response:
        container.sessions.close(session)
        return Response(status_code=204)

    @app.get(f"{api}/status", response_model=SystemStatus, tags=["status"])
    def status(container: Container) -> SystemStatus:
        return container.status.system_status()

    @app.get(f"{api}/metrics", response_model=list[MetricSummary], tags=["financials"])
    def metrics(container: Container) -> list[MetricSummary]:
        """The deterministic metric catalogue (definitions and non-equivalences)."""
        return container.finance.list_metrics()

    @app.get(
        f"{api}/issuers", response_model=Page[CatalogueEntry], tags=["issuers"], responses=common
    )
    def list_issuers(
        container: Container, search: Annotated[CatalogueSearch, Depends(_catalogue_search)]
    ) -> Page[CatalogueEntry]:
        """Search the dynamically discovered issuer catalogue (CIK is the identity)."""
        return container.catalogue.search(search)

    @app.get(
        f"{api}/issuers/{{cik}}", response_model=IssuerProfile, tags=["issuers"], responses=common
    )
    def get_issuer(cik: CikPath, container: Container) -> IssuerProfile:
        return container.catalogue.profile(cik)

    @app.get(
        f"{api}/issuers/{{cik}}/availability",
        response_model=AvailabilityResult,
        tags=["issuers"],
        responses={**common, **error_responses(404)},
    )
    def get_availability(cik: CikPath, container: Container, request: Request) -> Any:
        """The latest availability run (365-date filing window, tier and reasons)."""
        result = container.catalogue.availability(cik)
        if result is None:
            return api_error_response(
                ApiErrorCode.not_found, request_id=request_id_of(request.scope)
            )
        return result

    @app.get(
        f"{api}/issuers/{{cik}}/filings",
        response_model=Page[FilingLineageView],
        tags=["issuers"],
        responses=common,
    )
    def get_filings(
        cik: CikPath,
        container: Container,
        form_family: Annotated[list[FormFamily] | None, Query()] = None,
        fiscal_year: Annotated[list[int] | None, Query()] = None,
        page: Annotated[int, Query(ge=1)] = 1,
        page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[FilingLineageView]:
        """Registered filings with SEC source URLs, artifacts (hash prefixes) and stage status."""
        return container.catalogue.filings(
            cik,
            form_families=form_family,
            fiscal_years=fiscal_year or (),
            page=page,
            page_size=page_size,
        )

    @app.get(
        f"{api}/issuers/{{cik}}/financials",
        response_model=FinancialSummary,
        tags=["financials"],
        responses=common,
    )
    def get_financials(
        cik: CikPath, container: Container, period: Annotated[PeriodSpec, Depends(_period)]
    ) -> FinancialSummary:
        """Reported XBRL values and deterministic metrics for one period, with provenance."""
        issuer, results = container.finance.financial_summary(cik, period)
        return FinancialSummary(issuer=issuer, period=period, metrics=results)

    @app.post(
        f"{api}/issuers/{{cik}}/refresh",
        response_model=JobRef,
        status_code=202,
        tags=["jobs"],
        responses={**common, **error_responses(401)},
    )
    def refresh_issuer(cik: CikPath, session: Session, container: Container) -> JobRef:
        """Queue an availability refresh for the worker (deduplicated per 15 minutes)."""
        return container.catalogue.request_refresh(cik, requested_by=session.requester)

    @app.post(
        f"{api}/financial-analysis",
        response_model=FinancialAnalysisResponse,
        tags=["financials"],
        responses={**common, **error_responses(401)},
    )
    def financial_analysis(
        body: FinancialAnalysisRequest, session: Session, container: Container
    ) -> FinancialAnalysisResponse:
        """Deterministic metric calculations with full traces (no model involved)."""
        extra = {"selection_policy": body.selection_policy} if body.selection_policy else {}
        results = container.finance.calculate(body.cik, body.metric_ids, body.period, **extra)
        return FinancialAnalysisResponse(cik=body.cik, results=results)

    @app.post(
        f"{api}/compare",
        response_model=ComparisonResult,
        tags=["financials"],
        responses={**common, **error_responses(401)},
    )
    def compare(body: CompareRequest, session: Session, container: Container) -> ComparisonResult:
        """Compare 2-5 issuers on 1-6 metrics with alignment and non-comparability notes."""
        return container.finance.compare(
            body.issuer_ciks, body.metric_ids, body.period, body.alignment
        )

    @app.post(
        f"{api}/research",
        response_model=ResearchAccepted,
        status_code=202,
        tags=["research"],
        responses={**common, **error_responses(401)},
    )
    def start_research(
        body: ResearchRequestBody, session: Session, container: Container
    ) -> ResearchAccepted:
        """Start a cited research answer; poll the status URL or stream the events URL."""
        run_id = container.research.ask(
            session, body.question, issuer_ids=_issuer_ids(body.issuer_ciks), filters=body.filters
        )
        base = f"{api}/research/{run_id}"
        return ResearchAccepted(
            query_run_id=run_id, status_url=base, events_url=base + _EVENTS_SUFFIX
        )

    @app.get(
        f"{api}/research",
        response_model=list[QueryRunSummary],
        tags=["research"],
        responses=error_responses(401),
    )
    def research_history(
        session: Session, container: Container, limit: Annotated[int, Query(ge=1, le=100)] = 50
    ) -> list[QueryRunSummary]:
        return container.research.history(session, limit=limit)

    @app.get(
        f"{api}/research/{{query_run_id}}",
        response_model=ResearchRun,
        tags=["research"],
        responses={**common, **error_responses(401, 404)},
    )
    def research_status(
        query_run_id: UUID, session: Session, container: Container, request: Request
    ) -> Any:
        view = container.research.view(session, query_run_id)
        if view is None:
            return api_error_response(
                ApiErrorCode.not_found, request_id=request_id_of(request.scope)
            )
        return ResearchRun(
            query_run_id=view.query_run_id,
            state=view.state,
            progress=list(view.progress),
            answer=view.answer,
        )

    @app.get(
        f"{api}/research/{{query_run_id}}/events",
        tags=["research"],
        response_model=None,
        responses={200: {"content": {"text/event-stream": {}}}, **error_responses(401, 404)},
    )
    def research_events(
        query_run_id: UUID, session: Session, container: Container, request: Request
    ) -> Response:
        """Server-sent events: ``progress`` events, then one ``answer`` event, then the end."""
        first = container.research.view(session, query_run_id)
        if first is None:
            return api_error_response(
                ApiErrorCode.not_found, request_id=request_id_of(request.scope)
            )
        deadline_s = container.limits.event_stream_max_s

        def stream() -> Iterator[bytes]:
            import time

            started = time.monotonic()
            sent = 0
            while True:
                remaining = deadline_s - (time.monotonic() - started)
                if remaining <= 0:
                    yield format_sse_event(event="timeout", data_str='{"state": "running"}')
                    return
                view = container.research.wait(
                    session, query_run_id, seen=sent, timeout_s=min(15.0, remaining)
                )
                if view is None:
                    return
                for event in view.progress[sent:]:
                    yield format_sse_event(event="progress", data_str=event.model_dump_json())
                if len(view.progress) == sent and view.answer is None:
                    yield format_sse_event(comment="keep-alive")
                sent = len(view.progress)
                if view.answer is not None:
                    yield format_sse_event(event="answer", data_str=view.answer.model_dump_json())
                    return

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get(
        f"{api}/jobs",
        response_model=list[JobStatusView],
        tags=["jobs"],
        responses=error_responses(401),
    )
    def list_jobs(
        session: Session,
        container: Container,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> list[JobStatusView]:
        """Background jobs requested by this session."""
        return container.catalogue.jobs_of(session.requester, limit=limit, offset=offset)

    @app.get(
        f"{api}/jobs/{{job_id}}",
        response_model=JobStatusView,
        tags=["jobs"],
        responses=error_responses(401, 404),
    )
    def get_job(job_id: UUID, session: Session, container: Container, request: Request) -> Any:
        view = container.catalogue.job_of(session.requester, job_id)
        if view is None:
            return api_error_response(
                ApiErrorCode.not_found, request_id=request_id_of(request.scope)
            )
        return view


def _base_app(
    *, expose_docs: bool, lifespan: Any = None, internal_routes: bool = True
) -> FastAPI:
    app = FastAPI(
        title="Chemical Industries Intelligence API",
        version=f"{API_VERSION} ({__version__})",
        description=(
            "Research and financial analysis of US chemical-industry issuers from public SEC "
            "filings. Factual analysis only; not investment, legal or compliance advice. "
            "This document describes the internal routes under /api/internal/v1. The public "
            "contract the UI uses is docs/api/cii-api-v1.yaml, served under /api/v1 "
            "(ADR-0018). Session-protected internal routes need the X-CII-Session header "
            "obtained from POST /api/internal/v1/sessions after accepting the visitor advisory."
        ),
        openapi_url="/api/openapi.json" if expose_docs else None,
        docs_url="/api/docs" if expose_docs else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    _register_handlers(app)
    _register_health(app)
    if internal_routes:
        _register_routes(app)
    return app


def create_app(container: ServiceContainer) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        for hook in container.on_shutdown:
            hook()

    app = _base_app(
        expose_docs=container.expose_docs,
        lifespan=lifespan,
        internal_routes=container.internal_routes_enabled,
    )
    app.state.container = container
    register_public_routes(app, container)

    limits = container.limits
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=limits.max_request_bytes)
    app.add_middleware(
        RequestTimeoutMiddleware,
        timeout_s=limits.request_timeout_s,
        is_streaming_path=lambda path: path.endswith(_EVENTS_SUFFIX),
    )
    app.add_middleware(
        ClientRateLimitMiddleware,
        limiter=FixedWindowLimiter(limits.requests_per_minute, 60.0),
        keyer=ClientKeyer(limits.limiter_secret, trusted_proxy_hops=limits.trusted_proxy_hops),
        exempt_paths=HEALTH_PATHS,
    )
    if limits.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(limits.cors_origins),
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", SESSION_HEADER],
            expose_headers=[
                "X-Request-ID",
                "Retry-After",
                "RateLimit-Limit",
                "RateLimit-Remaining",
            ],
            allow_credentials=False,
            max_age=600,
        )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)
    return app


def openapi_document() -> dict[str, Any]:
    """The OpenAPI document of the routes; builds no service and contacts nothing."""
    return _base_app(expose_docs=True).openapi()


__all__ = ["SESSION_HEADER", "create_app", "openapi_document"]
