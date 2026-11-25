"""Financial facts, periods and concept groups (F §4.5, F §2.5; H §10; E §3.7).

``ConceptCoverage`` (F §4.4) is defined here rather than in ``availability`` because it is the
output of ``FactService.coverage`` and is embedded in ``CatalogueEntry``; ``availability`` and
``issuer`` re-export it.

Models F references without defining them (``ResolvedPeriod``, ``FiscalPeriodRef``,
``FactQuery``, ``FactLoadSummary``, ``ConceptProjection``, ``ConceptGroups``) carry the minimum
fields their signatures, H §10 and the DDL imply.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import (
    FactSelectionPolicy,
    FactSourceKind,
    FactStatus,
    PeriodBasis,
    PeriodType,
)
from cii.contracts.ids import CIK, Accession, Sha256


class FinancialFact(ContractModel):
    """Row of ``financial_fact`` (E §3.7)."""

    fact_id: UUID
    issuer_id: UUID
    cik: CIK
    taxonomy: str
    tag: str
    is_custom_taxonomy: bool
    unit: str
    value_numeric: Decimal
    decimals: str | None
    period_type: PeriodType
    period_start: date | None
    period_end: date
    duration_days: int | None
    reported_fiscal_year: int | None
    reported_fiscal_period: str | None
    form: str
    filed_date: date
    accession_number: Accession
    filing_id: UUID | None
    frame: str | None
    dimensions: dict[str, str]
    dims_hash: Sha256
    source_kind: FactSourceKind
    source_artifact_id: UUID
    extraction_version: str
    status: FactStatus

    @model_validator(mode="after")
    def _period_shape(self) -> FinancialFact:
        # DDL ck_period_shape and the generated column duration_days (conventions §4).
        if self.period_type is PeriodType.instant:
            if self.period_start is not None or self.duration_days is not None:
                raise ValueError("an instant fact has no period_start and no duration_days")
            return self
        if self.period_start is None or self.period_end < self.period_start:
            raise ValueError("a duration fact needs period_start <= period_end")
        if self.duration_days != (self.period_end - self.period_start).days + 1:
            raise ValueError("duration_days must equal period_end - period_start + 1")
        return self


class ConceptCoverage(ContractModel):
    """F §4.4; one element of ``availability_run.core_concept_coverage``."""

    group: str
    present: bool
    tag: str | None
    unit: str | None
    period_start: date | None
    period_end: date | None
    accession_number: Accession | None
    note: str | None


class PeriodSpec(ContractModel):
    kind: Literal[
        "latest_fy", "fiscal_year", "latest_quarter", "fiscal_quarter", "latest_instant", "as_of"
    ]
    # latest_instant = latest balance-sheet date among the latest 10-Q and 10-K ('inst(latest)')
    fiscal_year: int | None = None
    fiscal_quarter: Literal[1, 2, 3] | None = None
    as_of: date | None = None


class ResolvedPeriod(ContractModel):
    """Result of ``PeriodResolver.resolve`` (H §10.5): concrete dates and the basis filing.

    Not defined in F. Fields: the basis and label that ``CalculationResult`` reports, the dates
    that ``CalculationTrace`` reports, and the basis filing that the report-basis selection
    policies need (H §10.6).
    """

    basis: PeriodBasis
    period_label: str
    period_start: date | None  # None for an instant
    period_end: date
    basis_accession: Accession | None = None


class FiscalPeriodRef(ContractModel):
    """The period ``FactService.coverage`` checks: that of the latest periodic report (G §5).

    Not defined in F.
    """

    basis: PeriodBasis
    period_end: date
    accession_number: Accession | None = None


class FactSelectionRequest(ContractModel):
    issuer_id: UUID
    concept_group: str
    period: ResolvedPeriod
    policy: FactSelectionPolicy
    basis_accession: Accession | None = None


class FactSelection(ContractModel):
    selected: FinancialFact | None
    candidates: list[FinancialFact]
    reason: Literal[
        "basis_filing", "tag_precedence", "latest_filed", "earliest_filed", "missing", "conflict"
    ]
    warnings: list[DataWarning]


class FactQuery(ContractModel):
    """Filter of ``FactService.query`` over ``financial_fact`` (not defined in F).

    The fields are the columns of ``ix_fact_lookup`` and ``ix_fact_accn`` (E §3.7).
    """

    issuer_id: UUID
    taxonomy: str | None = None
    tags: list[str] = Field(default_factory=list)  # empty = every tag
    unit: str | None = None
    period_type: PeriodType | None = None
    period_end_from: date | None = None
    period_end_to: date | None = None
    accession_number: Accession | None = None
    status: FactStatus | None = FactStatus.active  # None = every status


class FactLoadSummary(ContractModel):
    """Result of ``FactService.load_companyfacts`` (H §10.3 projection; not defined in F)."""

    issuer_id: UUID
    source_artifact_id: UUID
    extraction_version: str
    inserted: int = Field(ge=0)
    refreshed: int = Field(ge=0)  # natural key already present: last_seen_at/source updated
    conflicted: int = Field(ge=0)  # value changed under the same natural key


class ConceptProjection(ContractModel):
    """The ``taxonomy -> tags`` set projected from Company Facts (H §10.3; not defined in F)."""

    version: str
    tags: dict[str, list[str]]


class ConceptGroup(ContractModel):
    """One entry of ``groups`` in ``specs/concept_groups.v1.0.yaml`` (H §10.4)."""

    period_type: PeriodType
    unit: str
    precedence: list[str] = Field(min_length=1)
    variants: list[str] = Field(default_factory=list)  # only with CONCEPT_VARIANT_USED


class CoverFact(ContractModel):
    """One entry of ``cover_facts`` in the concept-group spec (dei facts, A-16)."""

    taxonomy: str
    tag: str
    unit: str
    period_type: PeriodType


class ConceptGroups(ContractModel):
    """``specs/concept_groups.v1.0.yaml`` as a document."""

    version: str
    status: str
    default_taxonomy: str
    dimensionless_only: bool
    groups: dict[str, ConceptGroup]
    cover_facts: list[CoverFact] = Field(default_factory=list)


__all__ = [
    "ConceptCoverage",
    "ConceptGroup",
    "ConceptGroups",
    "ConceptProjection",
    "CoverFact",
    "FactLoadSummary",
    "FactQuery",
    "FactSelection",
    "FactSelectionRequest",
    "FinancialFact",
    "FiscalPeriodRef",
    "PeriodSpec",
    "ResolvedPeriod",
]
