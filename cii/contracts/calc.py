"""Calculation contracts and the metric definition contract (F §4.5, F §2.6; H §11; E §3.7).

``MetricDefinition`` validates the entries of ``specs/metric_catalogue.v1.0.yaml`` (H §11.1);
``MetricCatalogueSpec`` is that file as a document. Financial numbers are ``Decimal``; binary
floats never appear (conventions §5).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.data_warning import DataWarning
from cii.contracts.enums import CalcStatus, ErrorCode, FactSelectionPolicy, PeriodBasis, WarningCode
from cii.contracts.facts import FinancialFact, PeriodSpec
from cii.contracts.filing import FilingRef
from cii.contracts.ids import ArchiveUrl, Sha256

ExpressionOp = Literal["add", "sub", "mul", "div", "neg", "avg", "const", "identity", "rule"]
DisplayForm = Literal["percent", "currency_millions", "ratio", "currency"]

_VALUE_STATUSES = (CalcStatus.ok, CalcStatus.ok_with_warnings)


class CalculationRequest(ContractModel):
    metric_id: str
    issuer_id: UUID
    period: PeriodSpec
    selection_policy: FactSelectionPolicy | None = None  # None -> metric default
    params: dict[str, str] = Field(default_factory=dict)  # F §4.5: `= {}`


class CalcInput(ContractModel):
    role: str
    concept_group: str | None  # set when the input is bound to a concept group
    fact: FinancialFact | None  # selected fact (None if missing)
    # set when the input is another metric's output (e.g. total_debt_v1)
    input_metric_id: str | None = None
    input_calc_key: Sha256 | None = None
    candidates_considered: int
    selection_reason: str
    sec_filing_url: ArchiveUrl | None

    @model_validator(mode="after")
    def _exactly_one_binding(self) -> CalcInput:
        if (self.concept_group is None) == (self.input_metric_id is None):
            raise ValueError("exactly one of concept_group and input_metric_id must be set")
        return self


class CalcStep(ContractModel):
    op: ExpressionOp
    operands: list[str]
    result: Decimal | None
    rule_name: str | None = None  # e.g. 'debt_v1_rule' when op == 'rule'


class RoundingRule(ContractModel):
    display: DisplayForm
    decimals: int
    mode: Literal["ROUND_HALF_UP"]


class CalculationTrace(ContractModel):
    """``calculation_result.trace`` (H §11.6)."""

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
    computed_at: AwareDatetime
    # Contract 2.2.0: why a result has no value (conventions §3.7 CALC_* / FACTS_* codes).
    # Stored with the trace so that persisted rows keep their reasons (H §11.3).
    reasons: list[ErrorCode] = Field(default_factory=list)

    @model_validator(mode="after")
    def _reasons_are_calculation_codes(self) -> CalculationTrace:
        _check_reason_codes(self.reasons)
        return self


_REASON_PREFIXES = ("CALC_", "FACTS_")
_REASON_REQUIRED = frozenset(
    {CalcStatus.not_computable, CalcStatus.not_meaningful, CalcStatus.conflict}
)


def _check_reason_codes(reasons: list[ErrorCode]) -> None:
    if any(not reason.value.startswith(_REASON_PREFIXES) for reason in reasons):
        raise ValueError("calculation reasons must be CALC_* or FACTS_* error codes")
    if len(set(reasons)) != len(reasons):
        raise ValueError("calculation reasons must not repeat")


class CalculationResult(ContractModel):
    """Row of ``calculation_result`` (E §3.7)."""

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
    # Contract 2.2.0: the reason codes of a result without a value. A metric that cannot be
    # computed is reported with its reasons and never with an estimated value (H §11.3).
    reasons: list[ErrorCode] = Field(default_factory=list)

    @model_validator(mode="after")
    def _value_only_when_computed(self) -> CalculationResult:
        # DDL: CHECK ((status IN ('ok','ok_with_warnings')) = (value IS NOT NULL)).
        if (self.status in _VALUE_STATUSES) != (self.value is not None):
            raise ValueError("value is set exactly when status is ok or ok_with_warnings")
        _check_reason_codes(self.reasons)
        if self.reasons != self.trace.reasons:
            raise ValueError("reasons must equal the reasons recorded in the trace")
        if self.status is CalcStatus.ok and self.reasons:
            raise ValueError("a result with status ok has no reasons")
        if self.status in _REASON_REQUIRED and not self.reasons:
            raise ValueError("a result without a value must state at least one reason")
        return self


class ComparisonRequest(ContractModel):
    metric_ids: list[str] = Field(min_length=1, max_length=6)
    issuer_ids: list[UUID] = Field(min_length=2, max_length=5)
    period: PeriodSpec
    alignment: Literal["same_fiscal_year_label", "latest_each"] = "same_fiscal_year_label"


class ComparisonResult(ContractModel):
    cells: list[CalculationResult]
    alignment_notes: list[str]
    non_comparability: list[DataWarning]


# --- Metric definition contract (H §11.1; specs/metric_catalogue.v1.0.yaml) ------------------


class MetricInput(ContractModel):
    """One input: a concept group (``group``) or another metric's output (``metric``)."""

    role: str
    group: str | None = None
    metric: str | None = None
    period: str  # fy(t), fy(t-1), q(t), q(t-4), inst(fy_end t), inst(fy_end t-1), inst(latest)
    optional: bool = False

    @model_validator(mode="after")
    def _exactly_one_source(self) -> MetricInput:
        if (self.group is None) == (self.metric is None):
            raise ValueError("an input references exactly one of group and metric")
        return self


class ExpressionNode(ContractModel):
    """A node of the expression tree; an operand is an input role or a nested node.

    ``const`` carries ``value`` and no operands; ``rule`` carries the ``name`` of a deterministic
    rule implemented in code and no operands; every other operator carries ``args``.
    """

    op: ExpressionOp
    args: list[ExpressionNode | str] = Field(default_factory=list)
    value: Decimal | None = None
    name: str | None = None

    @model_validator(mode="after")
    def _shape_matches_operator(self) -> ExpressionNode:
        if (self.value is not None) != (self.op == "const"):
            raise ValueError("value is set exactly for op const")
        if (self.name is not None) != (self.op == "rule"):
            raise ValueError("name is set exactly for op rule")
        if bool(self.args) == (self.op in ("const", "rule")):
            raise ValueError("const and rule take no args; every other operator needs args")
        return self


class MetricCompanion(ContractModel):
    prior_period: str
    change_unit: str


class MetricCrossCheck(ContractModel):
    group: str
    tolerance_ratio: Decimal
    warning: WarningCode


class MetricOutput(ContractModel):
    unit: str
    display: DisplayForm
    decimals: int = Field(ge=0)


class MetricDefinition(ContractModel):
    """One entry of ``metrics`` in the metric catalogue (H §11.1).

    ``default_policy`` and ``missing_data`` are optional per-metric overrides of the catalogue
    ``defaults``. ``warnings_on``, ``always_warn`` and ``sign_convention`` are not listed in
    H §11.1 but are present in the normative YAML, so they are part of the contract.
    """

    id: str
    name: str
    formula_version: str
    basis: PeriodBasis
    definition: str
    inputs: list[MetricInput] = Field(min_length=1)
    expression: ExpressionNode
    companion: MetricCompanion | None = None
    cross_checks: list[MetricCrossCheck] = Field(default_factory=list)
    output: MetricOutput
    constraints: list[str] = Field(default_factory=list)
    not_equivalent_to: list[str] = Field(default_factory=list)
    eval_cases: list[str] = Field(default_factory=list)
    default_policy: FactSelectionPolicy | None = None
    missing_data: CalcStatus | None = None
    warnings_on: list[WarningCode] = Field(default_factory=list)
    always_warn: list[WarningCode] = Field(default_factory=list)
    sign_convention: str | None = None

    @model_validator(mode="after")
    def _roles_are_unique(self) -> MetricDefinition:
        roles = [item.role for item in self.inputs]
        if len(set(roles)) != len(roles):
            raise ValueError("input roles must be unique within a metric")
        return self


class MetricDefaults(ContractModel):
    """Catalogue-level ``defaults`` (H §11.1)."""

    fy_policy: FactSelectionPolicy
    q_policy: FactSelectionPolicy
    instant_policy: FactSelectionPolicy
    missing_data: CalcStatus


class MetricCatalogueSpec(ContractModel):
    """``specs/metric_catalogue.v1.0.yaml`` as a document."""

    version: str
    status: str
    engine_contract: str
    defaults: MetricDefaults
    metrics: list[MetricDefinition]
    keyword_map: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _metric_ids_are_unique(self) -> MetricCatalogueSpec:
        ids = [metric.id for metric in self.metrics]
        if len(set(ids)) != len(ids):
            raise ValueError("metric ids must be unique")
        return self


__all__ = [
    "CalcInput",
    "CalcStep",
    "CalculationRequest",
    "CalculationResult",
    "CalculationTrace",
    "ComparisonRequest",
    "ComparisonResult",
    "DisplayForm",
    "ExpressionNode",
    "ExpressionOp",
    "MetricCatalogueSpec",
    "MetricCompanion",
    "MetricCrossCheck",
    "MetricDefaults",
    "MetricDefinition",
    "MetricInput",
    "MetricOutput",
    "RoundingRule",
]
