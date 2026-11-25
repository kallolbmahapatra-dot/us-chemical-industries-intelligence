"""``FactSelector`` (H §10.6): deterministic choice of one fact per concept group and period.

Exactly the H §10.6 algorithm:

1. candidates = active, dimensionless facts of the group's precedence and variant tags, in the
   group's unit and period type, whose period matches the resolved period (end within 10 days;
   durations of 335-395 days for an ``FY`` basis, otherwise 61-121 days; a duration's start, when
   the resolved period has one, also within 10 days);
2. none -> ``missing`` (nothing is invented or substituted);
3. report-basis policies use the basis filing's facts (``basis_filing``) and fall back to every
   candidate (``latest_filed``); ``latest_filed`` uses every candidate; ``as_originally_reported``
   uses every candidate ordered by earliest filing (``earliest_filed``);
4. order = (tag rank, filed date desc — asc for ``earliest_filed`` —, accession);
5. two different values for the chosen tag in the chosen accession -> ``conflict`` (no value);
6. warnings: ``CONCEPT_VARIANT_USED`` when the chosen tag is a variant; ``RECAST_VALUES`` when
   another accession reports a different value for the chosen tag and period.

Never performs arithmetic and never reads conflicted or withdrawn facts.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    ErrorCode,
    FactSelectionPolicy,
    FactStatus,
    PeriodBasis,
    PeriodType,
    WarningCode,
)
from cii.contracts.errors import FactsError
from cii.contracts.facts import (
    ConceptGroup,
    ConceptGroups,
    FactQuery,
    FactSelection,
    FactSelectionRequest,
    FinancialFact,
    ResolvedPeriod,
)
from cii.xbrl.companyfacts import EMPTY_DIMS_HASH
from cii.xbrl.concept_groups import tag_rank

TOLERANCE_DAYS = 10
FY_DURATION_DAYS = (335, 395)
QUARTER_DURATION_DAYS = (61, 121)
MAX_CANDIDATES = 10
_REPORT_BASIS = frozenset(
    {
        FactSelectionPolicy.latest_annual_report_basis,
        FactSelectionPolicy.latest_quarterly_report_basis,
    }
)


class FactReader(Protocol):
    def query(self, q: FactQuery) -> list[FinancialFact]: ...


def _near(a: date, b: date, tolerance: int) -> bool:
    return abs((a - b).days) <= tolerance


def period_matches(
    fact: FinancialFact, period: ResolvedPeriod, *, tolerance_days: int = TOLERANCE_DAYS
) -> bool:
    if not _near(fact.period_end, period.period_end, tolerance_days):
        return False
    if fact.period_type is PeriodType.instant:
        return True
    low, high = FY_DURATION_DAYS if period.basis is PeriodBasis.FY else QUARTER_DURATION_DAYS
    if fact.duration_days is None or not low <= fact.duration_days <= high:
        return False
    if period.period_start is not None and fact.period_start is not None:
        return _near(fact.period_start, period.period_start, tolerance_days)
    return True


class DeterministicFactSelector:
    """``FactSelector`` over any reader of ``financial_fact`` (``FactService`` or a repository)."""

    def __init__(self, facts: FactReader, groups: ConceptGroups) -> None:
        self._facts = facts
        self._groups = groups

    def select(self, req: FactSelectionRequest) -> FactSelection:
        group = self._groups.groups.get(req.concept_group)
        if group is None:
            raise FactsError(
                ErrorCode.FACTS_NOT_AVAILABLE,
                retryable=False,
                user_message="The requested financial concept is not configured.",
                details={"concept_group": req.concept_group[:64]},
            )
        cands = self._candidates(req, group)
        if not cands:
            return FactSelection(selected=None, candidates=[], reason="missing", warnings=[])

        reason: str
        if req.policy in _REPORT_BASIS:
            basis_accession = req.basis_accession or req.period.basis_accession
            basis = [f for f in cands if f.accession_number == basis_accession]
            pool, reason = (basis, "basis_filing") if basis else (cands, "latest_filed")
        elif req.policy is FactSelectionPolicy.latest_filed:
            pool, reason = cands, "latest_filed"
        else:
            pool, reason = cands, "earliest_filed"
        pool = _ordered(pool, group, earliest=reason == "earliest_filed")
        chosen = pool[0]
        ordered_cands = _ordered(cands, group, earliest=False)[:MAX_CANDIDATES]

        same = [
            f for f in pool if f.tag == chosen.tag and f.accession_number == chosen.accession_number
        ]
        if any(f.value_numeric != chosen.value_numeric for f in same):
            return FactSelection(
                selected=None, candidates=ordered_cands, reason="conflict", warnings=[]
            )

        warnings: list[DataWarning] = []
        if chosen.tag in group.variants:
            warnings.append(
                DataWarning(
                    code=WarningCode.CONCEPT_VARIANT_USED,
                    message=(
                        f"{req.concept_group} uses the variant tag {chosen.tag}, which may differ "
                        "in definition from the preferred tags."
                    )[:300],
                    issuer_id=req.issuer_id,
                    details={"concept_group": req.concept_group, "tag": chosen.tag},
                )
            )
        recasts = sorted(
            {
                f.accession_number
                for f in cands
                if f.tag == chosen.tag
                and f.accession_number != chosen.accession_number
                and f.value_numeric != chosen.value_numeric
            }
        )
        if recasts:
            warnings.append(
                DataWarning(
                    code=WarningCode.RECAST_VALUES,
                    message=(
                        f"Other filings report a different value for {req.concept_group} for this "
                        "period (recast or restated)."
                    )[:300],
                    issuer_id=req.issuer_id,
                    details={
                        "concept_group": req.concept_group,
                        "selected_accession": chosen.accession_number,
                        "other_accessions": len(recasts),
                    },
                )
            )
        return FactSelection(
            selected=chosen,
            candidates=ordered_cands,
            reason=reason,
            warnings=warnings,
        )

    def _candidates(self, req: FactSelectionRequest, group: ConceptGroup) -> list[FinancialFact]:
        facts = self._facts.query(
            FactQuery(
                issuer_id=req.issuer_id,
                taxonomy=self._groups.default_taxonomy,
                tags=[*group.precedence, *group.variants],
                unit=group.unit,
                period_type=group.period_type,
                status=FactStatus.active,
            )
        )
        return [
            f
            for f in facts
            if f.dims_hash == EMPTY_DIMS_HASH
            and f.status is FactStatus.active
            and f.period_type is group.period_type
            and period_matches(f, req.period)
        ]


def _ordered(
    facts: list[FinancialFact], group: ConceptGroup, *, earliest: bool
) -> list[FinancialFact]:
    def key(f: FinancialFact) -> tuple[int, int, str, str]:
        filed = f.filed_date.toordinal()
        return (
            tag_rank(group, f.tag),
            filed if earliest else -filed,
            f.accession_number,
            str(f.fact_id),
        )

    return sorted(facts, key=key)


__all__ = [
    "FY_DURATION_DAYS",
    "QUARTER_DURATION_DAYS",
    "TOLERANCE_DAYS",
    "DeterministicFactSelector",
    "FactReader",
    "period_matches",
]
