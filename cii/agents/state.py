"""Typed agent state, skeleton increment (I §3; ADR-0011 decision 4; O §2 "state model").

Implemented: the I §3 models whose every field type already exists in ``cii.contracts`` or is a
plain type. They are transcribed field for field (names, types, defaults and constraints) from
I §3; ``tests/unit/agents/test_state.py`` parses I §3 and fails if a field name differs.

* ``TokenBudget``, ``Deadlines``, ``ErrorRecord`` (control and error records),
* ``PlanStep``, ``TimeScope``, ``Plan`` (the validated ``plan.v1`` that the planner produces and
  ``query_run.plan`` stores, E sql/0010),
* ``ToolCallRecord`` (executor bookkeeping).

One deliberate tightening, from the document that wins on such points (conventions §4: "Python
uses timezone-aware ``datetime`` only"): ``Deadlines.run_deadline`` and ``ErrorRecord.at`` are
``AwareDatetime``; I §3 writes ``datetime``.

Deliberately NOT implemented (each needs a contract that does not exist yet, so implementing it
would mean inventing a schema; see ``docs/implementation/m8-agent-skeleton.md``):

* ``AgentState`` — needs ``CapabilityFlags``, ``InputCheck``, ``QueryFilters`` (no model defined in
  F or I) and ``IssuerRef``, ``EvidenceItem``, ``CalculationResult``, ``DataWarning``,
  ``AnswerEnvelope`` (F §4.2/§4.5/§4.7/§4.8, not yet implemented).
* ``DraftAnswer`` — needs ``DraftSentence`` (no model defined in F or I).
* ``CriticReport`` — needs ``CitationReport`` and its ``Citation`` dependencies (F §4.7).
* ``PolicyResult`` — fully defined in I §3, but F §2.9 makes it the return type of the guardrails
  ``ScopePolicy``; by F's golden rule it belongs in ``cii.contracts`` and is added with that port.

These are data shapes only: no node, tool, prompt, model call or persistence lives here.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import AwareDatetime, Field, JsonValue

from cii.contracts.base import ContractModel
from cii.contracts.enums import ErrorCode, Intent, ModelCallPurpose, ToolName
from cii.contracts.ids import CIK

PLAN_VERSION = "plan.v1"  # F §7: persisted JSONB documents carry a schema version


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


__all__ = [
    "PLAN_VERSION",
    "Deadlines",
    "ErrorRecord",
    "Plan",
    "PlanStep",
    "TimeScope",
    "TokenBudget",
    "ToolCallRecord",
]
