"""Job handlers of the worker (G §11; F §6 rule 2): thin adapters from a job to one service call.

Each handler validates the stored payload with the contract model of its job type
(``parse_job_payload``), calls the domain service and lets ``CIIError`` propagate, so the
generic ``Worker`` records retry, dead-letter or failure. Handlers hold no domain logic and are
idempotent because the services they call are (G §7.4).

Only job types whose services are configured get a handler, so a worker never leases a job it
cannot run: index jobs need the indexing service (Qdrant store, embeddings and the approved D06
layout). Nothing here bypasses a live-operation gate: SEC egress, artifact uploads and Qdrant
writes are refused inside the adapters the services were built with.

Maintenance jobs:

* ``retention_gc`` (E §7, G §12) runs ``RetentionService`` over PostgreSQL, so it has a handler
  only when a database is configured (in-memory storage keeps nothing past the process). The
  visitor-record period comes from ``CII_RETENTION_VISITOR_DAYS`` (D-24, no default); the job is
  scheduled daily by the worker (``MaintenanceScheduler``).
* ``integrity_check`` (G §8, §9.2) re-hashes stored originals; it has a handler only when an
  object store is configured.

Not handled in this phase (no handler, so such jobs stay queued): ``companyfacts_refresh`` (the
availability refresh loads company facts itself), ``eval_run`` and ``preflight`` (owner-run CLI).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from uuid import UUID

from cii.app_services.composition import Application
from cii.catalogue.discovery import BulkDiscoveryOutcome
from cii.contracts.availability import AvailabilityScope
from cii.contracts.enums import (
    DiscoverySourceKind,
    ErrorCode,
    IndustryClassification,
    JobSubjectType,
    JobType,
)
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.ids import issuer_id_for
from cii.contracts.issuer import DiscoverySource
from cii.contracts.jobs import (
    AvailabilityRefreshPayload,
    DiscoveryRunPayload,
    FilingIngestPayload,
    FilingReparsePayload,
    IndexActivatePayload,
    IndexBuildPayload,
    IntegrityCheckPayload,
    JobSpec,
    LeasedJob,
    RetentionGcPayload,
    SubmissionsRefreshPayload,
    parse_job_payload,
)
from cii.platform.jobs.worker import JobHandler
from cii.platform.retention import PostgresRetentionStore, RetentionPolicy, RetentionService
from cii.registry.integrity import IntegrityService

_log = logging.getLogger(__name__)


def _unknown_issuer(issuer_id: UUID) -> ToolInputError:
    return ToolInputError(
        ErrorCode.INPUT_INVALID_ISSUER,
        retryable=False,
        user_message="The company is not in the catalogue.",
        details={"failure": "unknown_issuer"},
    )


class JobHandlers:
    """The handler set for one ``Application``."""

    def __init__(self, app: Application) -> None:
        self._app = app

    def availability_refresh(self, job: LeasedJob) -> None:
        """Refresh the submissions snapshot of each issuer, then re-evaluate availability.

        A user-triggered refresh (``POST /issuers/{cik}/refresh``) names its issuers; a
        scheduled refresh without ``issuer_ids`` evaluates every research-eligible issuer from
        the stored snapshots (``refresh_batch``).
        """
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, AvailabilityRefreshPayload)
        app = self._app
        if payload.issuer_ids is None:
            app.availability.refresh_batch(
                AvailabilityScope(issuer_ids=None, download_test=payload.download_test)
            )
            return
        for issuer_id in payload.issuer_ids:
            record = app.catalogue_repo.get_issuer(issuer_id)
            if record is None:
                raise _unknown_issuer(issuer_id)
            app.discovery.refresh_issuer(record.cik)
            app.availability.evaluate(issuer_id, download_test=payload.download_test)

    def submissions_refresh(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, SubmissionsRefreshPayload)
        self._app.discovery.refresh_issuer(payload.cik, history_since=payload.history_since)

    def discovery_run(self, job: LeasedJob) -> None:
        """Run discovery; after a stored bulk run, queue availability for new or changed issuers.

        ADR-0006 step 8: one ``availability_refresh`` job for the research-eligible candidates
        that the run created or changed, with ``download_test = False`` (submissions and Company
        Facts only; document smoke tests stay with the scheduled availability refresh).
        """
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, DiscoveryRunPayload)
        if payload.source_kind is not DiscoverySourceKind.bulk_submissions_zip:
            self._app.discovery.run_discovery(
                DiscoverySource(kind=payload.source_kind), dry_run=payload.dry_run
            )
            return
        outcome = self._app.discovery.run_bulk_census(dry_run=payload.dry_run)
        targets = availability_targets(outcome)
        if payload.dry_run or not targets:
            return
        self._app.jobs.enqueue(
            JobSpec(
                job_type=JobType.availability_refresh,
                subject_type=JobSubjectType.global_,
                idempotency_key=f"availability_refresh:discovery:{outcome.summary.run_id}",
                requested_by="scheduler",
                payload={"issuer_ids": [str(i) for i in targets], "download_test": False},
            )
        )

    def filing_ingest(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, FilingIngestPayload)
        self._app.ingestion.ingest_filing(payload.filing_id, options=payload.options)

    def filing_reparse(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, FilingReparsePayload)
        self._app.ingestion.reparse(payload.filing_id, parser_version=payload.parser_version)

    def index_build(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, IndexBuildPayload)
        assert self._app.index_service is not None
        self._app.index_service.build(payload.index_id, payload.scope)

    def index_activate(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, IndexActivatePayload)
        assert self._app.index_service is not None
        self._app.index_service.activate(payload.index_id)

    def retention_gc(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, RetentionGcPayload)
        app = self._app
        assert app.database is not None
        service = RetentionService(
            PostgresRetentionStore(app.database), app.job_events, clock=app.clock
        )
        report = service.run(
            RetentionPolicy(visitor_days=app.settings.retention_visitor_days),
            dry_run=payload.dry_run,
            job_id=job.job_id,
        )
        _log.info(
            "retention run dry_run=%s rules_executed=%d rows=%d",
            report.dry_run,
            sum(1 for outcome in report.outcomes if outcome.executed),
            sum(outcome.total for outcome in report.outcomes if outcome.executed),
        )

    def integrity_check(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, IntegrityCheckPayload)
        app = self._app
        service = IntegrityService(
            app.artifacts,
            app.integrity_scope,
            app.job_events,
            serving_corpus=lambda: _serving_corpus(app),
        )
        report = service.run(payload.corpus_manifest_id, job_id=job.job_id)
        _log.info("integrity check checked=%d verified=%d", report.checked, report.verified)


def availability_targets(outcome: BulkDiscoveryOutcome) -> list[UUID]:
    """Research-eligible candidates that a stored bulk run created or changed (ADR-0006 step 8)."""
    return [
        issuer_id_for(c.cik)
        for c in outcome.candidates
        if c.outcome in ("new", "changed")
        and c.classification_after in (IndustryClassification.core, IndustryClassification.adjacent)
    ]


def _serving_corpus(app: Application) -> UUID | None:
    if app.index_service is None:
        return None
    try:
        return app.index_service.serving_index().corpus_manifest_id
    except CIIError:
        return None


def job_handlers(app: Application) -> Mapping[JobType, JobHandler]:
    """Handlers for every job type this application can run."""
    handlers = JobHandlers(app)
    table: dict[JobType, JobHandler] = {
        JobType.availability_refresh: handlers.availability_refresh,
        JobType.submissions_refresh: handlers.submissions_refresh,
        JobType.discovery_run: handlers.discovery_run,
        JobType.filing_ingest: handlers.filing_ingest,
        JobType.filing_reparse: handlers.filing_reparse,
    }
    if app.index_service is not None:
        table[JobType.index_build] = handlers.index_build
        table[JobType.index_activate] = handlers.index_activate
    if app.database is not None:
        table[JobType.retention_gc] = handlers.retention_gc
    if app.object_store.configured:
        table[JobType.integrity_check] = handlers.integrity_check
    return table


__all__ = ["JobHandlers", "availability_targets", "job_handlers"]
