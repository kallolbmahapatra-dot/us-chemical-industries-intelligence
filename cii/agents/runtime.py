"""Per-run runtime: what a run needs besides ``AgentState`` (I §3, §7, §10, §11).

``AgentState`` is the contract state that flows through the graph. ``RunContext`` holds what must
not be in it: the redacted question (the only text sent to a model or stored), evidence item
identities in their unsanitized form (for citation validation against the registry hash, H §8.2
V5), the evidence labels actually packed into the prompt, per-node counters for ``query_step``,
token usage per purpose, prompt versions, and the latest state snapshot (used when a run must be
closed outside the graph).

``ProgressEmitter`` calls the listener synchronously in the thread that runs the graph; a listener
exception is swallowed so it can never break a run. ``detail`` is fixed text plus counts, never
model output or question text.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from cii.contracts.agent import AgentState, ResearchRequest, TokenBudget, ToolCallRecord
from cii.contracts.app_views import ProgressEvent, ProgressStage
from cii.contracts.enums import ErrorCode, ModelCallPurpose
from cii.contracts.errors import ErrorPayload
from cii.contracts.issuer import CatalogueEntry, IssuerMention, RegistrantMention
from cii.contracts.retrieval import EvidenceItem
from cii.platform.clock import Clock

_LOG = logging.getLogger("cii.agents")

ProgressState = Literal["started", "completed", "skipped", "failed"]
SentencePart = Literal["facts", "calculations", "interpretation"]


class ProgressEmitter:
    def __init__(
        self, listener: Callable[[ProgressEvent], None] | None, clock: Clock, started_at: datetime
    ) -> None:
        self._listener = listener
        self._clock = clock
        self._started_at = started_at
        self.events: list[ProgressEvent] = []

    def emit(self, stage: ProgressStage, state: ProgressState, detail: str | None = None) -> None:
        elapsed = int((self._clock.now() - self._started_at).total_seconds() * 1000)
        event = ProgressEvent(stage=stage, state=state, detail=detail, elapsed_ms=max(elapsed, 0))
        self.events.append(event)
        if self._listener is None:
            return
        try:
            self._listener(event)
        except Exception:  # noqa: BLE001 - a listener can never break a run
            _LOG.warning("progress listener failed", extra={"stage": stage.value})


@dataclass
class NodeCounters:
    llm_calls: int = 0
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    error_code: ErrorCode | None = None


@dataclass
class RunContext:
    """Mutable, run-local bookkeeping; never persisted as a whole and never sent to a model."""

    query_run_id: UUID
    request: ResearchRequest
    started_at: datetime
    deadline: datetime
    progress: ProgressEmitter
    budget: TokenBudget
    redacted_text: str = ""
    entries: dict[UUID, CatalogueEntry] = field(default_factory=dict)
    selected_entries: list[CatalogueEntry] = field(default_factory=list)
    mentions: list[IssuerMention] = field(default_factory=list)
    # companies named that are SEC registrants outside the catalogue (2026-12-02)
    external_mentions: list[RegistrantMention] = field(default_factory=list)
    # policy texts composed for this run (they name a company), by template key
    policy_messages: dict[str, str] = field(default_factory=dict)
    raw_evidence: dict[str, EvidenceItem] = field(default_factory=dict)
    packed_labels: list[str] = field(default_factory=list)
    excluded_labels: list[str] = field(default_factory=list)
    sentence_parts: dict[int, SentencePart] = field(default_factory=dict)
    # calculations whose engine line is already a (validated) sentence of an engine-only answer
    # (``cii.agents.nodes.critic``): ``compose_completed`` does not repeat their engine line
    engine_only_calc_ids: set[str] = field(default_factory=set)
    prompt_versions: dict[str, str] = field(default_factory=dict)
    token_usage: dict[str, dict[str, Any]] = field(default_factory=dict)
    model_id: str | None = None
    index_id: str | None = None
    policy_notes: list[str] = field(default_factory=list)
    abstain_reasons: list[ErrorCode] = field(default_factory=list)
    terminal_template: str | None = None  # template key of a terminal message chosen by a node
    node: NodeCounters = field(default_factory=NodeCounters)
    last_state: AgentState | None = None
    metric_names: dict[str, str] = field(default_factory=dict)
    error_payload: ErrorPayload | None = None
    conversation: Any = None  # cii.agents.conversation.ConversationContext of a follow-up
    scope_inherited: bool = False  # ingress took the scope from the conversation context

    def remaining_s(self, clock: Clock) -> float:
        return (self.deadline - clock.now()).total_seconds()

    def record_usage(
        self, purpose: ModelCallPurpose, prompt_tokens: int, completion_tokens: int, estimated: bool
    ) -> None:
        entry = self.token_usage.setdefault(
            purpose.value,
            {"prompt_tokens": 0, "completion_tokens": 0, "calls": 0, "estimated": False},
        )
        entry["prompt_tokens"] += prompt_tokens
        entry["completion_tokens"] += completion_tokens
        entry["calls"] += 1
        entry["estimated"] = bool(entry["estimated"] or estimated)
        self.budget = self.budget.model_copy(
            update={
                "used_prompt_tokens": self.budget.used_prompt_tokens + prompt_tokens,
                "used_completion_tokens": self.budget.used_completion_tokens + completion_tokens,
                "estimated": self.budget.estimated or estimated,
            }
        )

    def tokens_left(self) -> int:
        used = self.budget.used_prompt_tokens + self.budget.used_completion_tokens
        return self.budget.max_total_tokens - used


# The run whose graph is executing in this context. Set by ``ResearchAgentImpl.run`` around the
# graph invocation so that collaborators called from inside a node (the model-backed scope
# classifier) can account their model calls to the run; ``None`` outside a run.
CURRENT_RUN: ContextVar[RunContext | None] = ContextVar("cii_agents_current_run", default=None)


__all__ = ["CURRENT_RUN", "NodeCounters", "ProgressEmitter", "ProgressState", "RunContext", "SentencePart"]
