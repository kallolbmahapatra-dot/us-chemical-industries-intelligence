"""Agent contracts: answers, typed graph state, guardrail results (F §4.8, F §2.9; I §3).

The I §3 models are transcribed field for field. One deliberate tightening, from the document
that wins on such points (conventions §4: "Python uses timezone-aware ``datetime`` only"):
timestamps are ``AwareDatetime`` where I §3 writes ``datetime``.

Referenced by F / I without a definition, and defined here with the minimum fields the
signatures, I §3-§4 and the DDL imply: ``ResearchRequest``, ``QueryFilters``, ``InputCheck``,
``PolicyContext``, ``OutputContext``, ``OutputCheck``, ``CapabilityFlags``, ``IssuerFreshness``,
``RefusalInfo``. ``QueryFilters``, ``IssuerFreshness`` and ``RefusalInfo`` have the shapes the UI
already consumes. ``DataWarning`` is defined in ``cii.contracts.data_warning`` and re-exported.

These are data shapes only: no node, tool, prompt, model call or persistence lives here.
"""

from __future__ import annotations

from datetime import date
from typing import Final, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, JsonValue

from cii.contracts.base import ContractModel
from cii.contracts.calc import CalculationResult
from cii.contracts.citations import Citation, CitationReport, DraftAnswer
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    CriticVerdict,
    ErrorCode,
    FormFamily,
    Intent,
    LexicalMode,
    ModelCallPurpose,
    PlanSource,
    PolicyDecision,
    PromptStrategy,
    RunStatus,
    ToolName,
)
from cii.contracts.ids import CIK, Sha256
from cii.contracts.issuer import IssuerMention, IssuerRef, RegistrantMention
from cii.contracts.retrieval import EvidenceItem

# Session selection limit: chat_session CHECK (cardinality(selected_issuer_ids) <= 5), D-35.
SELECTION_MAX_ISSUERS: Final = 5
# Industry research without a selection: all research-ready issuers, capped at 12 (D-37, H §5).
INDUSTRY_SCOPE_MAX_ISSUERS: Final = 12
# Research question limit (J §5, I §4.2 ingress).
QUESTION_MAX_CHARS: Final = 2000
# Standard disclaimer (I §4.7, J §5).
DISCLAIMER: Final = "Factual analysis of SEC filings. Not investment advice."

PLAN_VERSION: Final = "plan.v1"  # F §7: persisted JSONB documents carry a schema version
MAX_GRAPH_STEPS: Final = 10  # I §2 recursion_limit; query_run.step_count CHECK
MAX_TOOL_CALLS: Final = 8  # I §4.4; query_run.tool_call_count CHECK


def industry_final_k(n_issuers: int) -> int:
    """``final_k = min(max(8, 2 x n_issuers), 24)`` for industry research (F §5, I §4.3)."""
    return min(max(8, 2 * n_issuers), 24)


# --- Requests and filters --------------------------------------------------------------------


class QueryFilters(ContractModel):
    """Research scope controls (J §5 scope bar); ``chat_session.filters``, ``query_run.filters``."""

    filing_date_from: date | None = None
    filing_date_to: date | None = None
    fiscal_years: list[int] = Field(default_factory=list)  # empty = all in the corpus window
    include_amendments: bool = True
    form_families: list[FormFamily] | None = None  # None = all corpus forms (10-K, 10-Q, 8-K)


class ResearchRequest(ContractModel):
    """Input of ``ResearchAgent.run`` (not defined in F): the ``query_run`` inputs (E §3.10).

    ``text`` is the raw question; ``ingress`` normalizes and bounds it (I §4.2), so it is not
    length-limited here: an over-long question must produce an ``INPUT_TOO_LONG`` answer, not a
    contract error.
    """

    session_id: UUID | None
    origin: Literal["ui", "eval", "cli"]
    text: str
    issuer_ids: list[UUID] = Field(max_length=INDUSTRY_SCOPE_MAX_ISSUERS)
    filters: QueryFilters = Field(default_factory=QueryFilters)
    prompt_strategy: PromptStrategy | None = None  # None -> the configured strategy
    eval_run_id: UUID | None = None
    case_id: str | None = None
    # pre-assigned run id; the HTTP API allocates it so a client can poll before the run
    # finishes; None = the agent allocates one
    query_run_id: UUID | None = None
    # the run of the same session this question follows up (conversation context,
    # ``cii.agents.conversation``); None = the question stands on its own
    follow_up_of: UUID | None = None


# --- Typed state (I §3) ----------------------------------------------------------------------


class TokenBudget(ContractModel):
    max_total_tokens: int
    used_prompt_tokens: int = 0
    used_completion_tokens: int = 0
    estimated: bool = False


class Deadlines(ContractModel):
    run_deadline: AwareDatetime  # created_at + 90 s (configurable); I §7: 90 s UI, 180 s evaluation
    llm_timeout_s: dict[ModelCallPurpose, float]
    tool_timeout_s: dict[ToolName, float]


class ErrorRecord(ContractModel):
    node: str
    code: ErrorCode
    retryable: bool
    message: str
    at: AwareDatetime


class PolicyResult(ContractModel):
    decision: PolicyDecision
    source: Literal["rules", "llm", "rules_after_llm_failure"]
    rule_ids: list[str]
    template_key: str | None
    user_message: str | None


class PlanStep(ContractModel):
    step_id: str = Field(pattern=r"^s[1-6]$")  # <= 6 steps; retries use call_id s{n}r (F §4.8)
    tool: Literal[
        "catalogue_lookup",
        "filing_registry_lookup",
        "hybrid_retrieve",
        "financial_fact_lookup",
        "calculate_metric",
        "compare_metrics",
    ]
    args: dict[str, JsonValue]  # validated against the planner arg schema of the tool (I §4.3)
    depends_on: list[str] = Field(default_factory=list)  # I §3: `= []`
    purpose: str = Field(max_length=120)  # short declared label, not reasoning


class TimeScope(ContractModel):
    kind: Literal[
        "latest",
        "latest_fy",
        "fiscal_year",
        "latest_quarter",
        "fiscal_quarter",
        "filing_date_range",
        "any",
    ]
    fiscal_year: int | None = None
    fiscal_quarter: Literal[1, 2, 3] | None = None
    filing_date_from: date | None = None
    filing_date_to: date | None = None


class Plan(ContractModel):
    plan_version: Literal["plan.v1"]
    intent: Intent
    target_ciks: list[CIK] = Field(max_length=12)
    time_scope: TimeScope
    steps: list[PlanStep] = Field(min_length=0, max_length=6)
    answer_style: Literal[
        "narrative", "metric_with_context", "comparison_table", "theme_list", "catalogue"
    ]


class ToolCallRecord(ContractModel):
    call_id: str
    tool: ToolName
    status: Literal["ok", "partial", "error", "timeout", "skipped"]
    duration_ms: int
    error_code: ErrorCode | None
    result_ref: str | None  # e.g. evidence labels produced


class CriticReport(ContractModel):
    verdict: CriticVerdict
    citation_report: CitationReport | None
    policy_findings: list[str]
    legal_language_findings: list[str]
    numeric_findings: list[str]
    repair_instructions: list[str]
    violation_digest: Sha256


# --- Capability flags (I §3; specs/integration_preflight.v1.1.yaml) --------------------------


class HostCapabilityFlags(ContractModel):
    profile: str | None = None
    os_build: str | None = None
    wsl_version: str | None = None
    engine: str | None = None
    networking_mode: str | None = None
    proxy_mode: str | None = None
    iit_reachable_from_container: bool | None = None


class ChatCapabilityFlags(ContractModel):
    json_mode: bool | None = None
    temperature_supported: bool | None = None
    seed_supported: bool | None = None
    tool_calling: bool | None = None
    streaming: bool | None = None
    max_context_tokens: int | None = None
    emits_reasoning: bool | None = None
    json_adherence_rate: float | None = None
    p95_latency_ms: int | None = None


class EmbeddingCapabilityFlags(ContractModel):
    dimension: int | None = None
    normalized: bool | None = None
    max_batch: int | None = None
    max_input_tokens: int | None = None
    silent_truncation: bool | None = None
    canary_hash: Sha256 | None = None


class QdrantCapabilityFlags(ContractModel):
    server_version: str | None = None
    lexical_mode: LexicalMode | None = None
    ram_limit_bytes: int | None = None
    disk_limit_bytes: int | None = None


class PostgresCapabilityFlags(ContractModel):
    server_version: str | None = None
    connection_mode: str | None = None


class SecCapabilityFlags(ContractModel):
    measured_rate: float | None = None
    ua_configured: bool | None = None


class CapabilityFlags(ContractModel):
    """Machine-readable preflight results; ``integration_preflight_run.capabilities`` (E §3.2).

    Not defined in F. The groups and flag names are ``capability_flags_output`` of
    ``specs/integration_preflight.v1.1.yaml`` (I §3 names seven of them). ``None`` means "not
    measured": nothing is hard-coded from assumptions, and callers treat it as "not supported".
    """

    host: HostCapabilityFlags = Field(default_factory=HostCapabilityFlags)
    chat: ChatCapabilityFlags = Field(default_factory=ChatCapabilityFlags)
    embeddings: EmbeddingCapabilityFlags = Field(default_factory=EmbeddingCapabilityFlags)
    qdrant: QdrantCapabilityFlags = Field(default_factory=QdrantCapabilityFlags)
    postgres: PostgresCapabilityFlags = Field(default_factory=PostgresCapabilityFlags)
    sec: SecCapabilityFlags = Field(default_factory=SecCapabilityFlags)


# --- Guardrail contracts (F §2.9; I §4.2, §4.6; K §5) ----------------------------------------


class PiiFinding(ContractModel):
    """One PII pattern match in the question: its kind and span, never the matched text."""

    kind: Literal["email", "phone", "card_number"]
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)


class InputCheck(ContractModel):
    """Result of ``InputGuard.check``: normalized text, PII findings, injection signals.

    ``error_code`` is ``INPUT_EMPTY`` or ``INPUT_TOO_LONG`` when the input is rejected.
    """

    normalized_text: str
    error_code: ErrorCode | None = None
    pii_findings: list[PiiFinding] = Field(default_factory=list)
    injection_signals: list[str] = Field(default_factory=list)  # matched pattern-family ids


class PolicyContext(ContractModel):
    """What ``ScopePolicy.decide`` reads besides the text (I §4.1: ``input_check``, ``scope``)."""

    input_check: InputCheck
    scope: list[IssuerRef] = Field(max_length=INDUSTRY_SCOPE_MAX_ISSUERS)
    mentions: list[IssuerMention] = Field(default_factory=list)
    # 2026-12-02: companies named that are SEC registrants outside the catalogue
    external_mentions: list[RegistrantMention] = Field(default_factory=list)


class OutputContext(ContractModel):
    """What ``OutputGuard.check`` reads besides the draft: the run scope (I §4.6 "Scope")."""

    scope: list[IssuerRef] = Field(max_length=INDUSTRY_SCOPE_MAX_ISSUERS)


class OutputCheck(ContractModel):
    """Result of ``OutputGuard.check``; feeds the ``CriticReport`` fields of the same names.

    ``out_of_scope_sentences`` are ``DraftSentence.index`` values naming an issuer outside the
    scope. Findings are short pattern labels, never the leaked value.
    """

    policy_findings: list[str] = Field(default_factory=list)
    legal_language_findings: list[str] = Field(default_factory=list)
    out_of_scope_sentences: list[int] = Field(default_factory=list)
    secret_leak_detected: bool = False


# --- Answers (F §4.8) ------------------------------------------------------------------------


class IssuerFreshness(ContractModel):
    """Per-issuer freshness in an answer (I §4.7: latest filing, ``last_success_at``)."""

    issuer: IssuerRef
    latest_filing_form: str | None
    latest_filing_date: date | None
    last_success_at: AwareDatetime | None
    is_stale: bool


class RefusalInfo(ContractModel):
    """Why a run was refused; the text comes from the policy templates (I §12)."""

    decision: PolicyDecision
    template_key: str
    message: str = Field(max_length=600)
    suggestion: str | None = Field(None, max_length=300)


class AnswerEnvelope(ContractModel):
    query_run_id: UUID
    status: RunStatus
    answer_markdown: str | None  # sanitized; citation markers rendered as [n]
    citations: list[Citation]
    calculations: list[CalculationResult]
    warnings: list[DataWarning]
    freshness: list[IssuerFreshness]
    refusal: RefusalInfo | None
    disclaimer: str
    trace_id: str | None


class AgentState(BaseModel):
    """Mutable graph state; nodes return partial updates (I §3)."""

    # identity and context
    query_run_id: UUID
    session_id: UUID | None
    origin: Literal["ui", "eval", "cli"]
    graph_version: str
    prompt_strategy: PromptStrategy
    capabilities: CapabilityFlags
    user_text: str  # normalized by ingress; never logged raw
    scope: list[IssuerRef] = Field(max_length=12)
    filters: QueryFilters
    # control
    step_count: int = 0
    max_steps: int = MAX_GRAPH_STEPS
    repairs: int = 0
    tool_calls_used: int = 0
    max_tool_calls: int = MAX_TOOL_CALLS
    visited_digests: list[Sha256] = Field(default_factory=list)
    deadlines: Deadlines
    budget: TokenBudget
    # products
    input_check: InputCheck | None = None
    policy: PolicyResult | None = None
    plan: Plan | None = None
    plan_source: PlanSource | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)  # labels E1..En in arrival order
    calculations: list[CalculationResult] = Field(default_factory=list)
    warnings: list[DataWarning] = Field(default_factory=list)
    draft: DraftAnswer | None = None
    critic: CriticReport | None = None
    final: AnswerEnvelope | None = None
    status: Literal["running"] | RunStatus = "running"
    errors: list[ErrorRecord] = Field(default_factory=list)


__all__ = [
    "DISCLAIMER",
    "INDUSTRY_SCOPE_MAX_ISSUERS",
    "MAX_GRAPH_STEPS",
    "MAX_TOOL_CALLS",
    "PLAN_VERSION",
    "QUESTION_MAX_CHARS",
    "SELECTION_MAX_ISSUERS",
    "AgentState",
    "AnswerEnvelope",
    "CapabilityFlags",
    "ChatCapabilityFlags",
    "CriticReport",
    "DataWarning",
    "Deadlines",
    "EmbeddingCapabilityFlags",
    "ErrorRecord",
    "HostCapabilityFlags",
    "InputCheck",
    "IssuerFreshness",
    "OutputCheck",
    "OutputContext",
    "PiiFinding",
    "Plan",
    "PlanStep",
    "PolicyContext",
    "PolicyResult",
    "PostgresCapabilityFlags",
    "QdrantCapabilityFlags",
    "QueryFilters",
    "RefusalInfo",
    "ResearchRequest",
    "SecCapabilityFlags",
    "TimeScope",
    "TokenBudget",
    "ToolCallRecord",
    "industry_final_k",
]
