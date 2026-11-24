"""Answer envelope (F §4.8).

`IssuerFreshness` and `RefusalInfo` are referenced by F §4.8 but not defined in package v0.9.3. The shapes
below are PROVISIONAL, inferred from J §5 ("data freshness per issuer") and I §4.7 ("per-issuer freshness
(latest filing, last_success_at), refusal info"). They must be confirmed by the contracts owner (F §8).
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from cii.contracts.agent import DataWarning
from cii.contracts.calc import CalculationResult
from cii.contracts.citations import Citation
from cii.contracts.enums import PolicyDecision, RunStatus
from cii.contracts.ids import ContractModel
from cii.contracts.issuer import IssuerRef


class IssuerFreshness(ContractModel):
    """PROVISIONAL (not defined in F v2.0.0)."""

    issuer: IssuerRef
    latest_filing_form: str | None
    latest_filing_date: date | None
    last_success_at: datetime | None
    is_stale: bool


class RefusalInfo(ContractModel):
    """PROVISIONAL (not defined in F v2.0.0). Text comes from the policy templates (gold_answers_policy)."""

    decision: PolicyDecision
    template_key: str
    message: str = Field(max_length=600)
    suggestion: str | None = Field(None, max_length=300)


class AnswerEnvelope(ContractModel):
    query_run_id: UUID
    status: RunStatus
    answer_markdown: str | None  # sanitized; citation markers rendered as [n]
    citations: list[Citation]
    calculations: list[CalculationResult]
    warnings: list[DataWarning]
    freshness: list[IssuerFreshness]
    refusal: RefusalInfo | None
    disclaimer: str
    trace_id: str | None
