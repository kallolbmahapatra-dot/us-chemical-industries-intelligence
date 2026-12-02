"""Research workflow models: capabilities, query submission, progress, and the structured answer.

The answer is **structured, not free text**: each block declares what kind of statement it is, so the UI can
tell a filing-supported fact from a calculated value, a model interpretation and a statement about missing or
contradictory evidence — and never lets an unsupported statement look like a verified fact.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .common import (
    CIK,
    Accession,
    ApiModel,
    DataWarning,
    DecimalStr,
    Envelope,
    ErrorBody,
    EvidenceLabel,
    FormCode,
    OpaqueId,
    PeriodRef,
    RequestModel,
    Sha256,
)

# ---------------------------------------------------------------------------------------- capabilities


class ResearchMode(ApiModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,30}$")
    label: str = Field(max_length=60)
    description: str = Field(max_length=240)
    available: bool = True
    unavailable_reason: str | None = Field(default=None, max_length=200)


class SuggestedQuestion(ApiModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    text: str = Field(max_length=300)
    category: str = Field(max_length=40)
    needs_selection: bool = Field(default=True, description="False for industry-wide questions.")


class FormOption(ApiModel):
    code: FormCode
    label: str = Field(max_length=60)


class ServiceLimits(ApiModel):
    queries_per_minute: int = Field(
        ge=1,
        description="Deprecated in 1.2.0: an average rate derived from the hourly limit (questions per hour / 60, "
        "at least 1). It is not a per-minute limit; clients should display queries_per_hour.",
    )
    concurrent_queries: int = Field(ge=1)
    queries_per_day: int | None = Field(default=None, ge=1)
    queries_per_hour: int | None = Field(
        default=None,
        ge=1,
        description="Research questions a visitor may ask per fixed one-hour window (the limit the backend enforces). "
        "Added in 1.2.0; older backends omit it.",
    )


class Capabilities(ApiModel):
    api_version: str
    service_mode: Literal["live", "demo_fixture"]
    max_research_ready_issuers: int = Field(ge=1, le=50, description="Cap on the research context (ADR-0017 D-04).")
    max_selected_issuers: int | None = Field(
        default=None,
        ge=1,
        le=50,
        description="Cap on the issuers a visitor may select explicitly (for a research question or a comparison). "
        "None means the research-context cap applies. Added in 1.1.0; older backends omit it.",
    )
    question_max_chars: int = Field(ge=100, le=10_000)
    conversation_context: bool = Field(
        default=False,
        description="True only if a question can use earlier questions of the same conversation as context. False: "
        "every question is answered independently, and conversation_id / follow_up_of are accepted but ignored. "
        "Added in 1.2.0; older backends omit it (treat as false).",
    )
    filing_forms: list[FormOption]
    research_modes: list[ResearchMode]
    suggested_questions: list[SuggestedQuestion]
    limits: ServiceLimits
    advisory_version: str = Field(max_length=40)
    comparison_enabled: bool = True
    financial_analysis_enabled: bool = True


class CapabilitiesResponse(Envelope):
    data: Capabilities


# ---------------------------------------------------------------------------------------- request


class ResearchFilters(RequestModel):
    filed_from: date | None = None
    filed_to: date | None = None
    fiscal_years: list[int] = Field(default_factory=list, max_length=15)
    forms: list[FormCode] = Field(default_factory=list)
    include_amendments: bool = True

    @model_validator(mode="after")
    def _ordered(self) -> ResearchFilters:
        if self.filed_from and self.filed_to and self.filed_from > self.filed_to:
            raise ValueError("filed_from must not be after filed_to")
        return self


class ResearchRequest(RequestModel):
    question: str = Field(min_length=1, max_length=2000)
    selected_ciks: list[CIK] = Field(
        default_factory=list,
        max_length=5,
        description="User-selected issuers in the order the user selected them (D-04 keeps this order). At most 5 "
        "(Capabilities.max_selected_issuers); 1.1.0 documented 50 but the backend has always accepted at most 5 "
        "research-ready issuers, and 1.2.0 states the enforced limit.",
    )
    scope: Literal["selected", "industry"] = Field(
        default="selected",
        description="'selected': only the listed issuers. 'industry': selected first, then fill to the cap "
        "from the remaining research-ready issuers: when more of them exist than fit, the ones whose indexed "
        "filings match the question best; then by latest qualifying filing date, CIK ascending. With no "
        "research-ready issuer listed, a question that names research-ready issuers (at most five, each name one "
        "company) is answered from those, and a question that names none from the research-ready catalogue as "
        "for 'industry'; the answer's context reports the issuers used.",
    )
    filters: ResearchFilters = Field(default_factory=ResearchFilters)
    mode: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{1,30}$")
    conversation_id: OpaqueId | None = Field(
        default=None,
        description="Accepted for forward compatibility and ignored while Capabilities.conversation_context is false: "
        "the question is answered independently.",
    )
    follow_up_of: OpaqueId | None = Field(
        default=None,
        description="query_id of the question being followed up. Ignored while Capabilities.conversation_context is false.",
    )

    @model_validator(mode="after")
    def _distinct(self) -> ResearchRequest:
        if len(set(self.selected_ciks)) != len(self.selected_ciks):
            raise ValueError("selected_ciks must not repeat an issuer")
        return self


# ---------------------------------------------------------------------------------------- progress


class QueryStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ProgressStep(ApiModel):
    id: Literal["scope", "plan", "retrieve", "calculate", "write", "verify"]
    label: str = Field(max_length=60)
    state: Literal["pending", "running", "done", "skipped"]


class QueryAccepted(ApiModel):
    query_id: OpaqueId
    status: QueryStatus
    poll_after_ms: int = Field(default=1000, ge=100, le=30_000)
    deadline_seconds: int = Field(default=120, ge=5, le=600, description="After this the UI stops polling.")
    queue_position: int | None = Field(default=None, ge=0)


class QueryAcceptedResponse(Envelope):
    data: QueryAccepted


# ---------------------------------------------------------------------------------------- citations


class CitationLocator(ApiModel):
    section_id: str | None = Field(default=None, max_length=80)
    chunk_id: str | None = Field(default=None, max_length=80)
    page_hint: int | None = Field(default=None, ge=1, description="Approximate page; labelled 'approx.'.")
    label: str = Field(max_length=200, description="Human-readable locator, e.g. 'Item 1A, Risk Factors'.")


class Citation(ApiModel):
    label: EvidenceLabel
    kind: Literal["filing_text", "xbrl_fact", "calculation_input"]
    cik: CIK
    issuer_name: str = Field(max_length=200)
    form: FormCode
    accession: Accession
    filing_date: date
    period_end: date | None = None
    locator: CitationLocator
    excerpt: str | None = Field(default=None, max_length=1500, description="Quoted evidence; plain text.")
    artifact_sha256: Sha256 | None = None
    sec_document_url: str | None = Field(default=None, max_length=500)
    sec_index_url: str | None = Field(default=None, max_length=500)
    validation: Literal["verified", "weak_support", "failed"] = Field(
        description="Backend validation of the excerpt against the cited chunk. Link validity is a separate "
        "matter: a null or unverifiable URL simply means no link is shown."
    )
    co_registrants: list[str] = Field(default_factory=list, description="'Filed jointly with …' names.")


# ---------------------------------------------------------------------------------------- calculations


class CalcInput(ApiModel):
    label: str = Field(max_length=120)
    concept: str = Field(max_length=120, description="XBRL element, e.g. 'us-gaap:Revenues'.")
    value: DecimalStr
    unit: str = Field(max_length=24)
    period: PeriodRef
    accession: Accession
    cik: CIK
    sec_document_url: str | None = Field(default=None, max_length=500)


class CalculationResult(ApiModel):
    calculation_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{4,64}$")
    metric_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    label: str = Field(max_length=120)
    cik: CIK
    issuer_name: str = Field(max_length=200)
    status: Literal["ok", "ok_with_warnings", "not_computable", "not_meaningful", "conflict"]
    value: DecimalStr | None = None
    unit: Literal["usd", "percent", "ratio", "multiple", "days", "shares", "pure"] | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$", description="ISO 4217, for 'usd' values.")
    period: PeriodRef | None = None
    formula: str = Field(max_length=300)
    inputs: list[CalcInput] = Field(default_factory=list)
    warnings: list[DataWarning] = Field(default_factory=list)
    citation_labels: list[EvidenceLabel] = Field(default_factory=list)

    @model_validator(mode="after")
    def _value_matches_status(self) -> CalculationResult:
        computed = self.status in ("ok", "ok_with_warnings")
        if computed and (self.value is None or self.unit is None):
            raise ValueError("a computed result needs value and unit")
        if not computed and self.value is not None:
            raise ValueError("a result that is not computable must not carry a value")
        return self


# ---------------------------------------------------------------------------------------- answer


class AnswerBlock(ApiModel):
    """One statement of the answer. ``kind`` is the evidence class the UI renders and labels."""

    kind: Literal["fact", "calculation", "interpretation", "missing_evidence", "contradiction"]
    text: str = Field(max_length=2000, description="Plain text; the UI escapes it and never renders HTML.")
    citation_labels: list[EvidenceLabel] = Field(default_factory=list)
    calculation_id: str | None = Field(default=None, max_length=64)
    calculation_ids: list[Annotated[str, StringConstraints(max_length=64)]] = Field(
        default_factory=list,
        max_length=12,
        description="Contract 1.3.0: every engine result a calculated statement cites, in citation order. A "
        "statement that compares issuers or metrics cites several; `calculation_id` is set only when it cites "
        "exactly one. The UI shows the statement as calculated only if every one of them was computed.",
    )
    cik: CIK | None = None


class ContextExclusion(ApiModel):
    cik: CIK
    name: str = Field(max_length=200)
    reason: Literal["not_research_ready", "cap_reached", "not_found", "outside_scope"]


class ResearchContext(ApiModel):
    """The issuers the answer actually covered, after the D-04 ordering and the 12-issuer cap."""

    cap: int = Field(ge=1)
    effective: list[CIK] = Field(description="Issuers used, in the order applied.")
    user_selected: list[CIK] = Field(default_factory=list)
    added_by_recency: list[CIK] = Field(
        default_factory=list,
        description="Issuers added to fill the scope (the name is historical): the best matches for the question "
        "when the catalogue has more research-ready issuers than the cap, otherwise by latest qualifying filing date.",
    )
    excluded: list[ContextExclusion] = Field(default_factory=list)


class IssuerFreshness(ApiModel):
    cik: CIK
    issuer_name: str = Field(max_length=200)
    availability_checked_at: datetime | None = None
    latest_filing_date: date | None = None
    stale: bool = False


class Abstention(ApiModel):
    reason: Literal["insufficient_evidence", "no_research_ready_issuer", "policy_refusal", "out_of_scope"]
    message: str = Field(max_length=500)
    suggestions: list[str] = Field(default_factory=list, max_length=5)


class ResearchAnswer(ApiModel):
    query_id: OpaqueId
    outcome: Literal["answered", "partial", "abstained", "refused"]
    headline: str | None = Field(default=None, max_length=300)
    blocks: list[AnswerBlock] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    calculations: list[CalculationResult] = Field(default_factory=list)
    warnings: list[DataWarning] = Field(default_factory=list)
    context: ResearchContext
    freshness: list[IssuerFreshness] = Field(default_factory=list)
    abstention: Abstention | None = None
    follow_ups: list[str] = Field(default_factory=list, max_length=5)
    generated_at: datetime
    trace_id: OpaqueId = Field(description="Quote to support; identifies this run in server traces.")
    disclaimer: str = Field(max_length=200)
    interpretation_notice: str | None = Field(
        default=None, max_length=300, description="Names the model that wrote interpretive text, when used."
    )

    @model_validator(mode="after")
    def _abstained_has_reason(self) -> ResearchAnswer:
        if self.outcome in ("abstained", "refused") and self.abstention is None:
            raise ValueError("an abstained or refused answer needs an abstention object")
        return self


class QueryState(ApiModel):
    query_id: OpaqueId
    status: QueryStatus
    steps: list[ProgressStep] = Field(default_factory=list)
    queue_position: int | None = Field(default=None, ge=0)
    started_at: datetime | None = None
    updated_at: datetime
    result: ResearchAnswer | None = None
    error: ErrorBody | None = None

    @model_validator(mode="after")
    def _terminal_has_payload(self) -> QueryState:
        if self.status == QueryStatus.COMPLETED and self.result is None:
            raise ValueError("a completed query needs a result")
        if self.status == QueryStatus.FAILED and self.error is None:
            raise ValueError("a failed query needs an error")
        return self


class QueryStateResponse(Envelope):
    data: QueryState
