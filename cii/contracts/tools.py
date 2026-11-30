"""Tool contracts (F §4.8, F §5; I §4.3).

Seven tools. Their args and result models are, per F §5:

=========================  ==========================  ==========================
Tool                       Args                        Result
=========================  ==========================  ==========================
``catalogue_lookup``       ``CatalogueLookupArgs``     ``CatalogueLookupResult``
``filing_registry_lookup`` ``FilingLookupArgs``        ``FilingLookupResult``
``hybrid_retrieve``        ``RetrievalRequest``        ``RetrievalResult``
``financial_fact_lookup``  ``FactLookupArgs``          ``FactSelection``
``calculate_metric``       ``CalculationRequest``      ``CalculationResult``
``compare_metrics``        ``ComparisonRequest``       ``ComparisonResult``
``validate_citations``     ``CitationValidationArgs``  ``CitationReport``
=========================  ==========================  ==========================

The ``Planner*Args`` models are the simplified argument schemas the planner model fills in
(I §4.3): CIKs instead of issuer IDs, no session filters. The executor converts them into the
tool args above; ``PlanStep.args`` is validated against ``PLANNER_ARG_MODELS[tool]``.
"""

from __future__ import annotations

from datetime import date
from typing import Final, Literal
from uuid import UUID

from pydantic import Field, model_validator

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.calc import (
    CalculationRequest,
    CalculationResult,
    ComparisonRequest,
    ComparisonResult,
)
from cii.contracts.citations import CitationReport, DraftAnswer
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import ErrorCode, FactSelectionPolicy, FormFamily, ToolName
from cii.contracts.facts import FactSelection, PeriodSpec
from cii.contracts.filing import Filing
from cii.contracts.ids import CIK
from cii.contracts.issuer import CatalogueEntry
from cii.contracts.retrieval import EvidenceItem, RetrievalRequest, RetrievalResult

# F §5 "Timeout" column, in seconds.
TOOL_TIMEOUT_S: Final[dict[ToolName, float]] = {
    ToolName.catalogue_lookup: 3.0,
    ToolName.filing_registry_lookup: 3.0,
    ToolName.hybrid_retrieve: 10.0,
    ToolName.financial_fact_lookup: 3.0,
    ToolName.calculate_metric: 5.0,
    ToolName.compare_metrics: 10.0,
    ToolName.validate_citations: 3.0,
}


class ToolError(ContractModel):
    code: ErrorCode
    message: str = Field(max_length=300)
    retryable: bool
    details: dict[str, JsonScalar] = Field(default_factory=dict)  # F §4.8: `= {}`


class ToolRequest[A](ContractModel):
    tool: ToolName
    # s1-s6 plan steps, s{n}r the single retry of step n, b1 the broadened retrieval, c1-c2 critic
    # validation. Executor dispatches (s*, s*r, b1) count toward max_tool_calls = 8; critic calls
    # (c*) do not.
    call_id: str = Field(pattern=r"^(s[1-6]r?|b1|c[1-2])$")
    args: A
    timeout_s: float = Field(gt=0, le=30)


class ToolResponse[R](ContractModel):
    tool: ToolName
    call_id: str
    status: Literal["ok", "partial", "error"]
    data: R | None
    error: ToolError | None
    warnings: list[DataWarning]
    duration_ms: int
    tool_version: str

    @model_validator(mode="after")
    def _error_matches_status(self) -> ToolResponse[R]:
        if (self.status == "error") != (self.error is not None and self.data is None):
            raise ValueError("status is error exactly when error is set and data is None")
        return self


# --- Tool args and results (F §5) ------------------------------------------------------------


class CatalogueLookupArgs(ContractModel):
    issuer_ids: list[UUID] | None = Field(None, min_length=1, max_length=12)
    name_query: str | None = Field(None, max_length=100)
    include_availability: bool = True


class CatalogueLookupResult(ContractModel):
    entries: list[CatalogueEntry]


class FilingLookupArgs(ContractModel):
    issuer_ids: list[UUID] = Field(min_length=1, max_length=5)
    form_families: list[FormFamily] = Field(
        default_factory=lambda: [FormFamily.form_10k, FormFamily.form_10q]
    )
    filing_date_from: date | None = None
    filing_date_to: date | None = None
    report_period_from: date | None = None
    report_period_to: date | None = None
    latest_n: int = Field(4, ge=1, le=12)
    only_indexed: bool = True


class FilingLookupResult(ContractModel):
    filings: list[Filing]


class FactLookupArgs(ContractModel):
    """``{issuer_id, concept_group | taxonomy_tag, period, policy}``: exactly one concept key."""

    issuer_id: UUID
    concept_group: str | None = None
    taxonomy_tag: str | None = None  # 'taxonomy:tag', e.g. 'us-gaap:Revenues'
    period: PeriodSpec
    policy: FactSelectionPolicy | None = None

    @model_validator(mode="after")
    def _exactly_one_concept_key(self) -> FactLookupArgs:
        if (self.concept_group is None) == (self.taxonomy_tag is None):
            raise ValueError("exactly one of concept_group and taxonomy_tag must be set")
        return self


class CitationValidationArgs(ContractModel):
    draft: DraftAnswer
    evidence: list[EvidenceItem]
    calculations: list[CalculationResult]
    scope_issuer_ids: list[UUID]


# --- Planner argument schemas (I §4.3) -------------------------------------------------------

PlannerFormFamily = Literal["10-K", "10-Q", "8-K"]


class PlannerCatalogueLookupArgs(ContractModel):
    issuer_ciks: list[CIK]
    include_availability: bool


class PlannerFilingLookupArgs(ContractModel):
    issuer_ciks: list[CIK]
    form_families: list[PlannerFormFamily]
    latest_n: int = Field(ge=1, le=12)


class PlannerRetrieveArgs(ContractModel):
    query_text: str = Field(min_length=1, max_length=300)
    issuer_ciks: list[CIK]
    section_codes: list[str] | None = None
    form_families: list[PlannerFormFamily] | None = None
    fiscal_years: list[int] | None = None


class PlannerFactLookupArgs(ContractModel):
    issuer_cik: CIK
    concept_group: str
    period: PeriodSpec


class PlannerCalculateArgs(ContractModel):
    metric_id: str  # checked against the metric catalogue when the plan is validated
    issuer_cik: CIK
    period: PeriodSpec


class PlannerCompareArgs(ContractModel):
    metric_ids: list[str]
    issuer_ciks: list[CIK] = Field(min_length=2, max_length=5)
    period: PeriodSpec


# Planner-visible tools are the first six (F §5); validate_citations is critic-only.
PLANNER_ARG_MODELS: Final[dict[ToolName, type[ContractModel]]] = {
    ToolName.catalogue_lookup: PlannerCatalogueLookupArgs,
    ToolName.filing_registry_lookup: PlannerFilingLookupArgs,
    ToolName.hybrid_retrieve: PlannerRetrieveArgs,
    ToolName.financial_fact_lookup: PlannerFactLookupArgs,
    ToolName.calculate_metric: PlannerCalculateArgs,
    ToolName.compare_metrics: PlannerCompareArgs,
}

TOOL_ARG_MODELS: Final[dict[ToolName, type[ContractModel]]] = {
    ToolName.catalogue_lookup: CatalogueLookupArgs,
    ToolName.filing_registry_lookup: FilingLookupArgs,
    ToolName.hybrid_retrieve: RetrievalRequest,
    ToolName.financial_fact_lookup: FactLookupArgs,
    ToolName.calculate_metric: CalculationRequest,
    ToolName.compare_metrics: ComparisonRequest,
    ToolName.validate_citations: CitationValidationArgs,
}

TOOL_RESULT_MODELS: Final[dict[ToolName, type[ContractModel]]] = {
    ToolName.catalogue_lookup: CatalogueLookupResult,
    ToolName.filing_registry_lookup: FilingLookupResult,
    ToolName.hybrid_retrieve: RetrievalResult,
    ToolName.financial_fact_lookup: FactSelection,
    ToolName.calculate_metric: CalculationResult,
    ToolName.compare_metrics: ComparisonResult,
    ToolName.validate_citations: CitationReport,
}

__all__ = [
    "PLANNER_ARG_MODELS",
    "TOOL_ARG_MODELS",
    "TOOL_RESULT_MODELS",
    "TOOL_TIMEOUT_S",
    "CatalogueLookupArgs",
    "CatalogueLookupResult",
    "CitationValidationArgs",
    "FactLookupArgs",
    "FilingLookupArgs",
    "FilingLookupResult",
    "PlannerCalculateArgs",
    "PlannerCatalogueLookupArgs",
    "PlannerCompareArgs",
    "PlannerFactLookupArgs",
    "PlannerFilingLookupArgs",
    "PlannerFormFamily",
    "PlannerRetrieveArgs",
    "ToolError",
    "ToolRequest",
    "ToolResponse",
]
