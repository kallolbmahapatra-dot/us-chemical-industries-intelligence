"""Public interface of ``cii.xbrl`` (F §2.5): fact projection, coverage, selection.

``cii.xbrl`` never calls SEC (it receives already-fetched Company Facts) and never performs
metric arithmetic. It owns ``financial_fact``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.facts import (
    ConceptCoverage,
    ConceptGroups,
    ConceptProjection,
    FactLoadSummary,
    FactQuery,
    FactSelection,
    FactSelectionRequest,
    FinancialFact,
    FiscalPeriodRef,
)
from cii.contracts.sec_payloads import CompanyFactsDoc, SecJson
from cii.xbrl.models import FactsConsistency  # contract candidate (see models.py)


@runtime_checkable
class FactService(Protocol):
    def load_companyfacts(
        self, issuer_id: UUID, doc: SecJson[CompanyFactsDoc], projection: ConceptProjection
    ) -> FactLoadSummary: ...

    def coverage(
        self, doc: CompanyFactsDoc, groups: ConceptGroups, period: FiscalPeriodRef
    ) -> list[ConceptCoverage]: ...

    def consistency(
        self,
        doc: CompanyFactsDoc,
        groups: ConceptGroups,
        period: FiscalPeriodRef,
        required_groups: Sequence[str],
    ) -> FactsConsistency:
        """G §5.5 period and unit consistency of ``required_groups`` (added; not in F §2.5)."""
        ...

    def query(self, q: FactQuery) -> list[FinancialFact]: ...

    def concept_groups(self) -> ConceptGroups:
        """The loaded concept-group configuration (``config/concept_groups.v1.0.yaml``)."""
        ...


@runtime_checkable
class FactSelector(Protocol):
    def select(self, req: FactSelectionRequest) -> FactSelection: ...


__all__ = ["FactSelector", "FactService", "FactsConsistency"]
