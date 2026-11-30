"""Job contracts (F §3 ``JobQueue``, F §2.10 ``AdminAppService``; E §3.2; G §11).

``ingestion_job.payload`` is validated by one payload model per ``JobType``
(``JOB_PAYLOAD_MODELS``); F §7 makes these models contracts. F references ``JobSpec``,
``JobRef``, ``LeasedJob``, ``JobOutcome``, ``JobStatusView`` and ``UsageSummary`` without
defining them: they mirror the ``ingestion_job`` columns and ``v_model_usage_daily``. Each
payload carries the parameters of the service call its handler makes (F §1, §2).
"""

from __future__ import annotations

from datetime import date
from typing import Final, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.documents import IngestOptions
from cii.contracts.enums import (
    DiscoverySourceKind,
    JobStatus,
    JobSubjectType,
    JobType,
    ModelCallPurpose,
    ModelEndpoint,
)
from cii.contracts.errors import ErrorPayload
from cii.contracts.evaluation import EvalRunSpec
from cii.contracts.ids import CIK, IndexId
from cii.contracts.indexing import IndexScope

DEFAULT_JOB_PRIORITY: Final = 100  # ingestion_job.priority default; lower runs first (G §11)
DEFAULT_MAX_ATTEMPTS: Final = 3  # ingestion_job.max_attempts default; CHECK 1..10

# --- Payloads, one per JobType ---------------------------------------------------------------


class DiscoveryRunPayload(ContractModel):
    """``DiscoveryService.run_discovery(source, dry_run=...)``."""

    source_kind: DiscoverySourceKind
    dry_run: bool = False


class AvailabilityRefreshPayload(ContractModel):
    """``AvailabilityService.refresh_batch(scope)``; ``issuer_ids`` None = every eligible issuer."""

    issuer_ids: list[UUID] | None = None
    download_test: bool = True


class SubmissionsRefreshPayload(ContractModel):
    """``DiscoveryService.refresh_issuer(cik, history_since=...)``."""

    cik: CIK
    history_since: date | None = None


class CompanyFactsRefreshPayload(ContractModel):
    """``get_companyfacts`` -> ``ArtifactRegistry`` -> ``FactService.load_companyfacts`` (F §1)."""

    cik: CIK


class FilingIngestPayload(ContractModel):
    """``IngestionPipeline.ingest_filing(filing_id, options=...)``."""

    filing_id: UUID
    options: IngestOptions = Field(default_factory=IngestOptions)


class FilingReparsePayload(ContractModel):
    """``IngestionPipeline.reparse(filing_id, parser_version=...)``."""

    filing_id: UUID
    parser_version: str


class IndexBuildPayload(ContractModel):
    """``IndexService.build(index_id, scope)``."""

    index_id: IndexId
    scope: IndexScope = Field(default_factory=IndexScope)


class IndexActivatePayload(ContractModel):
    """``IndexService.activate(index_id)``."""

    index_id: IndexId


class IntegrityCheckPayload(ContractModel):
    """Re-verify the filings of a corpus (G §9); None = the corpus of the serving index."""

    corpus_manifest_id: UUID | None = None


class RetentionGcPayload(ContractModel):
    """Three-day visitor-history cleanup (ADR-0020); omitted flag is preview in the handler."""

    dry_run: bool = False


class EvalRunPayload(ContractModel):
    """``EvaluationRunner.run(spec)``."""

    spec: EvalRunSpec


class PreflightPayload(ContractModel):
    """``cii preflight run --target <target>`` (specs/integration_preflight.v1.1.yaml)."""

    target: Literal[
        "all",
        "host",
        "sec",
        "iit_chat",
        "iit_embeddings",
        "qdrant",
        "postgres",
        "object_store",
        "tracing",
        "streamlit",
    ] = "all"


JobPayload = (
    DiscoveryRunPayload
    | AvailabilityRefreshPayload
    | SubmissionsRefreshPayload
    | CompanyFactsRefreshPayload
    | FilingIngestPayload
    | FilingReparsePayload
    | IndexBuildPayload
    | IndexActivatePayload
    | IntegrityCheckPayload
    | RetentionGcPayload
    | EvalRunPayload
    | PreflightPayload
)

JOB_PAYLOAD_MODELS: Final[dict[JobType, type[ContractModel]]] = {
    JobType.discovery_run: DiscoveryRunPayload,
    JobType.availability_refresh: AvailabilityRefreshPayload,
    JobType.submissions_refresh: SubmissionsRefreshPayload,
    JobType.companyfacts_refresh: CompanyFactsRefreshPayload,
    JobType.filing_ingest: FilingIngestPayload,
    JobType.filing_reparse: FilingReparsePayload,
    JobType.index_build: IndexBuildPayload,
    JobType.index_activate: IndexActivatePayload,
    JobType.integrity_check: IntegrityCheckPayload,
    JobType.retention_gc: RetentionGcPayload,
    JobType.eval_run: EvalRunPayload,
    JobType.preflight: PreflightPayload,
}


def parse_job_payload(job_type: JobType, payload: dict[str, JsonValue]) -> ContractModel:
    """Validate a stored ``ingestion_job.payload`` with the model of its job type."""
    return JOB_PAYLOAD_MODELS[job_type].model_validate(payload)


# --- Queue contracts (F §3) ------------------------------------------------------------------


class JobSpec(ContractModel):
    """Input of ``JobQueue.enqueue``: the caller-set ``ingestion_job`` columns.

    ``payload`` is the JSON document stored in ``ingestion_job.payload``; it must validate with
    the payload model of ``job_type``.
    """

    job_type: JobType
    subject_type: JobSubjectType
    subject_key: str | None = (
        None  # cik10 | accession | index_id | corpus_manifest_id | eval_run_id
    )
    priority: int = Field(DEFAULT_JOB_PRIORITY, ge=0)  # lower runs first
    max_attempts: int = Field(DEFAULT_MAX_ATTEMPTS, ge=1, le=10)
    idempotency_key: str | None = None  # e.g. 'filing_ingest:0001193125-15-118890:parser@1.0.0'
    requested_by: str = Field(min_length=1)  # 'scheduler' | 'cli:<operator>' | 'ui:<session hmac>'
    scheduled_at: AwareDatetime | None = None  # None = now
    payload: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _payload_matches_job_type(self) -> JobSpec:
        parse_job_payload(self.job_type, self.payload)
        return self

    def typed_payload(self) -> ContractModel:
        """The payload as the model registered for ``job_type``."""
        return parse_job_payload(self.job_type, self.payload)


class JobRef(ContractModel):
    """Result of ``JobQueue.enqueue`` and of UI refresh requests."""

    job_id: UUID
    job_type: JobType
    status: JobStatus
    enqueued_at: AwareDatetime
    deduplicated: bool  # True when an equivalent job was already queued (idempotency key)


class LeasedJob(ContractModel):
    """Result of ``JobQueue.lease``: a job this worker now owns until the lease expires."""

    job_id: UUID
    job_type: JobType
    subject_type: JobSubjectType
    subject_key: str | None
    attempts: int = Field(ge=1)  # including this attempt
    max_attempts: int = Field(ge=1, le=10)
    lease_owner: str
    lease_expires_at: AwareDatetime
    payload: dict[str, JsonValue] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _payload_matches_job_type(self) -> LeasedJob:
        parse_job_payload(self.job_type, self.payload)
        return self

    def typed_payload(self) -> ContractModel:
        """The payload as the model registered for ``job_type``."""
        return parse_job_payload(self.job_type, self.payload)


class JobOutcome(ContractModel):
    """Input of ``JobQueue.complete``: succeeded | retry(backoff) | failed | dead_letter."""

    outcome: Literal["succeeded", "retry", "failed", "dead_letter"]
    error: ErrorPayload | None = None  # stored in ingestion_job.last_error (redacted)
    retry_after_s: int | None = Field(None, ge=0)  # back-off before the job is queued again

    @model_validator(mode="after")
    def _fields_match_outcome(self) -> JobOutcome:
        if (self.outcome == "succeeded") != (self.error is None):
            raise ValueError("error is set exactly when the outcome is not succeeded")
        if (self.outcome == "retry") != (self.retry_after_s is not None):
            raise ValueError("retry_after_s is set exactly when the outcome is retry")
        return self


# --- Admin views (F §2.10) -------------------------------------------------------------------


class JobStatusView(ContractModel):
    """One ``ingestion_job`` row as shown by ``AdminAppService.job_status``."""

    job_id: UUID
    job_type: JobType
    subject_type: JobSubjectType
    subject_key: str | None
    status: JobStatus
    priority: int
    attempts: int
    max_attempts: int
    requested_by: str
    scheduled_at: AwareDatetime
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    last_error: ErrorPayload | None
    created_at: AwareDatetime


class UsageDay(ContractModel):
    """One row of ``v_model_usage_daily``."""

    day: date
    endpoint: ModelEndpoint
    purpose: ModelCallPurpose
    model_id: str
    requests: int = Field(ge=0)
    prompt_tokens: int | None
    completion_tokens: int | None
    embedding_inputs: int | None
    includes_estimates: bool


class UsageSummary(ContractModel):
    """Result of ``AdminAppService.usage_summary(days)``."""

    days: int = Field(ge=1)
    rows: list[UsageDay]


__all__ = [
    "DEFAULT_JOB_PRIORITY",
    "DEFAULT_MAX_ATTEMPTS",
    "JOB_PAYLOAD_MODELS",
    "AvailabilityRefreshPayload",
    "CompanyFactsRefreshPayload",
    "DiscoveryRunPayload",
    "EvalRunPayload",
    "FilingIngestPayload",
    "FilingReparsePayload",
    "IndexActivatePayload",
    "IndexBuildPayload",
    "IntegrityCheckPayload",
    "JobOutcome",
    "JobPayload",
    "JobRef",
    "JobSpec",
    "JobStatusView",
    "LeasedJob",
    "PreflightPayload",
    "RetentionGcPayload",
    "SubmissionsRefreshPayload",
    "UsageDay",
    "UsageSummary",
    "parse_job_payload",
]
