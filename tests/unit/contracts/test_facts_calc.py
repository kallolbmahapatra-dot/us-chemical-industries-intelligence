"""Financial facts, calculations and the metric definition contract (F §4.5; H §10-§11)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from cii.contracts.calc import (
    CalcInput,
    CalcStep,
    CalculationRequest,
    CalculationResult,
    CalculationTrace,
    ComparisonRequest,
    ComparisonResult,
    ExpressionNode,
    MetricCatalogueSpec,
    MetricDefinition,
    MetricInput,
    RoundingRule,
)
from cii.contracts.enums import (
    CalcStatus,
    FactSelectionPolicy,
    PeriodBasis,
    PeriodType,
    WarningCode,
)
from cii.contracts.facts import (
    ConceptGroup,
    ConceptGroups,
    ConceptProjection,
    FactLoadSummary,
    FactQuery,
    FactSelection,
    FactSelectionRequest,
    FiscalPeriodRef,
    PeriodSpec,
    ResolvedPeriod,
)
from cii.contracts.ids import canonical_json, issuer_id_for, sha256_hex
from tests.helpers import ARCHITECTURE
from tests.unit.contracts.builders import (
    ACCESSION,
    CIK_A,
    CIK_B,
    DOC_URL,
    SHA,
    U1,
    calc_kwargs,
    calculation,
    fact,
    trace_kwargs,
)

SPECS = ARCHITECTURE / "specs"

# --- facts -------------------------------------------------------------------------------------


def test_a_duration_fact_and_an_instant_fact() -> None:
    duration = fact()
    assert duration.period_type is PeriodType.duration
    assert duration.duration_days == 365
    assert isinstance(duration.value_numeric, Decimal)
    instant = fact(period_type="instant", period_start=None, duration_days=None, tag="Assets")
    assert instant.period_start is None
    # 2024 is a leap year: inclusive day count (conventions §4).
    leap = fact(period_start=date(2024, 1, 1), period_end=date(2024, 12, 31), duration_days=366)
    assert leap.duration_days == 366


@pytest.mark.parametrize(
    "overrides",
    [
        {"period_type": "instant"},  # an instant with a period_start
        {"period_type": "instant", "period_start": None},  # ... or with duration_days
        {"period_start": None},  # a duration without a start
        {"period_start": None, "duration_days": None},
        {"period_start": date(2026, 1, 1)},  # start after end
        {"duration_days": 364},  # not period_end - period_start + 1
        {"duration_days": None},
        {"cik": "29915"},
        {"dims_hash": "x"},
        {"status": "deleted"},
    ],
)
def test_fact_period_shape_mirrors_the_ddl(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        fact(**overrides)


def test_fact_values_survive_json_without_becoming_floats() -> None:
    original = fact(value_numeric=Decimal("12345678901234567890.123456789"))
    dumped = original.model_dump_json()
    assert '"12345678901234567890.123456789"' in dumped  # a string, not a JSON number
    assert type(original).model_validate_json(dumped) == original


def test_period_models() -> None:
    assert PeriodSpec(kind="latest_fy").fiscal_year is None
    spec = PeriodSpec(kind="fiscal_quarter", fiscal_year=2026, fiscal_quarter=2)
    assert (spec.fiscal_year, spec.fiscal_quarter) == (2026, 2)
    for bad in ({"kind": "ttm"}, {"kind": "fiscal_quarter", "fiscal_quarter": 4}):
        with pytest.raises(ValidationError):
            PeriodSpec(**bad)
    resolved = ResolvedPeriod(
        basis="FY",
        period_label="FY2025",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        basis_accession=ACCESSION,
    )
    assert resolved.basis is PeriodBasis.FY
    request = FactSelectionRequest(
        issuer_id=issuer_id_for(CIK_A),
        concept_group="revenue",
        period=resolved,
        policy="latest_annual_report_basis",
        basis_accession=ACCESSION,
    )
    assert request.policy is FactSelectionPolicy.latest_annual_report_basis
    assert FiscalPeriodRef(basis="Q", period_end=date(2025, 9, 30)).accession_number is None


def test_fact_selection_query_and_summary() -> None:
    selected = fact()
    selection = FactSelection(
        selected=selected, candidates=[selected], reason="basis_filing", warnings=[]
    )
    assert selection.selected is not None
    missing = FactSelection(selected=None, candidates=[], reason="missing", warnings=[])
    assert missing.selected is None
    with pytest.raises(ValidationError):
        FactSelection(selected=None, candidates=[], reason="guess", warnings=[])
    query = FactQuery(issuer_id=issuer_id_for(CIK_A))
    assert query.status == "active" and query.tags == []
    assert FactQuery(issuer_id=issuer_id_for(CIK_A), status=None).status is None
    summary = FactLoadSummary(
        issuer_id=issuer_id_for(CIK_A),
        source_artifact_id=U1,
        extraction_version="companyfacts@1.0.0",
        inserted=10,
        refreshed=90,
        conflicted=0,
    )
    assert summary.inserted == 10
    projection = ConceptProjection(version="1.0.0", tags={"us-gaap": ["Revenues"], "dei": []})
    assert projection.tags["us-gaap"] == ["Revenues"]


# --- concept groups and metric catalogue: the sealed specs validate ----------------------------


def test_the_sealed_concept_group_spec_validates() -> None:
    raw = yaml.safe_load((SPECS / "concept_groups.v1.0.yaml").read_text(encoding="utf-8"))
    groups = ConceptGroups.model_validate(raw)
    assert groups.version == "1.0.0" and groups.default_taxonomy == "us-gaap"
    assert groups.dimensionless_only is True
    assert len(groups.groups) == 21
    revenue = groups.groups["revenue"]
    assert revenue.period_type is PeriodType.duration and revenue.unit == "USD"
    assert revenue.precedence[0] == "Revenues" and revenue.variants == []
    assert groups.groups["net_income"].variants == ["ProfitLoss"]
    assert groups.groups["total_assets"].period_type is PeriodType.instant
    assert [(c.taxonomy, c.tag) for c in groups.cover_facts] == [
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("dei", "EntityPublicFloat"),
    ]
    with pytest.raises(ValidationError):
        ConceptGroup(period_type="duration", unit="USD", precedence=[])


def _catalogue() -> MetricCatalogueSpec:
    raw = yaml.safe_load((SPECS / "metric_catalogue.v1.0.yaml").read_text(encoding="utf-8"))
    return MetricCatalogueSpec.model_validate(raw)


def test_the_sealed_metric_catalogue_validates_entry_for_entry() -> None:
    catalogue = _catalogue()
    assert catalogue.version == "1.0.0" and catalogue.engine_contract == "cii.finance.engine/1"
    assert catalogue.defaults.fy_policy is FactSelectionPolicy.latest_annual_report_basis
    assert catalogue.defaults.instant_policy is FactSelectionPolicy.latest_quarterly_report_basis
    assert catalogue.defaults.missing_data is CalcStatus.not_computable
    assert len(catalogue.metrics) == 17
    assert set(catalogue.keyword_map) <= {metric.id for metric in catalogue.metrics}

    by_id = {metric.id: metric for metric in catalogue.metrics}
    margin = by_id["operating_margin_fy"]  # the entry quoted verbatim in H §11.1
    assert margin.formula_version == "1" and margin.basis is PeriodBasis.FY
    assert [(i.role, i.group, i.period) for i in margin.inputs] == [
        ("op_income", "operating_income", "fy(t)"),
        ("revenue", "revenue", "fy(t)"),
    ]
    assert margin.expression == ExpressionNode(op="div", args=["op_income", "revenue"])
    assert margin.companion is not None and margin.companion.change_unit == "percentage_points"
    assert (margin.output.unit, margin.output.display, margin.output.decimals) == (
        "ratio",
        "percent",
        1,
    )
    assert margin.constraints == ["denominator_positive"]
    assert margin.eval_cases == ["CII-US-023", "CII-US-036"]
    assert margin.default_policy is None and margin.missing_data is None  # catalogue defaults

    growth = by_id["revenue_growth_yoy_fy"].expression  # nested tree with a constant
    assert growth.op == "sub"
    assert growth.args[0] == ExpressionNode(op="div", args=["rev_t", "rev_prev"])
    assert growth.args[1] == ExpressionNode(op="const", value=Decimal(1))

    debt = by_id["total_debt_v1"]
    assert debt.expression == ExpressionNode(op="rule", name="debt_v1_rule")
    assert all(item.optional for item in debt.inputs)
    assert debt.warnings_on == [WarningCode.DEBT_COMPONENTS_PARTIAL]
    assert by_id["debt_to_equity_v1"].inputs[0].metric == "total_debt_v1"
    assert by_id["debt_to_equity_v1"].inputs[0].group is None
    assert by_id["ebitda_oi_plus_da_v1"].always_warn == [WarningCode.CALCULATED_NOT_ADJUSTED]
    check = by_id["gross_margin_fy"].cross_checks[0]
    assert (check.group, check.tolerance_ratio, check.warning) == (
        "gross_profit",
        Decimal("0.005"),
        WarningCode.GROSS_PROFIT_MISMATCH,
    )
    assert by_id["free_cash_flow_v1"].sign_convention is not None
    assert by_id["return_on_assets_avg_fy"].expression.args[1] == ExpressionNode(
        op="avg", args=["assets_t", "assets_prev"]
    )


def test_a_metric_definition_has_a_stable_canonical_form() -> None:
    # H §11.1: definition_hash is a SHA-256 over canonical JSON; decimals stay strings.
    margin = next(m for m in _catalogue().metrics if m.id == "revenue_growth_yoy_fy")
    text = canonical_json(margin.expression)
    assert '"value":"1"' in text
    assert sha256_hex(text) == sha256_hex(canonical_json(margin.expression.model_dump()))


def _metric(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "id": "operating_margin_fy",
        "name": "Operating margin",
        "formula_version": "1",
        "basis": "FY",
        "definition": "OperatingIncomeLoss / Revenue",
        "inputs": [
            {"role": "op_income", "group": "operating_income", "period": "fy(t)"},
            {"role": "revenue", "group": "revenue", "period": "fy(t)"},
        ],
        "expression": {"op": "div", "args": ["op_income", "revenue"]},
        "output": {"unit": "ratio", "display": "percent", "decimals": 1},
    }
    values.update(overrides)
    return values


def test_metric_definition_validation() -> None:
    metric = MetricDefinition(**_metric())
    assert metric.cross_checks == [] and metric.not_equivalent_to == []
    for overrides in (
        {"inputs": []},
        {"basis": "TTM"},  # reserved, not implemented
        {"output": {"unit": "ratio", "display": "basis_points", "decimals": 1}},
        {"unknown_key": 1},  # a typo in the YAML must not be ignored
        {"default_policy": "newest"},
        {  # duplicate role
            "inputs": [
                {"role": "x", "group": "revenue", "period": "fy(t)"},
                {"role": "x", "group": "capex", "period": "fy(t)"},
            ]
        },
    ):
        with pytest.raises(ValidationError):
            MetricDefinition(**_metric(**overrides))
    spec = {
        "version": "1.0.0",
        "status": "proposed",
        "engine_contract": "cii.finance.engine/1",
        "defaults": {
            "fy_policy": "latest_annual_report_basis",
            "q_policy": "latest_quarterly_report_basis",
            "instant_policy": "latest_quarterly_report_basis",
            "missing_data": "not_computable",
        },
        "metrics": [_metric(), _metric()],
    }
    with pytest.raises(ValidationError, match="metric ids must be unique"):
        MetricCatalogueSpec.model_validate(spec)


def test_metric_input_references_exactly_one_of_group_and_metric() -> None:
    assert MetricInput(role="debt", metric="total_debt_v1", period="inst(latest)").group is None
    assert MetricInput(role="rev", group="revenue", period="fy(t)").optional is False
    for bad in (
        {"role": "x", "period": "fy(t)"},
        {"role": "x", "group": "revenue", "metric": "total_debt_v1", "period": "fy(t)"},
    ):
        with pytest.raises(ValidationError, match="exactly one of group and metric"):
            MetricInput(**bad)


@pytest.mark.parametrize(
    "node",
    [
        {"op": "const"},  # a constant without a value
        {"op": "const", "value": "1", "args": ["x"]},
        {"op": "add", "args": ["a", "b"], "value": "1"},
        {"op": "rule"},  # a rule without a name
        {"op": "rule", "name": "r", "args": ["a"]},
        {"op": "div", "args": ["a", "b"], "name": "r"},
        {"op": "div"},  # an operator without operands
        {"op": "pow", "args": ["a", "b"]},
        {"op": "add", "args": ["a", {"op": "const"}]},  # invalid nested node
    ],
)
def test_expression_node_shape(node: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ExpressionNode.model_validate(node)


def test_expression_trees_are_recursive_and_round_trip() -> None:
    tree = ExpressionNode.model_validate(
        {"op": "div", "args": ["ni", {"op": "avg", "args": ["a", {"op": "neg", "args": ["b"]}]}]}
    )
    inner = tree.args[1]
    assert isinstance(inner, ExpressionNode) and isinstance(inner.args[1], ExpressionNode)
    assert ExpressionNode.model_validate_json(tree.model_dump_json()) == tree


# --- calculations ------------------------------------------------------------------------------


def _calc_input(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "role": "revenue",
        "concept_group": "revenue",
        "fact": fact(),
        "candidates_considered": 2,
        "selection_reason": "basis_filing",
        "sec_filing_url": DOC_URL,
    }
    values.update(overrides)
    return values


def test_calc_input_is_bound_to_exactly_one_source() -> None:
    assert CalcInput(**_calc_input()).input_metric_id is None
    metric_input = CalcInput(
        **_calc_input(
            concept_group=None, fact=None, input_metric_id="total_debt_v1", input_calc_key=SHA
        )
    )
    assert metric_input.concept_group is None
    assert CalcInput(**_calc_input(fact=None)).fact is None  # a missing fact is representable
    for overrides in ({"concept_group": None}, {"input_metric_id": "total_debt_v1"}):
        with pytest.raises(ValidationError, match="exactly one of concept_group"):
            CalcInput(**_calc_input(**overrides))


@pytest.mark.parametrize("status", ["ok", "ok_with_warnings"])
def test_a_computed_result_has_a_value(status: str) -> None:
    assert calculation(status=status).value == Decimal("0.0731")
    with pytest.raises(ValidationError, match="value is set exactly when"):
        calculation(status=status, value=None)


@pytest.mark.parametrize("status", ["not_computable", "not_meaningful", "conflict"])
def test_a_result_that_was_not_computed_has_no_value(status: str) -> None:
    reasons = ["CALC_MISSING_INPUT"]
    without_value = calculation(
        status=status, value=None, reasons=reasons, trace=trace_kwargs(reasons=reasons)
    )
    assert without_value.value is None
    with pytest.raises(ValidationError, match="value is set exactly when"):
        calculation(status=status, reasons=reasons, trace=trace_kwargs(reasons=reasons))


@pytest.mark.parametrize("status", ["not_computable", "not_meaningful", "conflict"])
def test_a_result_without_a_value_must_state_its_reason(status: str) -> None:
    with pytest.raises(ValidationError, match="at least one reason"):
        calculation(status=status, value=None)


def test_reasons_are_calculation_codes_mirrored_from_the_trace() -> None:
    ok = calculation()
    assert ok.reasons == [] and ok.trace.reasons == []
    with pytest.raises(ValidationError, match="status ok has no reasons"):
        calculation(reasons=["CALC_MISSING_INPUT"], trace=trace_kwargs(reasons=["CALC_MISSING_INPUT"]))
    with pytest.raises(ValidationError, match="equal the reasons recorded in the trace"):
        calculation(status="not_computable", value=None, reasons=["CALC_MISSING_INPUT"])
    with pytest.raises(ValidationError, match="CALC_\\* or FACTS_\\*"):
        trace_kwargs_model = CalculationTrace(**trace_kwargs(reasons=["LLM_TIMEOUT"]))
        assert trace_kwargs_model is None
    with pytest.raises(ValidationError, match="must not repeat"):
        CalculationTrace(**trace_kwargs(reasons=["FACTS_CONFLICT", "FACTS_CONFLICT"]))
    with_warnings = calculation(
        status="ok_with_warnings", reasons=["CALC_PERIOD_MISMATCH"],
        trace=trace_kwargs(reasons=["CALC_PERIOD_MISMATCH"]),
    )
    assert with_warnings.reasons[0].value == "CALC_PERIOD_MISMATCH"


def test_calculation_trace_and_result_use_decimals_and_aware_timestamps() -> None:
    trace = CalculationTrace(
        **trace_kwargs(
            inputs=[_calc_input()],
            steps=[CalcStep(op="div", operands=["op_income", "revenue"], result=Decimal("0.0731"))],
        )
    )
    assert trace.rounding == RoundingRule(display="percent", decimals=1, mode="ROUND_HALF_UP")
    assert isinstance(trace.raw_value, Decimal)
    result = CalculationResult(**calc_kwargs(trace=trace))
    assert CalculationResult.model_validate_json(result.model_dump_json()) == result
    with pytest.raises(ValidationError):
        CalculationTrace(**trace_kwargs(computed_at=datetime(2026, 11, 25)))  # naive
    with pytest.raises(ValidationError):
        RoundingRule(display="percent", decimals=1, mode="ROUND_HALF_EVEN")
    with pytest.raises(ValidationError):
        CalcStep(op="sqrt", operands=["x"], result=None)


def test_calculation_and_comparison_requests() -> None:
    request = CalculationRequest(
        metric_id="current_ratio", issuer_id=issuer_id_for(CIK_A), period={"kind": "latest_instant"}
    )
    assert request.selection_policy is None and request.params == {}
    assert (
        request.params is not CalculationRequest(**request.model_dump()).params
    )  # no shared default

    issuers = [issuer_id_for(CIK_A), issuer_id_for(CIK_B)]
    comparison = ComparisonRequest(
        metric_ids=["current_ratio"], issuer_ids=issuers, period={"kind": "latest_fy"}
    )
    assert comparison.alignment == "same_fiscal_year_label"
    for overrides in (
        {"metric_ids": []},
        {"metric_ids": ["m"] * 7},
        {"issuer_ids": issuers[:1]},  # a comparison needs at least two issuers
        {"issuer_ids": issuers * 3},  # and at most five (D-35)
        {"alignment": "calendar_year"},
    ):
        with pytest.raises(ValidationError):
            ComparisonRequest(**{**comparison.model_dump(), **overrides})
    empty = ComparisonResult(cells=[], alignment_notes=[], non_comparability=[])
    assert empty.cells == []
