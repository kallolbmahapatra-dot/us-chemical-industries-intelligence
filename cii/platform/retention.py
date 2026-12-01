"""Three-day visitor-history retention (ADR-0020).

Scope
    Only anonymous visitor sessions (``cii.chat_session``) and the UI-origin research history that
    belongs to them (``query_run`` with ``origin = 'ui'``, cascading to ``query_step`` and
    ``answer_evidence``). Nothing else is ever deleted: no CLI or evaluation history, no SEC, job,
    event or usage log, no issuer, filing, fact, calculation, chunk, index or source record.

Eligibility (the same predicate for preview and apply)
    A session is eligible when it is anonymous (``user_ref`` starts with ``anon:``), its
    ``last_active_at <= cutoff`` (cutoff = run start minus 3 days) and none of its query runs is
    still protected:

    * a run of another origin than ``ui`` (CLI history must not be rewritten);
    * a running run, or a run created or completed after the cutoff (the session was in use);
    * an evaluation-linked run, a run referenced by ``evaluation_result``, or a run referenced by
      ``model_usage_ledger``. Deleting a run would set the ledger row's ``query_run_id`` to NULL
      (``ON DELETE SET NULL``), and ADR-0020 leaves the ledger unchanged. ``cii_worker`` cannot see
      the evaluation rows (row-level security, no privilege), so these three are checked through
      the ``SECURITY DEFINER`` function ``cii.visitor_retention_session_protected`` (migration 0019).

    A protected session is retained whole, so deleting it never fires ``ON DELETE SET NULL`` on a
    record outside the policy. A UI run is deleted only together with an eligible session: runs
    without a session (``session_id IS NULL``) are **out of scope** and are never deleted, because
    ADR-0020 covers history *associated with* a qualifying session and defines no clock for them.
    Anonymous sessions past the cutoff that are kept because they are protected or in use are
    counted (``retained_sessions``) so that history kept beyond three days is visible, never silent.

Concurrency (PostgreSQL, READ COMMITTED, set explicitly on every batch)
    Each batch is one transaction:

    1. lock up to ``batch_size`` eligible sessions with ``FOR UPDATE OF s SKIP LOCKED``. A session
       being touched by a visitor (its row is locked by the uncommitted ``UPDATE``) is skipped; a
       touch committed before the lock is seen by the re-check PostgreSQL applies to a locked row;
    2. re-check eligibility of the locked sessions in a new statement. Once a session row is locked
       no visitor can update it and no new query run can reference it (the foreign-key check takes
       ``FOR KEY SHARE`` on the session, which conflicts with ``FOR UPDATE``), so this snapshot is
       final for the rest of the transaction;
    3. lock up to ``batch_size`` UI runs of the confirmed sessions (``SKIP LOCKED``);
    4. re-check the sessions once more. With their runs locked, no new ``evaluation_result`` or
       ledger row can reference those runs any more (foreign-key ``FOR KEY SHARE`` again), so a
       reference committed between steps 2 and 3 is seen here and the session is left alone;
    5. delete the locked runs of the sessions that passed step 4, then those sessions that no query
       run references any more;
    6. write the batch's audit event (counts only) **in the same transaction**: if the audit write
       fails, the batch's deletions roll back with it.

    A visitor request that arrives while a batch holds its session waits: every session-gated
    request first updates the session's activity, and that ``UPDATE`` needs the locked row.

    * If the batch deletes the session, the update matches no row. The session repository reports
      that (``SessionRepository.save`` returns ``False``) and the session service refuses the
      request as an invalid session before it does anything else: HTTP 401 ``SESSION_INVALID`` on
      the internal routes, 410 ``SESSION_EXPIRED`` on the public API. No research run starts, no
      model is called and nothing is stored without its session.
    * If the batch rolls back, the update applies to the surviving row and the request proceeds.
    * If the visitor's update comes first, the batch skips the locked row; once the update has
      committed the session is recent, and retention leaves it alone for three days. This is why
      a request that passed the session gate cannot lose its session to retention while it runs.

    The session gate is the guard that matters, not the foreign key: ``query_run.session_id``
    refuses a run of a deleted session, but the research agent logs a persistence failure and
    still returns its answer (``cii.agents.agent``: a persistence failure never changes the
    envelope), so without the gate the request would look accepted while nothing was stored. A
    session expires 24 hours after its last activity by default, so an eligible session's token
    is already refused; a still-valid token can meet a deleting batch only in deployments that
    set ``CII_API_SESSION_TTL_HOURS`` above 72.
    ``tests/integration/test_visitor_retention_race_pg.py`` runs both orders on two connections.

Restartability and audit
    Every committed batch carries its own audit event (stage ``gc``, rule ``visitor_history``,
    ``batch`` number, ``cutoff`` and deleted counts). A run that stops part-way (crash, database
    error) leaves only fully audited batches behind; the next run continues with what is still
    eligible. After the last batch the service writes one summary event; if that write fails the
    run raises (the job is not reported as succeeded) while the committed batches keep their own
    audit events. A dry run performs SELECTs only, in a ``READ ONLY`` transaction, and writes nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.contracts.base import JsonScalar
from cii.contracts.enums import EventStage, EventType
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase
from cii.platform.jobs.events import JobEvent, JobEventLog, insert_event

VISITOR_HISTORY_DAYS: Final = 3
DEFAULT_BATCH_SIZE: Final = 100
MAX_BATCH_SIZE: Final = 1000
POLICY: Final = "ADR-0020"
RULE: Final = "visitor_history"


@dataclass(frozen=True, slots=True)
class RetentionCounts:
    chat_session: int = 0
    query_run: int = 0
    query_step: int = 0
    answer_evidence: int = 0

    def __add__(self, other: RetentionCounts) -> RetentionCounts:
        return RetentionCounts(
            chat_session=self.chat_session + other.chat_session,
            query_run=self.query_run + other.query_run,
            query_step=self.query_step + other.query_step,
            answer_evidence=self.answer_evidence + other.answer_evidence,
        )

    @property
    def deleted_anything(self) -> bool:
        return bool(self.chat_session or self.query_run)


@dataclass(frozen=True, slots=True)
class RetentionReport:
    started_at: datetime
    cutoff: datetime
    dry_run: bool
    counts: RetentionCounts
    batches: int = 0  # committed deletion batches, each with its own audit event (apply only)
    # Anonymous sessions past the cutoff kept because they are protected or still in use (after the
    # run, for apply). Non-zero means some visitor history is kept longer than three days.
    retained_sessions: int = 0


@dataclass(frozen=True, slots=True)
class DeletionResult:
    counts: RetentionCounts
    batches: int


# One eligibility predicate, used by the preview, the lock and the re-check.
_SESSION_ELIGIBLE = """
    s.user_ref LIKE 'anon:%'
    AND s.last_active_at <= :cutoff
    AND NOT EXISTS (
      SELECT 1 FROM cii.query_run q
      WHERE q.session_id = s.session_id
        AND (
          q.origin <> 'ui'
          OR q.status = 'running'
          OR q.created_at > :cutoff
          OR q.completed_at > :cutoff
        )
    )
    AND NOT cii.visitor_retention_session_protected(s.session_id)
"""

# UI history of an eligible session (every run of such a session satisfies this; it is spelled
# out again so that a run is never deleted on the session predicate alone).
_RUN_ELIGIBLE = """
    q.origin = 'ui'
    AND q.eval_run_id IS NULL
    AND q.status <> 'running'
    AND q.created_at <= :cutoff
    AND (q.completed_at IS NULL OR q.completed_at <= :cutoff)
"""

_LOCK_SESSIONS = text(f"""
    SELECT s.session_id
    FROM cii.chat_session s
    WHERE {_SESSION_ELIGIBLE}
      AND NOT (s.session_id = ANY(CAST(:skip AS uuid[])))
    ORDER BY s.last_active_at, s.session_id
    LIMIT :batch_size
    FOR UPDATE OF s SKIP LOCKED
""")

_CONFIRM_SESSIONS = text(f"""
    SELECT s.session_id
    FROM cii.chat_session s
    WHERE s.session_id = ANY(CAST(:session_ids AS uuid[]))
      AND {_SESSION_ELIGIBLE}
    ORDER BY s.last_active_at, s.session_id
""")

_LOCK_RUNS = text(f"""
    SELECT q.query_run_id, q.session_id
    FROM cii.query_run q
    WHERE q.session_id = ANY(CAST(:session_ids AS uuid[]))
      AND {_RUN_ELIGIBLE}
    ORDER BY q.created_at, q.query_run_id
    LIMIT :batch_size
    FOR UPDATE OF q SKIP LOCKED
""")

_COUNT_ELIGIBLE = text(f"""
    WITH eligible_sessions AS (
      SELECT s.session_id FROM cii.chat_session s WHERE {_SESSION_ELIGIBLE}
    ),
    eligible_runs AS (
      SELECT q.query_run_id
      FROM cii.query_run q
      WHERE q.session_id IN (SELECT session_id FROM eligible_sessions)
        AND {_RUN_ELIGIBLE}
    )
    SELECT
      (SELECT count(*) FROM eligible_sessions) AS sessions,
      (SELECT count(*) FROM cii.chat_session s
         WHERE s.user_ref LIKE 'anon:%' AND s.last_active_at <= :cutoff
           AND s.session_id NOT IN (SELECT session_id FROM eligible_sessions)) AS retained,
      (SELECT count(*) FROM eligible_runs) AS runs,
      (SELECT count(*) FROM cii.query_step st
         WHERE st.query_run_id IN (SELECT query_run_id FROM eligible_runs)) AS steps,
      (SELECT count(*) FROM cii.answer_evidence ae
         WHERE ae.query_run_id IN (SELECT query_run_id FROM eligible_runs)) AS evidence
""")

_COUNT_RETAINED = text(f"""
    SELECT count(*)
    FROM cii.chat_session s
    WHERE s.user_ref LIKE 'anon:%' AND s.last_active_at <= :cutoff
      AND NOT ({_SESSION_ELIGIBLE})
""")

# The concurrency argument above relies on READ COMMITTED (each statement sees the commits made
# before it; a locked row is re-checked against its newest version). It is set explicitly so that
# a database or role default of REPEATABLE READ / SERIALIZABLE cannot change the semantics.
_READ_COMMITTED = text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
_READ_ONLY = text("SET TRANSACTION READ ONLY")

_COUNT_DEPENDENTS = text("""
    SELECT
      (SELECT count(*) FROM cii.query_step WHERE query_run_id = ANY(CAST(:run_ids AS uuid[]))),
      (SELECT count(*) FROM cii.answer_evidence WHERE query_run_id = ANY(CAST(:run_ids AS uuid[])))
""")

_DELETE_RUNS = text("""
    DELETE FROM cii.query_run
    WHERE query_run_id = ANY(CAST(:run_ids AS uuid[]))
""")

# Only sessions that no query run references any more (of any origin) and that are not protected:
# deleting such a session fires no ON DELETE SET NULL on a record outside the policy.
_DELETE_SESSIONS = text("""
    DELETE FROM cii.chat_session s
    WHERE s.session_id = ANY(CAST(:session_ids AS uuid[]))
      AND NOT EXISTS (SELECT 1 FROM cii.query_run q WHERE q.session_id = s.session_id)
      AND NOT cii.visitor_retention_session_protected(s.session_id)
""")


def _uuid(value: object) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


def _ids(values: Sequence[object]) -> list[UUID]:
    return [_uuid(value) for value in values]


class PostgresVisitorRetentionStore:
    """Bounded PostgreSQL deletion. Run it on the least-privilege ``cii_worker`` connection."""

    def __init__(
        self,
        database: TransactionalDatabase,
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        clock: Clock | None = None,
    ) -> None:
        if not 1 <= batch_size <= MAX_BATCH_SIZE:
            raise ValueError(f"batch_size must be between 1 and {MAX_BATCH_SIZE}")
        self._database = database
        self._batch_size = batch_size
        self._clock = clock or SystemClock()

    def preview(self, cutoff: datetime) -> tuple[RetentionCounts, int]:
        """What an apply at ``cutoff`` would delete, and how many sessions it would retain."""
        with self._database.transaction() as connection:
            connection.execute(_READ_ONLY)  # the database itself refuses any write in a preview
            row = connection.execute(_COUNT_ELIGIBLE, {"cutoff": cutoff}).one()
        counts = RetentionCounts(
            chat_session=int(row.sessions),
            query_run=int(row.runs),
            query_step=int(row.steps),
            answer_evidence=int(row.evidence),
        )
        return counts, int(row.retained)

    def retained(self, cutoff: datetime) -> int:
        """Anonymous sessions past ``cutoff`` that are kept because they are protected or in use."""
        with self._database.transaction() as connection:
            connection.execute(_READ_ONLY)
            return int(connection.execute(_COUNT_RETAINED, {"cutoff": cutoff}).scalar_one())

    # --- the steps of one batch (separate methods so that tests can interleave other sessions) ---

    def _lock_sessions(
        self, connection: Connection, cutoff: datetime, skip: set[UUID]
    ) -> list[UUID]:
        params = {
            "cutoff": cutoff,
            "batch_size": self._batch_size,
            "skip": [str(session_id) for session_id in skip],
        }
        return _ids(list(connection.execute(_LOCK_SESSIONS, params).scalars()))

    def _confirm_sessions(
        self, connection: Connection, cutoff: datetime, locked: list[UUID]
    ) -> list[UUID]:
        params = {"cutoff": cutoff, "session_ids": [str(session_id) for session_id in locked]}
        return _ids(list(connection.execute(_CONFIRM_SESSIONS, params).scalars()))

    def _lock_runs(
        self, connection: Connection, cutoff: datetime, sessions: list[UUID]
    ) -> list[tuple[UUID, UUID]]:
        """Lock up to ``batch_size`` UI runs of ``sessions``: (query_run_id, session_id) pairs."""
        rows = connection.execute(
            _LOCK_RUNS,
            {
                "cutoff": cutoff,
                "batch_size": self._batch_size,
                "session_ids": [str(session_id) for session_id in sessions],
            },
        ).all()
        return [(_uuid(row.query_run_id), _uuid(row.session_id)) for row in rows]

    def _delete_runs(self, connection: Connection, run_ids: list[UUID]) -> RetentionCounts:
        if not run_ids:
            return RetentionCounts()
        ids = [str(run_id) for run_id in run_ids]
        steps, evidence = connection.execute(_COUNT_DEPENDENTS, {"run_ids": ids}).one()
        deleted = connection.execute(_DELETE_RUNS, {"run_ids": ids}).rowcount
        return RetentionCounts(
            query_run=max(int(deleted or 0), 0),
            query_step=int(steps or 0),
            answer_evidence=int(evidence or 0),
        )

    def _delete_sessions(self, connection: Connection, sessions: list[UUID]) -> int:
        params = {"session_ids": [str(session_id) for session_id in sessions]}
        return max(int(connection.execute(_DELETE_SESSIONS, params).rowcount or 0), 0)

    def _audit(
        self,
        connection: Connection,
        *,
        cutoff: datetime,
        batch: int,
        counts: RetentionCounts,
        job_id: UUID | None,
    ) -> None:
        details: dict[str, JsonScalar] = {
            "policy": POLICY,
            "rule": RULE,
            "scope": "batch",
            "batch": batch,
            "retention_days": VISITOR_HISTORY_DAYS,
            "cutoff": cutoff.isoformat(),
            "deleted_chat_session": counts.chat_session,
            "deleted_query_run": counts.query_run,
            "deleted_query_step": counts.query_step,
            "deleted_answer_evidence": counts.answer_evidence,
        }
        insert_event(
            connection,
            JobEvent(
                stage=EventStage.gc,
                event_type=EventType.succeeded,
                job_id=job_id,
                message=(
                    f"Visitor-history retention batch {batch} deleted {counts.chat_session} "
                    f"sessions and {counts.query_run} query runs."
                ),
                details=details,
            ),
            occurred_at=self._clock.now(),
        )

    def delete(self, cutoff: datetime, *, job_id: UUID | None = None) -> DeletionResult:
        """Delete eligible visitor history in audited batches until nothing deletable is left.

        Terminates: every batch either deletes rows (finitely many) or adds the sessions it locked
        but could not process (their runs are locked by another cleanup) to ``skip``.
        """
        totals = RetentionCounts()
        batches = 0
        skip: set[UUID] = set()
        while True:
            with self._database.transaction() as connection:
                connection.execute(_READ_COMMITTED)
                locked = self._lock_sessions(connection, cutoff, skip)
                if not locked:
                    break
                confirmed = self._confirm_sessions(connection, cutoff, locked)
                counts = RetentionCounts()
                if confirmed:
                    runs = self._lock_runs(connection, cutoff, confirmed)
                    # References to the locked runs are final now: check the sessions again.
                    final = set(self._confirm_sessions(connection, cutoff, confirmed))
                    counts = self._delete_runs(
                        connection, [run_id for run_id, session_id in runs if session_id in final]
                    )
                    counts = counts + RetentionCounts(
                        chat_session=self._delete_sessions(
                            connection, [s for s in confirmed if s in final]
                        )
                    )
                if counts.deleted_anything:
                    batches += 1
                    self._audit(
                        connection, cutoff=cutoff, batch=batches, counts=counts, job_id=job_id
                    )
            totals = totals + counts
            if not counts.deleted_anything:
                skip.update(locked)
        return DeletionResult(counts=totals, batches=batches)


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
        if dry_run:
            preview, retained = self._store.preview(cutoff)
            return RetentionReport(started, cutoff, True, preview, retained_sessions=retained)
        result = self._store.delete(cutoff, job_id=job_id)
        counts = result.counts
        retained = self._store.retained(cutoff)
        # Every deletion is already audited by its batch event (same transaction). The summary
        # is written afterwards; if it fails, the error propagates so the run is not reported as
        # succeeded, and the batch events still prove what was deleted.
        self._events.record(
            JobEvent(
                stage=EventStage.gc,
                event_type=EventType.succeeded,
                job_id=job_id,
                message=(
                    f"Visitor-history retention finished: {result.batches} audited batches, "
                    f"{counts.chat_session} sessions and {counts.query_run} query runs deleted, "
                    f"{retained} sessions past the cutoff retained."
                ),
                details={
                    "policy": POLICY,
                    "rule": RULE,
                    "scope": "run",
                    "batches": result.batches,
                    "retention_days": VISITOR_HISTORY_DAYS,
                    "cutoff": cutoff.isoformat(),
                    "deleted_chat_session": counts.chat_session,
                    "deleted_query_run": counts.query_run,
                    "deleted_query_step": counts.query_step,
                    "deleted_answer_evidence": counts.answer_evidence,
                    "retained_chat_session": retained,
                },
            )
        )
        return RetentionReport(
            started, cutoff, False, counts, batches=result.batches, retained_sessions=retained
        )


__all__ = [
    "DEFAULT_BATCH_SIZE",
    "MAX_BATCH_SIZE",
    "POLICY",
    "RULE",
    "VISITOR_HISTORY_DAYS",
    "DeletionResult",
    "PostgresVisitorRetentionStore",
    "RetentionCounts",
    "RetentionReport",
    "VisitorRetentionService",
]
