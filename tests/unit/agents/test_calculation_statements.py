"""One statement per calculation (remediation 2026-12-02, "duplicate calculation evidence").

Production run 103a7999 ("Compare Dow and LyondellBasell on revenue, net income, operating margin and debt")
stated each net income and each pre-tax margin twice: the model's cited sentence, then the engine's line for
the same result, which was kept for substitutes and for net income including noncontrolling interests. The
API attaches each calculation's canonical label, value, period, formula and inputs to the model sentence that
cites it, so a result a kept sentence states needs no second line. Results are identified by ``calc_id``, so
different issuers, periods and definitions are never merged.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from cii.agents.answer import misnames_calculation, repeats_statement
from cii.contracts.calc import CalculationResult, ComparisonResult
from cii.contracts.citations import DraftSentence
from cii.contracts.enums import CalcStatus, ErrorCode, RunStatus
from tests.fakes.agents import DOW, LYB, FakeEngine, Harness, calculation, fact, metric

QUESTION = "Compare Dow and LyondellBasell on revenue, net income and operating margin."


def _input(calc: CalculationResult, group: str, tag: str | None, value: str | None) -> CalculationResult:
    item = calc.trace.inputs[0].model_copy(
        update={
            "role": group,
            "concept_group": group,
            "fact": fact(DOW if calc.issuer_id == DOW.issuer_id else LYB, value, tag=tag)
            if tag is not None and value is not None
            else None,
            "selection_reason": "basis_filing" if value is not None else "missing",
        }
    )
    return calc.model_copy(update={"trace": calc.trace.model_copy(update={"inputs": [item]})})


def usd(ref: Any, metric_id: str, value: str, display: str, *, tag: str = "Revenues", group: str = "revenue") -> CalculationResult:
    calc = calculation(ref, metric_id, value=value, display=display).model_copy(update={"unit": "USD"})
    return _input(calc, group, tag, value)


def nci_net_income(ref: Any, value: str, display: str) -> CalculationResult:
    calc = calculation(ref, "net_income_fy", value=value, display=display, status=CalcStatus.ok_with_warnings)
    return _input(calc.model_copy(update={"unit": "USD"}), "net_income", "ProfitLoss", value)


def ratio(ref: Any, metric_id: str, value: str, display: str) -> CalculationResult:
    return calculation(ref, metric_id, value=value, display=display)


def no_operating_income(ref: Any) -> CalculationResult:
    calc = calculation(ref, "operating_margin_fy", value=None, display=None, status=CalcStatus.not_computable,
                       reasons=[ErrorCode.CALC_MISSING_INPUT])
    return _input(calc, "operating_income", None, None)


class TableEngine(FakeEngine):
    """Returns the given result for each (issuer, metric) it is asked for, in the order asked."""

    def __init__(self, results: list[CalculationResult]) -> None:
        super().__init__()
        self.table = {(r.issuer_id, r.metric_id): r for r in results}

    def compare(self, req):  # type: ignore[no-untyped-def]
        self.requests.append(req)
        cells = [self.table[(i, m)] for i in req.issuer_ids for m in req.metric_ids if (i, m) in self.table]
        return ComparisonResult(cells=cells, alignment_notes=[], non_comparability=[])

    def calculate(self, req):  # type: ignore[no-untyped-def]
        self.requests.append(req)
        return self.table[(req.issuer_id, req.metric_id)]


DOW_REVENUE = usd(DOW, "revenue_fy", "39968000000", "USD 39,968.0 million")
LYB_REVENUE = usd(LYB, "revenue_fy", "30153000000", "USD 30,153.0 million")
DOW_NI = nci_net_income(DOW, "-2444000000", "USD -2,444.0 million")
LYB_NI = nci_net_income(LYB, "-738000000", "USD -738.0 million")
DOW_OM = no_operating_income(DOW)
LYB_OM = ratio(LYB, "operating_margin_fy", "-0.01392896", "-1.4%")
DOW_PTM = ratio(DOW, "pretax_margin_fy", "-0.06282526", "-6.3%")
LYB_PTM = ratio(LYB, "pretax_margin_fy", "-0.02371240", "-2.4%")
ALL = [DOW_REVENUE, DOW_NI, DOW_OM, LYB_REVENUE, LYB_NI, LYB_OM, DOW_PTM, LYB_PTM]
# evidence labels in plan order: s1 compares issuer by issuer, then its substitute dispatch (pre-tax margins)
LABEL = {
    (DOW.issuer_id, "revenue_fy"): "E1", (DOW.issuer_id, "net_income_fy"): "E2", (DOW.issuer_id, "operating_margin_fy"): "E3",
    (LYB.issuer_id, "revenue_fy"): "E4", (LYB.issuer_id, "net_income_fy"): "E5", (LYB.issuer_id, "operating_margin_fy"): "E6",
    (DOW.issuer_id, "pretax_margin_fy"): "E7", (LYB.issuer_id, "pretax_margin_fy"): "E8",
}


def _run(script: str, results: list[CalculationResult] = ALL, question: str = QUESTION) -> Any:
    h = Harness(chat_script=[script], engine=TableEngine(results))
    h.agent._services.tools.metrics.metrics.extend([
        metric("revenue_fy", "Revenue (reported), fiscal year"),
        metric("net_income_fy", "Net income attributable to parent (reported), fiscal year"),
        metric("pretax_margin_fy", "Pre-tax margin (income before income taxes / revenue), fiscal year"),
    ])
    env = h.run(question, (DOW, LYB))
    assert env.status is RunStatus.completed, env.answer_markdown
    return env


def _calculated(env: Any) -> str:
    md = env.answer_markdown or ""
    return md.split("**Calculated metrics**", 1)[1].split("**Limitations**", 1)[0] if "**Calculated metrics**" in md else ""


def _limitations(env: Any) -> str:
    md = env.answer_markdown or ""
    return md.split("**Limitations**", 1)[1] if "**Limitations**" in md else ""


PRODUCTION_LIKE = (
    "Dow Inc. reported revenue of USD 39,968.0 million for FY2025, while LyondellBasell Industries N.V. reported "
    "revenue of USD 30,153.0 million for the same period [E1][E4]. "
    "Dow Inc. had a net income (loss) of USD -2,444.0 million, whereas LyondellBasell Industries N.V. had a net "
    "income (loss) of USD -738.0 million [E2][E5]. "
    "LyondellBasell Industries N.V. had an operating margin of -1.4% [E6]. "
    "Dow Inc. had a pretax margin of -6.3%, and LyondellBasell Industries N.V. had a pretax margin of -2.4% [E7][E8]."
)


# 1 + 2: the production answer, each figure once; the pre-tax margins named as such; the NCI basis named once
def test_the_production_comparison_states_each_figure_once() -> None:
    env = _run(PRODUCTION_LIKE)
    calculated = _calculated(env)
    for figure in ("39,968.0", "30,153.0", "-2,444.0", "-738.0", "-1.4%", "-6.3%", "-2.4%"):
        assert calculated.count(figure) == 1, (figure, calculated)
    assert "calculated by the CII engine" not in calculated  # every result is stated by a cited sentence
    assert "pretax margin of -6.3%" in calculated and "pretax margin of -2.4%" in calculated
    limitations = _limitations(env)
    assert limitations.count(
        "Net income for Dow Inc. and LyondellBasell Industries N.V. is consolidated net income including "
        "noncontrolling interests (us-gaap:ProfitLoss)"
    ) == 1
    # the operating margin Dow cannot have is a limitation, with the substitution said once
    assert limitations.count("Shown instead for reference: Pre-tax margin") == 1
    assert "Operating margin, fiscal year, Dow Inc., FY2025: not available" in limitations


# 8: every unique calculation keeps its id, inputs and provenance; citations point at their calculation
def test_every_calculation_keeps_its_identity_inputs_and_citation() -> None:
    env = _run(PRODUCTION_LIKE)
    assert [c.calc_id for c in env.calculations] == [c.calc_id for c in ALL]
    by_id = {c.calc_id: c for c in env.calculations}
    assert by_id[DOW_NI.calc_id].trace.inputs[0].fact is not None
    assert by_id[DOW_NI.calc_id].trace.inputs[0].fact.tag == "ProfitLoss"
    cited = {c.calc_id for c in env.citations if c.calc_id is not None}
    assert cited == {c.calc_id for c in ALL if c.value is not None}
    assert all(c.accession_number for c in env.citations)


# 2: a sentence that calls the pre-tax substitute "operating margin" misnames it: removed, the engine line names it
def test_a_pre_tax_margin_called_operating_margin_is_removed_and_the_engine_line_names_it() -> None:
    script = (
        "Dow Inc. reported revenue of USD 39,968.0 million [E1]. "
        "Dow's operating margin was -6.3% in FY2025 [E7]."
    )
    env = _run(script)
    calculated = _calculated(env)
    assert "Dow's operating margin was -6.3%" not in (env.answer_markdown or "")
    assert "Pre-tax margin (income before income taxes / revenue), fiscal year, Dow Inc., FY2025: -6.3%" in calculated
    assert calculated.count("-6.3%") == 1


def test_net_income_including_nci_called_attributable_to_the_parent_is_removed() -> None:
    script = "Net income attributable to Dow Inc. was USD -2,444.0 million in FY2025 [E2]."
    env = _run(script)
    md = env.answer_markdown or ""
    assert "attributable to Dow" not in md
    assert "Net income including noncontrolling interests (reported), fiscal year, Dow Inc., FY2025: USD -2,444.0 million" in md
    assert md.count("-2,444.0") == 1
    assert "consolidated net income including noncontrolling interests (us-gaap:ProfitLoss), as labelled" not in md


# 3 + 4: a result the model did not state keeps its line; two issuers' results of one metric stay separate
def test_a_result_the_model_did_not_state_keeps_its_engine_line_and_issuers_stay_separate() -> None:
    script = "Dow Inc. reported revenue of USD 39,968.0 million for FY2025 [E1]."
    env = _run(script)
    calculated = _calculated(env)
    assert calculated.count("39,968.0") == 1
    assert "Revenue (reported), fiscal year, LyondellBasell Industries N.V., FY2025: USD 30,153.0 million" in calculated
    assert "Revenue (reported), fiscal year, Dow Inc., FY2025" not in calculated
    revenue = [c for c in env.calculations if c.metric_id == "revenue_fy"]
    assert {c.issuer_id for c in revenue} == {DOW.issuer_id, LYB.issuer_id} and len(revenue) == 2


# 6: different calculation definitions of one issuer and period stay separate
def test_operating_and_pre_tax_margin_of_one_issuer_stay_separate() -> None:
    script = "LyondellBasell Industries N.V. had an operating margin of -1.4% in FY2025 [E6]."
    env = _run(script)
    calculated = _calculated(env)
    assert "operating margin of -1.4%" in calculated
    assert "Pre-tax margin (income before income taxes / revenue), fiscal year, LyondellBasell Industries N.V., FY2025: -2.4%" in calculated
    assert {c.metric_id for c in env.calculations if c.issuer_id == LYB.issuer_id} >= {"operating_margin_fy", "pretax_margin_fy"}


# 5: different reporting periods stay separate
def test_the_same_metric_for_two_periods_keeps_both_results() -> None:
    fy2024 = usd(DOW, "revenue_fy", "42964000000", "USD 42,964.0 million").model_copy(
        update={"period_label": "FY2024", "calc_id": UUID(int=2024)}
    )
    h = Harness(chat_script=["Dow Inc. reported revenue of USD 39,968.0 million for FY2025 [E1]."], engine=FakeEngine([DOW_REVENUE, fy2024]))
    h.agent._services.tools.metrics.metrics.append(metric("revenue_fy", "Revenue (reported), fiscal year"))
    env = h.run("What was Dow's revenue in fiscal 2025 and fiscal 2024?")
    md = env.answer_markdown or ""
    assert [r.period.fiscal_year for r in h.engine.requests] == [2025, 2024]  # type: ignore[union-attr]
    assert sorted(c.period_label for c in env.calculations if c.metric_id == "revenue_fy") == ["FY2024", "FY2025"]
    # the model stated FY2025 only: FY2024 keeps its own engine line, FY2025 is stated once
    assert "Revenue (reported), fiscal year, Dow Inc., FY2024: USD 42,964.0 million" in md
    assert "Revenue (reported), fiscal year, Dow Inc., FY2025" not in md
    assert md.count("39,968.0") == 1


# 7: a repeated reference that adds a comparison is kept; a plain repeat is removed
def test_a_repeat_is_removed_but_a_sentence_that_adds_meaning_is_kept() -> None:
    script = (
        "Dow Inc. reported revenue of USD 39,968.0 million, while LyondellBasell Industries N.V. reported "
        "USD 30,153.0 million [E1][E4]. "
        "Dow Inc.'s revenue was USD 39,968.0 million in FY2025 [E1]. "
        "Dow Inc.'s revenue of USD 39,968.0 million was higher than LyondellBasell Industries N.V.'s [E1][E4]."
    )
    env = _run(script)
    calculated = _calculated(env)
    assert "Dow Inc.'s revenue was USD 39,968.0 million in FY2025" not in calculated
    assert "was higher than LyondellBasell Industries N.V.'s" in calculated


def test_the_repeat_rule_needs_the_same_calculations_and_figures() -> None:
    labels = {"E1", "E4"}
    first = DraftSentence(index=0, text="Dow's revenue was USD 39,968.0 million and LYB's USD 30,153.0 million.", labels=["E1", "E4"])
    plain = DraftSentence(index=1, text="Dow reported USD 39,968.0 million of revenue.", labels=["E1"])
    growth = DraftSentence(index=2, text="Dow's revenue fell 7.0% to USD 39,968.0 million.", labels=["E1"])
    other_calc = DraftSentence(index=3, text="Dow reported USD 39,968.0 million of revenue.", labels=["E9"])
    assert repeats_statement(plain, first, labels)
    assert not repeats_statement(growth, first, labels)  # adds a figure
    assert not repeats_statement(other_calc, first, labels | {"E9"})  # cites a calculation the first does not
    assert not repeats_statement(first, plain, labels)  # adds an issuer and a figure


def test_misnaming_is_judged_against_the_calculation_actually_cited() -> None:
    assert misnames_calculation("Dow's operating margin was -6.3%", DOW_PTM)
    assert misnames_calculation("Dow's EBIT margin was -6.3%", DOW_PTM)
    assert not misnames_calculation("Dow's pre-tax margin was -6.3%", DOW_PTM)
    assert not misnames_calculation("Dow's margin before income taxes was -6.3%", DOW_PTM)
    assert not misnames_calculation("LyondellBasell's operating margin was -1.4%", LYB_OM)  # a GAAP operating margin
    assert misnames_calculation("Net income attributable to Dow Inc. was USD -2,444.0 million", DOW_NI)
    assert not misnames_calculation("Net loss attributable to noncontrolling interests was small", DOW_NI)
    assert not misnames_calculation("Dow's net loss was USD 2,444.0 million", DOW_NI)


def test_a_result_reached_by_two_steps_is_listed_once() -> None:
    """The same ``calc_id`` under two evidence labels is one result; different ids are all kept."""
    from types import SimpleNamespace

    from cii.agents.answer import _packed_calculations
    from cii.contracts.enums import EvidenceKind
    from cii.contracts.retrieval import EvidenceItem

    items = [
        EvidenceItem(label=f"E{n}", kind=EvidenceKind.calculation, calculation=calc)
        for n, calc in enumerate([DOW_PTM, LYB_PTM, DOW_PTM, LYB_OM], start=1)
    ]
    state = SimpleNamespace(evidence=items)
    packed = _packed_calculations(state, SimpleNamespace(packed_labels=[]))  # type: ignore[arg-type]
    assert [c.calc_id for c in packed] == [DOW_PTM.calc_id, LYB_PTM.calc_id, LYB_OM.calc_id]
    only = _packed_calculations(state, SimpleNamespace(packed_labels=["E3", "E4"]))  # type: ignore[arg-type]
    assert [c.calc_id for c in only] == [DOW_PTM.calc_id, LYB_OM.calc_id]
    assert Decimal("-0.06282526") == packed[0].value
