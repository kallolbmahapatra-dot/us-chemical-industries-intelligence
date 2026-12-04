"""``FactService`` implementation (F §2.5; H §10.3; G §5.5).

Guarantees: ``load_companyfacts`` projects an already-fetched, already-registered Company Facts
snapshot into ``financial_fact`` (one transaction per load) and refuses a snapshot without a
registered artifact or one that belongs to another issuer; ``coverage`` / ``consistency`` are pure
functions of the document; ``query`` reads the repository.

It never calls SEC (it receives ``SecJson[CompanyFactsDoc]``) and never performs metric
arithmetic. The filing registry is used read-only to resolve ``filing_id`` by accession.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError, FactsError
from cii.contracts.facts import (
    ConceptCoverage,
    ConceptGroups,
    ConceptProjection,
    FactLoadSummary,
    FactQuery,
    FinancialFact,
    FiscalPeriodRef,
)
from cii.contracts.ids import issuer_id_for
from cii.contracts.sec_payloads import CompanyFactsDoc, SecJson
from cii.platform.clock import Clock, SystemClock
from cii.registry.api import FilingAccessionLookup, FilingRegistry
from cii.xbrl import coverage as _coverage
from cii.xbrl.companyfacts import FilingResolver, iter_projected_items, project_companyfacts
from cii.xbrl.concept_groups import load_concept_groups
from cii.xbrl.coverage import CoverageTolerances
from cii.xbrl.models import EXTRACTION_VERSION, FactsConsistency
from cii.xbrl.repo import FactRepository


class CompanyFactsService:
    """``FactService`` over a ``FactRepository``."""

    def __init__(
        self,
        repo: FactRepository,
        *,
        filings: FilingRegistry | None = None,
        clock: Clock | None = None,
        groups: ConceptGroups | None = None,
        tolerances: CoverageTolerances | None = None,
        extraction_version: str = EXTRACTION_VERSION,
    ) -> None:
        self._repo = repo
        self._filings = filings
        self._clock = clock or SystemClock()
        self._groups = groups if groups is not None else load_concept_groups()
        self._tolerances = tolerances or CoverageTolerances()
        self._extraction_version = extraction_version

    def load_companyfacts(
        self, issuer_id: UUID, doc: SecJson[CompanyFactsDoc], projection: ConceptProjection
    ) -> FactLoadSummary:
        source_artifact_id = doc.snapshot_artifact_id
        if source_artifact_id is None:
            raise FactsError(
                ErrorCode.FACTS_NOT_AVAILABLE,
                retryable=False,
                user_message="The company facts snapshot must be registered before it is loaded.",
                details={"reason": "snapshot_not_registered"},
            )
        if issuer_id_for(doc.parsed.cik) != issuer_id:
            raise FactsError(
                ErrorCode.FACTS_NOT_AVAILABLE,
                retryable=False,
                user_message="The company facts document belongs to another issuer.",
                details={"reason": "issuer_mismatch", "issuer_id": str(issuer_id)},
            )
        facts = project_companyfacts(
            issuer_id,
            doc.parsed,
            projection,
            source_artifact_id=source_artifact_id,
            resolve_filing=self._filing_resolver(doc.parsed, projection),
            extraction_version=self._extraction_version,
        )
        counts = self._repo.upsert_companyfacts(facts, now=self._clock.now())
        return FactLoadSummary(
            issuer_id=issuer_id,
            source_artifact_id=source_artifact_id,
            extraction_version=self._extraction_version,
            inserted=counts.inserted,
            refreshed=counts.refreshed,
            conflicted=counts.conflicted,
        )

    def snapshot_delivered(self, issuer_id: UUID, source_artifact_id: UUID) -> bool:
        """Whether this Company Facts snapshot has already been projected for the issuer
        (``FactRepository.snapshot_delivered``). The daily monitor projects only snapshots for
        which this is false."""
        return self._repo.snapshot_delivered(issuer_id, source_artifact_id)

    def _filing_resolver(
        self, doc: CompanyFactsDoc, projection: ConceptProjection
    ) -> FilingResolver:
        """Resolve every accession the projection will name in one registry read when the registry
        offers ``FilingAccessionLookup``; otherwise one ``get_filing`` per accession, which is ~6
        database round trips each (~1.5 s from a GitHub-hosted runner; ~65 accessions an issuer)."""
        if not isinstance(self._filings, FilingAccessionLookup):
            return self._resolve_filing
        accessions = {item.accn for _t, _g, _u, item in iter_projected_items(doc, projection)}
        found: dict[str, UUID] = {}
        try:
            found = self._filings.filing_ids_by_accession(sorted(accessions))
        except CIIError:
            found = {}  # as _resolve_filing: unresolved links stay NULL until a later load
        return found.get

    def _resolve_filing(self, accession: str) -> UUID | None:
        if self._filings is None:
            return None
        found: UUID | None = None
        try:
            found = self._filings.get_filing(accession).filing_id
        except CIIError:
            found = None  # not registered (yet): filing_id stays NULL until a later load
        return found

    def coverage(
        self, doc: CompanyFactsDoc, groups: ConceptGroups, period: FiscalPeriodRef
    ) -> list[ConceptCoverage]:
        return _coverage.coverage(doc, groups, period, self._tolerances)

    def consistency(
        self,
        doc: CompanyFactsDoc,
        groups: ConceptGroups,
        period: FiscalPeriodRef,
        required_groups: Sequence[str],
    ) -> FactsConsistency:
        return _coverage.consistency(doc, groups, period, required_groups, self._tolerances)

    def query(self, q: FactQuery) -> list[FinancialFact]:
        return self._repo.query(q)

    def concept_groups(self) -> ConceptGroups:
        return self._groups

    def count_active(self, issuer_id: UUID) -> int:
        return self._repo.count_active(issuer_id)


__all__ = ["CompanyFactsService"]
