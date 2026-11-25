"""Public interface of ``cii.agents`` (F §2.9): the research agent.

The agent never fetches from SEC and never writes facts, filings or artifacts (F §1). It owns
``query_run``, ``query_step`` and ``answer_evidence``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.agent import AnswerEnvelope, ResearchRequest
from cii.contracts.app_views import ProgressEvent, QueryRunSummary

ProgressListener = Callable[[ProgressEvent], None]


@runtime_checkable
class ResearchAgent(Protocol):
    def run(
        self, req: ResearchRequest, *, on_progress: ProgressListener | None = None
    ) -> AnswerEnvelope:
        """Always returns an envelope (I §4.7); never raises for a run-level failure."""
        ...


@runtime_checkable
class QueryRunQuery(Protocol):
    """Read side of persisted runs for the research facade (history, polling)."""

    def summaries(self, session_id: UUID, *, limit: int = 50) -> list[QueryRunSummary]: ...

    def answer(self, session_id: UUID, query_run_id: UUID) -> AnswerEnvelope | None:
        """The stored answer of a run that belongs to ``session_id``; ``None`` otherwise."""
        ...

    def progress(self, session_id: UUID, query_run_id: UUID) -> list[ProgressEvent] | None:
        """Progress reconstructed from ``query_step`` rows; ``None`` if the run is not the
        session's."""
        ...


__all__ = ["ProgressListener", "QueryRunQuery", "ResearchAgent"]
