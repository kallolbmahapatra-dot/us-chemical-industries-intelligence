"""Deterministic planning and plan validation (I §4.3, §8)."""

from __future__ import annotations

from cii.agents.planning import (
    PlanningInputs,
    detect_metrics,
    detect_period,
    fallback_plan,
    fast_path,
    parse_plan,
    validate_plan,
)
from cii.contracts.enums import Intent, PeriodBasis
from tests.fakes.agents import DOW, KEYWORD_MAP, LYB, plan_json, retrieve_step

METRIC_IDS = set(KEYWORD_MAP)


def inputs(question: str, scope: list = [DOW], mentions: list | None = None) -> PlanningInputs:  # noqa: B006
    return PlanningInputs(
        question=question, query_text=question, scope=list(scope), mentions=mentions or [],
        metric_basis={"current_ratio": PeriodBasis.INSTANT}, keyword_map=KEYWORD_MAP,
    )


def test_metric_keywords_match_longest_first_without_overlap() -> None:
    assert detect_metrics("Compare gross margin and operating margin", KEYWORD_MAP) == [
        "gross_margin_fy", "operating_margin_fy",
    ]
    assert detect_metrics("What is the margin?", KEYWORD_MAP) == []


def test_periods_are_detected_from_the_question_and_the_metric_basis() -> None:
    assert detect_period("gross margin in fiscal 2024", PeriodBasis.FY).fiscal_year == 2024
    assert detect_period("Q2 2025 revenue", PeriodBasis.Q).model_dump(exclude_none=True) == {
        "kind": "fiscal_quarter", "fiscal_year": 2025, "fiscal_quarter": 2,
    }
    assert detect_period("current ratio", PeriodBasis.INSTANT).kind == "latest_instant"
    assert detect_period("latest quarter margin", PeriodBasis.FY).kind == "latest_quarter"
    assert detect_period("gross margin", PeriodBasis.FY).kind == "latest_fy"


def test_fast_path_single_metric_single_issuer_is_a_calculation() -> None:
    plan = fast_path(inputs("What was the gross margin in FY2024?"))
    assert plan is not None and plan.intent is Intent.financial_metric
    assert plan.steps[0].args == {
        "metric_id": "gross_margin_fy", "issuer_cik": DOW.cik, "period": {"kind": "fiscal_year", "fiscal_year": 2024},
    }


def test_fast_path_declines_ambiguous_scope_or_several_metrics() -> None:
    assert fast_path(inputs("What was the gross margin?", [DOW, LYB])) is None
    assert fast_path(inputs("gross margin and operating margin")) is None
    assert fast_path(inputs("What are the risk factors?")) is None


def test_fast_path_handles_catalogue_and_help_questions() -> None:
    assert fast_path(inputs("Which issuers are in the catalogue?", [])).intent is Intent.catalogue_question  # type: ignore[union-attr]
    assert fast_path(inputs("help", [])).intent is Intent.help  # type: ignore[union-attr]


def test_fallback_templates_follow_keyword_intent() -> None:
    risk = fallback_plan(inputs("What environmental risks are disclosed?", [DOW, LYB]))
    assert risk.intent is Intent.risk_regulatory and len(risk.steps) == 2
    assert risk.steps[0].args["section_codes"][0] == "10K.ITEM_1A"
    comparison = fallback_plan(inputs("Compare gross margin", [DOW, LYB]))
    assert comparison.intent is Intent.comparison and comparison.steps[0].tool == "compare_metrics"
    latest = fallback_plan(inputs("What did the latest 10-K say about strategy?"))
    assert [s.tool for s in latest.steps] == ["filing_registry_lookup", "hybrid_retrieve"]
    assert latest.steps[1].depends_on == ["s1"]
    industry = fallback_plan(inputs("Industry trends?", []), industry_scope=[DOW, LYB])
    assert industry.intent is Intent.industry_research
    assert industry.steps[0].args["issuer_ciks"] == [DOW.cik, LYB.cik]


def test_validation_messages_are_structural() -> None:
    plan, errors = parse_plan(
        plan_json(
            "comparison",
            [
                retrieve_step("s1", ["0000000999"]),
                {"step_id": "s2", "tool": "calculate_metric", "args": {"metric_id": "nope", "issuer_cik": DOW.cik, "period": {"kind": "latest_fy"}}, "depends_on": ["s9"], "purpose": "x"},
            ],
        )
    )
    assert plan is not None and errors == []
    messages = validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=METRIC_IDS)
    assert "steps[0].args: CIK not in scope" in messages
    assert "steps[1].tool: not allowed for intent comparison" in messages
    assert "steps[1].depends_on: must name an earlier step" in messages
    assert "steps[1].args.metric_id: not in the metric catalogue" in messages


def test_duplicate_steps_and_bad_args_are_reported() -> None:
    plan, _ = parse_plan(plan_json("company_fact", [retrieve_step("s1", [DOW.cik]), retrieve_step("s1", [DOW.cik])]))
    assert plan is not None
    messages = validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=METRIC_IDS)
    assert "steps[1].step_id: duplicate step" in messages and "steps[1]: duplicate step" in messages
    plan, _ = parse_plan(plan_json("company_fact", [retrieve_step("s1", [DOW.cik], query="")]))
    assert plan is not None
    assert any(m.startswith("steps[0].args.query_text") for m in validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=METRIC_IDS))


def test_parse_errors_never_echo_model_output() -> None:
    plan, errors = parse_plan("Sure! Here is my secret reasoning")
    assert plan is None and errors == ["output: output is not valid JSON (line 1, column 1)"]
    plan, errors = parse_plan('{"plan_version": "plan.v2"}')
    assert plan is None and all("plan." in e for e in errors)
