"""UI-03: the metrics CSV export cannot carry spreadsheet formulas (gap register §11.1, CSV download hardening)."""

from __future__ import annotations

import csv
import io

import pytest

from app.components.finance_ui import csv_cell, results_csv
from cii.contracts.calc import CalculationRequest
from cii.contracts.facts import PeriodSpec
from cii.contracts.ids import issuer_id_for

MERIDIAN = issuer_id_for("0099000101")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('=HYPERLINK("http://x","y")', '\'=HYPERLINK("http://x","y")'),
        ("+cmd|' /C calc'!A0", "'+cmd|' /C calc'!A0"),
        ("@SUM(A1:A9)", "'@SUM(A1:A9)"),
        ("-2+3", "'-2+3"),
        ("\t=1", "'\t=1"),
        ("-0.0512", "-0.0512"),  # a negative number stays a number
        ("Meridian Polymers Corp.", "Meridian Polymers Corp."),
        (None, None),
    ],
)
def test_csv_cell(raw, expected):
    assert csv_cell(raw) == expected


def test_results_csv_neutralizes_formula_like_names(bundle):
    result = bundle.finance.calculate(
        CalculationRequest(metric_id="gross_margin_fy", issuer_id=MERIDIAN, period=PeriodSpec(kind="latest_fy"))
    )
    metrics = {m.metric_id: m for m in bundle.metrics.list_metrics()}
    text = results_csv([result], {MERIDIAN: '=HYPERLINK("http://evil.example","Open")'}, metrics)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["issuer"] == '\'=HYPERLINK("http://evil.example","Open")'
    assert rows[0]["metric"] == metrics["gross_margin_fy"].name
    assert rows[0]["value"] == str(result.value)
