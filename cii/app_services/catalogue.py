"""Catalogue, availability, filings, finance and job facades (F §2.10).

Read-side orchestration only: every rule lives in the domain modules. The facades translate the
HTTP layer's CIK-addressed requests into issuer ids (CIK is the canonical SEC identity; the issuer
id is ``uuid5(NS_CII, "issuer:" + cik10)``, conventions §2.2), assemble the UI-facing views and
enqueue refresh jobs. A refresh never calls SEC from the request path: it enqueues an
``availability_refresh`` job for the worker (F §2.10, ADR-0014), deduplicated per issuer and
15-minute bucket (G §5.7, §11) so repeated clicks cannot flood the queue.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from cii.catalogue.api import AvailabilityService, CatalogueQuery
from cii.contracts.app_views import (
    ArtifactView,
    CatalogueSearch,
    FilingLineageView,
    FilingSearch,
    IssuerProfile,
    MetricSummary,
    Page,
)
from cii.contracts.availability import AvailabilityResult
from cii.contracts.calc import (
    CalculationRequest,
    CalculationResult,
    ComparisonRequest,
    ComparisonResult,
    MetricDefinition,
)
from cii.contracts.enums import (
    ErrorCode,
    FormFamily,
    JobSubjectType,
    JobType,
    StageStatus,
)
from cii.contracts.errors import ToolInputError
from cii.contracts.facts import PeriodSpec
from cii.contracts.filing import Filing, FilingQuery, FilingRef
from cii.contracts.ids import cik10, issuer_id_for
from cii.contracts.issuer import CatalogueEntry, IssuerRef
from cii.contracts.jobs import JobRef, JobSpec, JobStatusView
from cii.finance.api import CalculationEngine, MetricCatalogue
from cii.platform.clock import Clock, SystemClock
from cii.platform.jobs.queue import JobQueue
from cii.platform.request_cache import request_cache
from cii.registry.api import ArtifactRegistry, FilingRegistry

REFRESH_BUCKET_MINUTES = 15
REFRESH_PRIORITY = 10  # G §11: user-triggered jobs run first


def issuer_id_of_cik(raw: str) -> tuple[str, UUID]:
    """Validated CIK10 and its issuer id; an invalid CIK is a caller error."""
    try:
        canonical = cik10(raw)
    except ValueError:
        raise ToolInputError(
            ErrorCode.INPUT_INVALID_ISSUER,
            retryable=False,
            user_message="The CIK is not valid.",
            details={"field": "cik"},
        ) from None
    return canonical, issuer_id_for(canonical)


class CatalogueAppService:
    def __init__(
        self,
        catalogue: CatalogueQuery,
        availability: AvailabilityService,
        filings: FilingRegistry,
        artifacts: ArtifactRegistry,
        jobs: JobQueue,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._catalogue = catalogue
        self._availability = availability
        self._filings = filings
        self._artifacts = artifacts
        self._jobs = jobs
        self._clock = clock or SystemClock()

    def search(self, q: CatalogueSearch) -> Page[CatalogueEntry]:
        return self._catalogue.search(q)

    def entry(self, cik: str) -> CatalogueEntry:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        return self._catalogue.get_entry(issuer_id)

    def profile(self, cik: str) -> IssuerProfile:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        return self._catalogue.get_profile(issuer_id)

    def availability(self, cik: str) -> AvailabilityResult | None:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        self._catalogue.get_entry(issuer_id)  # unknown issuer => INPUT_INVALID_ISSUER
        return self._availability.latest(issuer_id)

    def filings(
        self,
        cik: str,
        *,
        form_families: Sequence[FormFamily] | None = None,
        fiscal_years: Sequence[int] = (),
        page: int = 1,
        page_size: int = 50,
    ) -> Page[FilingLineageView]:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        entry = self._catalogue.get_entry(issuer_id)
        search = FilingSearch(
            issuer_ids=[issuer_id],
            form_families=list(form_families or []),
            fiscal_years=list(fiscal_years),
            page=page,
            page_size=page_size,
        )
        filings = self._filings.list_filings(
            FilingQuery(issuer_ids=[issuer_id], form_families=search.form_families or None)
        )
        if search.fiscal_years:
            wanted = set(search.fiscal_years)
            filings = [f for f in filings if _fiscal_year_label(f) in wanted]
        start = (search.page - 1) * search.page_size
        views = [
            self._lineage_view(filing, entry.issuer)
            for filing in filings[start : start + search.page_size]
        ]
        return Page[FilingLineageView](
            items=views, total=len(filings), page=search.page, page_size=search.page_size
        )

    def _lineage_view(self, filing: Filing, issuer: IssuerRef) -> FilingLineageView:
        artifacts = [
            ArtifactView(
                artifact_type=artifact.artifact_type,
                document_name=artifact.document_name,
                sha256_prefix=artifact.sha256[:12],  # full hashes are admin-only (J §8)
                size_bytes=artifact.byte_size,
                revision=artifact.revision,
                status=artifact.status,
            )
            for artifact in self._artifacts.find(filing_id=filing.filing_id)
        ]
        return FilingLineageView(
            filing=filing_ref(filing),
            issuer=issuer,
            form_family=filing.form_family,
            is_amendment=filing.is_amendment,
            fiscal_year=_fiscal_year_label(filing),
            fetch_status=filing.stage_status.fetch,
            parse_status=filing.stage_status.parse,
            validate_status=filing.stage_status.validate,
            index_status=filing.stage_status.index,
            artifacts=artifacts,
            section_count=0,
            chunk_count=0,
            in_serving_index=filing.stage_status.index is StageStatus.succeeded,
        )

    def request_refresh(self, cik: str, *, requested_by: str) -> JobRef:
        canonical, issuer_id = issuer_id_of_cik(cik)
        self._catalogue.get_entry(issuer_id)
        now = self._clock.now()
        return self._jobs.enqueue(
            JobSpec(
                job_type=JobType.availability_refresh,
                subject_type=JobSubjectType.issuer,
                subject_key=canonical,
                priority=REFRESH_PRIORITY,
                idempotency_key=f"availability:{canonical}:{_bucket(now)}",
                requested_by=requested_by,
                payload={"issuer_ids": [str(issuer_id)], "download_test": True},
            )
        )

    def jobs_of(
        self, requested_by: str, *, limit: int = 50, offset: int = 0
    ) -> list[JobStatusView]:
        return self._jobs.list_jobs(requested_by=requested_by, limit=limit, offset=offset)

    def job_of(self, requested_by: str, job_id: UUID) -> JobStatusView | None:
        view = self._jobs.get(job_id)
        if view is None or view.requested_by != requested_by:
            return None  # another requester's job is indistinguishable from a missing one
        return view


def _bucket(now: datetime) -> str:
    minute = now.minute - now.minute % REFRESH_BUCKET_MINUTES
    return now.strftime("%Y%m%dT%H") + f"{minute:02d}"


def _fiscal_year_label(filing: Filing) -> int | None:
    """Conventions §4: ``FY{YYYY}`` is the calendar year of the period end (periodic forms)."""
    if filing.report_date is None or filing.form_family not in (
        FormFamily.form_10k,
        FormFamily.form_10q,
    ):
        return None
    return filing.report_date.year


def filing_ref(filing: Filing) -> FilingRef:
    return FilingRef(
        filing_id=filing.filing_id,
        accession_number=filing.accession_number,
        form=filing.form,
        filing_date=filing.filing_date,
        report_date=filing.report_date,
        archive_cik=filing.archive_cik,
        sec_primary_document_url=filing.sec_primary_document_url,
        sec_filing_index_url=filing.sec_filing_index_url,
    )


def metric_summary(definition: MetricDefinition) -> MetricSummary:
    """The UI's metric list row (P-UI-03); the formula is the catalogue's definition text."""
    return MetricSummary(
        metric_id=definition.id,
        name=definition.name,
        definition=definition.definition,
        formula=definition.definition,
        unit=definition.output.unit,
        display=definition.output.display,
        basis=definition.basis,
        not_equivalent_to=list(definition.not_equivalent_to),
    )


class FinancialSummarySource(Protocol):
    """``cii.finance.StandardMetrics``: the summary metrics whose basis fits the period."""

    def financial_summary(self, issuer_id: UUID, period: PeriodSpec) -> list[CalculationResult]: ...


class FinanceAppService:
    """Deterministic calculations (F §2.10). No model call anywhere on this path."""

    def __init__(
        self,
        engine: CalculationEngine,
        metrics: MetricCatalogue,
        catalogue: CatalogueQuery,
        *,
        summary_metric_ids: Sequence[str] = (),
        summary: FinancialSummarySource | None = None,
    ) -> None:
        self._engine = engine
        self._metrics = metrics
        self._catalogue = catalogue
        self._summary_metric_ids = tuple(summary_metric_ids)
        self._summary = summary

    def list_metrics(self) -> list[MetricSummary]:
        return [metric_summary(definition) for definition in self._metrics.list()]

    def definitions(self) -> list[MetricDefinition]:
        """The full metric definitions (expression, inputs, output form) of the catalogue."""
        return list(self._metrics.list())

    def calculate(
        self, cik: str, metric_ids: Sequence[str], period: PeriodSpec, **request: object
    ) -> list[CalculationResult]:
        with request_cache():
            return self._calculate(cik, metric_ids, period, **request)

    def _calculate(
        self, cik: str, metric_ids: Sequence[str], period: PeriodSpec, **request: object
    ) -> list[CalculationResult]:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        self._catalogue.get_entry(issuer_id)
        return [
            self._engine.calculate(
                CalculationRequest(
                    metric_id=metric_id, issuer_id=issuer_id, period=period, **request
                )
            )
            for metric_id in metric_ids
        ]

    def compare(
        self, ciks: Sequence[str], metric_ids: Sequence[str], period: PeriodSpec, alignment: str
    ) -> ComparisonResult:
        with request_cache():
            return self._compare(ciks, metric_ids, period, alignment)

    def _compare(
        self, ciks: Sequence[str], metric_ids: Sequence[str], period: PeriodSpec, alignment: str
    ) -> ComparisonResult:
        issuer_ids = [issuer_id_of_cik(cik)[1] for cik in ciks]
        if len(set(issuer_ids)) != len(issuer_ids):
            raise ToolInputError(
                ErrorCode.INPUT_INVALID_ISSUER,
                retryable=False,
                user_message="Each company can appear only once in a comparison.",
            )
        for issuer_id in issuer_ids:
            self._catalogue.get_entry(issuer_id)
        return self._engine.compare(
            ComparisonRequest.model_validate(
                {
                    "metric_ids": list(metric_ids),
                    "issuer_ids": issuer_ids,
                    "period": period,
                    "alignment": alignment,
                }
            )
        )

    def financial_summary(
        self, cik: str, period: PeriodSpec
    ) -> tuple[IssuerRef, list[CalculationResult]]:
        _canonical, issuer_id = issuer_id_of_cik(cik)
        entry = self._catalogue.get_entry(issuer_id)
        if self._summary is not None:  # the metric list that fits the period kind (finance)
            return entry.issuer, self._summary.financial_summary(issuer_id, period)
        results = [
            self._engine.calculate(
                CalculationRequest(metric_id=metric_id, issuer_id=issuer_id, period=period)
            )
            for metric_id in self._summary_metric_ids
        ]
        return entry.issuer, results


__all__ = [
    "REFRESH_BUCKET_MINUTES",
    "CatalogueAppService",
    "FinanceAppService",
    "FinancialSummarySource",
    "filing_ref",
    "issuer_id_of_cik",
    "metric_summary",
]
