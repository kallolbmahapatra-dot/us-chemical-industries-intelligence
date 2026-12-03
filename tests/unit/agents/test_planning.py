"""Deterministic planning and plan validation (I §4.3, §8)."""

from __future__ import annotations

from cii.agents.conversation import inherited_targets, planner_question
from cii.agents.planning import (
    PlanningInputs,
    detect_metrics,
    detect_period,
    fallback_plan,
    fast_path,
    financial_plan,
    is_catalogue_question,
    parse_plan,
    requested_metrics,
    validate_plan,
)
from cii.contracts.enums import Intent, PeriodBasis
from cii.contracts.facts import PeriodSpec
from cii.finance.catalogue import YamlMetricCatalogue
from tests.fakes.agents import DOW, KEYWORD_MAP, LYB, issuer, plan_json, retrieve_step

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


# --- deterministic financial plans and conversation context (2026-12-02) -------------------------
#
# The five mandatory capstone scenarios, run live on 2026-12-02 against the deployed application,
# showed the planner model choosing no calculation for a comparison of revenue and operating margins,
# retrieving pension tables for "financial health", and answering "its operating income" about another
# company. These plans are now built from the question, the metric catalogue and the scope.


EMN = issuer("EASTMAN CHEMICAL CO", "0000915389")
_CATALOGUE = YamlMetricCatalogue.default()
_ALL_BASIS = {m.id: m.basis for m in _CATALOGUE.list()}
_ALL_KEYWORDS = _CATALOGUE.keyword_map()
LATEST_FY = {"kind": "latest_fy"}
LATEST_INSTANT = {"kind": "latest_instant"}


def _production_inputs(
    question: str, scope: list, *, context_metrics: tuple[str, ...] = (), context_period: PeriodSpec | None = None  # type: ignore[type-arg]
) -> PlanningInputs:
    return PlanningInputs(
        question=question, query_text=question, scope=list(scope), mentions=[], metric_basis=_ALL_BASIS,
        keyword_map=_ALL_KEYWORDS, context_metrics=context_metrics, context_period=context_period,
    )


def test_scenario_1_reported_line_items_are_calculated_for_the_latest_fiscal_year() -> None:
    plan = fast_path(_production_inputs("Show me Dow Inc.'s latest annual revenue, operating income and net income.", [DOW]))
    assert plan is not None and plan.intent is Intent.financial_metric
    assert _calls(plan) == [
        ("calculate_metric", "revenue_fy", LATEST_FY),
        ("calculate_metric", "operating_income_fy", LATEST_FY),
        ("calculate_metric", "net_income_fy", LATEST_FY),
    ]
    assert not validate_plan(plan, allowed_ciks={DOW.cik}, metric_ids=set(_ALL_BASIS))


def test_scenario_2_a_comparison_of_revenue_and_operating_margins_compares_both_metrics() -> None:
    question = (
        "Compare Dow and Eastman Chemical's revenue and operating margins for their latest comparable "
        "annual reporting periods."
    )
    plan = fast_path(_production_inputs(question, [DOW, EMN]))
    assert plan is not None and plan.intent is Intent.comparison
    assert _calls(plan) == [("compare_metrics", ["revenue_fy", "operating_margin_fy"], LATEST_FY)]
    assert plan.steps[0].args["issuer_ciks"] == [DOW.cik, EMN.cik]
    assert not validate_plan(plan, allowed_ciks={DOW.cik, EMN.cik}, metric_ids=set(_ALL_BASIS))


def test_scenario_3_financial_health_uses_the_standard_metric_set() -> None:
    question = "Evaluate LyondellBasell's financial health using its latest available annual financial information."
    plan = fast_path(_production_inputs(question, [LYB]))
    assert plan is not None and plan.intent is Intent.financial_metric
    assert _calls(plan) == [
        ("calculate_metric", "revenue_growth_yoy_fy", LATEST_FY),
        ("calculate_metric", "operating_margin_fy", LATEST_FY),
        ("calculate_metric", "net_profit_margin_fy", LATEST_FY),
        ("calculate_metric", "free_cash_flow_v1", LATEST_FY),
        # the balance sheet at the same fiscal-year end as the flows (not the latest 10-Q)
        ("calculate_metric", "current_ratio", LATEST_FY),
        ("calculate_metric", "debt_to_equity_v1", LATEST_FY),
    ]
    # a single balance-sheet question still reads the latest balance sheet
    alone = fast_path(_production_inputs("What is LyondellBasell's current ratio?", [LYB]))
    assert alone is not None and _calls(alone) == [("calculate_metric", "current_ratio", LATEST_INSTANT)]


def test_scenario_4_a_risk_question_is_left_to_the_risk_template() -> None:
    question = "Identify the major business and financial risks facing Dow based on its latest annual 10-K filing."
    assert fast_path(_production_inputs(question, [DOW])) is None
    assert fallback_plan(_production_inputs(question, [DOW])).intent is Intent.risk_regulatory


def test_scenario_5_follow_ups_inherit_metrics_and_period_from_the_conversation() -> None:
    # turn 2: names its metric; "the same year" keeps an explicit fiscal year of the conversation
    fy2025 = PeriodSpec(kind="fiscal_year", fiscal_year=2025)
    turn2 = fast_path(_production_inputs(
        "What was its operating income for the same year?", [DOW], context_metrics=("revenue_fy",), context_period=fy2025
    ))
    assert turn2 is not None and _calls(turn2) == [("calculate_metric", "operating_income_fy", _fy(2025))]
    # turn 3: "that" is the previous answer's metric, compared for both companies
    turn3 = fast_path(_production_inputs(
        "Compare that with Eastman Chemical.", [DOW, EMN], context_metrics=("operating_income_fy",)
    ))
    assert turn3 is not None and turn3.intent is Intent.comparison
    assert _calls(turn3) == [("compare_metrics", ["operating_income_fy"], LATEST_FY)]
    # turn 4: names its own metric
    turn4 = fast_path(_production_inputs(
        "Which company had the better operating margin?", [DOW, EMN], context_metrics=("operating_income_fy",)
    ))
    assert turn4 is not None and _calls(turn4) == [("compare_metrics", ["operating_margin_fy"], LATEST_FY)]
    # turn 5: the evidence behind "that comparison"
    turn5 = fast_path(_production_inputs(
        "Show me the SEC filing evidence supporting that comparison.", [DOW, EMN], context_metrics=("operating_margin_fy",)
    ))
    assert turn5 is not None and _calls(turn5)[0] == ("compare_metrics", ["operating_margin_fy"], LATEST_FY)
    # and the statement / MD&A passages behind the figures, for each company
    evidence = turn5.steps[1:]
    assert [(s.tool, s.args["issuer_ciks"], s.args["section_codes"]) for s in evidence] == [
        ("hybrid_retrieve", [DOW.cik], ["10K.ITEM_7", "10K.ITEM_8"]),
        ("hybrid_retrieve", [EMN.cik], ["10K.ITEM_7", "10K.ITEM_8"]),
    ]
    # the sales lines and results of operations behind an operating-margin comparison; not "income before
    # income taxes", which ranked the income-tax note first live (2026-12-02, turn 5)
    query = evidence[0].args["query_text"]
    assert "net sales" in query and "results of operations" in query and "income taxes" not in query
    assert not validate_plan(turn5, allowed_ciks={DOW.cik, EMN.cik}, metric_ids=set(_ALL_BASIS))
    # without a reference back, nothing is inherited
    assert requested_metrics(_production_inputs("What risks does it face?", [DOW], context_metrics=("revenue_fy",))) == []


def test_metric_words_need_a_figure_and_narrow_analyses_yield_to_a_named_metric() -> None:
    # "revenue" as a topic is not a request for the figure
    assert financial_plan(_production_inputs("What did Dow say about the drivers of revenue?", [DOW])) is None
    assert financial_plan(_production_inputs("How do raw material costs affect Dow's revenue?", [DOW])) is None
    # a named metric is not widened to every margin
    assert requested_metrics(_production_inputs("What was Dow's gross margin?", [DOW])) == ["gross_margin_fy"]
    # plural metric words count
    assert requested_metrics(_production_inputs("Compare the operating margins of Dow and Eastman", [DOW, EMN])) == [
        "operating_margin_fy"
    ]
    # revenue with a change word is revenue growth (both years' revenue are its inputs)
    assert requested_metrics(_production_inputs("How did revenue change year over year?", [DOW])) == [
        "revenue_growth_yoy_fy"
    ]
    assert requested_metrics(_production_inputs("What was its total debt?", [DOW])) == ["total_debt_v1"]
    assert requested_metrics(_production_inputs("Is LyondellBasell becoming more profitable?", [LYB]))[:3] == [
        "gross_margin_fy", "operating_margin_fy", "net_profit_margin_fy",
    ]
    assert requested_metrics(_production_inputs("Analyse Dow's debt and liquidity.", [DOW])) == [
        "current_ratio", "working_capital", "operating_cash_flow_fy", "free_cash_flow_v1", "total_debt_v1",
        "debt_to_equity_v1", "interest_coverage_oi_v1",
    ]
    debt_plan = financial_plan(_production_inputs("Analyse Dow's debt and liquidity.", [DOW]))
    assert debt_plan is not None and len(debt_plan.steps) == 6  # at most six plan steps


def test_a_bare_comparison_compares_the_standard_results_set() -> None:
    plan = financial_plan(_production_inputs("Compare Dow and Eastman Chemical.", [DOW, EMN]))
    assert plan is not None and plan.intent is Intent.comparison
    assert _calls(plan) == [(
        "compare_metrics",
        ["revenue_fy", "revenue_growth_yoy_fy", "gross_margin_fy", "operating_margin_fy", "net_income_fy",
         "operating_cash_flow_fy"],
        LATEST_FY,
    )]
    # a comparison about something else is not a bare comparison
    assert financial_plan(_production_inputs("Compare Dow and Eastman Chemical's sustainability goals.", [DOW, EMN])) is None


def test_a_follow_up_inherits_the_previous_companies_unless_it_is_about_others() -> None:
    from uuid import uuid4

    from cii.agents.conversation import ConversationContext

    context = ConversationContext(
        previous_query_run_id=uuid4(), question="What was Dow's latest annual revenue?", targets=(DOW,),
        metric_ids=("revenue_fy",), period=None, intent=Intent.financial_metric,
    )
    assert inherited_targets("What was its operating income for the same year?", context, []) == [DOW]
    assert inherited_targets("Compare that with Eastman Chemical.", context, [EMN]) == [DOW, EMN]
    assert inherited_targets("What about Eastman Chemical?", context, [EMN]) == []  # Eastman alone
    assert inherited_targets("What do other chemical companies say about tariffs?", context, []) == []
    assert inherited_targets("Anything else?", None, []) == []
    # "What about Eastman Chemical?" switched to Eastman; "Compare their ..." means both (live 2026-12-02)
    switched = ConversationContext(
        previous_query_run_id=uuid4(), question="What about Eastman Chemical?", targets=(EMN,),
        metric_ids=("revenue_fy",), period=None, intent=Intent.financial_metric, earlier_targets=(DOW,),
    )
    assert inherited_targets("Compare their operating margins.", switched, []) == [DOW, EMN]
    assert inherited_targets("Which of the two had the higher margin?", switched, []) == [DOW, EMN]
    assert inherited_targets("What was its operating margin?", switched, []) == [EMN]
    assert inherited_targets("Compare it with last year.", switched, []) == [EMN]  # periods, not companies
    same = ConversationContext(
        previous_query_run_id=uuid4(), question="And its net income?", targets=(EMN,),
        metric_ids=(), period=None, intent=Intent.financial_metric, earlier_targets=(EMN,),
    )
    assert inherited_targets("Compare their margins.", same, []) == [EMN]
    assert planner_question("What about margins?", context).endswith(
        "(This follows up the previous question: What was Dow's latest annual revenue?)"
    )


def test_every_catalogue_metric_has_filing_search_words() -> None:
    from cii.agents.planning import search_text

    for metric_id in _ALL_BASIS:
        assert search_text([metric_id]) != "results of operations", metric_id
    assert search_text(["total_debt_v1"]) == "total debt long-term debt borrowings"
    assert search_text(["revenue_fy", "operating_margin_fy"]).startswith("net sales revenue operating income")


def test_ambiguous_sales_and_quarter_questions_are_left_to_the_model_planner() -> None:
    assert financial_plan(_production_inputs("What were Dow's sales to China?", [DOW])) is None
    assert financial_plan(_production_inputs("What was Dow's revenue in Q2 2025?", [DOW])) is None
    quarterly = financial_plan(_production_inputs("What was Dow's comparable quarter revenue growth?", [DOW]))
    assert quarterly is not None and _calls(quarterly) == [
        ("calculate_metric", "revenue_growth_yoy_quarter", {"kind": "latest_quarter"})
    ]


def test_debt_to_equity_comes_with_total_debt_and_financing_risk_gets_figures_and_risk_text() -> None:
    assert requested_metrics(_production_inputs(
        "Calculate debt-to-equity using a clearly stated definition of debt and reported equity.", [DOW]
    )) == ["debt_to_equity_v1", "total_debt_v1"]
    plan = financial_plan(_production_inputs(
        "Compare two selected issuers on debt maturity, liquidity and financing risk.", [DOW, EMN]
    ))
    assert plan is not None and plan.intent is Intent.comparison
    assert [s.tool for s in plan.steps] == ["compare_metrics", "hybrid_retrieve", "hybrid_retrieve"]
    assert set(plan.steps[0].args["metric_ids"]) >= {"current_ratio", "total_debt_v1", "debt_to_equity_v1"}
    assert plan.steps[1].args["section_codes"] == ["10K.ITEM_1A", "10K.ITEM_3", "10K.ITEM_7", "10Q.P2_ITEM_1", "10Q.P2_ITEM_1A"]
    assert not validate_plan(plan, allowed_ciks={DOW.cik, EMN.cik}, metric_ids=set(_ALL_BASIS))
    # a risk question without figures is still left to the risk template
    assert financial_plan(_production_inputs("Identify significant financial risks for Dow.", [DOW])) is None


def test_debt_named_with_other_metrics_is_planned_not_dropped() -> None:
    """Production run 103a7999 (2026-12-02): "Compare Dow and LyondellBasell on revenue, net income, operating
    margin and debt." planned revenue, net income and operating margin only, and the answer was silent on debt.
    A question that names other metrics and debt now gets the total debt figure too."""
    question = "Compare Dow and LyondellBasell on revenue, net income, operating margin and debt. Cite the underlying SEC filings."
    assert requested_metrics(_production_inputs(question, [DOW, EMN])) == [
        "revenue_fy", "net_income_fy", "operating_margin_fy", "total_debt_v1",
    ]
    plan = financial_plan(_production_inputs(question, [DOW, EMN]))
    assert plan is not None and plan.steps[0].tool == "compare_metrics"
    assert plan.steps[0].args["metric_ids"] == ["revenue_fy", "net_income_fy", "operating_margin_fy", "total_debt_v1"]
    # not for net debt (another measure), and no second debt metric when one is already named
    assert "total_debt_v1" not in requested_metrics(_production_inputs("What were Dow's revenue and net debt?", [DOW]))
    assert requested_metrics(_production_inputs("Compare revenue and debt-to-equity for Dow.", [DOW])).count("total_debt_v1") == 1
    assert requested_metrics(_production_inputs("What were Dow's revenue and total debt?", [DOW])).count("total_debt_v1") == 1
