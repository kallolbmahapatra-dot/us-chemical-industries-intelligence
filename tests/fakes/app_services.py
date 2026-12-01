"""Fakes of the domain Protocols the facades use, for HTTP-layer tests.

They model only what the facades call and hold no domain logic. Real behaviour of each domain
module is tested in that module's own suite; these fakes let the HTTP layer be tested
independently of them.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from cii.app_services.sessions import InMemorySessionRepository, SessionRecord
from cii.contracts.agent import DISCLAIMER, AnswerEnvelope, ResearchRequest
from cii.contracts.app_views import (
    CatalogueSearch,
    IssuerProfile,
    Page,
    ProgressEvent,
    ProgressStage,
    QueryRunSummary,
)
from cii.contracts.availability import AvailabilityResult
from cii.contracts.calc import (
    CalculationRequest,
    CalculationResult,
    CalculationTrace,
    ComparisonRequest,
    ComparisonResult,
    MetricDefinition,
    RoundingRule,
)
from cii.contracts.enums import (
    BusinessCategory,
    CalcStatus,
    ErrorCode,
    ExchangeListingStatus,
    FactSelectionPolicy,
    IndustryClassification,
    PeriodBasis,
    PublishedTier,
    RunStatus,
    SecReportingStatus,
)
from cii.contracts.errors import CalculationError, ToolInputError
from cii.contracts.filing import Filing, FilingQuery, SourceArtifact
from cii.contracts.ids import issuer_id_for, sha256_hex
from cii.contracts.issuer import CatalogueEntry, IssuerRef

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
DOW_CIK = "0001751788"
LYB_CIK = "0001489393"


def catalogue_entry(cik: str, name: str, *, selectable: bool = True) -> CatalogueEntry:
    return CatalogueEntry(
        issuer=IssuerRef(issuer_id=issuer_id_for(cik), cik=cik, name=name),
        tickers=[],
        exchanges=[],
        classification=IndustryClassification.core,
        business_category=BusinessCategory.industrial_organic,
        us_domiciled=True,
        incorporation_jurisdiction="Delaware",
        incorporation_country="US",
        sec_reporting_status=SecReportingStatus.active,
        exchange_listing_status=ExchangeListingStatus.listed,
        published_tier=PublishedTier.A if selectable else PublishedTier.C,
        data_tier=None,
        latest_tracked_form="10-Q",
        latest_tracked_filing_date=date(2026, 10, 30),
        tenk_count=1,
        tenk_amendment_count=0,
        tenq_count=3,
        tenq_amendment_count=0,
        eightk_selected_count=0,
        tenk_filing_dates=[],
        tenq_filing_dates=[],
        eightk_filing_dates=[],
        xbrl_coverage_ratio=None,
        core_concept_coverage=[],
        last_success_at=NOW,
        last_attempt_status="succeeded",
        is_stale=False,
        research_readiness="indexed" if selectable else "metadata_only",
        selectable=selectable,
        chat_enabled=selectable,
        calc_enabled=selectable,
    )


class FakeCatalogueQuery:
    def __init__(self, entries: Sequence[CatalogueEntry]) -> None:
        self._entries = {entry.issuer.issuer_id: entry for entry in entries}

    def _unknown(self) -> ToolInputError:
        return ToolInputError(
            ErrorCode.INPUT_INVALID_ISSUER, retryable=False, user_message="Unknown company."
        )

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]:
        items = sorted(self._entries.values(), key=lambda e: e.issuer.name)
        if q.text:
            items = [e for e in items if q.text.lower() in e.issuer.name.lower()]
        start = (q.page - 1) * q.page_size
        return Page[CatalogueEntry](
            items=items[start : start + q.page_size], total=len(items), page=q.page,
            page_size=q.page_size,
        )

    def get_entry(self, ref: UUID | str) -> CatalogueEntry:
        key = ref if isinstance(ref, UUID) else issuer_id_for(ref)
        if key not in self._entries:
            raise self._unknown()
        return self._entries[key]

    def get_profile(self, ref: UUID | str) -> IssuerProfile:
        entry = self.get_entry(ref)
        return IssuerProfile(
            entry=entry, former_names=[], ticker_observations=[], sic_observations=[],
            filer_category=None, fiscal_year_end_mmdd="1231", business_address_country="US",
            eligibility=None, availability=None, indexed_filings=[], indexed_document_count=0,
        )

    def resolve_mentions(self, text: str, within: list[UUID]) -> list[Any]:
        return []

    def research_ready_scope(self, selected: Sequence[UUID], *, limit: int = 12) -> list[Any]:
        return [self._entries[i] for i in selected if i in self._entries][:limit]

    def discovered_count(self) -> int:
        return len(self._entries)

    def research_ready_entries(self) -> list[Any]:
        return list(self._entries.values())

    def research_ready_companies(self) -> dict[UUID, UUID]:
        return {issuer_id: issuer_id for issuer_id in self._entries}


class FakeAvailability:
    def __init__(self, results: dict[UUID, AvailabilityResult] | None = None) -> None:
        self._results = results or {}

    def latest(self, issuer_id: UUID) -> AvailabilityResult | None:
        return self._results.get(issuer_id)


class FakeFilingRegistry:
    def __init__(self, filings: Sequence[Filing] = ()) -> None:
        self._filings = list(filings)

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        return [
            f for f in self._filings
            if not q.issuer_ids or any(link.issuer_id in q.issuer_ids for link in f.linked_issuers)
        ]


class FakeArtifactRegistry:
    def find(self, *, filing_id: UUID, artifact_type: Any = None) -> list[SourceArtifact]:
        return []


def calculation_result(metric_id: str, issuer_id: UUID, value: str = "0.25") -> CalculationResult:
    trace = CalculationTrace(
        metric_id=metric_id, formula_version="1", definition_hash="a" * 64, engine_version="t",
        period_label="FY2025", period_start=date(2025, 1, 1), period_end=date(2025, 12, 31),
        selection_policy=FactSelectionPolicy.latest_annual_report_basis, inputs=[], steps=[],
        raw_value=Decimal(value), rounding=RoundingRule(display="percent", decimals=1,
                                                        mode="ROUND_HALF_UP"),
        display_value="25.0%", warnings=[], computed_at=NOW,
    )
    return CalculationResult(
        calc_id=uuid.uuid4(), calc_key=sha256_hex(metric_id + str(issuer_id)), metric_id=metric_id,
        issuer_id=issuer_id, period_basis=PeriodBasis.FY, period_label="FY2025",
        value=Decimal(value), unit="ratio", status=CalcStatus.ok, warnings=[], trace=trace,
        citations=[],
    )


class FakeEngine:
    known = ("gross_margin_fy", "operating_margin_fy")

    def __init__(self) -> None:
        self.requests: list[CalculationRequest] = []

    def calculate(self, req: CalculationRequest) -> CalculationResult:
        self.requests.append(req)
        if req.metric_id not in self.known:
            raise CalculationError(
                ErrorCode.CALC_UNKNOWN_METRIC, retryable=False, user_message="Unknown metric.",
                details={"metric_id": req.metric_id},
            )
        return calculation_result(req.metric_id, req.issuer_id)

    def compare(self, req: ComparisonRequest) -> ComparisonResult:
        cells = [
            calculation_result(metric, issuer) for metric in req.metric_ids for issuer in req.issuer_ids
        ]
        return ComparisonResult(cells=cells, alignment_notes=[], non_comparability=[])


class FakeMetrics:
    def list(self) -> list[MetricDefinition]:
        return [
            MetricDefinition.model_validate(
                {
                    "id": "gross_margin_fy", "name": "Gross margin, fiscal year",
                    "formula_version": "1", "basis": "FY",
                    "definition": "(Revenue - cost of revenue) / revenue",
                    "inputs": [{"role": "revenue", "group": "revenue", "period": "fy(t)"}],
                    "expression": {"op": "identity", "args": ["revenue"]},
                    "output": {"unit": "ratio", "display": "percent", "decimals": 1},
                }
            )
        ]

    def get(self, metric_id: str) -> MetricDefinition:
        return self.list()[0]


def envelope(query_run_id: UUID, *, status: RunStatus = RunStatus.completed) -> AnswerEnvelope:
    return AnswerEnvelope(
        query_run_id=query_run_id, status=status,
        answer_markdown="Source facts: revenue was reported [1]." if status is RunStatus.completed
        else None,
        citations=[], calculations=[], warnings=[], freshness=[], refusal=None,
        disclaimer=DISCLAIMER, trace_id=None,
    )


class FakeAgent:
    """Emits two progress events and returns an envelope; can block until released."""

    def __init__(self, *, gate: threading.Event | None = None,
                 fail: BaseException | None = None) -> None:
        self.requests: list[ResearchRequest] = []
        self._gate = gate
        self._fail = fail

    def run(self, req: ResearchRequest, *,
            on_progress: Callable[[ProgressEvent], None] | None = None) -> AnswerEnvelope:
        self.requests.append(req)
        assert req.query_run_id is not None
        if on_progress is not None:
            on_progress(ProgressEvent(stage=ProgressStage.checking_scope, state="completed",
                                      elapsed_ms=1))
        if self._gate is not None:
            self._gate.wait(timeout=10)
        if self._fail is not None:
            raise self._fail
        if on_progress is not None:
            on_progress(ProgressEvent(stage=ProgressStage.writing, state="completed",
                                      elapsed_ms=2))
        return envelope(req.query_run_id)


class VanishingSessionRepository(InMemorySessionRepository):
    """A session store in which a session is deleted while a request is using it.

    This is what the visitor-history retention of ADR-0020 looks like to a request that waited for
    a deleting batch: the row was there when the request read it and is gone when it writes.
    ``delete_after = "read"`` deletes the session right after the next lookup by token (so the
    request's activity update finds no row); ``"write"`` deletes it right after the next successful
    write (so a later write of the same request finds no row). It applies once.
    """

    def __init__(self) -> None:
        super().__init__()
        self.delete_after: Literal["read", "write"] | None = None

    def _delete(self, session_id: UUID) -> None:
        with self._lock:
            self._by_id.pop(session_id, None)
        self.delete_after = None

    def by_user_ref(self, user_ref: str) -> SessionRecord | None:
        record = super().by_user_ref(user_ref)
        if record is not None and self.delete_after == "read":
            self._delete(record.session_id)
        return record

    def save(self, record: SessionRecord) -> bool:
        saved = super().save(record)
        if saved and self.delete_after == "write":
            self._delete(record.session_id)
        return saved

    def count(self) -> int:
        with self._lock:
            return len(self._by_id)


class FakeQueryRunQuery:
    def __init__(self) -> None:
        self.stored: dict[tuple[UUID, UUID], AnswerEnvelope] = {}

    def summaries(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunSummary]:
        return [
            QueryRunSummary(
                query_run_id=run_id, question="q", asked_at=NOW, status=answer.status,
                trace_id=None, scope=[], citation_count=0, calculation_count=0, warning_count=0,
            )
            for (owner, run_id), answer in self.stored.items()
            if owner == session_id
        ][:limit]

    def answer(self, session_id: UUID, query_run_id: UUID) -> AnswerEnvelope | None:
        return self.stored.get((session_id, query_run_id))

    def progress(self, session_id: UUID, query_run_id: UUID) -> list[ProgressEvent] | None:
        return [] if (session_id, query_run_id) in self.stored else None
