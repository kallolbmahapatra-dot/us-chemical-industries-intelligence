"""Job handlers of the worker (G §11; F §6 rule 2): thin adapters from a job to one service call.

Each handler validates the stored payload with the contract model of its job type
(``parse_job_payload``), calls the domain service and lets ``CIIError`` propagate, so the
generic ``Worker`` records retry, dead-letter or failure. Handlers hold no domain logic and are
idempotent because the services they call are (G §7.4).

Only job types whose services are configured get a handler, so a worker never leases a job it
cannot run: index jobs need the indexing service (Qdrant store, embeddings and the approved D06
layout). Nothing here bypasses a live-operation gate: SEC egress, artifact uploads and Qdrant
writes are refused inside the adapters the services were built with.

Refresh chain (Fix 6): an ``availability_refresh`` that finds a publishable issuer's latest
original 10-K not yet ingested queues its ``filing_ingest``; a successful ``filing_ingest`` queues
an ``index_build`` of that filing for the serving index. Without the chain a refresh registered new
filings but never made them searchable. Every chained job carries an idempotency key, so a rerun
never queues duplicates. A ``filing_ingest`` whose outcome reports an error now FAILS (it used to
be recorded as succeeded, which hid the failure from the status page).

Second eligibility pass (as the bootstrap's step 3b; PR #31 review, Correction B): a new issuer is
first classified from its SIC and name, before any 10-K is stored, so its Item 1 (Business) excerpt
can only be read once its 10-K is ingested. After a successful ingest, ``filing_ingest`` therefore
re-evaluates eligibility for every catalogued issuer of the filing from the stored Item 1 (no SEC
request; a manual decision stays sticky unless the rules' material-change triggers fire),
re-evaluates availability when the stored run and the issuer disagree on the one thing availability
reads from the classification (under review or not; see ``_publishable``), and queues the
``index_build`` only when at least one issuer of the filing is publishable afterwards (core or
adjacent, SEC-active, tier A or B). An issuer that the second pass sends to review is never indexed
for research. As in the bootstrap, a refresh also ingests the latest 10-K of an issuer
awaiting classification review: its Item 1 is the evidence the review and the rules need.

Not handled in this phase (no handler, so such jobs stay queued): ``companyfacts_refresh`` (the
availability refresh loads company facts itself), ``integrity_check``,
``eval_run`` and ``preflight`` (owner-run CLI).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta
from uuid import UUID

from cii.app_services.composition import Application
from cii.catalogue.models import IssuerRecord
from cii.catalogue.repo import CatalogueRepository
from cii.contracts.enums import (
    AvailabilityReason,
    ErrorCode,
    FormFamily,
    IndustryClassification,
    JobSubjectType,
    JobType,
    PublishedTier,
    SecReportingStatus,
    StageStatus,
)
from cii.contracts.errors import CIIError, ToolInputError
from cii.contracts.filing import FilingQuery
from cii.contracts.issuer import DiscoverySource
from cii.contracts.jobs import (
    AvailabilityRefreshPayload,
    DiscoveryRunPayload,
    FilingIngestPayload,
    FilingReparsePayload,
    IndexActivatePayload,
    IndexBuildPayload,
    JobRef,
    JobSpec,
    LeasedJob,
    RetentionGcPayload,
    SubmissionsRefreshPayload,
    parse_job_payload,
)
from cii.platform.jobs.worker import JobHandler
from cii.platform.retention import PostgresVisitorRetentionStore, VisitorRetentionService

_log = logging.getLogger(__name__)
_PUBLISHABLE = (PublishedTier.A, PublishedTier.B)
# The bootstrap ingests these too: an issuer awaiting review needs its Item 1 as evidence.
_INGEST_TIERS = (*_PUBLISHABLE, PublishedTier.REVIEW_REQUIRED)
INGEST_TIERS = _INGEST_TIERS  # public: the daily monitor applies the same rule
_RESEARCH_CLASSES = (IndustryClassification.core, IndustryClassification.adjacent)


def research_refresh_issuers(repo: CatalogueRepository) -> list[IssuerRecord]:
    """The issuers a scheduled availability refresh covers: research-eligible (core or adjacent)
    and SEC-active. One definition, shared by the worker's scheduled refresh and the operator's
    availability-only command (``cii.cli.availability_refresh``)."""
    return [
        record
        for record in repo.list_issuers()
        if record.classification in _RESEARCH_CLASSES
        and record.sec_reporting_status is SecReportingStatus.active
    ]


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
        scheduled refresh without ``issuer_ids`` covers every research-eligible issuer, each
        fetched from SEC before it is evaluated (``_refresh_every_issuer``).
        """
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, AvailabilityRefreshPayload)
        app = self._app
        if payload.issuer_ids is None:
            self._refresh_every_issuer(job, download_test=payload.download_test)
            return
        for issuer_id in payload.issuer_ids:
            record = app.catalogue_repo.get_issuer(issuer_id)
            if record is None:
                raise _unknown_issuer(issuer_id)
            app.discovery.refresh_issuer(record.cik)
            result = app.availability.evaluate(issuer_id, download_test=payload.download_test)
            if result.published_tier in _INGEST_TIERS:
                self._queue_latest_ingest(
                    issuer_id, requested_by=f"chain:{job.job_id}", tier=result.published_tier
                )

    def _refresh_every_issuer(self, job: LeasedJob, *, download_test: bool) -> None:
        """A scheduled refresh: every research-eligible issuer, each checked against SEC first.

        It used to call ``AvailabilityService.refresh_batch``, which evaluates the STORED submissions
        snapshots: it records a succeeded run -- and so restarts the 48-hour availability clock that the
        answers' overdue notice reads -- without asking SEC whether anything was filed since, and even with
        SEC egress refused. A scheduled refresh would have cleared every overdue notice without one SEC
        request (remediation 2026-12-02). Now each issuer's submissions are fetched first, exactly as for a
        user-requested refresh. An issuer whose fetch or evaluation fails is not recorded as checked: it
        keeps its last successful check and stays overdue. The issuers that were checked keep their new
        runs, and the job then fails, naming how many failed, so a partial refresh is never recorded as a
        complete one (the worker retries it when the failures are retryable).
        """
        app = self._app
        failures: list[CIIError] = []
        failed_ciks: list[str] = []
        issuers = research_refresh_issuers(app.catalogue_repo)
        for record in issuers:
            try:
                app.discovery.refresh_issuer(record.cik)
                result = app.availability.evaluate(record.issuer_id, download_test=download_test)
            except CIIError as exc:
                failures.append(exc)
                failed_ciks.append(record.cik)
                continue
            if result.run_status != "succeeded":
                failed_ciks.append(record.cik)
                continue
            if result.published_tier in _INGEST_TIERS:
                self._queue_latest_ingest(
                    record.issuer_id, requested_by=f"chain:{job.job_id}", tier=result.published_tier
                )
        if failed_ciks:
            first = failures[0] if failures else None
            raise CIIError(
                first.code if first is not None else ErrorCode.TOOL_FAILED,
                retryable=any(exc.retryable for exc in failures) if failures else True,
                user_message="The availability refresh did not check every issuer against SEC.",
                details={
                    "failure": "availability_refresh_partial",
                    "issuers_total": len(issuers),
                    "issuers_failed": len(failed_ciks),
                    "failed_ciks": ",".join(failed_ciks[:20]),
                },
            )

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
        outcome = self._app.ingestion.ingest_filing(payload.filing_id, options=payload.options)
        if outcome.error_code is not None:
            raise CIIError(
                outcome.error_code,
                retryable=False,
                user_message="The filing could not be processed.",
                details={"failure": "ingest_stage_failed", "stage": str(outcome.last_successful_stage)},
            )
        filing = self._app.filings.get_filing(payload.filing_id)
        publishable = [
            link.issuer_id for link in filing.linked_issuers if self._publishable(link.issuer_id)
        ]
        if not publishable:
            _log.info(
                "filing ingested, not indexed: no issuer of filing_id=%s is publishable after "
                "the second eligibility pass",
                payload.filing_id,
            )
            return
        self._queue_index_build(payload.filing_id, requested_by=f"chain:{job.job_id}")

    # --- second eligibility pass -------------------------------------------------------------

    def _publishable(self, issuer_id: UUID) -> bool:
        """Re-evaluate one issuer after its filing was ingested; True when it may be indexed.

        Eligibility reads the Item 1 excerpt of the issuer's newest ingested 10-K from the document
        store (``Item1ExcerptProvider``); it appends a decision only when the outcome changed, and
        leaves a sticky manual decision alone.

        Availability reads the classification in exactly one way: ``review_required`` or not. That
        sets the published tier to ``REVIEW_REQUIRED`` and adds the ``CLASSIFICATION_REVIEW`` reason
        (``cii.catalogue.availability``: ``published_tier`` and ``_evaluate``); core, adjacent and
        excluded issuers get identical results, and business category and domicile are not read at
        all. Its other inputs (SEC reporting status, filings, Company Facts, listing status) are not
        changed by an eligibility decision. So the latest successful run is still valid unless it
        and the issuer disagree on "under review": then, and only then, availability runs again
        (the issuer entered or left review, or a retry follows an attempt that stopped between the
        two steps); its submissions are refreshed from SEC first). A change between core and adjacent keeps the stored run. An excluded issuer is
        never evaluated here, as in the bootstrap and the scheduled refresh; it is not publishable
        whatever its tier. A retry therefore adds neither an availability run nor a decision.
        """
        app = self._app
        app.eligibility.evaluate(issuer_id)
        issuer = app.catalogue_repo.get_issuer(issuer_id)
        if issuer is None:
            return False
        latest = app.catalogue_repo.latest_successful_availability(issuer_id)
        under_review = issuer.classification is IndustryClassification.review_required
        computed_for_review = (
            latest is not None
            and AvailabilityReason.CLASSIFICATION_REVIEW in latest.result.failure_reasons
        )
        stale = latest is None or computed_for_review != under_review
        if stale and (under_review or issuer.classification in _RESEARCH_CLASSES):
            # An availability run is a claim that SEC was checked: refresh the issuer's submissions first, as the
            # scheduled refresh does, never re-evaluate from stored submissions alone (a co-registrant whose own
            # check failed today, or an issuer under review, would otherwise look freshly checked). max_age=0: a response
            # cached earlier in this process is not a check, so SEC is always asked (and a failed request raises here).
            app.discovery.refresh_issuer(issuer.cik, max_age=timedelta(0))
            tier = app.availability.evaluate(issuer_id, download_test=True).published_tier
        else:
            tier = latest.result.published_tier if latest is not None else PublishedTier.C
        return (
            issuer.classification in _RESEARCH_CLASSES
            and issuer.sec_reporting_status is SecReportingStatus.active
            and tier in _PUBLISHABLE
        )

    # --- refresh chain -----------------------------------------------------------------------

    def queue_latest_ingest(self, issuer_id: UUID, *, requested_by: str, tier: PublishedTier) -> JobRef | None:
        """The refresh chain's decision for one checked issuer, for callers outside the worker (the
        daily monitor, ``cii.cli.daily_monitor``): queue the ingest of the latest original 10-K when it
        is not ingested yet, or its index build when it is ingested but not indexed. Idempotent: both
        jobs carry the accession in their idempotency key. Returns the queue's answer (``deduplicated``
        with the existing job's status when the key was taken), or None when nothing was queued."""
        return self._queue_latest_ingest(issuer_id, requested_by=requested_by, tier=tier)

    def index_expected(self, issuer_id: UUID, tier: PublishedTier) -> bool:
        """Whether the chain indexes this issuer's ingested 10-K: the same condition as
        ``_queue_latest_ingest`` (research class, SEC-active, publishable tier). False means an
        unindexed filing is by design, not outstanding work."""
        issuer = self._app.catalogue_repo.get_issuer(issuer_id)
        return (
            issuer is not None
            and issuer.classification in _RESEARCH_CLASSES
            and issuer.sec_reporting_status is SecReportingStatus.active
            and tier in _PUBLISHABLE
        )

    def retry_latest_ingest(self, filing_id: UUID, *, requested_by: str, attempt_key: str) -> JobRef:
        """A new ingest of one filing after the previous one FAILED for a cause that can clear by
        itself (SEC or storage unavailable, the document not yet served). Its idempotency key is
        taken by the failed job; ``attempt_key`` (e.g. the run date) keeps it to one retry per key."""
        filing = self._app.filings.get_filing(filing_id)
        return self._app.jobs.enqueue(
            JobSpec(
                job_type=JobType.filing_ingest,
                subject_type=JobSubjectType.filing,
                subject_key=filing.accession_number,
                idempotency_key=f"filing_ingest:{filing.accession_number}:retry-{attempt_key}",
                requested_by=requested_by,
                payload={"filing_id": str(filing_id)},
            )
        )

    def retry_index_build(self, filing_id: UUID, *, requested_by: str, attempt_key: str) -> JobRef | None:
        """A new index build of one filing after the previous one FAILED (its idempotency key is taken by
        the failed job, so the chain alone would never build it). ``attempt_key`` (e.g. the run date)
        keeps it to one retry per key. An index build is safe to repeat: points are upserted by id."""
        return self._queue_index_build(filing_id, requested_by=requested_by, key_suffix=f":retry-{attempt_key}")

    def _queue_latest_ingest(
        self, issuer_id: UUID, *, requested_by: str, tier: PublishedTier
    ) -> JobRef | None:
        filings = self._app.filings.list_filings(
            FilingQuery(issuer_ids=[issuer_id], form_families=[FormFamily.form_10k], limit=10)
        )
        latest = next((f for f in filings if not f.is_amendment), None)
        if latest is None:
            return None
        if latest.stage_status.parse is StageStatus.succeeded:
            # Ingested earlier but never indexed: typically as evidence while the issuer was under
            # classification review, which ended after that ingest (filing_ingest, the only other
            # place an index build is queued, has run and will not run again). Index it now if the
            # issuer may be published; the index build's idempotency key prevents a second build.
            issuer = self._app.catalogue_repo.get_issuer(issuer_id)
            if (
                latest.stage_status.index is not StageStatus.succeeded
                and issuer is not None
                and issuer.classification in _RESEARCH_CLASSES
                and issuer.sec_reporting_status is SecReportingStatus.active
                and tier in _PUBLISHABLE
            ):
                return self._queue_index_build(latest.filing_id, requested_by=requested_by)
            return None
        return self._app.jobs.enqueue(
            JobSpec(
                job_type=JobType.filing_ingest,
                subject_type=JobSubjectType.filing,
                subject_key=latest.accession_number,
                idempotency_key=f"filing_ingest:{latest.accession_number}",
                requested_by=requested_by,
                payload={"filing_id": str(latest.filing_id)},
            )
        )

    def _queue_index_build(self, filing_id: UUID, *, requested_by: str, key_suffix: str = "") -> JobRef | None:
        service = self._app.index_service
        if service is None:
            return None
        try:
            serving = service.serving_index()
        except CIIError:
            return None  # no serving index yet: the bootstrap builds and activates the first one
        filing = self._app.filings.get_filing(filing_id)
        return self._app.jobs.enqueue(
            JobSpec(
                job_type=JobType.index_build,
                subject_type=JobSubjectType.index,
                subject_key=serving.index_id,
                idempotency_key=f"index_build:{serving.index_id}:{filing.accession_number}{key_suffix}",
                requested_by=requested_by,
                payload={"index_id": serving.index_id, "scope": {"filing_ids": [str(filing_id)]}},
            )
        )

    def filing_reparse(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, FilingReparsePayload)
        self._app.ingestion.reparse(payload.filing_id, parser_version=payload.parser_version)

    def index_build(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, IndexBuildPayload)
        assert self._app.index_service is not None
        summary = self._app.index_service.build(payload.index_id, payload.scope)
        if summary.failed or summary.pending:
            # The service records chunks it could not embed or upsert (an embedding outage, for
            # example) and returns normally. That build is not done: fail it so the worker retries
            # with back-off and nobody reads "succeeded" for a filing that is not searchable.
            raise CIIError(
                ErrorCode.EMBED_FAILED,
                retryable=True,
                user_message="The index build did not index every chunk.",
                details={
                    "failure": "index_build_incomplete",
                    "failed": summary.failed,
                    "pending": summary.pending,
                    "upserted": summary.upserted,
                },
            )

    def index_activate(self, job: LeasedJob) -> None:
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, IndexActivatePayload)
        assert self._app.index_service is not None
        self._app.index_service.activate(payload.index_id)

    def retention_gc(self, job: LeasedJob) -> None:
        """Run the owner-approved three-day visitor-history cleanup (a preview unless the stored
        payload says ``"dry_run": false``; the payload model's own default is not relied on)."""
        payload = parse_job_payload(job.job_type, job.payload)
        assert isinstance(payload, RetentionGcPayload)
        database = self._app.database
        if database is None:
            raise RuntimeError("retention_gc requires the PostgreSQL database")
        report = VisitorRetentionService(
            PostgresVisitorRetentionStore(database, clock=self._app.clock),
            self._app.job_events,
            clock=self._app.clock,
        ).run(
            # Deleting needs the JSON boolean ``false`` spelled out in the stored payload. Anything
            # else is a preview: an omitted flag, and also 0, "false" or "no", which the payload
            # model accepts and would read as False.
            dry_run=job.payload.get("dry_run") is not False,
            job_id=job.job_id,
        )
        counts = report.counts
        _log.info(
            "visitor retention finished dry_run=%s cutoff=%s sessions=%d runs=%d steps=%d evidence=%d "
            "retained_sessions=%d pending_sessions=%d clock_skew_seconds=%s",
            report.dry_run,
            report.cutoff.isoformat(),
            counts.chat_session,
            counts.query_run,
            counts.query_step,
            counts.answer_evidence,
            report.retained_sessions,
            report.pending_sessions,
            report.clock_skew_seconds,
        )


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
    if app.database is not None:
        table[JobType.retention_gc] = handlers.retention_gc
    if app.index_service is not None:
        table[JobType.index_build] = handlers.index_build
        table[JobType.index_activate] = handlers.index_activate
    return table


__all__ = ["INGEST_TIERS", "JobHandlers", "job_handlers", "research_refresh_issuers"]
