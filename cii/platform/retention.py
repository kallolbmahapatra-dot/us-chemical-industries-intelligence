"""Three-day visitor-history retention (ADR-0020).

Only anonymous visitor sessions and their UI-origin research history are in scope.
Evaluation-linked runs, CLI/evaluation history, issuer/filing/fact data, and source
artifacts are never deleted by this service.

The cutoff is three days after chat_session.last_active_at. Orphaned UI runs
(session_id IS NULL) use their own created_at. Work is bounded and restartable:
each transaction locks at most one batch of sessions and query runs, deletes
runs first (their steps/evidence cascade), then removes sessions with no remaining
UI runs. A dry run performs SELECTs only and never writes an audit event.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import text

from cii.contracts.enums import EventStage, EventType
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase
from cii.platform.jobs.events import JobEvent, JobEventLog

VISITOR_HISTORY_DAYS: Final = 3
DEFAULT_BATCH_SIZE: Final = 100
MAX_BATCH_SIZE: Final = 1000


@dataclass(frozen=True, slots=True)
class RetentionCounts:
    chat_session: int = 0
    query_run: int = 0
    query_step: int = 0
    answer_evidence: int = 0


@dataclass(frozen=True, slots=True)
class RetentionReport:
    started_at: datetime
    cutoff: datetime
    dry_run: bool
    counts: RetentionCounts


_LOCK_EXPIRED_SESSIONS = text("""
    SELECT s.session_id
    FROM cii.chat_session s
    WHERE s.last_active_at <= :cutoff
      AND NOT EXISTS (
        SELECT 1 FROM cii.query_run q
        WHERE q.session_id = s.session_id
          AND q.origin = 'ui'
          AND (
            q.status = 'running'
            OR q.eval_run_id IS NOT NULL
            OR q.created_at > :cutoff
            OR q.completed_at > :cutoff
            OR EXISTS (SELECT 1 FROM cii.evaluation_result er WHERE er.query_run_id = q.query_run_id)
          )
      )
    ORDER BY s.last_active_at, s.session_id
    LIMIT :batch_size
    FOR UPDATE SKIP LOCKED
""")

_LOCK_ELIGIBLE_RUNS = text("""
    SELECT q.query_run_id
    FROM cii.query_run q
    WHERE q.origin = 'ui'
      AND q.eval_run_id IS NULL
      AND q.status <> 'running'
      AND q.created_at <= :cutoff
      AND (q.completed_at IS NULL OR q.completed_at <= :cutoff)
      AND NOT EXISTS (SELECT 1 FROM cii.evaluation_result er WHERE er.query_run_id = q.query_run_id)
      AND (
        q.session_id = ANY(CAST(:session_ids AS uuid[]))
        OR q.session_id IS NULL
      )
    ORDER BY q.created_at, q.query_run_id
    LIMIT :batch_size
    FOR UPDATE SKIP LOCKED
""")

_COUNT_ELIGIBLE = text("""
    WITH expired_sessions AS (
      SELECT session_id
      FROM cii.chat_session s
      WHERE s.last_active_at <= :cutoff
        AND NOT EXISTS (
          SELECT 1 FROM cii.query_run q
          WHERE q.session_id = s.session_id
            AND q.origin = 'ui'
            AND (
              q.status = 'running'
              OR q.eval_run_id IS NOT NULL
              OR q.created_at > :cutoff
              OR q.completed_at > :cutoff
              OR EXISTS (SELECT 1 FROM cii.evaluation_result er WHERE er.query_run_id = q.query_run_id)
            )
        )
    ),
    eligible_runs AS (
      SELECT q.query_run_id
      FROM cii.query_run q
      WHERE q.origin = 'ui'
        AND q.eval_run_id IS NULL
        AND q.status <> 'running'
        AND q.created_at <= :cutoff
        AND (q.completed_at IS NULL OR q.completed_at <= :cutoff)
        AND NOT EXISTS (SELECT 1 FROM cii.evaluation_result er WHERE er.query_run_id = q.query_run_id)
        AND (
          q.session_id IN (SELECT session_id FROM expired_sessions)
          OR q.session_id IS NULL
        )
    )
    SELECT
      (SELECT count(*) FROM expired_sessions) AS sessions,
      (SELECT count(*) FROM eligible_runs) AS runs,
      (SELECT count(*) FROM cii.query_step st
         WHERE st.query_run_id IN (SELECT query_run_id FROM eligible_runs)) AS steps,
      (SELECT count(*) FROM cii.answer_evidence ae
         WHERE ae.query_run_id IN (SELECT query_run_id FROM eligible_runs)) AS evidence
""")

_COUNT_DEPENDENTS = text("""
    SELECT
      (SELECT count(*) FROM cii.query_step WHERE query_run_id = ANY(CAST(:run_ids AS uuid[]))),
      (SELECT count(*) FROM cii.answer_evidence WHERE query_run_id = ANY(CAST(:run_ids AS uuid[])))
""")

_DELETE_RUNS = text("""
    DELETE FROM cii.query_run
    WHERE query_run_id = ANY(CAST(:run_ids AS uuid[]))
""")

_DELETE_SESSIONS = text("""
    DELETE FROM cii.chat_session s
    WHERE s.session_id = ANY(CAST(:session_ids AS uuid[]))
      AND NOT EXISTS (
        SELECT 1 FROM cii.query_run q
        WHERE q.session_id = s.session_id AND q.origin = 'ui'
      )
""")


class PostgresVisitorRetentionStore:
    """Bounded PostgreSQL deletion; use a least-privilege worker connection."""

    def __init__(self, database: TransactionalDatabase, *, batch_size: int = DEFAULT_BATCH_SIZE) -> None:
        if not 1 <= batch_size <= MAX_BATCH_SIZE:
            raise ValueError(f"batch_size must be between 1 and {MAX_BATCH_SIZE}")
        self._database = database
        self._batch_size = batch_size

    def preview(self, cutoff: datetime) -> RetentionCounts:
        with self._database.transaction() as connection:
            row = connection.execute(_COUNT_ELIGIBLE, {"cutoff": cutoff}).one()
        return RetentionCounts(
            chat_session=int(row.sessions),
            query_run=int(row.runs),
            query_step=int(row.steps),
            answer_evidence=int(row.evidence),
        )

    def delete(self, cutoff: datetime) -> RetentionCounts:
        totals = {
            "chat_session": 0,
            "query_run": 0,
            "query_step": 0,
            "answer_evidence": 0,
        }
        while True:
            with self._database.transaction() as connection:
                params = {"cutoff": cutoff, "batch_size": self._batch_size}
                session_ids = list(connection.execute(_LOCK_EXPIRED_SESSIONS, params).scalars())
                run_ids = list(
                    connection.execute(
                        _LOCK_ELIGIBLE_RUNS,
                        {**params, "session_ids": session_ids},
                    ).scalars()
                )
                if run_ids:
                    step_count, evidence_count = connection.execute(
                        _COUNT_DEPENDENTS, {"run_ids": run_ids}
                    ).one()
                    deleted_runs = connection.execute(
                        _DELETE_RUNS, {"run_ids": run_ids}
                    ).rowcount
                else:
                    step_count = evidence_count = deleted_runs = 0
                if session_ids:
                    deleted_sessions = connection.execute(
                        _DELETE_SESSIONS, {"session_ids": session_ids}
                    ).rowcount
                else:
                    deleted_sessions = 0
            totals["query_run"] += max(int(deleted_runs or 0), 0)
            totals["chat_session"] += max(int(deleted_sessions or 0), 0)
            totals["query_step"] += int(step_count or 0)
            totals["answer_evidence"] += int(evidence_count or 0)
            if not run_ids and not session_ids:
                break
            # SKIP LOCKED can leave rows for another concurrent cleanup run. If this
            # batch made no progress, stop and let the next daily/manual run retry.
            if not run_ids and not deleted_sessions:
                break
        return RetentionCounts(
            chat_session=totals["chat_session"],
            query_run=totals["query_run"],
            query_step=totals["query_step"],
            answer_evidence=totals["answer_evidence"],
        )


class VisitorRetentionService:
    """Apply or preview ADR-0020's fixed three-day visitor-history policy."""

    def __init__(
        self,
        store: PostgresVisitorRetentionStore,
        events: JobEventLog,
        *,
        clock: Clock | None = None,
    ) -> None:
        self._store = store
        self._events = events
        self._clock = clock or SystemClock()

    def run(self, *, dry_run: bool = True, job_id: UUID | None = None) -> RetentionReport:
        started = self._clock.now()
        cutoff = started - timedelta(days=VISITOR_HISTORY_DAYS)
        counts = self._store.preview(cutoff) if dry_run else self._store.delete(cutoff)
        report = RetentionReport(started, cutoff, dry_run, counts)
        if not dry_run:
            self._events.record(
                JobEvent(
                    stage=EventStage.gc,
                    event_type=EventType.succeeded,
                    job_id=job_id,
                    message=f"Three-day visitor-history retention deleted {counts.chat_session + counts.query_run} rows.",
                    details={
                        "rule": "visitor_history",
                        "retention_days": VISITOR_HISTORY_DAYS,
                        "cutoff": cutoff.isoformat(),
                        "deleted_chat_session": counts.chat_session,
                        "deleted_query_run": counts.query_run,
                        "deleted_query_step": counts.query_step,
                        "deleted_answer_evidence": counts.answer_evidence,
                    },
                )
            )
        return report


__all__ = [
    "DEFAULT_BATCH_SIZE",
    "MAX_BATCH_SIZE",
    "VISITOR_HISTORY_DAYS",
    "PostgresVisitorRetentionStore",
    "RetentionCounts",
    "RetentionReport",
    "VisitorRetentionService",
]
