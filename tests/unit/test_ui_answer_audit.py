"""Unsupported statements must never look like verified facts."""

from __future__ import annotations

from datetime import UTC, date, datetime

from api_contract.models import (
    AnswerBlock,
    CalcInput,
    CalculationResult,
    Citation,
    CitationLocator,
    ContextExclusion,  # noqa: F401  (import check)
    PeriodRef,
    ResearchAnswer,
    ResearchContext,
)
from app.domain.answer_audit import audit_answer

CIK = "0099000101"
ACC = "0099000101-26-000001"


def cite(label: str, validation: str = "verified") -> Citation:
    return Citation(
        label=label, kind="filing_text", cik=CIK, issuer_name="Demo", form="10-K", accession=ACC, filing_date=date(2026, 2, 1),
        locator=CitationLocator(label="Item 1A"), excerpt="text", validation=validation,
    )


def calc(status: str = "ok", *, with_inputs: bool = True) -> CalculationResult:
    period = PeriodRef(end=date(2025, 12, 31), label="FY2025")
    inputs = [CalcInput(label="Revenue", concept="us-gaap:Revenues", value="100", unit="USD", period=period, accession=ACC, cik=CIK)]
    return CalculationResult(
        calculation_id="calc-1", metric_id="gross_margin_fy", label="Gross margin", cik=CIK, issuer_name="Demo", status=status,
        value="30.00" if status in ("ok", "ok_with_warnings") else None, unit="percent" if status in ("ok", "ok_with_warnings") else None,
        formula="a / b", inputs=inputs if with_inputs else [],
    )


def answer(blocks, citations=(), calcs=()) -> ResearchAnswer:
    return ResearchAnswer(
        query_id="qry-00000001", outcome="answered", blocks=list(blocks), citations=list(citations), calculations=list(calcs),
        context=ResearchContext(cap=12, effective=[CIK], user_selected=[CIK]), generated_at=datetime(2026, 11, 25, tzinfo=UTC),
        trace_id="trace-0000000001", disclaimer="Not advice.",
    )


def kinds(a: ResearchAnswer) -> list[str]:
    return [b.effective for b in audit_answer(a).blocks]


def test_fact_with_validated_citation_is_a_fact():
    a = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1"])], [cite("E1")])
    assert kinds(a) == ["fact"] and not audit_answer(a).has_unverified


def test_fact_without_any_citation_is_unverified():
    assert kinds(answer([AnswerBlock(kind="fact", text="x")])) == ["unverified"]


def test_fact_citing_unknown_label_is_unverified_and_label_reported():
    a = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E9"])], [cite("E1")])
    audited = audit_answer(a)
    assert [b.effective for b in audited.blocks] == ["unverified"] and audited.unresolved_labels == ("E9",)


def test_fact_whose_only_citation_failed_validation_is_unverified():
    a = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1"])], [cite("E1", "failed")])
    assert kinds(a) == ["unverified"]


def test_weak_support_is_flagged_but_still_a_fact():
    a = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1"])], [cite("E1", "weak_support")])
    block = audit_answer(a).blocks[0]
    assert block.effective == "fact" and block.weak and block.notes


def test_one_failed_one_valid_citation_keeps_fact():
    a = answer([AnswerBlock(kind="fact", text="x", citation_labels=["E1", "E2"])], [cite("E1", "failed"), cite("E2")])
    assert kinds(a) == ["fact"]


def test_calculation_needs_a_computed_result_with_inputs():
    ok = answer([AnswerBlock(kind="calculation", text="x", calculation_id="calc-1")], calcs=[calc()])
    assert kinds(ok) == ["calculation"]
    missing = answer([AnswerBlock(kind="calculation", text="x", calculation_id="calc-404")], calcs=[calc()])
    assert kinds(missing) == ["unverified"]
    not_computable = answer([AnswerBlock(kind="calculation", text="x", calculation_id="calc-1")], calcs=[calc("not_computable")])
    assert kinds(not_computable) == ["unverified"]
    no_inputs = answer([AnswerBlock(kind="calculation", text="x", calculation_id="calc-1")], calcs=[calc(with_inputs=False)])
    assert kinds(no_inputs) == ["unverified"]


def test_interpretation_is_never_promoted_to_fact_even_with_citations():
    a = answer([AnswerBlock(kind="interpretation", text="x", citation_labels=["E1"])], [cite("E1")])
    assert kinds(a) == ["interpretation"]


def test_contradiction_with_fewer_than_two_sources_is_marked_unconfirmed():
    one = audit_answer(answer([AnswerBlock(kind="contradiction", text="x", citation_labels=["E1"])], [cite("E1")])).blocks[0]
    assert one.effective == "contradiction" and one.notes
    two = audit_answer(answer([AnswerBlock(kind="contradiction", text="x", citation_labels=["E1", "E2"])], [cite("E1"), cite("E2")])).blocks[0]
    assert not two.notes


def test_missing_evidence_is_kept_and_counts_are_reported():
    a = answer([AnswerBlock(kind="missing_evidence", text="none"), AnswerBlock(kind="fact", text="y")])
    audited = audit_answer(a)
    assert audited.counts == {"missing_evidence": 1, "unverified": 1} and audited.has_unverified


def _calc_as(calculation_id: str, status: str = "ok") -> CalculationResult:
    return calc(status).model_copy(update={"calculation_id": calculation_id})


def test_a_statement_comparing_two_computed_calculations_is_a_calculation():
    """Live 2026-12-02 (Dow vs Eastman): "Dow reported revenue of USD 39,968.0 million, while Eastman reported
    USD 8,752.0 million [E1][E2]" cites one calculation per issuer. With a single ``calculation_id`` it could
    resolve to neither and was shown as an unverified statement although both citations were valid."""
    block = AnswerBlock(kind="calculation", text="x", citation_labels=["E1", "E2"], calculation_ids=["calc-a", "calc-b"])
    audited = audit_answer(answer([block], [cite("E1"), cite("E2")], [_calc_as("calc-a"), _calc_as("calc-b")]))
    item = audited.blocks[0]
    assert item.effective == "calculation" and not audited.has_unverified
    assert [c.calculation_id for c in item.calculations] == ["calc-a", "calc-b"]


def test_a_comparison_is_unverified_when_any_calculation_it_cites_was_not_computed_or_is_unknown():
    block = AnswerBlock(kind="calculation", text="x", calculation_ids=["calc-a", "calc-b"])
    assert kinds(answer([block], calcs=[_calc_as("calc-a"), _calc_as("calc-b", "not_computable")])) == ["unverified"]
    assert kinds(answer([block], calcs=[_calc_as("calc-a")])) == ["unverified"]
    no_inputs = _calc_as("calc-b").model_copy(update={"inputs": []})
    assert kinds(answer([block], calcs=[_calc_as("calc-a"), no_inputs])) == ["unverified"]
    # a single id wins over the list: it is what the statement resolved to
    single = AnswerBlock(kind="calculation", text="x", calculation_id="calc-a", calculation_ids=["calc-a"])
    assert kinds(answer([single], calcs=[_calc_as("calc-a")])) == ["calculation"]


def test_a_citation_without_an_excerpt_does_not_claim_a_verified_excerpt():
    from app.components.answer import validation_chip

    assert validation_chip(cite("E1")) == ("Excerpt verified", "ok")
    xbrl = cite("E1").model_copy(update={"kind": "calculation_input", "excerpt": None})
    assert validation_chip(xbrl) == ("Citation verified", "ok")
    assert validation_chip(xbrl.model_copy(update={"validation": "failed"})) == ("Failed validation", "bad")


def test_an_overdue_availability_check_is_not_titled_stale_data():
    from app.components.answer import WARNING_TITLES

    assert WARNING_TITLES["STALE_AVAILABILITY"] == "Availability check overdue"
    source = __import__("pathlib").Path("app/components/answer.py").read_text(encoding="utf-8")
    assert "· **stale**" not in source and "check overdue" in source


def test_an_exact_repeat_of_a_statement_is_shown_and_counted_once():
    block = AnswerBlock(kind="fact", text="Revenue  rose.", citation_labels=["E1"])
    a = answer([block, AnswerBlock(kind="fact", text="Revenue rose.", citation_labels=["E1"]), AnswerBlock(kind="fact", text="Revenue rose.", citation_labels=["E2"])], [cite("E1"), cite("E2")])
    audited = audit_answer(a)
    # whitespace differences are the same statement; the same words citing other evidence are not
    assert len(audited.blocks) == 2 and audited.counts == {"fact": 2}


def test_reported_and_calculated_values_are_told_apart_by_their_formula():
    from app.domain.answer_view import basis

    reported = calc().model_copy(update={"formula": "revenue"})
    assert basis(reported) == "Reported" and basis(calc()) == "Calculated"  # "a / b"


def test_text_without_a_pipe_table_is_one_text_part_and_a_table_is_split_out():
    from app.domain.answer_view import split_tables

    assert [(p.kind, p.text) for p in split_tables("Revenue | rose.\nIt fell later.")] == [("text", "Revenue | rose. It fell later.")]
    parts = split_tables("Before.\n| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 |\nAfter.")
    assert [p.kind for p in parts] == ["text", "table", "text"]
    assert parts[1].header == ("A", "B") and parts[1].rows == (("1", "2"), ("3", ""))
