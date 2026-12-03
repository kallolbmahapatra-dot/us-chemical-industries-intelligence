"""Trace dashboard (contract 1.4.0, Track B): real run records exposed as traces, with session isolation.

A research question runs through the composed backend and the real research graph (offline providers: fake SEC,
fake Qdrant, a scripted chat model). The trace the UI client then reads must be that run's stored records -- spans
in graph order, the executor's tool calls, evidence with SEC provenance, token usage -- and another visitor must get
neither the trace (404) nor its question (aggregates are counts and timings only).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from api_contract.models import ResearchRequest
from app.api.client import VisitorSession
from app.api.errors import ApiNotFoundError
from cii.agents.models import QueryRunRecord, QueryStepRecord
from cii.agents.repo import InMemoryQueryRunRepository
from cii.app_services.traces import TraceAppService
from cii.contracts.agent import ToolCallRecord
from cii.contracts.enums import GraphNode, QueryStepStatus, RunStatus, ToolName
from tests.e2e_offline.scenario import CIK, QUESTION
from tests.integration_app.harness import full_stack

GRAPH_ORDER = [n.value for n in GraphNode]


def _accepted(client) -> VisitorSession:  # type: ignore[no-untyped-def]
    visitor = VisitorSession()
    client.accept_advisory(visitor, client.get_advisory().data.version)
    return visitor


def test_a_research_run_becomes_a_trace_of_its_stored_steps(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        visitor = _accepted(client)
        run = client.run_research(visitor, ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        trace_id = run.state.query_id

        overview = client.list_traces(visitor).data
        assert [r.trace_id for r in overview.runs] == [trace_id]
        assert overview.runs[0].question and QUESTION[:20] in overview.runs[0].question
        assert {e.source for e in overview.graph} >= {"ingress", "policy_gate", "planner", "executor", "critic"}
        assert set(overview.node_roles) == set(GRAPH_ORDER)

        detail = client.get_trace(visitor, trace_id).data
        # The scripted model answers on the first draft, so the run visits every node once, in graph order.
        assert [s.node for s in detail.spans] == GRAPH_ORDER
        assert all(s.status == "succeeded" for s in detail.spans)
        assert [s.step_no for s in detail.spans] == list(range(1, len(detail.spans) + 1))
        assert all(s.parent_span_id == trace_id and s.span_id == f"{trace_id}:{s.step_no}" for s in detail.spans)
        offsets = [s.offset_ms for s in detail.spans]
        assert offsets == sorted(offsets) and offsets[0] == 0
        executor = next(s for s in detail.spans if s.node == "executor")
        assert [t.tool for t in executor.tool_calls] == ["hybrid_retrieve"]
        critic = next(s for s in detail.spans if s.node == "critic")
        assert [t.tool for t in critic.tool_calls] == ["validate_citations"]
        assert detail.summary.step_count == len(detail.spans)
        assert detail.summary.tool_call_count == len(executor.tool_calls)  # the run's stored count: plan tools
        assert detail.summary.status == "completed"
        assert detail.critic_verdict == "pass"
        assert detail.evidence and any(e.accession for e in detail.evidence)
        assert any(e.cited for e in detail.evidence)
        assert detail.answer_markdown


def test_another_visitor_cannot_open_the_trace_or_see_its_question(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        client = stack.client
        owner = _accepted(client)
        run = client.run_research(owner, ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        other = _accepted(client)

        with pytest.raises(ApiNotFoundError):
            client.get_trace(other, run.state.query_id)
        theirs = client.list_traces(other).data
        assert theirs.runs == []
        assert theirs.aggregate.runs == 1  # counted, anonymously
        body = theirs.model_dump_json()
        assert run.state.query_id not in body
        assert QUESTION not in body and QUESTION[:30] not in body
        with pytest.raises(ApiNotFoundError):
            client.get_trace(other, str(uuid4()))


# --- the service over stored records -------------------------------------------------------------


def _run(session_id, *, status=RunStatus.completed, latency=1000, created=None):  # type: ignore[no-untyped-def]
    return QueryRunRecord(
        query_run_id=uuid4(),
        session_id=session_id,
        origin="ui",
        query_text_redacted="What was Dow's revenue?",
        query_sha256="0" * 64,
        graph_version="cii-research-graph.v1",
        model_id="Qwen/Qwen3-8B",
        status=status,
        latency_ms=latency,
        token_usage={"synthesis": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 20, "estimated": False}},
        created_at=created or datetime(2026, 12, 3, tzinfo=UTC),
    )


def _step(run, n, node, *, status=QueryStepStatus.succeeded, ms=10, start_ms=0, tools=()):  # type: ignore[no-untyped-def]
    return QueryStepRecord(
        query_run_id=run.query_run_id,
        step_no=n,
        node=node,
        status=status,
        started_at=run.created_at + timedelta(milliseconds=start_ms),
        duration_ms=ms,
        input_digest="1" * 64,
        output_digest=None,
        llm_calls=1 if node is GraphNode.synthesizer else 0,
        tool_calls=list(tools),
    )


class _Session:
    def __init__(self) -> None:
        self.session_id = uuid4()


def test_aggregates_count_failures_and_percentiles_without_identifiers() -> None:
    repo = InMemoryQueryRunRepository()
    mine, theirs = _Session(), _Session()
    ok = _run(mine.session_id, latency=1000)
    bad = _run(theirs.session_id, status=RunStatus.failed, latency=9000, created=datetime(2026, 12, 3, 1, tzinfo=UTC))
    for record in (ok, bad):
        repo.start(record)
    call = ToolCallRecord(call_id="s1", tool=ToolName.compare_metrics, status="ok", duration_ms=40, error_code=None, result_ref=None)
    err = ToolCallRecord(call_id="s1", tool=ToolName.compare_metrics, status="error", duration_ms=60, error_code=None, result_ref=None)
    repo.add_step(_step(ok, 1, GraphNode.ingress))
    repo.add_step(_step(ok, 2, GraphNode.executor, ms=50, start_ms=20, tools=[call]))
    repo.add_step(_step(bad, 1, GraphNode.ingress))
    repo.add_step(_step(bad, 2, GraphNode.executor, status=QueryStepStatus.failed, ms=70, start_ms=15, tools=[err]))

    service = TraceAppService(repo)
    view = service.overview(mine)  # type: ignore[arg-type]
    assert [r.query_run_id for r in view.runs] == [ok.query_run_id]
    agg = view.aggregate
    assert agg.runs == 2 and agg.status_counts == {"completed": 1, "failed": 1}
    assert (agg.latency_p50_ms, agg.latency_p95_ms) == (1000, 9000)
    executor = next(n for n in agg.nodes if n.node == "executor")
    assert (executor.spans, executor.failed, executor.mean_ms) == (2, 1, 60)
    tool = agg.tools[0]
    assert (tool.tool, tool.calls, tool.failed, tool.mean_ms) == ("compare_metrics", 2, 1, 50)
    assert agg.prompt_tokens == 200 and agg.completion_tokens == 40
    dumped = json.dumps([str(v) for v in agg.__dict__.values()]) if hasattr(agg, "__dict__") else repr(agg)
    assert str(bad.query_run_id) not in repr(agg) and "Dow" not in repr(agg) and str(bad.query_run_id) not in dumped

    detail = service.detail(mine, ok.query_run_id)  # type: ignore[arg-type]
    assert detail is not None and [s.offset_ms for s in detail.spans] == [0, 20]
    assert detail.spans[1].tool_calls[0].tool is ToolName.compare_metrics
    assert service.detail(mine, bad.query_run_id) is None  # type: ignore[arg-type]
