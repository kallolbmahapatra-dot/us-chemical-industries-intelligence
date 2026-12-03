"""Operator command: the daily SEC monitoring run with conditional downstream processing.

``python -m cii.cli.daily_monitor --dry-run``
``python -m cii.cli.daily_monitor --confirm-production --acknowledge-write-set [--date YYYY-MM-DD]``

One run follows this path:

    lock -> SEC monitoring (every research-eligible issuer) -> change detection -> processing decision
         -> conditional operations -> validation of the resulting state -> report

Daily (every issuer, every run):
* fetch the issuer's SEC submissions. The process starts with an empty in-memory SEC cache, and an
  issuer counts as checked only when SEC answered HTTP 200 in this run;
* run the approved availability evaluation (``RuleBasedAvailabilityService``, unchanged rules,
  download test on). This records an ``availability_run``; a check that failed records nothing
  successful, so the issuer's overdue notice stays.

Conditional, only when a change or a known incomplete state justifies it:
* **Company Facts.** A snapshot is projected into ``financial_fact`` unless it has already delivered
  facts for the issuer (``CompanyFactsService.snapshot_delivered``: a load sets the snapshot's
  artifact on every fact it writes). New filings registered in this run, or ``--reproject-companyfacts``
  (after a change of the concept groups or the extraction version), also project it. A failed
  projection leaves the snapshot undelivered, so the next run projects it again.
* **Filings.** New accessions are detected by comparing the issuer's registered filings before and
  after the submissions refresh. Ingestion follows the existing corpus rule and job chain
  (``JobHandlers.queue_latest_ingest``): the latest original 10-K when it is not ingested; its index
  build when it is ingested, publishable and not indexed. A failed index build, or an ingest that
  failed for a cause that can clear by itself (SEC or the document temporarily unavailable), gets one
  retry per day; any other failed ingest waits for an operator, who reruns with ``--retry-failed-ingests``
  after fixing the cause. 10-Qs, 8-Ks and amendments are
  detected and reported; the corpus rule does not ingest them.
* **Validation.** After the downstream jobs, the issuer's stored state decides: a latest 10-K that
  should be ingested or indexed and is not makes the day ``partial``, whatever any job reported. A
  newly indexed filing must be found by a retrieval query filtered to its accession.

Reliability:
* **Lock.** Each run is one ``ingestion_job`` row (``availability_refresh``, requester
  ``daily-monitor:lock``) that no worker can take: it is scheduled in the year 2999, and the monitor
  leases it by id (``JobQueue.lease_job``). Its idempotency key is a global run number, so two runs
  starting together collide on the key and only one proceeds, whatever their dates.
  * A run is refused while another run's lock row is running (or was created in the last minutes).
  * After a crash the row's one-hour lease expires and it ends ``dead_letter``; the next run proceeds.
  * The day is done only when a full run (all issuers, downstream on) succeeded; a same-day run is
    then skipped unless ``--force-rerun`` is given. A failed, partial, interrupted or limited run
    leaves the day open, so a rerun does the day again (completed work is not repeated: content
    addressing and idempotency keys).
* **Own jobs only.** Downstream, the monitor runs exactly the jobs it queued and the jobs those chain
  (``Worker.run_job``). Jobs of other requesters are reported and never touched: the lease sweep
  is narrowed to the monitor's lock rows and to its own jobs.
* **Time budget.** Monitoring stops starting issuers, and downstream stops starting jobs, when the
  budget ends; whatever was not done is reported and the day is ``partial``.
* **Outcome.** ``succeeded`` only when every selected issuer was checked and nothing is failed,
  pending or outstanding; otherwise ``partial`` (exit 3) or ``failed`` (exit 1, nothing checked).

What it never does: run a migration, change configuration, create, rebuild or activate an index,
touch a Qdrant collection other than the serving index's incremental build (upserts only), run or
move jobs of other types or of other requesters, delete objects, or restore a backup. The only row
deletions are the pipeline's existing replace-in-place steps: a filing's header-filer rows when its
archive is first resolved, and a chunk's dense units when its unit plan is written.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import signal
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import FrameType
from typing import Any

from cii.app_services.composition import Application, Overrides, build_application, secret_values
from cii.app_services.jobs import INGEST_TIERS, JobHandlers, job_handlers, research_refresh_issuers
from cii.catalogue.availability import RuleBasedAvailabilityService
from cii.catalogue.models import IssuerRecord
from cii.catalogue.rules import load_availability_rules
from cii.cli.availability_refresh import (
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_REFUSED,
    IssuerOutcome,
    ObservingTransport,
    _default_transport,
    _revision,
    preflight,
    refresh_issuer_availability,
    settings_for_refresh,
)
from cii.config import ConfigurationError
from cii.contracts.enums import (
    DownloadTestStatus,
    ErrorCode,
    FormFamily,
    JobStatus,
    JobSubjectType,
    JobType,
    PublishedTier,
    StageStatus,
)
from cii.contracts.errors import CIIError, ErrorPayload
from cii.contracts.filing import Filing, FilingQuery
from cii.contracts.jobs import JobOutcome, JobRef, JobSpec, JobStatusView, LeasedJob
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest
from cii.observability.logging import configure_logging
from cii.platform.jobs.worker import Worker
from cii.xbrl.concept_groups import default_projection, load_concept_groups

_log = logging.getLogger(__name__)

EXIT_FAILED = 1
LOCK_PREFIX = "daily-sec-monitor"
REQUESTER_PREFIX = "daily-monitor"
LOCK_REQUESTER = f"{REQUESTER_PREFIX}:lock"
LOCK_LEASE_S = 3600
NEVER_DUE = datetime(2999, 1, 1, tzinfo=UTC)  # a lock row is never due: no worker's lease() takes it
STARTING_GRACE = timedelta(minutes=10)  # a queued lock row this young belongs to a run that is starting
DOWNSTREAM_TYPES = (JobType.filing_ingest, JobType.index_build)
MAX_IN_RUN_WAIT_S = 600  # wait inside a run for a retry due within ten minutes...
MAX_IN_RUN_WAITS = 3  # ...at most this often
_ACTIVE = (JobStatus.queued, JobStatus.running)
_PAGE = 200
# Ingest failures whose cause can clear by itself: one retry per day. Anything else needs an operator.
TRANSIENT_INGEST_ERRORS = frozenset(
    {
        ErrorCode.SEC_HTTP_404,  # the document is not served yet
        ErrorCode.SEC_HTTP_429,
        ErrorCode.SEC_HTTP_5XX,
        ErrorCode.SEC_TIMEOUT,
        ErrorCode.SEC_CONNECTION,
        ErrorCode.SEC_CIRCUIT_OPEN,
    }
)
# Download smoke tests that failed for a cause that clears by itself (SEC throttling or outage, an object-store
# error). The approved availability rules still apply to the stored run (a failed test lowers the tier), but such a
# day is not a success: it stays open and the next run checks again. A 404 or a parse failure is a real finding.
TRANSIENT_DOWNLOAD_ERRORS = frozenset(
    {
        ErrorCode.SEC_HTTP_429,
        ErrorCode.SEC_HTTP_5XX,
        ErrorCode.SEC_TIMEOUT,
        ErrorCode.SEC_CONNECTION,
        ErrorCode.SEC_CIRCUIT_OPEN,
        ErrorCode.STORE_READ_FAILED,
        ErrorCode.STORE_WRITE_FAILED,
    }
)
Progress = Callable[[dict[str, Any]], None]

WRITE_SET: tuple[str, ...] = (
    (
        "every run, every issuer (the availability-only refresh's writes): sec_request_log; issuer, issuer_alias and "
        "observation rows (upserted or touched); filing and filing_issuer rows of the submissions (upserted); "
        "availability_run; ingestion_event; source_artifact + storage only for new content (content-addressed, never "
        "overwritten); issuer_eligibility_decision only when the outcome changes; filing_header_filer replaced when a "
        "filing's archive is first resolved"
    ),
    (
        "ingestion_job: one lock row per run (availability_refresh, requester daily-monitor:lock, never due) and, only "
        "on a detected need, filing_ingest / index_build jobs with idempotency keys (and their dated daily retries)"
    ),
    (
        "financial_fact: only for a Company Facts snapshot that has not delivered facts yet, when new filings were "
        "registered for the issuer, or on --reproject-companyfacts"
    ),
    (
        "only when a latest 10-K is ingested: document_section, document_chunk, chunker_config (insert if missing) and "
        "artifacts; then an incremental index build of that filing into the serving index: dense_unit_plan and "
        "dense_unit (a chunk's units replaced when its plan is written), chunk_index_entry and Qdrant point upserts"
    ),
)
NOT_WRITTEN: tuple[str, ...] = (
    "schema (no migration), configuration, retention, providers",
    "index creation, activation or rebuild; any collection other than the serving index",
    "financial_fact for a snapshot already projected",
    "jobs of any other type or created by other requesters (never leased, run or swept)",
    "deletions, other than the replace-in-place of header-filer rows and of a chunk's dense units; object deletions",
    "index_manifest, corpus, session, query, calculation and evaluation tables",
)


# --- conditional Company Facts projection ---------------------------------------------------------


def _accessions(filings: Sequence[Filing]) -> frozenset[str]:
    return frozenset(f.accession_number for f in filings)


class ConditionalFacts:
    """Delegates to the application's fact service, except that ``load_companyfacts`` is skipped for a
    snapshot that has already delivered facts for the issuer. Everything else is the existing service.

    The baseline is what was actually projected (``snapshot_delivered``), never the artifact a check
    merely saw: a failed projection, or a check that ran without projection (the availability-only
    command), leaves the snapshot undelivered, so this run projects it.
    """

    def __init__(self, app: Application, *, reproject: bool = False) -> None:
        self._inner = app.facts
        self._filings = app.filings
        self._reproject = reproject
        self._before: dict[uuid.UUID, frozenset[str]] = {}
        self.loaded: dict[uuid.UUID, dict[str, Any]] = {}
        self.skipped: set[uuid.UUID] = set()
        self.failed: dict[uuid.UUID, str] = {}
        self.reasons: dict[uuid.UUID, str] = {}

    def expect(self, issuer_id: uuid.UUID, accessions_before: frozenset[str]) -> None:
        """Register the issuer's filings before its check (new filings force a projection: facts that
        name an accession are linked to its filing only once the accession is registered)."""
        self._before[issuer_id] = accessions_before

    def _reason(self, issuer_id: uuid.UUID, artifact_id: uuid.UUID | None) -> str | None:
        if self._reproject:
            return "reprojection requested"
        if artifact_id is None:
            return "snapshot not registered"
        now = _accessions(self._filings.list_filings(FilingQuery(issuer_ids=[issuer_id], limit=500)))
        if issuer_id in self._before and now - self._before[issuer_id]:
            return "new filings registered"
        if not self._inner.snapshot_delivered(issuer_id, artifact_id):
            return "snapshot not projected yet"
        return None

    def load_companyfacts(self, issuer_id: uuid.UUID, doc: Any, projection: Any) -> Any:
        try:
            reason = self._reason(issuer_id, doc.snapshot_artifact_id)
            if reason is None:
                self.skipped.add(issuer_id)
                return None
            self.reasons[issuer_id] = reason
            summary = self._inner.load_companyfacts(issuer_id, doc, projection)
        except CIIError as exc:
            self.failed[issuer_id] = exc.code.value
            raise
        self.loaded[issuer_id] = {
            key: getattr(summary, key) for key in ("inserted", "refreshed", "conflicted") if hasattr(summary, key)
        }
        return summary

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def daily_availability_service(app: Application, facts: ConditionalFacts) -> RuleBasedAvailabilityService:
    """The approved availability service with the production projection, behind ``ConditionalFacts``."""
    return RuleBasedAvailabilityService(
        repo=app.catalogue_repo,
        rules=load_availability_rules(),
        filings=app.filings,
        sec=app.sec,
        facts=facts,  # same interface, delegating
        artifacts=app.artifacts,
        ingestion=app.ingestion,
        clock=app.clock,
        fact_projection=default_projection(load_concept_groups()),
    )


# --- state and outcome ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True, slots=True)
class IssuerState:
    """What the stores say about one issuer (no SEC request)."""

    submissions_artifact_id: str | None
    accessions: dict[str, tuple[str, bool]]  # accession -> (form, is_amendment)
    latest_10k: str | None
    latest_10k_filing_id: str | None
    latest_10k_parsed: bool
    latest_10k_indexed: bool
    last_success: str | None
    tier: str | None
    companyfacts_artifact_id: str | None

    def brief(self) -> dict[str, Any]:
        """The report's view: everything but the accession list (its size only)."""
        out = {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if f.name != "accessions"}
        return {**out, "filings_registered": len(self.accessions)}


def issuer_state(app: Application, record: IssuerRecord) -> IssuerState:
    issuer = app.catalogue_repo.get_issuer(record.issuer_id) or record
    filings: list[Filing] = app.filings.list_filings(FilingQuery(issuer_ids=[record.issuer_id], limit=500))
    tenks = [f for f in filings if f.form_family is FormFamily.form_10k and not f.is_amendment]
    latest = max(tenks, key=lambda f: (f.filing_date, f.accession_number), default=None)
    run = app.catalogue_repo.latest_successful_availability(record.issuer_id)
    return IssuerState(
        submissions_artifact_id=str(issuer.latest_submissions_artifact_id) if issuer.latest_submissions_artifact_id else None,
        accessions={f.accession_number: (f.form, f.is_amendment) for f in filings},
        latest_10k=latest.accession_number if latest else None,
        latest_10k_filing_id=str(latest.filing_id) if latest else None,
        latest_10k_parsed=latest is not None and latest.stage_status.parse is StageStatus.succeeded,
        latest_10k_indexed=latest is not None and latest.stage_status.index is StageStatus.succeeded,
        last_success=run.result.check_time.isoformat() if run else None,
        tier=run.result.published_tier.value if run else None,
        companyfacts_artifact_id=str(run.companyfacts_artifact_id) if run and run.companyfacts_artifact_id else None,
    )


@dataclasses.dataclass(slots=True)
class IssuerReport:
    cik: str
    name: str
    issuer_id: str
    check: dict[str, Any]
    before: dict[str, Any]
    after: dict[str, Any] | None = None
    changes: list[str] = dataclasses.field(default_factory=list)
    new_filings: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    decisions: list[str] = dataclasses.field(default_factory=list)
    # unchanged | projected | projection_failed | fetch_failed | not_loaded | not_available | not_checked
    companyfacts: str = "not_checked"
    companyfacts_reason: str | None = None
    outstanding: list[str] = dataclasses.field(default_factory=list)
    download_problems: list[str] = dataclasses.field(default_factory=list)  # transient smoke-test failures


@dataclasses.dataclass(slots=True)
class DailySummary:
    run_id: str
    run_date: str
    started_at: str
    finished_at: str | None = None
    revision: str | None = None
    dry_run: bool = False
    scope: str = "full"  # full | limited (selected issuers, or downstream off): a limited run never completes the day
    lock: dict[str, Any] = dataclasses.field(default_factory=dict)
    status: str = "failed"  # succeeded | partial | failed | skipped | refused
    issuers_total: int = 0
    issuers_checked: int = 0
    issuers_failed: int = 0
    issuers_not_checked: int = 0
    changes: dict[str, int] = dataclasses.field(default_factory=dict)
    issuers: list[IssuerReport] = dataclasses.field(default_factory=list)
    downstream: dict[str, Any] = dataclasses.field(default_factory=dict)
    foreign_jobs: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    notes: list[str] = dataclasses.field(default_factory=list)
    write_set: tuple[str, ...] = WRITE_SET
    not_written: tuple[str, ...] = NOT_WRITTEN

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


# --- jobs: listing and ownership -------------------------------------------------------------------


def _pages(app: Application, *, requested_by: str | None = None) -> Iterator[JobStatusView]:
    offset = 0
    while True:
        page = app.jobs.list_jobs(requested_by=requested_by, limit=_PAGE, offset=offset)
        yield from page
        if len(page) < _PAGE:
            return
        offset += _PAGE


def _views(app: Application, ids: set[uuid.UUID]) -> list[JobStatusView]:
    ordered = sorted(ids, key=str)
    out: list[JobStatusView] = []
    for start in range(0, len(ordered), _PAGE):
        out += app.jobs.list_jobs(job_ids=ordered[start : start + _PAGE], limit=_PAGE)
    return out


def _is_ours(app: Application, view: JobStatusView, depth: int = 0) -> bool:
    """Queued by a daily-monitor run, or chained by a job that was (``chain:<job id>``)."""
    if view.requested_by.startswith(f"{REQUESTER_PREFIX}:"):
        return True
    if view.requested_by.startswith("chain:") and depth < 3:
        try:
            parent = app.jobs.get(uuid.UUID(view.requested_by.removeprefix("chain:")))
        except ValueError:
            return False
        return parent is not None and _is_ours(app, parent, depth + 1)
    return False


def _foreign_downstream_jobs(app: Application) -> list[dict[str, Any]]:
    """Queued or running ingest/index jobs of other requesters: reported, never run by the monitor."""
    return [
        {"job_id": str(job.job_id), "type": job.job_type.value, "status": job.status.value, "requested_by": job.requested_by}
        for job in _pages(app)
        if job.job_type in DOWNSTREAM_TYPES and job.status in _ACTIVE and not _is_ours(app, job)
    ]


# --- the lock: one never-due ingestion_job row per run ---------------------------------------------


class DailyLock:
    """Mutual exclusion between daily-monitor runs, and the durable record of each run.

    Each run enqueues one ``availability_refresh`` row with requester ``daily-monitor:lock``, scheduled
    in 2999 so that no worker ever leases it, and leases that row by id. The idempotency key is a global
    run number (``daily-sec-monitor:run:<n>``): two runs that start together compute the same number,
    and the key lets only one of them in. ``subject_key`` records the run date and scope; the day is
    done when a full run's row for that date succeeded.
    """

    def __init__(self, app: Application, run_date: date, worker_id: str, *, force: bool = False, full: bool = True) -> None:
        self._app = app
        self._worker_id = worker_id
        self._force = force
        self._full = full
        self.day_key = f"{LOCK_PREFIX}:{run_date.isoformat()}"
        self.subject = self.day_key if full else f"{self.day_key}:limited"
        self.key: str | None = None
        self.job: LeasedJob | None = None
        self.lost = False  # the lease could not be renewed: another process may have taken over
        self.released: bool | None = None
        self._stop = threading.Event()
        self._renewer: threading.Thread | None = None

    def _rows(self) -> list[JobStatusView]:
        return list(_pages(self._app, requested_by=LOCK_REQUESTER))

    def _retire(self, job_id: uuid.UUID, reason: str) -> bool:
        """Close a lock row that was enqueued but never leased (its run stopped in between)."""
        if self._app.jobs.lease_job(job_id, self._worker_id, lease_s=60) is None:
            return False
        self._app.jobs.complete(job_id, _failure("orphaned", reason), worker_id=self._worker_id)
        return True

    def acquire(self) -> tuple[str, dict[str, Any]]:
        """``acquired`` | ``already_done`` | ``in_progress`` | ``unavailable``, with details."""
        queue = self._app.jobs
        # Recovery of crashed runs only: an expired lock lease ends as dead_letter (max_attempts 1). Narrowed to the
        # monitor's lock rows, so another requester's job is never moved.
        queue.sweep_expired(requested_by=LOCK_REQUESTER)
        rows = self._rows()
        now = self._app.clock.now()
        details: dict[str, Any] = {"day": self.day_key, "scope": "full" if self._full else "limited"}
        retired: list[str] = []
        for row in rows:
            if row.status is JobStatus.running:
                return "in_progress", {**details, "job_id": str(row.job_id), "reason": "another daily-monitor run holds the lock"}
            if row.status is JobStatus.queued:
                if now - row.created_at < STARTING_GRACE:
                    return "in_progress", {**details, "job_id": str(row.job_id), "reason": "another daily-monitor run is starting"}
                if self._retire(row.job_id, "the run stopped before it took its lock"):
                    retired.append(str(row.job_id))
        if retired:
            details["retired_orphans"] = retired
        if self._full and not self._force:
            done = next((r for r in rows if r.subject_key == self.day_key and r.status is JobStatus.succeeded), None)
            if done is not None:
                return "already_done", {**details, "job_id": str(done.job_id)}
        number = len(rows) + 1
        for _ in range(50):
            key = f"{LOCK_PREFIX}:run:{number}"
            ref = queue.enqueue(
                JobSpec(
                    job_type=JobType.availability_refresh,
                    subject_type=JobSubjectType.global_,
                    subject_key=self.subject,
                    idempotency_key=key,
                    requested_by=LOCK_REQUESTER,
                    max_attempts=1,
                    scheduled_at=NEVER_DUE,
                    payload={"issuer_ids": None, "download_test": True},
                )
            )
            if not ref.deduplicated:
                break
            if ref.status in _ACTIVE:
                return "in_progress", {**details, "job_id": str(ref.job_id), "reason": "another run took the same run number"}
            number += 1  # a terminal row already has this number (rows were removed): take the next one
        else:
            return "unavailable", {**details, "reason": "no free run number"}
        leased = queue.lease_job(ref.job_id, self._worker_id, lease_s=LOCK_LEASE_S)
        if leased is None:
            return "in_progress", {**details, "job_id": str(ref.job_id), "reason": "the lock row was taken"}
        self.job, self.key = leased, key
        rivals = [r for r in self._rows() if r.status is JobStatus.running and r.job_id != leased.job_id]
        if rivals:  # another run passed the checks at the same moment: both stand down, nothing ran twice
            self.release("refused", "another daily-monitor run started at the same moment")
            self.job = None
            return "in_progress", {**details, "job_id": str(rivals[0].job_id), "reason": "simultaneous start"}
        self._renewer = threading.Thread(target=self._renew, name="daily-monitor-lock", daemon=True)
        self._renewer.start()
        return "acquired", {**details, "key": key, "job_id": str(leased.job_id), "run_number": number}

    def _renew(self) -> None:
        while not self._stop.wait(LOCK_LEASE_S / 3):
            if self.job is None:
                return
            try:
                self._app.jobs.heartbeat(self.job.job_id, self._worker_id, lease_s=LOCK_LEASE_S)
            except CIIError:
                self.lost = True
                _log.warning("daily monitor lock renewal failed: the lease may have been lost")
                return

    def release(self, status: str, message: str) -> None:
        self._stop.set()
        if self._renewer is not None and self._renewer is not threading.current_thread():
            self._renewer.join(timeout=5)
        if self.job is None:
            return
        outcome = JobOutcome(outcome="succeeded") if status == "succeeded" else _failure(status, message)
        try:
            self._app.jobs.complete(self.job.job_id, outcome, worker_id=self._worker_id)
            self.released = True
        except CIIError:
            self.released = False
            _log.warning("daily monitor lock could not be completed: the lease was lost")


def _failure(status: str, message: str) -> JobOutcome:
    return JobOutcome(
        outcome="failed",
        error=ErrorPayload(code=ErrorCode.TOOL_FAILED, retryable=True, user_message=message[:300], details={"status": status}),
    )


# --- decisions ------------------------------------------------------------------------------------


def _detect(before: IssuerState, after: IssuerState) -> tuple[list[str], list[dict[str, Any]]]:
    changes: list[str] = []
    new = [
        {"accession": accession, "form": form, "amendment": amendment}
        for accession, (form, amendment) in sorted(after.accessions.items())
        if accession not in before.accessions
    ]
    if after.submissions_artifact_id != before.submissions_artifact_id:
        changes.append("submissions_snapshot_changed")
    if new:
        changes.append("new_filings")
    if any(item["amendment"] for item in new):
        changes.append("new_amendment")
    if after.latest_10k != before.latest_10k:
        changes.append("new_latest_10k")
    if after.companyfacts_artifact_id != before.companyfacts_artifact_id:
        changes.append("companyfacts_changed")
    if after.tier != before.tier:
        changes.append("tier_changed")
    return changes, new


def _work_needed(chain: JobHandlers, issuer_id: uuid.UUID, state: IssuerState) -> str | None:
    """``ingest`` | ``index`` | None: what the corpus rule still wants for the issuer's latest 10-K."""
    tier = PublishedTier(state.tier) if state.tier else None
    if tier is None or state.latest_10k is None:
        return None
    if not state.latest_10k_parsed:
        return "ingest" if tier in INGEST_TIERS else None
    if not state.latest_10k_indexed and chain.index_expected(issuer_id, tier):
        return "index"
    return None


def _retry_decision(app: Application, ref: JobRef | None, kind: str, own: set[uuid.UUID]) -> str:
    if ref is None:
        return f"retry_{kind}_not_possible: indexing is not configured or there is no serving index"
    if not ref.deduplicated:
        own.add(ref.job_id)
        return f"retry_{kind}"
    if ref.status in _ACTIVE:
        view = app.jobs.get(ref.job_id)
        if view is None or not _is_ours(app, view):
            return f"{kind}_retry_queued_by_other_requester: not run by the monitor"
        own.add(ref.job_id)
        return f"{kind}_retry_already_queued_today"
    if ref.status is JobStatus.succeeded:
        return f"{kind}_retry_succeeded_today_but_not_done: operator review"
    return f"{kind}_retry_failed_today: retried again on the next day"


def _queue_downstream(
    app: Application, chain: JobHandlers, issuer_id: uuid.UUID, state: IssuerState, requester: str,
    tier: PublishedTier, run_date: date, own: set[uuid.UUID], *, retry_failed_ingests: bool = False,
) -> str:
    """Queue through the existing chain and read the queue's answer, so that earlier work is judged by
    its real status: a failed index build (or one that left the filing unindexed) is retried once a
    day; a failed ingest is retried once a day when its cause can clear by itself, otherwise it waits
    for an operator; another requester's queued job is never run."""
    ref = chain.queue_latest_ingest(issuer_id, requested_by=requester, tier=tier)
    if ref is None:
        return "nothing_queued: indexing is not configured or there is no serving index"
    kind = "filing_ingest" if ref.job_type is JobType.filing_ingest else "index_build"
    if not ref.deduplicated:
        own.add(ref.job_id)
        return f"queue_{kind}"
    view = app.jobs.get(ref.job_id)
    if ref.status in _ACTIVE:
        if view is not None and _is_ours(app, view):
            own.add(ref.job_id)
            return f"{kind}_already_queued"
        return f"{kind}_queued_by_other_requester: not run by the monitor"
    assert state.latest_10k_filing_id is not None
    filing_id = uuid.UUID(state.latest_10k_filing_id)
    attempt = run_date.isoformat()
    if ref.job_type is JobType.index_build:  # failed, or "succeeded" while the filing is still unindexed
        return _retry_decision(app, chain.retry_index_build(filing_id, requested_by=requester, attempt_key=attempt), kind, own)
    code = view.last_error.code if view is not None and view.last_error is not None else None
    if ref.status is JobStatus.succeeded or code in TRANSIENT_INGEST_ERRORS or retry_failed_ingests:
        return _retry_decision(app, chain.retry_latest_ingest(filing_id, requested_by=requester, attempt_key=attempt), kind, own)
    return (
        f"ingest_previously_failed: operator review ({code.value if code else 'unknown cause'}); not retried "
        "automatically (after a fix: --retry-failed-ingests)"
    )


def _verify_searchable(app: Application, issuer_id: str, accession: str) -> dict[str, Any]:
    if app.retriever is None:
        return {"accession": accession, "status": "not_verified", "reason": "retrieval is not configured"}
    try:
        result = app.retriever.retrieve(
            RetrievalRequest(
                query_text="business risk factors operations",
                filters=RetrievalFilters(issuer_ids=[uuid.UUID(issuer_id)], accessions=[accession]),
                final_k=3,
            )
        )
    except CIIError as exc:
        return {"accession": accession, "status": "failed", "reason": exc.code.value}
    hits = [c for c in result.items if c.filing.accession_number == accession]
    return {"accession": accession, "status": "searchable" if hits else "not_found", "hits": len(hits)}


def run_downstream(
    app: Application,
    handlers_app: Application,
    own: set[uuid.UUID],
    run_id: str,
    *,
    deadline: float,
    progress: Progress,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run exactly the monitor's own jobs (and the jobs they chain) until none is left or the budget
    ends. A retry due within ten minutes is waited for, at most three times per run."""
    handlers = job_handlers(handlers_app)
    selected = {t: handlers[t] for t in DOWNSTREAM_TYPES if t in handlers}
    report: dict[str, Any] = {"jobs": [], "indexing_available": JobType.index_build in selected, "verification": [], "waited_s": 0.0}
    worker = Worker(app.jobs, selected, worker_id=f"{REQUESTER_PREFIX}-worker:{run_id[:8]}", events=app.job_events)
    known = set(own)
    if known:  # a job of ours left running by a crashed earlier run: its lease has expired, so it is queued again
        app.jobs.sweep_expired(job_ids=sorted(known, key=str))
    waits = 0
    while True:
        if time.monotonic() >= deadline:
            report["timed_out"] = True
            break
        queued = [v for v in _views(app, known) if v.status is JobStatus.queued and v.job_type in selected]
        now = app.clock.now()
        due = [v for v in queued if v.scheduled_at <= now]
        if due:
            target = min(due, key=lambda v: (v.priority, v.scheduled_at, v.created_at))
            ran = worker.run_job(target.job_id)
            if ran is None:  # taken in between by someone else: no longer ours to run
                known.discard(target.job_id)
                continue
            entry = {
                "job_id": str(ran.job.job_id), "type": ran.job.job_type.value, "subject": ran.job.subject_key,
                "attempt": ran.job.attempts, "outcome": ran.outcome.outcome,
                "error": ran.outcome.error.code.value if ran.outcome.error else None,
            }
            report["jobs"].append(entry)
            progress({"event": "downstream_job", **entry})
            known |= {c.job_id for c in app.jobs.list_jobs(requested_by=f"chain:{ran.job.job_id}", limit=_PAGE)}
            continue
        if not queued:
            break
        wait = max(0.0, (min(v.scheduled_at for v in queued) - now).total_seconds())
        if waits < MAX_IN_RUN_WAITS and wait <= MAX_IN_RUN_WAIT_S and time.monotonic() + wait < deadline:
            progress({"event": "downstream_wait", "seconds": wait})
            sleep(wait)
            waits += 1
            report["waited_s"] += wait
            continue
        break
    report["still_queued"] = sum(1 for v in _views(app, known) if v.status in _ACTIVE)
    report["own_jobs"] = len(known)
    return report


# --- the run --------------------------------------------------------------------------------------


def select_issuers(app: Application, ciks: Sequence[str] = (), max_issuers: int | None = None) -> list[IssuerRecord]:
    """The scheduled refresh's issuers in CIK order; ``ciks`` are zero-padded to ten digits."""
    issuers = sorted(research_refresh_issuers(app.catalogue_repo), key=lambda r: r.cik)
    if ciks:
        wanted = {c.strip().zfill(10) for c in ciks}
        issuers = [i for i in issuers if i.cik in wanted]
    if max_issuers is not None:
        issuers = issuers[: max(0, max_issuers)]
    return issuers


def _companyfacts_result(record: IssuerRecord, outcome: IssuerOutcome, facts: ConditionalFacts) -> str:
    if record.issuer_id in facts.failed:
        return "projection_failed"
    if record.issuer_id in facts.loaded:
        return "projected"
    if record.issuer_id in facts.skipped:
        return "unchanged"
    if outcome.companyfacts_http_status == 404:
        return "not_available"  # SEC has no Company Facts for this issuer
    if outcome.companyfacts_http_status != 200:
        return "fetch_failed"
    return "not_loaded"  # SEC answered 200, but the snapshot was neither stored nor valid: nothing was projected


def _transient_download_failures(app: Application, record: IssuerRecord, outcome: IssuerOutcome) -> list[str]:
    """The download smoke tests of today's stored availability run that failed for a transient cause."""
    stored = app.catalogue_repo.latest_availability(record.issuer_id)
    if stored is None or str(stored.result.run_id) != outcome.availability_run_id:
        return []
    tier = stored.result.published_tier.value
    return [
        f"download test of {test.accession_number} failed ({test.error_code.value}); tier {tier} may be understated"
        for test in stored.result.download_tests
        if test.outcome is DownloadTestStatus.failed and test.error_code in TRANSIENT_DOWNLOAD_ERRORS
    ]


def run_daily(
    app: Application,
    transport: ObservingTransport,
    *,
    run_date: date,
    dry_run: bool,
    ciks: Sequence[str] = (),
    max_issuers: int | None = None,
    downstream: bool = True,
    time_budget_s: float = 5400,
    force: bool = False,
    reproject_companyfacts: bool = False,
    retry_failed_ingests: bool = False,
    progress: Progress,
    sleep: Callable[[float], None] = time.sleep,
    on_start: Callable[[DailySummary], None] | None = None,
) -> DailySummary:
    run_id = str(uuid.uuid4())
    started = time.monotonic()
    deadline = started + time_budget_s
    summary = DailySummary(run_id=run_id, run_date=run_date.isoformat(), started_at=app.clock.now().isoformat(),
                           revision=_revision(), dry_run=dry_run)
    if on_start is not None:
        on_start(summary)
    full = not ciks and max_issuers is None and downstream
    summary.scope = "full" if full else "limited"
    lock = DailyLock(app, run_date, worker_id=f"{REQUESTER_PREFIX}:{run_id[:8]}", force=force, full=full)
    try:  # before the run holds its lock: a store failure ends the run as failed, with a report and no traceback
        issuers = select_issuers(app, ciks, max_issuers)
        summary.issuers_total = len(issuers)
        if not issuers:
            summary.status = "failed"
            summary.notes.append("no issuer selected: check the catalogue, the database and the --cik values")
            summary.finished_at = app.clock.now().isoformat()
            return summary
        if dry_run:
            summary.status = "succeeded"
            summary.notes.append("dry run: issuers selected, no SEC request, no write")
            summary.foreign_jobs = _foreign_downstream_jobs(app)
            summary.finished_at = app.clock.now().isoformat()
            return summary
        state, details = lock.acquire()
    except CIIError as exc:
        summary.status = "failed"
        summary.notes.append(f"the database or job queue is unavailable before the run started ({exc.code.value}); nothing was checked")
        _log.error("daily monitor could not start code=%s", exc.code.value)
        if lock.job is not None:  # the lock row was leased before the failure: close it (else its lease expires in an hour)
            lock.release("failed", "the run could not start")
        summary.finished_at = app.clock.now().isoformat()
        return summary
    summary.lock = {"state": state, **details}
    progress({"event": "lock", "state": state, **details})
    if state != "acquired":
        summary.status = "skipped" if state == "already_done" else "refused"
        summary.notes.append(f"lock {state}: no work done")
        summary.finished_at = app.clock.now().isoformat()
        return summary

    try:
        facts = ConditionalFacts(app, reproject=reproject_companyfacts)
        service = daily_availability_service(app, facts)
        handlers_app = dataclasses.replace(app, availability=service)  # the chain's eligibility pass projects conditionally too
        chain = JobHandlers(handlers_app)
        requester = f"{REQUESTER_PREFIX}:{run_id}"
        own: set[uuid.UUID] = set()
        counts: dict[str, int] = {}
        befores: dict[str, IssuerState] = {}
        summary.foreign_jobs = _foreign_downstream_jobs(app)

        for position, record in enumerate(issuers):
            if time.monotonic() >= deadline:
                summary.issuers_not_checked = len(issuers) - position
                summary.notes.append(f"time budget ended: {summary.issuers_not_checked} issuer(s) not checked")
                break
            before = issuer_state(app, record)
            befores[record.cik] = before
            facts.expect(record.issuer_id, frozenset(before.accessions))
            outcome: IssuerOutcome = refresh_issuer_availability(app, service, transport, record)
            report = IssuerReport(cik=record.cik, name=record.current_name, issuer_id=str(record.issuer_id),
                                  check=outcome.as_dict(), before=before.brief())
            if outcome.status == "succeeded":
                after = issuer_state(app, record)
                report.after = after.brief()
                report.changes, report.new_filings = _detect(before, after)
                report.companyfacts = _companyfacts_result(record, outcome, facts)
                report.companyfacts_reason = facts.reasons.get(record.issuer_id)
                report.download_problems = _transient_download_failures(app, record, outcome)
                need = _work_needed(chain, record.issuer_id, after)
                if need is not None and downstream:
                    assert after.tier is not None
                    decision = _queue_downstream(app, chain, record.issuer_id, after, requester, PublishedTier(after.tier),
                                                 run_date, own, retry_failed_ingests=retry_failed_ingests)
                    report.decisions.append(decision)
                elif need is not None:
                    report.decisions.append(f"no_downstream: {need} needed, downstream disabled for this run")
                if report.companyfacts == "projected":
                    report.decisions.append(f"project_companyfacts: {report.companyfacts_reason}")
                elif report.companyfacts == "projection_failed":
                    report.decisions.append("project_companyfacts failed: previous facts kept; projected again on the next run")
                elif report.companyfacts == "fetch_failed":
                    report.decisions.append("companyfacts_fetch_failed: figures not re-checked today")
                elif report.companyfacts == "not_loaded":
                    report.decisions.append("companyfacts_not_loaded: snapshot not stored or not valid; checked again on the next run")
                if report.download_problems:
                    report.decisions.append("download_test_failed_transiently: the day stays open; checked again on the next run")
                if report.new_filings and need is None:
                    report.decisions.append("new filings recorded; corpus rule ingests only the latest original 10-K")
                if not report.decisions:
                    report.decisions.append(
                        "no_change: availability recorded, nothing else done"
                        if not report.changes
                        else "recorded: " + ", ".join(report.changes) + "; no downstream operation needed"
                    )
                summary.issuers_checked += 1
                for change in report.changes:
                    counts[change] = counts.get(change, 0) + 1
            else:
                summary.issuers_failed += 1
                report.decisions.append("check_failed: previous successful check kept; overdue notice stays")
            summary.issuers.append(report)
            progress({"event": "issuer", "cik": record.cik, "status": outcome.status, "changes": report.changes,
                      "decisions": report.decisions})
        summary.changes = counts

        if downstream:
            summary.downstream = run_downstream(app, handlers_app, own, run_id, deadline=deadline, progress=progress, sleep=sleep)
            by_cik = {r.cik: r for r in issuers}
            for issuer in summary.issuers:
                if issuer.after is None:
                    continue
                record = by_cik[issuer.cik]
                fresh = issuer_state(app, record)
                need = _work_needed(chain, record.issuer_id, fresh)
                if need == "ingest":
                    issuer.outstanding.append(f"latest 10-K {fresh.latest_10k} is not ingested")
                elif need == "index":
                    reason = "" if app.index_service is not None else " (indexing is not configured)"
                    issuer.outstanding.append(f"latest 10-K {fresh.latest_10k} is not indexed{reason}")
                prior = befores[issuer.cik]
                newly_indexed = fresh.latest_10k_indexed and (not prior.latest_10k_indexed or prior.latest_10k != fresh.latest_10k)
                if newly_indexed and fresh.latest_10k:
                    summary.downstream["verification"].append(
                        {"cik": issuer.cik, **_verify_searchable(app, issuer.issuer_id, fresh.latest_10k)}
                    )
        else:
            summary.downstream = {"status": "disabled"}

        problems = _problems(summary, downstream)
        if summary.issuers_checked == 0:
            summary.status = "failed"
        elif problems:
            summary.status = "partial"
            summary.notes += [f"partial: {p}" for p in problems]
        else:
            summary.status = "succeeded"
    except Exception as exc:  # noqa: BLE001 - recorded, not raised: the summary, the report and the lock carry the failure
        summary.status = "failed"
        summary.notes.append(f"run aborted: {type(exc).__name__}")
        _log.error("daily monitor aborted exception_type=%s", type(exc).__name__)
    except BaseException:  # interrupted (Ctrl-C, or SIGTERM from a cancelled or timed-out job)
        summary.status = "failed"
        summary.notes.append("run interrupted: the day stays open, so a rerun does it again")
        raise
    finally:
        if lock.lost and summary.status == "succeeded":
            summary.status = "partial"
            summary.notes.append("partial: the run lost its lock lease")
        lock.release(summary.status, f"daily monitor {summary.status}: {summary.issuers_failed} issuer(s) failed")
        if lock.released is False and summary.status == "succeeded":
            summary.status = "partial"
            summary.notes.append("partial: the run's lock row could not be completed")
        summary.finished_at = app.clock.now().isoformat()
    return summary


def _problems(summary: DailySummary, downstream: bool) -> list[str]:
    problems: list[str] = []
    if summary.issuers_failed:
        problems.append(f"{summary.issuers_failed} issuer check(s) failed")
    if summary.issuers_not_checked:
        problems.append(f"{summary.issuers_not_checked} issuer(s) not checked")
    for issuer in summary.issuers:
        if issuer.companyfacts in ("projection_failed", "fetch_failed", "not_loaded"):
            problems.append(f"{issuer.cik}: company facts {issuer.companyfacts.replace('_', ' ')}")
        problems += [f"{issuer.cik}: {problem}" for problem in issuer.download_problems]
        if any(d.startswith("ingest_previously_failed") or "operator review" in d for d in issuer.decisions):
            problems.append(f"{issuer.cik}: operator review needed")
        if downstream:
            problems += [f"{issuer.cik}: {item}" for item in issuer.outstanding]
    jobs = summary.downstream.get("jobs", [])
    failed_jobs = [j for j in jobs if j["outcome"] in ("failed", "dead_letter")]
    if failed_jobs:
        problems.append(f"{len(failed_jobs)} downstream job(s) failed")
    if summary.downstream.get("still_queued"):
        problems.append(f"{summary.downstream['still_queued']} downstream job(s) still queued")
    unverified = [v for v in summary.downstream.get("verification", []) if v.get("status") != "searchable"]
    if unverified:
        problems.append(f"{len(unverified)} newly indexed filing(s) not found by retrieval")
    return problems


# --- report ---------------------------------------------------------------------------------------


def render_report(summary: DailySummary) -> str:
    downstream = {k: v for k, v in summary.downstream.items() if k not in ("jobs", "verification")}
    lines = [
        f"# Daily SEC monitor: {summary.run_date}",
        "",
        f"* **Status:** {summary.status}{' (dry run)' if summary.dry_run else ''} · scope {summary.scope}",
        f"* **Run:** `{summary.run_id}` · revision `{summary.revision or 'unknown'}` · {summary.started_at} → {summary.finished_at}",
        f"* **Lock:** {summary.lock.get('state', '—')} (`{summary.lock.get('key', summary.lock.get('day', '—'))}`)",
        (
            f"* **Issuers:** {summary.issuers_checked} checked against SEC, {summary.issuers_failed} failed, "
            f"{summary.issuers_not_checked} not checked, of {summary.issuers_total}"
        ),
        f"* **Changes:** {', '.join(f'{k} {v}' for k, v in sorted(summary.changes.items())) or 'none'}",
        f"* **Downstream:** {json.dumps(downstream, default=str)}",
        f"* **Other requesters' queued jobs (not run):** {len(summary.foreign_jobs)}",
        "",
    ]
    if summary.notes:
        lines += [f"> {note}" for note in summary.notes] + [""]
    notable = [i for i in summary.issuers if i.changes or i.outstanding or i.check.get("status") != "succeeded"
               or i.companyfacts in ("projected", "projection_failed", "fetch_failed")]
    lines += ["## Issuers with a change, a failure or outstanding work", "",
              "| CIK | Company | Check | Changes | Decisions | Outstanding |", "|---|---|---|---|---|---|"]
    for issuer in notable:
        check = issuer.check.get("status", "?") + (f" ({issuer.check.get('failure_code')})" if issuer.check.get("failure_code") else "")
        lines.append(f"| {issuer.cik} | {issuer.name} | {check} | {', '.join(issuer.changes) or '—'} | "
                     f"{'; '.join(issuer.decisions)} | {'; '.join(issuer.outstanding) or '—'} |")
    if not notable:
        lines.append("| — | no issuer changed, failed or has outstanding work | | | | |")
    jobs = summary.downstream.get("jobs", [])
    if jobs:
        lines += ["", "## Downstream jobs", "", "| Job | Type | Attempt | Outcome | Error |", "|---|---|---|---|---|"]
        lines += [f"| `{j['job_id'][:8]}` | {j['type']} | {j['attempt']} | {j['outcome']} | {j['error'] or '—'} |" for j in jobs]
    checks = summary.downstream.get("verification", [])
    if checks:
        lines += ["", "## Retrieval checks", "", "| CIK | Accession | Result |", "|---|---|---|"]
        lines += [f"| {v['cik']} | {v['accession']} | {v['status']} |" for v in checks]
    return "\n".join(lines) + "\n"


# --- entry point ----------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-daily-monitor", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="select issuers and inspect the queue: no SEC request, no write")
    parser.add_argument("--confirm-production", action="store_true", help="required when CII_ENVIRONMENT=production")
    parser.add_argument("--acknowledge-write-set", action="store_true", help="required for a real run")
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="run date (UTC); default: today")
    parser.add_argument("--cik", action="append", default=[], help="limit to these CIKs (repeatable; a limited run never completes the day)")
    parser.add_argument("--max-issuers", type=int, default=None, help="limit to the first N issuers by CIK (a limited run)")
    parser.add_argument("--no-downstream", action="store_true", help="monitor and record only; queue and run no jobs (a limited run)")
    parser.add_argument("--time-budget-minutes", type=float, default=90.0)
    parser.add_argument("--force-rerun", action="store_true", help="run again although today's full run succeeded")
    parser.add_argument("--reproject-companyfacts", action="store_true",
                        help="project every checked issuer's Company Facts (after a concept-group or extraction-version change)")
    parser.add_argument("--retry-failed-ingests", action="store_true",
                        help="retry (once today) latest-10-K ingests that failed for any cause: after an operator fixed it")
    parser.add_argument("--summary-json", type=Path, default=None)
    parser.add_argument("--report-md", type=Path, default=None)
    return parser


def _print(event: dict[str, Any]) -> None:
    print(json.dumps(event, default=str), flush=True)


def _terminate(signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)  # unwinds through run_daily's finally: the lock and the report are written


def main(
    argv: Sequence[str] | None = None,
    *,
    overrides: Overrides | None = None,
    env: dict[str, str] | None = None,
    progress: Progress = _print,
) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = settings_for_refresh(env)
    except ConfigurationError as exc:
        progress({"event": "daily_refused", "reasons": [str(exc)]})
        return EXIT_REFUSED
    configure_logging(settings.log_level, secret_values=secret_values(settings),
                      production=settings.environment == "production", stream=sys.stderr)
    problems = preflight(settings, confirm_production=args.confirm_production, dry_run=args.dry_run)
    if not args.dry_run and not args.acknowledge_write_set:
        problems.append("a real run needs --acknowledge-write-set (see the write set printed by --dry-run)")
    if args.max_issuers is not None and args.max_issuers < 1:
        problems.append("--max-issuers must be at least 1")
    if problems:
        progress({"event": "daily_refused", "reasons": problems})
        return EXIT_REFUSED
    base = overrides or Overrides()
    transport = ObservingTransport(base.sec_transport or _default_transport())
    app = build_application(settings, overrides=dataclasses.replace(base, sec_transport=transport))
    held: list[DailySummary] = []
    previous = signal.signal(signal.SIGTERM, _terminate) if threading.current_thread() is threading.main_thread() else None
    try:
        if app.database is None and overrides is None:
            progress({"event": "daily_refused", "reasons": ["the database is not reachable"]})
            return EXIT_REFUSED
        progress({"event": "write_set", "writes": list(WRITE_SET), "not_written": list(NOT_WRITTEN)})
        run_date = args.date or app.clock.now().astimezone(UTC).date()
        run_daily(
            app, transport, run_date=run_date, dry_run=args.dry_run, ciks=args.cik, max_issuers=args.max_issuers,
            downstream=not args.no_downstream, time_budget_s=args.time_budget_minutes * 60, force=args.force_rerun,
            reproject_companyfacts=args.reproject_companyfacts, retry_failed_ingests=args.retry_failed_ingests,
            progress=progress, on_start=held.append,
        )
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
        app.close()
        if held:  # also after an interruption: what was done is reported
            summary = held[0]
            if args.summary_json:
                args.summary_json.write_text(json.dumps(summary.as_dict(), indent=2, default=str), encoding="utf-8")
            if args.report_md:
                args.report_md.write_text(render_report(summary), encoding="utf-8")
            progress({"event": "daily_finished", "status": summary.status, "run_id": summary.run_id})
    summary = held[0]
    return {"succeeded": EXIT_OK, "skipped": EXIT_OK, "partial": EXIT_PARTIAL, "refused": EXIT_REFUSED}.get(summary.status, EXIT_FAILED)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "LOCK_REQUESTER",
    "NEVER_DUE",
    "NOT_WRITTEN",
    "WRITE_SET",
    "ConditionalFacts",
    "DailyLock",
    "DailySummary",
    "main",
    "render_report",
    "run_daily",
    "select_issuers",
]
