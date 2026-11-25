"""Job handlers of the worker (G §11; F §6 rule 2): thin adapters from a job to one service call.

Each handler validates the stored payload with the contract model of its job type
(``parse_job_payload``), calls the domain service and lets ``CIIError`` propagate, so the
generic ``Worker`` records retry, dead-letter or failure. Handlers hold no domain logic and are
idempotent because the services they call are (G §7.4).

Only job types whose services are configured get a handler, so a worker never leases a job it
cannot run: index jobs need the indexing service (Qdrant store, embeddings and the approved D06
layout). Nothing here bypasses a live-operation gate: SEC egress, artifact uploads and Qdrant
writes are refused inside the adapters the services were built with.

Not handled in this phase (no handler, so such jobs stay queued): ``companyfacts_refresh`` (the
availability refresh loads company facts itself), ``integrity_check``, ``retention_gc``,
``eval_run`` and ``preflight`` (owner-run CLI).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from uuid import UUID

from cii.app_services.composition import Application
from cii.contracts.availability import AvailabilityScope
from cii.contracts.enums import ErrorCode, JobType
from cii.contracts.errors import ToolInputError
from cii.contracts.issuer import DiscoverySource
from cii.contracts.jobs import (
    AvailabilityRefreshPayload,
    DiscoveryRunPayload,
    FilingIngestPayload,
    FilingReparsePayload,
    IndexActivatePayload,
    IndexBuildPayload,
    LeasedJob,
    SubmissionsRefreshPayload,
    parse_job_payload,
)
from cii.platform.jobs.worker import JobHandler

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
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, DiscoveryRunPayload)
        self._app.discovery.run_discovery(
            DiscoverySource(kind=payload.source_kind), dry_run=payload.dry_run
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
    return table


__all__ = ["JobHandlers", "job_handlers"]
