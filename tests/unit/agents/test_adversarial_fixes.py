"""Two fixes found by the capstone adversarial suite (``tests/integration_app/test_adversarial_capstone.py``).

* R03 (fabricated citation request): a model sentence that quotes the company and cites only a calculation passed,
  because a calculation is checked for figures only and the sentence had none. A quotation is now verified against
  the cited filing text, and a quotation no cited passage contains removes the sentence.
* R04 / R09: a conflicted or wrong-unit fact is excluded from a calculation, so its input looked missing and the
  answer said the value "is not reported for this period". The reason is now stated as it is.
"""

from __future__ import annotations

from cii.agents.answer import _unavailable_text
from cii.agents.nodes.critic import _unverified_quotation
from cii.contracts.enums import CalcStatus, ErrorCode
from tests.fakes.agents import DOW, calculation

PASSAGE = "Environmental permits for the solvent units require monitoring of emissions, waste water and stored raw materials."


class _Chunk:
    def __init__(self, text: str) -> None:
        self.text = text


class _Item:
    def __init__(self, text: str | None) -> None:
        self.chunk = _Chunk(text) if text is not None else None


def test_a_quotation_must_occur_in_a_cited_filing_passage() -> None:
    items = {"E1": _Item(PASSAGE), "E2": _Item(None)}  # E2: a calculation (no filing text)
    assert not _unverified_quotation('The company says "monitoring of emissions, waste water" is required.', ["E1"], items)  # type: ignore[arg-type]
    assert not _unverified_quotation("The company says “Monitoring of  emissions” matters.", ["E1"], items)  # type: ignore[arg-type]
    assert _unverified_quotation('The company states that "revenue doubled in 2025 thanks to record demand".', ["E2"], items)  # type: ignore[arg-type]
    assert _unverified_quotation('It says "revenue doubled in 2025".', ["E1"], items)  # type: ignore[arg-type]
    assert _unverified_quotation('It says "monitoring of emissions".', ["E9"], items)  # type: ignore[arg-type]


def test_sentences_without_a_quotation_are_left_to_the_other_checks() -> None:
    items = {"E2": _Item(None)}
    assert not _unverified_quotation("Revenue was USD 4,567.0 million in FY2025.", ["E2"], items)  # type: ignore[arg-type]
    assert not _unverified_quotation('A short "quote" is not checked.', ["E2"], items)  # type: ignore[arg-type]


def test_a_conflict_is_stated_as_a_conflict_not_as_missing() -> None:
    conflicted = calculation(DOW, "revenue_fy", value=None, status=CalcStatus.conflict, reasons=[ErrorCode.FACTS_CONFLICT])
    text = _unavailable_text(conflicted)
    assert "conflicting values" in text and "not reported" not in text


def test_a_unit_or_currency_mismatch_is_stated_with_no_conversion() -> None:
    euro = calculation(DOW, "gross_margin_fy", value=None, status=CalcStatus.not_computable, reasons=[ErrorCode.CALC_UNIT_MISMATCH])
    text = _unavailable_text(euro)
    assert "different unit or currency" in text and "does not convert" in text and "not reported" not in text


def test_a_period_mismatch_is_stated_as_such() -> None:
    mixed = calculation(DOW, "net_profit_margin_fy", value=None, status=CalcStatus.not_computable, reasons=[ErrorCode.CALC_PERIOD_MISMATCH])
    assert "different periods" in _unavailable_text(mixed)


def test_a_missing_input_is_still_reported_as_not_reported() -> None:
    missing = calculation(DOW, "gross_margin_fy", value=None, status=CalcStatus.not_computable, reasons=[ErrorCode.CALC_MISSING_INPUT])
    assert "is not reported for this period" in _unavailable_text(missing)
