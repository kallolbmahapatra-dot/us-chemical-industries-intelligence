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
    record outside the policy. A UI run is deleted only together with its eligible session, in the
    same transaction: a session and its history go together or not at all, so a session that is
    kept (it became active or protected in the meantime, or the run stopped) never has part of
    its history missing. Runs without a session (``session_id IS NULL``) are **out of scope** and
    are never deleted, because ADR-0020 covers history *associated with* a qualifying session and
    defines no clock for them.
    Anonymous sessions past the cutoff that are kept because they are protected or in use are
    counted (``retained_sessions``) so that history kept beyond three days is visible, never silent.
    An apply run also counts the sessions that were still eligible when it ended
    (``pending_sessions``): it met them while another transaction held the session row or one of
    its runs, left them whole, and the next run takes them. After a run the two counts together
    are every anonymous session past the cutoff that still exists.

Concurrency (PostgreSQL, READ COMMITTED, set explicitly on every batch)
    Each batch is one transaction:

    1. lock up to ``batch_size`` eligible sessions with ``FOR UPDATE OF s SKIP LOCKED``. A session
       being touched by a visitor (its row is locked by the uncommitted ``UPDATE``) is skipped; a
       touch committed before the lock is seen by the re-check PostgreSQL applies to a locked row;
    2. re-check eligibility of the locked sessions in a new statement. Once a session row is locked
       no visitor can update it and no new query run can reference it (the foreign-key check takes
       ``FOR KEY SHARE`` on the session, which conflicts with ``FOR UPDATE``), so this snapshot is
       final for the rest of the transaction;
    3. choose the sessions this batch deletes: whole sessions, in order, while their query runs
       fit in ``batch_size``. The first one is always taken, so a session with more runs than
       ``batch_size`` gets a batch of its own instead of being deleted piece by piece. The other
       confirmed sessions stay locked and untouched; a later batch of the same run takes them;
    4. lock every UI run of the chosen sessions (``SKIP LOCKED``);
    5. re-check the chosen sessions once more. With their runs locked, no new
       ``evaluation_result`` or ledger row can reference those runs any more (foreign-key
       ``FOR KEY SHARE`` again), so a reference committed between steps 2 and 4 is seen here and
       the session is left alone;
    6. for each session that passed step 5 **and** whose runs are all locked by this batch, delete
       its runs and then the session. A session with a run this batch could not lock (another
       transaction holds it) is left untouched, runs included, for a later run. If a session
       whose runs were deleted could not be deleted itself, the batch raises and rolls back: runs
       are never deleted without their session;
    7. write the batch's audit event (counts only) **in the same transaction**: if the audit write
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

Clock skew (apply fails closed; preview only reports)
    The cutoff is computed once per run from the application clock (the ``Clock`` port) of the
    machine that runs the job, so a clock running ahead by X moves the cutoff forward by X and
    makes sessions idle for less than three days eligible. Every deleting transaction therefore
    reads the database server's clock (``clock_timestamp()``) on its own connection before it locks
    anything, and refuses with ``RetentionClockSkewError`` when the application clock differs from
    it by more than ``MAX_CLOCK_SKEW`` in either direction, or when the run's cutoff is more than
    ``MAX_CLOCK_SKEW`` later than the database's own "now minus three days" (this checks the cutoff
    actually passed in, whichever clock produced it). The refusing transaction rolls back before
    it has deleted or audited anything; batches committed earlier in the same run (a clock stepped
    mid-run) keep their own audit events, and no run summary is written. A preview measures and
    reports the skew in its read-only transaction but never refuses.

    The cutoff is checked against the database clock, not taken from it. Reading the database
    clock once per run and using that as the cutoff would not weaken the concurrency argument
    below, which needs one fixed cutoff per run, bound as the same parameter in every lock and
    re-check statement and recorded verbatim as each audit event's ``cutoff``; writing
    ``now() - interval '3 days'`` into the SQL would break it (``now()`` is per transaction, so
    every batch would have its own cutoff and the audit ``cutoff`` would no longer name the run).
    It is not done because the database clock is not the clock that defines inactivity either:
    ``last_active_at`` is written by the web role from its own application clock. The guard bounds
    the cutoff to within ``MAX_CLOCK_SKEW`` of the database's, and the ``Clock`` port keeps the
    boundary testable at a fixed instant.

Restartability and audit
    Every committed batch carries its own audit event (stage ``gc``, rule ``visitor_history``,
    ``batch`` number, ``cutoff`` and deleted counts). A run that stops part-way (crash, database
    error) leaves only fully audited batches behind; the next run continues with what is still
    eligible. After the last batch the service writes one summary event; if that write fails the
    run raises (the job is not reported as succeeded) while the committed batches keep their own
    audit events. A dry run performs SELECTs only, in a ``READ ONLY`` transaction, and writes nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode, EventStage, EventType
from cii.contracts.errors import StorageError
from cii.platform.clock import Clock, SystemClock
from cii.platform.db import TransactionalDatabase
from cii.platform.jobs.events import JobEvent, JobEventLog, insert_event

VISITOR_HISTORY_DAYS: Final = 3
DEFAULT_BATCH_SIZE: Final = 100
MAX_BATCH_SIZE: Final = 1000
POLICY: Final = "ADR-0020"
RULE: Final = "visitor_history"
# The largest difference between the application and database clocks at which an apply run still
# deletes (see "Clock skew" above). Small against three days, large against network latency.
MAX_CLOCK_SKEW: Final = timedelta(seconds=60)


class RetentionClockSkewError(StorageError):
    """An apply run refused to delete because the application and database clocks disagree.

    Raised in a deleting transaction before it locks anything, so that transaction deletes nothing
    and writes no audit event. ``details`` holds only numbers: the measured skew, the cutoff's
    lead over the database's own cutoff, the limit (all in seconds) and how many batches the run
    had committed before the refusal (0 when nothing was deleted).
    """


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
    # Apply only: sessions still eligible when the run ended. The run could not take them (another
    # transaction held the session or one of its runs) and left them whole for the next run.
    pending_sessions: int = 0
    # Application clock minus database clock, in seconds (positive: the application clock is
    # ahead). Preview: measured in its read-only transaction and only reported; an apply with a
    # skew beyond ``max_clock_skew_seconds`` would refuse. Apply: the largest measured by its
    # deleting transactions, each of which refused to delete beyond that limit.
    clock_skew_seconds: float | None = None
    max_clock_skew_seconds: float = MAX_CLOCK_SKEW.total_seconds()


@dataclass(frozen=True, slots=True)
class PreviewResult:
    counts: RetentionCounts
    retained_sessions: int
    clock_skew: timedelta  # application minus database clock, read in the preview transaction


@dataclass(frozen=True, slots=True)
class DeletionResult:
    counts: RetentionCounts
    batches: int
    clock_skew: timedelta  # the largest (by magnitude) measured by the deleting transactions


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

# Every query run of a session, whatever its origin or state: a session is deleted only when this
# batch holds all of them (see ``PostgresVisitorRetentionStore._choose_sessions`` and ``delete``).
_COUNT_SESSION_RUNS = text("""
    SELECT q.session_id, count(*) AS runs
    FROM cii.query_run q
    WHERE q.session_id = ANY(CAST(:session_ids AS uuid[]))
    GROUP BY q.session_id
""")

# No LIMIT: the chosen sessions were sized to the batch already, and a session's runs are never
# split between batches.
_LOCK_RUNS = text(f"""
    SELECT q.query_run_id, q.session_id
    FROM cii.query_run q
    WHERE q.session_id = ANY(CAST(:session_ids AS uuid[]))
      AND {_RUN_ELIGIBLE}
    ORDER BY q.created_at, q.query_run_id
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

# The concurrency argument above relies on READ COMMITTED (each statement sees the commits made
# before it; a locked row is re-checked against its newest version). It is set explicitly so that
# a database or role default of REPEATABLE READ / SERIALIZABLE cannot change the semantics.
_READ_COMMITTED = text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
_READ_ONLY = text("SET TRANSACTION READ ONLY")

# The database server's clock when the statement runs. Not ``now()``: that is the start of the
# transaction, while ``clock_timestamp()`` is the reading closest to the application clock read
# right after the statement returns. Schema-qualified so that no search_path can redirect it.
_DATABASE_NOW = text("SELECT pg_catalog.clock_timestamp()")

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
# deleting such a session fires no ON DELETE SET NULL on a record outside the policy. ``delete``
# passes only sessions whose runs it has just deleted, and checks that every one of them went.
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


def _seconds(delta: timedelta) -> float:
    return round(delta.total_seconds(), 3)


def _refuse_clock_skew(
    *, clock_skew: timedelta, cutoff_lead: timedelta, committed_batches: int
) -> None:
    """Raise ``RetentionClockSkewError`` unless a deleting transaction may go ahead.

    ``clock_skew`` is the application clock minus the database clock; ``cutoff_lead`` is how much
    later the run's cutoff is than the database's own "now minus three days". Either beyond
    ``MAX_CLOCK_SKEW`` refuses (the skew in both directions, the lead only when positive: a cutoff
    earlier than the database's deletes less, and every batch after the first sees a smaller lead).
    """
    if abs(clock_skew) <= MAX_CLOCK_SKEW and cutoff_lead <= MAX_CLOCK_SKEW:
        return
    limit = MAX_CLOCK_SKEW.total_seconds()
    if abs(clock_skew) > MAX_CLOCK_SKEW:
        failure = "clock_skew"
        reason = (
            f"the application clock is {_seconds(clock_skew):+.3f} s off the database clock "
            f"(limit {limit:.0f} s)"
        )
    else:
        failure = "cutoff_ahead_of_database"
        reason = (
            f"the cutoff is {_seconds(cutoff_lead):.3f} s later than the database clock allows "
            f"(limit {limit:.0f} s)"
        )
    raise RetentionClockSkewError(
        ErrorCode.STORE_WRITE_FAILED,
        retryable=False,
        user_message=(
            f"Visitor-history retention refused to delete: {reason}. This batch deleted nothing "
            "and wrote no audit event. Synchronise the clock and rerun."
        ),
        details={
            "component": "retention",
            "failure": failure,
            "clock_skew_seconds": _seconds(clock_skew),
            "cutoff_lead_seconds": _seconds(cutoff_lead),
            "max_clock_skew_seconds": limit,
            "committed_batches": committed_batches,
        },
    )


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

    def preview(self, cutoff: datetime) -> PreviewResult:
        """What an apply at ``cutoff`` would delete, how many sessions it would retain, and the
        clock skew an apply would be judged by (reported only: a preview never refuses).

        The counts are read in one statement, so they describe the same moment. After an apply
        run they are what that run left behind and what is kept past the cutoff.
        """
        with self._database.transaction() as connection:
            connection.execute(_READ_ONLY)  # the database itself refuses any write in a preview
            _database_now, clock_skew = self._clock_skew(connection)
            row = connection.execute(_COUNT_ELIGIBLE, {"cutoff": cutoff}).one()
        counts = RetentionCounts(
            chat_session=int(row.sessions),
            query_run=int(row.runs),
            query_step=int(row.steps),
            answer_evidence=int(row.evidence),
        )
        return PreviewResult(counts, int(row.retained), clock_skew)

    def _clock_skew(self, connection: Connection) -> tuple[datetime, timedelta]:
        """The database clock, and the application clock minus it, read on ``connection``.

        The application clock is read after the database answers, so the round trip can only
        make the application clock look further ahead, never hide that it is.
        """
        database_now = connection.execute(_DATABASE_NOW).scalar_one()
        if not isinstance(database_now, datetime) or database_now.utcoffset() is None:
            raise StorageError(
                ErrorCode.STORE_READ_FAILED,
                retryable=False,
                user_message="Visitor-history retention could not read the database clock.",
                details={"component": "retention", "failure": "database_clock"},
            )
        return database_now, self._clock.now() - database_now

    def _check_clock(
        self, connection: Connection, cutoff: datetime, *, committed_batches: int
    ) -> timedelta:
        """Refuse this deleting transaction unless the clocks agree (see "Clock skew")."""
        database_now, clock_skew = self._clock_skew(connection)
        database_cutoff = database_now - timedelta(days=VISITOR_HISTORY_DAYS)
        _refuse_clock_skew(
            clock_skew=clock_skew,
            cutoff_lead=cutoff - database_cutoff,
            committed_batches=committed_batches,
        )
        return clock_skew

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

    def _choose_sessions(self, connection: Connection, confirmed: list[UUID]) -> dict[UUID, int]:
        """The confirmed sessions this batch deletes, each with the number of query runs it has.

        A session is deleted with all of its runs or not at all, so a batch takes whole sessions:
        in order, while their runs fit in ``batch_size``. The first one is always taken, so a
        session with more runs than ``batch_size`` gets a batch of its own. The count cannot
        change afterwards: the session row is locked, so no run can be added to it.
        """
        if not confirmed:
            return {}
        params = {"session_ids": [str(session_id) for session_id in confirmed]}
        runs = {
            _uuid(row.session_id): int(row.runs)
            for row in connection.execute(_COUNT_SESSION_RUNS, params)
        }
        chosen: dict[UUID, int] = {}
        room = self._batch_size
        for session_id in confirmed:
            count = runs.get(session_id, 0)
            if chosen and count > room:
                break
            chosen[session_id] = count
            room -= count
        return chosen

    def _lock_runs(
        self, connection: Connection, cutoff: datetime, sessions: list[UUID]
    ) -> list[tuple[UUID, UUID]]:
        """Lock every UI run of ``sessions`` that is free: (query_run_id, session_id) pairs."""
        rows = connection.execute(
            _LOCK_RUNS,
            {"cutoff": cutoff, "session_ids": [str(session_id) for session_id in sessions]},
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
        """Delete eligible visitor history in audited batches of whole sessions.

        A session and its runs are deleted in one transaction or not at all. A session examined
        under lock and found not deletable now (no longer eligible, or one of its runs is held by
        another transaction) is put in ``skip`` and left, untouched, to a later run.

        Every transaction first checks the clocks on its own connection and raises
        ``RetentionClockSkewError`` before it locks anything if they disagree (see "Clock skew").

        Terminates: every batch either deletes at least one session (finitely many) or adds at
        least one session to ``skip``.
        """
        totals = RetentionCounts()
        batches = 0
        skip: set[UUID] = set()
        worst_skew = timedelta(0)
        while True:
            with self._database.transaction() as connection:
                connection.execute(_READ_COMMITTED)
                skew = self._check_clock(connection, cutoff, committed_batches=batches)
                worst_skew = max(worst_skew, skew, key=abs)
                locked = self._lock_sessions(connection, cutoff, skip)
                if not locked:
                    break
                confirmed = self._confirm_sessions(connection, cutoff, locked)
                chosen = self._choose_sessions(connection, confirmed)
                doomed: set[UUID] = set()
                counts = RetentionCounts()
                if chosen:
                    runs = self._lock_runs(connection, cutoff, list(chosen))
                    # References to the locked runs are final now: check the sessions again.
                    final = set(self._confirm_sessions(connection, cutoff, list(chosen)))
                    held = Counter(session_id for _run_id, session_id in runs)
                    # Whole sessions only: still eligible, and every one of its runs is held here.
                    whole = [s for s in chosen if s in final and held[s] == chosen[s]]
                    doomed = set(whole)
                    counts = self._delete_runs(
                        connection, [run_id for run_id, session_id in runs if session_id in doomed]
                    )
                    removed = self._delete_sessions(connection, whole)
                    if removed != len(whole):
                        # Not reachable while the locks above hold. If it ever is, the batch must
                        # not commit runs deleted without their session: raising rolls it back.
                        raise StorageError(
                            ErrorCode.STORE_WRITE_FAILED,
                            retryable=False,
                            user_message=(
                                "Visitor-history retention stopped: a session could not be "
                                "deleted together with its history. Nothing of this batch was "
                                "deleted."
                            ),
                            details={"component": "retention", "failure": "partial_session"},
                        )
                    counts = counts + RetentionCounts(chat_session=removed)
                if counts.deleted_anything:
                    batches += 1
                    self._audit(
                        connection, cutoff=cutoff, batch=batches, counts=counts, job_id=job_id
                    )
            totals = totals + counts
            # Sessions this batch looked at and could not delete. Confirmed sessions it did not
            # choose (no room left in the batch) are not skipped: the next batch takes them.
            skip.update(set(locked) - set(confirmed))
            skip.update(set(chosen) - doomed)
        return DeletionResult(counts=totals, batches=batches, clock_skew=worst_skew)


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
            preview = self._store.preview(cutoff)
            return RetentionReport(
                started,
                cutoff,
                True,
                preview.counts,
                retained_sessions=preview.retained_sessions,
                clock_skew_seconds=_seconds(preview.clock_skew),
            )
        # Refuses (RetentionClockSkewError) before deleting when the clocks disagree.
        result = self._store.delete(cutoff, job_id=job_id)
        counts = result.counts
        # What is still there past the cutoff, read after the last batch: sessions the run could
        # not take (still eligible; the next run takes them) and sessions that are kept.
        left = self._store.preview(cutoff)
        retained = left.retained_sessions
        pending = left.counts.chat_session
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
                    f"{retained} sessions past the cutoff retained, {pending} still eligible and "
                    "left for the next run."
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
                    "pending_chat_session": pending,
                },
            )
        )
        return RetentionReport(
            started,
            cutoff,
            False,
            counts,
            batches=result.batches,
            retained_sessions=retained,
            pending_sessions=pending,
            clock_skew_seconds=_seconds(result.clock_skew),
        )


__all__ = [
    "DEFAULT_BATCH_SIZE",
    "MAX_BATCH_SIZE",
    "MAX_CLOCK_SKEW",
    "POLICY",
    "RULE",
    "VISITOR_HISTORY_DAYS",
    "DeletionResult",
    "PostgresVisitorRetentionStore",
    "PreviewResult",
    "RetentionClockSkewError",
    "RetentionCounts",
    "RetentionReport",
    "VisitorRetentionService",
]
