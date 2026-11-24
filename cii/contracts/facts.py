"""Financial facts and period specifications (F §4.5)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from cii.contracts.enums import FactSourceKind, FactStatus, PeriodType
from cii.contracts.ids import CIK, Accession, ContractModel, Sha256


class FinancialFact(ContractModel):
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


class PeriodSpec(ContractModel):
    kind: Literal["latest_fy", "fiscal_year", "latest_quarter", "fiscal_quarter", "latest_instant", "as_of"]
    fiscal_year: int | None = None
    fiscal_quarter: Literal[1, 2, 3] | None = None
    as_of: date | None = None
