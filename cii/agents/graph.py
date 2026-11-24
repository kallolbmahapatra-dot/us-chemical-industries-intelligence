"""Agent graph wiring, skeleton increment: nodes, edges and terminal statuses as data (I §2, §5).

What this is: the routing table of the bounded graph of I §2 and ADR-0011 decision 1, transcribed
from the I §5 state-transition table. ``next_step(node, condition)`` returns the transition a
conditional edge takes; it is pure and deterministic. ``tests/unit/agents/test_graph.py`` parses
I §2 (the mermaid edges) and I §5 (the table) from the sealed document and fails if the table here
differs from either.

What this is not: a graph runner. The LangGraph ``StateGraph`` is not built here, because LangGraph
is not a project dependency and no decision pins a version of it (D-30 pins versions at M1; none
was pinned for LangGraph). Writing an orchestrator instead would be a parallel implementation of
what ADR-0011 assigns to LangGraph. When LangGraph is added, each node's conditional-edge router
returns ``next_step(node, condition).target`` (``None`` meaning ``END``), and the invocation passes
``{"recursion_limit": RECURSION_LIMIT}`` (I header, ADR-0011 decision 2).

There are no node implementations: nodes, tools, prompts and model calls stay gated on the M6 and
M7 exits (O §2). Deciding *which* condition holds (for example "time left" before the critic's
repair, I §7) is node logic and is not implemented here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from cii.contracts.enums import ErrorCode, GraphNode, RunStatus

RECURSION_LIMIT = 10  # I header and §2 "Hard cap"; ADR-0011 decision 2
MAX_REPAIRS = 1  # I §2 "repair - only if repairs = 0"; I §6 "Critic repair loop: 1"
ENTRY = GraphNode.ingress


class Condition(StrEnum):
    """Routing conditions. Each value names one condition of the I §5 table (see ``Transition.spec``)."""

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
        _N.policy_gate, Condition.clarify, _N.finalize, _S.needs_clarification,
        "`clarify` (e.g. no research-ready issuer selected for an issuer-specific question, "
        "ambiguous issuer mention)",
    ),
    Transition(_N.policy_gate, Condition.allow, _N.planner, None, "`allow`"),
    Transition(_N.planner, Condition.plan_valid, _N.executor, None, "valid plan (any source)"),
    Transition(_N.planner, Condition.deadline_exhausted, _N.finalize, _S.timed_out, _R7),
    Transition(_N.planner, Condition.token_budget_exhausted, _N.finalize, _S.budget_exhausted, _R7),
    Transition(
        _N.executor, Condition.evidence_available, _N.synthesizer, None,
        "≥ 1 evidence item or calculation",
    ),
    Transition(_N.executor, Condition.nothing_usable, _N.finalize, _S.abstained, "nothing usable"),
    Transition(_N.synthesizer, Condition.draft, _N.critic, None, "draft"),
    Transition(_N.synthesizer, Condition.malformed_after_repair, _N.finalize, _S.abstained, _R11),
    Transition(_N.synthesizer, Condition.timeout, _N.finalize, _S.timed_out, _R11),
    Transition(_N.critic, Condition.critic_pass, _N.finalize, _S.completed, "pass"),
    Transition(
        _N.critic, Condition.critic_repair, _N.synthesizer, None,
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
    # I §5: "unexpected exception -> finalize -> failed (generic message; error logged)".
    GraphLevelOutcome("unexpected exception", RunStatus.failed, None, True),
    # I §2 "Hard cap": GraphRecursionError -> abstention envelope with GRAPH_STEP_LIMIT.
    GraphLevelOutcome("`GraphRecursionError`", RunStatus.abstained, ErrorCode.GRAPH_STEP_LIMIT,
                      False),
    # I §9: a digest seen before -> GRAPH_LOOP_DETECTED -> finalize (abstain).
    GraphLevelOutcome("loop detected", RunStatus.abstained, ErrorCode.GRAPH_LOOP_DETECTED, False),
)

_BY_KEY: dict[tuple[GraphNode, Condition], Transition] = {
    (t.source, t.condition): t for t in TRANSITIONS
}


class UnknownTransition(ValueError):
    """The graph of I §2 has no edge for this node and condition."""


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


__all__ = [
    "ENTRY",
    "GRAPH_LEVEL_OUTCOMES",
    "MAX_REPAIRS",
    "RECURSION_LIMIT",
    "TRANSITIONS",
    "Condition",
    "GraphLevelOutcome",
    "Transition",
    "UnknownTransition",
    "next_step",
]
