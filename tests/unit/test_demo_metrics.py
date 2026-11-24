"""The demo metric catalogue mirrors the approved spec, and the Decimal engine behaves per H §11."""

from __future__ import annotations

from decimal import Decimal, localcontext

import pytest
import yaml

from cii.app_services.demo.dataset import FactKey, load_dataset
from cii.app_services.demo.metrics import KEYWORD_MAP, METRICS, DemoCalculator, format_value, match_metrics
from cii.contracts.enums import CalcStatus, WarningCode
from cii.contracts.facts import PeriodSpec
from tests.conftest import ARCH, FIXED_NOW

SPEC = yaml.safe_load((ARCH / "specs" / "metric_catalogue.v1.0.yaml").read_text(encoding="utf-8"))


def test_metric_definitions_mirror_spec():
    spec = {m["id"]: m for m in SPEC["metrics"]}
    assert set(spec) == set(METRICS)
    for mid, m in METRICS.items():
        s = spec[mid]
        for field in ("name", "formula_version", "basis", "definition", "expression", "output"):
            assert m[field] == s[field], (mid, field)
        ours = [(i[0], i[1].removeprefix("metric:"), i[2], bool(len(i) > 3 and i[3])) for i in m["inputs"]]
        theirs = [
            (i["role"], i.get("group") or i.get("metric"), i["period"], bool(i.get("optional"))) for i in s["inputs"]
        ]
        assert ours == theirs, mid
        for field in ("constraints", "not_equivalent_to", "always_warn", "cross_checks", "warnings_on"):
            assert m.get(field) == s.get(field), (mid, field)
    assert SPEC["keyword_map"] == KEYWORD_MAP


@pytest.fixture(scope="module")
def calc():
    return DemoCalculator(load_dataset(), lambda: FIXED_NOW)


def _iss(ticker):
    return next(i for i in load_dataset().issuers if i.ticker == f"{ticker}-DEMO")


def test_gross_margin_is_exact_decimal_arithmetic(calc):
    iss = _iss("MRDP")
    r = calc.calculate("gross_margin_fy", iss, PeriodSpec(kind="latest_fy"))
    facts = load_dataset().facts[iss.issuer_id]
    rev = facts.values[FactKey("revenue", "FY", 2025)]
    cost = facts.values[FactKey("cost_of_revenue", "FY", 2025)]
    assert r.status == CalcStatus.OK
    with localcontext() as ctx:
        ctx.prec = 34  # conventions §5: Decimal, context precision 34
        assert r.value == (rev - cost) / rev
    assert isinstance(r.value, Decimal)
    assert r.trace.display_value == "21.4%"
    assert [i.role for i in r.trace.inputs] == ["revenue", "cost"]
    assert r.period_label == "FY2025" and r.citations and r.citations[0].form == "10-K"


def test_missing_concept_is_not_computable(calc):
    r = calc.calculate("gross_margin_fy", _iss("CBMI"), PeriodSpec(kind="latest_fy"))
    assert r.status == CalcStatus.NOT_COMPUTABLE and r.value is None
    assert r.warnings[0].code == WarningCode.FACTS_MISSING
    assert any(i.fact is None for i in r.trace.inputs)


def test_negative_equity_is_not_meaningful(calc):
    r = calc.calculate("debt_to_equity_v1", _iss("AAGX"), PeriodSpec(kind="latest_instant"))
    assert r.status == CalcStatus.NOT_MEANINGFUL and r.value is None
    assert r.warnings[0].code == WarningCode.NEGATIVE_DENOMINATOR


def test_cross_check_tag_switch_recast_partial_debt_and_ebitda_warnings(calc):
    lmsf = calc.calculate("gross_margin_fy", _iss("LMSF"), PeriodSpec(kind="latest_fy"))
    assert WarningCode.GROSS_PROFIT_MISMATCH in {w.code for w in lmsf.warnings}
    vroc = calc.calculate("revenue_growth_yoy_fy", _iss("VROC"), PeriodSpec(kind="latest_fy"))
    assert WarningCode.TAG_SWITCH in {w.code for w in vroc.warnings}
    bwpc = calc.calculate("revenue_growth_yoy_fy", _iss("BWPC"), PeriodSpec(kind="latest_fy"))
    assert {WarningCode.RECAST_VALUES, WarningCode.AMENDMENT_EVIDENCE} <= {w.code for w in bwpc.warnings}
    assert any(c.form == "10-K/A" and c.sec_primary_document_url is None for c in bwpc.citations)
    nigc = calc.calculate("total_debt_v1", _iss("NIGC"), PeriodSpec(kind="latest_instant"))
    assert WarningCode.DEBT_COMPONENTS_PARTIAL in {w.code for w in nigc.warnings}
    ebitda = calc.calculate("ebitda_oi_plus_da_v1", _iss("MRDP"), PeriodSpec(kind="latest_fy"))
    assert ebitda.status == CalcStatus.OK_WITH_WARNINGS
    assert ebitda.warnings[0].code == WarningCode.CALCULATED_NOT_ADJUSTED


def test_period_mismatch_and_metadata_only_issuer(calc):
    r = calc.calculate("gross_margin_fy", _iss("MRDP"), PeriodSpec(kind="latest_quarter"))
    assert r.status == CalcStatus.NOT_COMPUTABLE
    r2 = calc.calculate("current_ratio", _iss("SCFZ"), PeriodSpec(kind="latest_instant"))
    assert r2.status == CalcStatus.NOT_COMPUTABLE


def test_latest_fy_for_balance_sheet_metrics_uses_latest_balance_sheet(calc):
    r = calc.calculate("current_ratio", _iss("MRDP"), PeriodSpec(kind="latest_fy"))
    assert r.period_label == "As of 2026-09-30"


def test_calculations_are_deterministic(calc):
    a = calc.calculate("free_cash_flow_v1", _iss("HSCI"), PeriodSpec(kind="latest_fy"))
    b = calc.calculate("free_cash_flow_v1", _iss("HSCI"), PeriodSpec(kind="latest_fy"))
    assert a.calc_key == b.calc_key and a.value == b.value and a.calc_id == b.calc_id


def test_display_formatting_uses_true_minus_and_half_up():
    assert format_value(Decimal("-0.0425"), "percent", 1) == "−4.3%"
    assert format_value(Decimal("1.005"), "ratio", 2) == "1.01×"
    assert format_value(Decimal("-383700000"), "currency_millions", 1) == "−$383.7 million"
    assert format_value(None, "percent", 1) is None


def test_keyword_matching():
    assert match_metrics("Calculate gross margin and operating margin") == ["operating_margin_fy", "gross_margin_fy"]
    assert match_metrics("what is the ROA?") == ["return_on_assets_avg_fy"]
    assert match_metrics("describe the products") == []
