"""``fiscal_year`` derivation for the Qdrant payload (AMB-08 D11; register §4; conventions §4).

Rule (pure, deterministic; computed at index time and never written back to PostgreSQL):

* Only periodic reports: form families 10-K, 10-Q, 20-F and 40-F. Every other family (8-K and its
  exhibits, NT, proxy, …) yields ``None``. Transition reports (``10-KT``, ``10-QT`` and their
  amendments) yield ``None``.
* Inputs: ``filing.report_date`` (the period of report) and the verified header's
  ``fiscal_year_end_mmdd``. A missing report date, a header that is not verified, no FYE, an
  invalid FYE, or co-registrant filers with DIFFERENT FYEs yield ``None`` (ambiguous).
* The label is conventions §4's: the calendar year of the fiscal period END date.
* Annual report: the period end must lie within ``FYE_TOLERANCE_DAYS`` of an anniversary of the
  FYE (52/53-week years end a few days off the nominal date). If it matches no anniversary, or
  the matching anniversary lies in a different calendar year than the period end (for example a
  52/53-week year that ends on 2 January for a nominal 31 December FYE), the case is ambiguous.
* Quarterly report: the fiscal year is the one that ends on the first FYE anniversary after the
  quarter end; a quarter end within the tolerance of an anniversary is ambiguous (a 10-Q never
  covers the fourth quarter, so such a date cannot be placed safely).

Owner gate: M3 must still test the verified-header FYE semantics before retrieval depends on this
field (register §4); this module implements the documented rule, nothing more.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Final

from cii.contracts.enums import FormFamily

FYE_TOLERANCE_DAYS: Final = 7
PERIODIC_FAMILIES: Final = frozenset(
    {FormFamily.form_10k, FormFamily.form_10q, FormFamily.form_20f, FormFamily.form_40f}
)
ANNUAL_FAMILIES: Final = frozenset({FormFamily.form_10k, FormFamily.form_20f, FormFamily.form_40f})
TRANSITION_FORMS: Final = frozenset({"10-KT", "10-KT/A", "10-QT", "10-QT/A"})
_MMDD = re.compile(r"(0[1-9]|1[0-2])([0-2][0-9]|3[01])")


def parse_fye(mmdd: str | None) -> tuple[int, int] | None:
    """``(month, day)`` of a valid ``MMDD`` (Feb 29 allowed), else ``None``."""
    if mmdd is None:
        return None
    match = _MMDD.fullmatch(mmdd.strip())
    if match is None:
        return None
    month, day = int(match.group(1)), int(match.group(2))
    try:
        date(2024, month, day)  # a leap year accepts every valid month/day
    except ValueError:
        return None
    return month, day


def _anniversary(year: int, fye: tuple[int, int]) -> date:
    month, day = fye
    if (month, day) == (2, 29):
        try:
            return date(year, 2, 29)
        except ValueError:
            return date(year, 2, 28)
    return date(year, month, day)


def single_fye(values: Iterable[str | None]) -> tuple[int, int] | None:
    """The one FYE all header filers agree on; ``None`` if none, invalid or conflicting."""
    parsed = {parse_fye(value) for value in values}
    if len(parsed) != 1:
        return None
    (only,) = parsed
    return only


def derive_fiscal_year(
    *,
    form: str,
    form_family: FormFamily,
    report_date: date | None,
    fiscal_year_end: tuple[int, int] | None,
) -> int | None:
    if form_family not in PERIODIC_FAMILIES or form.strip() in TRANSITION_FORMS:
        return None
    if report_date is None or fiscal_year_end is None:
        return None
    tolerance = timedelta(days=FYE_TOLERANCE_DAYS)
    candidates = [_anniversary(report_date.year + offset, fiscal_year_end) for offset in (-1, 0, 1)]
    if form_family in ANNUAL_FAMILIES:
        matching = [end for end in candidates if abs(end - report_date) <= tolerance]
        if len(matching) != 1 or matching[0].year != report_date.year:
            return None
        return report_date.year
    near = [end for end in candidates if abs(end - report_date) <= tolerance]
    if near:
        return None
    following = min(end for end in candidates if end > report_date)
    return following.year


__all__ = [
    "ANNUAL_FAMILIES",
    "FYE_TOLERANCE_DAYS",
    "PERIODIC_FAMILIES",
    "TRANSITION_FORMS",
    "derive_fiscal_year",
    "parse_fye",
    "single_fye",
]
