"""Public interface of ``cii.catalogue`` (F §2.1): discovery, eligibility, availability, query.

The catalogue never asks a model to decide eligibility, never deletes an issuer and never
extends a filing deadline without a validated notice (F §1).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.app_views import CatalogueSearch, IssuerProfile, Page
from cii.contracts.availability import (
    AvailabilityBatchSummary,
    AvailabilityResult,
    AvailabilityScope,
    LateFilingNoticeRecord,
)
from cii.contracts.ids import CIK
from cii.contracts.issuer import (
    CatalogueEntry,
    DiscoveryRunSummary,
    DiscoverySource,
    EligibilityDecision,
    IssuerMention,
    IssuerSnapshot,
    ManualDecisionCommand,
    RegistrantMention,
    ReviewImportSummary,
)


@runtime_checkable
class DiscoveryService(Protocol):
    def run_discovery(
        self, source: DiscoverySource, *, dry_run: bool = False
    ) -> DiscoveryRunSummary: ...

    def refresh_issuer(
        self, cik: CIK, *, history_since: date | None = None, max_age: timedelta | None = None
    ) -> IssuerSnapshot: ...

    def nominate(self, cik: CIK, rationale: str, reviewer: str) -> IssuerSnapshot: ...


@runtime_checkable
class EligibilityService(Protocol):
    def evaluate(
        self, issuer_id: UUID, *, rules_version: str | None = None
    ) -> EligibilityDecision | None: ...

    def record_manual_decision(self, cmd: ManualDecisionCommand) -> EligibilityDecision: ...

    def export_review_queue(self, out_path: Path, *, include_spot_check: bool = True) -> int: ...

    def import_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary: ...


@runtime_checkable
class AvailabilityService(Protocol):
    def evaluate(
        self,
        issuer_id: UUID,
        *,
        check_time: datetime | None = None,
        download_test: bool = True,
    ) -> AvailabilityResult: ...

    def refresh_batch(self, scope: AvailabilityScope) -> AvailabilityBatchSummary: ...

    def latest(self, issuer_id: UUID) -> AvailabilityResult | None:
        """The latest stored availability run of the issuer, or ``None`` if none exists."""
        ...

    def assess_late_notice(self, nt_filing_id: UUID) -> LateFilingNoticeRecord: ...

    def export_nt_review_queue(self, out_path: Path) -> int: ...

    def import_nt_reviews(self, csv_path: Path, reviewer: str) -> ReviewImportSummary: ...


@runtime_checkable
class RegistrantDirectory(Protocol):
    """SEC registrants outside the CII catalogue named in a question (2026-12-02).

    Deterministic name and ticker matching over SEC's registrant list; never a model call, never a
    request to SEC. Used to answer "outside CII's scope" instead of treating "What was Apple's revenue?"
    as an industry-wide question.
    """

    def find(self, text: str) -> list[RegistrantMention]:
        """Registrants named in ``text`` that the catalogue does not hold, longest name first per span."""
        ...


@runtime_checkable
class CatalogueQuery(Protocol):
    """Read side used by the facades and the agent tools."""

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]: ...

    def get_entry(self, ref: UUID | CIK) -> CatalogueEntry: ...

    def get_profile(self, ref: UUID | CIK) -> IssuerProfile: ...

    def resolve_mentions(self, text: str, within: list[UUID]) -> list[IssuerMention]:
        """Deterministic alias matching; never a model call.

        ``within=[]`` matches the catalogued issuers that still report to the SEC (not the
        deregistered, inactive or never-periodic ones); a non-empty ``within`` matches exactly those.
        """
        ...

    def research_ready_scope(
        self, selected: Sequence[UUID], *, limit: int = 12
    ) -> list[CatalogueEntry]:
        """Research-ready issuers in the owner-approved order (ADR-0017 D-04), at most ``limit``:
        user-selected issuers first in the user's order, then the remaining research-ready
        issuers by most recent qualifying filing date, ties broken by CIK ascending."""
        ...

    def discovered_count(self) -> int:
        """Issuers the catalogue holds from discovery (census, seed or nomination), whatever their
        SEC status and classification. The first step of the company funnel."""
        ...

    def research_ready_entries(self) -> list[CatalogueEntry]:
        """Every research-ready issuer (no cap), most recent qualifying filing first, ties by
        CIK ascending. Used to choose an industry scope when there are more than the cap."""
        ...

    def research_ready_companies(self) -> dict[UUID, UUID]:
        """Each research-ready issuer and the research-ready issuer that represents its company.

        Issuers are one company only on confirmed evidence (``cii.catalogue.companies``): filers of
        the same 10-K, an approved relationship, or a confirmed same-company record; never on names.
        An issuer that maps to itself stands alone or represents its company."""
        ...


__all__ = [
    "AvailabilityService",
    "CatalogueQuery",
    "DiscoveryService",
    "EligibilityService",
    "RegistrantDirectory",
]
