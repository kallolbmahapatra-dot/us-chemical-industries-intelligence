"""What every planner tool needs to turn planner arguments into a tool request (I §4.3-§4.4).

``ToolDeps`` are the domain Protocols the tools call (only through ``cii.<module>.api``).
``ToolScope`` is the run scope as the executor sees it: CIK -> issuer, research readiness per
issuer, the session filters and the plan intent. Planner arguments name CIKs; a CIK outside the
scope is an ``INPUT_INVALID_ISSUER`` tool error, so an out-of-scope request never reaches a tool.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from uuid import UUID

from cii.catalogue.api import CatalogueQuery, RegistrantDirectory
from cii.contracts.agent import QueryFilters
from cii.contracts.enums import ErrorCode, FormFamily, Intent
from cii.contracts.errors import ToolInputError
from cii.contracts.filing import Filing
from cii.contracts.issuer import IssuerRef
from cii.finance.api import CalculationEngine, MetricCatalogue, PeriodResolver
from cii.registry.api import FilingRegistry
from cii.retrieval.api import CitationBuilder, CitationValidator, HybridRetriever
from cii.xbrl.api import FactSelector

PLANNER_FORMS: dict[str, FormFamily] = {
    "10-K": FormFamily.form_10k,
    "10-Q": FormFamily.form_10q,
    "8-K": FormFamily.form_8k,
}


@dataclass(frozen=True, slots=True)
class ToolDeps:
    catalogue: CatalogueQuery
    registry: FilingRegistry
    retriever: HybridRetriever
    engine: CalculationEngine
    metrics: MetricCatalogue
    citation_builder: CitationBuilder
    citation_validator: CitationValidator
    facts: FactSelector | None = None
    periods: PeriodResolver | None = None
    # SEC registrants outside the catalogue (2026-12-02); None: no outside-company recognition
    registrants: RegistrantDirectory | None = None


@dataclass(frozen=True, slots=True)
class ToolScope:
    by_cik: Mapping[str, IssuerRef]
    readiness: Mapping[UUID, str]
    filters: QueryFilters
    intent: Intent
    dependency_filings: Mapping[str, list[Filing]] = field(default_factory=dict)  # step_id -> filings

    def issuer(self, cik: str) -> IssuerRef:
        ref = self.by_cik.get(cik)
        if ref is None:
            raise ToolInputError(
                ErrorCode.INPUT_INVALID_ISSUER,
                retryable=False,
                user_message="The plan names an issuer outside the research scope.",
                details={"reason": "cik_not_in_scope"},
            )
        return ref

    def issuers(self, ciks: list[str]) -> list[IssuerRef]:
        seen: dict[UUID, IssuerRef] = {}
        for cik in ciks:
            ref = self.issuer(cik)
            seen.setdefault(ref.issuer_id, ref)
        return list(seen.values())

    def ready(self, issuer_id: UUID, *levels: str) -> bool:
        return self.readiness.get(issuer_id) in levels


__all__ = ["PLANNER_FORMS", "ToolDeps", "ToolScope"]
