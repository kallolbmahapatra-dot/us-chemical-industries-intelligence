"""The routing table equals I §2 and I §5 (read-only parse of the sealed document)."""

from __future__ import annotations

import re
from collections import defaultdict

import pytest

from cii.agents.graph import (
    ENTRY,
    GRAPH_LEVEL_OUTCOMES,
    MAX_REPAIRS,
    RECURSION_LIMIT,
    TRANSITIONS,
    Condition,
    UnknownTransition,
    next_step,
)
from cii.contracts.enums import GraphNode, RunStatus
from tests.helpers import ARCHITECTURE

I_DOC = (ARCHITECTURE / "I_LANGGRAPH_WORKFLOW.md").read_text(encoding="utf-8")
END = "END"


def _i2_edges() -> set[tuple[str, str]]:
    block = I_DOC.split("## 2. Graph", 1)[1].split("```mermaid", 1)[1].split("```", 1)[0]
    edges: set[tuple[str, str]] = set()
    for line in block.splitlines():
        match = re.match(r'\s*(\w+)(?:\(\(.*?\)\))?\s*-->\s*(?:\|"[^"]*"\|\s*)?(\w+)', line)
        if match:
            source, target = match.groups()
            edges.add(("START" if source == "S" else source, END if target == "T" else target))
    return edges


def _i5_rows() -> list[tuple[str, str, str, set[str]]]:
    section = I_DOC.split("## 5. State transitions and terminal status", 1)[1].split("\n## 6.", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("| ") or line.startswith("| From") or "---" in line:
            continue
        source, condition, target, status = (cell.strip() for cell in line.strip("|").split(" | "))
        rows.append((source, condition, target.split()[0], set(re.findall(r"`(\w+)`", status))))
    return rows


def test_the_edge_set_equals_the_i2_diagram() -> None:
    ours = {(t.source.value, t.target.value if t.target else END) for t in TRANSITIONS}
    assert ours | {("START", ENTRY.value)} == _i2_edges()


def test_every_i5_row_is_implemented_with_its_targets_and_terminal_statuses() -> None:
    grouped: dict[tuple[str, str], tuple[set[str], set[str]]] = defaultdict(lambda: (set(), set()))
    for t in TRANSITIONS:
        if t.source is GraphNode.finalize:
            continue  # finalize's exit is drawn in I §2, not listed in I §5
        targets, statuses = grouped[(t.source.value, t.spec)]
        targets.add(t.target.value if t.target else END)
        if t.terminal_status is not None:
            statuses.add(t.terminal_status.value)
    expected = {
        (source, condition): ({target}, statuses)
        for source, condition, target, statuses in _i5_rows()
        if source != "any"
    }
    assert dict(grouped) == expected


def test_graph_level_outcomes_equal_the_i5_any_rows() -> None:
    expected = {}
    for source, condition, _target, statuses in _i5_rows():
        if source == "any":
            for part in condition.split(" / "):
                expected[part] = statuses
    assert {o.condition: {o.terminal_status.value} for o in GRAPH_LEVEL_OUTCOMES} == expected


def test_every_run_status_is_reachable_and_only_finalize_ends_a_run() -> None:
    statuses = {t.terminal_status for t in TRANSITIONS if t.terminal_status is not None}
    statuses |= {o.terminal_status for o in GRAPH_LEVEL_OUTCOMES}
    assert statuses == set(RunStatus)
    for t in TRANSITIONS:
        assert (t.terminal_status is not None) == (t.target is GraphNode.finalize)
    assert [t.target for t in TRANSITIONS if t.source is GraphNode.finalize] == [None]


def test_routing_keys_are_unique_and_lookup_is_deterministic() -> None:
    keys = [(t.source, t.condition) for t in TRANSITIONS]
    assert len(keys) == len(set(keys))
    for t in TRANSITIONS:
        assert next_step(t.source, t.condition) is t


def _walk(conditions: list[Condition]) -> tuple[list[GraphNode], RunStatus | None]:
    node, visited, status, repairs = ENTRY, [ENTRY], None, 0
    for condition in conditions:
        transition = next_step(node, condition, repairs=repairs)
        repairs += transition.condition is Condition.critic_repair
        status = transition.terminal_status or status
        if transition.target is None:
            return visited, status
        node = transition.target
        visited.append(node)
    raise AssertionError("walk did not reach END")


@pytest.mark.parametrize(
    ("conditions", "length", "status"),
    [
        ([Condition.ok, Condition.refuse, Condition.done], 3, RunStatus.refused),
        ([Condition.ok, Condition.allow, Condition.plan_valid, Condition.evidence_available,
          Condition.draft, Condition.critic_pass, Condition.done], 7, RunStatus.completed),
        ([Condition.ok, Condition.allow, Condition.plan_valid, Condition.evidence_available,
          Condition.draft, Condition.critic_repair, Condition.draft, Condition.critic_pass,
          Condition.done], 9, RunStatus.completed),
    ],
    ids=["refusal", "normal", "one-repair"],
)
def test_the_i2_path_lengths_fit_under_the_recursion_limit(
    conditions: list[Condition], length: int, status: RunStatus
) -> None:
    visited, final = _walk(conditions)
    assert len(visited) == length < RECURSION_LIMIT
    assert final is status


def test_the_longest_possible_path_is_nine_node_executions() -> None:
    def longest(node: GraphNode, repairs: int) -> int:
        best = 0
        for t in TRANSITIONS:
            if t.source is not node:
                continue
            if t.condition is Condition.critic_repair and repairs >= MAX_REPAIRS:
                continue
            extra = 0 if t.target is None else longest(t.target, repairs + (
                t.condition is Condition.critic_repair))
            best = max(best, extra)
        return 1 + best

    assert longest(ENTRY, 0) == 9 < RECURSION_LIMIT


def test_a_second_repair_and_unknown_edges_are_refused() -> None:
    assert next_step(GraphNode.critic, Condition.critic_repair, repairs=0).target is (
        GraphNode.synthesizer
    )
    with pytest.raises(UnknownTransition, match="only once"):
        next_step(GraphNode.critic, Condition.critic_repair, repairs=1)
    for source, condition in [(GraphNode.finalize, Condition.critic_pass),
                              (GraphNode.ingress, Condition.draft),
                              (GraphNode.critic, Condition.plan_valid)]:
        with pytest.raises(UnknownTransition):
            next_step(source, condition)
    with pytest.raises(ValueError):
        next_step("teleport", Condition.ok)  # type: ignore[arg-type]


def test_every_node_is_reachable_from_entry_and_can_reach_end() -> None:
    reachable, frontier = {ENTRY}, [ENTRY]
    while frontier:
        node = frontier.pop()
        for t in TRANSITIONS:
            if t.source is node and t.target is not None and t.target not in reachable:
                reachable.add(t.target)
                frontier.append(t.target)
    assert reachable == set(GraphNode)
    assert {t.source for t in TRANSITIONS} == set(GraphNode)
