"""Application-service interfaces — the only API used by `app/` (F §2.10, ADR-0004, M §3).

Section A reproduces the normative F §2.10 protocols unchanged. Section B declares **proposed** extensions
that the research workspace (J) needs but F §2.10 does not yet define. They are additive: a live
implementation of section A remains valid without them, and the UI degrades gracefully when an extension is
absent. Each proposal is listed in the UI-01 implementation report for architecture review.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.answers import AnswerEnvelope
from cii.contracts.app_views import (
    CatalogueSearch,
    DemoNotice,
    FilingLineageView,
    FilingSearch,
    IssuerProfile,
    JobRef,
    MetricSummary,
    Page,
    ProgressEvent,
    QueryFilters,
    QueryRunSummary,
    SessionState,
    SystemStatus,
)
from cii.contracts.calc import CalculationRequest, CalculationResult, ComparisonRequest, ComparisonResult
from cii.contracts.issuer import CatalogueEntry


# =====================================================================================================
# A. Normative interfaces (F §2.10, unchanged)
# =====================================================================================================
@runtime_checkable
class CatalogueAppService(Protocol):
    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]: ...
    def profile(self, issuer_id: UUID) -> IssuerProfile: ...
    def request_refresh(self, issuer_id: UUID, *, requested_by: str) -> JobRef: ...  # enqueues, never calls SEC


@runtime_checkable
class ResearchAppService(Protocol):
    def open_session(self, user_ref: str) -> SessionState: ...
    def update_selection(self, session_id: UUID, issuer_ids: list[UUID], filters: QueryFilters) -> SessionState: ...
    def ask(self, session_id: UUID, text: str) -> AnswerEnvelope: ...


@runtime_checkable
class FinanceAppService(Protocol):
    def calculate(self, req: CalculationRequest) -> CalculationResult: ...
    def compare(self, req: ComparisonRequest) -> ComparisonResult: ...


# AdminAppService (F §2.10) backs the passcode-protected Admin page (J §9, D-22). UI-01 does not implement
# authentication, so the Admin page and this protocol's consumers are out of scope here.


# =====================================================================================================
# B. PROPOSED extensions (not in F §2.10 — require architecture approval)
# =====================================================================================================
ResearchEvent = ProgressEvent | AnswerEnvelope


@runtime_checkable
class StreamingResearchAppService(Protocol):
    """P-UI-01: node-level progress (J §5 'Progress'). Yields `ProgressEvent`s as graph nodes actually
    start/finish, then exactly one final `AnswerEnvelope`. Equivalent to `ask` when fully consumed."""

    def ask_stream(self, session_id: UUID, text: str) -> Iterator[ResearchEvent]: ...


@runtime_checkable
class ResearchHistoryAppService(Protocol):
    """P-UI-02: session history (J §5 'History of the session's questions and answers, from query_run')."""

    def history(self, session_id: UUID) -> list[QueryRunSummary]: ...
    def answer(self, session_id: UUID, query_run_id: UUID) -> AnswerEnvelope | None: ...
    def get_session(self, session_id: UUID) -> SessionState: ...


@runtime_checkable
class MetricCatalogueAppService(Protocol):
    """P-UI-03: metric list with definitions and non-equivalence notes for the picker (J §7)."""

    def list_metrics(self) -> list[MetricSummary]: ...


@runtime_checkable
class LineageAppService(Protocol):
    """P-UI-04: read-only filing registry browser (J §8)."""

    def list_filings(self, q: FilingSearch) -> Page[FilingLineageView]: ...


@runtime_checkable
class SystemStatusAppService(Protocol):
    """P-UI-05: non-privileged availability summary (J §10 states) for the status page and chat gating."""

    def system_status(self) -> SystemStatus: ...
    def demo_notice(self) -> DemoNotice | None: ...
