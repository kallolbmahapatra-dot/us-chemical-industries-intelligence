"""Trace views of research runs: the Track B trace dashboard (2026-12-03).

Source of truth: what the research graph already persists for every run (``cii.agents``):

* ``query_run``  -- the trace: intent, policy decision, plan source, model, graph version, prompt
  versions, token usage, latency, final status, critic report, warnings, error, answer;
* ``query_step`` -- one span per executed graph node, in execution order, with its start time,
  duration, status, number of language-model calls, tool calls (tool, status, duration, error) and
  error code;
* ``answer_evidence`` -- the evidence the executor produced and the synthesizer could cite, with
  its SEC provenance (accession, form, section, sec.gov URL) and citation-validation outcome.

Nothing here is synthetic and nothing is recomputed: a span is a stored ``query_step`` row and
the timeline offsets are differences of stored timestamps.

Privacy (ADR-0018 session isolation): a visitor sees the full trace (question, answer, spans,
evidence) of **their own session's** runs only; another session's run id answers ``None`` (404),
exactly as ``getResearchQuery``. Across all sessions only anonymous aggregates are returned:
counts, latency percentiles, per-node and per-tool timings and failure counts. No run id, question,
answer, company or session of another visitor ever leaves this module.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from cii.agents.models import AnswerEvidenceRecord, QueryRunRecord, QueryStepRecord
from cii.app_services.sessions import SessionRecord
from cii.contracts.agent import ToolCallRecord
from cii.contracts.enums import GraphNode
from cii.platform.clock import Clock, SystemClock

# What each node of the bounded research graph is responsible for (cii.agents.graph.TRANSITIONS).
NODE_ROLES: dict[str, str] = {
    GraphNode.ingress.value: "Validates and normalises the question; enforces the session question limit.",
    GraphNode.policy_gate.value: "Scope and safety policy: allows, refuses (out of scope, investment advice, "
    "prompt injection, secrets) or asks for clarification.",
    GraphNode.planner.value: "Builds a bounded tool plan (at most six steps): deterministic fast path or the "
    "language model, validated against the tool schemas.",
    GraphNode.executor.value: "Runs the plan's tools: catalogue and filing-registry lookups, hybrid retrieval "
    "of filing passages, XBRL fact lookup, deterministic calculations and comparisons.",
    GraphNode.synthesizer.value: "The language model drafts the answer from the labelled evidence only.",
    GraphNode.critic.value: "Validates citations, numbers and policy language; passes, asks for one repair, "
    "abstains or refuses.",
    GraphNode.finalize.value: "Assembles the answer, warnings and evidence list and records the run.",
}
GRAPH_EDGES: tuple[tuple[str, str, str], ...] = (
    ("ingress", "policy_gate", "ok"),
    ("ingress", "finalize", "invalid input / rate limit"),
    ("policy_gate", "planner", "allow"),
    ("policy_gate", "finalize", "refuse / clarify"),
    ("planner", "executor", "valid plan"),
    ("planner", "finalize", "deadline / token budget"),
    ("executor", "synthesizer", "evidence available"),
    ("executor", "finalize", "nothing usable"),
    ("synthesizer", "critic", "draft"),
    ("synthesizer", "finalize", "malformed / timeout"),
    ("critic", "finalize", "pass / abstain / refuse"),
    ("critic", "synthesizer", "repair (once)"),
)
OWN_RUNS_LIMIT = 50
AGGREGATE_WINDOW = 200


@dataclass(frozen=True, slots=True)
class SpanView:
    step_no: int
    node: str
    role: str
    status: str
    started_at: datetime
    offset_ms: int
    duration_ms: int
    llm_calls: int
    tool_calls: tuple[ToolCallRecord, ...]
    error_code: str | None


@dataclass(frozen=True, slots=True)
class TokenUse:
    stage: str
    calls: int
    prompt_tokens: int | None
    completion_tokens: int | None
    estimated: bool


@dataclass(frozen=True, slots=True)
class RunSummaryView:
    query_run_id: UUID
    created_at: datetime
    completed_at: datetime | None
    status: str
    intent: str | None
    policy_decision: str | None
    plan_source: str | None
    model_id: str | None
    step_count: int
    tool_call_count: int
    latency_ms: int | None
    prompt_tokens: int
    completion_tokens: int
    question: str | None
    companies: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TraceDetailView:
    summary: RunSummaryView
    graph_version: str
    prompt_strategy: str | None
    prompt_versions: dict[str, str]
    index_id: str | None
    repair_count: int
    plan_steps: tuple[tuple[str, str], ...]  # (step_id, tool)
    spans: tuple[SpanView, ...]
    tokens: tuple[TokenUse, ...]
    evidence: tuple[AnswerEvidenceRecord, ...]
    warnings: tuple[tuple[str, str], ...]  # (code, message)
    critic_verdict: str | None
    critic_findings: tuple[str, ...]
    citation_violations: tuple[str, ...]
    error_code: str | None
    error_message: str | None
    answer_markdown: str | None
    evidence_companies: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NodeStat:
    node: str
    spans: int
    failed: int
    mean_ms: int
    p95_ms: int


@dataclass(frozen=True, slots=True)
class ToolStat:
    tool: str
    calls: int
    failed: int
    mean_ms: int


@dataclass(frozen=True, slots=True)
class AggregateView:
    runs: int
    since: datetime | None
    until: datetime | None
    status_counts: dict[str, int] = field(default_factory=dict)
    intent_counts: dict[str, int] = field(default_factory=dict)
    plan_source_counts: dict[str, int] = field(default_factory=dict)
    model_ids: tuple[str, ...] = ()
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_calls: int = 0
    nodes: tuple[NodeStat, ...] = ()
    tools: tuple[ToolStat, ...] = ()
    error_codes: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class OverviewView:
    runs: tuple[RunSummaryView, ...]
    aggregate: AggregateView
    generated_at: datetime


def _percentile(values: Sequence[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))
    return ordered[rank]


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def token_use(usage: dict[str, Any]) -> tuple[TokenUse, ...]:
    """``query_run.token_usage`` is ``{stage: {calls, prompt_tokens, completion_tokens, estimated}}``."""
    out: list[TokenUse] = []
    for stage, raw in sorted(usage.items()):
        if not isinstance(raw, dict):
            continue
        out.append(
            TokenUse(
                stage=str(stage)[:40],
                calls=_int(raw.get("calls")) or 0,
                prompt_tokens=_int(raw.get("prompt_tokens")),
                completion_tokens=_int(raw.get("completion_tokens")),
                estimated=bool(raw.get("estimated", False)),
            )
        )
    return tuple(out)


def spans_of(run: QueryRunRecord, steps: Sequence[QueryStepRecord]) -> tuple[SpanView, ...]:
    origin = steps[0].started_at if steps else run.created_at
    return tuple(
        SpanView(
            step_no=step.step_no,
            node=step.node.value,
            role=NODE_ROLES.get(step.node.value, ""),
            status=step.status.value,
            started_at=step.started_at,
            offset_ms=max(0, int((step.started_at - origin).total_seconds() * 1000)),
            duration_ms=step.duration_ms,
            llm_calls=step.llm_calls,
            tool_calls=tuple(step.tool_calls),
            error_code=step.error_code,
        )
        for step in sorted(steps, key=lambda s: s.step_no)
    )


class TraceAppService:
    """Read-only trace views over the persisted run records."""

    def __init__(
        self,
        runs: Any,  # cii.agents.repo.QueryRunRepository
        *,
        company_name: Callable[[UUID], str | None] | None = None,
        clock: Clock | None = None,
        own_runs_limit: int = OWN_RUNS_LIMIT,
        aggregate_window: int = AGGREGATE_WINDOW,
    ) -> None:
        self._runs = runs
        self._company_name = company_name or (lambda _issuer_id: None)
        self._clock = clock or SystemClock()
        self._own_limit = own_runs_limit
        self._window = aggregate_window

    # --- own runs ---------------------------------------------------------------------------

    def _summary(self, run: QueryRunRecord) -> RunSummaryView:
        tokens = token_use(run.token_usage)
        names = [self._company_name(issuer_id) for issuer_id in run.scope_issuer_ids[:12]]
        return RunSummaryView(
            query_run_id=run.query_run_id,
            created_at=run.created_at,
            completed_at=run.completed_at,
            status=str(run.status),
            intent=run.intent.value if run.intent else None,
            policy_decision=run.policy_decision.value if run.policy_decision else None,
            plan_source=run.plan_source.value if run.plan_source else None,
            model_id=run.model_id,
            step_count=run.step_count,
            tool_call_count=run.tool_call_count,
            latency_ms=run.latency_ms,
            prompt_tokens=sum(t.prompt_tokens or 0 for t in tokens),
            completion_tokens=sum(t.completion_tokens or 0 for t in tokens),
            question=run.query_text_redacted,
            companies=tuple(name for name in names if name),
        )

    def overview(self, session: SessionRecord) -> OverviewView:
        own = self._runs.list_for_session(session.session_id, limit=self._own_limit)
        return OverviewView(
            runs=tuple(self._summary(run) for run in own),
            aggregate=self.aggregate(),
            generated_at=self._clock.now(),
        )

    def detail(self, session: SessionRecord, query_run_id: UUID) -> TraceDetailView | None:
        run: QueryRunRecord | None = self._runs.get(query_run_id)
        if run is None or run.session_id != session.session_id:
            return None  # another visitor's run is indistinguishable from an unknown one
        steps = self._runs.steps(query_run_id)
        critic = run.critic_report
        findings: list[str] = []
        violations: list[str] = []
        if critic is not None:
            findings = [
                *critic.policy_findings,
                *critic.legal_language_findings,
                *critic.numeric_findings,
            ]
            if critic.citation_report is not None:
                violations = [v.value for v in critic.citation_report.violations]
        plan_steps = tuple((s.step_id, s.tool) for s in run.plan.steps) if run.plan else ()
        evidence = tuple(self._runs.evidence(query_run_id))
        companies: dict[str, str] = {}
        for issuer_id in {e.issuer_id for e in evidence if e.issuer_id is not None}:
            name = self._company_name(issuer_id)
            if name:
                companies[str(issuer_id)] = name
        return TraceDetailView(
            summary=self._summary(run),
            graph_version=run.graph_version,
            prompt_strategy=run.prompt_strategy.value if run.prompt_strategy else None,
            prompt_versions=dict(run.prompt_versions),
            index_id=run.index_id,
            repair_count=run.repair_count,
            plan_steps=plan_steps,
            spans=spans_of(run, steps),
            tokens=token_use(run.token_usage),
            evidence=evidence,
            warnings=tuple((w.code.value, w.message) for w in run.warnings),
            critic_verdict=critic.verdict.value if critic else None,
            critic_findings=tuple(f[:200] for f in findings[:20]),
            citation_violations=tuple(violations[:20]),
            error_code=run.error.code.value if run.error else None,
            error_message=run.error.user_message if run.error else None,
            answer_markdown=run.answer_markdown,
            evidence_companies=companies,
        )

    # --- anonymous aggregates ---------------------------------------------------------------

    def aggregate(self) -> AggregateView:
        runs: list[QueryRunRecord] = self._runs.recent(limit=self._window)
        if not runs:
            return AggregateView(runs=0, since=None, until=None)
        steps_by_run: dict[UUID, list[QueryStepRecord]] = self._runs.steps_for(
            [run.query_run_id for run in runs]
        )
        node_durations: dict[str, list[int]] = defaultdict(list)
        node_failed: Counter[str] = Counter()
        tool_durations: dict[str, list[int]] = defaultdict(list)
        tool_failed: Counter[str] = Counter()
        llm_calls = 0
        errors: Counter[str] = Counter()
        for run in runs:
            for step in steps_by_run.get(run.query_run_id, []):
                node_durations[step.node.value].append(step.duration_ms)
                llm_calls += step.llm_calls
                if step.status.value != "succeeded":
                    node_failed[step.node.value] += 1
                if step.error_code:
                    errors[step.error_code] += 1
                for call in step.tool_calls:
                    tool_durations[call.tool.value].append(call.duration_ms)
                    if call.status not in ("ok", "partial"):
                        tool_failed[call.tool.value] += 1
            if run.error is not None:
                errors[run.error.code.value] += 1
        latencies = [run.latency_ms for run in runs if run.latency_ms is not None]
        tokens = [t for run in runs for t in token_use(run.token_usage)]
        order = {node.value: n for n, node in enumerate(GraphNode)}
        return AggregateView(
            runs=len(runs),
            since=min(run.created_at for run in runs),
            until=max(run.created_at for run in runs),
            status_counts=dict(Counter(str(run.status) for run in runs)),
            intent_counts=dict(Counter(run.intent.value for run in runs if run.intent)),
            plan_source_counts=dict(
                Counter(run.plan_source.value for run in runs if run.plan_source)
            ),
            model_ids=tuple(sorted({run.model_id for run in runs if run.model_id})),
            latency_p50_ms=_percentile(latencies, 0.5),
            latency_p95_ms=_percentile(latencies, 0.95),
            prompt_tokens=sum(t.prompt_tokens or 0 for t in tokens),
            completion_tokens=sum(t.completion_tokens or 0 for t in tokens),
            llm_calls=llm_calls,
            nodes=tuple(
                NodeStat(
                    node=node,
                    spans=len(values),
                    failed=node_failed[node],
                    mean_ms=int(sum(values) / len(values)),
                    p95_ms=_percentile(values, 0.95) or 0,
                )
                for node, values in sorted(node_durations.items(), key=lambda kv: order.get(kv[0], 99))
            ),
            tools=tuple(
                ToolStat(
                    tool=tool,
                    calls=len(values),
                    failed=tool_failed[tool],
                    mean_ms=int(sum(values) / len(values)),
                )
                for tool, values in sorted(tool_durations.items())
            ),
            error_codes=dict(errors.most_common(12)),
        )


__all__ = [
    "GRAPH_EDGES",
    "NODE_ROLES",
    "AggregateView",
    "NodeStat",
    "OverviewView",
    "RunSummaryView",
    "SpanView",
    "TokenUse",
    "ToolStat",
    "TraceAppService",
    "TraceDetailView",
    "spans_of",
    "token_use",
]
