"""One availability notice per answer (remediation of 2026-12-02, "repeated availability warning").

The executor warns once per issuer whose last successful SEC availability check is older than the
staleness window (``STALE_AVAILABILITY``, 48 hours, G §5.8). Each warning's text named that issuer's
own check time and latest loaded filing, so no two texts were equal, nothing downstream could merge
them, and every answer repeated one near-identical paragraph per company (production run
``103a7999-7287-40e4-bd97-60ee04884b94``: "Compare Dow and LyondellBasell ...", two paragraphs that
differed only in "00:12" / "00:07" and the latest 10-Q date).

``group_availability_warnings`` replaces the per-issuer warnings of one answer with ONE answer-level
warning (no issuer) that

* names every affected issuer together, once;
* states the last-check time once when it is shared (to the minute), or each issuer's own time, in
  the same sentence, when they differ;
* keeps the difference between an overdue check and stale data: it says what an overdue check can
  miss, never that the loaded figures are out of date.

Its ``details`` keep each issuer's check time and latest loaded filing, so the stored run still
records what each check was. Every other warning (a missing metric, a conflict, a partial debt total)
is returned unchanged and keeps its issuer. The text comes from the availability records only
(``CatalogueEntry.last_success_at``); nothing is assumed or fixed. Grouping is idempotent: a stored
answer that already carries the grouped warning is returned as it is.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from uuid import UUID

from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import WarningCode
from cii.contracts.issuer import CatalogueEntry

MESSAGE_LIMIT = 300  # ``DataWarning.message`` max_length
_CHECKED_AT = "last_success_at"
_LATEST_FORM = "latest_form"
_LATEST_DATE = "latest_filing_date"
_ISSUER_NAME = "issuer_name"
GROUPED = "grouped"
ISSUER_IDS = "issuer_ids"


def availability_check_text(entry: CatalogueEntry) -> str:
    """What one issuer's overdue availability check means, with its dates (6.6, 2026-12-02).

    The check's age is not the data's age: the text says when the check ran, what was loaded, and what an
    overdue check can miss. Used for a single issuer's warning; an answer shows the grouped notice."""
    checked = f"on {entry.last_success_at.strftime('%Y-%m-%d %H:%M')} UTC" if entry.last_success_at else "not yet"
    latest = (
        f" (latest: {entry.latest_tracked_form} filed {entry.latest_tracked_filing_date.isoformat()})"
        if entry.latest_tracked_form and entry.latest_tracked_filing_date
        else ""
    )
    return (
        f"SEC filing availability was last checked {checked}, more than 48 hours ago, so a filing made since then "
        f"would not be included yet. The figures and passages shown come from the filings already loaded{latest}."
    )[:MESSAGE_LIMIT]


def overdue_check_warning(entry: CatalogueEntry) -> DataWarning:
    """The per-issuer ``STALE_AVAILABILITY`` warning, with the record it was written from in ``details``."""
    return DataWarning(
        code=WarningCode.STALE_AVAILABILITY,
        message=availability_check_text(entry),
        issuer_id=entry.issuer.issuer_id,
        details={
            _ISSUER_NAME: entry.issuer.name[:200],
            _CHECKED_AT: entry.last_success_at.astimezone(UTC).isoformat() if entry.last_success_at else None,
            _LATEST_FORM: entry.latest_tracked_form,
            _LATEST_DATE: entry.latest_tracked_filing_date.isoformat() if entry.latest_tracked_filing_date else None,
        },
    )


def join_names(names: Sequence[str]) -> str:
    """"A", "A and B", "A, B and C"."""
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _ended(text: str) -> str:
    return text if text.endswith(".") else text + "."


def _minute(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(second=0, microsecond=0)


def _parse(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


_TAIL = (
    "more than 48 hours ago, so a filing made since then would not be included yet. "
    "The figures and passages shown come from the filings already loaded."
)
_TAIL_SHORT = "more than 48 hours ago; a filing made since then would not be included yet."


def grouped_text(affected: Sequence[tuple[str, datetime | None]], *, known: bool = True) -> str:
    """The notice for ``affected`` (issuer name, last successful check or None), within the message limit.

    ``known`` is False for warnings stored before their check time was recorded (no ``details``): the text
    then names the issuers without a time rather than guessing one."""
    names = [name for name, _ in affected]
    if not known:
        subject = join_names(names)
        checks = "check for" if len(names) == 1 else "checks for"
        verb = "was" if len(names) == 1 else "were"
        legacy = [
            f"The SEC filing availability {checks} {subject} {verb} last run {_TAIL}",
            f"The SEC filing availability checks for {len(names)} companies were last run {_TAIL_SHORT}",
        ]
        return next((c for c in legacy if len(c) <= MESSAGE_LIMIT), legacy[-1][:MESSAGE_LIMIT])
    times = [t for _, t in affected if t is not None]
    never = [name for name, t in affected if t is None]
    minutes = {_minute(t) for t in times}
    candidates: list[str] = []
    if not times:
        candidates.append(_ended(f"SEC filing availability has never been checked for {join_names(names)}"))
        candidates.append(f"SEC filing availability has never been checked for {len(names)} companies.")
    elif not never and len(minutes) == 1:
        (when,) = minutes
        stamp = when.strftime("%Y-%m-%d %H:%M")
        candidates.append(f"SEC filing availability for {join_names(names)} was last checked on {stamp} UTC, {_TAIL}")
        candidates.append(f"SEC filing availability for {len(names)} companies was last checked on {stamp} UTC, {_TAIL}")
    else:
        dated = [(name, _minute(t)) for name, t in affected if t is not None]
        unchecked = f", and never for {join_names(never)}" if never else ""
        if len({t.date() for _, t in dated}) == 1:
            day = dated[0][1].date().isoformat()
            parts = [f"{name} ({t.strftime('%H:%M')} UTC)" for name, t in dated]
            candidates.append(
                f"SEC filing availability was last checked on {day}, for {join_names(parts)}, {_TAIL}"
                if not never
                else f"SEC filing availability was last checked on {day}, for {join_names(parts)}{unchecked}, {_TAIL}"
            )
        parts = [f"{name} ({t.strftime('%Y-%m-%d %H:%M')} UTC)" for name, t in dated]
        candidates.append(f"SEC filing availability was last checked for {join_names(parts)}{unchecked}, {_TAIL}")
        low = min(minutes).strftime("%Y-%m-%d %H:%M")
        high = max(minutes).strftime("%Y-%m-%d %H:%M")
        span = f"between {low} and {high} UTC" if low != high else f"on {low} UTC"
        extra = f" ({len(never)} never checked)" if never else ""
        candidates.append(f"SEC filing availability for {join_names(names)} was last checked {span}{extra}, {_TAIL}")
        candidates.append(f"SEC filing availability for {len(names)} companies was last checked {span}{extra}, {_TAIL}")
        candidates.append(f"SEC filing availability for {len(names)} companies was last checked {span}{extra}, {_TAIL_SHORT}")
    return next((c for c in candidates if len(c) <= MESSAGE_LIMIT), candidates[-1][:MESSAGE_LIMIT])


def group_availability_warnings(
    warnings: Sequence[DataWarning],
    names: Mapping[UUID, str] | None = None,
    checked: Mapping[UUID, datetime | None] | None = None,
) -> list[DataWarning]:
    """``warnings`` with every per-issuer ``STALE_AVAILABILITY`` warning replaced by one grouped warning.

    The grouped warning takes the place of the first one; the order of every other warning is kept. An issuer
    warned twice counts once. ``names`` (issuer id -> display name) is used when a warning does not carry its
    issuer's name, and ``checked`` (issuer id -> last successful check, from the same answer's freshness
    records) when it does not carry its check time. Nothing changes when no issuer is overdue."""
    names = names or {}
    checked = checked or {}
    per_issuer: dict[UUID, DataWarning] = {}
    first: int | None = None
    for position, warning in enumerate(warnings):
        if warning.code is not WarningCode.STALE_AVAILABILITY:
            continue
        if warning.issuer_id is not None:
            per_issuer.setdefault(warning.issuer_id, warning)
        if first is None:
            first = position
    if not per_issuer:
        return list(warnings)  # no issuer is overdue, or the answer already carries the grouped notice
    affected: list[tuple[str, datetime | None]] = []
    details: dict[str, str | int | float | bool | None] = {GROUPED: True, ISSUER_IDS: ",".join(str(i) for i in per_issuer)}
    known = True
    for issuer_id, warning in per_issuer.items():
        name = str(warning.details.get(_ISSUER_NAME) or names.get(issuer_id) or "an issuer")
        if _CHECKED_AT in warning.details:
            when = _parse(warning.details.get(_CHECKED_AT))
        elif issuer_id in checked:
            recorded = checked[issuer_id]
            when = recorded.astimezone(UTC) if recorded is not None and recorded.tzinfo is not None else None
        else:
            known = False
            when = None
        affected.append((name, when))
        details[f"{_CHECKED_AT}:{issuer_id}"] = when.isoformat() if when else None
        for key in (_LATEST_FORM, _LATEST_DATE):
            value = warning.details.get(key)
            if value is not None:
                details[f"{key}:{issuer_id}"] = value
    grouped = DataWarning(
        code=WarningCode.STALE_AVAILABILITY,
        message=grouped_text(affected, known=known),
        issuer_id=None,
        details=details,
    )
    result: list[DataWarning] = []
    for position, warning in enumerate(warnings):
        if position == first:
            result.append(grouped)
        if warning.code is WarningCode.STALE_AVAILABILITY:
            continue  # an earlier grouped notice is superseded: the per-issuer warnings carry the records
        result.append(warning)
    return result


__all__ = [
    "availability_check_text",
    "group_availability_warnings",
    "grouped_text",
    "join_names",
    "overdue_check_warning",
]
