"""Tool dispatch, timeouts and planner-arg conversion (F §5, §6 rule 3; I §4.4)."""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from cii.agents.tools import (
    calculate_metric,
    compare_metrics,
    filing_registry_lookup,
    hybrid_retrieve,
)
from cii.agents.tools.base import Dispatcher, InlineCallRunner, ThreadedCallRunner, ToolTimeout
from cii.agents.tools.context import ToolScope
from cii.contracts.agent import QueryFilters
from cii.contracts.enums import ErrorCode, FormFamily, Intent, ToolName
from cii.contracts.errors import CIIError
from cii.platform.clock import FixedClock
from tests.fakes.agents import DOW, FACTSCO, LYB, T0
from tests.fakes.ingestion import make_filing


def scope(intent: Intent = Intent.company_fact, **filters: Any) -> ToolScope:
    return ToolScope(
        by_cik={DOW.cik: DOW, LYB.cik: LYB, FACTSCO.cik: FACTSCO},
        readiness={DOW.issuer_id: "indexed", LYB.issuer_id: "indexed", FACTSCO.issuer_id: "facts_only"},
        filters=QueryFilters(**filters),
        intent=intent,
    )


def dispatcher(clock: FixedClock | None = None) -> Dispatcher:
    return Dispatcher(runner=InlineCallRunner(), clock=clock or FixedClock(T0))


def test_ok_result_is_wrapped() -> None:
    response = dispatcher().dispatch(ToolName.calculate_metric, "s1", 5.0, lambda: "data")
    assert (response.status, response.data, response.error) == ("ok", "data", None)


def test_cii_error_becomes_an_error_response_and_never_raises() -> None:
    def fail() -> None:
        raise CIIError(ErrorCode.QDRANT_UNAVAILABLE, retryable=True, user_message="Index down.", details={"n": 1})

    response = dispatcher().dispatch(ToolName.hybrid_retrieve, "s1", 10.0, fail)
    assert response.status == "error" and response.data is None
    assert response.error is not None and response.error.code is ErrorCode.QDRANT_UNAVAILABLE
    assert response.error.retryable and response.error.details == {"n": 1}


def test_unexpected_exceptions_become_tool_failed_without_their_text() -> None:
    def boom() -> None:
        raise RuntimeError("secret internals")

    response = dispatcher().dispatch(ToolName.catalogue_lookup, "s2", 3.0, boom)
    assert response.error is not None and response.error.code is ErrorCode.TOOL_FAILED
    assert "secret internals" not in response.model_dump_json()


def test_a_call_slower_than_its_timeout_on_the_clock_is_a_timeout() -> None:
    clock = FixedClock(T0)

    def slow() -> str:
        clock.advance(timedelta(seconds=11))
        return "late"

    response = dispatcher(clock).dispatch(ToolName.hybrid_retrieve, "s1", 10.0, slow)
    assert response.error is not None and response.error.code is ErrorCode.TOOL_TIMEOUT
    assert response.error.retryable and response.duration_ms == 11000


def test_threaded_runner_returns_results_and_stops_waiting_at_the_timeout() -> None:
    runner = ThreadedCallRunner(max_workers=1)
    release = threading.Event()
    try:
        assert runner.run(lambda: 42, 1.0) == 42
        with pytest.raises(ToolTimeout):
            runner.run(lambda: release.wait(5.0), 0.01)
    finally:
        release.set()
        runner.shutdown()


def test_retrieval_args_apply_scope_filters_and_readiness() -> None:
    args = {"query_text": "risks", "issuer_ciks": [DOW.cik, FACTSCO.cik], "section_codes": ["10K.ITEM_1A"], "form_families": ["10-K"]}
    req = hybrid_retrieve.build(args, scope(fiscal_years=[2025], include_amendments=False))
    assert req.filters.issuer_ids == [DOW.issuer_id]
    assert req.filters.form_families == [FormFamily.form_10k]
    assert req.filters.fiscal_years == [2025] and req.filters.include_amendments is False
    assert (req.final_k, req.per_issuer_min) == (8, 0)


def test_industry_retrieval_uses_per_issuer_minimum_and_final_k_formula() -> None:
    req = hybrid_retrieve.build({"query_text": "themes", "issuer_ciks": [DOW.cik, LYB.cik]}, scope(Intent.industry_research))
    assert (req.final_k, req.per_issuer_min) == (8, 1)


def test_broadening_drops_narrowing_filters_and_doubles_k() -> None:
    req = hybrid_retrieve.build({"query_text": "q", "issuer_ciks": [DOW.cik], "section_codes": ["10K.ITEM_3"]}, scope(fiscal_years=[2024]))
    broad = hybrid_retrieve.broaden(req)
    assert broad.filters.section_codes is None and broad.filters.fiscal_years is None
    assert (broad.final_k, broad.dense_k, broad.lexical_k) == (16, 80, 80)
    assert broad.filters.issuer_ids == req.filters.issuer_ids


def test_filings_chosen_by_an_earlier_step_override_a_planner_fiscal_year() -> None:
    # Live run 2026-11-28: "latest annual report" -> filing_registry_lookup found the FY2025 10-K,
    # then the planner filtered retrieval to fiscal 2024 and nothing matched both.
    filed = make_filing(f"{DOW.cik}-26-000018", linked=[DOW.cik])
    link = filed.linked_issuers[0].model_copy(update={"issuer_id": DOW.issuer_id})
    latest = filed.model_copy(update={"linked_issuers": [link]})
    chained = ToolScope(
        by_cik={DOW.cik: DOW}, readiness={DOW.issuer_id: "indexed"}, filters=QueryFilters(),
        intent=Intent.company_fact, dependency_filings={"s1": [latest]},
    )
    args = {"query_text": "lithium prices", "issuer_ciks": [DOW.cik], "fiscal_years": [2024]}
    req = hybrid_retrieve.build(args, chained, depends_on=["s1"])
    assert req.filters.accessions == [latest.accession_number] and req.filters.fiscal_years is None
    # without a chosen filing the planner's year still narrows; the visitor's own filter always applies
    assert hybrid_retrieve.build(args, chained).filters.fiscal_years == [2024]
    visitor = ToolScope(
        by_cik={DOW.cik: DOW}, readiness={DOW.issuer_id: "indexed"}, filters=QueryFilters(fiscal_years=[2025]),
        intent=Intent.company_fact, dependency_filings={"s1": [latest]},
    )
    assert hybrid_retrieve.build(args, visitor, depends_on=["s1"]).filters.fiscal_years == [2025]


def test_broadening_keeps_the_visitors_own_filters() -> None:
    visitor = QueryFilters(fiscal_years=[2001])
    req = hybrid_retrieve.build({"query_text": "q", "issuer_ciks": [DOW.cik], "section_codes": ["10K.ITEM_3"]}, scope(fiscal_years=[2001]))
    assert hybrid_retrieve.broaden(req, visitor).filters.fiscal_years == [2001]
    assert hybrid_retrieve.broaden(req, visitor).filters.section_codes is None


def test_out_of_scope_cik_and_not_indexed_issuers_are_input_errors() -> None:
    with pytest.raises(CIIError) as excinfo:
        hybrid_retrieve.build({"query_text": "q", "issuer_ciks": ["0000000999"]}, scope())
    assert excinfo.value.code is ErrorCode.INPUT_INVALID_ISSUER
    with pytest.raises(CIIError) as excinfo:
        hybrid_retrieve.build({"query_text": "q", "issuer_ciks": [FACTSCO.cik]}, scope())
    assert excinfo.value.details["reason"] == "not_indexed"


def test_metric_and_filing_args_are_converted_to_tool_requests() -> None:
    calc = calculate_metric.build({"metric_id": "gross_margin_fy", "issuer_cik": DOW.cik, "period": {"kind": "latest_fy"}}, scope())
    assert calc.issuer_id == DOW.issuer_id and calc.period.kind == "latest_fy"
    comparison = compare_metrics.build({"metric_ids": ["gross_margin_fy"], "issuer_ciks": [DOW.cik, LYB.cik], "period": {"kind": "latest_fy"}}, scope())
    assert comparison.issuer_ids == [DOW.issuer_id, LYB.issuer_id]
    filings = filing_registry_lookup.build({"issuer_ciks": [DOW.cik], "form_families": [], "latest_n": 1}, scope())
    assert filings.form_families == [FormFamily.form_10k, FormFamily.form_10q] and filings.only_indexed
    with pytest.raises(ValidationError):
        compare_metrics.build({"metric_ids": ["x"], "issuer_ciks": [DOW.cik], "period": {"kind": "latest_fy"}}, scope())
