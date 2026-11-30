"""Company Facts coverage and consistency for the latest fiscal year (G §5.5).

Guarantees, for the period of the latest periodic report (``FiscalPeriodRef``):

* a group is **present** when a fact of one of its tags (precedence first, then variants) exists in
  the group's unit with the right shape: an instant ending within ``tolerance_days`` of the period
  end, or a duration whose length lies in the annual window (``[335, 395]`` days; quarterly
  ``[61, 121]`` for a ``Q`` basis) ending within ``tolerance_days`` of the period end;
* a variant tag counts as present only with the note ``CONCEPT_VARIANT_USED`` (H §10.4);
* an absent group carries a note saying why (no facts, other unit only, prior year only,
  non-annual durations only);
* period consistency is ``pass`` / ``warn`` / ``fail`` exactly as G §5.5 states, and unit
  consistency ``pass`` / ``fail``; ``not_tested`` when no required group has any fact.

It never converts currencies and never picks a value for a calculation (``FactSelector`` does).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from cii.contracts.enums import ConsistencyStatus, PeriodBasis, PeriodType
from cii.contracts.facts import ConceptCoverage, ConceptGroup, ConceptGroups, FiscalPeriodRef
from cii.contracts.ids import ACCESSION_RE
from cii.contracts.sec_payloads import CompanyFactItem, CompanyFactsDoc
from cii.xbrl.models import (
    GROUP_ALIGNED,
    GROUP_LAGGING,
    GROUP_MISSING,
    GROUP_NON_ANNUAL,
    GROUP_NON_USD,
    FactsConsistency,
)

VARIANT_NOTE = "CONCEPT_VARIANT_USED"


@dataclass(frozen=True)
class CoverageTolerances:
    tolerance_days: int = 10
    fy_duration_days: tuple[int, int] = (335, 395)
    quarter_duration_days: tuple[int, int] = (61, 121)

    def duration_window(self, basis: PeriodBasis) -> tuple[int, int]:
        return self.quarter_duration_days if basis is PeriodBasis.Q else self.fy_duration_days


def _duration_days(item: CompanyFactItem) -> int | None:
    return None if item.start is None else (item.end - item.start).days + 1


def _shape_ok(item: CompanyFactItem, group: ConceptGroup, window: tuple[int, int]) -> bool:
    if group.period_type is PeriodType.instant:
        return item.start is None
    days = _duration_days(item)
    return days is not None and window[0] <= days <= window[1]


def _ends_near(item: CompanyFactItem, period_end: date, tolerance: int) -> bool:
    return abs((item.end - period_end).days) <= tolerance


def _group_items(
    doc: CompanyFactsDoc, taxonomy: str, group: ConceptGroup
) -> list[tuple[str, str, CompanyFactItem]]:
    """``(tag, unit, item)`` of every precedence and variant tag of the group."""
    concepts = doc.facts.get(taxonomy, {})
    found: list[tuple[str, str, CompanyFactItem]] = []
    for tag in (*group.precedence, *group.variants):
        concept = concepts.get(tag)
        if concept is None:
            continue
        for unit in sorted(concept.units):
            found.extend((tag, unit, item) for item in concept.units[unit])
    return found


def _classify_group(
    items: Sequence[tuple[str, str, CompanyFactItem]],
    group: ConceptGroup,
    period: FiscalPeriodRef,
    tol: CoverageTolerances,
) -> tuple[str, str | None]:
    """Group classification (``FactsConsistency.details``) and a human note."""
    window = tol.duration_window(period.basis)
    in_unit = [(tag, item) for tag, unit, item in items if unit == group.unit]
    if not items:
        return GROUP_MISSING, "no facts reported for this concept"
    if not in_unit:
        others = sorted({unit for _tag, unit, _item in items})
        return GROUP_NON_USD, f"only reported in other units: {', '.join(others)}"[:200]
    shaped = [item for _tag, item in in_unit if _shape_ok(item, group, window)]
    if any(_ends_near(item, period.period_end, tol.tolerance_days) for item in shaped):
        return GROUP_ALIGNED, None
    if group.period_type is PeriodType.duration:
        near = [
            item
            for _tag, item in in_unit
            if _ends_near(item, period.period_end, tol.tolerance_days)
        ]
        if near:
            return GROUP_NON_ANNUAL, "only non-annual durations end at the fiscal year end"
    earlier = [item.end for item in shaped if item.end < period.period_end]
    if earlier:
        return GROUP_LAGGING, f"latest matching period ends {max(earlier).isoformat()}"
    return GROUP_MISSING, "no fact for the fiscal period"


def _choose(
    candidates: Sequence[tuple[str, CompanyFactItem]], basis_accession: str | None
) -> tuple[str, CompanyFactItem]:
    def key(entry: tuple[str, CompanyFactItem]) -> tuple[int, int, str]:
        _tag, item = entry
        return (0 if item.accn == basis_accession else 1, -item.filed.toordinal(), item.accn)

    return min(candidates, key=key)


def group_coverage(
    doc: CompanyFactsDoc,
    taxonomy: str,
    name: str,
    group: ConceptGroup,
    period: FiscalPeriodRef,
    tol: CoverageTolerances,
) -> ConceptCoverage:
    window = tol.duration_window(period.basis)
    concepts = doc.facts.get(taxonomy, {})
    for tag in (*group.precedence, *group.variants):
        concept = concepts.get(tag)
        if concept is None or group.unit not in concept.units:
            continue
        matches = [
            (tag, item)
            for item in concept.units[group.unit]
            if _shape_ok(item, group, window)
            and _ends_near(item, period.period_end, tol.tolerance_days)
        ]
        if not matches:
            continue
        chosen_tag, item = _choose(matches, period.accession_number)
        accession = item.accn if ACCESSION_RE.fullmatch(item.accn) else None
        return ConceptCoverage(
            group=name,
            present=True,
            tag=chosen_tag,
            unit=group.unit,
            period_start=item.start,
            period_end=item.end,
            accession_number=accession,
            note=VARIANT_NOTE if chosen_tag in group.variants else None,
        )
    _status, note = _classify_group(_group_items(doc, taxonomy, group), group, period, tol)
    return ConceptCoverage(
        group=name,
        present=False,
        tag=None,
        unit=None,
        period_start=None,
        period_end=None,
        accession_number=None,
        note=note,
    )


def coverage(
    doc: CompanyFactsDoc,
    groups: ConceptGroups,
    period: FiscalPeriodRef,
    tol: CoverageTolerances | None = None,
) -> list[ConceptCoverage]:
    """One ``ConceptCoverage`` per group of ``groups``, in the spec's group order."""
    tolerances = tol or CoverageTolerances()
    return [
        group_coverage(doc, groups.default_taxonomy, name, group, period, tolerances)
        for name, group in groups.groups.items()
    ]


def consistency(
    doc: CompanyFactsDoc,
    groups: ConceptGroups,
    period: FiscalPeriodRef,
    required_groups: Sequence[str],
    tol: CoverageTolerances | None = None,
    *,
    monetary_unit: str = "USD",
) -> FactsConsistency:
    """G §5.5 period and unit consistency over the required groups."""
    tolerances = tol or CoverageTolerances()
    details: dict[str, str] = {}
    flows: list[str] = []
    monetary: list[str] = []
    for name in required_groups:
        group = groups.groups.get(name)
        if group is None:
            details[name] = GROUP_MISSING
            continue
        status, _note = _classify_group(
            _group_items(doc, groups.default_taxonomy, group), group, period, tolerances
        )
        details[name] = status
        if group.period_type is PeriodType.duration:
            flows.append(name)
        if group.unit == monetary_unit:
            monetary.append(name)

    flow_states = [
        details[name] for name in flows if details[name] not in (GROUP_MISSING, GROUP_NON_USD)
    ]
    if any(state == GROUP_NON_ANNUAL for state in flow_states):
        period_status = ConsistencyStatus.fail
    elif any(state == GROUP_LAGGING for state in flow_states):
        period_status = ConsistencyStatus.warn
    elif flow_states and all(state == GROUP_ALIGNED for state in flow_states):
        period_status = ConsistencyStatus.passed
    else:
        # No required flow group has any fact in the right unit (missing or other units only).
        period_status = ConsistencyStatus.not_tested

    unit_states = [details[name] for name in monetary if details[name] != GROUP_MISSING]
    if any(state == GROUP_NON_USD for state in unit_states):
        unit_status = ConsistencyStatus.fail
    elif unit_states:
        unit_status = ConsistencyStatus.passed
    else:
        unit_status = ConsistencyStatus.not_tested
    return FactsConsistency(period_status=period_status, unit_status=unit_status, details=details)


__all__ = ["VARIANT_NOTE", "CoverageTolerances", "consistency", "coverage", "group_coverage"]
