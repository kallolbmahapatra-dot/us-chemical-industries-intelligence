"""Agent state, answers, guardrail results and tool contracts (F §4.8, §5; I §3, §4.3)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, get_args
from uuid import UUID

import pytest
from pydantic import ValidationError

from cii.contracts import agent
from cii.contracts.agent import (
    AgentState,
    AnswerEnvelope,
    CapabilityFlags,
    CriticReport,
    DataWarning,
    Deadlines,
    ErrorRecord,
    InputCheck,
    IssuerFreshness,
    OutputCheck,
    OutputContext,
    PiiFinding,
    Plan,
    PlanStep,
    PolicyContext,
    PolicyResult,
    QueryFilters,
    RefusalInfo,
    ResearchRequest,
    TimeScope,
    TokenBudget,
    ToolCallRecord,
    industry_final_k,
)
from cii.contracts.calc import CalculationRequest, CalculationResult
from cii.contracts.citations import Citation
from cii.contracts.data_warning import DataWarning as LeafDataWarning
from cii.contracts.enums import (
    CriticVerdict,
    ErrorCode,
    RunStatus,
    ToolName,
    WarningCode,
)
from cii.contracts.ids import issuer_id_for
from cii.contracts.retrieval import RetrievalRequest, RetrievalResult
from cii.contracts.tools import (
    PLANNER_ARG_MODELS,
    TOOL_ARG_MODELS,
    TOOL_RESULT_MODELS,
    TOOL_TIMEOUT_S,
    CatalogueLookupArgs,
    CatalogueLookupResult,
    FactLookupArgs,
    FilingLookupArgs,
    PlannerCalculateArgs,
    PlannerCatalogueLookupArgs,
    PlannerCompareArgs,
    PlannerFactLookupArgs,
    PlannerFilingLookupArgs,
    PlannerRetrieveArgs,
    ToolError,
    ToolRequest,
    ToolResponse,
)
from tests.unit.contracts.builders import (
    CIK_A,
    CIK_B,
    NOW,
    SHA,
    U1,
    U2,
    calculation,
    citation_kwargs,
    issuer_ref,
)
from tests.unit.contracts.spec_readers import read, sql_table

# --- constants ---------------------------------------------------------------------------------


def test_scope_constants_match_the_decisions_and_the_ddl() -> None:
    assert agent.SELECTION_MAX_ISSUERS == 5  # D-35
    assert "cardinality(selected_issuer_ids) <= 5" in sql_table("chat_session")
    assert agent.INDUSTRY_SCOPE_MAX_ISSUERS == 12  # D-37
    assert agent.QUESTION_MAX_CHARS == 2000  # I §4.2
    assert agent.DISCLAIMER == "Factual analysis of SEC filings. Not investment advice."
    assert agent.DISCLAIMER in read("I_LANGGRAPH_WORKFLOW.md")
    assert agent.PLAN_VERSION == "plan.v1"
    assert agent.MAX_GRAPH_STEPS == 10 and "step_count BETWEEN 0 AND 10" in sql_table("query_run")
    assert agent.MAX_TOOL_CALLS == 8 and "tool_call_count <= 8" in sql_table("query_run")


@pytest.mark.parametrize(
    ("n_issuers", "expected"),
    [(0, 8), (1, 8), (4, 8), (5, 10), (8, 16), (12, 24), (13, 24), (50, 24)],
)
def test_industry_final_k_is_min_max_8_2n_24(n_issuers: int, expected: int) -> None:
    assert industry_final_k(n_issuers) == expected == min(max(8, 2 * n_issuers), 24)


def test_data_warning_is_one_class_re_exported_by_agent() -> None:
    assert DataWarning is LeafDataWarning
    warning = DataWarning(code="NOT_INDEXED", message="Filings are not yet indexed.")
    assert warning.code is WarningCode.NOT_INDEXED
    assert warning.issuer_id is None and warning.details == {}
    assert DataWarning(code="NOT_INDEXED", message="m").details is not warning.details
    for bad in (
        {"code": "NOT_A_CODE", "message": "m"},
        {"code": "NOT_INDEXED", "message": "x" * 301},
        {"code": "NOT_INDEXED", "message": "m", "details": {"nested": {"a": 1}}},
    ):
        with pytest.raises(ValidationError):
            DataWarning(**bad)


# --- requests ----------------------------------------------------------------------------------


def test_research_request() -> None:
    request = ResearchRequest(
        session_id=None,
        origin="ui",
        text="What are the main risks?",
        issuer_ids=[issuer_id_for(CIK_A)],
    )
    assert request.filters == QueryFilters()
    assert (
        request.prompt_strategy is None and request.eval_run_id is None and request.case_id is None
    )
    # Pre-assigned run id: the HTTP API allocates it so a client can poll before the run ends.
    assert request.query_run_id is None  # None = the agent allocates one
    assigned = ResearchRequest(**{**request.model_dump(), "query_run_id": U1})
    assert assigned.query_run_id == U1
    assert ResearchRequest.model_validate_json(assigned.model_dump_json()) == assigned
    with pytest.raises(ValidationError):
        ResearchRequest(**{**request.model_dump(), "query_run_id": "not-a-uuid"})
    # An over-long question is ingress's business (INPUT_TOO_LONG), not a contract error.
    long_text = "x" * (agent.QUESTION_MAX_CHARS + 1)
    assert len(ResearchRequest(**{**request.model_dump(), "text": long_text}).text) == 2001
    for overrides in (
        {"origin": "api"},
        {"issuer_ids": [UUID(int=n) for n in range(13)]},
        {"prompt_strategy": "P9"},
    ):
        with pytest.raises(ValidationError):
            ResearchRequest(**{**request.model_dump(), **overrides})


def test_query_filters_defaults_are_the_ui_defaults() -> None:
    filters = QueryFilters()
    assert filters.model_dump() == {
        "filing_date_from": None,
        "filing_date_to": None,
        "fiscal_years": [],
        "include_amendments": True,
        "form_families": None,
    }
    assert QueryFilters(form_families=["10-K"]).form_families == ["10-K"]


# --- plan --------------------------------------------------------------------------------------


def _step(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "step_id": "s1",
        "tool": "hybrid_retrieve",
        "args": {"query_text": "feedstock risk", "issuer_ciks": [CIK_A]},
        "purpose": "risk factors",
    }
    values.update(overrides)
    return values


def _plan(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "plan_version": "plan.v1",
        "intent": "risk_regulatory",
        "target_ciks": [CIK_A],
        "time_scope": {"kind": "latest"},
        "steps": [_step()],
        "answer_style": "narrative",
    }
    values.update(overrides)
    return values


def test_plan_bounds() -> None:
    plan = Plan(**_plan())
    assert plan.steps[0].depends_on == []
    assert Plan(**_plan(intent="help", steps=[])).steps == []  # the help template has no steps
    for overrides in (
        {"plan_version": "plan.v2"},
        {"intent": "small_talk"},
        {"target_ciks": ["29915"]},
        {"target_ciks": [CIK_A] * 13},
        {"steps": [_step(step_id=f"s{n}") for n in range(1, 7)] + [_step(step_id="s6")]},
        {"answer_style": "essay"},
        {"time_scope": {"kind": "ttm"}},
        {"time_scope": {"kind": "fiscal_quarter", "fiscal_quarter": 4}},
    ):
        with pytest.raises(ValidationError):
            Plan(**_plan(**overrides))
    for overrides in (
        {"step_id": "s7"},
        {"step_id": "s1r"},  # retries are call IDs, not plan steps
        {"tool": "validate_citations"},  # critic-only, not plannable
        {"purpose": "x" * 121},
    ):
        with pytest.raises(ValidationError):
            PlanStep(**_step(**overrides))
    assert TimeScope(kind="fiscal_year", fiscal_year=2025).fiscal_quarter is None


# --- state -------------------------------------------------------------------------------------


def _state(**overrides: Any) -> AgentState:
    values: dict[str, Any] = {
        "query_run_id": U1,
        "session_id": None,
        "origin": "ui",
        "graph_version": "graph@1",
        "prompt_strategy": "P3",
        "capabilities": CapabilityFlags(),
        "user_text": "What are the main risks?",
        "scope": [issuer_ref()],
        "filters": QueryFilters(),
        "deadlines": Deadlines(
            run_deadline=NOW,
            llm_timeout_s={"planner": 30.0},
            tool_timeout_s={"hybrid_retrieve": 10.0},
        ),
        "budget": TokenBudget(max_total_tokens=12000),
    }
    values.update(overrides)
    return AgentState(**values)


def test_agent_state_defaults_are_the_i3_defaults() -> None:
    state = _state()
    assert state.status == "running"
    assert (state.step_count, state.max_steps, state.repairs) == (0, 10, 0)
    assert (state.tool_calls_used, state.max_tool_calls) == (0, 8)
    assert state.tool_calls == [] and state.evidence == [] and state.errors == []
    assert state.plan is None and state.final is None and state.critic is None
    other = _state()
    assert (
        other.evidence is not state.evidence and other.visited_digests is not state.visited_digests
    )
    assert state.budget.used_prompt_tokens == 0 and state.budget.estimated is False


def test_agent_state_is_mutable_and_bounded() -> None:
    state = _state()
    state.status = RunStatus.completed  # nodes return partial updates: the state is not frozen
    state.step_count += 1
    state.visited_digests.append(SHA)
    assert state.status is RunStatus.completed and state.step_count == 1
    assert AgentState.model_validate(state.model_dump()).status is RunStatus.completed
    with pytest.raises(ValidationError):
        _state(scope=[issuer_ref()] * 13)
    with pytest.raises(ValidationError):
        _state(status="paused")
    with pytest.raises(ValidationError):
        _state(
            deadlines={
                "run_deadline": datetime(2026, 1, 1),
                "llm_timeout_s": {},
                "tool_timeout_s": {},
            }
        )
    with pytest.raises(ValidationError):
        Deadlines(run_deadline=NOW, llm_timeout_s={"not_a_purpose": 1.0}, tool_timeout_s={})


def test_state_records() -> None:
    error = ErrorRecord(
        node="planner", code=ErrorCode.LLM_TIMEOUT, retryable=True, message="timeout", at=NOW
    )
    assert error.code is ErrorCode.LLM_TIMEOUT
    record = ToolCallRecord(
        call_id="s1",
        tool="hybrid_retrieve",
        status="ok",
        duration_ms=120,
        error_code=None,
        result_ref="E1-E8",
    )
    assert record.tool is ToolName.hybrid_retrieve
    with pytest.raises(ValidationError):
        ToolCallRecord(**{**record.model_dump(), "status": "running"})
    policy = PolicyResult(
        decision="refuse_investment_advice",
        source="rules",
        rule_ids=["ADVICE_BUY_SELL"],
        template_key="investment_advice",
        user_message="CII does not give investment advice.",
    )
    assert policy.decision == "refuse_investment_advice"
    with pytest.raises(ValidationError):
        PolicyResult(**{**policy.model_dump(), "source": "llm_guess"})
    critic = CriticReport(
        verdict="pass",
        citation_report=None,
        policy_findings=[],
        legal_language_findings=[],
        numeric_findings=[],
        repair_instructions=[],
        violation_digest=SHA,
    )
    assert critic.verdict is CriticVerdict.passed  # value "pass"
    assert critic.model_dump(mode="json")["verdict"] == "pass"


def test_capability_flags_default_to_not_measured() -> None:
    flags = CapabilityFlags()
    # The seven flags I §3 names, all "not measured" until preflight records them.
    assert flags.chat.json_mode is None
    assert flags.chat.temperature_supported is None
    assert flags.chat.max_context_tokens is None
    assert flags.chat.emits_reasoning is None
    assert flags.embeddings.dimension is None
    assert flags.embeddings.max_batch is None
    assert flags.embeddings.max_input_tokens is None
    measured = CapabilityFlags.model_validate(
        {
            "chat": {"json_mode": True, "max_context_tokens": 8192},
            "embeddings": {"dimension": 384, "max_batch": 16, "max_input_tokens": 512},
            "qdrant": {"lexical_mode": "qdrant_fulltext_bm25"},
        }
    )
    assert measured.embeddings.dimension == 384 and measured.chat.json_mode is True
    with pytest.raises(ValidationError):
        CapabilityFlags.model_validate({"chat": {"jsonmode": True}})  # a typo is not ignored


def test_capability_flag_names_are_those_of_the_preflight_spec() -> None:
    import yaml

    from tests.helpers import ARCHITECTURE

    spec = yaml.safe_load((ARCHITECTURE / "specs" / "integration_preflight.v1.1.yaml").read_text())
    output = spec["capability_flags_output"]
    assert set(CapabilityFlags.model_fields) == set(output)
    for group, names in output.items():
        group_model = CapabilityFlags.model_fields[group].annotation
        assert list(group_model.model_fields) == names, group


def test_guardrail_results() -> None:
    check = InputCheck(
        normalized_text="What are the main risks?",
        pii_findings=[PiiFinding(kind="email", char_start=5, char_end=20)],
        injection_signals=["instruction_override"],
    )
    assert check.error_code is None
    rejected = InputCheck(normalized_text="", error_code=ErrorCode.INPUT_EMPTY)
    assert rejected.pii_findings == [] and rejected.injection_signals == []
    context = PolicyContext(input_check=check, scope=[issuer_ref()])
    assert context.mentions == []
    assert OutputContext(scope=[issuer_ref()]).scope[0].cik == CIK_A
    output = OutputCheck()
    assert not output.secret_leak_detected and output.out_of_scope_sentences == []
    with pytest.raises(ValidationError):
        PiiFinding(kind="passport", char_start=0, char_end=1)


# --- answers -----------------------------------------------------------------------------------


def test_answer_envelope() -> None:
    envelope = AnswerEnvelope(
        query_run_id=U1,
        status="completed",
        answer_markdown="Feedstock costs may fluctuate [1].",
        citations=[Citation(**citation_kwargs())],
        calculations=[calculation()],
        warnings=[DataWarning(code="EVIDENCE_BROADENED", message="Search filters were widened.")],
        freshness=[
            IssuerFreshness(
                issuer=issuer_ref(),
                latest_filing_form="10-K",
                latest_filing_date=None,
                last_success_at=NOW,
                is_stale=False,
            )
        ],
        refusal=None,
        disclaimer=agent.DISCLAIMER,
        trace_id=None,
    )
    assert envelope.status is RunStatus.completed
    assert AnswerEnvelope.model_validate_json(envelope.model_dump_json()) == envelope
    refused = AnswerEnvelope(
        **{
            **envelope.model_dump(),
            "status": "refused",
            "answer_markdown": None,
            "citations": [],
            "calculations": [],
            "refusal": RefusalInfo(
                decision="refuse_investment_advice",
                template_key="investment_advice",
                message="No advice.",
            ),
        }
    )
    assert refused.refusal is not None and refused.refusal.suggestion is None
    with pytest.raises(ValidationError):
        RefusalInfo(decision="allow_all", template_key="k", message="m")
    with pytest.raises(ValidationError):
        RefusalInfo(decision="clarify", template_key="k", message="x" * 601)
    with pytest.raises(ValidationError):
        AnswerEnvelope(**{**envelope.model_dump(), "status": "running"})  # not a final outcome


# --- tools -------------------------------------------------------------------------------------


def test_tool_timeouts_equal_the_f5_table() -> None:
    table = read("F_MODULES_AND_CONTRACTS.md").split("## 5. Tool contracts", 1)[1]
    rows = re.findall(r"^\| `(\w+)` \|.*?\| (\d+) s \|", table, re.MULTILINE)
    assert len(rows) == 7
    assert {ToolName(name): float(seconds) for name, seconds in rows} == TOOL_TIMEOUT_S
    assert set(TOOL_TIMEOUT_S) == set(ToolName)
    assert max(TOOL_TIMEOUT_S.values()) <= 30  # ToolRequest.timeout_s bound


def test_tool_model_registries_cover_the_right_tools() -> None:
    assert set(TOOL_ARG_MODELS) == set(TOOL_RESULT_MODELS) == set(ToolName)
    planner_tools = set(get_args(PlanStep.model_fields["tool"].annotation))
    assert {tool.value for tool in PLANNER_ARG_MODELS} == planner_tools
    assert ToolName.validate_citations not in PLANNER_ARG_MODELS
    assert TOOL_ARG_MODELS[ToolName.hybrid_retrieve] is RetrievalRequest
    assert TOOL_RESULT_MODELS[ToolName.hybrid_retrieve] is RetrievalResult
    assert TOOL_ARG_MODELS[ToolName.calculate_metric] is CalculationRequest
    assert TOOL_RESULT_MODELS[ToolName.calculate_metric] is CalculationResult


@pytest.mark.parametrize("call_id", ["s1", "s6", "s3r", "b1", "c1", "c2"])
def test_tool_request_call_ids(call_id: str) -> None:
    request = ToolRequest[CatalogueLookupArgs](
        tool="catalogue_lookup", call_id=call_id, args={"name_query": "polymers"}, timeout_s=3
    )
    assert isinstance(request.args, CatalogueLookupArgs)
    assert request.args.include_availability is True


@pytest.mark.parametrize("call_id", ["s0", "s7", "s1rr", "b2", "c3", "x1", "", "S1", "b1r"])
def test_tool_request_rejects_other_call_ids(call_id: str) -> None:
    with pytest.raises(ValidationError):
        ToolRequest[CatalogueLookupArgs](
            tool="catalogue_lookup", call_id=call_id, args={"name_query": "p"}, timeout_s=3
        )


def test_tool_request_validates_args_and_timeout() -> None:
    for kwargs in (
        {"timeout_s": 0},
        {"timeout_s": 30.5},
        {"args": {"name_query": "x" * 101}},
        {"args": {"issuer_ids": []}},
        {"tool": "web_search"},
    ):
        values = {
            "tool": "catalogue_lookup",
            "call_id": "s1",
            "args": {"name_query": "p"},
            "timeout_s": 3,
        }
        with pytest.raises(ValidationError):
            ToolRequest[CatalogueLookupArgs](**{**values, **kwargs})


ERROR = ToolError(code=ErrorCode.TOOL_TIMEOUT, message="The tool timed out.", retryable=True)


def _response(**overrides: Any) -> ToolResponse[CatalogueLookupResult]:
    values: dict[str, Any] = {
        "tool": "catalogue_lookup",
        "call_id": "s1",
        "status": "ok",
        "data": {"entries": []},
        "error": None,
        "warnings": [],
        "duration_ms": 12,
        "tool_version": "1.0.0",
    }
    values.update(overrides)
    return ToolResponse[CatalogueLookupResult](**values)


def test_tool_response_error_iff_status_error() -> None:
    assert isinstance(_response().data, CatalogueLookupResult)
    failed = _response(status="error", data=None, error=ERROR)
    assert failed.error is not None and failed.error.details == {}
    # partial: data is present; an accompanying error does not make it an error response
    assert _response(status="partial", error=ERROR).data is not None
    for overrides in (
        {"status": "error"},  # error status with data and no error
        {"status": "error", "data": None},  # error status without an error
        {"status": "error", "error": ERROR},  # error status that still carries data
        {"status": "ok", "data": None, "error": ERROR},  # an error dressed as ok
        {"status": "partial", "data": None, "error": ERROR},
    ):
        with pytest.raises(ValidationError, match="status is error exactly when"):
            _response(**overrides)
    with pytest.raises(ValidationError):
        ToolError(code=ErrorCode.TOOL_FAILED, message="x" * 301, retryable=False)


def test_tool_args() -> None:
    lookup = FilingLookupArgs(issuer_ids=[issuer_id_for(CIK_A)])
    assert [family.value for family in lookup.form_families] == ["10-K", "10-Q"]
    assert lookup.latest_n == 4 and lookup.only_indexed is True
    for overrides in (
        {"issuer_ids": []},
        {"issuer_ids": [U1] * 6},
        {"latest_n": 0},
        {"latest_n": 13},
    ):
        with pytest.raises(ValidationError):
            FilingLookupArgs(**{**lookup.model_dump(), **overrides})
    with pytest.raises(ValidationError):
        CatalogueLookupArgs(issuer_ids=[U1] * 13)

    period = {"kind": "latest_fy"}
    by_group = FactLookupArgs(issuer_id=U1, concept_group="revenue", period=period)
    assert by_group.taxonomy_tag is None and by_group.policy is None
    assert (
        FactLookupArgs(issuer_id=U1, taxonomy_tag="us-gaap:Revenues", period=period).concept_group
        is None
    )
    for bad in (
        {"issuer_id": U1, "period": period},
        {
            "issuer_id": U1,
            "concept_group": "revenue",
            "taxonomy_tag": "us-gaap:Revenues",
            "period": period,
        },
    ):
        with pytest.raises(ValidationError, match="exactly one of concept_group and taxonomy_tag"):
            FactLookupArgs(**bad)


def test_planner_arg_schemas_use_ciks_not_issuer_ids() -> None:
    period = {"kind": "latest_fy"}
    PlannerCatalogueLookupArgs(issuer_ciks=[CIK_A], include_availability=True)
    PlannerFilingLookupArgs(issuer_ciks=[CIK_A], form_families=["10-K", "8-K"], latest_n=2)
    retrieve = PlannerRetrieveArgs(query_text="feedstock risk", issuer_ciks=[CIK_A])
    assert retrieve.section_codes is None and retrieve.fiscal_years is None
    PlannerFactLookupArgs(issuer_cik=CIK_A, concept_group="revenue", period=period)
    PlannerCalculateArgs(metric_id="current_ratio", issuer_cik=CIK_A, period=period)
    PlannerCompareArgs(metric_ids=["current_ratio"], issuer_ciks=[CIK_A, CIK_B], period=period)
    for model, bad in (
        (PlannerRetrieveArgs, {"query_text": "x" * 301, "issuer_ciks": [CIK_A]}),
        (PlannerRetrieveArgs, {"query_text": "q", "issuer_ciks": ["29915"]}),
        (
            PlannerFilingLookupArgs,
            {"issuer_ciks": [CIK_A], "form_families": ["20-F"], "latest_n": 1},
        ),
        (
            PlannerFilingLookupArgs,
            {"issuer_ciks": [CIK_A], "form_families": ["10-K"], "latest_n": 13},
        ),
        (PlannerCompareArgs, {"metric_ids": ["m"], "issuer_ciks": [CIK_A], "period": period}),
        (PlannerCompareArgs, {"metric_ids": ["m"], "issuer_ciks": [CIK_A] * 6, "period": period}),
        (PlannerCalculateArgs, {"metric_id": "m", "issuer_cik": CIK_A, "period": {"kind": "ttm"}}),
        (
            PlannerCatalogueLookupArgs,
            {"issuer_ciks": [CIK_A], "include_availability": True, "x": 1},
        ),
    ):
        with pytest.raises(ValidationError):
            model(**bad)
    # A plan step's args validate against the planner schema of its tool.
    step = PlanStep(**_step())
    assert isinstance(
        PLANNER_ARG_MODELS[ToolName(step.tool)].model_validate(step.args), PlannerRetrieveArgs
    )
    assert U2 != U1
