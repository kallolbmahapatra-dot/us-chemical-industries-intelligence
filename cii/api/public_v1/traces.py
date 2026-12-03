"""Wire mapping of the trace dashboard (contract 1.4.0): ``cii.app_services.traces`` views -> models."""

from __future__ import annotations

from api_contract.models import traces as wt
from cii.app_services.traces import (
    GRAPH_EDGES,
    NODE_ROLES,
    AggregateView,
    OverviewView,
    RunSummaryView,
    TraceDetailView,
)


def _summary(view: RunSummaryView) -> wt.TraceRunSummary:
    return wt.TraceRunSummary(
        trace_id=str(view.query_run_id),
        created_at=view.created_at,
        completed_at=view.completed_at,
        status=view.status,
        intent=view.intent,
        policy_decision=view.policy_decision,
        plan_source=view.plan_source,
        model_id=view.model_id,
        step_count=view.step_count,
        tool_call_count=view.tool_call_count,
        latency_ms=view.latency_ms,
        prompt_tokens=view.prompt_tokens,
        completion_tokens=view.completion_tokens,
        question=view.question[:2000] if view.question else None,
        companies=list(view.companies),
    )


def _aggregate(view: AggregateView) -> wt.TraceAggregate:
    return wt.TraceAggregate(
        runs=view.runs,
        since=view.since,
        until=view.until,
        status_counts=dict(view.status_counts),
        intent_counts=dict(view.intent_counts),
        plan_source_counts=dict(view.plan_source_counts),
        model_ids=list(view.model_ids),
        latency_p50_ms=view.latency_p50_ms,
        latency_p95_ms=view.latency_p95_ms,
        prompt_tokens=view.prompt_tokens,
        completion_tokens=view.completion_tokens,
        llm_calls=view.llm_calls,
        nodes=[
            wt.TraceNodeStat(node=n.node, spans=n.spans, failed=n.failed, mean_ms=n.mean_ms, p95_ms=n.p95_ms)
            for n in view.nodes
        ],
        tools=[
            wt.TraceToolStat(tool=t.tool, calls=t.calls, failed=t.failed, mean_ms=t.mean_ms)
            for t in view.tools
        ],
        error_codes=dict(view.error_codes),
    )


def overview(view: OverviewView) -> wt.TraceOverview:
    return wt.TraceOverview(
        runs=[_summary(run) for run in view.runs],
        aggregate=_aggregate(view.aggregate),
        graph=[wt.TraceGraphEdge(source=s, target=t, condition=c) for s, t, c in GRAPH_EDGES],
        node_roles=dict(NODE_ROLES),
    )


def detail(view: TraceDetailView) -> wt.TraceDetail:
    trace_id = str(view.summary.query_run_id)
    return wt.TraceDetail(
        summary=_summary(view.summary),
        graph_version=view.graph_version[:60],
        prompt_strategy=view.prompt_strategy,
        prompt_versions={k[:40]: v[:60] for k, v in view.prompt_versions.items()},
        index_id=view.index_id,
        repair_count=view.repair_count,
        plan=[
            wt.TraceToolCall(call_id=step_id, tool=tool, status="planned", duration_ms=0)
            for step_id, tool in view.plan_steps
        ],
        spans=[
            wt.TraceSpan(
                span_id=f"{trace_id}:{span.step_no}",
                parent_span_id=trace_id,
                step_no=span.step_no,
                node=span.node,
                role=span.role,
                status=span.status,
                started_at=span.started_at,
                offset_ms=span.offset_ms,
                duration_ms=span.duration_ms,
                llm_calls=span.llm_calls,
                tool_calls=[
                    wt.TraceToolCall(
                        call_id=call.call_id[:16],
                        tool=call.tool.value,
                        status=call.status,
                        duration_ms=call.duration_ms,
                        error_code=call.error_code.value if call.error_code else None,
                    )
                    for call in span.tool_calls
                ],
                error_code=span.error_code,
            )
            for span in view.spans
        ],
        tokens=[
            wt.TraceTokenUse(
                stage=t.stage,
                calls=t.calls,
                prompt_tokens=t.prompt_tokens,
                completion_tokens=t.completion_tokens,
                estimated=t.estimated,
            )
            for t in view.tokens
        ],
        evidence=[
            wt.TraceEvidence(
                label=e.evidence_label,
                kind=e.evidence_kind.value,
                company=view.evidence_companies.get(str(e.issuer_id)) if e.issuer_id else None,
                accession=e.accession_number,
                form=e.form,
                filing_date=e.filing_date,
                period_end=e.report_period_end,
                section=e.section_code,
                sec_url=e.sec_document_url or e.sec_filing_index_url,
                quote_excerpt=e.quote_excerpt,
                cited=e.is_cited,
                citation_no=e.citation_no,
                validation_status=e.validation_status,
            )
            for e in view.evidence
        ],
        warnings=[wt.TraceWarning(code=c[:64], message=m[:300]) for c, m in view.warnings],
        critic_verdict=view.critic_verdict,
        critic_findings=list(view.critic_findings),
        citation_violations=list(view.citation_violations),
        error_code=view.error_code,
        error_message=view.error_message,
        answer_markdown=view.answer_markdown[:40000] if view.answer_markdown else None,
    )


__all__ = ["detail", "overview"]
