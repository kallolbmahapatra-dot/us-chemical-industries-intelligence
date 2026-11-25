"""Typed agent state (I §3; ADR-0011 decision 4).

The I §3 models are contracts (``cii.contracts.agent``): they cross into persistence, evaluation
and the UI, so they are defined once there and re-exported here for the agent's modules. Nodes
return partial updates of ``AgentState``; the run-local data that must not be part of the state
(redacted text, unsanitized evidence, counters) lives in ``cii.agents.runtime.RunContext``.
"""

from __future__ import annotations

from cii.contracts.agent import (
    AgentState,
    CriticReport,
    Deadlines,
    ErrorRecord,
    Plan,
    PlanStep,
    PolicyResult,
    TimeScope,
    TokenBudget,
    ToolCallRecord,
)
from cii.contracts.citations import DraftAnswer

__all__ = [
    "AgentState",
    "CriticReport",
    "Deadlines",
    "DraftAnswer",
    "ErrorRecord",
    "Plan",
    "PlanStep",
    "PolicyResult",
    "TimeScope",
    "TokenBudget",
    "ToolCallRecord",
]
