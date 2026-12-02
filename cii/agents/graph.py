"""The bounded research graph (I §2, §5, §9; ADR-0011 decisions 1, 2, 6).

``TRANSITIONS`` is the routing table of I §2, transcribed from the I §5 state-transition table
(ported unchanged from the M8 skeleton). ``next_step(node, condition)`` returns the transition a
conditional edge takes; it is pure. The LangGraph ``StateGraph`` built by ``build_graph`` routes
every conditional edge through ``next_step``; ``condition_after`` derives the condition from the
state a node returned. An unexpected exception in a node becomes ``failed`` and routes straight to
``finalize`` (I §5 "any").

``instrument`` wraps a node for one run: it computes the I §9 loop digest
``sha256(node || canonical_json(relevant inputs))`` (a digest seen before raises ``LoopDetected``,
which the caller turns into an abstention outside the graph), increments ``step_count``, records
the ``query_step`` row and keeps the latest state snapshot.

``run_graph`` passes ``{"recursion_limit": RECURSION_LIMIT}`` on every invocation (I header);
``GraphRecursionError`` is left to the caller (abstention envelope with ``GRAPH_STEP_LIMIT``). No
checkpointer is attached: state lives only inside one invocation (D-28 forbids a persistent one,
and nothing in a run needs to resume).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, cast

from langgraph.graph import END, START, StateGraph

from cii.agents.models import QueryStepRecord
from cii.agents.nodes.common import AgentServices
from cii.agents.runtime import NodeCounters, RunContext
from cii.contracts.agent import AgentState, ErrorRecord
from cii.contracts.enums import (
    CriticVerdict,
    ErrorCode,
    GraphNode,
    QueryStepStatus,
    RunStatus,
)
from cii.contracts.errors import CIIError
from cii.contracts.ids import canonical_json, sha256_hex

_LOG = logging.getLogger("cii.agents")

RECURSION_LIMIT = 10  # I header and §2 "Hard cap"; ADR-0011 decision 2
MAX_REPAIRS = 1  # I §2 "repair - only if repairs = 0"; I §6 "Critic repair loop: 1"
ENTRY = GraphNode.ingress


class Condition(StrEnum):
    """Routing conditions. Each value names one condition of the I §5 table."""

    ok = "ok"
    input_invalid = "input_invalid"
    session_rate_limited = "session_rate_limited"
    allow = "allow"
    refuse = "refuse"
    clarify = "clarify"
    plan_valid = "plan_valid"
    deadline_exhausted = "deadline_exhausted"
    token_budget_exhausted = "token_budget_exhausted"
    evidence_available = "evidence_available"
    nothing_usable = "nothing_usable"
    draft = "draft"
    malformed_after_repair = "malformed_after_repair"
    timeout = "timeout"
    critic_pass = "critic_pass"
    critic_repair = "critic_repair"
    critic_abstain = "critic_abstain"
    critic_refuse = "critic_refuse"
    done = "done"


@dataclass(frozen=True, slots=True)
class Transition:
    source: GraphNode
    condition: Condition
    target: GraphNode | None  # None = END (the graph's terminal "done", I §2)
    terminal_status: RunStatus | None  # set exactly when the run ends at finalize (I §5)
    spec: str  # the I §5 "Condition" cell, verbatim (I §2 for finalize's exit)


_N, _S = GraphNode, RunStatus
_R1 = "input invalid (`INPUT_*`) / session rate limit (`SESSION_RATE_LIMITED`)"
_R7 = "deadline/token budget exhausted"
_R11 = "malformed after format repair, timeout"

TRANSITIONS: tuple[Transition, ...] = (
    Transition(_N.ingress, Condition.input_invalid, _N.finalize, _S.failed, _R1),
    Transition(_N.ingress, Condition.session_rate_limited, _N.finalize, _S.budget_exhausted, _R1),
    Transition(_N.ingress, Condition.ok, _N.policy_gate, None, "ok"),
    Transition(_N.policy_gate, Condition.refuse, _N.finalize, _S.refused, "`refuse_*`"),
    Transition(
        _N.policy_gate,
        Condition.clarify,
        _N.finalize,
        _S.needs_clarification,
        "`clarify` (e.g. no research-ready issuer selected for an issuer-specific question, "
        "ambiguous issuer mention)",
    ),
    Transition(_N.policy_gate, Condition.allow, _N.planner, None, "`allow`"),
    Transition(_N.planner, Condition.plan_valid, _N.executor, None, "valid plan (any source)"),
    Transition(_N.planner, Condition.deadline_exhausted, _N.finalize, _S.timed_out, _R7),
    Transition(_N.planner, Condition.token_budget_exhausted, _N.finalize, _S.budget_exhausted, _R7),
    Transition(
        _N.executor,
        Condition.evidence_available,
        _N.synthesizer,
        None,
        "≥ 1 evidence item or calculation",
    ),
    Transition(_N.executor, Condition.nothing_usable, _N.finalize, _S.abstained, "nothing usable"),
    Transition(_N.synthesizer, Condition.draft, _N.critic, None, "draft"),
    Transition(_N.synthesizer, Condition.malformed_after_repair, _N.finalize, _S.abstained, _R11),
    Transition(_N.synthesizer, Condition.timeout, _N.finalize, _S.timed_out, _R11),
    Transition(_N.critic, Condition.critic_pass, _N.finalize, _S.completed, "pass"),
    Transition(
        _N.critic,
        Condition.critic_repair,
        _N.synthesizer,
        None,
        "repair and `repairs = 0` and time left",
    ),
    Transition(_N.critic, Condition.critic_abstain, _N.finalize, _S.abstained, "abstain"),
    Transition(_N.critic, Condition.critic_refuse, _N.finalize, _S.refused, "refuse"),
    Transition(_N.finalize, Condition.done, None, None, "finalize --> done (I §2)"),
)


@dataclass(frozen=True, slots=True)
class GraphLevelOutcome:
    """I §5 rows whose "From" is *any*: they end the run from any node."""

    condition: str  # verbatim I §5 cell part
    terminal_status: RunStatus
    error_code: ErrorCode | None
    inside_graph: bool  # False: handled by the caller around the graph invocation


GRAPH_LEVEL_OUTCOMES: tuple[GraphLevelOutcome, ...] = (
    GraphLevelOutcome("unexpected exception", RunStatus.failed, None, True),
    GraphLevelOutcome(
        "`GraphRecursionError`", RunStatus.abstained, ErrorCode.GRAPH_STEP_LIMIT, False
    ),
    GraphLevelOutcome("loop detected", RunStatus.abstained, ErrorCode.GRAPH_LOOP_DETECTED, False),
)

_BY_KEY: dict[tuple[GraphNode, Condition], Transition] = {
    (t.source, t.condition): t for t in TRANSITIONS
}


class UnknownTransition(ValueError):
    """The graph of I §2 has no edge for this node and condition."""


class LoopDetected(Exception):
    """A node was about to run on inputs it already saw (I §9)."""

    def __init__(self, node: GraphNode) -> None:
        super().__init__(f"loop detected at {node.value}")
        self.node = node


def next_step(source: GraphNode, condition: Condition, *, repairs: int = 0) -> Transition:
    """The transition taken from ``source`` when ``condition`` holds (I §5).

    ``repairs`` is the number of critic repairs already made; a second repair is not an edge of
    the graph (I §2: "repair - only if repairs = 0").
    """
    transition = _BY_KEY.get((GraphNode(source), Condition(condition)))
    if transition is None:
        raise UnknownTransition(f"no edge from {source} on {condition}")
    if transition.condition is Condition.critic_repair and repairs >= MAX_REPAIRS:
        raise UnknownTransition("the critic may request a repair only once (I §2)")
    return transition


def condition_after(node: GraphNode, state: AgentState) -> Condition:
    """The I §5 condition that holds after ``node`` produced ``state``."""
    status = state.status
    running = status == "running"
    if node is GraphNode.ingress:
        if running:
            return Condition.ok
        if status == RunStatus.budget_exhausted:
            return Condition.session_rate_limited
        return Condition.input_invalid
    if node is GraphNode.policy_gate:
        if running:
            return Condition.allow
        return Condition.clarify if status == RunStatus.needs_clarification else Condition.refuse
    if node is GraphNode.planner:
        if running and state.plan is not None:
            return Condition.plan_valid
        if status == RunStatus.budget_exhausted:
            return Condition.token_budget_exhausted
        return Condition.deadline_exhausted
    if node is GraphNode.executor:
        return Condition.evidence_available if running else Condition.nothing_usable
    if node is GraphNode.synthesizer:
        if running and state.draft is not None:
            return Condition.draft
        return Condition.timeout if status == RunStatus.timed_out else Condition.malformed_after_repair
    if node is GraphNode.critic:
        verdict = state.critic.verdict if state.critic is not None else None
        if running and verdict is CriticVerdict.repair:
            return Condition.critic_repair
        if status == RunStatus.completed and verdict is CriticVerdict.passed:
            return Condition.critic_pass
        if status == RunStatus.refused:
            return Condition.critic_refuse
        return Condition.critic_abstain
    return Condition.done


NodeFn = Callable[[AgentState], dict[str, Any]]
NodeImpl = Callable[[AgentState, AgentServices, RunContext], dict[str, Any]]


def _router(node: GraphNode) -> Callable[[AgentState], str]:
    def route(state: AgentState) -> str:
        if state.status == RunStatus.failed and node is not GraphNode.ingress:
            return GraphNode.finalize.value  # I §5 "any | unexpected exception"
        # ``repairs`` counts repairs already made; the synthesizer increments it when it repairs.
        condition = condition_after(node, state)
        if condition is Condition.critic_repair and state.repairs >= MAX_REPAIRS:
            # A second repair would cycle synthesizer -> critic again: that is the loop I §9 guards
            # against, so the run abstains as a loop (the critic itself never asks twice).
            raise LoopDetected(node)
        transition = next_step(node, condition, repairs=state.repairs)
        return transition.target.value if transition.target is not None else END

    return route


def _targets(node: GraphNode) -> list[str]:
    targets = {t.target.value for t in TRANSITIONS if t.source is node and t.target is not None}
    targets.add(GraphNode.finalize.value)
    return sorted(targets)


def build_graph(nodes: Mapping[GraphNode, NodeFn]) -> Any:
    """The compiled I §2 ``StateGraph`` over ``AgentState`` with the given node callables."""
    graph = StateGraph(AgentState)
    for node in GraphNode:
        graph.add_node(node.value, cast(Any, nodes[node]))
    graph.add_edge(START, ENTRY.value)
    for node in GraphNode:
        if node is GraphNode.finalize:
            continue
        graph.add_conditional_edges(node.value, _router(node), _targets(node))
    graph.add_edge(GraphNode.finalize.value, END)
    return graph.compile()


def run_graph(compiled: Any, state: AgentState) -> AgentState:
    """One invocation with the explicit recursion limit (I header; ADR-0011 decision 2)."""
    out = compiled.invoke(state, {"recursion_limit": RECURSION_LIMIT})
    return AgentState.model_validate(out)


def _relevant(node: GraphNode, state: AgentState) -> Any:
    if node is GraphNode.ingress:
        return {"run": state.query_run_id}
    if node is GraphNode.policy_gate:
        return {"input": state.input_check}
    if node is GraphNode.planner:
        return {"text": state.user_text, "scope": [ref.issuer_id for ref in state.scope]}
    if node is GraphNode.executor:
        return {"plan": state.plan}
    if node is GraphNode.synthesizer:
        return {
            "evidence": [item.label for item in state.evidence],
            "calculations": [calc.calc_id for calc in state.calculations],
            "repair": list(state.critic.repair_instructions) if state.critic is not None else [],
        }
    if node is GraphNode.critic:
        # The repair count is an input: the critic checks a repaired draft once more even when the model
        # returned the same text (I §6 line 204: "the critic does not request another repair and strips
        # or abstains"). Without it an identical repaired draft repeated the digest and the run abstained
        # as a loop before the critic could strip, answer from the engine or abstain with its reason. The
        # one-repair cap still bounds the cycle; the same draft at the same repair count is still a loop.
        return {"draft": state.draft.text if state.draft is not None else None, "repairs": state.repairs}
    return {"status": str(state.status)}


def node_digest(node: GraphNode, state: AgentState) -> str:
    """I §9: ``sha256(node || canonical_json(relevant inputs))``."""
    return sha256_hex(node.value + canonical_json(_relevant(node, state)))


def _output_digest(update: Mapping[str, Any]) -> str | None:
    try:
        return sha256_hex(canonical_json(dict(update)))
    except (TypeError, ValueError):
        return None


def instrument(
    node: GraphNode, impl: NodeImpl, services: AgentServices, run: RunContext
) -> NodeFn:
    def wrapped(state: AgentState) -> dict[str, Any]:
        run.node = NodeCounters()
        started = services.clock.now()
        digest = node_digest(node, state)
        if digest in state.visited_digests:
            run.last_state = state
            raise LoopDetected(node)
        failed = False
        try:
            update = impl(state, services, run)
        except LoopDetected:
            raise
        except Exception as exc:  # noqa: BLE001 - I §5: unexpected exception -> failed
            _LOG.error(
                "agent node failed", extra={"node": node.value, "error_type": type(exc).__name__}
            )
            failed = True
            run.terminal_template = "failed"
            run.node.error_code = ErrorCode.TOOL_FAILED
            update = {
                "status": RunStatus.failed,
                "errors": [
                    *state.errors,
                    ErrorRecord(
                        node=node.value,
                        code=ErrorCode.TOOL_FAILED,
                        retryable=False,
                        message="Unexpected failure in the research workflow.",
                        at=services.clock.now(),
                    ),
                ],
            }
        output_digest = _output_digest(update)
        update = {
            **update,
            "step_count": state.step_count + 1,
            "visited_digests": [*state.visited_digests, digest],
            "budget": run.budget,
        }
        new_status = update.get("status", state.status)
        if failed or (new_status == RunStatus.failed and node is not GraphNode.finalize):
            step_status = QueryStepStatus.failed
        elif new_status == RunStatus.timed_out and node is not GraphNode.finalize:
            step_status = QueryStepStatus.timed_out
        elif (
            new_status == RunStatus.budget_exhausted
            and node in (GraphNode.planner, GraphNode.synthesizer)
            and run.node.llm_calls == 0
        ):
            step_status = QueryStepStatus.skipped
        else:
            step_status = QueryStepStatus.succeeded
        error_code = run.node.error_code
        if error_code is None and step_status is not QueryStepStatus.succeeded:
            errors = update.get("errors") or []
            if len(errors) > len(state.errors):
                error_code = errors[-1].code
        duration = int((services.clock.now() - started).total_seconds() * 1000)
        step_no = state.step_count + 1
        if step_no <= 10:
            try:
                services.repo.add_step(
                    QueryStepRecord(
                        query_run_id=run.query_run_id,
                        step_no=step_no,
                        node=node,
                        status=step_status,
                        started_at=started,
                        duration_ms=max(duration, 0),
                        input_digest=digest,
                        output_digest=output_digest,
                        llm_calls=run.node.llm_calls,
                        tool_calls=list(run.node.tool_calls),
                        error_code=error_code.value if error_code is not None else None,
                    )
                )
            except CIIError:
                _LOG.warning("query_step not persisted", extra={"node": node.value})
        run.last_state = state.model_copy(update=update)
        return update

    return wrapped


__all__ = [
    "ENTRY",
    "GRAPH_LEVEL_OUTCOMES",
    "MAX_REPAIRS",
    "RECURSION_LIMIT",
    "TRANSITIONS",
    "Condition",
    "GraphLevelOutcome",
    "LoopDetected",
    "Transition",
    "UnknownTransition",
    "build_graph",
    "condition_after",
    "instrument",
    "next_step",
    "node_digest",
    "run_graph",
]
