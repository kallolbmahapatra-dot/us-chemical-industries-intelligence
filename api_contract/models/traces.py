"""Trace dashboard models (contract 1.4.0; Track B observability).

A trace is one research run. Its spans are the graph nodes the run executed, in order, each with its
tool calls. Everything comes from the run records the backend already stores; nothing is synthetic.

Privacy: ``listTraces`` returns the caller's own runs (with their questions) plus anonymous aggregates
over recent runs of all visitors (counts and timings only: no question, answer, company, run id or
session of anyone else). ``getTrace`` answers 404 for a run of another session.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from .common import ApiModel, Envelope


class TraceToolCall(ApiModel):
    call_id: str = Field(max_length=16)
    tool: str = Field(max_length=40, description="Agent tool, e.g. hybrid_retrieve, compare_metrics, validate_citations.")
    status: str = Field(max_length=16, description="ok | partial | error | timeout | skipped")
    duration_ms: int = Field(ge=0)
    error_code: str | None = Field(default=None, max_length=64)


class TraceSpan(ApiModel):
    span_id: str = Field(max_length=60, description="<trace_id>:<step_no>")
    parent_span_id: str = Field(max_length=60, description="The trace (run) id: every node span is a child of the run.")
    step_no: int = Field(ge=1, le=10)
    node: str = Field(max_length=32, description="Graph node: ingress, policy_gate, planner, executor, synthesizer, critic, finalize.")
    role: str = Field(max_length=240, description="What this node is responsible for.")
    status: str = Field(max_length=16, description="succeeded | failed | skipped | timed_out")
    started_at: datetime
    offset_ms: int = Field(ge=0, description="Start relative to the first span.")
    duration_ms: int = Field(ge=0)
    llm_calls: int = Field(ge=0)
    tool_calls: list[TraceToolCall] = Field(default_factory=list)
    error_code: str | None = Field(default=None, max_length=64)


class TraceTokenUse(ApiModel):
    stage: str = Field(max_length=40, description="e.g. planner, synthesis, repair")
    calls: int = Field(ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    estimated: bool = Field(default=False, description="True when the provider reported no usage and it was estimated.")


class TraceEvidence(ApiModel):
    label: str = Field(max_length=8, description="Evidence label the answer cites, e.g. E3.")
    kind: str = Field(max_length=16, description="chunk | fact | calculation | catalogue")
    company: str | None = Field(default=None, max_length=200)
    accession: str | None = Field(default=None, max_length=20)
    form: str | None = Field(default=None, max_length=20)
    filing_date: date | None = None
    period_end: date | None = None
    section: str | None = Field(default=None, max_length=40)
    sec_url: str | None = Field(default=None, max_length=500)
    quote_excerpt: str | None = Field(default=None, max_length=300)
    cited: bool = False
    citation_no: int | None = Field(default=None, ge=1)
    validation_status: str | None = Field(default=None, max_length=16, description="valid | invalid | weak_support")


class TraceWarning(ApiModel):
    code: str = Field(max_length=64)
    message: str = Field(max_length=300)


class TraceRunSummary(ApiModel):
    trace_id: str = Field(max_length=36, description="The research run id (query_id of getResearchQuery).")
    created_at: datetime
    completed_at: datetime | None = None
    status: str = Field(max_length=24, description="completed | abstained | refused | needs_clarification | failed | timed_out | budget_exhausted | running")
    intent: str | None = Field(default=None, max_length=32)
    policy_decision: str | None = Field(default=None, max_length=40)
    plan_source: str | None = Field(default=None, max_length=32)
    model_id: str | None = Field(default=None, max_length=120)
    step_count: int = Field(ge=0)
    tool_call_count: int = Field(ge=0)
    latency_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    question: str | None = Field(default=None, max_length=2000, description="Your own question, as stored (redacted).")
    companies: list[str] = Field(default_factory=list)


class TraceNodeStat(ApiModel):
    node: str = Field(max_length=32)
    spans: int = Field(ge=0)
    failed: int = Field(ge=0)
    mean_ms: int = Field(ge=0)
    p95_ms: int = Field(ge=0)


class TraceToolStat(ApiModel):
    tool: str = Field(max_length=40)
    calls: int = Field(ge=0)
    failed: int = Field(ge=0)
    mean_ms: int = Field(ge=0)


class TraceGraphEdge(ApiModel):
    source: str = Field(max_length=32)
    target: str = Field(max_length=32)
    condition: str = Field(max_length=60)


class TraceAggregate(ApiModel):
    """Anonymous statistics over the most recent runs of every visitor (no identifiers, no text)."""

    runs: int = Field(ge=0)
    since: datetime | None = None
    until: datetime | None = None
    status_counts: dict[str, int] = Field(default_factory=dict)
    intent_counts: dict[str, int] = Field(default_factory=dict)
    plan_source_counts: dict[str, int] = Field(default_factory=dict)
    model_ids: list[str] = Field(default_factory=list)
    latency_p50_ms: int | None = Field(default=None, ge=0)
    latency_p95_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    llm_calls: int = Field(default=0, ge=0)
    nodes: list[TraceNodeStat] = Field(default_factory=list)
    tools: list[TraceToolStat] = Field(default_factory=list)
    error_codes: dict[str, int] = Field(default_factory=dict)


class TraceOverview(ApiModel):
    runs: list[TraceRunSummary] = Field(default_factory=list, description="Your session's runs, newest first.")
    aggregate: TraceAggregate
    graph: list[TraceGraphEdge] = Field(default_factory=list, description="The research graph's possible transitions.")
    node_roles: dict[str, str] = Field(default_factory=dict)


class TraceDetail(ApiModel):
    summary: TraceRunSummary
    graph_version: str = Field(max_length=60)
    prompt_strategy: str | None = Field(default=None, max_length=8)
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    index_id: str | None = Field(default=None, max_length=60)
    repair_count: int = Field(ge=0)
    plan: list[TraceToolCall] = Field(default_factory=list, description="The planned tool steps (status 'planned').")
    spans: list[TraceSpan] = Field(default_factory=list)
    tokens: list[TraceTokenUse] = Field(default_factory=list)
    evidence: list[TraceEvidence] = Field(default_factory=list)
    warnings: list[TraceWarning] = Field(default_factory=list)
    critic_verdict: str | None = Field(default=None, max_length=24)
    critic_findings: list[str] = Field(default_factory=list)
    citation_violations: list[str] = Field(default_factory=list)
    error_code: str | None = Field(default=None, max_length=64)
    error_message: str | None = Field(default=None, max_length=300)
    answer_markdown: str | None = Field(default=None, max_length=40000)


class TraceOverviewResponse(Envelope):
    data: TraceOverview


class TraceDetailResponse(Envelope):
    data: TraceDetail


__all__ = [
    "TraceAggregate",
    "TraceDetail",
    "TraceDetailResponse",
    "TraceEvidence",
    "TraceGraphEdge",
    "TraceNodeStat",
    "TraceOverview",
    "TraceOverviewResponse",
    "TraceRunSummary",
    "TraceSpan",
    "TraceTokenUse",
    "TraceToolCall",
    "TraceToolStat",
    "TraceWarning",
]
