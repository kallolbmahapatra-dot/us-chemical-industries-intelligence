"""Operator command: the daily SEC monitoring run with conditional downstream processing.

``python -m cii.cli.daily_monitor --dry-run``
``python -m cii.cli.daily_monitor --confirm-production --acknowledge-write-set [--date YYYY-MM-DD]``

One run follows this path:

    lock -> SEC monitoring (every research-eligible issuer) -> change detection -> processing decision
         -> conditional operations -> validation -> persistence -> report

Daily (every issuer, every run):
* fetch the issuer's SEC submissions. The process starts with an empty in-memory SEC cache, and an
  issuer counts as checked only when SEC answered HTTP 200 in this run;
* run the approved availability evaluation (``RuleBasedAvailabilityService``, unchanged rules,
  download test on). This records an ``availability_run``; a check that failed records nothing
  successful, so the issuer's overdue notice stays.

Conditional, only when a change justifies it:
* **Company Facts.** The snapshot is content-addressed. It is projected into ``financial_fact`` only
  when its artifact differs from the issuer's previous successful check (``ConditionalFacts``).
  Unchanged Company Facts are not re-projected.
* **Filings.** New accessions are detected by comparing the issuer's registered filings before and
  after the submissions refresh. Ingestion follows the existing corpus rule and the existing job
  chain (``JobHandlers.queue_latest_ingest``): the latest original 10-K, only when it is not
  ingested yet; an ingested but unindexed 10-K gets only its index build. 10-Qs, 8-Ks and amendments
  are detected and reported, and the corpus rule does not ingest them. Every queued job carries an
  idempotency key, so a filing is never ingested or indexed twice.
* **Indexing.** It happens only through the chain: ``filing_ingest`` queues ``index_build`` for the
  serving index after a successful ingest (incremental, scoped to the filing). After a successful
  build, a retrieval check confirms that the filing's chunks are searchable.

Reliability:
* **Lock.** One run per day. The run is itself the day's scheduled ``availability_refresh`` job
  (idempotency key ``daily-sec-monitor:<date>``), leased and renewed for the run's duration.
  * A second run while it is held is refused.
  * After a crash the lease expires, and the next run resumes it.
  * Once completed, a rerun on the same day is skipped unless ``--force-rerun`` is given.
* **Partial failure.** One issuer's failure never stops the others.
* **Downstream.** Jobs run in the existing worker, which provides bounded retries with backoff,
  dead-lettering and lease renewal. Only ``filing_ingest`` and ``index_build`` are leased, within a
  time budget.
* **Foreign jobs.** Queued jobs of those types that another requester created are not run. They are
  reported, and downstream processing is deferred.
* **Outcome.** The overall result is ``succeeded`` only when every issuer was checked and every
  downstream job and check succeeded. Otherwise it is ``partial`` (exit 3) or ``failed`` (exit 1).

What it never does: run a migration, change configuration, rebuild or activate an index, touch a
Qdrant collection other than the serving index's incremental build, or run jobs of other types.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import sys
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, date
from pathlib import Path
from typing import Any

from cii.app_services.composition import Application, Overrides, build_application, secret_values
from cii.app_services.jobs import JobHandlers, job_handlers, research_refresh_issuers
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
from cii.contracts.jobs import JobOutcome, JobSpec, LeasedJob
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest
from cii.observability.logging import configure_logging
from cii.platform.jobs.worker import Worker
from cii.xbrl.concept_groups import default_projection, load_concept_groups

_log = logging.getLogger(__name__)

EXIT_FAILED = 1
LOCK_PREFIX = "daily-sec-monitor"
REQUESTER_PREFIX = "daily-monitor"
LOCK_LEASE_S = 3600
DOWNSTREAM_TYPES = (JobType.filing_ingest, JobType.index_build)
_INGEST_TIERS = (PublishedTier.A, PublishedTier.B, PublishedTier.REVIEW_REQUIRED)
_ACTIVE = (JobStatus.queued, JobStatus.running)
Progress = Callable[[dict[str, Any]], None]

WRITE_SET: tuple[str, ...] = (
    (
        "everything the availability-only refresh writes (sec_request_log, source_artifact + storage, issuer and its "
        "observations, filing / filing_issuer registry rows, eligibility decisions on change, ingestion_event, "
        "availability_run)"
    ),
    (
        "ingestion_job: the day's monitoring job (the run lock) and, only on a detected need, filing_ingest / "
        "index_build jobs with idempotency keys"
    ),
    "financial_fact: only for issuers whose Company Facts snapshot changed since their previous successful check",
    (
        "only when a new latest 10-K is ingested: document_section, document_chunk, dense units and their artifacts, "
        "then an incremental index build of that filing into the serving index (Qdrant points and chunk_index_entry)"
    ),
)
NOT_WRITTEN: tuple[str, ...] = (
    "schema (no migration), configuration, retention, providers",
    "index creation, activation or rebuild; any collection other than the serving index",
    "financial_fact for issuers whose Company Facts did not change",
    "jobs of any other type; queued jobs created by other requesters",
)


# --- conditional Company Facts projection ---------------------------------------------------------


class ConditionalFacts:
    """Delegates to the application's fact service, except that ``load_companyfacts`` is skipped when
    the snapshot artifact equals the issuer's previous successful check (content-addressed: same
    artifact = same content). Everything else is the existing service, unchanged."""

    def __init__(self, inner: Any, previous: dict[uuid.UUID, uuid.UUID | None]) -> None:
        self._inner = inner
        self._previous = previous
        self.loaded: dict[uuid.UUID, dict[str, Any]] = {}
        self.skipped: set[uuid.UUID] = set()
        self.failed: dict[uuid.UUID, str] = {}

    def load_companyfacts(self, issuer_id: uuid.UUID, doc: Any, projection: Any) -> Any:
        if doc.snapshot_artifact_id is not None and self._previous.get(issuer_id) == doc.snapshot_artifact_id:
            self.skipped.add(issuer_id)
            return None
        try:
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
    companyfacts: str = "not_checked"  # unchanged | projected | projection_failed | not_checked


@dataclasses.dataclass(slots=True)
class DailySummary:
    run_id: str
    run_date: str
    started_at: str
    finished_at: str | None = None
    revision: str | None = None
    dry_run: bool = False
    lock: dict[str, Any] = dataclasses.field(default_factory=dict)
    status: str = "failed"  # succeeded | partial | failed | skipped | refused
    issuers_total: int = 0
    issuers_checked: int = 0
    issuers_failed: int = 0
    changes: dict[str, int] = dataclasses.field(default_factory=dict)
    issuers: list[IssuerReport] = dataclasses.field(default_factory=list)
    downstream: dict[str, Any] = dataclasses.field(default_factory=dict)
    notes: list[str] = dataclasses.field(default_factory=list)
    write_set: tuple[str, ...] = WRITE_SET
    not_written: tuple[str, ...] = NOT_WRITTEN

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


# --- the day's lock (the scheduled availability_refresh job) --------------------------------------


class DailyLock:
    """The day's scheduled ``availability_refresh`` job, leased by this run for its whole duration."""

    def __init__(self, app: Application, run_date: date, worker_id: str, *, force: bool) -> None:
        self._app = app
        self._worker_id = worker_id
        suffix = f":rerun-{uuid.uuid4().hex[:8]}" if force else ""
        self.key = f"{LOCK_PREFIX}:{run_date.isoformat()}{suffix}"
        self.job: LeasedJob | None = None
        self._stop = threading.Event()
        self._renewer: threading.Thread | None = None

    def acquire(self) -> tuple[str, dict[str, Any]]:
        """``acquired`` | ``already_done`` | ``in_progress`` | ``unavailable``, with details."""
        queue = self._app.jobs
        queue.sweep_expired()  # a crashed run's expired lease returns the day's job to the queue (recovery)
        ref = queue.enqueue(
            JobSpec(
                job_type=JobType.availability_refresh,
                subject_type=JobSubjectType.global_,
                subject_key="daily-sec-monitor",
                idempotency_key=self.key,
                requested_by=f"{REQUESTER_PREFIX}:scheduler",
                max_attempts=3,
                payload={"issuer_ids": None, "download_test": True},
            )
        )
        current = queue.get(ref.job_id)
        details = {"key": self.key, "job_id": str(ref.job_id), "deduplicated": ref.deduplicated}
        if current is not None and current.status is JobStatus.succeeded:
            return "already_done", details
        if current is not None and current.status is JobStatus.running:
            return "in_progress", details
        if current is not None and current.status in (JobStatus.failed, JobStatus.dead_letter):
            return "already_done", {**details, "previous_status": current.status.value}
        for _ in range(5):  # lease our own job; release any other due availability_refresh untouched
            leased = queue.lease(self._worker_id, job_types={JobType.availability_refresh}, lease_s=LOCK_LEASE_S)
            if leased is None:
                return "unavailable", {**details, "reason": "the day's job is not due (scheduled later or leased)"}
            if leased.job_id == ref.job_id:
                self.job = leased
                self._renewer = threading.Thread(target=self._renew, name="daily-monitor-lock", daemon=True)
                self._renewer.start()
                return "acquired", {**details, "attempt": leased.attempts}
            queue.complete(leased.job_id, JobOutcome(outcome="retry", retry_after_s=0), worker_id=self._worker_id)
        return "unavailable", {**details, "reason": "other availability_refresh jobs are due first"}

    def _renew(self) -> None:
        while not self._stop.wait(LOCK_LEASE_S / 3):
            if self.job is None:
                return
            try:
                self._app.jobs.heartbeat(self.job.job_id, self._worker_id, lease_s=LOCK_LEASE_S)
            except CIIError:
                _log.warning("daily monitor lock renewal failed")

    def release(self, status: str, message: str) -> None:
        self._stop.set()
        if self.job is None:
            return
        if status == "succeeded":
            outcome = JobOutcome(outcome="succeeded")
        else:
            outcome = JobOutcome(
                outcome="failed",
                error=ErrorPayload(code=ErrorCode.TOOL_FAILED, retryable=True, user_message=message[:300], details={"status": status}),
            )
        try:
            self._app.jobs.complete(self.job.job_id, outcome, worker_id=self._worker_id)
        except CIIError:
            _log.warning("daily monitor lock could not be completed")


# --- the run --------------------------------------------------------------------------------------


def _foreign_downstream_jobs(app: Application) -> list[dict[str, Any]]:
    foreign: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = app.jobs.list_jobs(limit=200, offset=offset)
        for job in page:
            if job.job_type in DOWNSTREAM_TYPES and job.status in _ACTIVE:
                ours = job.requested_by.startswith(f"{REQUESTER_PREFIX}:") or job.requested_by.startswith("chain:")
                if not ours:
                    foreign.append({"job_id": str(job.job_id), "type": job.job_type.value, "requested_by": job.requested_by})
        if len(page) < 200:
            return foreign
        offset += 200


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


def _queue_downstream(
    chain: JobHandlers, issuer_id: uuid.UUID, after: IssuerState, requester: str, tier: PublishedTier, run_date: date
) -> str:
    """Queue through the existing chain; read the queue's answer so a failed earlier job is never mistaken
    for done work: a failed index build is retried once per day, a failed ingest goes to operator review."""
    ref = chain.queue_latest_ingest(issuer_id, requested_by=requester, tier=tier)
    if ref is None:
        return "nothing_queued: no serving index or no original 10-K"
    kind = "filing_ingest" if ref.job_type is JobType.filing_ingest else "index_build"
    if not ref.deduplicated:
        return f"queue_{kind}"
    if ref.status in (JobStatus.queued, JobStatus.running):
        return f"{kind}_already_queued"
    if ref.status in (JobStatus.failed, JobStatus.dead_letter):
        if ref.job_type is JobType.index_build and after.latest_10k_filing_id:
            retry = chain.retry_index_build(uuid.UUID(after.latest_10k_filing_id), requested_by=requester, attempt_key=run_date.isoformat())
            return "retry_index_build" if retry is not None and not retry.deduplicated else "index_build_retry_already_queued_today"
        return "ingest_previously_failed: operator review (not retried automatically)"
    return f"{kind}_already_done"


def _verify_searchable(app: Application, issuer_ids: list[str], accession: str) -> dict[str, Any]:
    if app.retriever is None:
        return {"accession": accession, "status": "not_verified", "reason": "retrieval is not configured"}
    try:
        result = app.retriever.retrieve(
            RetrievalRequest(
                query_text="business risk factors operations",
                filters=RetrievalFilters(issuer_ids=[uuid.UUID(i) for i in issuer_ids[:12]], accessions=[accession]),
                final_k=3,
            )
        )
    except CIIError as exc:
        return {"accession": accession, "status": "failed", "reason": exc.code.value}
    hits = [c for c in result.items if c.filing.accession_number == accession]
    return {"accession": accession, "status": "searchable" if hits else "not_found", "hits": len(hits)}


def run_downstream(
    app: Application, run_id: str, *, deadline: float, progress: Progress
) -> dict[str, Any]:
    """Run the chain's jobs (only filing_ingest and index_build) until none is due or the budget ends."""
    handlers = job_handlers(app)
    selected = {t: handlers[t] for t in DOWNSTREAM_TYPES if t in handlers}
    report: dict[str, Any] = {"jobs": [], "indexing_available": JobType.index_build in selected, "verification": []}
    if not selected:
        report["status"] = "not_run"
        return report
    worker = Worker(app.jobs, selected, worker_id=f"{REQUESTER_PREFIX}-worker:{run_id[:8]}", events=app.job_events)
    while time.monotonic() < deadline:
        ran = worker.run_once()
        if ran is None:
            break
        entry = {
            "job_id": str(ran.job.job_id), "type": ran.job.job_type.value, "subject": ran.job.subject_key,
            "attempt": ran.job.attempts, "outcome": ran.outcome.outcome,
            "error": ran.outcome.error.code.value if ran.outcome.error else None,
        }
        report["jobs"].append(entry)
        progress({"event": "downstream_job", **entry})
    else:
        report["timed_out"] = True
    remaining = [
        j for j in app.jobs.list_jobs(limit=200)
        if j.job_type in DOWNSTREAM_TYPES and j.status in _ACTIVE
    ]
    report["still_queued"] = len(remaining)
    return report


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
    progress: Progress,
) -> DailySummary:
    run_id = str(uuid.uuid4())
    started = time.monotonic()
    summary = DailySummary(run_id=run_id, run_date=run_date.isoformat(), started_at=app.clock.now().isoformat(),
                           revision=_revision(), dry_run=dry_run)
    issuers = research_refresh_issuers(app.catalogue_repo)
    if ciks:
        wanted = set(ciks)
        issuers = [i for i in issuers if i.cik in wanted]
    if max_issuers is not None:
        issuers = issuers[:max_issuers]
    summary.issuers_total = len(issuers)
    if dry_run:
        summary.status = "succeeded"
        summary.notes.append("dry run: issuers selected, no SEC request, no write")
        summary.downstream = {"foreign_jobs": _foreign_downstream_jobs(app)}
        summary.finished_at = app.clock.now().isoformat()
        return summary

    lock = DailyLock(app, run_date, worker_id=f"{REQUESTER_PREFIX}:{run_id[:8]}", force=force)
    state, details = lock.acquire()
    summary.lock = {"state": state, **details}
    progress({"event": "lock", "state": state, **details})
    if state != "acquired":
        summary.status = "skipped" if state == "already_done" else "refused"
        summary.notes.append(f"lock {state}: no work done")
        summary.finished_at = app.clock.now().isoformat()
        return summary

    previous: dict[uuid.UUID, uuid.UUID | None] = {}
    befores: dict[str, IssuerState] = {}
    for record in issuers:
        before = issuer_state(app, record)
        befores[record.cik] = before
        previous[record.issuer_id] = uuid.UUID(before.companyfacts_artifact_id) if before.companyfacts_artifact_id else None
    facts = ConditionalFacts(app.facts, previous)
    service = daily_availability_service(app, facts)
    chain = JobHandlers(app)
    requester = f"{REQUESTER_PREFIX}:{run_id}"
    counts: dict[str, int] = {}
    try:
        for record in issuers:
            before = befores[record.cik]
            outcome: IssuerOutcome = refresh_issuer_availability(app, service, transport, record)
            report = IssuerReport(cik=record.cik, name=record.current_name, issuer_id=str(record.issuer_id),
                                  check=outcome.as_dict(), before=dataclasses.asdict(before))
            if outcome.status == "succeeded":
                after = issuer_state(app, record)
                report.after = dataclasses.asdict(after)
                report.changes, report.new_filings = _detect(before, after)
                if record.issuer_id in facts.failed:
                    report.companyfacts = "projection_failed"
                elif record.issuer_id in facts.loaded:
                    report.companyfacts = "projected"
                else:
                    report.companyfacts = "unchanged" if record.issuer_id in facts.skipped else "not_loaded"
                tier = PublishedTier(after.tier) if after.tier else None
                needs_ingest = after.latest_10k is not None and not after.latest_10k_parsed
                needs_index = after.latest_10k_parsed and not after.latest_10k_indexed
                if tier in _INGEST_TIERS and downstream and (needs_ingest or needs_index):
                    decision = _queue_downstream(chain, record.issuer_id, after, requester, tier, run_date)
                    report.decisions.append(decision)
                    if decision.startswith("ingest_previously_failed"):
                        summary.notes.append(f"{record.cik}: the latest 10-K's ingest failed earlier; operator review needed")
                elif needs_ingest or needs_index:
                    report.decisions.append("no_downstream: " + ("downstream disabled" if not downstream else f"tier {after.tier} not ingestible"))
                if report.companyfacts == "projected":
                    report.decisions.append("project_companyfacts: changed snapshot projected into financial_fact")
                elif report.companyfacts == "projection_failed":
                    report.decisions.append("project_companyfacts failed: previous facts kept")
                if report.new_filings and not (needs_ingest or needs_index):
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
            foreign = _foreign_downstream_jobs(app)
            if foreign:
                summary.downstream = {"status": "deferred", "foreign_jobs": foreign}
                summary.notes.append("downstream deferred: queued jobs from other requesters need operator review")
            else:
                deadline = started + time_budget_s
                summary.downstream = run_downstream(app, run_id, deadline=deadline, progress=progress)
                for issuer in summary.issuers:
                    if any(d.startswith(("queue_", "retry_")) for d in issuer.decisions):
                        fresh = issuer_state(app, next(r for r in issuers if r.cik == issuer.cik))
                        if fresh.latest_10k and fresh.latest_10k_indexed:
                            summary.downstream["verification"].append(
                                {"cik": issuer.cik, **_verify_searchable(app, [issuer.issuer_id], fresh.latest_10k)}
                            )
        else:
            summary.downstream = {"status": "disabled"}

        downstream_failed = any(j["outcome"] in ("failed", "dead_letter") for j in summary.downstream.get("jobs", [])) or any(
            d.startswith("ingest_previously_failed") for i in summary.issuers for d in i.decisions
        )
        downstream_pending = bool(summary.downstream.get("still_queued")) or summary.downstream.get("status") == "deferred"
        not_searchable = any(v.get("status") != "searchable" for v in summary.downstream.get("verification", []))
        if summary.issuers_checked == 0 and summary.issuers_total > 0:
            summary.status = "failed"
        elif summary.issuers_failed or downstream_failed or downstream_pending or not_searchable:
            summary.status = "partial"
        else:
            summary.status = "succeeded"
    except Exception as exc:  # the lock is always released with the real outcome
        summary.status = "failed"
        summary.notes.append(f"run aborted: {type(exc).__name__}")
        raise
    finally:
        summary.finished_at = app.clock.now().isoformat()
        lock.release(summary.status, f"daily monitor {summary.status}: {summary.issuers_failed} issuer(s) failed")
    return summary


# --- report ---------------------------------------------------------------------------------------


def render_report(summary: DailySummary) -> str:
    lines = [
        f"# Daily SEC monitor: {summary.run_date}",
        "",
        f"* **Status:** {summary.status}{' (dry run)' if summary.dry_run else ''}",
        f"* **Run:** `{summary.run_id}` · revision `{summary.revision or 'unknown'}` · {summary.started_at} → {summary.finished_at}",
        f"* **Lock:** {summary.lock.get('state', '—')} (`{summary.lock.get('key', '—')}`)",
        f"* **Issuers:** {summary.issuers_checked} checked against SEC, {summary.issuers_failed} failed, of {summary.issuers_total}",
        f"* **Changes:** {', '.join(f'{k} {v}' for k, v in sorted(summary.changes.items())) or 'none'}",
        f"* **Downstream:** {json.dumps({k: v for k, v in summary.downstream.items() if k != 'jobs'}, default=str)}",
        "",
    ]
    if summary.notes:
        lines += [f"> {note}" for note in summary.notes] + [""]
    changed = [i for i in summary.issuers if i.changes or i.check.get("status") != "succeeded"]
    lines += ["## Issuers with a change or a failure", "", "| CIK | Company | Check | Changes | Decisions |", "|---|---|---|---|---|"]
    for issuer in changed:
        check = issuer.check.get("status", "?") + (f" ({issuer.check.get('failure_code')})" if issuer.check.get("failure_code") else "")
        lines.append(f"| {issuer.cik} | {issuer.name} | {check} | {', '.join(issuer.changes) or '—'} | {'; '.join(issuer.decisions)} |")
    if not changed:
        lines.append("| — | no issuer changed and none failed | | | |")
    jobs = summary.downstream.get("jobs", [])
    if jobs:
        lines += ["", "## Downstream jobs", "", "| Job | Type | Outcome | Error |", "|---|---|---|---|"]
        lines += [f"| `{j['job_id'][:8]}` | {j['type']} | {j['outcome']} | {j['error'] or '—'} |" for j in jobs]
    return "\n".join(lines) + "\n"


# --- entry point ----------------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cii-daily-monitor", description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="select issuers and inspect the queue: no SEC request, no write")
    parser.add_argument("--confirm-production", action="store_true", help="required when CII_ENVIRONMENT=production")
    parser.add_argument("--acknowledge-write-set", action="store_true", help="required for a real run")
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="run date (UTC); default: today")
    parser.add_argument("--cik", action="append", default=[], help="limit to these CIKs (repeatable)")
    parser.add_argument("--max-issuers", type=int, default=None)
    parser.add_argument("--no-downstream", action="store_true", help="monitor and record only; queue and run no jobs")
    parser.add_argument("--time-budget-minutes", type=float, default=90.0)
    parser.add_argument("--force-rerun", action="store_true", help="run again although today's run completed")
    parser.add_argument("--summary-json", type=Path, default=None)
    parser.add_argument("--report-md", type=Path, default=None)
    return parser


def _print(event: dict[str, Any]) -> None:
    print(json.dumps(event, default=str), flush=True)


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
    if problems:
        progress({"event": "daily_refused", "reasons": problems})
        return EXIT_REFUSED
    base = overrides or Overrides()
    transport = ObservingTransport(base.sec_transport or _default_transport())
    app = build_application(settings, overrides=dataclasses.replace(base, sec_transport=transport))
    try:
        if app.database is None and overrides is None:
            progress({"event": "daily_refused", "reasons": ["the database is not reachable"]})
            return EXIT_REFUSED
        progress({"event": "write_set", "writes": list(WRITE_SET), "not_written": list(NOT_WRITTEN)})
        run_date = args.date or app.clock.now().astimezone(UTC).date()
        summary = run_daily(
            app, transport, run_date=run_date, dry_run=args.dry_run, ciks=args.cik, max_issuers=args.max_issuers,
            downstream=not args.no_downstream, time_budget_s=args.time_budget_minutes * 60, force=args.force_rerun,
            progress=progress,
        )
    finally:
        app.close()
    if args.summary_json:
        args.summary_json.write_text(json.dumps(summary.as_dict(), indent=2, default=str), encoding="utf-8")
    if args.report_md:
        args.report_md.write_text(render_report(summary), encoding="utf-8")
    progress({"event": "daily_finished", "status": summary.status, "run_id": summary.run_id})
    return {"succeeded": EXIT_OK, "skipped": EXIT_OK, "partial": EXIT_PARTIAL, "refused": EXIT_REFUSED}.get(summary.status, EXIT_FAILED)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())


__all__ = [
    "NOT_WRITTEN",
    "WRITE_SET",
    "ConditionalFacts",
    "DailyLock",
    "DailySummary",
    "main",
    "render_report",
    "run_daily",
]

