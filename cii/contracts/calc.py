"""Calculation contracts (F §4.5)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.agent import DataWarning
from cii.contracts.enums import CalcStatus, FactSelectionPolicy, PeriodBasis
from cii.contracts.facts import FinancialFact, PeriodSpec
from cii.contracts.filing import FilingRef
from cii.contracts.ids import ArchiveUrl, ContractModel, Sha256


class CalculationRequest(ContractModel):
    metric_id: str
    issuer_id: UUID
    period: PeriodSpec
    selection_policy: FactSelectionPolicy | None = None  # None → metric default
    params: dict[str, str] = Field(default_factory=dict)


class CalcInput(ContractModel):
    role: str
    concept_group: str | None
    fact: FinancialFact | None
    input_metric_id: str | None = None
    input_calc_key: Sha256 | None = None
    candidates_considered: int
    selection_reason: str
    sec_filing_url: ArchiveUrl | None

    @model_validator(mode="after")
    def _exactly_one_binding(self) -> CalcInput:
        if (self.concept_group is None) == (self.input_metric_id is None):
            raise ValueError("exactly one of concept_group / input_metric_id must be set")
        return self


class CalcStep(ContractModel):
    op: Literal["add", "sub", "mul", "div", "neg", "avg", "const", "identity", "rule"]
    operands: list[str]
    result: Decimal | None
    rule_name: str | None = None


class RoundingRule(ContractModel):
    display: Literal["percent", "currency_millions", "ratio", "currency"]
    decimals: int
    mode: Literal["ROUND_HALF_UP"]


class CalculationTrace(ContractModel):
    metric_id: str
    formula_version: str
    definition_hash: Sha256
    engine_version: str
    period_label: str
    period_start: date | None
    period_end: date
    selection_policy: FactSelectionPolicy
    inputs: list[CalcInput]
    steps: list[CalcStep]
    raw_value: Decimal | None
    rounding: RoundingRule
    display_value: str | None
    warnings: list[DataWarning]
    computed_at: datetime


class CalculationResult(ContractModel):
    calc_id: UUID
    calc_key: Sha256
    metric_id: str
    issuer_id: UUID
    period_basis: PeriodBasis
    period_label: str
    value: Decimal | None
    unit: str | None
    status: CalcStatus
    warnings: list[DataWarning]
    trace: CalculationTrace
    citations: list[FilingRef]


class ComparisonRequest(ContractModel):
    metric_ids: list[str] = Field(min_length=1, max_length=6)
    issuer_ids: list[UUID] = Field(min_length=2, max_length=5)
    period: PeriodSpec
    alignment: Literal["same_fiscal_year_label", "latest_each"] = "same_fiscal_year_label"


class ComparisonResult(ContractModel):
    cells: list[CalculationResult]
    alignment_notes: list[str]
    non_comparability: list[DataWarning]
