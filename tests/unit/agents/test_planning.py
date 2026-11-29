"""Deterministic planning and plan validation (I §4.3, §8)."""

from __future__ import annotations

from cii.agents.planning import (
    PlanningInputs,
    detect_metrics,
    detect_period,
    fallback_plan,
    fast_path,
    is_catalogue_question,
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


def test_which_companies_is_a_catalogue_question_only_when_it_asks_nothing_else() -> None:
    """Closure pass 2026-11-29: on the deployed application, "Which companies describe producing
    titanium dioxide, ...?" was routed to catalogue_lookup, retrieved nothing and abstained."""
    for question in ("Which companies can I research?", "Which issuers are available?", "Which companies?"):
        assert is_catalogue_question(question), question
        assert fast_path(inputs(question, [])).intent is Intent.catalogue_question  # type: ignore[union-attr]
    research = (
        "Which companies describe producing titanium dioxide, and what do they say about the market for it?",
        "Which companies have PFAS liabilities?",
        "Which issuers mention chlor-alkali capacity?",
    )
    for question in research:
        assert not is_catalogue_question(question), question
        assert fast_path(inputs(question, [])) is None  # the model plans it
        plan = fallback_plan(inputs(question, []), industry_scope=[DOW, LYB])  # or the fallback
        assert plan.intent is Intent.industry_research
        assert [s.tool for s in plan.steps] == ["hybrid_retrieve"]
        assert plan.steps[0].args["issuer_ciks"] == [DOW.cik, LYB.cik]
    # the other catalogue phrasings are unchanged
    assert is_catalogue_question("How many companies are covered?")
    assert is_catalogue_question("List all issuers")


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


def test_the_fallback_calculates_reported_line_items_only_for_an_explicit_fiscal_year() -> None:
    """Closure pass 2026-11-29: when the model's plan failed validation, "Compare total revenue and
    net income of Dow and Eastman for fiscal year 2025" was answered from filing text and Eastman's
    figures, held as XBRL facts, were reported as "not provided"."""
    basis = {"revenue_fy": PeriodBasis.FY, "net_income_fy": PeriodBasis.FY, "current_ratio": PeriodBasis.INSTANT}

    def plan_for(question: str, scope: list) -> object:  # type: ignore[type-arg]
        return fallback_plan(
            PlanningInputs(question=question, query_text=question, scope=list(scope), mentions=[],
                           metric_basis=basis, keyword_map=KEYWORD_MAP)
        )

    comparison = plan_for("Compare total revenue and net income of Dow and LYB for fiscal year 2025.", [DOW, LYB])
    assert comparison.intent is Intent.comparison  # type: ignore[attr-defined]
    assert comparison.steps[0].tool == "compare_metrics"  # type: ignore[attr-defined]
    assert comparison.steps[0].args["metric_ids"] == ["revenue_fy", "net_income_fy"]  # type: ignore[attr-defined]
    assert comparison.steps[0].args["period"] == {"kind": "fiscal_year", "fiscal_year": 2025}  # type: ignore[attr-defined]

    single = plan_for("What was Dow's revenue in fiscal 2018, and how does it compare with fiscal 2025?", [DOW])
    assert single.intent is Intent.financial_metric  # type: ignore[attr-defined]
    assert [(s.tool, s.args["metric_id"], s.args["period"]) for s in single.steps] == [  # type: ignore[attr-defined]
        ("calculate_metric", "revenue_fy", {"kind": "fiscal_year", "fiscal_year": 2018})
    ]

    # no explicit fiscal year: "revenue" is a topic, the question is answered from the filings
    topic = plan_for("How do raw material costs affect Dow's revenue?", [DOW])
    assert [s.tool for s in topic.steps] == ["hybrid_retrieve"]  # type: ignore[attr-defined]
    # a metric the metric service does not offer is never planned
    narrow = fallback_plan(inputs("What was Dow's revenue in fiscal 2025?"))  # basis without revenue_fy
    assert [s.tool for s in narrow.steps] == ["hybrid_retrieve"]
    # the catalogue's own keywords still win ("gross margin" is not "gross profit")
    margin = plan_for("What was the gross margin in fiscal 2025?", [DOW])
    assert margin.steps[0].args["metric_id"] == "gross_margin_fy"  # type: ignore[attr-defined]
