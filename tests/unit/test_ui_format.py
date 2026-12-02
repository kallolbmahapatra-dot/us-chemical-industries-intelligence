from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.components.format import (
    EM_DASH,
    age_label,
    fmt_bytes,
    fmt_date,
    fmt_et,
    fmt_metric,
    fmt_usd,
    relative,
    to_decimal,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("6420000000", "$6.4B"), ("6420500000", "$6.4B"), ("485377616", "$485.4M"), ("12500", "$12.5K"), ("999", "$999"),
        ("-1250000", "−$1.3M"), ("0", "$0"), (None, EM_DASH), ("not-a-number", EM_DASH),
    ],
)
def test_fmt_usd(value, expected):
    assert fmt_usd(value) == expected


def test_fmt_usd_other_currencies_are_labelled_not_converted():
    assert fmt_usd("5000000", currency="EUR") == "€5.0M"
    assert fmt_usd("5000000", currency="CHF") == "5.0M CHF"


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        ("24.31", "percent", "24.3%"), ("-2.98", "percent", "−3.0%"), ("1.84", "ratio", "1.84"), ("9.5", "multiple", "9.50×"),
        ("45", "days", "45 d"), ("1200", "shares", "1,200"), (None, "percent", EM_DASH), ("1", None, EM_DASH),
    ],
)
def test_fmt_metric(value, unit, expected):
    assert fmt_metric(value, unit) == expected


def test_formatting_never_returns_zero_for_missing():
    assert fmt_usd(None) == EM_DASH and fmt_metric(None, "usd") == EM_DASH and to_decimal(None) is None


def test_dates_and_relative_time():
    assert fmt_date(date(2026, 11, 25)) == "2026-11-25" and fmt_date(None) == EM_DASH
    assert fmt_et(datetime(2026, 11, 25, 12, 0, tzinfo=UTC)) == "2026-11-25 07:00 ET"
    now = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    assert relative(datetime(2026, 11, 25, 11, 30, tzinfo=UTC), now) == "30 min ago"
    assert relative(datetime(2026, 11, 23, 12, 0, tzinfo=UTC), now) == "2 d ago" and relative(None, now) == "never"
    assert age_label(3) == "just now" and age_label(90) == "1 min old" and age_label(7300) == "2 h old"


def test_fmt_bytes():
    assert fmt_bytes(512) == "512 B" and fmt_bytes(2048) == "2.0 KB" and fmt_bytes(5 * 1024 * 1024) == "5.0 MB"


def test_fmt_exact_shows_a_reported_value_as_filed():
    """The calculation inputs table showed SEC values rounded ("$8.8B" for 8,752,000,000, 2026-12-02)."""
    from app.components.format import fmt_exact

    assert fmt_exact("8752000000") == "8,752,000,000"
    assert fmt_exact("-2511000000") == "-2,511,000,000"
    assert fmt_exact("4.14") == "4.14"
    assert fmt_exact(None) == EM_DASH
