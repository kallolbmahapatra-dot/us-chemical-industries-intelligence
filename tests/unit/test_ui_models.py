"""Wire-model invariants: what the UI refuses to accept from, or send to, the backend."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from api_contract.models import (
    Abstention,
    AnswerBlock,
    CalculationResult,
    ErrorBody,
    FactSource,
    Measure,
    MetricCell,
    PeriodRef,
    QueryState,
    ResearchAnswer,
    ResearchContext,
    ResearchFilters,
    ResearchRequest,
    ResponseMeta,
    SeriesPoint,
)
from api_contract.models.common import available, unavailable

PERIOD = PeriodRef(end=date(2025, 12, 31), label="FY2025")
SRC = FactSource(cik="0099000101", accession="0099000101-26-000001", form="10-K", filing_date=date(2026, 2, 1), concept="us-gaap:Revenues")


def test_identifiers_are_pattern_checked():
    for bad in ("123", "00990001010", "abcdefghij"):
        with pytest.raises(ValidationError):
            ResearchRequest(question="q", selected_ciks=[bad])
    with pytest.raises(ValidationError):
        FactSource(cik="0099000101", accession="123", form="10-K", filing_date=date(2026, 1, 1), concept="c")


def test_requests_forbid_unknown_fields_but_responses_tolerate_them():
    with pytest.raises(ValidationError):
        ResearchRequest(question="q", surprise=1)  # type: ignore[call-arg]
    meta = ResponseMeta.model_validate(
        {"api_version": "1.0.0", "request_id": "req-12345678", "provenance": "live", "generated_at": "2026-11-25T00:00:00Z", "future_field": True}
    )
    assert meta.provenance.value == "live"


def test_models_are_immutable():
    with pytest.raises(ValidationError):
        PERIOD.label = "x"  # type: ignore[misc]


def test_question_bounds_and_duplicate_selection():
    with pytest.raises(ValidationError):
        ResearchRequest(question="x" * 2001)
    with pytest.raises(ValidationError):
        ResearchRequest(question="q", selected_ciks=["0099000101", "0099000101"])
    assert ResearchRequest(question="  hi  ").question == "hi"


def test_research_filter_dates_must_be_ordered():
    with pytest.raises(ValidationError):
        ResearchFilters(filed_from=date(2026, 2, 1), filed_to=date(2026, 1, 1))


def test_decimal_values_are_strings_never_floats():
    with pytest.raises(ValidationError):
        MetricCell(cik="0099000101", metric_id="revenue", status="ok", value=12.5, unit="usd", period=PERIOD, sources=[SRC])  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        MetricCell(cik="0099000101", metric_id="revenue", status="ok", value="1e9", unit="usd", period=PERIOD, sources=[SRC])


def test_computed_cell_must_cite_a_source_and_empty_cell_must_not_carry_a_value():
    with pytest.raises(ValidationError, match="cite"):
        MetricCell(cik="0099000101", metric_id="revenue", status="ok", value="1", unit="usd", period=PERIOD)
    with pytest.raises(ValidationError, match="must not carry"):
        MetricCell(cik="0099000101", metric_id="revenue", status="not_computable", value="1")
    MetricCell(cik="0099000101", metric_id="revenue", status="not_computable", reason="missing")


def test_series_point_follows_the_same_rule():
    with pytest.raises(ValidationError):
        SeriesPoint(period=PERIOD, status="ok", value="1", unit="usd")
    with pytest.raises(ValidationError):
        SeriesPoint(period=PERIOD, status="conflict", value="1")


def test_calculation_value_must_match_status():
    base = {"calculation_id": "calc-0001", "metric_id": "gross_margin_fy", "label": "G", "cik": "0099000101", "issuer_name": "D", "formula": "a/b"}
    with pytest.raises(ValidationError):
        CalculationResult(**base, status="ok")
    with pytest.raises(ValidationError):
        CalculationResult(**base, status="not_computable", value="1", unit="percent")
    CalculationResult(**base, status="ok", value="1", unit="percent")


def test_abstained_answers_need_an_abstention_and_failed_runs_an_error():
    ctx = ResearchContext(cap=12, effective=[])
    common = {"query_id": "qry-00000001", "context": ctx, "generated_at": datetime(2026, 1, 1, tzinfo=UTC), "trace_id": "trace-0000000001", "disclaimer": "d"}
    with pytest.raises(ValidationError):
        ResearchAnswer(**common, outcome="abstained")
    ResearchAnswer(**common, outcome="abstained", abstention=Abstention(reason="insufficient_evidence", message="m"))
    with pytest.raises(ValidationError):
        QueryState(query_id="qry-00000001", status="failed", updated_at=datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(ValidationError):
        QueryState(query_id="qry-00000001", status="completed", updated_at=datetime(2026, 1, 1, tzinfo=UTC))
    QueryState(query_id="qry-00000001", status="failed", updated_at=datetime(2026, 1, 1, tzinfo=UTC), error=ErrorBody(code="LLM_TIMEOUT", message="m"))


def test_error_codes_and_blocks_are_bounded():
    with pytest.raises(ValidationError):
        ErrorBody(code="lower_case", message="m")
    with pytest.raises(ValidationError):
        ErrorBody(code="X", message="m" * 301)
    with pytest.raises(ValidationError):
        AnswerBlock(kind="hunch", text="x")  # type: ignore[arg-type]


def test_measure_unavailable_is_distinct_from_zero():
    assert available(0).value == 0 and available(0).availability.value == "available"
    m = unavailable("not instrumented")
    assert m.value is None and m.availability.value == "unavailable" and m.reason
    assert Measure().value is None
