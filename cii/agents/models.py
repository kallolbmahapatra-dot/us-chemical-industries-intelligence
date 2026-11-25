"""Agent-local shapes: configuration and the persisted run records (I §7, §10, §11; E §3.10).

``QueryRunRecord``, ``QueryStepRecord`` and ``AnswerEvidenceRecord`` mirror the columns of
``query_run``, ``query_step`` and ``answer_evidence`` (db/migrations/sql/0010; the SQL is the
tie-breaker). They do not cross a module boundary (only ``cii.agents`` writes or reads these
tables), so they live here rather than in ``cii.contracts``.

``AgentConfig`` holds the configurable bounds of I §7 / §10. ``max_context_tokens`` and
``max_total_tokens`` have no assumed default: the context limit comes from preflight
(``capabilities.chat.max_context_tokens``) or explicit configuration (H §7: "never assumed").
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from cii.contracts.agent import CriticReport, Plan, QueryFilters, ToolCallRecord
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    EvidenceKind,
    GraphNode,
    Intent,
    ModelCallPurpose,
    PlanSource,
    PolicyDecision,
    PromptStrategy,
    QueryStepStatus,
    RunStatus,
    ToolName,
)
from cii.contracts.errors import ErrorPayload
from cii.contracts.ids import Sha256
from cii.contracts.tools import TOOL_TIMEOUT_S

GRAPH_VERSION = "cii-research-graph.v1"

DEFAULT_LLM_TIMEOUT_S: dict[ModelCallPurpose, float] = {
    ModelCallPurpose.policy_classifier: 15.0,
    ModelCallPurpose.planner: 30.0,
    ModelCallPurpose.planner_repair: 30.0,
    ModelCallPurpose.synthesis: 45.0,
    ModelCallPurpose.synthesis_repair: 45.0,
}
# I §10: planner <= 400 output tokens; synthesis <= 700; repairs <= 700; classifier <= 50.
DEFAULT_MAX_OUTPUT_TOKENS: dict[ModelCallPurpose, int] = {
    ModelCallPurpose.policy_classifier: 50,
    ModelCallPurpose.planner: 400,
    ModelCallPurpose.planner_repair: 400,
    ModelCallPurpose.synthesis: 700,
    ModelCallPurpose.synthesis_repair: 700,
}


@dataclass(frozen=True, slots=True)
class AgentConfig:
    """Run bounds (I §7, §10; K §7). Durations are seconds."""

    graph_version: str = GRAPH_VERSION
    default_prompt_strategy: PromptStrategy = PromptStrategy.P1
    run_deadline_s: float = 90.0  # UI; evaluation runs use 180 (I §7)
    eval_run_deadline_s: float = 180.0
    llm_deadline_margin_s: float = 5.0  # remaining time must exceed node timeout + 5 s (I §7)
    executor_budget_s: float = 45.0  # I §4.1 executor total
    llm_timeout_s: Mapping[ModelCallPurpose, float] = field(
        default_factory=lambda: dict(DEFAULT_LLM_TIMEOUT_S)
    )
    max_output_tokens: Mapping[ModelCallPurpose, int] = field(
        default_factory=lambda: dict(DEFAULT_MAX_OUTPUT_TOKENS)
    )
    tool_timeout_s: Mapping[ToolName, float] = field(default_factory=lambda: dict(TOOL_TIMEOUT_S))
    llm_retry_delay_s: float = 2.0  # I §6: one retry after 2 s
    max_context_tokens: int | None = None  # used when preflight did not measure it
    max_total_tokens: int | None = None  # None -> 3 x context limit (I §10)
    session_questions_per_hour: int = 20  # K §7, I §4.2
    canary_token: str = "CII-CANARY-UNCONFIGURED"
    max_catalogue_evidence: int = 12

    def __repr__(self) -> str:
        return f"AgentConfig(graph_version={self.graph_version!r}, run_deadline_s={self.run_deadline_s!r})"


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class QueryRunRecord(_Record):
    """Row of ``query_run``."""

    query_run_id: UUID
    session_id: UUID | None
    origin: Literal["ui", "eval", "cli"]
    eval_run_id: UUID | None = None
    case_id: str | None = None
    query_text_redacted: str | None
    query_sha256: Sha256
    scope_issuer_ids: list[UUID] = Field(default_factory=list)
    filters: QueryFilters = Field(default_factory=QueryFilters)
    policy_decision: PolicyDecision | None = None
    intent: Intent | None = None
    plan: Plan | None = None
    plan_source: PlanSource | None = None
    prompt_strategy: PromptStrategy | None = None
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    graph_version: str
    model_id: str | None = None
    index_id: str | None = None
    status: Literal["running"] | RunStatus = "running"
    step_count: int = Field(0, ge=0, le=10)
    repair_count: int = Field(0, ge=0, le=1)
    tool_call_count: int = Field(0, ge=0, le=8)
    token_usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int | None = None
    answer_markdown: str | None = None
    warnings: list[DataWarning] = Field(default_factory=list)
    critic_report: CriticReport | None = None
    error: ErrorPayload | None = None
    trace_id: str | None = None
    created_at: AwareDatetime
    completed_at: AwareDatetime | None = None


class QueryRunFinish(_Record):
    """The ``query_run`` columns written when a run ends (I §11 "Finalize")."""

    status: RunStatus
    scope_issuer_ids: list[UUID]
    policy_decision: PolicyDecision | None
    intent: Intent | None
    plan: Plan | None
    plan_source: PlanSource | None
    prompt_strategy: PromptStrategy | None
    prompt_versions: dict[str, str]
    model_id: str | None
    index_id: str | None
    step_count: int = Field(ge=0, le=10)
    repair_count: int = Field(ge=0, le=1)
    tool_call_count: int = Field(ge=0, le=8)
    token_usage: dict[str, Any]
    latency_ms: int = Field(ge=0)
    answer_markdown: str | None
    warnings: list[DataWarning]
    critic_report: CriticReport | None
    error: ErrorPayload | None
    trace_id: str | None
    completed_at: AwareDatetime


class QueryStepRecord(_Record):
    """Row of ``query_step``; ``tool_calls`` are ``[{call_id, tool, status, duration_ms, error_code}]``."""

    query_run_id: UUID
    step_no: int = Field(ge=1, le=10)
    node: GraphNode
    status: QueryStepStatus
    started_at: AwareDatetime
    duration_ms: int = Field(ge=0)
    input_digest: Sha256
    output_digest: Sha256 | None
    llm_calls: int = Field(0, ge=0)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    error_code: str | None = None


class AnswerEvidenceRecord(_Record):
    """Row of ``answer_evidence`` (identities and citation data, never evidence text)."""

    query_run_id: UUID
    evidence_label: str = Field(pattern=r"^E[0-9]{1,3}$")
    evidence_kind: EvidenceKind
    chunk_id: UUID | None = None
    index_id: str | None = None
    fact_id: UUID | None = None
    calc_id: UUID | None = None
    issuer_id: UUID | None = None
    filing_id: UUID | None = None
    accession_number: str | None = None
    form: str | None = None
    filing_date: date | None = None
    report_period_end: date | None = None
    section_code: str | None = None
    sec_document_url: str | None = None
    sec_filing_index_url: str | None = None
    locator: dict[str, Any] = Field(default_factory=dict)
    quote_excerpt: str | None = Field(None, max_length=300)
    retrieval_scores: dict[str, Any] | None = None
    is_cited: bool = False
    citation_no: int | None = None
    validation_status: Literal["valid", "invalid", "weak_support"] | None = None
    validation_errors: list[str] = Field(default_factory=list)


__all__ = [
    "DEFAULT_LLM_TIMEOUT_S",
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "GRAPH_VERSION",
    "AgentConfig",
    "AnswerEvidenceRecord",
    "QueryRunFinish",
    "QueryRunRecord",
    "QueryStepRecord",
]
