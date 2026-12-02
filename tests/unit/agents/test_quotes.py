"""Filing passages that state a calculation's figures (6.3, 2026-12-02)."""

from __future__ import annotations

from cii.agents.quotes import (
    QUOTE_MAX,
    best_quote,
    evidence_query,
    figures_in_filing_format,
    supports_figures,
)
from cii.contracts.enums import EvidenceKind
from cii.contracts.retrieval import EvidenceItem
from tests.fakes.agents import DOW, LYB, calculation, chunk, fact


def _item(label: str, text: str, ref=DOW) -> EvidenceItem:
    return EvidenceItem(label=label, kind=EvidenceKind.chunk, chunk=chunk(ref, text, rank=int(label[1:])))


def _calc_with(values: list[str], ref=DOW, unit: str = "USD"):  # type: ignore[no-untyped-def]
    calc = calculation(ref)
    inputs = [
        calc.trace.inputs[0].model_copy(update={"role": f"r{n}", "fact": fact(ref, v).model_copy(update={"unit": unit})})
        for n, v in enumerate(values)
    ]
    return calc.model_copy(update={"trace": calc.trace.model_copy(update={"inputs": inputs})})


def test_usd_inputs_are_written_in_millions_as_a_filing_prints_them() -> None:
    calc = _calc_with(["39968000000", "-2511000000", "250000"])
    assert figures_in_filing_format([calc], DOW.issuer_id) == ["39,968", "2,511"]  # sign dropped, < 1M skipped
    assert figures_in_filing_format([calc], LYB.issuer_id) == []
    assert figures_in_filing_format([_calc_with(["12345"], unit="shares")], DOW.issuer_id) == []


def test_the_evidence_query_gains_the_figures_within_the_request_limit() -> None:
    assert evidence_query("net sales revenue", ["39,968", "2,511"]) == "net sales revenue 39,968 2,511"
    assert len(evidence_query("x" * 295, ["39,968"])) <= 300


def test_the_unit_stating_most_figures_wins_and_a_table_row_is_quoted_verbatim() -> None:
    items = [
        _item("E1", "Income taxes were affected by valuation allowances. The Company recorded a tax charge."),
        _item("E2", "| Net sales | $39,968 | $42,964 |\n| Income (loss) before income taxes | $(2,511) | $1,600 |"),
        _item("E3", "Net sales in 2025 were $39,968 million, down 7 percent from the prior year."),
    ]
    quote = best_quote(items, ["39,968", "2,511"], "net sales revenue income before income taxes")
    assert quote is not None and quote.figures in (("39,968",), ("2,511",))
    assert quote.text in items[1].chunk.text or quote.text in items[2].chunk.text  # verbatim


def test_a_figure_inside_a_larger_number_does_not_count() -> None:
    items = [_item("E1", "Capacity reached 139,968 metric tons in the period under review.")]
    assert best_quote(items, ["39,968"], "net sales revenue") is None


def test_without_a_figure_only_a_passage_sharing_the_metric_words_is_quoted() -> None:
    unrelated = [_item("E1", "Certain long-term contracts include a series of distinct goods delivered continuously.")]
    assert best_quote(unrelated, ["39,968"], "net sales revenue operating income results of operations") is None
    related = [_item("E1", "Net sales revenue and operating income results of operations are discussed below.")]
    assert best_quote(related, ["39,968"], "net sales revenue operating income results of operations") is not None


def test_a_long_sentence_is_cut_around_the_figure_with_ellipses() -> None:
    text = ("Lorem ipsum dolor sit amet " * 20) + "net sales were $39,968 million in 2025 " + ("consectetur adipiscing " * 20) + "end."
    quote = best_quote([_item("E1", text)], ["39,968"], "net sales")
    assert quote is not None and len(quote.text) <= QUOTE_MAX + 2 and "39,968" in quote.text
    assert quote.text.startswith("…") and quote.text.endswith("…")


def test_an_evidence_sentence_states_a_figure_or_the_metric_words() -> None:
    assert supports_figures("Dow's net sales were $39,968 million.", ["39,968"], "net sales revenue")
    assert not supports_figures("Certain contracts include feedstocks.", ["39,968"], "net sales revenue")
