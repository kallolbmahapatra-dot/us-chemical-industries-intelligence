"""Three-day visitor-history retention (ADR-0020) against disposable PostgreSQL 0001-0019.

Every retention run here connects as ``cii_worker``, the role the job is meant to use; visitor
traffic is simulated as ``cii_app``. Only seed data is written by the superuser. Assertions read the
persisted database state, never just the returned counts. Nothing connects to a hosted database.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from psycopg.errors import RaiseException
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError

from cii.app_services.composition import Overrides, build_application
from cii.app_services.jobs import job_handlers
from cii.config import Settings
from cii.contracts.enums import JobSubjectType, JobType
from cii.contracts.errors import StorageError
from cii.contracts.jobs import JobSpec
from cii.platform import retention as retention_module
from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import InMemoryJobEventLog, JobEvent, PostgresJobEventLog
from cii.platform.jobs.worker import Worker
from cii.platform.migrations import current_revision, downgrade, head_revision, upgrade
from cii.platform.retention import (
    PostgresVisitorRetentionStore,
    RetentionCounts,
    VisitorRetentionService,
)
from tests.helpers import BASE_ENV
from tests.integration.pg import PgDatabase

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=3)
OLD = NOW - timedelta(days=5)
SHA = "a" * 64
DEV_CASE = "CII-US-001"


# --- seed helpers (superuser) ----------------------------------------------------------------


def _exec(db: PgDatabase, sql: str, **params: object) -> None:
    engine = db.engine()
    try:
        with engine.begin() as c:
            c.execute(text(sql), params)
    finally:
        engine.dispose()


def _scalar(db: PgDatabase, sql: str, **params: object) -> Any:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return c.execute(text(sql), params).scalar_one()
    finally:
        engine.dispose()


def _ids(db: PgDatabase, sql: str) -> set[str]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            return {str(value) for value in c.execute(text(sql)).scalars()}
    finally:
        engine.dispose()


def _session(
    c: Connection, session_id: uuid.UUID, last_active: datetime, *, ref: str | None = None
) -> None:
    c.execute(
        text(
            "INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
            "VALUES (:id, :ref, :created, :active)"
        ),
        {"id": session_id, "ref": ref or f"anon:{session_id}", "created": OLD - timedelta(days=5),
         "active": last_active},
    )


def _run(
    c: Connection,
    run_id: uuid.UUID,
    session_id: uuid.UUID | None,
    *,
    origin: str = "ui",
    status: str = "completed",
    created: datetime = OLD,
    completed: datetime | None = None,
    eval_run_id: uuid.UUID | None = None,
) -> None:
    c.execute(
        text(
            "INSERT INTO cii.query_run (query_run_id, session_id, origin, eval_run_id, query_sha256, "
            "graph_version, status, created_at, completed_at) VALUES (:id, :session, :origin, "
            ":eval, :sha, 'test-graph', :status, :created, :completed)"
        ),
        {"id": run_id, "session": session_id, "origin": origin, "eval": eval_run_id, "sha": SHA,
         "status": status, "created": created, "completed": completed},
    )


def _children(c: Connection, run_id: uuid.UUID, issuer_id: uuid.UUID) -> None:
    c.execute(
        text(
            "INSERT INTO cii.query_step (query_run_id, step_no, node, status, started_at, "
            "duration_ms, input_digest) VALUES (:run, 1, 'ingress', 'succeeded', :at, 1, :sha)"
        ),
        {"run": run_id, "at": OLD, "sha": SHA},
    )
    c.execute(
        text(
            "INSERT INTO cii.answer_evidence (query_run_id, evidence_label, evidence_kind, issuer_id) "
            "VALUES (:run, 'E1', 'catalogue', :issuer)"
        ),
        {"run": run_id, "issuer": issuer_id},
    )


def _issuer(c: Connection) -> uuid.UUID:
    issuer_id = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
            "VALUES (:id, '0000000001', 'Retention Test Issuer', :seen, :seen)"
        ),
        {"id": issuer_id, "seen": NOW},
    )
    return issuer_id


def _evaluation_run(c: Connection) -> uuid.UUID:
    """A running dev-case evaluation run (the minimum the 0014 guards accept)."""
    c.execute(
        text(
            "INSERT INTO cii.evaluation_case (case_id, dataset_version, category, query_text, "
            "expected_behavior, gold_status, required_evidence, errata_version, "
            "effective_required_evidence, expected_policy_outcome, scoring_profile, is_dev_subset, "
            "dataset_sha256) VALUES (:case, '1.0.0', 'company_facts', 'q', 'answer', 'pending', "
            "'{}'::jsonb, '1.0.2', '{}'::jsonb, 'answer', 'narrative', true, :sha)"
        ),
        {"case": DEV_CASE, "sha": SHA},
    )
    manifest = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, "
            "selection_rules) VALUES (:id, 'retention-test', '1', 'draft', '{}'::jsonb)"
        ),
        {"id": manifest},
    )
    run = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO cii.evaluation_run (eval_run_id, name, protocol, dataset_version, "
            "errata_version, binding_version, gold_version, corpus_manifest_id, case_selection, "
            "git_commit, config_hash, status, case_ids) VALUES (:id, 'retention-test', 'agent', "
            "'1.0.0', '1.0.2', 'b1', 'g1', :manifest, 'dev', :commit, :sha, 'running', "
            "ARRAY[:case])"
        ),
        {"id": run, "manifest": manifest, "commit": "c" * 40, "sha": SHA, "case": DEV_CASE},
    )
    return run


def _ledger(c: Connection, query_run: uuid.UUID) -> None:
    """A model-usage row linked to a query run (out of scope for ADR-0020: never rewritten)."""
    c.execute(
        text(
            "INSERT INTO cii.model_usage_ledger (occurred_at, endpoint, model_id, purpose, status, "
            "query_run_id) VALUES (:at, 'chat', 'test-model', 'synthesis', 'ok', :run)"
        ),
        {"at": OLD, "run": query_run},
    )


def _evaluation_result(c: Connection, eval_run: uuid.UUID, query_run: uuid.UUID) -> None:
    c.execute(
        text(
            "INSERT INTO cii.evaluation_result (eval_run_id, case_id, query_run_id) "
            "VALUES (:run, :case, :query)"
        ),
        {"run": eval_run, "case": DEV_CASE, "query": query_run},
    )


@pytest.fixture(autouse=True)
def _database_clock_at_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test here runs at the fixed instant NOW, and PostgreSQL's clock cannot be set: the
    database clock reading of the clock-skew guard reports NOW, as a synchronised server would.
    The reading still runs on the batch's own connection and transaction. The guard against the
    real database clock is tested in ``test_visitor_retention_clock_pg.py``."""
    monkeypatch.setattr(
        retention_module,
        "_DATABASE_NOW",
        text(f"SELECT CAST('{NOW.isoformat()}' AS timestamptz)"),
    )


@pytest.fixture
def worker(pg_db: PgDatabase) -> Iterator[SqlAlchemyDatabase]:
    database = pg_db.database("cii_worker")
    try:
        yield database
    finally:
        database.dispose()


def _service(
    worker: SqlAlchemyDatabase, *, batch_size: int = 100, events: Any = None
) -> VisitorRetentionService:
    clock = FixedClock(NOW)
    return VisitorRetentionService(
        PostgresVisitorRetentionStore(worker, batch_size=batch_size, clock=clock),
        events if events is not None else PostgresJobEventLog(worker, clock),
        clock=clock,
    )


def _gc_events(db: PgDatabase, scope: str) -> list[dict[str, Any]]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            rows = c.execute(
                text(
                    "SELECT job_id, details FROM cii.ingestion_event WHERE stage = 'gc' "
                    "AND details->>'scope' = :scope ORDER BY event_id"
                ),
                {"scope": scope},
            ).all()
    finally:
        engine.dispose()
    return [{"job_id": row.job_id, **row.details} for row in rows]


# --- policy scenario --------------------------------------------------------------------------


def _seed_policy(db: PgDatabase) -> dict[str, uuid.UUID]:
    names = (
        "old_session", "boundary_session", "just_after_session", "recent_session",
        "running_session", "recent_run_session", "cli_linked_session", "eval_linked_session",
        "result_linked_session", "empty_old_session", "ledger_linked_session", "user_session",
        "old_run", "old_run_2", "boundary_run", "just_after_run", "recent_session_run",
        "running_run", "recent_run", "cli_linked_ui_run", "cli_linked_cli_run",
        "eval_linked_run", "result_linked_run", "orphan_run", "cli_run", "eval_origin_run",
        "ledger_linked_run", "user_run",
    )
    ids = {name: uuid.uuid4() for name in names}
    engine = db.engine()
    try:
        with engine.begin() as c:
            issuer = _issuer(c)
            eval_run = _evaluation_run(c)
            for name, active in (
                ("old_session", NOW - timedelta(days=4)),
                ("boundary_session", CUTOFF),  # exactly at the cutoff: eligible (<=)
                ("just_after_session", CUTOFF + timedelta(microseconds=1)),
                ("recent_session", NOW - timedelta(days=2)),
                ("running_session", NOW - timedelta(days=4)),
                ("recent_run_session", NOW - timedelta(days=4)),
                ("cli_linked_session", NOW - timedelta(days=4)),
                ("eval_linked_session", NOW - timedelta(days=4)),
                ("result_linked_session", NOW - timedelta(days=4)),
                ("empty_old_session", NOW - timedelta(days=4)),
                ("ledger_linked_session", NOW - timedelta(days=4)),
            ):
                _session(c, ids[name], active)
            # Not an anonymous visitor session: out of scope however old it is.
            _session(c, ids["user_session"], NOW - timedelta(days=30), ref="user:retention-test")
            _run(c, ids["old_run"], ids["old_session"])
            _run(c, ids["old_run_2"], ids["old_session"], completed=OLD + timedelta(minutes=1))
            _run(c, ids["boundary_run"], ids["boundary_session"])
            _run(c, ids["just_after_run"], ids["just_after_session"])
            _run(c, ids["recent_session_run"], ids["recent_session"])  # old run, active session
            _run(c, ids["running_run"], ids["running_session"], status="running")
            _run(c, ids["recent_run"], ids["recent_run_session"], created=NOW - timedelta(days=1))
            _run(c, ids["cli_linked_ui_run"], ids["cli_linked_session"])
            _run(c, ids["cli_linked_cli_run"], ids["cli_linked_session"], origin="cli")
            _run(c, ids["eval_linked_run"], ids["eval_linked_session"], eval_run_id=eval_run)
            _run(c, ids["result_linked_run"], ids["result_linked_session"])
            _evaluation_result(c, eval_run, ids["result_linked_run"])
            _run(c, ids["ledger_linked_run"], ids["ledger_linked_session"])
            _ledger(c, ids["ledger_linked_run"])
            _run(c, ids["user_run"], ids["user_session"], created=NOW - timedelta(days=30))
            _run(c, ids["orphan_run"], None)  # no session: out of scope (correction A)
            _run(c, ids["cli_run"], None, origin="cli")
            _run(c, ids["eval_origin_run"], None, origin="eval")
            for name in ("old_run", "old_run_2", "boundary_run", "orphan_run",
                         "recent_session_run", "result_linked_run"):
                _children(c, ids[name], issuer)
    finally:
        engine.dispose()
    return ids


def test_preview_equals_apply_and_only_qualifying_history_is_deleted(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    ids = _seed_policy(pg_db)
    sessions_before = _ids(pg_db, "SELECT session_id FROM cii.chat_session")
    runs_before = _ids(pg_db, "SELECT query_run_id FROM cii.query_run")
    eval_session_before = _scalar(
        pg_db, "SELECT session_id FROM cii.query_run WHERE query_run_id = :id",
        id=ids["eval_linked_run"],
    )
    service = _service(worker, batch_size=1)

    preview = service.run(dry_run=True)
    expected = RetentionCounts(chat_session=3, query_run=3, query_step=3, answer_evidence=3)
    assert preview.cutoff == CUTOFF and preview.counts == expected and preview.batches == 0
    # Anonymous sessions past the cutoff that are kept: running, recent run, CLI-, eval-,
    # result- and ledger-linked. The non-anonymous session is out of scope, not "retained".
    assert preview.retained_sessions == 6
    # The preview is SELECT-only: no row changed and no event written.
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == sessions_before
    assert _ids(pg_db, "SELECT query_run_id FROM cii.query_run") == runs_before
    assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0

    applied = service.run(dry_run=False)
    assert applied.counts == expected  # preview and apply agree
    assert applied.retained_sessions == 6

    deleted_sessions = {str(ids[n]) for n in ("old_session", "boundary_session", "empty_old_session")}
    deleted_runs = {str(ids[n]) for n in ("old_run", "old_run_2", "boundary_run")}
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == sessions_before - deleted_sessions
    assert _ids(pg_db, "SELECT query_run_id FROM cii.query_run") == runs_before - deleted_runs
    # Children of the deleted runs cascaded; every other child row is untouched.
    assert _ids(pg_db, "SELECT DISTINCT query_run_id FROM cii.query_step") == {
        str(ids[n]) for n in ("orphan_run", "recent_session_run", "result_linked_run")
    }
    assert _ids(pg_db, "SELECT DISTINCT query_run_id FROM cii.answer_evidence") == {
        str(ids[n]) for n in ("orphan_run", "recent_session_run", "result_linked_run")
    }
    # Protected links were not rewritten by ON DELETE SET NULL.
    assert _scalar(
        pg_db, "SELECT session_id FROM cii.query_run WHERE query_run_id = :id",
        id=ids["eval_linked_run"],
    ) == eval_session_before
    assert _scalar(
        pg_db, "SELECT session_id FROM cii.query_run WHERE query_run_id = :id",
        id=ids["cli_linked_cli_run"],
    ) == ids["cli_linked_session"]
    assert _scalar(pg_db, "SELECT count(*) FROM cii.evaluation_result") == 1
    # The model usage ledger is not rewritten (its query_run_id would be SET NULL by a deletion).
    assert _scalar(pg_db, "SELECT query_run_id FROM cii.model_usage_ledger") == ids["ledger_linked_run"]

    # Audit: one event per committed batch (written by cii_worker in the deleting transaction)
    # and one run summary; the batch counts add up to the run's totals.
    batches = _gc_events(pg_db, "batch")
    assert len(batches) == applied.batches >= 1
    assert sum(b["deleted_query_run"] for b in batches) == 3
    assert sum(b["deleted_chat_session"] for b in batches) == 3
    assert all(b["policy"] == "ADR-0020" and b["cutoff"] == CUTOFF.isoformat() for b in batches)
    [summary] = _gc_events(pg_db, "run")
    assert summary["deleted_query_run"] == 3 and summary["batches"] == applied.batches
    assert summary["retained_chat_session"] == 6
    # No visitor content in the audit: only counts, cutoff and identifiers of the policy.
    assert all(set(b) <= {
        "job_id", "policy", "rule", "scope", "batch", "retention_days", "cutoff",
        "deleted_chat_session", "deleted_query_run", "deleted_query_step", "deleted_answer_evidence",
    } for b in batches)

    again = service.run(dry_run=False)
    assert again.counts == RetentionCounts() and again.batches == 0
    assert len(_gc_events(pg_db, "batch")) == len(batches)  # an idle rerun audits no batch
    assert len(_gc_events(pg_db, "run")) == 2


def test_an_orphan_ui_run_survives_preview_and_apply_with_its_children(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    orphan = uuid.uuid4()
    engine = pg_db.engine()
    try:
        with engine.begin() as c:
            issuer = _issuer(c)
            _run(c, orphan, None, created=NOW - timedelta(days=30))
            _children(c, orphan, issuer)
    finally:
        engine.dispose()
    service = _service(worker)
    assert service.run(dry_run=True).counts == RetentionCounts()
    assert service.run(dry_run=False).counts == RetentionCounts()
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run WHERE query_run_id = :id", id=orphan) == 1
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_step WHERE query_run_id = :id", id=orphan) == 1
    assert _scalar(pg_db, "SELECT count(*) FROM cii.answer_evidence WHERE query_run_id = :id", id=orphan) == 1


def test_batches_pin_read_committed_and_previews_are_read_only(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_sessions(pg_db, 2)
    # Roles are cluster-wide: scope the default to this throwaway database and always reset it.
    _exec(pg_db, f"ALTER ROLE cii_worker IN DATABASE {pg_db.name} "
                 "SET default_transaction_isolation = 'serializable'")
    seen: list[tuple[str, str]] = []
    store = PostgresVisitorRetentionStore(worker, clock=FixedClock(NOW))
    original = store._lock_sessions

    def observing(connection: Connection, cutoff: datetime, skip: set[uuid.UUID]) -> list[uuid.UUID]:
        seen.append((
            connection.execute(text("SHOW transaction_isolation")).scalar_one(),
            connection.execute(text("SHOW transaction_read_only")).scalar_one(),
        ))
        return original(connection, cutoff, skip)

    monkeypatch.setattr(store, "_lock_sessions", observing)
    fresh = pg_db.database("cii_worker")  # a new connection picks up the role default
    try:
        store._database = fresh
        service = VisitorRetentionService(store, PostgresJobEventLog(fresh, FixedClock(NOW)), clock=FixedClock(NOW))
        assert service.run(dry_run=False).counts.chat_session == 2
    finally:
        fresh.dispose()
        _exec(pg_db, f"ALTER ROLE cii_worker IN DATABASE {pg_db.name} "
                     "RESET default_transaction_isolation")
    assert seen and all(level == ("read committed", "off") for level in seen)


def test_a_preview_transaction_cannot_write(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_sessions(pg_db, 2)
    # Swap the preview's query for one that tries to delete: the read-only transaction refuses it.
    monkeypatch.setattr(
        retention_module,
        "_COUNT_ELIGIBLE",
        text(
            "WITH gone AS (DELETE FROM cii.chat_session RETURNING 1) "
            "SELECT 0 AS sessions, 0 AS retained, 0 AS runs, 0 AS steps, 0 AS evidence"
        ),
    )
    with pytest.raises(StorageError) as refused:
        _service(worker).run(dry_run=True)
    assert refused.value.details.get("sqlstate") == "25006"  # read-only SQL transaction
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 2


# --- concurrency --------------------------------------------------------------------------------


def _seed_sessions(db: PgDatabase, count: int, *, runs_per_session: int = 1) -> list[uuid.UUID]:
    sessions = [uuid.uuid4() for _ in range(count)]
    engine = db.engine()
    try:
        with engine.begin() as c:
            for session_id in sessions:
                _session(c, session_id, NOW - timedelta(days=4))
                for _ in range(runs_per_session):
                    _run(c, uuid.uuid4(), session_id)
    finally:
        engine.dispose()
    return sessions


def test_an_uncommitted_visitor_touch_is_skipped_and_its_commit_protects_the_session(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    touched, other = _seed_sessions(pg_db, 2)
    app = pg_db.engine("cii_app")
    try:
        with app.connect() as visitor:
            transaction = visitor.begin()
            visitor.execute(
                text("UPDATE cii.chat_session SET last_active_at = :now WHERE session_id = :id"),
                {"now": NOW, "id": touched},
            )  # row locked, not committed
            result = _service(worker).run(dry_run=False)
            assert result.counts.chat_session == 1  # SKIP LOCKED: only the other session
            transaction.commit()
    finally:
        app.dispose()
    remaining = _ids(pg_db, "SELECT session_id FROM cii.chat_session")
    assert remaining == {str(touched)}
    assert other not in {uuid.UUID(s) for s in remaining}
    # After the touch committed, the session is recent: a rerun keeps it and its history.
    assert _service(worker).run(dry_run=False).counts == RetentionCounts()
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run WHERE session_id = :id", id=touched) == 1


def _wait_for_lock_waiter(db: PgDatabase, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        waiting = _scalar(
            db,
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND wait_event_type = 'Lock'",
        )
        if waiting:
            return
        time.sleep(0.05)
    raise AssertionError("the visitor statement never waited on the cleanup's lock")


def test_a_query_inserted_during_cleanup_fails_visibly_and_leaves_no_orphan(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    (session,) = _seed_sessions(pg_db, 1)
    locked = threading.Event()
    proceed = threading.Event()
    store = PostgresVisitorRetentionStore(worker, clock=FixedClock(NOW))
    original_confirm = store._confirm_sessions

    def pausing_confirm(connection: Connection, cutoff: datetime, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        locked.set()  # the batch holds FOR UPDATE on the session row now
        assert proceed.wait(30)
        return original_confirm(connection, cutoff, ids)

    monkeypatch.setattr(store, "_confirm_sessions", pausing_confirm)
    service = VisitorRetentionService(store, InMemoryJobEventLog(FixedClock(NOW)), clock=FixedClock(NOW))
    outcome: dict[str, Any] = {}

    def cleanup() -> None:
        outcome["cleanup"] = service.run(dry_run=False)

    def visitor() -> None:
        app = pg_db.engine("cii_app")
        try:
            with app.begin() as c:
                c.execute(text("SET LOCAL lock_timeout = '30s'"))
                _run(c, uuid.uuid4(), session, created=NOW)
        except Exception as exc:  # noqa: BLE001 - the expected outcome is a database error
            outcome["visitor_error"] = exc
        finally:
            app.dispose()

    cleaner = threading.Thread(target=cleanup)
    cleaner.start()
    assert locked.wait(30)
    inserter = threading.Thread(target=visitor)
    inserter.start()
    _wait_for_lock_waiter(pg_db)  # the INSERT waits for FOR KEY SHARE on the locked session
    proceed.set()
    cleaner.join(30)
    inserter.join(30)
    assert outcome["cleanup"].counts.chat_session == 1
    error = outcome["visitor_error"]
    assert getattr(getattr(error, "orig", None), "sqlstate", None) == "23503"  # foreign key
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 0  # nothing orphaned


def test_a_run_committed_just_before_the_session_lock_is_caught_by_the_re_check(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lock statement judges eligibility on its snapshot, then locks the row. A run committed
    in between is invisible to that statement (locking does not re-check a row that was not itself
    updated). This simulates it: right after the lock, a recent run of the locked session exists.
    The re-check under the lock must keep the session and its old history."""
    target, other = _seed_sessions(pg_db, 2)
    old_run = _scalar(pg_db, "SELECT query_run_id FROM cii.query_run WHERE session_id = :id", id=target)
    store = PostgresVisitorRetentionStore(worker, clock=FixedClock(NOW))
    original = store._lock_sessions

    def lock_then_new_run(connection: Connection, cutoff: datetime, skip: set[uuid.UUID]) -> list[uuid.UUID]:
        locked = original(connection, cutoff, skip)
        if target in locked:
            _run(connection, uuid.uuid4(), target, created=NOW)
        return locked

    monkeypatch.setattr(store, "_lock_sessions", lock_then_new_run)
    result = VisitorRetentionService(
        store, PostgresJobEventLog(worker, FixedClock(NOW)), clock=FixedClock(NOW)
    ).run(dry_run=False)
    assert result.counts == RetentionCounts(chat_session=1, query_run=1)
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(target)}
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run WHERE query_run_id = :id", id=old_run) == 1
    assert other not in {uuid.UUID(s) for s in _ids(pg_db, "SELECT session_id FROM cii.chat_session")}


def test_a_reference_committed_before_the_runs_are_locked_protects_the_session(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Between confirming a session and locking its runs, another transaction links one run to the
    model usage ledger and another run to an evaluation result, and commits. The second re-check
    (after the runs are locked, when no further reference can be added) keeps both sessions: no
    ledger row is rewritten and the batch does not abort on the evaluation_result foreign key."""
    ledger_session, result_session, plain_session = _seed_sessions(pg_db, 3)
    engine = pg_db.engine()
    try:
        with engine.begin() as c:
            eval_run = _evaluation_run(c)
    finally:
        engine.dispose()
    run_of = {
        session: _scalar(pg_db, "SELECT query_run_id FROM cii.query_run WHERE session_id = :id", id=session)
        for session in (ledger_session, result_session, plain_session)
    }
    store = PostgresVisitorRetentionStore(worker, clock=FixedClock(NOW))
    original = store._lock_runs
    linked = {"done": False}

    def link_then_lock(
        connection: Connection, cutoff: datetime, sessions: list[uuid.UUID]
    ) -> list[tuple[uuid.UUID, uuid.UUID]]:
        if not linked["done"]:
            linked["done"] = True
            seed = pg_db.engine()  # an independent transaction that commits now
            try:
                with seed.begin() as c:
                    _ledger(c, run_of[ledger_session])
                    _evaluation_result(c, eval_run, run_of[result_session])
            finally:
                seed.dispose()
        return original(connection, cutoff, sessions)

    monkeypatch.setattr(store, "_lock_runs", link_then_lock)
    result = VisitorRetentionService(
        store, PostgresJobEventLog(worker, FixedClock(NOW)), clock=FixedClock(NOW)
    ).run(dry_run=False)
    assert linked["done"]
    assert result.counts == RetentionCounts(chat_session=1, query_run=1)
    assert result.retained_sessions == 2
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(ledger_session), str(result_session)}
    assert _scalar(pg_db, "SELECT query_run_id FROM cii.model_usage_ledger") == run_of[ledger_session]
    assert _scalar(pg_db, "SELECT count(*) FROM cii.evaluation_result") == 1


def test_two_concurrent_cleanups_share_the_work_without_double_counting(
    pg_db: PgDatabase,
) -> None:
    _seed_sessions(pg_db, 12, runs_per_session=2)
    databases = [pg_db.database("cii_worker") for _ in range(2)]
    results: list[Any] = []
    errors: list[BaseException] = []
    start = threading.Barrier(2)

    def run(database: SqlAlchemyDatabase) -> None:
        try:
            start.wait(10)
            results.append(_service(database, batch_size=1).run(dry_run=False))
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assertions below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(database,)) for database in databases]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
    finally:
        for database in databases:
            database.dispose()
    assert not errors
    assert sum(r.counts.chat_session for r in results) == 12
    assert sum(r.counts.query_run for r in results) == 24
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
    assert sum(b["deleted_query_run"] for b in _gc_events(pg_db, "batch")) == 24


def test_a_session_locked_elsewhere_is_skipped_and_the_run_still_terminates(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    held = _seed_sessions(pg_db, 3)[0]
    owner = pg_db.engine()
    try:
        with owner.connect() as c:
            transaction = c.begin()
            c.execute(text("SELECT 1 FROM cii.chat_session WHERE session_id = :id FOR UPDATE"),
                      {"id": held})
            first = _service(worker, batch_size=1).run(dry_run=False)
            transaction.rollback()
    finally:
        owner.dispose()
    assert first.counts.chat_session == 2
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(held)}
    second = _service(worker, batch_size=1).run(dry_run=False)
    assert second.counts.chat_session == 1
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0


# --- whole sessions ---------------------------------------------------------------------------


def _runs_by_session(db: PgDatabase) -> dict[str, int]:
    engine = db.engine()
    try:
        with engine.connect() as c:
            rows = c.execute(
                text("SELECT session_id, count(*) FROM cii.query_run GROUP BY session_id")
            ).all()
    finally:
        engine.dispose()
    return {str(session_id): int(count) for session_id, count in rows}


def test_every_batch_deletes_whole_sessions_never_part_of_a_history(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """A session and its runs go in one transaction. Batches are sized by runs: sessions are taken
    whole while their runs fit, and a session with more runs than the batch size gets a batch of
    its own instead of being deleted piece by piece."""
    _seed_sessions(pg_db, 1, runs_per_session=5)  # more runs than the batch size below
    _seed_sessions(pg_db, 6, runs_per_session=2)
    result = _service(worker, batch_size=4).run(dry_run=False)
    assert result.counts == RetentionCounts(chat_session=7, query_run=17)
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 0
    shapes = [
        (b["deleted_chat_session"], b["deleted_query_run"]) for b in _gc_events(pg_db, "batch")
    ]
    assert len(shapes) == result.batches
    # The five-run session goes alone and whole, in one batch (the batch order depends on the
    # random session ids, so its position is not fixed).
    assert shapes.count((1, 5)) == 1
    # Every other batch holds whole two-run sessions within the batch size: never runs without
    # their session, never an odd number of runs.
    others = [shape for shape in shapes if shape != (1, 5)]
    assert all(sessions >= 1 and runs == 2 * sessions and runs <= 4 for sessions, runs in others)
    assert sum(sessions for sessions, _runs in others) == 6


def test_a_run_that_stops_between_batches_leaves_every_remaining_session_whole(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """The database fails in the middle of the second batch (after its runs were deleted, when
    the session is deleted). The first batch stays committed; the second rolls back completely.
    No session is left with part of its history, and a rerun finishes the work."""
    sessions = {str(s) for s in _seed_sessions(pg_db, 3, runs_per_session=3)}
    with worker.transaction() as connection:
        engine = connection.engine
    seen = {"session_deletes": 0}

    def fail_second_session_delete(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "DELETE FROM cii.chat_session" in statement:
            seen["session_deletes"] += 1
            if seen["session_deletes"] == 2:
                raise RuntimeError("connection lost in the middle of a batch")

    event.listen(engine, "before_cursor_execute", fail_second_session_delete)
    try:
        with pytest.raises(RuntimeError):
            _service(worker, batch_size=1).run(dry_run=False)
    finally:
        event.remove(engine, "before_cursor_execute", fail_second_session_delete)

    remaining = _runs_by_session(pg_db)
    assert len(remaining) == 2 and set(remaining) < sessions
    assert set(remaining.values()) == {3}  # both untouched: all three runs each
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == set(remaining)
    assert [(b["deleted_chat_session"], b["deleted_query_run"])
            for b in _gc_events(pg_db, "batch")] == [(1, 3)]

    rerun = _service(worker, batch_size=1).run(dry_run=False)
    assert rerun.counts == RetentionCounts(chat_session=2, query_run=6)
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 0


def test_a_session_with_a_run_held_by_another_transaction_is_left_whole(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """Another connection is in the middle of linking one run of a session to the model usage
    ledger (not committed: the foreign-key check holds that run row). The batch cannot lock all
    runs of that session, so it leaves the whole session alone, runs included, and still deletes
    the other session. Whatever the other connection then does, the session is whole."""
    held_session, free_session = _seed_sessions(pg_db, 2, runs_per_session=2)
    held_run = _scalar(
        pg_db, "SELECT query_run_id FROM cii.query_run WHERE session_id = :id LIMIT 1",
        id=held_session,
    )
    other = pg_db.engine()
    try:
        with other.connect() as c:
            linking = c.begin()
            _ledger(c, held_run)  # uncommitted: FOR KEY SHARE on the run row
            first = _service(worker).run(dry_run=False)
            assert first.counts == RetentionCounts(chat_session=1, query_run=2)
            assert _runs_by_session(pg_db) == {str(held_session): 2}  # not one run was taken
            linking.rollback()  # the link is abandoned: the session is plain again
    finally:
        other.dispose()
    assert free_session not in {
        uuid.UUID(s) for s in _ids(pg_db, "SELECT session_id FROM cii.chat_session")
    }
    second = _service(worker).run(dry_run=False)
    assert second.counts == RetentionCounts(chat_session=1, query_run=2)
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
    assert [(b["deleted_chat_session"], b["deleted_query_run"])
            for b in _gc_events(pg_db, "batch")] == [(1, 2), (1, 2)]


def test_a_session_found_undeletable_under_lock_does_not_end_the_run_for_the_others(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """Two eligible sessions are locked by one batch; the batch has room for the runs of the
    first only. Just before it locks those runs, another connection links one of them to the
    model usage ledger and commits, so the first session is protected and the batch deletes
    nothing. The run must set that session aside and go on to the second one, not stop."""
    engine = pg_db.engine()
    first, second, first_run = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    try:
        with engine.begin() as c:
            _session(c, first, NOW - timedelta(days=6))  # older: first in the batch order
            _session(c, second, NOW - timedelta(days=5))
            _run(c, first_run, first)
            _run(c, uuid.uuid4(), first)
            _run(c, uuid.uuid4(), second)
        with worker.transaction() as connection:
            worker_engine = connection.engine
        linked = {"done": False}

        def link_before_the_run_lock(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
            if "FOR UPDATE OF q SKIP LOCKED" in statement and not linked["done"]:
                linked["done"] = True
                with engine.begin() as other:  # an independent transaction that commits now
                    _ledger(other, first_run)

        event.listen(worker_engine, "before_cursor_execute", link_before_the_run_lock)
        try:
            result = _service(worker, batch_size=2).run(dry_run=False)
        finally:
            event.remove(worker_engine, "before_cursor_execute", link_before_the_run_lock)
    finally:
        engine.dispose()
    assert linked["done"]
    assert result.counts == RetentionCounts(chat_session=1, query_run=1)  # the second session
    assert result.retained_sessions == 1
    assert _runs_by_session(pg_db) == {str(first): 2}  # protected now, and whole
    assert _scalar(pg_db, "SELECT query_run_id FROM cii.model_usage_ledger") == first_run
    # Nothing eligible is left behind for a later run.
    assert _service(worker).run(dry_run=True).counts == RetentionCounts()


def test_sessions_a_run_could_not_take_are_reported_as_pending(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """Three eligible sessions. One connection holds the row of the first; another is in the
    middle of linking a run of the second to the ledger. The run deletes the third and leaves
    the other two whole. They are still eligible, so they are not "retained": the report and the
    summary event count them as pending, and the next run deletes them."""
    locked_session, linked_session, free_session = _seed_sessions(pg_db, 3, runs_per_session=2)
    linked_run = _scalar(
        pg_db, "SELECT query_run_id FROM cii.query_run WHERE session_id = :id LIMIT 1",
        id=linked_session,
    )
    holder, linker = pg_db.engine(), pg_db.engine()
    try:
        with holder.connect() as hold, linker.connect() as link:
            holding, linking = hold.begin(), link.begin()
            hold.execute(text("SELECT 1 FROM cii.chat_session WHERE session_id = :id FOR UPDATE"),
                         {"id": locked_session})
            _ledger(link, linked_run)  # not committed
            first = _service(worker).run(dry_run=False)
            holding.rollback()
            linking.rollback()
    finally:
        holder.dispose()
        linker.dispose()
    assert first.counts == RetentionCounts(chat_session=1, query_run=2)
    assert (first.retained_sessions, first.pending_sessions) == (0, 2)
    [summary] = _gc_events(pg_db, "run")
    assert (summary["retained_chat_session"], summary["pending_chat_session"]) == (0, 2)
    assert _runs_by_session(pg_db) == {str(locked_session): 2, str(linked_session): 2}
    assert free_session not in {
        uuid.UUID(s) for s in _ids(pg_db, "SELECT session_id FROM cii.chat_session")
    }

    second = _service(worker).run(dry_run=False)
    assert second.counts == RetentionCounts(chat_session=2, query_run=4)
    assert (second.retained_sessions, second.pending_sessions) == (0, 0)
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0


def test_runs_are_never_committed_without_their_session(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fault injection for the last guard of a batch. The locks make it unreachable, so it is
    forced here: the session delete reports that it removed nothing after the session's runs
    were deleted. The batch must raise and roll back, so the runs are still there."""
    _seed_sessions(pg_db, 1, runs_per_session=2)
    store = PostgresVisitorRetentionStore(worker, clock=FixedClock(NOW))
    monkeypatch.setattr(store, "_delete_sessions", lambda _connection, _sessions: 0)
    service = VisitorRetentionService(
        store, PostgresJobEventLog(worker, FixedClock(NOW)), clock=FixedClock(NOW)
    )
    with pytest.raises(StorageError) as stopped:
        service.run(dry_run=False)
    assert stopped.value.details.get("failure") == "partial_session"
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 1
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 2
    assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0


# --- audit reliability and restartability ---------------------------------------------------


def test_a_failing_batch_audit_rolls_the_batch_back(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    sessions = _seed_sessions(pg_db, 2)
    _exec(pg_db, "REVOKE INSERT ON cii.ingestion_event FROM cii_worker")
    with pytest.raises(StorageError):
        _service(worker, events=InMemoryJobEventLog()).run(dry_run=False)
    # The deletions of the batch whose audit failed did not commit.
    assert _ids(pg_db, "SELECT session_id FROM cii.chat_session") == {str(s) for s in sessions}
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 2
    assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0


class _FailingEvents:
    def record(self, event: JobEvent) -> None:
        raise RuntimeError("summary sink unavailable")

    def for_filing(self, filing_id: uuid.UUID, *, limit: int = 100) -> list[JobEvent]:
        return []

    def for_job(self, job_id: uuid.UUID, *, limit: int = 100) -> list[JobEvent]:
        return []


def test_a_failed_summary_is_reported_and_committed_batches_stay_audited(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    _seed_sessions(pg_db, 3)
    with pytest.raises(RuntimeError):
        _service(worker, batch_size=1, events=_FailingEvents()).run(dry_run=False)
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0  # batches committed
    batches = _gc_events(pg_db, "batch")
    assert len(batches) == 3 and sum(b["deleted_chat_session"] for b in batches) == 3
    assert _gc_events(pg_db, "run") == []  # no success summary was written
    rerun = _service(worker, batch_size=1).run(dry_run=False)  # a retry is idempotent
    assert rerun.counts == RetentionCounts() and len(_gc_events(pg_db, "run")) == 1


def test_an_interrupted_run_leaves_only_audited_batches_and_a_rerun_completes(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed_sessions(pg_db, 4)
    store = PostgresVisitorRetentionStore(worker, batch_size=1, clock=FixedClock(NOW))
    original = store._delete_sessions
    calls = {"n": 0}

    def crash_on_second_batch(connection: Connection, sessions: list[uuid.UUID]) -> int:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("worker killed mid-batch")
        return original(connection, sessions)

    monkeypatch.setattr(store, "_delete_sessions", crash_on_second_batch)
    service = VisitorRetentionService(store, PostgresJobEventLog(worker, FixedClock(NOW)), clock=FixedClock(NOW))
    with pytest.raises(RuntimeError):
        service.run(dry_run=False)
    # The first batch committed with its audit; the second rolled back entirely (its run too).
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 3
    assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 3
    assert [b["deleted_chat_session"] for b in _gc_events(pg_db, "batch")] == [1]

    rerun = _service(worker, batch_size=1).run(dry_run=False)
    assert rerun.counts.chat_session == 3
    assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
    assert sum(b["deleted_chat_session"] for b in _gc_events(pg_db, "batch")) == 4


# --- privileges -----------------------------------------------------------------------------


def test_the_worker_role_has_exactly_what_the_job_needs(pg_db: PgDatabase) -> None:
    ids = _seed_policy(pg_db)
    worker_engine = pg_db.engine("cii_worker")
    app_engine = pg_db.engine("cii_app")
    try:
        with worker_engine.connect() as c:
            # RLS hides evaluation-linked runs and the role has no privilege on evaluation_result:
            # the reason the protection check is a SECURITY DEFINER function (migration 0019).
            hidden = c.execute(
                text("SELECT count(*) FROM cii.query_run WHERE query_run_id = :id"),
                {"id": ids["eval_linked_run"]},
            ).scalar_one()
            assert hidden == 0
            assert c.execute(
                text("SELECT cii.visitor_retention_session_protected(:id)"),
                {"id": ids["eval_linked_session"]},
            ).scalar_one() is True
            assert c.execute(
                text("SELECT cii.visitor_retention_session_protected(:id)"),
                {"id": ids["ledger_linked_session"]},
            ).scalar_one() is True
            assert c.execute(
                text("SELECT cii.visitor_retention_session_protected(:id)"),
                {"id": ids["old_session"]},
            ).scalar_one() is False
            # SECURITY DEFINER with the tables' owner (not subject to their row-level security).
            assert c.execute(
                text(
                    "SELECT p.proowner = c.relowner AND p.prosecdef FROM pg_proc p, pg_class c "
                    "WHERE p.oid = 'cii.visitor_retention_session_protected(uuid)'::regprocedure "
                    "AND c.oid = 'cii.query_run'::regclass"
                )
            ).scalar_one() is True
        with worker_engine.connect() as c, pytest.raises(DBAPIError) as denied:
            c.execute(text("SELECT count(*) FROM cii.evaluation_result"))
        assert getattr(denied.value.orig, "sqlstate", None) == "42501"
        with app_engine.connect() as c, pytest.raises(DBAPIError) as not_granted:
            c.execute(text("SELECT cii.visitor_retention_session_protected(:id)"),
                      {"id": ids["old_session"]})
        assert getattr(not_granted.value.orig, "sqlstate", None) == "42501"
    finally:
        worker_engine.dispose()
        app_engine.dispose()


def test_migration_0019_downgrades_and_reapplies_and_the_job_fails_closed_without_it(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase
) -> None:
    """0019 only adds the protection function; its (development-only) downgrade only drops it.
    Without the function neither a preview nor an apply can run, so nothing is ever deleted
    unprotected. Re-applying the migration restores the function, its owner and its grants."""
    _seed_sessions(pg_db, 1)
    function = "cii.visitor_retention_session_protected(uuid)"
    engine = pg_db.engine()

    def state() -> tuple[str | None, Any]:
        with engine.connect() as c:
            return current_revision(c), c.execute(
                text("SELECT to_regprocedure(:name)::text"), {"name": function}
            ).scalar_one()

    def tables() -> set[str]:
        return _ids(pg_db, "SELECT tablename FROM pg_tables WHERE schemaname = 'cii'")

    try:
        assert head_revision() == "0019" and state() == ("0019", function)
        before = tables()
        with engine.begin() as c:
            c.execute(text("SET ROLE cii_migrator"))
            downgrade(c, "0018")
        assert state() == ("0018", None)
        assert tables() == before  # the downgrade drops the function and nothing else

        for dry_run in (True, False):
            with pytest.raises(StorageError) as missing:
                _service(worker).run(dry_run=dry_run)
            assert missing.value.details.get("sqlstate") == "42883"  # undefined function
        assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 1
        assert _scalar(pg_db, "SELECT count(*) FROM cii.query_run") == 1
        assert _scalar(pg_db, "SELECT count(*) FROM cii.ingestion_event") == 0

        with engine.begin() as c:
            c.execute(text("SET ROLE cii_migrator"))
            upgrade(c)
        assert state() == ("0019", function) and tables() == before
        with engine.connect() as c:
            owner, definer, grants = c.execute(
                text(
                    "SELECT pg_get_userbyid(proowner), prosecdef, proacl::text FROM pg_proc "
                    "WHERE oid = CAST(:name AS regprocedure)"
                ),
                {"name": function},
            ).one()
        # Owner (who owns the tables it reads) and cii_worker only: no PUBLIC, no other role.
        assert (owner, definer) == ("cii_migrator", True)
        assert grants == "{cii_migrator=X/cii_migrator,cii_worker=X/cii_migrator}"
        assert _service(worker).run(dry_run=False).counts.chat_session == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("table_name", "guard"),
    [
        ("query_run", "owner"),
        ("evaluation_result", "owner"),
        ("model_usage_ledger", "owner"),
        ("query_run", "force_rls"),
        ("evaluation_result", "force_rls"),
        ("model_usage_ledger", "force_rls"),
    ],
)
def test_migration_0019_refuses_invalid_table_owner_or_force_rls(
    pg_db: PgDatabase, table_name: str, guard: str
) -> None:
    """0019 must fail closed if any protected table is not owned by the definer or forces RLS.

    Exercise every table named by the migration guard, for both failure conditions. The failed
    upgrade must leave revision 0018 and no function behind; restoring the prerequisite must let
    the same database upgrade cleanly to 0019.
    """
    engine = pg_db.engine()
    function = "cii.visitor_retention_session_protected(uuid)"
    try:
        with engine.begin() as c:
            c.execute(text("SET LOCAL ROLE cii_migrator"))
            downgrade(c, "0018")

        with engine.begin() as c:
            if guard == "owner":
                c.execute(text(f"ALTER TABLE cii.{table_name} OWNER TO cii_worker"))
            else:
                c.execute(text(f"ALTER TABLE cii.{table_name} FORCE ROW LEVEL SECURITY"))

        with pytest.raises(
            (DBAPIError, RaiseException),
            match="0019: cii.visitor_retention_session_protected",
        ), engine.begin() as c:
            c.execute(text("SET LOCAL ROLE cii_migrator"))
            upgrade(c)

        with engine.connect() as c:
            assert current_revision(c) == "0018"
            assert c.execute(
                text("SELECT to_regprocedure(:name)"), {"name": function}
            ).scalar_one() is None

        # Restore the exact prerequisite and prove the migration remains applicable.
        with engine.begin() as c:
            if guard == "owner":
                c.execute(text(f"ALTER TABLE cii.{table_name} OWNER TO cii_migrator"))
            else:
                c.execute(text(f"ALTER TABLE cii.{table_name} NO FORCE ROW LEVEL SECURITY"))
            c.execute(text("SET LOCAL ROLE cii_migrator"))
            upgrade(c)

        with engine.connect() as c:
            assert current_revision(c) == "0019"
            assert c.execute(
                text("SELECT to_regprocedure(:name)::text"), {"name": function}
            ).scalar_one() == function
    finally:
        engine.dispose()


# --- the worker job path ----------------------------------------------------------------------


def test_the_worker_job_previews_by_default_and_applies_only_when_asked(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, tmp_path: Path
) -> None:
    _seed_sessions(pg_db, 2)
    settings = Settings.from_env({**BASE_ENV, "CII_WORK_DIR": str(tmp_path)})
    app = build_application(settings, overrides=Overrides(database=worker, clock=FixedClock(NOW)))
    try:
        runner = Worker(app.jobs, job_handlers(app), worker_id="test-worker", events=app.job_events)

        def enqueue(payload: dict[str, Any], key: str) -> uuid.UUID:
            return app.jobs.enqueue(
                JobSpec(job_type=JobType.retention_gc, subject_type=JobSubjectType.global_,
                        requested_by="test", idempotency_key=key, payload=payload)
            ).job_id

        enqueue({}, "retention:preview")
        assert runner.run_once() is not None
        assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 2  # omitted: preview
        assert _gc_events(pg_db, "batch") == []

        apply_job = enqueue({"dry_run": False}, "retention:apply")
        run = runner.run_once()
        assert run is not None and run.outcome.outcome == "succeeded"
        assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
        batches = _gc_events(pg_db, "batch")
        assert batches and all(b["job_id"] == apply_job for b in batches)
    finally:
        app.close()


def test_the_worker_job_deletes_only_on_the_json_boolean_false(
    pg_db: PgDatabase, worker: SqlAlchemyDatabase, tmp_path: Path
) -> None:
    """Values the payload model accepts and would read as False (0, "false", "no", "off") are
    not the explicit ``"dry_run": false``: every one of them is a preview."""
    _seed_sessions(pg_db, 2)
    settings = Settings.from_env({**BASE_ENV, "CII_WORK_DIR": str(tmp_path)})
    app = build_application(settings, overrides=Overrides(database=worker, clock=FixedClock(NOW)))
    try:
        runner = Worker(app.jobs, job_handlers(app), worker_id="test-worker", events=app.job_events)
        for n, value in enumerate((0, "false", "no", "off", "0", True)):
            app.jobs.enqueue(
                JobSpec(job_type=JobType.retention_gc, subject_type=JobSubjectType.global_,
                        requested_by="test", idempotency_key=f"retention:loose:{n}",
                        payload={"dry_run": value})
            )
            run = runner.run_once()
            assert run is not None and run.outcome.outcome == "succeeded", value
            assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 2, value
        assert _gc_events(pg_db, "batch") == [] and _gc_events(pg_db, "run") == []

        app.jobs.enqueue(
            JobSpec(job_type=JobType.retention_gc, subject_type=JobSubjectType.global_,
                    requested_by="test", idempotency_key="retention:explicit",
                    payload={"dry_run": False})
        )
        run = runner.run_once()
        assert run is not None and run.outcome.outcome == "succeeded"
        assert _scalar(pg_db, "SELECT count(*) FROM cii.chat_session") == 0
    finally:
        app.close()
