"""Request and response models of the HTTP API v1 that are not domain contracts.

Domain shapes (catalogue entries, issuer profiles, availability results, filings, calculation
results, answers, progress events) are the ``cii.contracts`` models themselves, so the API and an
in-process UI share one definition. The models here wrap them or describe HTTP-only payloads
(session opening, research run state). Every request model forbids unknown fields.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cii.contracts.agent import (
    QUESTION_MAX_CHARS,
    SELECTION_MAX_ISSUERS,
    AnswerEnvelope,
    QueryFilters,
)
from cii.contracts.app_views import ProgressEvent, SessionState
from cii.contracts.calc import CalculationResult
from cii.contracts.enums import FactSelectionPolicy
from cii.contracts.facts import PeriodSpec
from cii.contracts.ids import CIK
from cii.contracts.issuer import IssuerRef

MAX_METRICS_PER_REQUEST = 12


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Response(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AdvisoryStatement(_Response):
    id: str
    text: str


class AdvisoryDocument(_Response):
    version: str
    status: str = Field(description="'draft' until the owner approves the text.")
    title: str
    summary: str
    statements: list[AdvisoryStatement]
    acceptance_label: str
    verification: dict[str, bool] = Field(
        description="Facts the owner must verify before public release; all false while draft."
    )


class OpenSessionRequest(_Request):
    advisory_version: str = Field(min_length=1, max_length=40)
    accept_data_handling: bool = Field(
        description="Must be true: explicit acceptance of the visitor advisory (ADR-0017 D-01)."
    )


class OpenedSession(_Response):
    session_token: str = Field(
        description="Send as the X-CII-Session header. Shown once; the server keeps only a keyed hash."
    )
    expires_at: datetime
    session: SessionState


class SelectionRequest(_Request):
    issuer_ciks: list[CIK] = Field(default_factory=list, max_length=SELECTION_MAX_ISSUERS)
    filters: QueryFilters = Field(default_factory=QueryFilters)


class ResearchRequestBody(_Request):
    question: str = Field(min_length=1, max_length=QUESTION_MAX_CHARS)
    issuer_ciks: list[CIK] | None = Field(
        None,
        max_length=SELECTION_MAX_ISSUERS,
        description="Overrides the session selection for this question. Omit to use the selection; "
        "an empty selection asks an industry-wide question over research-ready issuers.",
    )
    filters: QueryFilters | None = None


class ResearchAccepted(_Response):
    query_run_id: UUID
    status_url: str
    events_url: str


class ResearchRun(_Response):
    query_run_id: UUID
    state: Literal["running", "finished"]
    progress: list[ProgressEvent]
    answer: AnswerEnvelope | None


class FinancialAnalysisRequest(_Request):
    cik: CIK
    metric_ids: list[str] = Field(min_length=1, max_length=MAX_METRICS_PER_REQUEST)
    period: PeriodSpec
    selection_policy: FactSelectionPolicy | None = None

    @field_validator("metric_ids")
    @classmethod
    def _unique(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("metric_ids must be unique")
        return values


class FinancialAnalysisResponse(_Response):
    cik: CIK
    results: list[CalculationResult]


class CompareRequest(_Request):
    issuer_ciks: list[CIK] = Field(min_length=2, max_length=5)
    metric_ids: list[str] = Field(min_length=1, max_length=6)
    period: PeriodSpec
    alignment: Literal["same_fiscal_year_label", "latest_each"] = "same_fiscal_year_label"


class FinancialSummary(_Response):
    issuer: IssuerRef
    period: PeriodSpec
    metrics: list[CalculationResult] = Field(
        description="Reported values and deterministic calculations with full traces. A metric "
        "that cannot be computed is returned with status not_computable and its reasons; no value "
        "is ever estimated."
    )


class LiveStatus(_Response):
    status: Literal["ok"] = "ok"


class Readiness(_Response):
    ready: bool
    components: list[dict[str, Any]]


__all__ = [
    "MAX_METRICS_PER_REQUEST",
    "AdvisoryDocument",
    "CompareRequest",
    "FinancialAnalysisRequest",
    "FinancialAnalysisResponse",
    "FinancialSummary",
    "LiveStatus",
    "OpenSessionRequest",
    "OpenedSession",
    "Readiness",
    "ResearchAccepted",
    "ResearchRequestBody",
    "ResearchRun",
    "SelectionRequest",
]
