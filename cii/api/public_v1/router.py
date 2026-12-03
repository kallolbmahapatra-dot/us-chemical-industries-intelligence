"""The canonical public API v1 (``docs/api/cii-api-v1.yaml``; ADR-0018) over ``cii.app_services``.

Every route of ``api_contract.routes.OPERATIONS`` is served here under ``/api/v1``, with the success
envelope ``{"meta": ..., "data": ...}``, the canonical error codes and the contract's own wire
models (``api_contract.models``), so the server serializes exactly the schemas the UI validates.
The routes are transport adapters: they parse and validate the request, call the facades, and map
the result with ``cii.api.public_v1.mapping``. Domain rules stay in the domain modules.

Security rules applied here (in addition to the app-wide middleware of ``cii.api.security``):

* The anonymous session token is a bearer credential read only from ``X-CII-Session``; it never
  appears in a path, query string or log line (ADR-0018). Research needs a session that accepted
  the advisory version in force (403 ``ADVISORY_REQUIRED``); a missing, unknown or expired session
  is 410 ``SESSION_EXPIRED``.
* Validation errors are 422 ``VALIDATION_ERROR`` and name only the field, never its value.
* Excluded issuers (classification ``excluded``) are invisible: listed nowhere, 404 by CIK.
* Research runs are isolated by session: another visitor's query id is 404.
"""

from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import FastAPI, Request
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from api_contract.models import analysis as wa
from api_contract.models import common as wc
from api_contract.models import filings as wf
from api_contract.models import issuers as wi
from api_contract.models import research as wr
from api_contract.models import system as ws
from api_contract.models import traces as wt
from api_contract.openapi import build_document
from api_contract.routes import API_VERSION, BASE_PATH, BY_ID, SESSION_HEADER
from cii.api.errors import ApiErrorCode, api_error_response
from cii.api.public_v1 import mapping as m
from cii.api.public_v1 import traces as tm
from cii.api.security import request_id_of
from cii.app_services.container import ServiceContainer
from cii.app_services.public_views import PublicReadService
from cii.app_services.sessions import SessionAccessError, SessionRecord
from cii.contracts.agent import (
    INDUSTRY_SCOPE_MAX_ISSUERS,
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    QueryFilters,
)
from cii.contracts.app_views import ComponentStatus, ServiceMode, SystemStatus
from cii.contracts.base import JsonScalar
from cii.contracts.calc import CalculationResult, ComparisonResult
from cii.contracts.calc_labels import result_label
from cii.contracts.enums import (
    ErrorCode,
    FormFamily,
    IndustryClassification,
    RunStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.facts import PeriodSpec
from cii.contracts.filing import Filing
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import CatalogueEntry
from cii.platform.request_cache import request_cache

_log = logging.getLogger(__name__)

PUBLIC_PREFIX = BASE_PATH  # "/api/v1"
HEALTH_PATH = f"{BASE_PATH}/health"
RESEARCH_MODE_ID = "filing_research"
COMPARE_METRIC_BATCH = 6  # cii.contracts.calc.ComparisonRequest: at most 6 metrics per comparison
_CIK = re.compile(r"^[0-9]{10}$")
_ACCESSION = re.compile(r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$")
_CURSOR = re.compile(r"^o([0-9]{1,7})$")
_FILING_BATCH = 500  # filings per store round trip when a processing filter is applied
_FORM_FAMILY = {
    "10-K": FormFamily.form_10k,
    "10-K/A": FormFamily.form_10k,
    "10-Q": FormFamily.form_10q,
    "10-Q/A": FormFamily.form_10q,
    "8-K": FormFamily.form_8k,
    "8-K/A": FormFamily.form_8k,
}
_COUNT_FIELD = {
    "10-K": "tenk_count",
    "10-K/A": "tenk_amendment_count",
    "10-Q": "tenq_count",
    "10-Q/A": "tenq_amendment_count",
    "8-K": "eightk_selected_count",
}
_FORM_LABELS = {
    "10-K": "10-K annual report",
    "10-K/A": "10-K/A amended annual report",
    "10-Q": "10-Q quarterly report",
    "10-Q/A": "10-Q/A amended quarterly report",
    "8-K": "8-K current report (selected items)",
    "8-K/A": "8-K/A amended current report",
}
SUGGESTED_QUESTIONS: tuple[tuple[str, str, str, bool], ...] = (
    ("risk_environment", "What environmental liabilities and remediation obligations do the selected companies disclose?", "Risk", True),
    ("risk_feedstock", "How do the selected companies describe feedstock and raw-material cost exposure?", "Risk", True),
    ("regulatory", "Which chemical regulations (for example TSCA or REACH) do the selected companies say affect them?", "Regulatory", True),
    ("margins", "How did gross and operating margins change in the latest fiscal year, and what reasons do the filings give?", "Financials", True),
    ("litigation", "What material litigation or legal proceedings are disclosed in the latest annual report?", "Legal", True),
    ("industry_capex", "Which research-ready chemical issuers describe the largest capital projects in their latest filings?", "Industry", False),
)

class PublicApiError(Exception):
    """An HTTP-boundary condition of the public API with an allowlisted detail."""

    def __init__(self, code: ApiErrorCode, *, field: str | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.field = field


def _now() -> datetime:
    return datetime.now(UTC)


def _meta(
    request: Request, *, as_of: datetime | None = None, notice: str | None = None
) -> wc.ResponseMeta:
    request_id = request_id_of(request.scope) or "unidentified"
    return wc.ResponseMeta(
        api_version=API_VERSION,
        request_id=request_id,
        provenance=wc.Provenance.LIVE,
        generated_at=_now(),
        as_of=as_of,
        notice=notice,
    )


def _respond(envelope: BaseModel, status_code: int = 200) -> Response:
    # Serialization mode: every declared field is present (null where absent), as the contract says.
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status_code)


def _first_error_field(exc: ValidationError) -> str | None:
    errors = exc.errors()
    if not errors:
        return None
    location = ".".join(str(part) for part in errors[0]["loc"])
    return location[:120] or None


def _parse_query[T: BaseModel](model: type[T], request: Request) -> T:
    fields = model.model_fields
    values: dict[str, Any] = {}
    for key, value in request.query_params.multi_items():
        if key not in fields:
            raise PublicApiError(ApiErrorCode.validation_error, field=key[:60])
        annotation = str(fields[key].annotation).lower()
        if "list" in annotation:
            values.setdefault(key, []).append(value)
        else:
            values[key] = value
    try:
        return model.model_validate(values)
    except ValidationError as exc:
        raise PublicApiError(ApiErrorCode.validation_error, field=_first_error_field(exc)) from None


async def _parse_body[T: BaseModel](model: type[T], request: Request) -> T:
    content_type = request.headers.get("content-type", "")
    if content_type.split(";")[0].strip().lower() != "application/json":
        raise PublicApiError(ApiErrorCode.unsupported_media_type)
    raw = await request.body()
    try:
        return model.model_validate_json(raw or b"{}")
    except ValidationError as exc:
        _refuse_too_many_issuers(exc)
        raise PublicApiError(ApiErrorCode.validation_error, field=_first_error_field(exc)) from None


_SELECTION_FIELDS = frozenset({"selected_ciks", "ciks"})


def _refuse_too_many_issuers(exc: ValidationError) -> None:
    """A selection over the cap keeps its specific error (contract 1.2.0 states the cap of 5 in the
    schema; before, the same request reached the backend check, which answers the same way)."""
    for error in exc.errors():
        loc = error.get("loc") or ()
        if error.get("type") == "too_long" and loc and loc[0] in _SELECTION_FIELDS:
            raise CIIError(
                ErrorCode.INPUT_TOO_MANY_ISSUERS,
                retryable=False,
                user_message=f"At most {SELECTION_MAX_ISSUERS} companies can be selected.",
                details={"max_issuers": SELECTION_MAX_ISSUERS},
            )


def _cik(raw: str) -> str:
    if not _CIK.fullmatch(raw):
        raise PublicApiError(ApiErrorCode.validation_error, field="cik")
    return raw


class _QueryMemo:
    """What a visitor asked for, per research query (bounded, in process).

    The answer's ``context`` reports the user's selection next to the effective scope. The runner
    keeps the research-ready issuers it was given; this memo keeps the full selection, including
    issuers the router left out (not research-ready, unknown), for as long as the process runs.
    """

    def __init__(self, size: int = 1000) -> None:
        self._size = size
        self._lock = threading.Lock()
        self._items: OrderedDict[UUID, tuple[str, ...]] = OrderedDict()

    def put(self, query_id: UUID, ciks: Sequence[str]) -> None:
        with self._lock:
            self._items[query_id] = tuple(ciks)
            while len(self._items) > self._size:
                self._items.popitem(last=False)

    def get(self, query_id: UUID) -> tuple[str, ...] | None:
        with self._lock:
            return self._items.get(query_id)


class _ProfileCache:
    """Issuer profiles for list views, kept ``ttl`` seconds (the client caches 5 minutes too)."""

    def __init__(self, ttl_s: float = 300.0, clock: Callable[[], datetime] = _now) -> None:
        self._ttl = timedelta(seconds=ttl_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._items: dict[UUID, tuple[datetime, Any]] = {}

    def get(self, public: PublicReadService, issuer_id: UUID) -> Any:
        now = self._clock()
        with self._lock:
            hit = self._items.get(issuer_id)
            if hit is not None and now - hit[0] < self._ttl:
                return hit[1]
        try:
            profile = public.profile(issuer_id)
        except CIIError:
            profile = None
        with self._lock:
            self._items[issuer_id] = (now, profile)
        return profile


class PublicApi:
    """Route handlers of the canonical public API v1 (see the module docstring)."""

    def __init__(self, container: ServiceContainer) -> None:
        self._container = container
        self._memo = _QueryMemo()
        self._profiles = _ProfileCache()

    # --- shared ---------------------------------------------------------------------------------

    @property
    def public(self) -> PublicReadService:
        if self._container.public is None:
            raise PublicApiError(ApiErrorCode.service_unavailable)
        return self._container.public

    def _status(self) -> SystemStatus:
        return self._container.status.system_status()

    def _session(self, request: Request, *, accepted: bool) -> SessionRecord:
        token = request.headers.get(SESSION_HEADER)
        sessions = self._container.sessions
        return sessions.resolve_accepted(token) if accepted else sessions.resolve(token)

    def _entries(self) -> list[CatalogueEntry]:
        return self.public.entries()

    def _visible_entry(self, cik: str) -> CatalogueEntry:
        try:
            entry = self.public.entry(issuer_id_for(cik))
        except CIIError as exc:
            if exc.code in (ErrorCode.INPUT_INVALID_ISSUER, ErrorCode.STORE_NOT_FOUND):
                raise PublicApiError(ApiErrorCode.not_found) from None
            raise
        if entry.classification is IndustryClassification.excluded:
            raise PublicApiError(ApiErrorCode.not_found)
        return entry

    def _limits(self) -> wr.ServiceLimits:
        per_hour = self._container.limits.questions_per_hour
        return wr.ServiceLimits(
            queries_per_minute=max(1, round(per_hour / 60)),  # deprecated average (contract 1.2.0)
            queries_per_hour=per_hour,
            concurrent_queries=1,
        )

    # --- system ---------------------------------------------------------------------------------

    def health(self, request: Request) -> Response:
        data = ws.Health(status="ok", api_version=API_VERSION, server_time=_now())
        return _respond(ws.HealthResponse(meta=_meta(request), data=data))

    def capabilities(self, request: Request) -> Response:
        status = self._status()
        reason = m.clip(status.chat_unavailable_reason, 200) if not status.chat_available else None
        data = wr.Capabilities(
            api_version=API_VERSION,
            service_mode="live" if status.mode is ServiceMode.live else "demo_fixture",
            max_research_ready_issuers=INDUSTRY_SCOPE_MAX_ISSUERS,
            max_selected_issuers=SELECTION_MAX_ISSUERS,
            question_max_chars=QUESTION_MAX_CHARS,
            # follow_up_of carries the previous question's companies, metrics and period into a
            # follow-up of the same session (cii.agents.conversation)
            conversation_context=True,
            filing_forms=[
                wr.FormOption(code=wc.FormCode(code), label=label) for code, label in _FORM_LABELS.items()
            ],
            research_modes=[
                wr.ResearchMode(
                    id=RESEARCH_MODE_ID,
                    label="Filing research",
                    description="Cited answers from 10-K, 10-Q and selected 8-K filings, with deterministic calculations.",
                    available=status.chat_available,
                    unavailable_reason=reason,
                )
            ],
            suggested_questions=[
                wr.SuggestedQuestion(id=qid, text=text, category=category, needs_selection=needs)
                for qid, text, category, needs in SUGGESTED_QUESTIONS
            ],
            limits=self._limits(),
            advisory_version=self._container.sessions.advisory_version,
            comparison_enabled=status.calculations_available,
            financial_analysis_enabled=status.calculations_available,
        )
        return _respond(wr.CapabilitiesResponse(meta=_meta(request), data=data))

    def _components(self, status: SystemStatus) -> list[ws.ComponentHealth]:
        def health(component: ComponentStatus, cid: Any, label: str) -> ws.ComponentHealth:
            if component.state == "not_configured":
                state, detail = "down", f"{label} is not configured in this deployment."
            elif component.checked_at is None:
                state, detail = "unknown", f"{label} is configured; reachability is not probed by the status page."
            else:
                state = {"available": "ok", "degraded": "degraded", "unavailable": "down"}[component.state]
                detail = component.detail
            return ws.ComponentHealth(
                id=cid, label=label, state=state, checked_at=component.checked_at, detail=m.clip(detail, 200)
            )

        by_name = {c.component: c for c in status.components}
        result = [ws.ComponentHealth(id="api", label="CII API", state="ok", checked_at=_now(), detail="The API process is answering.")]
        mapping: tuple[tuple[str, str, str], ...] = (
            ("database", "postgres", "Database"),
            ("model_endpoint", "iit_chat", "Chat model service"),
            ("model_endpoint", "iit_embeddings", "Embedding service"),
            ("vector_store", "qdrant", "Retrieval index"),
            ("object_store", "object_storage", "Artifact storage"),
            ("sec_worker", "sec_edgar", "SEC EDGAR ingestion"),
        )
        for name, cid, label in mapping:
            component = by_name.get(name)  # type: ignore[call-overload]
            if component is not None:
                result.append(health(component, cid, label))
        return result

    def _ingestion(self) -> ws.IngestionActivity:
        jobs = self.public.recent_jobs(limit=50)
        now = _now()
        running = sum(1 for j in jobs if j.status.value == "running")
        queued = sum(1 for j in jobs if j.status.value == "queued")
        failed = sum(
            1
            for j in jobs
            if j.status.value in ("failed", "dead_letter") and j.finished_at and now - j.finished_at <= timedelta(hours=24)
        )
        times = [t for j in jobs for t in (j.started_at, j.finished_at) if t is not None]
        summaries = [s for s in (m.job_summary(j) for j in jobs) if s is not None]
        return ws.IngestionActivity(
            last_activity_at=max(times) if times else None,
            running=m.measure(running),
            queued=m.measure(queued),
            failed_24h=m.measure(failed),
            recent=summaries[:10],
        )

    def system_status(self, request: Request) -> Response:
        status = self._status()
        components = self._components(status)
        states = [c.state for c in components]
        overall = "down" if "down" in states and status.mode is ServiceMode.live and not status.calculations_available else (
            "degraded" if any(s in ("down", "degraded") for s in states) else ("unknown" if "unknown" in states else "ok")
        )
        ingestion = self._ingestion()
        failures = [
            ws.FailureSummary(
                occurred_at=j.finished_at or j.created_at,
                stage="other",
                cik=s.cik,
                accession=s.accession,
                error_code=(j.last_error.code.value if j.last_error else "JOB_FAILED")[:64],
                message=m.clip(j.last_error.user_message if j.last_error else "The job failed.", 200) or "The job failed.",
            )
            for j in self.public.recent_jobs(limit=50)
            if j.status.value in ("failed", "dead_letter")
            for s in [m.job_summary(j)]
            if s is not None
        ][:10]
        embeddings_ready = any(c.id == "iit_embeddings" and c.state != "down" for c in components)
        data = ws.SystemStatus(
            overall=overall,
            checked_at=_now(),
            refresh=ws.RefreshTimes(catalogue_at=status.catalogue_as_of),
            components=components,
            ingestion=ingestion,
            failures=failures,
            embeddings=ws.EmbeddingReadiness(
                ready=embeddings_ready,
                detail="Embeddings are configured." if embeddings_ready else "The embedding service is not configured.",
                model="bge-small-en-v1.5",
                dimensions=384,
                chunks_embedded=m.measure(None, "Embedding progress is not reported by this deployment."),
                chunks_total=m.measure(None, "Embedding progress is not reported by this deployment."),
            ),
            index=ws.IndexReadiness(
                ready=status.chat_available,
                detail=m.clip(status.chat_unavailable_reason, 200) if not status.chat_available else "A retrieval index is serving.",
                schema_version=None,
                points=m.measure(None, "Index size is not reported by this deployment."),
            ),
            retrieval=ws.ComponentReadiness(
                ready=status.chat_available,
                detail=m.clip(status.chat_unavailable_reason, 200) if not status.chat_available else "Hybrid retrieval is available.",
            ),
            limits=self._limits(),
        )
        return _respond(ws.SystemStatusResponse(meta=_meta(request, as_of=status.catalogue_as_of), data=data))

    def dashboard(self, request: Request) -> Response:
        status = self._status()
        public = self.public
        entries = self._entries()
        ready = {e.issuer.cik: public.research_ready(e) for e in entries}
        names = {e.issuer.cik: e.issuer.name for e in entries}
        tiers = [m.tier(e).value for e in entries]
        review = sum(
            1
            for e in entries
            if e.classification is IndustryClassification.review_required or (e.published_tier is not None and e.published_tier.value == "REVIEW_REQUIRED")
        )
        # Counted in the store, not by loading every filing (live acceptance 2026-11-30: 27,981
        # registered filings as models per request ran the 512 MiB instance out of memory).
        eligible = {e.issuer.cik for e in entries if e.selectable}
        visible = set(names)
        visible_ids = [e.issuer.issuer_id for e in entries]
        rollup = public.filing_rollup(visible_ids)
        parsed = set(rollup.parsed_ciks)
        by_form = {row.form: row for row in rollup.forms}
        coverage: list[ws.FormCoverage] = []
        for form in wc.FormCode:
            row = by_form.get(form.value)
            coverage.append(
                ws.FormCoverage(
                    form=form,
                    filings_tracked=m.measure(row.filings if row else 0),
                    filings_indexed=m.measure(row.indexed if row else 0),
                    issuers_with_filing=m.measure(len(row.issuer_ciks & visible) if row else 0),
                )
            )
        recent: list[Filing] = []
        if visible_ids:
            _total, recent = public.filing_page(issuer_ids=visible_ids, forms=[f.value for f in wc.FormCode], limit=10)
        latest = [
            s
            for s in (
                m.filing_summary(f, issuer_name=names.get(m.filing_cik(f), m.filing_cik(f)), cik=m.filing_cik(f)) for f in recent
            )
            if s is not None
        ]
        inactive = "Aggregate research activity is not reported by the backend yet."
        # The catalogue is as fresh as the latest successful availability check of any listed issuer.
        refreshed_at = status.catalogue_as_of or max((e.last_success_at for e in entries if e.last_success_at), default=None)
        data = ws.DashboardSummary(
            catalogue=ws.CatalogueCounts(
                # every issuer discovery found, not only the active public ones the catalogue pages list
                total_discovered=m.measure(max(public.discovered_count(), len(entries))),
                research_ready=m.measure(sum(ready.values())),
                partial=m.measure(tiers.count("B")),
                unavailable=m.measure(tiers.count("C")),
                review_required=m.measure(review),
                last_refresh_at=refreshed_at,
                eligible=m.measure(len(eligible)),
                ingested=m.measure(len(eligible & parsed)),
                searchable=m.measure(sum(1 for cik in eligible if ready.get(cik))),
            ),
            coverage=coverage,
            ingestion=self._ingestion(),
            latest_filings=latest,
            research_activity=ws.ResearchActivity(
                window_days=30,
                queries=m.measure(None, inactive),
                answered=m.measure(None, inactive),
                abstained=m.measure(None, inactive),
                refused=m.measure(None, inactive),
                failed=m.measure(None, inactive),
            ),
            health=self._components(status),
        )
        return _respond(ws.DashboardResponse(meta=_meta(request, as_of=refreshed_at), data=data))

    # --- advisory and session -------------------------------------------------------------------

    def advisory(self, request: Request) -> Response:
        view = self._container.advisory.structured_view()
        verification = view.get("verification") or {}
        retention_text = next(
            (s.get("text") for s in view["statements"] if s.get("id") == "retention"), None
        )
        data = ws.Advisory(
            version=view["version"],
            status="final" if view.get("status") == "final" else "draft",
            title=m.clip(view.get("title"), 120) or "Visitor advisory",
            summary=m.clip(view.get("summary"), 500) or "",
            sections=[
                ws.AdvisorySection(
                    heading=m.clip(s.get("heading") or str(s.get("id", "")).replace("_", " ").capitalize(), 100) or "Notice",
                    body=m.clip(s.get("text"), 1200) or "",
                )
                for s in view["statements"]
            ],
            processors=[
                ws.DataProcessor(
                    name=m.clip(p.get("name"), 100) or "Processor",
                    role=m.clip(p.get("role"), 200) or "",
                    receives=m.clip(p.get("receives"), 300) or "",
                )
                for p in view.get("processors", [])
            ],
            collected_data=list(view.get("collected_data", [])),
            retention=m.clip(retention_text, 400),
            retention_verified=bool(verification.get("retention_policy_approved")) and bool(verification.get("provider_retention_verified")),
            acceptance_label=m.clip(view.get("acceptance_label"), 200) or "I accept.",
        )
        return _respond(ws.AdvisoryResponse(meta=_meta(request, notice="Draft notice: provider logging and retention are not yet verified." if data.status == "draft" else None), data=data))

    def create_session(self, request: Request, body: ws.SessionCreateRequest) -> Response:
        opened = self._container.sessions.create_pending()
        record = opened.record
        data = ws.Session(
            session_id=opened.token,
            created_at=record.created_at,
            expires_at=record.expires_at,
            advisory_version=self._container.sessions.advisory_version,
            advisory_accepted=False,
            limits=self._limits(),
        )
        return _respond(ws.SessionResponse(meta=_meta(request), data=data), 201)

    def accept_advisory(self, request: Request, body: ws.AdvisoryAcceptanceRequest) -> Response:
        record = self._session(request, accepted=False)
        try:
            accepted = self._container.sessions.accept(record, advisory_version=body.advisory_version)
        except SessionAccessError as exc:
            if exc.reason != "advisory_not_accepted":
                raise  # the session itself is gone: answered like any invalid session
            raise PublicApiError(ApiErrorCode.advisory_version_mismatch) from None
        assert accepted.advisory_accepted_at is not None and accepted.advisory_version is not None
        data = ws.AdvisoryAcceptance(accepted_at=accepted.advisory_accepted_at, advisory_version=accepted.advisory_version)
        return _respond(ws.AdvisoryAcceptanceResponse(meta=_meta(request), data=data))

    # --- catalogue ------------------------------------------------------------------------------

    def _profile(self, entry: CatalogueEntry) -> Any:
        return self._profiles.get(self.public, entry.issuer.issuer_id)

    def list_issuers(self, request: Request, q: wi.IssuerFilters) -> Response:
        public = self.public
        entries = self._entries()
        if q.q and q.q.strip():
            matches = public.matching_ciks(q.q.strip())
            entries = [e for e in entries if e.issuer.cik in matches]
        if q.classification:
            wanted = {c.value for c in q.classification}
            entries = [e for e in entries if m.classification(e.classification).value in wanted]
        if q.domicile == "us":
            entries = [e for e in entries if e.us_domiciled is True]
        elif q.domicile == "foreign":
            entries = [e for e in entries if e.us_domiciled is False]
        if q.research_ready is not None:
            entries = [e for e in entries if public.research_ready(e) is q.research_ready]
        if q.availability_tier:
            tiers = {t.value for t in q.availability_tier}
            entries = [e for e in entries if m.tier(e).value in tiers]
        if q.business_category:
            categories = {m.CATEGORY_BY_LABEL.get(label) for label in q.business_category}
            entries = [e for e in entries if e.business_category in categories]
        if q.has_form:
            entries = [
                e for e in entries if all(int(getattr(e, _COUNT_FIELD.get(f.value, ""), 0) or 0) > 0 for f in q.has_form)
            ]
        if q.sic:
            sics = set(q.sic)
            entries = [e for e in entries if m.sic_pair(self._profile(e))[0] in sics]
        offset = self._offset(q.cursor)
        page = entries[offset : offset + q.limit]
        items = [m.issuer_summary(e, self._profile(e), research_ready=public.research_ready(e)) for e in page]
        nxt = offset + q.limit
        data = wi.IssuerPageData(
            items=items,
            total=len(entries),
            next_cursor=f"o{nxt}" if nxt < len(entries) else None,
            snapshot_at=self._status().catalogue_as_of,
        )
        return _respond(wi.IssuerPageResponse(meta=_meta(request, as_of=data.snapshot_at), data=data))

    @staticmethod
    def _offset(cursor: str | None) -> int:
        if cursor is None:
            return 0
        match = _CURSOR.fullmatch(cursor)
        if match is None:
            raise PublicApiError(ApiErrorCode.validation_error, field="cursor")
        return int(match.group(1))

    def facets(self, request: Request) -> Response:
        entries = self._entries()
        sic_of = {e.issuer.cik: m.sic_pair(self._profile(e)) for e in entries}
        return _respond(wi.FacetsResponse(meta=_meta(request), data=m.facets(entries, sic_of)))

    def issuer(self, request: Request, cik: str) -> Response:
        entry = self._visible_entry(_cik(cik))
        public = self.public
        profile = public.profile(entry.issuer.issuer_id)
        filings = public.filings(issuer_ids=[entry.issuer.issuer_id])
        partial = sum(1 for c in public.index_completeness(filings).values() if c.state == "partial")
        data = m.issuer_detail(
            entry,
            profile,
            research_ready=public.research_ready(entry),
            filings=filings,
            partially_indexed=partial,
        )
        return _respond(wi.IssuerDetailResponse(meta=_meta(request, as_of=entry.last_success_at), data=data))

    # --- filings --------------------------------------------------------------------------------

    def list_filings(self, request: Request, q: wf.FilingFilters) -> Response:
        """Filings of the public catalogue's issuers, newest first, one page at a time.

        Counted and paged in the store (live acceptance 2026-11-30: listing all 27,981 registered
        filings to show one page ran the 512 MiB instance out of memory). With a processing-status
        filter, filings without an index stage are filtered and counted in the store; the few with
        an index stage are checked against the serving index here, in bounded batches.
        """
        public = self.public
        entries = {e.issuer.cik: e for e in self._entries()}
        issuer_ids = [issuer_id_for(c) for c in q.cik if c in entries]
        offset = self._offset(q.cursor)
        if q.cik and not issuer_ids:
            data = wf.FilingPageData(items=[], total=0, next_cursor=None)
            return _respond(wf.FilingPageResponse(meta=_meta(request), data=data))
        scope = issuer_ids or [e.issuer.issuer_id for e in entries.values()]
        families = sorted({_FORM_FAMILY[f.value] for f in q.form}, key=lambda f: f.value) or None
        forms = sorted({f.value for f in q.form}) or [f.value for f in wc.FormCode]
        wanted_processing = set(q.processing)

        def summarize(batch: list[Filing]) -> list[wf.FilingSummary]:
            completeness = public.index_completeness(batch)
            out: list[wf.FilingSummary] = []
            for filing in batch:
                linked = [link.cik for link in filing.linked_issuers]
                # the selected issuer if it filed it, else the first linked issuer of the public catalogue
                preferred = next((c for c in q.cik if c in linked), None) or next((c for c in linked if c in entries), None)
                cik = m.filing_cik(filing, preferred)
                entry = entries.get(cik)
                if entry is None:
                    continue  # filings of issuers outside the public catalogue are not listed
                summary = m.filing_summary(
                    filing, issuer_name=entry.issuer.name, cik=cik, completeness=completeness.get(filing.filing_id)
                )
                if summary is not None:
                    out.append(summary)
            return out

        def page(at: int, size: int, *, with_total: bool = True, **narrow: Any) -> tuple[int | None, list[Filing]]:
            return public.filing_page(
                issuer_ids=scope, form_families=families, forms=forms, filed_from=q.filed_from,
                filed_to=q.filed_to, offset=at, limit=size, with_total=with_total, **narrow,
            )

        def matches(batch: list[Filing]) -> list[wf.FilingSummary]:
            return [summary for summary in summarize(batch) if summary.processing in wanted_processing]

        if not wanted_processing:
            counted, filings = page(offset, q.limit)
            total = counted or 0
            rows = summarize(filings)
        else:
            wanted = sorted(wanted_processing)
            # A filing without an index stage has a state given by its stage columns alone: the store
            # filters and counts those exactly. A filing with an index stage (104 of 27,981 on
            # production) also depends on the serving index's chunk entries, so it is checked here.
            unindexed, _ = page(0, 0, index_requested=False, unindexed_processing=wanted)
            total, at = unindexed or 0, 0
            while True:
                _n, batch = page(at, _FILING_BATCH, with_total=False, index_requested=True)
                total += len(matches(batch))
                at += len(batch)
                if len(batch) < _FILING_BATCH:
                    break
            rows, seen, at = [], 0, 0
            while len(rows) < q.limit:
                _n, batch = page(at, _FILING_BATCH, with_total=False, unindexed_processing=wanted)
                for summary in matches(batch):
                    if seen >= offset and len(rows) < q.limit:
                        rows.append(summary)
                    seen += 1
                at += len(batch)
                if len(batch) < _FILING_BATCH:
                    break
        nxt = offset + q.limit
        data = wf.FilingPageData(items=rows, total=total, next_cursor=f"o{nxt}" if nxt < total else None)
        return _respond(wf.FilingPageResponse(meta=_meta(request), data=data))

    def _filing_of(self, cik: str, accession: str) -> tuple[Filing, CatalogueEntry]:
        entry = self._visible_entry(_cik(cik))
        if not _ACCESSION.fullmatch(accession):
            raise PublicApiError(ApiErrorCode.validation_error, field="accession")
        filing = self.public.filing(accession)
        if filing is None or cik not in {link.cik for link in filing.linked_issuers} | {filing.archive_cik}:
            raise PublicApiError(ApiErrorCode.not_found)
        return filing, entry

    def filing(self, request: Request, cik: str, accession: str) -> Response:
        filing, entry = self._filing_of(cik, accession)
        public = self.public
        artifacts = public.artifacts(filing.filing_id)
        sections, chunk_count = public.sections(filing)
        detail = m.filing_detail(
            filing,
            issuer_name=entry.issuer.name,
            cik=cik,
            artifacts=artifacts,
            sections=sections,
            chunk_count=chunk_count,
            fact_count=public.xbrl_fact_count(filing, entry.issuer.issuer_id),
            has_xbrl_instance=public.has_xbrl_instance(artifacts),
            completeness=public.index_completeness([filing]).get(filing.filing_id),
        )
        if detail is None:
            raise PublicApiError(ApiErrorCode.not_found)
        return _respond(wf.FilingDetailResponse(meta=_meta(request), data=detail))

    def section(self, request: Request, cik: str, accession: str, section_id: str) -> Response:
        filing, _entry = self._filing_of(cik, accession)
        try:
            section_uuid = UUID(section_id)
        except ValueError:
            raise PublicApiError(ApiErrorCode.not_found) from None
        text = self.public.section_text(filing, section_uuid)
        if text is None:
            raise PublicApiError(ApiErrorCode.not_found)
        return _respond(wf.SectionExcerptResponse(meta=_meta(request), data=m.section_excerpt(text, filing)))

    # --- analysis -------------------------------------------------------------------------------

    def _definitions(self) -> dict[str, wa.MetricDef]:
        return {d.id: m.metric_def(d) for d in self._container.finance.definitions()}

    def metrics(self, request: Request) -> Response:
        data = wa.MetricCatalogue(metrics=list(self._definitions().values()))
        return _respond(wa.MetricCatalogueResponse(meta=_meta(request), data=data))

    @staticmethod
    def _period(selector: wa.PeriodSelector) -> tuple[PeriodSpec, str]:
        if selector.basis == "fiscal_year":
            return PeriodSpec(kind="fiscal_year", fiscal_year=selector.fiscal_year), "same_fiscal_year_label"
        if selector.basis == "latest_quarter":
            return PeriodSpec(kind="latest_quarter"), "latest_each"
        if selector.basis == "as_of":
            return PeriodSpec(kind="as_of", as_of=selector.as_of), "latest_each"
        return PeriodSpec(kind="latest_fy"), "latest_each"

    def compare(self, request: Request, body: wa.ComparisonRequest) -> Response:
        if len(body.ciks) > SELECTION_MAX_ISSUERS:
            raise CIIError(
                ErrorCode.INPUT_TOO_MANY_ISSUERS,
                retryable=False,
                user_message=f"At most {SELECTION_MAX_ISSUERS} companies can be compared at once.",
                details={"max_issuers": SELECTION_MAX_ISSUERS},
            )
        definitions = self._definitions()
        unknown = [mid for mid in body.metric_ids if mid not in definitions]
        if unknown:
            raise CIIError(
                ErrorCode.CALC_UNKNOWN_METRIC,
                retryable=False,
                user_message="A requested metric is not in the metric catalogue.",
                details={"metric_id": unknown[0][:60]},
            )
        entries = {c: self._visible_entry(_cik(c)) for c in body.ciks}
        spec, alignment = self._period(body.period)
        results: list[CalculationResult] = []
        alignment_notes: list[str] = []
        warnings: list[Any] = []
        metric_ids = list(dict.fromkeys(body.metric_ids))
        for start in range(0, len(metric_ids), COMPARE_METRIC_BATCH):
            batch = metric_ids[start : start + COMPARE_METRIC_BATCH]
            outcome: ComparisonResult = self._container.finance.compare(body.ciks, batch, spec, alignment)
            results.extend(outcome.cells)
            alignment_notes.extend(n for n in outcome.alignment_notes if n not in alignment_notes)
            warnings.extend(outcome.non_comparability)
        cik_by_issuer = {e.issuer.issuer_id: c for c, e in entries.items()}
        by_key = {(r.issuer_id, r.metric_id): r for r in results}
        cells: list[wa.MetricCell] = []
        period_end: dict[str, date] = {}
        for mid in metric_ids:
            definition = definitions[mid]
            for cik, entry in entries.items():
                result = by_key.get((entry.issuer.issuer_id, mid))
                if result is None:
                    cells.append(m.missing_cell(cik, mid, "No result for this period: the reported values are missing."))
                    continue
                cell = m.metric_cell(result, definition, cik, cik_by_issuer)
                cells.append(cell)
                if cell.period is not None and cell.value is not None:
                    period_end.setdefault(cik, cell.period.end)
        aligned = True
        units = True
        currency = True
        for mid in metric_ids:
            computed = [c for c in cells if c.metric_id == mid and c.value is not None]
            if len({c.period.end for c in computed if c.period}) > 1:
                aligned = False
            if len({c.unit for c in computed}) > 1:
                units = False
            if len({c.currency for c in computed if c.unit == "usd"}) > 1:
                currency = False
        for result in results:
            for item in result.trace.inputs:
                if item.fact is not None and definitions[result.metric_id].unit == "usd" and item.fact.unit.upper() != "USD":
                    currency = False
        notes = [m.data_warning(w, cik_by_issuer) for w in warnings]

        def readable(text: str) -> str:  # the engine names issuers by internal id; show the CIK
            for issuer_id, cik in cik_by_issuer.items():
                text = text.replace(f"issuer {issuer_id}", f"CIK {cik}").replace(str(issuer_id), f"CIK {cik}")
            return text

        notes.extend(m.note("ALIGNMENT_NOTE", readable(text), severity="info") for text in alignment_notes[:10])
        if not aligned:
            notes.append(
                m.note(
                    "PERIODS_NOT_ALIGNED",
                    "The issuers' resolved reporting periods end on different dates; values are not for the same period.",
                    severity="caution",
                )
            )
        profiles = {c: self._profile(e) for c, e in entries.items()}
        columns = [
            wa.ComparisonColumn(
                cik=c,
                name=m.clip(e.issuer.name, 200) or c,
                ticker=e.tickers[0] if e.tickers else None,
                fiscal_year_end=getattr(profiles[c], "fiscal_year_end_mmdd", None) if re.fullmatch(r"[0-9]{4}", str(getattr(profiles[c], "fiscal_year_end_mmdd", "") or "")) else None,
                period_end=period_end.get(c),
            )
            for c, e in entries.items()
        ]
        data = wa.ComparisonResult(
            metrics=[definitions[mid] for mid in metric_ids],
            columns=columns,
            cells=cells,
            consistency=wa.Consistency(
                periods_aligned=aligned,
                units_consistent=units,
                currency_consistent=currency,
                comparable=aligned and units and currency,
                notes=notes,
            ),
        )
        return _respond(wa.ComparisonResponse(meta=_meta(request), data=data))

    def _calculate(self, cik: str, metric_id: str, spec: PeriodSpec) -> CalculationResult | str:
        try:
            results = self._container.finance.calculate(cik, [metric_id], spec)
        except CIIError as exc:
            if exc.code is ErrorCode.CALC_UNKNOWN_METRIC:
                raise
            return exc.code.value
        return results[0] if results else "NO_RESULT"

    def series(self, request: Request, body: wa.SeriesRequest) -> Response:
        # ~125 calculations share periods, facts and filings: one request-scoped cache (Fix 6)
        with request_cache():
            return self._series(request, body)

    def _series(self, request: Request, body: wa.SeriesRequest) -> Response:
        definitions = self._definitions()
        unknown = [mid for mid in body.metric_ids if mid not in definitions]
        if unknown:
            raise CIIError(
                ErrorCode.CALC_UNKNOWN_METRIC,
                retryable=False,
                user_message="A requested metric is not in the metric catalogue.",
                details={"metric_id": unknown[0][:60]},
            )
        entry = self._visible_entry(_cik(body.cik))
        cik = body.cik
        cik_by_issuer = {entry.issuer.issuer_id: cik}
        metric_ids = list(dict.fromkeys(body.metric_ids))
        periods = self._series_periods(cik, metric_ids, body.frequency, body.periods)
        series: list[wa.MetricSeries] = []
        gaps: list[str] = []
        for mid in metric_ids:
            definition = definitions[mid]
            points: list[wa.SeriesPoint] = []
            for label, spec in periods:
                outcome = self._calculate(cik, mid, spec)
                if isinstance(outcome, str):
                    gaps.append(f"{definition.label}, {label}: {outcome}")
                    continue
                cell = m.metric_cell(outcome, definition, cik, cik_by_issuer)
                if cell.period is None:
                    continue
                points.append(
                    wa.SeriesPoint(
                        period=cell.period,
                        status=cell.status,
                        value=cell.value,
                        unit=cell.unit,
                        sources=cell.sources,
                        warnings=cell.warnings,
                        reason=cell.reason,
                    )
                )
            unique: dict[tuple[date, str], wa.SeriesPoint] = {}
            for point in sorted(points, key=lambda p: p.period.end):
                unique.setdefault((point.period.end, point.period.label), point)
            series.append(wa.MetricSeries(metric=definition, points=list(unique.values())))
        notes = [
            m.note(
                "CALCULATED_NOT_ADJUSTED",
                "Calculated from reported XBRL line items; this is not the issuer's adjusted (non-GAAP) figure.",
                severity="info",
                cik=cik,
            )
        ]
        if gaps:
            notes.append(
                m.note(
                    "PERIODS_NOT_COMPUTED",
                    f"{len(gaps)} metric-period combinations have no result (for example {gaps[0]}).",
                    severity="caution",
                    cik=cik,
                )
            )
        if not periods:
            notes.append(m.note("NO_REPORTED_PERIOD", "No reported fiscal period could be resolved for this issuer.", severity="caution", cik=cik))
        data = wa.FinancialSeries(
            cik=cik, issuer_name=m.clip(entry.issuer.name, 200) or cik, frequency=body.frequency, series=series, notes=notes
        )
        return _respond(wa.FinancialSeriesResponse(meta=_meta(request), data=data))

    def _latest_label(self, cik: str, metric_ids: Sequence[str], spec: PeriodSpec) -> str | None:
        for mid in metric_ids:
            outcome = self._calculate(cik, mid, spec)
            if not isinstance(outcome, str):
                return outcome.trace.period_label
        return None

    def _series_periods(
        self, cik: str, metric_ids: Sequence[str], frequency: str, count: int
    ) -> list[tuple[str, PeriodSpec]]:
        """The periods of a series, newest last, anchored on the latest reported period.

        Annual: the latest fiscal year label (``FY{YYYY}``) and the ``count - 1`` years before it.
        Quarterly: fiscal quarters Q1-Q3 (Q4 is not reported separately: the 10-K covers the fiscal
        year, H §11), stepping back from the latest quarter.
        """
        if frequency == "annual":
            label = self._latest_label(cik, metric_ids, PeriodSpec(kind="latest_fy"))
            match = re.fullmatch(r"FY(\d{4})", label or "")
            if match is None:
                return []
            latest = int(match.group(1))
            return [
                (f"FY{year}", PeriodSpec(kind="fiscal_year", fiscal_year=year))
                for year in range(latest - count + 1, latest + 1)
            ]
        label = self._latest_label(cik, metric_ids, PeriodSpec(kind="latest_quarter"))
        match = re.search(r"(\d{4}).*Q([1-3])|Q([1-3]).*?(\d{4})", label or "")
        if match is None:
            return []
        year = int(match.group(1) or match.group(4))
        quarter = int(match.group(2) or match.group(3))
        out: list[tuple[str, PeriodSpec]] = []
        while len(out) < count:
            out.append((f"FY{year} Q{quarter}", PeriodSpec(kind="fiscal_quarter", fiscal_year=year, fiscal_quarter=quarter)))
            quarter -= 1
            if quarter == 0:
                year, quarter = year - 1, 3
        return list(reversed(out))

    # --- research -------------------------------------------------------------------------------

    @staticmethod
    def _filters(filters: wr.ResearchFilters) -> QueryFilters:
        families = sorted({_FORM_FAMILY[f.value] for f in filters.forms}, key=lambda f: f.value) or None
        return QueryFilters(
            filing_date_from=filters.filed_from,
            filing_date_to=filters.filed_to,
            fiscal_years=list(filters.fiscal_years),
            include_amendments=filters.include_amendments,
            form_families=families,
        )

    def submit(self, request: Request, body: wr.ResearchRequest) -> Response:
        session = self._session(request, accepted=True)
        if body.mode is not None and body.mode != RESEARCH_MODE_ID:
            raise PublicApiError(ApiErrorCode.validation_error, field="mode")
        public = self.public
        requested = list(dict.fromkeys(body.selected_ciks))
        ready: list[UUID] = []
        for cik in requested:
            try:
                entry = public.entry(issuer_id_for(cik))
            except CIIError:
                continue  # unknown: reported as "not_found" in the answer's context
            if entry.classification is not IndustryClassification.excluded and public.research_ready(entry):
                ready.append(entry.issuer.issuer_id)
        if len(ready) > SELECTION_MAX_ISSUERS:
            raise CIIError(
                ErrorCode.INPUT_TOO_MANY_ISSUERS,
                retryable=False,
                user_message=f"At most {SELECTION_MAX_ISSUERS} research-ready companies can be selected for one question.",
                details={"max_issuers": SELECTION_MAX_ISSUERS},
            )
        follow_up_of: UUID | None = None
        if body.follow_up_of:
            try:
                follow_up_of = UUID(body.follow_up_of)
            except ValueError:
                follow_up_of = None  # not a query id of this API: the question stands on its own
        query_run_id = self._container.research.ask(
            session,
            body.question,
            issuer_ids=ready,
            filters=self._filters(body.filters),
            follow_up_of=follow_up_of,
        )
        self._memo.put(query_run_id, requested)
        data = wr.QueryAccepted(
            query_id=str(query_run_id),
            status=wr.QueryStatus.QUEUED,
            poll_after_ms=1000,
            deadline_seconds=self._container.limits.research_poll_deadline_s,
            queue_position=None,
        )
        return _respond(wr.QueryAcceptedResponse(meta=_meta(request), data=data), 202)

    def poll(self, request: Request, query_id: str) -> Response:
        session = self._session(request, accepted=True)
        try:
            run_id = UUID(query_id)
        except ValueError:
            raise PublicApiError(ApiErrorCode.not_found) from None
        view = self._container.research.view(session, run_id)
        if view is None:
            raise PublicApiError(ApiErrorCode.not_found)
        now = _now()
        finished = view.answer is not None
        steps = m.progress_steps(view.progress, finished=finished)
        if view.answer is None:
            state = wr.QueryState(
                query_id=query_id,
                status=wr.QueryStatus.RUNNING if view.progress else wr.QueryStatus.QUEUED,
                steps=steps,
                started_at=view.started_at,
                updated_at=now,
            )
            return _respond(wr.QueryStateResponse(meta=_meta(request), data=state))
        envelope = view.answer
        request_id = request_id_of(request.scope)
        if envelope.status in (RunStatus.failed, RunStatus.timed_out, RunStatus.budget_exhausted):
            state = wr.QueryState(
                query_id=query_id,
                status=wr.QueryStatus.FAILED,
                steps=steps,
                started_at=view.started_at,
                updated_at=now,
                error=m.failure_error(envelope, request_id),
            )
            return _respond(wr.QueryStateResponse(meta=_meta(request), data=state))
        answer = self._answer(session, run_id, view.requested_issuer_ids, envelope)
        state = wr.QueryState(
            query_id=query_id,
            status=wr.QueryStatus.COMPLETED,
            steps=steps,
            started_at=view.started_at,
            updated_at=now,
            result=answer,
        )
        return _respond(wr.QueryStateResponse(meta=_meta(request), data=state))

    # --- trace dashboard (contract 1.4.0) ----------------------------------------------------------

    def traces(self, request: Request) -> Response:
        session = self._session(request, accepted=True)
        service = self._container.traces
        if service is None:
            raise PublicApiError(ApiErrorCode.service_unavailable)
        view = service.overview(session)
        return _respond(
            wt.TraceOverviewResponse(meta=_meta(request, as_of=view.generated_at), data=tm.overview(view))
        )

    def trace(self, request: Request, query_id: str) -> Response:
        session = self._session(request, accepted=True)
        service = self._container.traces
        if service is None:
            raise PublicApiError(ApiErrorCode.service_unavailable)
        try:
            run_id = UUID(query_id)
        except ValueError:
            raise PublicApiError(ApiErrorCode.not_found) from None
        view = service.detail(session, run_id)
        if view is None:
            raise PublicApiError(ApiErrorCode.not_found)
        return _respond(wt.TraceDetailResponse(meta=_meta(request), data=tm.detail(view)))

    def _answer(
        self, session: SessionRecord, run_id: UUID, requested_ids: Sequence[UUID], envelope: Any
    ) -> wr.ResearchAnswer:
        public = self.public
        chunk_ids = [c.chunk_id for c in envelope.citations if c.chunk_id is not None]
        section_by_chunk = public.chunk_sections(chunk_ids)
        citations: list[wr.Citation] = []
        labels: dict[int, str] = {}
        for item in envelope.citations:
            mapped = m.citation(item, section_by_chunk)
            if mapped is None:
                continue
            citations.append(mapped)
            labels[item.citation_no] = mapped.label
        issuer_ids = {r.issuer_id for r in envelope.calculations} | {w.issuer_id for w in envelope.warnings if w.issuer_id}
        names: dict[UUID, tuple[str, str]] = {}
        for issuer_id in issuer_ids:
            try:
                entry = public.entry(issuer_id)
            except CIIError:
                continue
            names[issuer_id] = (entry.issuer.cik, entry.issuer.name)
        cik_by_issuer = {k: v[0] for k, v in names.items()}
        definitions = self._definitions()
        calculations = [
            m.calculation_result(r, definitions[r.metric_id], cik=names[r.issuer_id][0], issuer_name=names[r.issuer_id][1], cik_by_issuer=cik_by_issuer)
            for r in envelope.calculations
            if r.issuer_id in names and r.metric_id in definitions
        ]
        # One key per engine result: the agent's deterministic engine line starts with
        # "<metric>, <issuer>, <period>:". Keying by the metric label alone collided when an answer
        # had the same metric for two periods (FY2024 and FY2025 revenue), and both lines then
        # pointed at the last calculation.
        calculation_ids = {
            f"{result_label(r, definitions[r.metric_id].label)}, {names[r.issuer_id][1]}, {r.period_label}:": str(r.calc_id)
            for r in envelope.calculations
            if r.issuer_id in names and r.metric_id in definitions
        }
        calculation_by_citation = {
            item.citation_no: str(item.calc_id) for item in envelope.citations if item.calc_id is not None
        }
        blocks, notes = m.answer_blocks(
            envelope, labels, calculation_ids, cik_by_issuer, calculation_by_citation=calculation_by_citation
        )
        requested = list(self._memo.get(run_id) or ())
        if not requested:
            for issuer_id in requested_ids:
                try:
                    requested.append(public.entry(issuer_id).issuer.cik)
                except CIIError:
                    continue
        summary = self._container.research.scope_of(session, run_id)
        effective = [ref.cik for ref in summary.scope] if summary is not None else []
        known: dict[str, CatalogueEntry] = {}
        for cik in set(requested) | set(effective):
            try:
                known[cik] = public.entry(issuer_id_for(cik))
            except CIIError:
                continue
        context = m.context(
            cap=INDUSTRY_SCOPE_MAX_ISSUERS,
            requested=requested,
            effective=effective,
            names={c: e.issuer.name for c, e in known.items()},
            ready={c: public.research_ready(e) for c, e in known.items()},
            known=set(known),
        )
        outcome = m.outcome(envelope, citations)
        return wr.ResearchAnswer(
            query_id=str(run_id),
            outcome=outcome,
            headline=None,
            blocks=blocks,
            citations=citations,
            calculations=calculations,
            warnings=[m.data_warning(w, cik_by_issuer) for w in envelope.warnings]
            + [m.note("POLICY_NOTE", text, severity="info") for text in notes],
            context=context,
            freshness=[m.freshness(f) for f in envelope.freshness],
            abstention=m.abstention(envelope) if outcome in ("abstained", "refused") else None,
            follow_ups=[],
            generated_at=_now(),
            trace_id=m.safe_trace_id(envelope.trace_id, str(run_id)),
            disclaimer=m.clip(envelope.disclaimer, 200) or "Factual analysis of SEC filings. Not investment advice.",
            interpretation_notice=m.interpretation_notice(blocks),
        )

    # --- document -------------------------------------------------------------------------------

    @staticmethod
    def openapi() -> Response:
        return JSONResponse(build_document())


def _handle_public_error(request: Request, exc: PublicApiError) -> Response:
    details: dict[str, JsonScalar] | None = {"field": exc.field} if exc.field else None
    return api_error_response(exc.code, request_id=request_id_of(request.scope), details=details)


def is_public_path(path: str) -> bool:
    return path == PUBLIC_PREFIX or path.startswith(PUBLIC_PREFIX + "/")


def public_session_error(request: Request, exc: SessionAccessError) -> Response:
    code = ApiErrorCode.advisory_required if exc.reason == "advisory_not_accepted" else ApiErrorCode.session_expired
    return api_error_response(code, request_id=request_id_of(request.scope))


def register_public_routes(app: FastAPI, container: ServiceContainer) -> PublicApi:
    """Mount every operation of ``api_contract.routes.OPERATIONS`` under ``/api/v1``."""
    api = PublicApi(container)

    @app.exception_handler(PublicApiError)
    async def _public_error(request: Request, exc: PublicApiError) -> Response:
        return _handle_public_error(request, exc)

    def run(fn: Callable[..., Response], *args: Any) -> Any:
        return run_in_threadpool(fn, *args)

    base = PUBLIC_PREFIX
    kw: dict[str, Any] = {"include_in_schema": False}

    @app.get(f"{base}/health", **kw)
    async def get_health(request: Request) -> Response:
        return api.health(request)

    @app.get(f"{base}/capabilities", **kw)
    async def get_capabilities(request: Request) -> Response:
        return await run(api.capabilities, request)

    @app.get(f"{base}/system/status", **kw)
    async def get_system_status(request: Request) -> Response:
        return await run(api.system_status, request)

    @app.get(f"{base}/dashboard", **kw)
    async def get_dashboard(request: Request) -> Response:
        return await run(api.dashboard, request)

    @app.get(f"{base}/advisory", **kw)
    async def get_advisory(request: Request) -> Response:
        return await run(api.advisory, request)

    @app.post(f"{base}/sessions", **kw)
    async def create_session(request: Request) -> Response:
        body = await _parse_body(ws.SessionCreateRequest, request)
        return await run(api.create_session, request, body)

    @app.post(f"{base}/sessions/current/advisory-acceptance", **kw)
    async def accept_advisory(request: Request) -> Response:
        body = await _parse_body(ws.AdvisoryAcceptanceRequest, request)
        return await run(api.accept_advisory, request, body)

    @app.get(f"{base}/issuers", **kw)
    async def list_issuers(request: Request) -> Response:
        query = _parse_query(wi.IssuerFilters, request)
        return await run(api.list_issuers, request, query)

    @app.get(f"{base}/issuers/facets", **kw)  # literal: registered before /issuers/{cik}
    async def get_facets(request: Request) -> Response:
        return await run(api.facets, request)

    @app.get(f"{base}/issuers/{{cik}}", **kw)
    async def get_issuer(request: Request, cik: str) -> Response:
        return await run(api.issuer, request, cik)

    @app.get(f"{base}/filings", **kw)
    async def list_filings(request: Request) -> Response:
        query = _parse_query(wf.FilingFilters, request)
        return await run(api.list_filings, request, query)

    @app.get(f"{base}/filings/{{cik}}/{{accession}}", **kw)
    async def get_filing(request: Request, cik: str, accession: str) -> Response:
        return await run(api.filing, request, cik, accession)

    @app.get(f"{base}/filings/{{cik}}/{{accession}}/sections/{{section_id}}", **kw)
    async def get_section(request: Request, cik: str, accession: str, section_id: str) -> Response:
        return await run(api.section, request, cik, accession, section_id)

    @app.get(f"{base}/metrics", **kw)
    async def list_metrics(request: Request) -> Response:
        return await run(api.metrics, request)

    @app.post(f"{base}/analysis/comparison", **kw)
    async def compare(request: Request) -> Response:
        body = await _parse_body(wa.ComparisonRequest, request)
        return await run(api.compare, request, body)

    @app.post(f"{base}/analysis/series", **kw)
    async def series(request: Request) -> Response:
        body = await _parse_body(wa.SeriesRequest, request)
        return await run(api.series, request, body)

    @app.post(f"{base}/research/queries", **kw)
    async def submit(request: Request) -> Response:
        body = await _parse_body(wr.ResearchRequest, request)
        return await run(api.submit, request, body)

    @app.get(f"{base}/research/queries/{{query_id}}", **kw)
    async def poll(request: Request, query_id: str) -> Response:
        return await run(api.poll, request, query_id)

    @app.get(f"{base}/traces", **kw)
    async def list_traces(request: Request) -> Response:
        return await run(api.traces, request)

    @app.get(f"{base}/traces/{{query_id}}", **kw)
    async def get_trace(request: Request, query_id: str) -> Response:
        return await run(api.trace, request, query_id)

    if container.expose_docs:

        @app.get(f"{base}/openapi.json", **kw)
        async def openapi() -> Response:
            return api.openapi()

    return api


SERVED_OPERATIONS: Mapping[str, tuple[str, str]] = {op.operation_id: (op.method, op.path) for op in BY_ID.values()}

__all__ = [
    "HEALTH_PATH",
    "PUBLIC_PREFIX",
    "SERVED_OPERATIONS",
    "PublicApi",
    "PublicApiError",
    "is_public_path",
    "public_session_error",
    "register_public_routes",
]
