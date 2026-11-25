"""Acceptance: ``cii.catalogue.business_calendar`` reproduces the sealed reference model (AV-U-05).

Ported from ``architecture-design/v0.9.3/tests/test_rule_12b25.py`` (calendar vectors and the date
arithmetic of TV-NT-01 ... TV-NT-08, G §5.3.2) and from the ``test_vectors`` section of
``config/edgar_business_calendar.v1.0.yaml``. Only the calendar and due-date arithmetic is checked
here: the Rule 12b-25 late-notice classification is not implemented in this phase.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
import yaml

from cii.catalogue.availability import due_dates
from cii.catalogue.business_calendar import DEFAULT_CALENDAR_PATH, BusinessCalendar
from cii.catalogue.rules import load_availability_rules
from cii.config import ConfigurationError

CAL = BusinessCalendar.load()
RULES = load_availability_rules()
D = date.fromisoformat


def test_calendar_vectors_from_spec() -> None:
    spec = yaml.safe_load(DEFAULT_CALENDAR_PATH.read_text(encoding="utf-8"))
    tv = spec["test_vectors"]
    assert sorted(CAL.observed_holidays(2026)) == [D(x) for x in tv["observed_holidays_2026"]]
    observed = D(tv["saturday_new_year"]["observed"])
    assert observed in CAL.observed_holidays(2028)  # the 2028 rule, observed in 2027
    assert not CAL.is_business_day(observed)
    roll = tv["closure_roll_forward"]
    assert CAL.on_or_next_business_day(D(roll["due"])) == D(roll["adjusted"])
    multi = tv["multi_day_closure"]
    assert CAL.next_business_day(D(multi["after"])) == D(multi["next_business_day"])


def test_version_and_verified_range_come_from_the_spec() -> None:
    assert CAL.version == "1.0.0"
    assert (CAL.verified_from, CAL.verified_to) == (D("2024-01-01"), D("2026-11-23"))
    assert CAL.coverage(D("2025-06-30")) == "verified"
    assert CAL.coverage(D("2025-06-30"), D("2026-11-24")) == "rules_only"
    assert CAL.coverage(D("2023-12-31")) == "rules_only"


def test_weekends_holidays_and_edgar_closures_are_not_business_days() -> None:
    assert not CAL.is_business_day(D("2026-11-28"))  # Saturday
    assert not CAL.is_business_day(D("2026-11-29"))  # Sunday
    assert not CAL.is_business_day(D("2026-11-26"))  # Thanksgiving
    assert not CAL.is_business_day(D("2026-07-03"))  # Independence Day observed (Sat 07-04)
    assert not CAL.is_business_day(D("2025-01-09"))  # EDGAR closure
    assert CAL.is_business_day(D("2026-11-27"))  # Friday after Thanksgiving is a business day
    assert CAL.next_business_day(D("2026-11-25")) == D("2026-11-27")


def test_sunday_holiday_is_observed_on_monday() -> None:
    # Christmas 2022 fell on a Sunday and was observed Monday 2022-12-26.
    assert D("2022-12-26") in CAL.observed_holidays(2022)
    assert CAL.on_or_next_business_day(D("2022-12-24")) == D("2022-12-27")


# (id, form, period_end, deadline class, statutory, adjusted, notice deadline, extended)
DUE_DATE_VECTORS = [
    (
        "TV-NT-01",
        "10-K",
        "2024-01-31",
        "large_accelerated",
        "2024-03-31",
        "2024-04-01",
        "2024-04-02",
        "2024-04-16",
    ),
    (
        "TV-NT-05",
        "10-Q",
        "2026-03-31",
        "large_accelerated",
        "2026-05-10",
        "2026-05-11",
        "2026-05-12",
        "2026-05-18",
    ),
    (
        "TV-NT-06",
        "10-Q",
        "2025-11-30",
        "other",
        "2026-01-14",
        "2026-01-14",
        "2026-01-15",
        "2026-01-20",
    ),
    (
        "TV-NT-07",
        "10-Q",
        "2025-11-08",
        "other",
        "2025-12-23",
        "2025-12-23",
        "2025-12-29",
        "2025-12-29",
    ),
    (
        "TV-NT-08",
        "10-Q",
        "2024-11-30",
        "large_accelerated",
        "2025-01-09",
        "2025-01-10",
        "2025-01-13",
        "2025-01-15",
    ),
]


@pytest.mark.parametrize("vector", DUE_DATE_VECTORS, ids=[v[0] for v in DUE_DATE_VECTORS])
def test_due_date_arithmetic_matches_the_reference_vectors(vector: tuple[str, ...]) -> None:
    _vid, form, period_end, dclass, statutory, adjusted, notice, extended = vector
    dd = due_dates(form, D(period_end), dclass, RULES, CAL)
    assert (dd.statutory_due, dd.adjusted_due, dd.notice_deadline, dd.extended_due) == (
        D(statutory),
        D(adjusted),
        D(notice),
        D(extended),
    )


def test_business_days_match_a_brute_force_reading_of_the_spec_for_2024_to_2026() -> None:
    spec = yaml.safe_load(DEFAULT_CALENDAR_PATH.read_text(encoding="utf-8"))
    closures = {D(c["date"]) for c in spec["edgar_closures"]}
    holidays = set().union(*(CAL.observed_holidays(y) for y in (2024, 2025, 2026, 2027)))
    day = D("2024-01-01")
    while day <= D("2026-12-31"):
        expected = day.weekday() < 5 and day not in holidays and day not in closures
        assert CAL.is_business_day(day) is expected, day
        day += timedelta(days=1)


def test_an_unknown_holiday_rule_is_rejected() -> None:
    spec = yaml.safe_load(DEFAULT_CALENDAR_PATH.read_text(encoding="utf-8"))
    spec["federal_holidays"].append({"name": "Invented", "rule": "easter_sunday"})
    with pytest.raises(ConfigurationError):
        BusinessCalendar.from_spec(spec)
