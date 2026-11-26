"""Public interface of ``cii.agents`` (F §2.9): the research agent.

The agent never fetches from SEC and never writes facts, filings or artifacts (F §1). It owns
``query_run``, ``query_step`` and ``answer_evidence``.

The synthesis building blocks (prompt library, H §7 evidence packer, draft splitting, P2 JSON
rendering, token estimate) and the ``answer_evidence`` record are re-exported so that the
non-agent prompting baseline of ``cii.evaluation`` (L §3.2) synthesizes exactly as the agent's
``synthesizer`` node does, through this API only.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.agents.drafts import P2FormatError, make_draft, render_p2
from cii.agents.evidence import PackResult, pack
from cii.agents.json_extract import JsonExtractionError, extract_json_object
from cii.agents.llm import estimate_tokens
from cii.agents.models import AnswerEvidenceRecord
from cii.agents.prompts import PromptLibrary, PromptTemplate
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


__all__ = [
    "AnswerEvidenceRecord",
    "JsonExtractionError",
    "P2FormatError",
    "PackResult",
    "ProgressListener",
    "PromptLibrary",
    "PromptTemplate",
    "QueryRunQuery",
    "ResearchAgent",
    "estimate_tokens",
    "extract_json_object",
    "make_draft",
    "pack",
    "render_p2",
]
