"""The skeleton's state models equal I §3 (read-only parse of the sealed document) and validate."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

import pytest
from pydantic import BaseModel, ValidationError

from cii.agents.json_extract import extract_json_object
from cii.agents.state import (
    PLAN_VERSION,
    Deadlines,
    ErrorRecord,
    Plan,
    PlanStep,
    TimeScope,
    TokenBudget,
    ToolCallRecord,
)
from cii.contracts.enums import ErrorCode, Intent, ModelCallPurpose, ToolName
from tests.helpers import ARCHITECTURE

I_DOC = (ARCHITECTURE / "I_LANGGRAPH_WORKFLOW.md").read_text(encoding="utf-8")
CONVENTIONS = (ARCHITECTURE / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")
I3_BLOCK = I_DOC.split("## 3. Typed state", 1)[1].split("```python", 1)[1].split("```", 1)[0]
FIELD = re.compile(r"^\s*([a-z_][a-z0-9_]*)\s*:")
IMPLEMENTED: tuple[type[BaseModel], ...] = (
    TokenBudget, Deadlines, ErrorRecord, PlanStep, TimeScope, Plan, ToolCallRecord,
)


def _class_block(name: str) -> str:
    match = re.search(rf"^class {name}\(\w+\):.*?\n(.*?)(?=^\S|\Z)", I3_BLOCK,
                      re.MULTILINE | re.DOTALL)
    assert match, f"{name} not found in I §3"
    return match.group(1)


def _i3_fields(name: str) -> list[str]:
    fields: list[str] = []
    for line in _class_block(name).splitlines():
        for piece in line.split("#", 1)[0].split(";"):
            found = FIELD.match(piece)
            if found:
                fields.append(found.group(1))
    return fields


def _i3_literal(name: str, field: str) -> set[object]:
    match = re.search(rf"\b{field}:\s*Literal\[(.*?)\]", _class_block(name), re.DOTALL)
    assert match, f"{name}.{field} is not a Literal in I §3"
    strings = re.findall(r'"([^"]+)"', match.group(1))
    return set(strings) if strings else {int(n) for n in re.findall(r"\d+", match.group(1))}


def _literal_args(model: type[BaseModel], field: str) -> set[object]:
    annotation = model.model_fields[field].annotation
    args = getattr(annotation, "__args__", ())
    # ``Literal[...] | None`` nests the Literal one level down.
    literal = next((a for a in args if getattr(a, "__args__", None)), annotation)
    return {a for a in getattr(literal, "__args__", ()) if a is not None and a is not type(None)}


@pytest.mark.parametrize("model", IMPLEMENTED, ids=lambda m: m.__name__)
def test_field_names_and_order_equal_i3(model: type[BaseModel]) -> None:
    assert list(model.model_fields) == _i3_fields(model.__name__)


@pytest.mark.parametrize(
    ("model", "field"),
    [(PlanStep, "tool"), (TimeScope, "kind"), (TimeScope, "fiscal_quarter"),
     (Plan, "plan_version"), (Plan, "answer_style"), (ToolCallRecord, "status")],
)
def test_literal_value_sets_equal_i3(model: type[BaseModel], field: str) -> None:
    assert _literal_args(model, field) == _i3_literal(model.__name__, field)


def test_planner_visible_tools_are_tool_name_without_the_critic_only_tool() -> None:
    # F §5: "Planner-visible tools are the first six"; validate_citations is critic-only.
    assert _literal_args(PlanStep, "tool") == {t.value for t in ToolName} - {"validate_citations"}


def test_time_scope_kinds_equal_conventions_plan_time_scope_kind() -> None:
    row = next(line for line in CONVENTIONS.splitlines() if line.startswith("| `PlanTimeScopeKind` |"))
    assert _literal_args(TimeScope, "kind") == set(re.findall(r"`([^`]+)`", row.split("|")[2]))


def _plan(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "plan_version": PLAN_VERSION,
        "intent": "risk_regulatory",
        "target_ciks": ["0000029915"],
        "time_scope": {"kind": "latest_fy"},
        "steps": [
            {
                "step_id": "s1",
                "tool": "hybrid_retrieve",
                "args": {"query_text": "climate regulation risk", "issuer_ciks": ["0000029915"],
                         "section_codes": ["10K.ITEM_1A"], "fiscal_years": [2025]},
                "purpose": "risk factors",
            }
        ],
        "answer_style": "narrative",
    }
    values.update(overrides)
    return values


def test_a_valid_plan_v1_validates_and_round_trips_through_json() -> None:
    plan = Plan.model_validate(_plan())
    assert plan.intent is Intent.risk_regulatory
    assert plan.steps[0].depends_on == []
    assert Plan.model_validate_json(plan.model_dump_json()) == plan


def test_i43_order_json_extraction_then_pydantic_plan() -> None:
    import json

    text = "\x60\x60\x60json\n" + json.dumps(_plan()) + "\n\x60\x60\x60"
    assert Plan.model_validate(extract_json_object(text)) == Plan.model_validate(_plan())


@pytest.mark.parametrize(
    "overrides",
    [
        {"plan_version": "plan.v2"},
        {"intent": "investment_advice"},
        {"answer_style": "essay"},
        {"target_ciks": ["29915"]},
        {"target_ciks": [f"{n:010d}" for n in range(13)]},
        {"steps": [{"step_id": f"s{n}", "tool": "catalogue_lookup", "args": {}, "purpose": "x"}
                   for n in range(1, 8)]},
        {"steps": [{"step_id": "s7", "tool": "catalogue_lookup", "args": {}, "purpose": "x"}]},
        {"steps": [{"step_id": "s1r", "tool": "catalogue_lookup", "args": {}, "purpose": "x"}]},
        {"steps": [{"step_id": "s1", "tool": "validate_citations", "args": {}, "purpose": "x"}]},
        {"steps": [{"step_id": "s1", "tool": "catalogue_lookup", "args": {}, "purpose": "x" * 121}]},
        {"steps": [{"step_id": "s1", "tool": "catalogue_lookup", "args": {}, "purpose": "x",
                    "reasoning": "hidden"}]},
        {"time_scope": {"kind": "fiscal_quarter", "fiscal_quarter": 4}},
        {"time_scope": {"kind": "next_year"}},
        {"notes": "extra field"},
    ],
)
def test_plans_outside_plan_v1_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Plan.model_validate(_plan(**overrides))


def test_plan_bounds_accept_the_limits() -> None:
    six = [{"step_id": f"s{n}", "tool": "catalogue_lookup", "args": {}, "purpose": "x" * 120}
           for n in range(1, 7)]
    assert len(Plan.model_validate(_plan(steps=six)).steps) == 6
    assert Plan.model_validate(_plan(steps=[], intent="help")).steps == []
    twelve = [f"{n:010d}" for n in range(12)]
    assert len(Plan.model_validate(_plan(target_ciks=twelve)).target_ciks) == 12


def test_models_are_frozen_contract_models() -> None:
    plan = Plan.model_validate(_plan())
    with pytest.raises(ValidationError):
        plan.intent = Intent.help  # type: ignore[misc]


def test_deadlines_require_timezone_aware_datetimes_and_known_keys() -> None:
    deadlines = Deadlines(
        run_deadline=datetime(2026, 11, 24, 12, 0, 90 % 60, tzinfo=UTC),
        llm_timeout_s={ModelCallPurpose.planner: 30.0, ModelCallPurpose.synthesis: 45.0},
        tool_timeout_s={ToolName.hybrid_retrieve: 10.0},
    )
    assert deadlines.llm_timeout_s[ModelCallPurpose.planner] == 30.0
    with pytest.raises(ValidationError):  # conventions §4: timezone-aware datetimes only
        Deadlines(run_deadline=datetime(2026, 11, 24, 12, 0), llm_timeout_s={}, tool_timeout_s={})
    with pytest.raises(ValidationError):
        Deadlines(run_deadline=datetime(2026, 11, 24, tzinfo=UTC),
                  llm_timeout_s={"brainstorm": 5.0}, tool_timeout_s={})
    with pytest.raises(ValidationError):
        Deadlines(run_deadline=datetime(2026, 11, 24, tzinfo=UTC), llm_timeout_s={},
                  tool_timeout_s={"web_search": 5.0})


def test_error_record_and_tool_call_record() -> None:
    record = ErrorRecord(node="executor", code=ErrorCode.TOOL_TIMEOUT, retryable=True,
                         message="hybrid_retrieve timed out", at=datetime(2026, 11, 24, tzinfo=UTC))
    assert record.code is ErrorCode.TOOL_TIMEOUT
    with pytest.raises(ValidationError):
        ErrorRecord(node="executor", code="TOOL_EXPLODED", retryable=True, message="x",
                    at=datetime(2026, 11, 24, tzinfo=UTC))
    call = ToolCallRecord(call_id="s1", tool=ToolName.hybrid_retrieve, status="ok", duration_ms=12,
                          error_code=None, result_ref="E1,E2")
    assert call.status == "ok"
    with pytest.raises(ValidationError):  # error_code and result_ref are required (nullable)
        ToolCallRecord(call_id="s1", tool="hybrid_retrieve", status="ok", duration_ms=1)
    with pytest.raises(ValidationError):
        ToolCallRecord(call_id="s1", tool="hybrid_retrieve", status="cancelled", duration_ms=1,
                       error_code=None, result_ref=None)


def test_token_budget_defaults_follow_i3() -> None:
    budget = TokenBudget(max_total_tokens=12000)
    assert (budget.used_prompt_tokens, budget.used_completion_tokens, budget.estimated) == (0, 0,
                                                                                           False)


def test_time_scope_dates() -> None:
    scope = TimeScope(kind="filing_date_range", filing_date_from=date(2024, 1, 1),
                      filing_date_to=date(2025, 12, 31))
    assert scope.filing_date_to == date(2025, 12, 31)
