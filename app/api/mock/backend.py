"""``MockBackend`` — a complete in-process implementation of the API v1 contract over synthetic fixtures.

It answers every documented operation, enforces the same session/advisory/rate-limit rules the real backend is
specified to enforce, and can inject faults, so the whole UI journey — including error states — runs without a
server. Every response is labelled ``provenance = demo_fixture``. It never opens a network connection.

Fault injection (tests and manual demos):

* ``faults={"listIssuers": lambda: ApiTimeoutError(...)}`` makes that operation fail.
* A question containing ``[demo-error]`` finishes as a failed run, ``[demo-rate-limit]`` is rate-limited and
  ``[demo-slow]`` never finishes (to exercise the UI's polling deadline).
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel

from api_contract.models import (
    Advisory,
    AdvisoryAcceptance,
    Capabilities,
    CatalogueFacets,
    Classification,
    ComparisonColumn,
    ComparisonResult,
    ComponentHealth,
    Consistency,
    DashboardSummary,
    DataWarning,
    EligibilityDecision,
    ErrorBody,
    FacetValue,
    FinancialSeries,
    FormAvailability,
    FormCode,
    Health,
    IssuerDetail,
    IssuerFilters,
    IssuerPageData,
    MetricCatalogue,
    MetricSeries,
    Provenance,
    RateLimit,
    ResponseMeta,
    SeriesPoint,
    Session,
    SourceReference,
    SystemStatus,
)
from api_contract.models.analysis import ComparisonRequest, SeriesRequest
from api_contract.models.common import available, unavailable
from api_contract.models.filings import (
    ArtifactView,
    FilingDetail,
    FilingFilters,
    FilingPageData,
    FilingSummary,
    ProcessingStage,
    SectionExcerpt,
    SectionView,
    StageState,
    XbrlSummary,
)
from api_contract.models.issuers import (
    CompanyFactsCoverage,
    ConceptCoverage,
    DataQuality,
    FormerName,
    QualityIssue,
    SicObservation,
)
from api_contract.models.research import (
    FormOption,
    ProgressStep,
    QueryAccepted,
    QueryState,
    QueryStatus,
    ResearchMode,
    ResearchRequest,
    ServiceLimits,
    SuggestedQuestion,
)
from api_contract.models.system import (
    AdvisorySection,
    CatalogueCounts,
    ComponentReadiness,
    DailyCount,
    DataProcessor,
    EmbeddingReadiness,
    FailureSummary,
    FormCoverage,
    IndexReadiness,
    IngestionActivity,
    JobSummary,
    RefreshTimes,
    ResearchActivity,
)
from api_contract.models.traces import (
    TraceAggregate,
    TraceDetail,
    TraceNodeStat,
    TraceOverview,
    TraceRunSummary,
    TraceSpan,
    TraceTokenUse,
    TraceToolCall,
)
from api_contract.routes import API_VERSION, Operation
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiSessionExpiredError,
    ApiValidationError,
)

from . import data as d
from . import finance as fin
from . import research as rs

ADVISORY_VERSION = "2026-11-draft-1"
STEPS = (("scope", "Checking scope"), ("plan", "Planning"), ("retrieve", "Retrieving evidence"),
         ("calculate", "Calculating"), ("write", "Writing"), ("verify", "Verifying citations"))
SECTION_TEXT = {
    "item_1": "Synthetic demonstration text. {name} describes its business, products, customers and the regulatory framework in which it operates. This passage is fictional and exists only to exercise the filing explorer.",
    "item_1a": "Synthetic demonstration text. {name} discusses risks including raw-material and energy-cost volatility, environmental liabilities, operational hazards and regulatory change. This passage is fictional.",
    "item_3": "Synthetic demonstration text. {name} describes legal proceedings arising in the ordinary course of business. This passage is fictional.",
    "item_7": "Synthetic demonstration text. {name} discusses results of operations, liquidity and capital resources. This passage is fictional.",
    "item_8": "Synthetic demonstration text. Consolidated financial statements and notes for {name}. This passage is fictional.",
}
SECTION_LABELS = {
    "item_1": "Item 1 — Business",
    "item_1a": "Item 1A — Risk Factors",
    "item_3": "Item 3 — Legal Proceedings",
    "item_7": "Item 7 — MD&A",
    "item_8": "Item 8 — Financial Statements",
}


class MockBackend:
    mode = "mock"

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        queries_per_minute: int | None = None,
        questions_per_hour: int | None = None,
        progress_polls: int = 3,
        session_ttl: timedelta = timedelta(hours=2),
        faults: Mapping[str, Callable[[], ApiError]] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        # The real backend limits research questions per fixed one-hour window (20 by default,
        # ``CII_API_SESSION_QUESTIONS_PER_HOUR``); the mock does the same unless a test asks for the
        # short per-minute window it was originally built with.
        if queries_per_minute is not None and questions_per_hour is not None:
            raise ValueError("give queries_per_minute or questions_per_hour, not both")
        if queries_per_minute is not None:
            self._rate_limit, self._rate_window_s = queries_per_minute, 60
        else:
            self._rate_limit, self._rate_window_s = (questions_per_hour or 20), 3600
        self._progress_polls = progress_polls
        self._session_ttl = session_ttl
        self._faults = dict(faults or {})
        self._counter = 0
        self._sessions: dict[str, dict[str, Any]] = {}
        self._queries: dict[str, dict[str, Any]] = {}
        self._submissions: dict[str, deque[datetime]] = {}

    def close(self) -> None:
        return None

    def _limits(self) -> ServiceLimits:
        per_hour = round(self._rate_limit * 3600 / self._rate_window_s)
        return ServiceLimits(
            queries_per_minute=max(1, round(self._rate_limit * 60 / self._rate_window_s)),
            queries_per_hour=max(1, per_hour),
            concurrent_queries=1,
        )

    # ------------------------------------------------------------------------------------------ dispatch
    def execute(
        self,
        op: Operation,
        *,
        path_params: Mapping[str, str] | None = None,
        query: BaseModel | None = None,
        body: BaseModel | None = None,
        session_id: str | None = None,
    ) -> BaseModel:
        fault = self._faults.get(op.operation_id)
        if fault is not None:
            raise fault()
        self._counter += 1
        handler = getattr(self, f"_h_{op.operation_id}")
        data, status_meta = handler(path_params or {}, query, body, session_id)
        # Round-trip through the wire format so the mock can never return something the contract forbids.
        return op.response.model_validate(
            {"meta": self._meta(**status_meta).model_dump(mode="json"), "data": data.model_dump(mode="json")}
        )

    def _meta(self, *, rate: RateLimit | None = None) -> ResponseMeta:
        now = self._clock()
        return ResponseMeta(
            api_version=API_VERSION, request_id=f"mock-req-{self._counter:08d}", provenance=Provenance.DEMO_FIXTURE,
            generated_at=now, as_of=d.REFERENCE_TS, notice=d.DEMO_NOTICE, rate_limit=rate,
        )

    # ------------------------------------------------------------------------------------------ system
    def _h_getHealth(self, p, q, b, s):  # type: ignore[no-untyped-def]
        return Health(status="ok", api_version=API_VERSION, server_time=self._clock()), {}

    def _h_getCapabilities(self, p, q, b, s):  # type: ignore[no-untyped-def]
        return Capabilities(
            api_version=API_VERSION, service_mode="demo_fixture", max_research_ready_issuers=12, max_selected_issuers=5,
            question_max_chars=2000, conversation_context=False,
            filing_forms=[FormOption(code=FormCode.F_10K, label="10-K annual report"),
                          FormOption(code=FormCode.F_10Q, label="10-Q quarterly report"),
                          FormOption(code=FormCode.F_8K, label="8-K current report")],
            research_modes=[
                ResearchMode(id="standard", label="Standard", description="Retrieval over filing text with citations."),
                ResearchMode(id="financial", label="Financial facts", description="Prefer XBRL-derived calculations."),
                ResearchMode(id="deep", label="Deep comparison", description="Multi-step cross-issuer analysis.",
                             available=False, unavailable_reason="Not enabled in the demo backend."),
            ],
            suggested_questions=[SuggestedQuestion(id=i, text=t, category=c, needs_selection=n) for i, t, c, n in rs.SUGGESTED],
            limits=self._limits(),
            advisory_version=ADVISORY_VERSION,
        ), {}

    def _components(self) -> list[ComponentHealth]:
        now = self._clock()
        return [
            ComponentHealth(id="api", label="CII API", state="ok", checked_at=now, latency_ms=4, detail="Mock backend (in-process)."),
            ComponentHealth(id="sec_edgar", label="SEC EDGAR", state="ok", checked_at=now - timedelta(minutes=3), latency_ms=212),
            ComponentHealth(id="iit_chat", label="Chat model (Qwen3-8B)", state="degraded", checked_at=now - timedelta(minutes=1),
                            latency_ms=1840, detail="One active request per key; requests queue."),
            ComponentHealth(id="iit_embeddings", label="Embeddings (bge-small-en-v1.5)", state="ok", checked_at=now - timedelta(minutes=1), latency_ms=96),
            ComponentHealth(id="qdrant", label="Vector index", state="unknown", detail="Live read-back has not been authorised in demo mode."),
            ComponentHealth(id="postgres", label="Database", state="ok", checked_at=now - timedelta(minutes=2), latency_ms=11),
            ComponentHealth(id="object_storage", label="Object storage", state="unknown", detail="Not checked in demo mode."),
        ]

    def _ingestion(self) -> IngestionActivity:
        now = self._clock()
        recent = [
            JobSummary(job_id="mock-job-000006", kind="index_build", status="running", started_at=now - timedelta(minutes=14)),
            JobSummary(job_id="mock-job-000005", kind="filing_ingest", status="failed", cik=d.SEEDS[18].cik,
                       accession=d.filings_for(d.SEEDS[18].cik)[0].accession, started_at=now - timedelta(hours=3),
                       finished_at=now - timedelta(hours=3) + timedelta(minutes=2), error_code="PARSE_SECTION_LOW_CONFIDENCE",
                       message="Section boundaries detected with low confidence."),
            JobSummary(job_id="mock-job-000004", kind="availability_check", status="succeeded", started_at=now - timedelta(hours=5),
                       finished_at=now - timedelta(hours=5) + timedelta(minutes=9)),
            JobSummary(job_id="mock-job-000003", kind="xbrl_extract", status="succeeded", started_at=now - timedelta(hours=7),
                       finished_at=now - timedelta(hours=7) + timedelta(minutes=4)),
            JobSummary(job_id="mock-job-000002", kind="catalogue_refresh", status="succeeded", started_at=now - timedelta(hours=26),
                       finished_at=now - timedelta(hours=26) + timedelta(minutes=18)),
            JobSummary(job_id="mock-job-000001", kind="filing_ingest", status="queued"),
        ]
        return IngestionActivity(last_activity_at=now - timedelta(minutes=14), running=available(1), queued=available(1),
                                 failed_24h=available(1), recent=recent)

    def _h_getSystemStatus(self, p, q, b, s):  # type: ignore[no-untyped-def]
        now = self._clock()
        failures = [FailureSummary(occurred_at=now - timedelta(hours=3), stage="parse", cik=d.SEEDS[18].cik,
                                   accession=d.filings_for(d.SEEDS[18].cik)[0].accession,
                                   error_code="PARSE_SECTION_LOW_CONFIDENCE", message="Section boundaries detected with low confidence.")]
        return SystemStatus(
            overall="degraded", checked_at=now,
            refresh=RefreshTimes(catalogue_at=now - timedelta(hours=26), availability_at=now - timedelta(hours=5),
                                 ingestion_at=now - timedelta(minutes=14), sec_probe_at=now - timedelta(minutes=3)),
            components=self._components(), ingestion=self._ingestion(), failures=failures,
            embeddings=EmbeddingReadiness(ready=True, model="BAAI/bge-small-en-v1.5", dimensions=384,
                                          chunks_embedded=available(18420), chunks_total=available(18420)),
            index=IndexReadiness(ready=False, schema_version=None, points=unavailable("Index read-back has not been run."),
                                 detail="Collection schema v2.0.0 is proposed and not yet approved."),
            retrieval=ComponentReadiness(ready=True, detail="Demo fixture answers only; no live retrieval."),
            limits=self._limits(),
        ), {}

    def _h_getDashboard(self, p, q, b, s):  # type: ignore[no-untyped-def]
        issuers = d.all_issuer_summaries()
        now = self._clock()
        by_tier = {t: sum(1 for i in issuers if i.availability_tier.value == t) for t in "ABC"}
        recs = d.all_filings()
        cutoff = d.REFERENCE_DATE - timedelta(days=365)
        coverage = []
        for form in (FormCode.F_10K, FormCode.F_10Q, FormCode.F_8K):
            rows = [r for r in recs if r.form == form and r.filing_date >= cutoff]
            coverage.append(FormCoverage(
                form=form, filings_tracked=available(len(rows)),
                filings_indexed=available(sum(1 for r in rows if d.processing_state(r) == "complete")),
                issuers_with_filing=available(len({r.seed.cik for r in rows})),
            ))
        latest = [self._filing_summary(r) for r in recs[:8]]
        eligible = {
            i.cik for i in issuers
            if i.classification != Classification.REVIEW_REQUIRED and i.availability_tier.value in ("A", "B")
        }
        parsed = {r.seed.cik for r in recs if d.processing_state(r) in ("complete", "partial")}
        activity = ResearchActivity(
            window_days=7, queries=available(143), answered=available(97), abstained=available(31), refused=available(15),
            failed=unavailable("Failure counts are not instrumented yet."),
            by_day=[DailyCount(day=d.REFERENCE_DATE - timedelta(days=6 - n), count=14 + (n * 7) % 19) for n in range(7)],
        )
        return DashboardSummary(
            catalogue=CatalogueCounts(
                total_discovered=available(len(issuers)), research_ready=available(sum(1 for i in issuers if i.research_ready)),
                partial=available(by_tier["B"]), unavailable=available(by_tier["C"]),
                review_required=available(sum(1 for i in issuers if i.classification == Classification.REVIEW_REQUIRED)),
                last_refresh_at=now - timedelta(hours=26),
                eligible=available(len(eligible)), ingested=available(len(eligible & parsed)),
                searchable=available(sum(1 for i in issuers if i.cik in eligible and i.research_ready))),
            coverage=coverage, ingestion=self._ingestion(), latest_filings=latest, research_activity=activity,
            health=self._components(),
        ), {}

    def _h_getAdvisory(self, p, q, b, s):  # type: ignore[no-untyped-def]
        return Advisory(
            version=ADVISORY_VERSION, status="draft", title="Before you ask a question",
            summary="CII answers questions about public SEC filings of US chemical companies. Please read how your questions are handled.",
            sections=[
                AdvisorySection(heading="What CII is for", body="CII provides factual analysis of public SEC filings with citations. "
                                "It does not give buy, sell or hold recommendations, price targets, legal opinions or personalised investment advice."),
                AdvisorySection(heading="Do not submit sensitive information", body="Do not enter personal, confidential or sensitive "
                                "information, passwords, API keys or other secrets. Your question text is sent to an external inference service to produce the answer."),
                AdvisorySection(heading="Anonymous use, limits and logging", body="No account is needed. Requests are rate limited per anonymous session. "
                                "Network infrastructure may process IP addresses and request metadata. Retention periods are still being documented.",
                                bullets=["Anonymous does not mean no data is processed.",
                                         "This notice is a draft until logging and retention behaviour has been verified."]),
            ],
            processors=[
                DataProcessor(name="IIT inference service", role="Generates answers (Qwen3-8B) and text embeddings (bge-small-en-v1.5).",
                              receives="Your question text, the selected companies and short excerpts of public filings."),
                DataProcessor(name="Qdrant Cloud", role="Stores and searches the rebuildable retrieval index.",
                              receives="An embedding vector derived from your question and filter values."),
                DataProcessor(name="Supabase", role="Stores canonical metadata, workflow state and original filing copies.",
                              receives="Service state and public filing data. Visitor retention is not yet documented."),
            ],
            collected_data=["Question text and selected companies for the current request",
                            "An anonymous session identifier and request counters used for rate limiting",
                            "Technical request metadata handled by network infrastructure (for example IP address and timestamps)"],
            retention=None, retention_verified=False,
            acceptance_label="I have read this notice and accept how my questions are processed.",
        ), {}

    # ------------------------------------------------------------------------------------------ session
    def _h_createSession(self, p, q, b, s):  # type: ignore[no-untyped-def]
        now = self._clock()
        sid = f"sess-{d.digest('session', self._counter, now.isoformat()) % 10**12:012d}"
        self._sessions[sid] = {"created": now, "expires": now + self._session_ttl, "accepted": None}
        return Session(session_id=sid, created_at=now, expires_at=now + self._session_ttl, advisory_version=ADVISORY_VERSION,
                       limits=self._limits()), {}

    def _session(self, session_id: str | None) -> dict[str, Any]:
        sess = self._sessions.get(session_id or "")
        if sess is None or sess["expires"] <= self._clock():
            raise ApiSessionExpiredError("Your anonymous session expired.", code="SESSION_EXPIRED", status=410)
        return sess

    def _h_acceptAdvisory(self, p, q, b, s):  # type: ignore[no-untyped-def]
        sess = self._session(s)  # the X-CII-Session header (ADR-0018), never a path parameter
        if b.advisory_version != ADVISORY_VERSION:
            raise ApiValidationError("That advisory version is no longer current.", code="ADVISORY_VERSION_MISMATCH", status=400)
        sess["accepted"] = b.advisory_version
        return AdvisoryAcceptance(accepted_at=self._clock(), advisory_version=b.advisory_version), {}

    # ------------------------------------------------------------------------------------------ catalogue
    def _h_listIssuers(self, p, q: IssuerFilters, b, s):  # type: ignore[no-untyped-def]
        rows = list(d.all_issuer_summaries())
        if q.q:
            needle = q.q.strip().lower()
            rows = [i for i in rows if needle in i.name.lower() or needle in i.cik or any(needle in t.ticker.lower() for t in i.tickers)
                    or any(needle in fn[0].lower() for fn in [d.FORMER_NAMES.get(int(i.cik) - d.CIK_BASE, ("",))])]
        if q.classification:
            rows = [i for i in rows if i.classification in q.classification]
        if q.domicile != "all":
            rows = [i for i in rows if i.domicile.us_domiciled == (q.domicile == "us")]
        if q.research_ready is not None:
            rows = [i for i in rows if i.research_ready == q.research_ready]
        if q.availability_tier:
            rows = [i for i in rows if i.availability_tier in q.availability_tier]
        if q.business_category:
            rows = [i for i in rows if i.business_category in q.business_category]
        if q.sic:
            rows = [i for i in rows if i.sic in q.sic]
        if q.has_form:
            rows = [i for i in rows if all(i.filing_counts_365d.get(f.value, 0) > 0 for f in q.has_form)]
        try:
            offset = int(q.cursor or 0)
        except ValueError as exc:
            raise ApiValidationError("Invalid cursor.", code="INVALID_CURSOR", status=400) from exc
        page = rows[offset: offset + q.limit]
        nxt = str(offset + q.limit) if offset + q.limit < len(rows) else None
        return IssuerPageData(items=page, total=len(rows), next_cursor=nxt, snapshot_at=d.REFERENCE_TS), {}

    def _h_getCatalogueFacets(self, p, q, b, s):  # type: ignore[no-untyped-def]
        rows = d.all_issuer_summaries()

        def count(key: Callable[[Any], str], label: Callable[[str], str] = lambda v: v) -> list[FacetValue]:
            tally: dict[str, int] = {}
            for i in rows:
                tally[key(i)] = tally.get(key(i), 0) + 1
            return [FacetValue(value=v, label=label(v), count=n) for v, n in sorted(tally.items())]

        sic_names = {i.sic: i.sic_description for i in rows}
        return CatalogueFacets(
            business_categories=count(lambda i: i.business_category),
            sic_codes=count(lambda i: i.sic, lambda v: f"{v} · {sic_names[v]}"),
            classifications=count(lambda i: i.classification.value, lambda v: v.replace("_", " ").title()),
            availability_tiers=count(lambda i: i.availability_tier.value, lambda v: {"A": "A · Ready", "B": "B · Partial", "C": "C · Unavailable"}[v]),
        ), {}

    def _seed(self, cik: str) -> d.Seed:
        seed = d.BY_CIK.get(cik)
        if seed is None:
            raise ApiNotFoundError("No issuer with that CIK is in the catalogue.", code="NOT_FOUND", status=404)
        return seed

    def _h_getIssuer(self, p, q, b, s):  # type: ignore[no-untyped-def]
        seed = self._seed(p["cik"])
        base = d.issuer_summary(seed)
        recs = d.filings_for(seed.cik)
        cutoff = d.REFERENCE_DATE - timedelta(days=365)
        forms = []
        for form in (FormCode.F_10K, FormCode.F_10Q, FormCode.F_8K):
            rows = [r for r in recs if r.form == form]
            recent = [r for r in rows if r.filing_date >= cutoff]
            forms.append(FormAvailability(form=form, count_365d=len(recent), latest_filing_date=rows[0].filing_date if rows else None,
                                          latest_accession=rows[0].accession if rows else None,
                                          status="none_expected" if form == FormCode.F_8K else ("current" if recent else "unknown")))
        concepts = ["Revenue", "Cost of revenue", "Gross profit", "Operating income", "Net income", "Total assets", "Total debt",
                    "Cash and equivalents", "Operating cash flow", "Capital expenditure"]
        present_n = len(concepts) if seed.tier == d.A else (len(concepts) - 3 if seed.tier == d.B else 0)
        facts_status = "available" if seed.tier == d.A else ("partial" if seed.tier == d.B else "missing")
        latest_fy = d.latest_fiscal_year(seed)
        fn = d.FORMER_NAMES.get(seed.idx)
        issues = []
        if seed.tier == d.B:
            issues.append(QualityIssue(code="PARTIAL_TIER", severity="caution", message="Some forms, periods or concepts are missing."))
        if seed.readiness != d.IDX:
            issues.append(QualityIssue(code="NOT_INDEXED", severity="caution", message="Filings are not yet indexed for research."))
        refs = [SourceReference(label="Demo fixture — no SEC links are provided for synthetic issuers", kind="other", url=None)]
        detail = IssuerDetail(
            **base.model_dump(),
            former_names=[FormerName(name=fn[0], from_date=fn[1], to_date=fn[2])] if fn else [],
            business_description=f"{seed.name.split(' (')[0]} is a fictional {seed.category.lower()} producer used to demonstrate the CII interface. "
                                 "This description is synthetic and is not taken from any SEC filing.",
            business_description_source="Synthetic fixture (not a filing)",
            sic_observations=[SicObservation(sic=seed.sic, description=seed.sic_desc, source="Synthetic fixture", observed_on=date(2026, 1, 15))],
            eligibility=EligibilityDecision(
                classification=seed.classification, basis="rule", rules_version="demo-rules-1",
                rationale=(f"SIC {seed.sic} ({seed.sic_desc}) falls in the core chemical range 2800–2899 and outside the excluded pharmaceutical codes 2833–2836."
                           if seed.classification == Classification.CORE else
                           f"SIC {seed.sic} is adjacent to the core chemical universe after business-description review."
                           if seed.classification == Classification.ADJACENT else
                           "Industry classification is ambiguous and awaits review; the issuer is kept out of the default selectable list."),
                reason_codes=["SIC_IN_RANGE"] if seed.classification != Classification.REVIEW_REQUIRED else ["CLASSIFICATION_AMBIGUOUS"],
                decided_at=d.REFERENCE_TS - timedelta(days=40)),
            filer_category="Large accelerated filer" if seed.rev_m > 3000 else "Accelerated filer",
            fiscal_year_end=f"{seed.fye_month:02d}{30 if seed.fye_month != 12 else 31}",
            form_availability=forms,
            latest_reporting_period=d.period_ref(seed, latest_fy) if recs else None,
            company_facts=CompanyFactsCoverage(
                status=facts_status, concepts_required=len(concepts), concepts_present=present_n,
                last_fetched_at=d.REFERENCE_TS - timedelta(hours=6) if present_n else None,
                concepts=[ConceptCoverage(concept=c, present=i < present_n, tag_used="us-gaap:…" if i < present_n else None,
                                          latest_period_end=d.fy_end(seed, latest_fy) if i < present_n else None)
                          for i, c in enumerate(concepts)]),
            data_quality=DataQuality(
                ingestion_status={"indexed": "complete", "facts_only": "partial", "metadata_only": "partial", "not_available": "not_started"}[seed.readiness.value],  # type: ignore[arg-type]
                last_ingestion_at=d.REFERENCE_TS - timedelta(hours=9) if recs else None,
                indexed_filings=sum(1 for r in recs if d.processing_state(r) == "complete"), total_tracked_filings=len(recs), issues=issues),
            source_references=refs,
        )
        return detail, {}

    # ------------------------------------------------------------------------------------------ filings
    def _filing_summary(self, r: d.FilingRecord) -> FilingSummary:
        return FilingSummary(cik=r.seed.cik, issuer_name=r.seed.name, accession=r.accession, form=r.form, filing_date=r.filing_date,
                             period_of_report=r.period, primary_document=r.primary_document, is_amendment=False, items=list(r.items),
                             sec_document_url=None, sec_index_url=None, processing=d.processing_state(r))  # type: ignore[arg-type]

    def _h_listFilings(self, p, q: FilingFilters, b, s):  # type: ignore[no-untyped-def]
        rows = list(d.all_filings())
        if q.cik:
            rows = [r for r in rows if r.seed.cik in q.cik]
        if q.form:
            rows = [r for r in rows if r.form in q.form]
        if q.filed_from:
            rows = [r for r in rows if r.filing_date >= q.filed_from]
        if q.filed_to:
            rows = [r for r in rows if r.filing_date <= q.filed_to]
        if q.processing:
            rows = [r for r in rows if d.processing_state(r) in q.processing]
        offset = int(q.cursor or 0) if (q.cursor or "0").isdigit() else 0
        page = rows[offset: offset + q.limit]
        nxt = str(offset + q.limit) if offset + q.limit < len(rows) else None
        return FilingPageData(items=[self._filing_summary(r) for r in page], total=len(rows), next_cursor=nxt), {}

    def _h_getFiling(self, p, q, b, s):  # type: ignore[no-untyped-def]
        self._seed(p["cik"])
        r = d.filing_by_accession(p["cik"], p["accession"])
        if r is None:
            raise ApiNotFoundError("No such filing for this issuer.", code="NOT_FOUND", status=404)
        state = d.processing_state(r)
        order = ("retrieved", "archived", "parsed", "xbrl_extracted", "chunked", "embedded", "indexed")
        done = {"complete": 7, "partial": 4, "in_progress": 5, "not_started": 1}[state]
        stages = []
        for n, stage in enumerate(order):
            if n < done:
                st = StageState.SUCCEEDED
            elif n == done and state == "in_progress":
                st = StageState.RUNNING
            else:
                st = StageState.PENDING if state != "partial" else StageState.SKIPPED
            stages.append(ProcessingStage(stage=stage, state=st, completed_at=d.REFERENCE_TS - timedelta(hours=9 - n) if st == StageState.SUCCEEDED else None))  # type: ignore[arg-type]
        is_periodic = r.form in (FormCode.F_10K, FormCode.F_10Q)
        sections = []
        if is_periodic and state in ("complete", "in_progress", "partial"):
            keys = ["item_1", "item_1a", "item_3", "item_7", "item_8"] if r.form == FormCode.F_10K else ["item_1a", "item_7", "item_8"]
            sections = [SectionView(section_id=k, label=SECTION_LABELS[k], item=k.replace("item_", "").upper(), chunk_count=8 + d.digest(r.accession, k) % 40,
                                    parse_confidence="low" if (k == "item_1a" and r.seed.idx == 19) else "high",
                                    locator=f"{r.accession}#{k}") for k in keys]
        artifacts = [ArtifactView(artifact_id=f"art-{d.digest(r.accession, 'p') % 10**8:08d}", kind="primary_document", document_name=r.primary_document,
                                  content_type="text/html", size_bytes=900_000 + d.digest(r.accession) % 2_000_000,
                                  sha256=d.artifact_sha(r.accession, r.primary_document), preserved=state != "not_started",
                                  retrieved_at=d.REFERENCE_TS - timedelta(hours=10), sec_url=None)]
        if r.form == FormCode.F_10K:
            artifacts.append(ArtifactView(artifact_id=f"art-{d.digest(r.accession, 'x') % 10**8:08d}", kind="xbrl_instance",
                                          document_name=r.primary_document.replace(".htm", "_htm.xml"), content_type="application/xml",
                                          size_bytes=2_400_000, sha256=d.artifact_sha(r.accession, "xbrl"), preserved=state != "not_started",
                                          retrieved_at=d.REFERENCE_TS - timedelta(hours=10)))
        summary = self._filing_summary(r)
        return FilingDetail(**summary.model_dump(), stages=stages, artifacts=artifacts, sections=sections,
                            xbrl=XbrlSummary(available=r.form != FormCode.F_8K and r.seed.tier != d.C, fact_count=1840 if r.form == FormCode.F_10K else 620,
                                             taxonomy="us-gaap-2025"),
                            chunk_count=sum(sc.chunk_count for sc in sections), index_ready=state == "complete"), {}

    def _h_getSectionExcerpt(self, p, q, b, s):  # type: ignore[no-untyped-def]
        self._seed(p["cik"])
        r = d.filing_by_accession(p["cik"], p["accession"])
        key = p["section_id"]
        if r is None or key not in SECTION_TEXT:
            raise ApiNotFoundError("That section is not available for this filing.", code="NOT_FOUND", status=404)
        text = SECTION_TEXT[key].format(name=r.seed.name.split(" (")[0])
        return SectionExcerpt(section_id=key, label=SECTION_LABELS[key], text=text, truncated=False,
                              locator=f"{r.accession}#{key}", chunk_ids=[f"chk-{d.digest(r.accession, key, n) % 10**6:06d}" for n in range(3)]), {}

    # ------------------------------------------------------------------------------------------ analysis
    def _h_listMetrics(self, p, q, b, s):  # type: ignore[no-untyped-def]
        return MetricCatalogue(metrics=list(fin.CATALOGUE)), {}

    def _metric_defs(self, ids: list[str]) -> list:
        unknown = [m for m in ids if m not in fin.BY_METRIC]
        if unknown:
            raise ApiValidationError(f"Unknown metric id: {unknown[0]}", code="CALC_UNKNOWN_METRIC", status=422)
        return [fin.BY_METRIC[m].defn for m in ids]

    def _h_compareIssuers(self, p, q, b: ComparisonRequest, s):  # type: ignore[no-untyped-def]
        defs = self._metric_defs(list(b.metric_ids))
        cols, cells, ends = [], [], {}
        currencies = set()
        for cik in b.ciks:
            seed = self._seed(cik)
            fy, quarter = fin.resolve_period(cik, b.period.basis, b.period.fiscal_year, b.period.as_of)
            pr = fin.period_end_for(cik, fy, quarter)
            ends[cik] = pr.end
            currencies.add(seed.currency)
            cols.append(ComparisonColumn(cik=cik, name=seed.name, ticker=seed.ticker, fiscal_year_end=f"{seed.fye_month:02d}{30 if seed.fye_month != 12 else 31}",
                                         period_end=pr.end))
            cells += [fin.compute_cell(cik, m.id, fy, quarter) for m in defs]
        spread = (max(ends.values()) - min(ends.values())).days
        aligned = spread <= 45
        notes: list[DataWarning] = []
        if not aligned:
            notes.append(DataWarning(code="NON_ALIGNED_FISCAL_PERIODS", message=(
                "Fiscal years end on different dates (" + ", ".join(sorted({e.isoformat() for e in ends.values()})) + "); comparison is approximate.")))
        currency_ok = len(currencies) == 1
        if not currency_ok:
            notes.append(DataWarning(code="NON_USD_UNITS", message="Values are not all reported in the same currency; no currency conversion is performed.",
                                  severity="critical"))
        if any(c.status == "not_computable" for c in cells):
            notes.append(DataWarning(code="FACTS_MISSING", severity="info", message="Some values are not available for the requested period and are left empty."))
        return ComparisonResult(
            metrics=defs, columns=cols, cells=cells,
            consistency=Consistency(periods_aligned=aligned, units_consistent=True, currency_consistent=currency_ok,
                                    comparable=currency_ok and spread <= 120, notes=notes)), {}

    def _h_getFinancialSeries(self, p, q, b: SeriesRequest, s):  # type: ignore[no-untyped-def]
        seed = self._seed(b.cik)
        defs = self._metric_defs(list(b.metric_ids))
        latest = d.latest_fiscal_year(seed)
        periods: list[tuple[int, int | None]] = []
        if b.frequency == "annual":
            periods = [(latest - n, None) for n in range(b.periods - 1, -1, -1)]
        else:
            fy, qn = fin.resolve_period(b.cik, "latest_quarter", None, None)
            qn = qn or 3
            seq = []
            for _ in range(b.periods):
                seq.append((fy, qn))
                qn -= 1
                if qn == 0:
                    qn, fy = 3, fy - 1
            periods = list(reversed(seq))
        series = []
        for m in defs:
            pts = []
            for fy, qn in periods:
                cell = fin.compute_cell(b.cik, m.id, fy, qn)
                pts.append(SeriesPoint(period=cell.period or d.period_ref(seed, fy, qn), status=cell.status, value=cell.value, unit=cell.unit,
                                       sources=cell.sources, warnings=cell.warnings, reason=cell.reason))
            series.append(MetricSeries(metric=m, points=pts))
        notes = [DataWarning(code="CALCULATED_NOT_ADJUSTED", severity="info", cik=b.cik,
                          message="Calculated from reported line items; this is not the issuer's adjusted (non-GAAP) figure.")]
        return FinancialSeries(cik=b.cik, issuer_name=seed.name, frequency=b.frequency, series=series, notes=notes), {}

    # ------------------------------------------------------------------------------------------ research
    def _check_visitor(self, session_id: str | None) -> dict[str, Any]:
        sess = self._session(session_id)
        if sess["accepted"] != ADVISORY_VERSION:
            raise ApiAdvisoryRequiredError("Please accept the visitor advisory first.", code="ADVISORY_REQUIRED", status=403)
        return sess

    def _rate(self, session_id: str) -> RateLimit:
        now = self._clock()
        window = self._submissions.setdefault(session_id, deque())
        while window and (now - window[0]) >= timedelta(seconds=self._rate_window_s):
            window.popleft()
        span = timedelta(seconds=self._rate_window_s)
        reset = (window[0] + span) if window else now + span
        return RateLimit(limit=self._rate_limit, remaining=max(0, self._rate_limit - len(window)), resets_at=reset)

    def _h_submitResearchQuery(self, p, q, b: ResearchRequest, s):  # type: ignore[no-untyped-def]
        self._check_visitor(s)
        assert s is not None
        rate = self._rate(s)
        if "[demo-rate-limit]" in b.question or rate.remaining <= 0:
            wait = max(1, math.ceil((rate.resets_at - self._clock()).total_seconds())) if rate.remaining <= 0 else 20
            raise ApiRateLimitedError("You are sending questions too quickly. Please wait before asking another.",
                                      code="SESSION_RATE_LIMITED", retry_after_seconds=wait, status=429)
        self._submissions[s].append(self._clock())
        qid = f"qry-{d.digest('q', s, self._counter) % 10**12:012d}"
        self._queries[qid] = {"session": s, "request": b, "polls": 0, "created": self._clock()}
        if len(self._queries) > 200:
            self._queries.pop(next(iter(self._queries)))
        accepted = QueryAccepted(query_id=qid, status=QueryStatus.QUEUED, poll_after_ms=200, deadline_seconds=120, queue_position=0)
        return accepted, {"rate": self._rate(s)}

    def _h_getResearchQuery(self, p, q, b, s):  # type: ignore[no-untyped-def]
        self._session(s)
        rec = self._queries.get(p["query_id"])
        if rec is None or rec["session"] != s:  # another visitor's query is simply not found (isolation)
            raise ApiNotFoundError("That research run was not found.", code="NOT_FOUND", status=404)
        rec["polls"] += 1
        n, total = rec["polls"], self._progress_polls
        now = self._clock()
        request: ResearchRequest = rec["request"]
        if "[demo-slow]" in request.question:
            return QueryState(query_id=p["query_id"], status=QueryStatus.RUNNING, updated_at=now, started_at=rec["created"],
                              steps=self._steps(2)), {}
        if n <= total:
            running = QueryStatus.QUEUED if n == 1 and total > 1 else QueryStatus.RUNNING
            return QueryState(query_id=p["query_id"], status=running, updated_at=now, started_at=rec["created"],
                              queue_position=0 if running == QueryStatus.QUEUED else None,
                              steps=self._steps(min(len(STEPS) - 1, n * 2))), {}
        if "[demo-error]" in request.question:
            return QueryState(query_id=p["query_id"], status=QueryStatus.FAILED, updated_at=now,
                              error=ErrorBody(code="LLM_TIMEOUT", message="The language model did not respond in time. Please try again.",
                                              retryable=True, request_id=f"mock-req-{self._counter:08d}")), {}
        answer = rs.build_answer(p["query_id"], request, now)
        return QueryState(query_id=p["query_id"], status=QueryStatus.COMPLETED, updated_at=now, started_at=rec["created"],
                          steps=self._steps(len(STEPS)), result=answer), {"rate": self._rate(s)}

    # --- trace dashboard (contract 1.4.0): synthetic demo traces of this mock session's queries ---------

    _MOCK_NODES = (
        ("ingress", 4, 0, ()), ("policy_gate", 1, 0, ()), ("planner", 12, 0, ()),
        ("executor", 900, 0, (("s1", "compare_metrics", 640), ("s2", "hybrid_retrieve", 230))),
        ("synthesizer", 4200, 1, ()), ("critic", 180, 0, (("c1", "validate_citations", 120),)), ("finalize", 3, 0, ()),
    )

    def _mock_trace(self, qid: str, rec: dict) -> tuple[TraceRunSummary, list[TraceSpan]]:  # type: ignore[type-arg]
        created = rec["created"]
        spans: list[TraceSpan] = []
        offset = 0
        for n, (node, ms, llm, tools) in enumerate(self._MOCK_NODES, start=1):
            spans.append(TraceSpan(
                span_id=f"{qid}:{n}", parent_span_id=qid, step_no=n, node=node, role=f"Demo span for {node}.",
                status="succeeded", started_at=created + timedelta(milliseconds=offset), offset_ms=offset, duration_ms=ms,
                llm_calls=llm, tool_calls=[TraceToolCall(call_id=c, tool=t, status="ok", duration_ms=d) for c, t, d in tools],
            ))
            offset += ms + 5
        summary = TraceRunSummary(
            trace_id=qid, created_at=created, completed_at=created + timedelta(milliseconds=offset), status="completed",
            intent="comparison", policy_decision="allow", plan_source="deterministic_fast_path", model_id="demo-model",
            step_count=len(spans), tool_call_count=3, latency_ms=offset, prompt_tokens=1200, completion_tokens=150,
            question=rec["request"].question, companies=list(rec["request"].selected_ciks or []),
        )
        return summary, spans

    def _h_listTraces(self, p, q, b, s):  # type: ignore[no-untyped-def]
        self._check_visitor(s)
        own = [(qid, rec) for qid, rec in self._queries.items() if rec["session"] == s]
        runs = [self._mock_trace(qid, rec)[0] for qid, rec in reversed(own)]
        aggregate = TraceAggregate(
            runs=len(runs), status_counts={"completed": len(runs)} if runs else {}, model_ids=["demo-model"] if runs else [],
            latency_p50_ms=runs[0].latency_ms if runs else None, latency_p95_ms=runs[0].latency_ms if runs else None,
            nodes=[TraceNodeStat(node=node, spans=len(runs), failed=0, mean_ms=ms, p95_ms=ms) for node, ms, _l, _t in self._MOCK_NODES] if runs else [],
        )
        return TraceOverview(runs=runs, aggregate=aggregate), {}

    def _h_getTrace(self, p, q, b, s):  # type: ignore[no-untyped-def]
        self._check_visitor(s)
        rec = self._queries.get(p["query_id"])
        if rec is None or rec["session"] != s:  # another visitor's run is simply not found (isolation)
            raise ApiNotFoundError("That trace was not found.", code="NOT_FOUND", status=404)
        summary, spans = self._mock_trace(p["query_id"], rec)
        return TraceDetail(
            summary=summary, graph_version="demo-graph", repair_count=0, spans=spans,
            tokens=[TraceTokenUse(stage="synthesis", calls=1, prompt_tokens=1200, completion_tokens=150)],
            critic_verdict="pass", answer_markdown="Demo answer (synthetic).",
        ), {}

    @staticmethod
    def _steps(done: int) -> list[ProgressStep]:
        out = []
        for n, (sid, label) in enumerate(STEPS):
            state = "done" if n < done else ("running" if n == done else "pending")
            out.append(ProgressStep(id=sid, label=label, state=state))  # type: ignore[arg-type]
        return out

