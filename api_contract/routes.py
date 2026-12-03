"""The API v1 route table — the single source of truth for the client, the mock, the backend router and the OpenAPI file.

``tools/export_openapi.py`` renders this table plus the pydantic models into ``docs/api/cii-api-v1.yaml``;
``tests/unit/test_ui_openapi_contract.py`` fails if the committed YAML drifts from it, and
``tests/unit/api/test_public_v1_contract.py`` fails if the backend router serves a different route set. The HTTP client builds every
request from the same ``Operation`` objects, so the UI cannot call a route the documentation does not list.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from .models.analysis import (
    ComparisonRequest,
    ComparisonResponse,
    FinancialSeriesResponse,
    MetricCatalogueResponse,
    SeriesRequest,
)
from .models.filings import (
    FilingDetailResponse,
    FilingFilters,
    FilingPageResponse,
    SectionExcerptResponse,
)
from .models.issuers import (
    FacetsResponse,
    IssuerDetailResponse,
    IssuerFilters,
    IssuerPageResponse,
)
from .models.research import (
    CapabilitiesResponse,
    QueryAcceptedResponse,
    QueryStateResponse,
    ResearchRequest,
)
from .models.system import (
    AdvisoryAcceptanceRequest,
    AdvisoryAcceptanceResponse,
    AdvisoryResponse,
    DashboardResponse,
    HealthResponse,
    SessionCreateRequest,
    SessionResponse,
    SystemStatusResponse,
)
from .models.traces import TraceDetailResponse, TraceOverviewResponse

API_VERSION = "1.4.0"  # 1.4.0: trace dashboard (listTraces, getTrace; additive); 1.3.0: AnswerBlock.calculation_ids (a statement citing several calculations); 1.2.0: enforced selection/comparison caps (5), ServiceLimits.queries_per_hour, Capabilities.conversation_context; 1.1.0: ADR-0018 session amendment, documented 422s, Capabilities.max_selected_issuers
BASE_PATH = "/api/v1"
SESSION_HEADER = "X-CII-Session"
REQUEST_ID_HEADER = "X-Request-ID"


@dataclass(frozen=True)
class Operation:
    operation_id: str
    method: str  # GET | POST
    path: str  # relative to BASE_PATH; "{name}" are path parameters
    tag: str
    summary: str
    description: str
    response: type[BaseModel]
    response_status: int = 200
    query: type[BaseModel] | None = None
    body: type[BaseModel] | None = None
    needs_session: bool = False  # sends X-CII-Session and may be answered with 401/403/429
    idempotent: bool = True  # safe to retry on a transient failure without side effects
    cacheable: bool = False  # the client may cache it for a short, explicit time
    errors: tuple[int, ...] = (400, 404, 429, 500, 503)

    @property
    def path_params(self) -> tuple[str, ...]:
        return tuple(seg[1:-1] for seg in self.path.split("/") if seg.startswith("{"))

    def url_path(self, **params: str) -> str:
        missing = set(self.path_params) - set(params)
        if missing:
            raise KeyError(f"missing path parameters: {sorted(missing)}")
        return BASE_PATH + self.path.format(**params)


def _op(**kw) -> Operation:  # type: ignore[no-untyped-def]
    return Operation(**kw)


OPERATIONS: tuple[Operation, ...] = (
    _op(
        operation_id="getHealth",
        method="GET",
        path="/health",
        tag="System",
        summary="Liveness check",
        description="Cheap check that the API process is up. Used by the UI to distinguish 'backend unreachable' "
        "from 'backend degraded'. Performs no provider calls.",
        response=HealthResponse,
        errors=(500, 503),
    ),
    _op(
        operation_id="getCapabilities",
        method="GET",
        path="/capabilities",
        tag="System",
        summary="Service capabilities and limits",
        description="Research modes, filing forms, suggested questions, the research-context cap (12) and service "
        "limits. The UI renders its controls from this document instead of hard-coding them.",
        response=CapabilitiesResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="getSystemStatus",
        method="GET",
        path="/system/status",
        tag="System",
        summary="Public system and data status",
        description="Component health, refresh times, ingestion jobs, failures and embedding/index/retrieval "
        "readiness. Contains no credentials, hosts or configuration.",
        response=SystemStatusResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="getDashboard",
        method="GET",
        path="/dashboard",
        tag="Dashboard",
        summary="Research dashboard summary",
        description="Catalogue counts, filing coverage, latest filings, ingestion and aggregate research "
        "activity. Every count is a Measure that may be 'unavailable'; unavailable is never reported as zero.",
        response=DashboardResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="getAdvisory",
        method="GET",
        path="/advisory",
        tag="Session",
        summary="Visitor advisory and data-handling notice",
        description="The notice shown before the first research submission. Owned by the backend because only "
        "the backend knows what is logged, retained and shared with inference providers (ADR-0017 D-01).",
        response=AdvisoryResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="createSession",
        method="POST",
        path="/sessions",
        tag="Session",
        summary="Start an anonymous session",
        description="Creates an opaque anonymous session. No login, no personal data. The returned opaque bearer "
        "token is sent only as X-CII-Session on research requests and is used for rate limiting and isolation.",
        response=SessionResponse,
        response_status=201,
        body=SessionCreateRequest,
        idempotent=False,
        errors=(400, 422, 429, 500, 503),
    ),
    _op(
        operation_id="acceptAdvisory",
        method="POST",
        path="/sessions/current/advisory-acceptance",
        tag="Session",
        summary="Record explicit acceptance of the advisory",
        description="Records acceptance for the session identified by the X-CII-Session bearer header. The bearer "
        "token is never placed in a URL, query string or path (ADR-0018). Research submissions without recorded "
        "acceptance are refused with ADVISORY_REQUIRED.",
        response=AdvisoryAcceptanceResponse,
        body=AdvisoryAcceptanceRequest,
        needs_session=True,
        errors=(400, 410, 422, 429, 500, 503),
    ),
    _op(
        operation_id="listIssuers",
        method="GET",
        path="/issuers",
        tag="Catalogue",
        summary="Search the issuer catalogue",
        description="Filtered, cursor-paged issuer list. Ordering is by name; the D-04 research-context ordering "
        "is applied by the research endpoint and reported back in the answer's context.",
        response=IssuerPageResponse,
        query=IssuerFilters,
        cacheable=True,
        errors=(400, 422, 500, 503),
    ),
    _op(
        operation_id="getCatalogueFacets",
        method="GET",
        path="/issuers/facets",
        tag="Catalogue",
        summary="Facet values and counts for the catalogue filters",
        description="Business categories, SIC codes, classifications and tiers actually present, with counts.",
        response=FacetsResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="getIssuer",
        method="GET",
        path="/issuers/{cik}",
        tag="Catalogue",
        summary="Issuer detail",
        description="Identity, eligibility rationale, form availability, Company Facts coverage, data quality "
        "and source references for one issuer (CIK is canonical; tickers are dated aliases).",
        response=IssuerDetailResponse,
        cacheable=True,
        errors=(400, 404, 422, 500, 503),
    ),
    _op(
        operation_id="listFilings",
        method="GET",
        path="/filings",
        tag="Filings",
        summary="List filings",
        description="Filings across issuers, filterable by issuer, form, filing date and processing state.",
        response=FilingPageResponse,
        query=FilingFilters,
        cacheable=True,
        errors=(400, 422, 500, 503),
    ),
    _op(
        operation_id="getFiling",
        method="GET",
        path="/filings/{cik}/{accession}",
        tag="Filings",
        summary="Filing lineage",
        description="Original artifacts with SHA-256, processing stages, parsed sections and index state for one "
        "filing (accession number + CIK identify a filing record).",
        response=FilingDetailResponse,
        cacheable=True,
        errors=(400, 404, 422, 500, 503),
    ),
    _op(
        operation_id="getSectionExcerpt",
        method="GET",
        path="/filings/{cik}/{accession}/sections/{section_id}",
        tag="Filings",
        summary="Bounded text of one parsed section",
        description="Plain-text excerpt of a parsed section for source preview. Never HTML; bounded in size.",
        response=SectionExcerptResponse,
        errors=(400, 404, 422, 500, 503),
    ),
    _op(
        operation_id="listMetrics",
        method="GET",
        path="/metrics",
        tag="Analysis",
        summary="Metric catalogue",
        description="Definitions and formulas of every deterministic metric the finance engine can compute.",
        response=MetricCatalogueResponse,
        cacheable=True,
        errors=(500, 503),
    ),
    _op(
        operation_id="compareIssuers",
        method="POST",
        path="/analysis/comparison",
        tag="Analysis",
        summary="Compare issuers on deterministic metrics",
        description="Side-by-side metrics for 2-12 issuers with per-cell sources and explicit period, unit and "
        "currency consistency. Read-only; POST only because of the request body size.",
        response=ComparisonResponse,
        body=ComparisonRequest,
        cacheable=True,
        errors=(400, 404, 422, 500, 503),
    ),
    _op(
        operation_id="getFinancialSeries",
        method="POST",
        path="/analysis/series",
        tag="Analysis",
        summary="Historical metric series for one issuer",
        description="Multi-period series (growth, margins, leverage, liquidity, cash flow, capital intensity). "
        "Read-only; POST only because of the request body size.",
        response=FinancialSeriesResponse,
        body=SeriesRequest,
        cacheable=True,
        errors=(400, 404, 422, 500, 503),
    ),
    _op(
        operation_id="submitResearchQuery",
        method="POST",
        path="/research/queries",
        tag="Research",
        summary="Submit a research question",
        description="Starts a research run. Requires an anonymous session that accepted the current advisory. "
        "Returns 202 with a query id; poll getResearchQuery within deadline_seconds. A backend that finishes "
        "synchronously may answer 200 with a completed QueryState instead (clients must handle both).",
        response=QueryAcceptedResponse,
        response_status=202,
        body=ResearchRequest,
        needs_session=True,
        idempotent=False,
        errors=(400, 403, 410, 413, 422, 429, 500, 503),
    ),
    _op(
        operation_id="getResearchQuery",
        method="GET",
        path="/research/queries/{query_id}",
        tag="Research",
        summary="Poll a research run",
        description="Progress steps and, when finished, the structured answer or an error. Poll no faster than "
        "poll_after_ms and stop at deadline_seconds.",
        response=QueryStateResponse,
        needs_session=True,
        errors=(400, 403, 404, 410, 422, 429, 500, 503),
    ),
    _op(
        operation_id="listTraces",
        method="GET",
        path="/traces",
        tag="Observability",
        summary="Trace dashboard overview",
        description="The calling session's research runs (traces), newest first, with their questions, plus "
        "anonymous aggregates over the most recent runs of all visitors: status, intent and plan-source counts, "
        "latency percentiles, per-node and per-tool timings and failures, token totals. No question, answer, "
        "company, run id or session of another visitor is returned.",
        response=TraceOverviewResponse,
        needs_session=True,
        errors=(400, 403, 410, 429, 500, 503),
    ),
    _op(
        operation_id="getTrace",
        method="GET",
        path="/traces/{query_id}",
        tag="Observability",
        summary="One research run's trace",
        description="The span hierarchy of one research run of the calling session: each executed graph node "
        "(ingress, policy_gate, planner, executor, synthesizer, critic, finalize) with its start, duration, "
        "status, language-model calls, tool calls and errors; the plan, token usage, evidence with its SEC "
        "provenance and citation validation, the critic's verdict, warnings and the final answer. A run of "
        "another session answers 404.",
        response=TraceDetailResponse,
        needs_session=True,
        errors=(400, 403, 404, 410, 429, 500, 503),
    ),
)

BY_ID: dict[str, Operation] = {op.operation_id: op for op in OPERATIONS}
