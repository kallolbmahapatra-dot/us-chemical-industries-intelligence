"""The visitor-activity versus retention race on independent PostgreSQL connections (ADR-0020).

Both sides run production code, each on its own connection and in its own thread:

* the visitor is an HTTP request to the public API v1 (``create_app``). Its session gate is the
  real ``VisitorSessionService`` on ``PostgresSessionRepository`` and its research run is the real
  ``ResearchAgentImpl`` writing through ``PostgresQueryRunRepository``, connected as ``cii_app``
  (one test calls that session gate directly, where only the gate's update matters);
* retention is the real ``VisitorRetentionService`` on ``PostgresVisitorRetentionStore``, connected
  as ``cii_worker``.

No method is replaced and no statement is rewritten, with one exception: the database clock
reading of retention's clock-skew guard reports NOW (``_database_clock_at_now``), because these
tests run at a fixed instant and PostgreSQL's clock cannot be set. That guard is tested against
the real database clock in ``test_visitor_retention_clock_pg.py``. The test machinery only
coordinates and observes. ``_Probe`` listens to the cursor events of one engine: it records the
backend that runs a chosen statement and can park that connection right after the statement, with
its transaction still open, or just before it. A superuser connection reads ``pg_stat_activity`` and
``pg_blocking_pids``, so "A waits for B" is what PostgreSQL reports, not what the test assumes.
Every wait is bounded: a parked connection gives up after ``WAIT_S``, threads are joined with a
timeout, and both roles run with a ``lock_timeout``, so a broken interleaving fails the test
instead of hanging it.

The session lives 30 days here (``CII_API_SESSION_TTL_HOURS`` allows up to 720). With the default
of 24 hours the token of an eligible session is already refused as expired; only a lifetime above
72 hours lets a still-valid visitor request meet the retention job at all.

Nothing connects to a hosted database: the harness refuses any server that is not on loopback.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Connection, Engine
from starlette.testclient import TestClient

from cii.agents.models import QueryRunRecord
from cii.agents.query import QueryRunQueryImpl
from cii.agents.repo import PostgresQueryRunRepository
from cii.api.app import SESSION_HEADER, create_app
from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.container import ApiLimits, ServiceContainer
from cii.app_services.public_views import PublicReadService
from cii.app_services.research import ResearchAppService, ResearchRunner
from cii.app_services.sessions import (
    PostgresSessionRepository,
    SessionAccessError,
    VisitorSessionService,
)
from cii.app_services.status import ProviderConfiguration, SystemStatusService, VisitorAdvisory
from cii.contracts.app_views import ServiceMode
from cii.contracts.errors import StorageError
from cii.contracts.ids import sha256_hex
from cii.platform import retention as retention_module
from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import PostgresJobEventLog
from cii.platform.jobs.queue import InMemoryJobQueue
from cii.platform.retention import (
    PostgresVisitorRetentionStore,
    RetentionCounts,
    RetentionReport,
    VisitorRetentionService,
)
from tests.fakes.agents import Harness as AgentHarness
from tests.fakes.app_services import (
    DOW_CIK,
    FakeArtifactRegistry,
    FakeAvailability,
    FakeCatalogueQuery,
    FakeEngine,
    FakeFilingRegistry,
    FakeMetrics,
    catalogue_entry,
)
from tests.integration.pg import PgDatabase

OPENED = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)
NOW = OPENED + timedelta(days=4)  # four days idle: past the three-day cutoff
CUTOFF = NOW - timedelta(days=3)
SESSION_TTL = timedelta(hours=720)
HMAC_KEY = "retention-race-session-hmac-DO-NOT-LEAK-0123456789"
API = "/api/v1"
DOW = catalogue_entry(DOW_CIK, "Dow Inc.")  # the one research-ready issuer of both catalogues
QUESTION = "Is Dow covered in the catalogue?"
ANSWER = "Dow Inc. has 3 10-K filings in the catalogue [E1]."
WAIT_S = 30.0
LOCK_TIMEOUT = "30s"

# The statements the probes watch (substrings of the production SQL, which is not modified).
TOUCH = "UPDATE cii.chat_session SET status"  # PostgresSessionRepository.save
SESSION_LOCK = "FOR UPDATE OF s SKIP LOCKED"  # the retention batch's session lock


class _Probe:
    """Coordination only: observes one statement on one engine and can park its connection.

    The statement is the ``occurrence``-th one sent on the engine that contains ``marker``.
    ``started`` is set when it is sent; ``pid`` is then the PostgreSQL backend of that connection.
    ``park="after"`` holds the connection right after the statement returned, its transaction
    still open; ``park="before"`` holds it just before the statement is sent. Either way it stays
    parked until ``release`` is set.
    """

    def __init__(
        self, engine: Engine, marker: str, *, park: str | None = None, occurrence: int = 1
    ) -> None:
        assert park in (None, "before", "after")
        self.started = threading.Event()
        self.parked = threading.Event()
        self.release = threading.Event()
        self.pid: int | None = None
        self._marker = marker
        self._park = park
        self._occurrence = occurrence
        self._seen = 0
        event.listen(engine, "before_cursor_execute", self._before)
        event.listen(engine, "after_cursor_execute", self._after)

    def _hold(self) -> None:
        self.parked.set()
        if not self.release.wait(WAIT_S):
            raise AssertionError("a parked transaction was never released")

    def _before(self, connection: Connection, _cursor: Any, statement: str, *_: Any) -> None:
        if self._marker not in statement:
            return
        self._seen += 1
        if self._seen == self._occurrence:
            raw: Any = connection.connection.dbapi_connection  # the psycopg connection
            self.pid = raw.info.backend_pid
            self.started.set()
            if self._park == "before":
                self._hold()

    def _after(self, _connection: Connection, _cursor: Any, statement: str, *_: Any) -> None:
        mine = self._marker in statement and self._seen == self._occurrence
        if mine and self._park == "after" and not self.parked.is_set():
            self._hold()


class _Task:
    """One side of the race on its own thread; its result or error is collected by ``join``."""

    def __init__(self, work: Callable[[], Any]) -> None:
        self._work = work
        self._result: Any = None
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._result = self._work()
        except BaseException as exc:  # noqa: BLE001 - re-raised or inspected by the test
            self._error = exc

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def _wait(self) -> None:
        self._thread.join(WAIT_S)
        assert not self._thread.is_alive(), "a side of the race did not finish in time"

    def join(self) -> Any:
        self._wait()
        if self._error is not None:
            raise self._error
        return self._result

    def error(self) -> BaseException:
        self._wait()
        assert self._error is not None, "this side of the race was expected to fail"
        return self._error


class _World:
    """The public API as ``cii_app``, the retention job as ``cii_worker``, a superuser observer."""

    def __init__(self, db: PgDatabase) -> None:
        self.db = db
        self._observer = db.engine()
        for role in ("cii_app", "cii_worker"):  # scoped to this throwaway database
            self.execute(f"ALTER ROLE {role} IN DATABASE {db.name} SET lock_timeout = '{LOCK_TIMEOUT}'")
        self.execute(  # the issuer the stored answer evidence refers to (reference data)
            "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
            "VALUES (:id, :cik, :name, :at, :at)",
            id=DOW.issuer.issuer_id, cik=DOW_CIK, name=DOW.issuer.name, at=OPENED,
        )
        self.clock = FixedClock(OPENED)
        self.app_db = db.database("cii_app")
        self.worker_db = db.database("cii_worker")
        advisory = VisitorAdvisory.load()
        self.advisory_version = advisory.version
        self.sessions = VisitorSessionService(
            PostgresSessionRepository(self.app_db),
            hmac_key=HMAC_KEY,
            advisory_version=advisory.version,
            ttl=SESSION_TTL,
            clock=self.clock,
        )
        self.runs = PostgresQueryRunRepository(self.app_db)
        # The real research agent; only its model, retrieval and catalogue providers are fakes.
        self.agent = AgentHarness(chat_script=[ANSWER, ANSWER], entries=[DOW], repo=self.runs)
        self.agent.clock.set(OPENED)
        catalogue = FakeCatalogueQuery([DOW])
        jobs = InMemoryJobQueue(self.clock)
        self.runner = ResearchRunner(
            self.agent.agent, QueryRunQueryImpl(self.runs, catalogue=self.agent.catalogue)
        )
        container = ServiceContainer(
            sessions=self.sessions,
            advisory=advisory,
            catalogue=CatalogueAppService(
                catalogue, FakeAvailability(), FakeFilingRegistry(), FakeArtifactRegistry(), jobs,
                clock=self.clock,
            ),
            finance=FinanceAppService(FakeEngine(), FakeMetrics(), catalogue),
            research=ResearchAppService(self.sessions, catalogue, self.runner),
            status=SystemStatusService(
                ProviderConfiguration(
                    chat_configured=True,
                    embeddings_configured=True,
                    vector_store_configured=True,
                    object_store_configured=True,
                    object_store_writes_authorized=False,
                    sec_egress_authorized=False,
                    serving_index_known=True,
                ),
                mode=ServiceMode.live,
                database=None,
                clock=self.clock,
            ),
            limits=ApiLimits(limiter_secret="limiter-secret-DO-NOT-LEAK-87654321"),
            on_shutdown=(self.runner.shutdown,),
            public=PublicReadService(
                catalogue, FakeFilingRegistry(), FakeArtifactRegistry(), None, None, jobs
            ),
        )
        self.client = TestClient(create_app(container))
        self.retention = VisitorRetentionService(
            PostgresVisitorRetentionStore(self.worker_db, clock=self.clock),
            PostgresJobEventLog(self.worker_db, self.clock),
            clock=self.clock,
        )

    def close(self) -> None:
        self.runner.shutdown()
        self.client.close()
        self.app_db.dispose()
        self.worker_db.dispose()
        for role in ("cii_app", "cii_worker"):
            self.execute(f"ALTER ROLE {role} IN DATABASE {self.db.name} RESET lock_timeout")
        self._observer.dispose()

    # --- observation (superuser) --------------------------------------------------------------

    def execute(self, sql: str, **params: object) -> None:
        with self._observer.begin() as connection:
            connection.execute(text(sql), params)

    def scalar(self, sql: str, **params: object) -> Any:
        with self._observer.connect() as connection:
            return connection.execute(text(sql), params).scalar_one()

    def count(self, table: str) -> int:
        return int(self.scalar(f"SELECT count(*) FROM cii.{table}"))

    def session_ids(self) -> set[uuid.UUID]:
        with self._observer.connect() as connection:
            return set(connection.execute(text("SELECT session_id FROM cii.chat_session")).scalars())

    def last_active(self, session_id: uuid.UUID) -> datetime:
        value: datetime = self.scalar(
            "SELECT last_active_at FROM cii.chat_session WHERE session_id = :id", id=session_id
        )
        return value

    def batch_events(self) -> list[dict[str, Any]]:
        with self._observer.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT details FROM cii.ingestion_event WHERE stage = 'gc' "
                    "AND details->>'scope' = 'batch' ORDER BY event_id"
                )
            ).scalars()
            return list(rows)

    def wait_until_blocked_by(self, waiter: _Probe, holder: _Probe) -> None:
        """Return once PostgreSQL reports that ``waiter``'s backend waits for ``holder``'s."""
        assert waiter.started.wait(WAIT_S), "the waiting statement was never sent"
        deadline = time.monotonic() + WAIT_S
        while time.monotonic() < deadline:
            blockers = self.scalar("SELECT pg_blocking_pids(:pid)", pid=waiter.pid)
            if blockers:
                assert blockers == [holder.pid]
                return
            time.sleep(0.02)
        raise AssertionError("the statement never waited for the other transaction's lock")

    # --- the two sides ------------------------------------------------------------------------

    def engine_of(self, database: SqlAlchemyDatabase) -> Engine:
        with database.transaction() as connection:
            return connection.engine

    def open_session(self) -> tuple[dict[str, str], uuid.UUID]:
        """A visitor opens a session, accepts the advisory and asks one question (at OPENED)."""
        token = self.client.post(f"{API}/sessions", json={}).json()["data"]["session_id"]
        headers = {SESSION_HEADER: token}
        accepted = self.client.post(
            f"{API}/sessions/current/advisory-acceptance",
            json={"advisory_version": self.advisory_version, "accepted": True},
            headers=headers,
        )
        assert accepted.status_code == 200, accepted.text
        assert self.finished(headers, self.ask(headers))["status"] == "completed"
        session_id = self.scalar("SELECT session_id FROM cii.chat_session")
        assert self.scalar("SELECT user_ref LIKE 'anon:%' FROM cii.chat_session") is True
        return headers, session_id

    def ask(self, headers: dict[str, str]) -> Any:
        return self.client.post(
            f"{API}/research/queries",
            json={"question": QUESTION, "selected_ciks": [DOW_CIK]},
            headers=headers,
        )

    def finished(self, headers: dict[str, str], accepted: Any) -> dict[str, Any]:
        """Poll an accepted question until its answer is served."""
        assert accepted.status_code == 202, accepted.text
        query_id = accepted.json()["data"]["query_id"]
        deadline = time.monotonic() + WAIT_S
        while time.monotonic() < deadline:
            polled = self.client.get(f"{API}/research/queries/{query_id}", headers=headers)
            assert polled.status_code == 200, polled.text
            data: dict[str, Any] = polled.json()["data"]
            if data["status"] not in ("queued", "running"):
                return data
            time.sleep(0.02)
        raise AssertionError("the research run did not finish")

    def four_days_later(self) -> None:
        self.clock.set(NOW)
        self.agent.clock.set(NOW)

    def clean(self, *, batch_size: int | None = None) -> RetentionReport:
        if batch_size is None:
            return self.retention.run(dry_run=False)
        return VisitorRetentionService(
            PostgresVisitorRetentionStore(self.worker_db, batch_size=batch_size, clock=self.clock),
            PostgresJobEventLog(self.worker_db, self.clock),
            clock=self.clock,
        ).run(dry_run=False)

    def seed_session(self, last_active: datetime) -> uuid.UUID:
        """Another anonymous session, written as seed data (superuser)."""
        session_id = uuid.uuid4()
        self.execute(
            "INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
            "VALUES (:id, :ref, :at, :at)",
            id=session_id, ref=f"anon:{session_id.hex}", at=last_active,
        )
        return session_id

    def seed_run(self, session_id: uuid.UUID, created: datetime) -> uuid.UUID:
        """An old, completed UI question of ``session_id``, written as seed data (superuser)."""
        run_id = uuid.uuid4()
        self.execute(
            "INSERT INTO cii.query_run (query_run_id, session_id, origin, query_sha256, "
            "graph_version, status, created_at, completed_at) VALUES (:id, :session, 'ui', :sha, "
            "'test-graph', 'completed', :at, :at)",
            id=run_id, session=session_id, sha=sha256_hex("q"), at=created,
        )
        return run_id

    def runs_of(self, session_id: uuid.UUID) -> int:
        return int(self.scalar(
            "SELECT count(*) FROM cii.query_run WHERE session_id = :id", id=session_id
        ))


@pytest.fixture(autouse=True)
def _database_clock_at_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retention runs here at the fixed instant NOW (after ``four_days_later``): the database
    clock reading of its clock-skew guard reports NOW too, still on the batch's own connection."""
    monkeypatch.setattr(
        retention_module,
        "_DATABASE_NOW",
        text(f"SELECT CAST('{NOW.isoformat()}' AS timestamptz)"),
    )


@pytest.fixture
def world(pg_db: PgDatabase) -> Iterator[_World]:
    built = _World(pg_db)
    try:
        yield built
    finally:
        built.close()


def _idle_session(world: _World) -> tuple[dict[str, str], uuid.UUID]:
    """One anonymous session with one answered question, idle for four days and still valid."""
    headers, session_id = world.open_session()
    assert world.count("query_run") == 1 and world.count("query_step") >= 1
    assert world.count("answer_evidence") == 1
    world.four_days_later()
    preview = world.retention.run(dry_run=True)  # eligible: this is what a cleanup would delete
    assert preview.counts.chat_session == 1 and preview.counts.query_run == 1
    assert preview.cutoff == CUTOFF
    return headers, session_id


# --- scenario A: the visitor's update wins ------------------------------------------------------


def test_an_uncommitted_visitor_update_is_not_deleted_and_its_commit_keeps_the_session(
    world: _World,
) -> None:
    headers, session_id = _idle_session(world)
    touch = _Probe(world.engine_of(world.app_db), TOUCH, park="after")
    visitor = _Task(lambda: world.ask(headers))  # connection A: the request's activity update
    try:
        assert touch.parked.wait(WAIT_S)  # A ran its UPDATE and has not committed
        assert visitor.running
        # Other connections still see the old row: the update is not committed.
        assert world.last_active(session_id) == OPENED

        report = world.clean()  # connection B: a whole retention run while A holds the row

        assert report.counts == RetentionCounts() and report.batches == 0
        assert world.session_ids() == {session_id}
        assert world.count("query_run") == 1 and world.batch_events() == []
        assert visitor.running  # A is still parked; B never waited for it (SKIP LOCKED)
    finally:
        touch.release.set()  # A commits

    answer = world.finished(headers, visitor.join())
    assert answer["status"] == "completed"
    assert world.last_active(session_id) == NOW

    # Retention evaluates the committed row again: the session is recent and is kept whole.
    again = world.clean()
    assert again.counts == RetentionCounts() and again.batches == 0
    assert again.retained_sessions == 0  # not "kept past the cutoff": it is no longer past it
    assert world.session_ids() == {session_id}
    # The old question and the new one are both stored, both with their session.
    assert world.count("query_run") == 2
    assert world.scalar(
        "SELECT count(*) FROM cii.query_run WHERE session_id = :id", id=session_id
    ) == 2
    assert world.batch_events() == []


def test_a_visitor_commit_inside_the_retention_lock_statement_is_seen_by_the_row_re_check(
    world: _World,
) -> None:
    """The narrowest window: retention's lock statement has taken its snapshot (the session is
    eligible in it) but has not reached the row yet when the visitor's update commits.

    A third connection freezes the statement there: it holds ``ACCESS EXCLUSIVE`` on a table that
    only the protection function reads, so the statement stops inside its first call of that
    function, after its snapshot and before any row lock. When the statement then locks the row,
    PostgreSQL re-checks the updated row version and drops it, so the batch locks nothing and
    ends at once (no batch, no deletion). The batch's own re-check statement is a second guard
    for the same session; this test shows the outcome of the two together, the session is kept.

    A witness proves where the statement stopped: a second eligible session committed during the
    freeze is invisible to the frozen statement, so this run must leave it alone (the next run
    deletes it). Had the statement taken its snapshot after the freeze, or had it locked the
    visitor's row without the row re-check and gone on to a second batch, it would delete the
    witness now and the test would fail.
    """
    headers, session_id = _idle_session(world)
    token = headers[SESSION_HEADER]
    witness = uuid.uuid4()
    lock = _Probe(world.engine_of(world.worker_db), SESSION_LOCK)
    freezer = world.db.engine()
    try:
        with freezer.connect() as holder:
            frozen = holder.begin()
            holder.execute(text("LOCK TABLE cii.model_usage_ledger IN ACCESS EXCLUSIVE MODE"))
            cleanup = _Task(world.clean)  # connection B
            assert lock.started.wait(WAIT_S)
            deadline = time.monotonic() + WAIT_S
            while not world.scalar("SELECT pg_blocking_pids(:pid)", pid=lock.pid):
                assert time.monotonic() < deadline, "the lock statement never reached the function"
                time.sleep(0.02)
            # B is inside the lock statement: it holds a snapshot and no lock on the session yet.
            state = world.scalar(
                "SELECT (backend_xmin IS NOT NULL) AND wait_event_type = 'Lock' "
                "AND query LIKE '%' || :marker || '%' FROM pg_stat_activity WHERE pid = :pid",
                marker=SESSION_LOCK, pid=lock.pid,
            )
            assert state is True

            # Connection A: the visitor's request passes the session gate and commits its update.
            touched = world.sessions.resolve_accepted(token)
            assert touched.last_active_at == NOW
            assert world.last_active(session_id) == NOW
            world.execute(
                "INSERT INTO cii.chat_session (session_id, user_ref, created_at, last_active_at) "
                "VALUES (:id, 'anon:witness', :at, :at)",
                id=witness, at=OPENED,
            )
            assert cleanup.running
            frozen.rollback()  # B's statement continues with its old snapshot
    finally:
        freezer.dispose()

    report = cleanup.join()
    assert report.counts == RetentionCounts() and report.batches == 0
    assert world.session_ids() == {session_id, witness}  # the witness was not seen: old snapshot
    assert world.last_active(session_id) == NOW
    assert world.count("query_run") == 1 and world.count("answer_evidence") == 1
    assert world.batch_events() == []

    # The next run sees both committed rows: it deletes the witness and keeps the visitor's session.
    following = world.clean()
    assert following.counts == RetentionCounts(chat_session=1) and following.batches == 1
    assert world.session_ids() == {session_id}
    assert world.count("query_run") == 1


# --- scenario B: the retention lock wins --------------------------------------------------------


def test_a_visitor_request_blocked_by_a_deleting_batch_is_refused_and_starts_no_research(
    world: _World,
) -> None:
    headers, session_id = _idle_session(world)
    chat_calls = len(world.agent.fake_chat.requests)
    lock = _Probe(world.engine_of(world.worker_db), SESSION_LOCK, park="after")
    touch = _Probe(world.engine_of(world.app_db), TOUCH)
    cleanup = _Task(world.clean)  # connection B
    try:
        assert lock.parked.wait(WAIT_S)  # B holds FOR UPDATE on the session; nothing deleted yet
        visitor = _Task(lambda: world.ask(headers))  # connection A: a research question
        world.wait_until_blocked_by(touch, lock)  # A's activity update waits for B's lock
        assert visitor.running and cleanup.running
        assert world.session_ids() == {session_id} and world.last_active(session_id) == OPENED
    finally:
        lock.release.set()  # B re-checks, deletes, audits and commits

    report = cleanup.join()
    assert report.counts.chat_session == 1 and report.counts.query_run == 1
    assert report.batches == 1

    # A's update matched no row. The request is refused like any unknown or expired session
    # (public API v1: 410 SESSION_EXPIRED, "please start a new session")...
    response = visitor.join()
    assert response.status_code == 410, response.text
    assert response.json()["error"]["code"] == "SESSION_EXPIRED"
    assert "data" not in response.json()
    # ...and nothing ran or was stored for it: no model call, no run, no orphan row.
    assert len(world.agent.fake_chat.requests) == chat_calls
    for table in ("chat_session", "query_run", "query_step", "answer_evidence"):
        assert world.count(table) == 0, table
    [batch] = world.batch_events()
    assert batch["deleted_chat_session"] == 1 and batch["deleted_query_run"] == 1

    # The token stays refused, on every route, and the visitor can start over.
    assert world.ask(headers).status_code == 410
    assert world.client.get(f"{API}/research/queries/{uuid.uuid4()}", headers=headers).status_code == 410
    with pytest.raises(SessionAccessError):
        world.sessions.resolve(headers[SESSION_HEADER])
    assert world.count("chat_session") == 0  # the refused requests did not re-create the session
    assert world.client.post(f"{API}/sessions", json={}).status_code == 201

    # The run-insert path itself refuses a run of the deleted session (foreign key): no orphan.
    orphan = QueryRunRecord(
        query_run_id=uuid.uuid4(), session_id=session_id, origin="ui", query_text_redacted="q",
        query_sha256=sha256_hex("q"), graph_version="g1", created_at=NOW,
    )
    with pytest.raises(StorageError) as refused:
        world.runs.start(orphan)
    assert refused.value.details.get("sqlstate") == "23503"
    assert world.count("query_run") == 0


def test_a_visitor_request_blocked_by_a_batch_that_rolls_back_proceeds_and_keeps_its_session(
    world: _World,
) -> None:
    """The lock wins but the batch fails (its audit event cannot be written): the deletion rolls
    back, the waiting visitor update applies to the surviving row and the request is served."""
    headers, session_id = _idle_session(world)
    world.execute("REVOKE INSERT ON cii.ingestion_event FROM cii_worker")
    lock = _Probe(world.engine_of(world.worker_db), SESSION_LOCK, park="after")
    touch = _Probe(world.engine_of(world.app_db), TOUCH)
    cleanup = _Task(world.clean)  # connection B
    try:
        assert lock.parked.wait(WAIT_S)
        visitor = _Task(lambda: world.ask(headers))  # connection A
        world.wait_until_blocked_by(touch, lock)
    finally:
        lock.release.set()

    failure = cleanup.error()  # the audit write was refused: the batch and its deletions roll back
    assert isinstance(failure, StorageError) and failure.details.get("sqlstate") == "42501"
    answer = world.finished(headers, visitor.join())
    assert answer["status"] == "completed"
    assert world.session_ids() == {session_id} and world.last_active(session_id) == NOW
    assert world.scalar(
        "SELECT count(*) FROM cii.query_run WHERE session_id = :id", id=session_id
    ) == 2
    assert world.count("ingestion_event") == 0


# --- whole sessions: a session that is kept never loses part of its history ------------------------


def test_a_research_run_stored_inside_the_retention_lock_statement_keeps_the_session_whole(
    world: _World,
) -> None:
    """A run is stored for the session after the retention lock statement took its snapshot and
    before it locks the row (the real run-insert path, ``PostgresQueryRunRepository.start``). The
    session row itself is not updated, so the lock statement still locks it as eligible; the
    batch's re-check under the lock then sees the new run. Nothing of the session is deleted."""
    _headers, session_id = _idle_session(world)
    lock = _Probe(world.engine_of(world.worker_db), SESSION_LOCK)
    in_flight = QueryRunRecord(
        query_run_id=uuid.uuid4(), session_id=session_id, origin="ui", query_text_redacted="q",
        query_sha256=sha256_hex("q"), graph_version="g1", created_at=NOW,
    )
    freezer = world.db.engine()
    try:
        with freezer.connect() as holder:
            frozen = holder.begin()
            holder.execute(text("LOCK TABLE cii.model_usage_ledger IN ACCESS EXCLUSIVE MODE"))
            cleanup = _Task(world.clean)  # connection B
            assert lock.started.wait(WAIT_S)
            deadline = time.monotonic() + WAIT_S
            while not world.scalar("SELECT pg_blocking_pids(:pid)", pid=lock.pid):
                assert time.monotonic() < deadline, "the lock statement never reached the function"
                time.sleep(0.02)
            world.runs.start(in_flight)  # connection A: commits; the session row is not locked yet
            assert world.runs_of(session_id) == 2 and cleanup.running
            frozen.rollback()
    finally:
        freezer.dispose()

    report = cleanup.join()
    assert report.counts == RetentionCounts() and report.batches == 0
    assert report.retained_sessions == 1  # past the cutoff by its activity, kept because in use
    assert world.session_ids() == {session_id} and world.runs_of(session_id) == 2
    assert world.count("answer_evidence") == 1 and world.batch_events() == []


def test_a_visitor_who_returns_between_two_batches_finds_the_session_whole(world: _World) -> None:
    """Two eligible sessions whose runs do not fit in one batch together. The first batch must
    take one whole session and leave the other untouched: when the visitor of the other returns
    before the second batch, every old question of that session is still there."""
    headers, session_id = _idle_session(world)  # one real question, asked at OPENED
    world.seed_run(session_id, OPENED - timedelta(hours=2))
    world.seed_run(session_id, OPENED - timedelta(hours=1))
    other = world.seed_session(OPENED - timedelta(days=1))  # older: first in the batch order
    world.seed_run(other, OPENED - timedelta(days=1))
    assert world.runs_of(session_id) == 3 and world.runs_of(other) == 1

    # Park the job between its first and its second batch: just before the second lock statement.
    second = _Probe(world.engine_of(world.worker_db), SESSION_LOCK, park="before", occurrence=2)
    cleanup = _Task(lambda: world.clean(batch_size=2))  # connection B: 4 runs, 2 per batch
    try:
        assert second.parked.wait(WAIT_S)  # the first batch has committed
        [first] = world.batch_events()
        assert (first["deleted_chat_session"], first["deleted_query_run"]) == (1, 1)
        assert world.session_ids() == {session_id}  # the other session went, whole
        assert world.runs_of(session_id) == 3  # this one was not touched at all

        answer = world.finished(headers, world.ask(headers))  # connection A: the visitor returns
        assert answer["status"] == "completed"
    finally:
        second.release.set()

    report = cleanup.join()
    assert report.counts == RetentionCounts(chat_session=1, query_run=1) and report.batches == 1
    assert world.session_ids() == {session_id}
    assert world.runs_of(session_id) == 4  # the three old questions and the new one
    assert len(world.batch_events()) == 1
