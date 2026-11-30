"""Reference model of specs/edgar_business_calendar.v1.0.yaml (Rule 0-3 business days).

Pure and deterministic. Holidays are generated from the spec's rules; EDGAR closures are read
from the spec. Used only by the Rule 12b-25 reference model and its tests.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

import yaml

from . import SPECS

_DOW = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


@dataclass(frozen=True)
class BusinessCalendar:
    version: str
    business_weekdays: frozenset[int]
    rules: tuple[tuple[str, str], ...]
    closures: frozenset[date]
    verified_from: date
    verified_to: date

    @staticmethod
    def load() -> "BusinessCalendar":
        spec = yaml.safe_load((SPECS / "edgar_business_calendar.v1.0.yaml").read_text(encoding="utf-8"))
        return BusinessCalendar(
            version=spec["version"],
            business_weekdays=frozenset(_DOW[d] for d in spec["business_days"]),
            rules=tuple((h["name"], h["rule"]) for h in spec["federal_holidays"]),
            closures=frozenset(date.fromisoformat(c["date"]) for c in spec["edgar_closures"]),
            verified_from=date.fromisoformat(spec["closure_coverage"]["verified_from"]),
            verified_to=date.fromisoformat(spec["closure_coverage"]["verified_to"]),
        )

    def observed_holidays(self, year: int) -> frozenset[date]:
        return _observed_holidays(self.rules, year)

    def is_business_day(self, d: date) -> bool:
        if d.weekday() not in self.business_weekdays:
            return False
        # an observed holiday can fall into the adjacent calendar year (Sat 2028-01-01 -> Fri 2027-12-31)
        hol = self.observed_holidays(d.year) | self.observed_holidays(d.year + 1)
        return d not in hol and d not in self.closures

    def on_or_next_business_day(self, d: date) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=1)
        return d

    def next_business_day(self, d: date) -> date:
        return self.on_or_next_business_day(d + timedelta(days=1))

    def coverage(self, *dates: date) -> str:
        return "verified" if all(self.verified_from <= d <= self.verified_to for d in dates) else "rules_only"


@lru_cache(maxsize=None)
def _observed_holidays(rules: tuple[tuple[str, str], ...], year: int) -> frozenset[date]:
    out: set[date] = set()
    for _name, rule in rules:
        parts = rule.split()
        kind = parts[0]
        if kind == "fixed":
            month, day = (int(x) for x in parts[1].split("-"))
            d = date(year, month, day)
            if d.weekday() == 5:
                d -= timedelta(days=1)          # Saturday -> preceding Friday (5 U.S.C. 6103(b))
            elif d.weekday() == 6:
                d += timedelta(days=1)          # Sunday -> following Monday (E.O. 11582)
            out.add(d)
        elif kind == "nth_weekday":
            month, dow, n = int(parts[1]), _DOW[parts[2]], int(parts[3])
            first = date(year, month, 1)
            offset = (dow - first.weekday()) % 7
            out.add(first + timedelta(days=offset + 7 * (n - 1)))
        elif kind == "last_weekday":
            month, dow = int(parts[1]), _DOW[parts[2]]
            last = date(year, month, _cal.monthrange(year, month)[1])
            out.add(last - timedelta(days=(last.weekday() - dow) % 7))
        else:  # pragma: no cover - spec validation
            raise ValueError(f"unknown holiday rule {rule!r}")
    return frozenset(out)
