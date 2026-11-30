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


def test_the_fallback_calculates_every_fiscal_year_the_question_names() -> None:
    """Deployment readiness pass 2026-11-29: the L08 question ("Westlake's revenue in fiscal 2018, and
    how does it compare with fiscal 2025?") planned fiscal 2018 only, so fiscal 2025 was left to the
    filing text and could be reported as "not provided" although its XBRL facts exist."""
    basis = {"revenue_fy": PeriodBasis.FY, "net_income_fy": PeriodBasis.FY, "total_assets": PeriodBasis.INSTANT}

    def plan_for(question: str, scope: list) -> object:  # type: ignore[type-arg]
        return fallback_plan(
            PlanningInputs(question=question, query_text=question, scope=list(scope), mentions=[],
                           metric_basis=basis, keyword_map=KEYWORD_MAP)
        )

    def calls(plan: object) -> list[tuple[str, object, object]]:
        return [(s.tool, s.args.get("metric_id", s.args.get("metric_ids")), s.args["period"]) for s in plan.steps]  # type: ignore[attr-defined]

    def fy(year: int) -> dict[str, object]:
        return {"kind": "fiscal_year", "fiscal_year": year}

    # one company, two metrics, two years: every pair, in the question's order
    both = plan_for("Revenue and net income in FY2025 versus FY2024?", [DOW])
    assert calls(both) == [
        ("calculate_metric", "revenue_fy", fy(2025)), ("calculate_metric", "revenue_fy", fy(2024)),
        ("calculate_metric", "net_income_fy", fy(2025)), ("calculate_metric", "net_income_fy", fy(2024)),
    ]
    # several companies: one comparison per year
    compared = plan_for("Compare revenue of Dow and LYB in fiscal 2018 and fiscal 2025.", [DOW, LYB])
    assert compared.intent is Intent.comparison  # type: ignore[attr-defined]
    assert calls(compared) == [("compare_metrics", ["revenue_fy"], fy(2018)), ("compare_metrics", ["revenue_fy"], fy(2025))]
    # a single year, a year repeated, and a balance-sheet item are unchanged
    assert calls(plan_for("Dow's revenue in fiscal 2025?", [DOW])) == [("calculate_metric", "revenue_fy", fy(2025))]
    assert calls(plan_for("Dow's revenue in fiscal 2025 and its FY2025 net income?", [DOW])) == [
        ("calculate_metric", "revenue_fy", fy(2025)), ("calculate_metric", "net_income_fy", fy(2025)),
    ]
    # a balance-sheet item is calculated at each named fiscal-year end (review finding 2026-11-30:
    # the year was dropped and the latest balance sheet was shown)
    assert calls(plan_for("Dow's total assets in fiscal 2018 and fiscal 2025?", [DOW])) == [
        ("calculate_metric", "total_assets", fy(2018)), ("calculate_metric", "total_assets", fy(2025)),
    ]
    # the plan stays within MAX_STEPS and passes validation
    many = plan_for("Revenue and net income of Dow in FY2018, FY2020, FY2022 and FY2025?", [DOW])
    assert len(many.steps) == 6  # type: ignore[attr-defined]
    assert validate_plan(many, allowed_ciks={DOW.cik, LYB.cik}, metric_ids=set(basis)) == []  # type: ignore[arg-type]
    assert validate_plan(compared, allowed_ciks={DOW.cik, LYB.cik}, metric_ids=set(basis)) == []  # type: ignore[arg-type]


def test_how_many_and_list_companies_are_catalogue_questions_only_when_they_ask_nothing_else() -> None:
    """Deployment readiness pass 2026-11-29: the L04 routing defect also applied to "How many
    companies ...?" and "List the companies ...": both went to catalogue_lookup and abstained."""
    for question in (
        "How many companies are there?", "How many issuers can I research?", "List the companies",
        "List all issuers", "How many companies are covered?", "List the available companies",
    ):
        assert is_catalogue_question(question), question
        assert fast_path(inputs(question, [])).intent is Intent.catalogue_question  # type: ignore[union-attr]
    for question in (
        "How many companies disclose PFAS liabilities?",
        "List the companies that produce titanium dioxide.",
        "How many issuers report a net loss in fiscal 2025?",
    ):
        assert not is_catalogue_question(question), question
        assert fast_path(inputs(question, [])) is None  # the model plans it
        plan = fallback_plan(inputs(question, []), industry_scope=[DOW, LYB])
        assert plan.intent is Intent.industry_research and [s.tool for s in plan.steps] == ["hybrid_retrieve"]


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


def test_ciks_written_without_leading_zeros_are_restored_and_still_scope_checked() -> None:
    """Live acceptance 2026-11-30: 3 of 8 single-company plans fell back only because the model wrote
    the CIK without its leading zeros (``plan.target_ciks.0: String should match pattern``)."""
    short = str(int(DOW.cik))
    text = plan_json(
        "company_fact",
        [
            retrieve_step("s1", [short]),
            {"step_id": "s2", "tool": "calculate_metric", "args": {"metric_id": "gross_margin_fy", "issuer_cik": int(short), "period": {"kind": "latest_fy"}}, "depends_on": [], "purpose": "x"},
        ],
        ciks=[f"CIK {DOW.cik}"],
    )
    plan, errors = parse_plan(text)
    assert errors == [] and plan is not None
    assert plan.target_ciks == [DOW.cik]
    assert plan.steps[0].args["issuer_ciks"] == [DOW.cik]
    assert plan.steps[1].args["issuer_cik"] == DOW.cik
    # restoring the zeros never widens the scope: an out-of-scope CIK is still rejected
    plan, errors = parse_plan(plan_json("company_fact", [retrieve_step("s1", ["999"])], ciks=["999"]))
    assert errors == [] and plan is not None
    messages = validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=METRIC_IDS)
    assert "target_ciks[0]: CIK not in scope" in messages and "steps[0].args: CIK not in scope" in messages
    # values that are not a CIK are left for the schema to reject
    for bad in ("12345678901", "0", "abc", "Dow"):
        plan, errors = parse_plan(plan_json("company_fact", [retrieve_step("s1", [DOW.cik])], ciks=[bad]))
        assert plan is None and errors and errors[0].startswith("plan.target_ciks.0"), bad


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

    # both fiscal years named are calculated (deployment readiness pass: only the first one was)
    single = plan_for("What was Dow's revenue in fiscal 2018, and how does it compare with fiscal 2025?", [DOW])
    assert single.intent is Intent.financial_metric  # type: ignore[attr-defined]
    assert [(s.tool, s.args["metric_id"], s.args["period"]) for s in single.steps] == [  # type: ignore[attr-defined]
        ("calculate_metric", "revenue_fy", {"kind": "fiscal_year", "fiscal_year": 2018}),
        ("calculate_metric", "revenue_fy", {"kind": "fiscal_year", "fiscal_year": 2025}),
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


# --- independent review of 2026-11-30 -----------------------------------------------------------


_BASIS = {
    "revenue_fy": PeriodBasis.FY, "net_income_fy": PeriodBasis.FY, "total_assets": PeriodBasis.INSTANT,
    "current_ratio": PeriodBasis.INSTANT, "gross_margin_fy": PeriodBasis.FY,
}


def _review_inputs(question: str, scope: list) -> PlanningInputs:  # type: ignore[type-arg]
    return PlanningInputs(question=question, query_text=question, scope=list(scope), mentions=[],
                          metric_basis=_BASIS, keyword_map=KEYWORD_MAP)


def _calls(plan: object) -> list[tuple[str, object, object]]:
    return [(s.tool, s.args.get("metric_id", s.args.get("metric_ids")), s.args.get("period")) for s in plan.steps]  # type: ignore[attr-defined]


def _fy(year: int) -> dict[str, object]:
    return {"kind": "fiscal_year", "fiscal_year": year}


def test_a_named_fiscal_year_is_kept_for_balance_sheet_metrics() -> None:
    assert detect_period("What were Dow's total assets in fiscal 2018?", PeriodBasis.INSTANT).model_dump(
        exclude_none=True
    ) == _fy(2018)
    assert _calls(fallback_plan(_review_inputs("What were Dow's total assets in fiscal 2018?", [DOW]))) == [
        ("calculate_metric", "total_assets", _fy(2018))
    ]
    fast = fast_path(_review_inputs("What was Dow's current ratio at the end of fiscal 2018?", [DOW]))
    assert fast is not None and _calls(fast) == [("calculate_metric", "current_ratio", _fy(2018))]
    mixed = fallback_plan(_review_inputs("Compare total assets and revenue of Dow and LYB for fiscal year 2019", [DOW, LYB]))
    assert _calls(mixed) == [("compare_metrics", ["total_assets", "revenue_fy"], _fy(2019))]


def test_a_comparison_without_a_year_gives_each_basis_its_own_period() -> None:
    plan = fallback_plan(_review_inputs("Compare current ratio and gross margin of Dow and LYB", [DOW, LYB]))
    assert _calls(plan) == [
        ("compare_metrics", ["current_ratio"], {"kind": "latest_instant"}),
        ("compare_metrics", ["gross_margin_fy"], {"kind": "latest_fy"}),
    ]


def test_the_fast_path_calculates_every_named_fiscal_year() -> None:
    plan = fast_path(_review_inputs("What was Dow's gross margin in fiscal 2018 and fiscal 2025?", [DOW]))
    assert plan is not None and _calls(plan) == [
        ("calculate_metric", "gross_margin_fy", _fy(2018)), ("calculate_metric", "gross_margin_fy", _fy(2025)),
    ]


def test_year_lists_after_a_fiscal_year_mention_are_all_calculated() -> None:
    for question in ("Dow's revenue for fiscal 2024 and 2025?", "Dow's revenue for fiscal years 2024 and 2025?"):
        assert _calls(fallback_plan(_review_inputs(question, [DOW]))) == [
            ("calculate_metric", "revenue_fy", _fy(2024)), ("calculate_metric", "revenue_fy", _fy(2025)),
        ], question
    # a range is not expanded (which years are meant would be a guess)
    assert len(fallback_plan(_review_inputs("Dow's revenue from fiscal 2018 to 2025?", [DOW])).steps) == 1  # type: ignore[attr-defined]


def test_a_qualitative_question_about_a_reported_metric_also_retrieves() -> None:
    plan = fallback_plan(_review_inputs("What did Dow say about the drivers of revenue in fiscal 2025?", [DOW]))
    assert [s.tool for s in plan.steps] == ["calculate_metric", "hybrid_retrieve"]  # type: ignore[attr-defined]
    assert not validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=set(_BASIS))  # type: ignore[arg-type]


def test_a_selected_company_named_by_its_short_name_stays_a_target() -> None:
    """Live acceptance 2026-11-30 (L05): Dow and Eastman selected; "Dow" was recognized but "Eastman"
    is held by a deregistered namesake (EASTMAN CO), so the fallback planned Dow alone."""
    from tests.fakes.agents import issuer

    eastman = issuer("EASTMAN CHEMICAL CO", "0000915389")
    question = "Compare total revenue and net income of Dow and Eastman for fiscal year 2025."
    both = inputs(question, scope=[DOW, eastman], mentions=[DOW])
    assert [ref.cik for ref in both.targets] == [DOW.cik, eastman.cik]
    plan = fallback_plan(both)
    assert plan.intent is Intent.comparison and set(plan.target_ciks) == {DOW.cik, eastman.cik}
    # a question about one selected company is still narrowed to it
    only_dow = inputs("What did Dow say about tariffs?", scope=[DOW, eastman], mentions=[DOW])
    assert [ref.cik for ref in only_dow.targets] == [DOW.cik]
    # generic words never count as a name ("chemical" is not Eastman)
    generic = inputs("How did Dow describe chemical demand?", scope=[DOW, eastman], mentions=[DOW])
    assert [ref.cik for ref in generic.targets] == [DOW.cik]
