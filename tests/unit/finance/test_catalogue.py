"""The metric catalogue: loading, validation, default resolution, ``definition_hash`` (H §11.1)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
import yaml

from cii.config import ConfigurationError
from cii.contracts.enums import CalcStatus, ErrorCode, FactSelectionPolicy, PeriodBasis
from cii.contracts.errors import CalculationError
from cii.contracts.ids import canonical_json, sha256_hex
from cii.finance.api import MetricCatalogue
from cii.finance.catalogue import (
    NORMATIVE_CATALOGUE,
    SUPPLEMENTARY_CATALOGUE,
    YamlMetricCatalogue,
    definition_hash,
    load_concept_groups,
)
from tests.helpers import ARCHITECTURE

V1_METRICS = [
    "revenue_growth_yoy_fy",
    "gross_margin_fy",
    "operating_margin_fy",
    "current_ratio",
    "total_debt_v1",
    "debt_to_equity_v1",
    "operating_cash_flow_margin_fy",
    "ebitda_oi_plus_da_v1",
    "revenue_growth_yoy_quarter",
    "free_cash_flow_v1",
    "return_on_assets_avg_fy",
    "net_profit_margin_fy",
    "working_capital",
    "interest_coverage_oi_v1",
    "operating_income_growth_yoy_fy",
    "cash_conversion_fy",
    "capex_fy",
]
SUPPLEMENTARY = [
    "revenue_fy",
    "cost_of_revenue_fy",
    "gross_profit_fy",
    "operating_income_fy",
    "net_income_fy",
    "operating_cash_flow_fy",
    "total_assets",
    "total_liabilities",
]


# Shown instead of operating income / margin when an issuer reports no operating income line
# (supplementary_substitute_metrics.v1.yaml, pending owner approval like the reported additions).
SUBSTITUTES = ["pretax_income_fy", "pretax_margin_fy"]


def normative() -> dict[str, Any]:
    with NORMATIVE_CATALOGUE.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def with_metric(change: dict[str, Any], metric_id: str = "operating_margin_fy") -> dict[str, Any]:
    document = normative()
    for metric in document["metrics"]:
        if metric["id"] == metric_id:
            metric.update(change)
    return document


def test_the_runtime_copy_is_the_normative_catalogue_byte_for_byte() -> None:
    sealed = ARCHITECTURE / "specs" / "metric_catalogue.v1.0.yaml"
    assert NORMATIVE_CATALOGUE.read_bytes() == sealed.read_bytes()


def test_the_normative_catalogue_loads_all_seventeen_v1_metrics_in_order() -> None:
    catalogue = YamlMetricCatalogue(concept_groups=load_concept_groups())
    assert isinstance(catalogue, MetricCatalogue)
    assert [m.id for m in catalogue.list()] == V1_METRICS


def test_the_default_catalogue_adds_the_supplementary_reported_metrics() -> None:
    catalogue = YamlMetricCatalogue.default()
    assert [m.id for m in catalogue.list()] == V1_METRICS + SUPPLEMENTARY + SUBSTITUTES
    for metric_id in SUPPLEMENTARY:
        metric = catalogue.get(metric_id)
        assert metric.expression.op == "identity" and len(metric.inputs) == 1
        assert catalogue.catalogue_version(metric_id) == "1.0.0"
    with SUPPLEMENTARY_CATALOGUE.open(encoding="utf-8") as handle:
        assert yaml.safe_load(handle)["status"] == "implementation_addition_pending_owner_approval"
    assert catalogue.keyword_map() == normative()["keyword_map"]  # planner fast path unchanged


def test_defaults_are_resolved_by_basis() -> None:
    catalogue = YamlMetricCatalogue()
    expected = {
        PeriodBasis.FY: FactSelectionPolicy.latest_annual_report_basis,
        PeriodBasis.Q: FactSelectionPolicy.latest_quarterly_report_basis,
        PeriodBasis.INSTANT: FactSelectionPolicy.latest_quarterly_report_basis,
    }
    for metric in catalogue.list():
        assert metric.default_policy is expected[metric.basis]
        assert metric.missing_data is CalcStatus.not_computable


def test_a_per_metric_override_wins_over_the_catalogue_default() -> None:
    document = with_metric({"default_policy": "latest_filed", "missing_data": "not_meaningful"})
    catalogue = YamlMetricCatalogue.from_documents([document])
    metric = catalogue.get("operating_margin_fy")
    assert metric.default_policy is FactSelectionPolicy.latest_filed
    assert metric.missing_data is CalcStatus.not_meaningful


def test_unknown_metric_raises_calc_unknown_metric() -> None:
    with pytest.raises(CalculationError) as excinfo:
        YamlMetricCatalogue().get("ebit_margin_fy")
    assert excinfo.value.code is ErrorCode.CALC_UNKNOWN_METRIC
    assert excinfo.value.retryable is False
    assert excinfo.value.details == {"metric_id": "ebit_margin_fy"}


def test_definition_hash_is_the_h_11_1_formula_over_the_hashed_fields() -> None:
    catalogue = YamlMetricCatalogue()
    metric = catalogue.get("operating_margin_fy")
    expected = sha256_hex(
        canonical_json(
            {
                "id": "operating_margin_fy",
                "formula_version": "1",
                "basis": "FY",
                "definition": metric.definition,
                "inputs": [item.model_dump() for item in metric.inputs],
                "expression": metric.expression.model_dump(),
                "companion": {"prior_period": "fy(t-1)", "change_unit": "percentage_points"},
                "output": {"unit": "ratio", "display": "percent", "decimals": 1},
                "constraints": ["denominator_positive"],
                "policy": "latest_annual_report_basis",
                "missing_data": "not_computable",
            }
        )
    )
    assert catalogue.definition_hash("operating_margin_fy") == expected == definition_hash(metric)


@pytest.mark.parametrize(
    "change",
    [
        {"name": "A different display name"},
        {"not_equivalent_to": ["something else entirely"]},
        {"eval_cases": ["CII-US-999"]},
    ],
)
def test_definition_hash_excludes_documentation_fields(change: dict[str, Any]) -> None:
    base = YamlMetricCatalogue().definition_hash("operating_margin_fy")
    changed = YamlMetricCatalogue.from_documents([with_metric(change)])
    assert changed.definition_hash("operating_margin_fy") == base


@pytest.mark.parametrize(
    "change",
    [
        {"formula_version": "2"},
        {"definition": "OperatingIncomeLoss / Revenue, restated"},
        {"constraints": []},
        {"output": {"unit": "ratio", "display": "percent", "decimals": 2}},
        {"companion": None},
        {"default_policy": "latest_filed"},
    ],
)
def test_definition_hash_changes_with_every_hashed_field(change: dict[str, Any]) -> None:
    base = YamlMetricCatalogue().definition_hash("operating_margin_fy")
    changed = YamlMetricCatalogue.from_documents([with_metric(change)])
    assert changed.definition_hash("operating_margin_fy") != base


def test_definition_hashes_are_distinct_per_metric() -> None:
    catalogue = YamlMetricCatalogue.default()
    hashes = [catalogue.definition_hash(m.id) for m in catalogue.list()]
    assert len(set(hashes)) == len(hashes)


def _broken(mutate: Any) -> dict[str, Any]:
    document = copy.deepcopy(normative())
    mutate(document)
    return document


def _metric(document: dict[str, Any], metric_id: str) -> dict[str, Any]:
    return next(m for m in document["metrics"] if m["id"] == metric_id)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.update(engine_contract="cii.finance.engine/2"), "engine contract"),
        # duplicate ids inside one document: rejected by the MetricCatalogueSpec contract
        (lambda d: d["metrics"].append(copy.deepcopy(d["metrics"][0])), "invalid"),
        (
            lambda d: _metric(d, "gross_margin_fy")["expression"]["args"].append("profit"),
            "unknown roles",
        ),
        (
            lambda d: _metric(d, "capex_fy")["inputs"].append(
                {"role": "extra", "group": "revenue", "period": "fy(t)"}
            ),
            "never used",
        ),
        (
            lambda d: _metric(d, "total_debt_v1")["expression"].update(name="debt_v2_rule"),
            "not implemented",
        ),
        (lambda d: _metric(d, "capex_fy")["inputs"][0].update(period="q(t)"), "not allowed"),
        (lambda d: _metric(d, "capex_fy")["inputs"][0].update(period="fy(t+1)"), "not allowed"),
        (lambda d: _metric(d, "capex_fy")["inputs"][0].update(group="cash"), "unknown"),
        (
            lambda d: _metric(d, "capex_fy")["inputs"][0].update(group="total_assets"),
            "does not fit",
        ),
        (
            lambda d: _metric(d, "debt_to_equity_v1")["inputs"][0].update(metric="debt_v9"),
            "unknown",
        ),
        (
            lambda d: _metric(d, "capex_fy").update(constraints=["positive_vibes"]),
            "unknown constraints",
        ),
        (
            lambda d: _metric(d, "gross_margin_fy")["cross_checks"][0].update(group="net_income"),
            "no cross-check",
        ),
        (lambda d: _metric(d, "capex_fy")["output"].update(display="percent"), "currency"),
        (
            lambda d: _metric(d, "capex_fy")["output"].update(unit="EUR", display="currency"),
            "no FX",
        ),
        (lambda d: d["keyword_map"].update(ebit=["ebit"]), "unknown metrics"),
        (lambda d: _metric(d, "capex_fy").update(inputs=[]), "invalid"),
    ],
)
def test_invalid_catalogues_are_rejected_at_load(mutate: Any, message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        YamlMetricCatalogue.from_documents([_broken(mutate)], concept_groups=load_concept_groups())


def test_metric_inputs_may_not_form_a_cycle() -> None:
    def cycle(document: dict[str, Any]) -> None:
        debt = _metric(document, "total_debt_v1")
        debt["inputs"] = [{"role": "x", "metric": "debt_to_equity_v1", "period": "inst(latest)"}]
        debt["expression"] = {"op": "identity", "args": ["x"]}

    with pytest.raises(ConfigurationError, match="cycle"):
        YamlMetricCatalogue.from_documents([_broken(cycle)])


def test_supplementary_metrics_may_not_redefine_normative_ids() -> None:
    clash = {
        "version": "9.9.9",
        "status": "test",
        "engine_contract": "cii.finance.engine/1",
        "defaults": normative()["defaults"],
        "metrics": [_metric(normative(), "capex_fy")],
    }
    with pytest.raises(ConfigurationError, match="defined twice"):
        YamlMetricCatalogue.from_documents([normative(), clash])


def test_unreadable_documents_are_configuration_errors(tmp_path: Any) -> None:
    missing = tmp_path / "absent.yaml"
    with pytest.raises(ConfigurationError, match="cannot read"):
        YamlMetricCatalogue([missing])
    scalar = tmp_path / "scalar.yaml"
    scalar.write_text("just text\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="not a mapping"):
        YamlMetricCatalogue([scalar])
