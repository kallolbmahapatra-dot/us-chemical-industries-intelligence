"""Deterministic financial-analysis models: the metric catalogue, single-issuer series and multi-issuer comparison.

All values are produced by the backend's deterministic finance engine and carry the filing they came from. The
UI formats and charts these values; it never computes, rounds-for-storage, converts or fills in a financial
figure (a ``not_computable`` cell stays empty and shows its reason).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, model_validator

from .common import (
    CIK,
    Accession,
    ApiModel,
    DataWarning,
    DecimalStr,
    Envelope,
    FormCode,
    PeriodRef,
    RequestModel,
)

MetricCategory = Literal[
    "size",
    "growth",
    "profitability",
    "margins",
    "leverage",
    "liquidity",
    "cash_flow",
    "capital_intensity",
    "returns",
]
MetricUnit = Literal["usd", "percent", "ratio", "multiple", "days", "shares", "pure"]


class MetricDef(ApiModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    label: str = Field(max_length=80)
    category: MetricCategory
    unit: MetricUnit
    definition: str = Field(max_length=400)
    formula: str = Field(max_length=300)
    non_equivalence_note: str | None = Field(
        default=None, max_length=300, description="Why this figure differs from an issuer's own non-GAAP figure."
    )


class MetricCatalogue(ApiModel):
    metrics: list[MetricDef]


class MetricCatalogueResponse(Envelope):
    data: MetricCatalogue


class PeriodSelector(RequestModel):
    basis: Literal["latest_fy", "fiscal_year", "latest_quarter", "as_of"] = "latest_fy"
    fiscal_year: int | None = Field(default=None, ge=1990, le=2100)
    as_of: date | None = None

    @model_validator(mode="after")
    def _basis_fields(self) -> PeriodSelector:
        if self.basis == "fiscal_year" and self.fiscal_year is None:
            raise ValueError("basis 'fiscal_year' needs fiscal_year")
        if self.basis == "as_of" and self.as_of is None:
            raise ValueError("basis 'as_of' needs as_of")
        return self


class FactSource(ApiModel):
    """The filing a figure came from — every metric cell cites at least one (or says why it cannot)."""

    cik: CIK
    accession: Accession
    form: FormCode
    filing_date: date
    concept: str = Field(max_length=120, description="XBRL element or 'derived'.")
    sec_document_url: str | None = Field(default=None, max_length=500)
    sec_index_url: str | None = Field(default=None, max_length=500)


class MetricCell(ApiModel):
    cik: CIK
    metric_id: str
    status: Literal["ok", "ok_with_warnings", "not_computable", "not_meaningful", "conflict"]
    value: DecimalStr | None = None
    unit: MetricUnit | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$", description="ISO 4217, for 'usd' values.")
    period: PeriodRef | None = None
    sources: list[FactSource] = Field(default_factory=list)
    warnings: list[DataWarning] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=300, description="Why a cell is empty.")
    calculation_id: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _consistent(self) -> MetricCell:
        computed = self.status in ("ok", "ok_with_warnings")
        if computed:
            if self.value is None or self.unit is None or self.period is None:
                raise ValueError("a computed cell needs value, unit and period")
            if not self.sources:
                raise ValueError("a computed cell must cite at least one source filing")
        elif self.value is not None:
            raise ValueError("a cell that is not computable must not carry a value")
        return self


# ---------------------------------------------------------------------------------------- comparison


class ComparisonRequest(RequestModel):
    ciks: list[CIK] = Field(
        min_length=2,
        max_length=5,
        description="2 to 5 issuers (Capabilities.max_selected_issuers). 1.1.0 documented 12; the backend has always "
        "enforced 5, and 1.2.0 states the enforced limit.",
    )
    metric_ids: list[str] = Field(min_length=1, max_length=30)
    period: PeriodSelector = Field(default_factory=PeriodSelector)

    @model_validator(mode="after")
    def _distinct(self) -> ComparisonRequest:
        if len(set(self.ciks)) != len(self.ciks):
            raise ValueError("ciks must not repeat an issuer")
        return self


class ComparisonColumn(ApiModel):
    cik: CIK
    name: str = Field(max_length=200)
    ticker: str | None = None
    fiscal_year_end: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    period_end: date | None = Field(default=None, description="Period end the backend resolved for this issuer.")


class Consistency(ApiModel):
    periods_aligned: bool
    units_consistent: bool
    currency_consistent: bool
    comparable: bool = Field(
        description="False when periods, units or currencies differ enough that a side-by-side reading misleads."
    )
    notes: list[DataWarning] = Field(default_factory=list)


class ComparisonResult(ApiModel):
    metrics: list[MetricDef]
    columns: list[ComparisonColumn]
    cells: list[MetricCell]
    consistency: Consistency


class ComparisonResponse(Envelope):
    data: ComparisonResult


# ---------------------------------------------------------------------------------------- series


class SeriesRequest(RequestModel):
    cik: CIK
    metric_ids: list[str] = Field(min_length=1, max_length=30)
    frequency: Literal["annual", "quarterly"] = "annual"
    periods: int = Field(default=5, ge=2, le=12)


class SeriesPoint(ApiModel):
    period: PeriodRef
    status: Literal["ok", "ok_with_warnings", "not_computable", "not_meaningful", "conflict"]
    value: DecimalStr | None = None
    unit: MetricUnit | None = None
    sources: list[FactSource] = Field(default_factory=list)
    warnings: list[DataWarning] = Field(default_factory=list)
    reason: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _consistent(self) -> SeriesPoint:
        computed = self.status in ("ok", "ok_with_warnings")
        if computed and (self.value is None or self.unit is None or not self.sources):
            raise ValueError("a computed point needs value, unit and at least one source")
        if not computed and self.value is not None:
            raise ValueError("a point that is not computable must not carry a value")
        return self


class MetricSeries(ApiModel):
    metric: MetricDef
    points: list[SeriesPoint]


class FinancialSeries(ApiModel):
    cik: CIK
    issuer_name: str = Field(max_length=200)
    frequency: Literal["annual", "quarterly"]
    series: list[MetricSeries]
    notes: list[DataWarning] = Field(default_factory=list)


class FinancialSeriesResponse(Envelope):
    data: FinancialSeries
