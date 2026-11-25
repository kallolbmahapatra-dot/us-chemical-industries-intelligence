"""``PostgresQueryRunRepository`` against the shared conformance suite, as the UI role ``cii_app``.

``answer_evidence.issuer_id`` references ``cii.issuer``, so each test inserts one minimal issuer row
as the superuser (catalogue data is not the agent's to write) and uses ``catalogue`` evidence.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from cii.agents.query import QueryRunQueryImpl
from cii.agents.repo import PostgresQueryRunRepository, QueryRunRepository
from cii.contracts.enums import RunStatus
from cii.contracts.errors import StorageError
from cii.contracts.issuer import IssuerRef
from tests.fakes.agents import DOW, Harness, new_id
from tests.integration.pg import PgDatabase
from tests.unit.agents.repo_conformance import QueryRunRepositoryConformance


def insert_session(pg_db: PgDatabase) -> UUID:
    session_id = uuid4()
    engine = pg_db.engine()
    try:
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO cii.chat_session (session_id, user_ref) VALUES (:id, :ref)"),
                {"id": session_id, "ref": f"anon:{session_id.hex}"},
            )
    finally:
        engine.dispose()
    return session_id


def insert_issuer(pg_db: PgDatabase, ref: IssuerRef) -> None:
    engine = pg_db.engine()
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
                    "VALUES (:issuer_id, :cik, :name, :at, :at) ON CONFLICT DO NOTHING"
                ),
                {"issuer_id": ref.issuer_id, "cik": ref.cik, "name": ref.name, "at": datetime.now(UTC)},
            )
    finally:
        engine.dispose()


class TestPostgresQueryRunRepository(QueryRunRepositoryConformance):
    issuer = DOW

    @pytest.fixture(autouse=True)
    def _database(self, pg_db: PgDatabase) -> Iterator[None]:
        insert_issuer(pg_db, self.issuer)
        self._pg = pg_db
        self._db = pg_db.database("cii_app")
        yield
        self._db.dispose()

    def make_repo(self) -> QueryRunRepository:
        return PostgresQueryRunRepository(self._db)

    def make_session(self) -> UUID:
        return insert_session(self._pg)


def test_the_ui_role_cannot_write_evaluation_linked_runs(pg_db: PgDatabase) -> None:
    """0014 RESTRICTIVE policy: cii_app never writes a query_run with an eval_run_id."""
    database = pg_db.database("cii_app")
    try:
        repo = PostgresQueryRunRepository(database)
        suite = TestPostgresQueryRunRepository()
        suite.issuer = DOW
        record = suite.run_record(session_id=None).model_copy(update={"origin": "eval", "eval_run_id": uuid4()})
        with pytest.raises(StorageError):
            repo.start(record)
    finally:
        database.dispose()


def test_a_full_agent_run_persists_and_reads_back_as_the_ui_role(pg_db: PgDatabase) -> None:
    """A catalogue question end to end: query_run, query_step and answer_evidence rows, then the
    session-scoped read side."""
    insert_issuer(pg_db, DOW)
    database = pg_db.database("cii_app")
    try:
        repo = PostgresQueryRunRepository(database)
        h = Harness(chat_script=["Dow Inc. has 3 10-K filings in the catalogue [E1]."], repo=repo)
        session = insert_session(pg_db)
        env = h.run("Is Dow covered in the catalogue?", session_id=session)
        assert env.status is RunStatus.completed
        assert [s.node.value for s in repo.steps(env.query_run_id)][-1] == "finalize"
        rows = repo.evidence(env.query_run_id)
        assert [(r.evidence_kind.value, r.is_cited, r.citation_no) for r in rows] == [("catalogue", True, 1)]
        query = QueryRunQueryImpl(repo, catalogue=h.catalogue)
        stored = query.answer(session, env.query_run_id)
        assert stored is not None and stored.citations == env.citations
        assert stored.answer_markdown == env.answer_markdown
        assert query.answer(new_id(), env.query_run_id) is None
        assert [s.query_run_id for s in query.summaries(session)] == [env.query_run_id]
        assert query.progress(session, env.query_run_id)
    finally:
        database.dispose()
