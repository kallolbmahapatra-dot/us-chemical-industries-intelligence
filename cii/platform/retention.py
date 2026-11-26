"""Retention garbage collection (E §7; G §11, §12; job type ``retention_gc``).

``RetentionService.run`` applies the deletion rules of the sealed data model, E §7, once. It is
idempotent (each rule deletes rows older than a cutoff, so a second run deletes nothing new) and
auditable: every rule records one ``ingestion_event`` with ``stage = gc`` that states the rule,
the cutoff, the number of rows deleted (or, in a dry run, the number that would be) and, when the
rule did not run, why. The events hold counts only, never row contents.

Rules and their periods
    ===================================  ==========================================  ========
    Data                                 Rule (E §7)                                 Status
    ===================================  ==========================================  ========
    visitor sessions, questions, steps,  deleted 30 days after the session's last    period is
    answer evidence (``chat_session``,   activity (D-24)                             owner
    ``query_run`` with origin ``ui``,                                                decision
    ``query_step``, ``answer_evidence``)                                             D-24
    ``sec_request_log``                  30 days                                     sealed
    ``ingestion_event``                  90 days; for corpus filings the latest      sealed
                                         event per filing and stage is kept
    ``ingestion_job`` (terminal)         90 days after it finished                   sealed
    ``model_usage_ledger``               180 days, after the daily view is exported  see below
                                         to reports
    stored artifacts (API snapshots,     14 / 30 days when unreferenced              see below
    superseded derived artifacts)
    ===================================  ==========================================  ========

Two rules are reported but deliberately **not** executed here:

* ``model_usage_ledger``: E §7 deletes only *after* the daily view is exported to reports. That
  export is not automated, so deleting would lose data the sealed rule keeps. The ledger holds no
  visitor identity (its ``query_run_id`` becomes NULL when the visitor's run is deleted), so
  keeping it longer is privacy-neutral. The run reports how many rows are past the period.
* stored artifacts: deleting a blob needs object-store write authorization and a reference check
  across frozen corpora, evaluation runs and the serving index; it is an owner-reviewed operation
  (``cii storage purge``), not an unattended job.

D-24 (the visitor period) is open. The service therefore takes the period from configuration
(``CII_RETENTION_VISITOR_DAYS``) and has **no default**: when it is unset, visitor records are not
deleted and the run says so in its event (``visitor_period_not_configured``). The start-up guard
reports the same gap, and the visitor advisory must not claim a retention period until the owner
approves one and it is configured.

Privileges: the PostgreSQL store runs as ``cii_worker`` (full access to the operational tables,
E §3.13). Agent records of evaluation runs are never touched: only ``origin = 'ui'`` runs are
deleted, and migration 0014's guard refuses any change to a terminal evaluation run's records.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.sql.elements import TextClause

from cii.contracts.base import JsonScalar
from cii.contracts.enums import EventStage, EventType
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase
from cii.platform.jobs.events import JobEvent, JobEventLog

VISITOR_DAYS_VARIABLE: Final = "CII_RETENTION_VISITOR_DAYS"
# E §7 (sealed, owner-approved package v0.9.3). Not configurable: a different period is a
# reviewed change of the data model, not a deployment setting.
SEC_REQUEST_LOG_DAYS: Final = 30
INGESTION_EVENT_DAYS: Final = 90
TERMINAL_JOB_DAYS: Final = 90
MODEL_USAGE_DAYS: Final = 180


class RetentionRule(StrEnum):
    visitor_records = "visitor_records"
    sec_request_log = "sec_request_log"
    ingestion_event = "ingestion_event"
    ingestion_job = "ingestion_job"
    model_usage_ledger = "model_usage_ledger"
    stored_artifacts = "stored_artifacts"


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """The periods one run applies. ``visitor_days`` is ``None`` until D-24 is decided."""

    visitor_days: int | None
    sec_request_log_days: int = SEC_REQUEST_LOG_DAYS
    ingestion_event_days: int = INGESTION_EVENT_DAYS
    terminal_job_days: int = TERMINAL_JOB_DAYS
    model_usage_days: int = MODEL_USAGE_DAYS

    def __post_init__(self) -> None:
        periods = (
            self.sec_request_log_days,
            self.ingestion_event_days,
            self.terminal_job_days,
            self.model_usage_days,
        )
        if self.visitor_days is not None and not 1 <= self.visitor_days <= 365:
            raise ValueError("visitor_days must be between 1 and 365")
        if any(days < 1 for days in periods):
            raise ValueError("retention periods must be at least one day")


@dataclass(frozen=True, slots=True)
class RuleOutcome:
    """What one rule did. ``rows`` counts deleted rows (would-be-deleted in a dry run)."""

    rule: RetentionRule
    executed: bool
    cutoff: datetime | None = None
    rows: Mapping[str, int] = field(default_factory=dict)
    skipped_reason: str | None = None

    @property
    def total(self) -> int:
        return sum(self.rows.values())


@dataclass(frozen=True, slots=True)
class RetentionReport:
    started_at: datetime
    dry_run: bool
    outcomes: tuple[RuleOutcome, ...]

    def outcome(self, rule: RetentionRule) -> RuleOutcome:
        return next(item for item in self.outcomes if item.rule is rule)


@runtime_checkable
class RetentionStore(Protocol):
    """Row deletion per rule. Each method deletes (or, with ``dry_run``, counts) and returns counts."""

    def visitor_records(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]: ...

    def sec_request_log(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]: ...

    def ingestion_events(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]: ...

    def terminal_jobs(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]: ...

    def model_usage_past(self, cutoff: datetime) -> dict[str, int]:
        """Count only: ledger rows older than ``cutoff`` (they are not deleted, see the module)."""
        ...


# --- PostgreSQL -----------------------------------------------------------------------------

# Visitor records: a session expires 30 days (D-24) after its last activity; its UI runs go with
# it (query_step and answer_evidence cascade; model_usage_ledger.query_run_id is SET NULL). UI runs
# whose session was already removed (session_id NULL) expire by their own creation time.
_VISITOR_RUNS_PREDICATE = """
    q.origin = 'ui'
    AND (
      q.session_id IN (SELECT s.session_id FROM cii.chat_session s WHERE s.last_active_at < :cutoff)
      OR (q.session_id IS NULL AND q.created_at < :cutoff)
    )
"""
_COUNT_VISITOR_RUNS = text(f"SELECT count(*) FROM cii.query_run q WHERE {_VISITOR_RUNS_PREDICATE}")
_DELETE_VISITOR_RUNS = text(f"DELETE FROM cii.query_run q WHERE {_VISITOR_RUNS_PREDICATE}")
_COUNT_VISITOR_DEPENDENTS = text(
    f"""
    SELECT
      (SELECT count(*) FROM cii.query_step st
        WHERE st.query_run_id IN (SELECT q.query_run_id FROM cii.query_run q WHERE {_VISITOR_RUNS_PREDICATE})),
      (SELECT count(*) FROM cii.answer_evidence ae
        WHERE ae.query_run_id IN (SELECT q.query_run_id FROM cii.query_run q WHERE {_VISITOR_RUNS_PREDICATE}))
    """
)
_COUNT_SESSIONS = text("SELECT count(*) FROM cii.chat_session WHERE last_active_at < :cutoff")
_DELETE_SESSIONS = text("DELETE FROM cii.chat_session WHERE last_active_at < :cutoff")

_COUNT_SEC_LOG = text("SELECT count(*) FROM cii.sec_request_log WHERE requested_at < :cutoff")
_DELETE_SEC_LOG = text("DELETE FROM cii.sec_request_log WHERE requested_at < :cutoff")

# For filings of any corpus manifest, the newest event per (filing, stage) is a retained summary.
_EVENTS_PREDICATE = """
    e.occurred_at < :cutoff
    AND NOT (
      e.filing_id IS NOT NULL
      AND EXISTS (SELECT 1 FROM cii.corpus_document cd WHERE cd.filing_id = e.filing_id)
      AND e.event_id = (
        SELECT max(e2.event_id) FROM cii.ingestion_event e2
         WHERE e2.filing_id = e.filing_id AND e2.stage = e.stage
      )
    )
"""
_COUNT_EVENTS = text(f"SELECT count(*) FROM cii.ingestion_event e WHERE {_EVENTS_PREDICATE}")
_DELETE_EVENTS = text(f"DELETE FROM cii.ingestion_event e WHERE {_EVENTS_PREDICATE}")

# Terminal jobs. discovery_run.job_id references ingestion_job without ON DELETE, so a job that a
# discovery run still names is kept (its run history is permanent, E §7).
_JOBS_PREDICATE = """
    j.status IN ('succeeded', 'failed', 'dead_letter', 'cancelled')
    AND coalesce(j.finished_at, j.created_at) < :cutoff
    AND NOT EXISTS (SELECT 1 FROM cii.discovery_run d WHERE d.job_id = j.job_id)
"""
_COUNT_JOBS = text(f"SELECT count(*) FROM cii.ingestion_job j WHERE {_JOBS_PREDICATE}")
_DELETE_JOBS = text(f"DELETE FROM cii.ingestion_job j WHERE {_JOBS_PREDICATE}")

_COUNT_USAGE = text("SELECT count(*) FROM cii.model_usage_ledger WHERE occurred_at < :cutoff")


class PostgresRetentionStore:
    """``RetentionStore`` over the operational tables (runs as ``cii_worker``)."""

    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def __repr__(self) -> str:
        return "PostgresRetentionStore()"

    def visitor_records(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        params = {"cutoff": cutoff}
        with self._database.transaction() as connection:
            steps, evidence = connection.execute(_COUNT_VISITOR_DEPENDENTS, params).one()
            if dry_run:
                runs = int(connection.execute(_COUNT_VISITOR_RUNS, params).scalar_one())
                sessions = int(connection.execute(_COUNT_SESSIONS, params).scalar_one())
            else:
                # Runs first, then sessions: deleting a session would otherwise SET NULL on the
                # very runs this statement is about to delete.
                runs = int(connection.execute(_DELETE_VISITOR_RUNS, params).rowcount)
                sessions = int(connection.execute(_DELETE_SESSIONS, params).rowcount)
        return {
            "chat_session": sessions,
            "query_run": runs,
            "query_step": int(steps),
            "answer_evidence": int(evidence),
        }

    def _apply(
        self,
        count: TextClause,
        delete: TextClause,
        table: str,
        cutoff: datetime,
        *,
        dry_run: bool,
    ) -> dict[str, int]:
        with self._database.transaction() as connection:
            if dry_run:
                rows = int(connection.execute(count, {"cutoff": cutoff}).scalar_one())
            else:
                rows = int(connection.execute(delete, {"cutoff": cutoff}).rowcount)
        return {table: rows}

    def sec_request_log(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        return self._apply(
            _COUNT_SEC_LOG, _DELETE_SEC_LOG, "sec_request_log", cutoff, dry_run=dry_run
        )

    def ingestion_events(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        return self._apply(
            _COUNT_EVENTS, _DELETE_EVENTS, "ingestion_event", cutoff, dry_run=dry_run
        )

    def terminal_jobs(self, cutoff: datetime, *, dry_run: bool) -> dict[str, int]:
        return self._apply(_COUNT_JOBS, _DELETE_JOBS, "ingestion_job", cutoff, dry_run=dry_run)

    def model_usage_past(self, cutoff: datetime) -> dict[str, int]:
        with self._database.transaction() as connection:
            rows = int(connection.execute(_COUNT_USAGE, {"cutoff": cutoff}).scalar_one())
        return {"model_usage_ledger": rows}


# --- service --------------------------------------------------------------------------------

VISITOR_PERIOD_NOT_CONFIGURED: Final = "visitor_period_not_configured"
USAGE_EXPORT_NOT_AUTOMATED: Final = "usage_export_not_automated"
ARTIFACT_GC_NEEDS_REVIEW: Final = "artifact_gc_needs_owner_review"


class RetentionService:
    """One retention run over a ``RetentionStore``; records a ``gc`` event per rule."""

    def __init__(
        self, store: RetentionStore, events: JobEventLog, *, clock: Clock | None = None
    ) -> None:
        self._store = store
        self._events = events
        self._clock = clock or SystemClock()

    def run(
        self, policy: RetentionPolicy, *, dry_run: bool = False, job_id: UUID | None = None
    ) -> RetentionReport:
        started = self._clock.now()
        store = self._store

        def cutoff(days: int) -> datetime:
            return started - timedelta(days=days)

        outcomes: list[RuleOutcome] = []
        if policy.visitor_days is None:
            outcomes.append(
                RuleOutcome(
                    RetentionRule.visitor_records,
                    executed=False,
                    skipped_reason=VISITOR_PERIOD_NOT_CONFIGURED,
                )
            )
        else:
            at = cutoff(policy.visitor_days)
            outcomes.append(
                RuleOutcome(
                    RetentionRule.visitor_records,
                    executed=True,
                    cutoff=at,
                    rows=store.visitor_records(at, dry_run=dry_run),
                )
            )
        for rule, days, apply in (
            (RetentionRule.sec_request_log, policy.sec_request_log_days, store.sec_request_log),
            (RetentionRule.ingestion_event, policy.ingestion_event_days, store.ingestion_events),
            (RetentionRule.ingestion_job, policy.terminal_job_days, store.terminal_jobs),
        ):
            at = cutoff(days)
            outcomes.append(
                RuleOutcome(rule, executed=True, cutoff=at, rows=apply(at, dry_run=dry_run))
            )
        usage_cutoff = cutoff(policy.model_usage_days)
        outcomes.append(
            RuleOutcome(
                RetentionRule.model_usage_ledger,
                executed=False,
                cutoff=usage_cutoff,
                rows=store.model_usage_past(usage_cutoff),
                skipped_reason=USAGE_EXPORT_NOT_AUTOMATED,
            )
        )
        outcomes.append(
            RuleOutcome(
                RetentionRule.stored_artifacts,
                executed=False,
                skipped_reason=ARTIFACT_GC_NEEDS_REVIEW,
            )
        )
        report = RetentionReport(started_at=started, dry_run=dry_run, outcomes=tuple(outcomes))
        for outcome in report.outcomes:
            self._events.record(_event(outcome, dry_run=dry_run, job_id=job_id))
        return report


def _event(outcome: RuleOutcome, *, dry_run: bool, job_id: UUID | None) -> JobEvent:
    details: dict[str, JsonScalar] = {
        "rule": outcome.rule.value,
        "dry_run": dry_run,
        "executed": outcome.executed,
    }
    if outcome.cutoff is not None:
        details["cutoff"] = outcome.cutoff.isoformat()
    for table, rows in sorted(outcome.rows.items()):
        if not outcome.executed:
            key = f"past_period_{table}"
        else:
            key = f"would_delete_{table}" if dry_run else f"deleted_{table}"
        details[key] = rows
    if outcome.skipped_reason is not None:
        details["skipped_reason"] = outcome.skipped_reason
    if outcome.executed:
        verb = "would delete" if dry_run else "deleted"
        message = f"Retention rule {outcome.rule.value}: {verb} {outcome.total} rows."
    else:
        message = f"Retention rule {outcome.rule.value} not executed ({outcome.skipped_reason})."
    return JobEvent(
        stage=EventStage.gc,
        event_type=EventType.succeeded if outcome.executed else EventType.skipped,
        job_id=job_id,
        message=message,
        details=details,
    )


__all__ = [
    "ARTIFACT_GC_NEEDS_REVIEW",
    "INGESTION_EVENT_DAYS",
    "MODEL_USAGE_DAYS",
    "SEC_REQUEST_LOG_DAYS",
    "TERMINAL_JOB_DAYS",
    "USAGE_EXPORT_NOT_AUTOMATED",
    "VISITOR_DAYS_VARIABLE",
    "VISITOR_PERIOD_NOT_CONFIGURED",
    "PostgresRetentionStore",
    "RetentionPolicy",
    "RetentionReport",
    "RetentionRule",
    "RetentionService",
    "RetentionStore",
    "RuleOutcome",
]
