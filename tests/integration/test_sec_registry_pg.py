"""Registry and SEC request log on PostgreSQL, as the pipeline role ``cii_worker`` (E §3.13).

* ``TestPostgresRegistry`` runs the shared registry conformance suite over ``PostgresFilingStore``,
  ``PostgresArtifactStore`` and ``LocalObjectStore``.
* REG-I-04: the DDL CHECKs ``ck_archive_*`` reject inconsistent archive columns written directly.
* ``filing_header_filer.issuer_id`` is set for catalogued filers only.
* ``PostgresSecRequestLog`` stores one path-only row per attempt (no header values).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from cii.contracts.enums import ErrorCode, SecRequestOutcome, SecRequestPurpose, StorageProvider
from cii.contracts.errors import SecError, StorageError
from cii.contracts.ids import filing_id_for, issuer_id_for
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.objectstore.local import LocalObjectStore
from cii.registry.repo_pg import PostgresArtifactStore, PostgresFilingStore
from cii.sec.cache import InMemorySecCache
from cii.sec.client import HttpSecClient
from cii.sec.log import PostgresSecRequestLog
from tests.fakes.sec import FakeSecServer, fixture_bytes, make_sec_client, ok_json, status
from tests.integration.pg import PgDatabase
from tests.unit.registry.conformance import (
    ACC_AGENT_8K,
    ACC_CO_8K,
    CO_ISSUER,
    ISSUER,
    START,
    Backend,
    RegistryConformance,
)

LEAK_MARKER = "DO-NOT-LEAK"


def _add_issuer(database: SqlAlchemyDatabase, cik: str, name: str) -> UUID:
    issuer_id = issuer_id_for(cik)
    with database.transaction() as connection:
        connection.execute(
            text(
                "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, "
                "last_seen_at) VALUES (:issuer_id, :cik, :name, :at, :at) "
                "ON CONFLICT (issuer_id) DO NOTHING"
            ),
            {"issuer_id": issuer_id, "cik": cik, "name": name, "at": START},
        )
    return issuer_id


class TestPostgresRegistry(RegistryConformance):
    @pytest.fixture
    def backend(self, pg_db: PgDatabase, tmp_path: Path) -> Iterator[Backend]:
        database = pg_db.database("cii_worker")
        root = tmp_path / "objects"
        objects = LocalObjectStore(root, "cii-artifacts")

        def replace_object(key: str, data: bytes) -> None:
            path = root.joinpath(*key.split("/"))
            path.unlink()
            path.write_bytes(data)

        self._database = database
        try:
            yield Backend(
                filing_store=PostgresFilingStore(database),
                artifact_store=PostgresArtifactStore(database),
                objects=objects,
                provider=StorageProvider.local,
                bucket="cii-artifacts",
                add_issuer=lambda cik, name: _add_issuer(database, cik, name),
                replace_object=replace_object,
            )
        finally:
            database.dispose()

    def _scalar(self, sql: str, **params: Any) -> Any:
        with self._database.transaction() as connection:
            return connection.execute(text(sql), params).scalar_one()

    def test_header_filer_rows_name_the_issuer_only_when_catalogued(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(ISSUER)
        self.resolve(ACC_CO_8K, ISSUER)
        with self._database.transaction() as connection:
            rows = connection.execute(
                text("SELECT ordinal, cik, issuer_id, header_artifact_id IS NOT NULL AS has_hdr "
                     "FROM cii.filing_header_filer WHERE filing_id = :fid ORDER BY ordinal"),
                {"fid": filing_id_for(ACC_CO_8K)},
            ).all()
        assert [(r.ordinal, r.cik, r.issuer_id, r.has_hdr) for r in rows] == [
            (1, ISSUER, issuer_id_for(ISSUER), True), (2, CO_ISSUER, None, True)
        ]

    @pytest.mark.parametrize(
        "assignment",
        [
            # verified without a header artifact (ck_archive_verified)
            "archive_header_artifact_id = NULL",
            # a URL whose CIK segment differs from archive_cik (ck_archive_url_cik)
            (
                "sec_filing_directory_url = 'https://www.sec.gov/Archives/edgar/data/9990099/"
                "000999009926000040/'"
            ),
            (
                "sec_primary_document_url = 'https://www.sec.gov/Archives/edgar/data/9990002/"
                "000999009926000040/d900040d8k.htm'"
            ),
            # unresolved but still carrying the archive CIK (ck_archive_verified)
            "archive_cik_status = 'unresolved'",
        ],
    )
    def test_the_database_rejects_inconsistent_archive_columns(self, assignment: str) -> None:
        self.catalogue(ISSUER)
        self.upsert(ISSUER)
        self.resolve(ACC_AGENT_8K, ISSUER)
        with pytest.raises(StorageError) as excinfo:  # noqa: SIM117
            with self._database.transaction() as connection:
                connection.execute(
                    text(f"UPDATE cii.filing SET {assignment} WHERE filing_id = :fid"),
                    {"fid": filing_id_for(ACC_AGENT_8K)},
                )
        assert excinfo.value.details["sqlstate"] == "23514"  # check_violation

    def test_urls_on_an_unresolved_filing_are_rejected(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(ISSUER)
        with pytest.raises(StorageError) as excinfo:  # noqa: SIM117
            with self._database.transaction() as connection:
                connection.execute(
                    text("UPDATE cii.filing SET sec_filing_index_url = "
                         "'https://www.sec.gov/Archives/edgar/data/9990001/x' "
                         "WHERE filing_id = :fid"),
                    {"fid": filing_id_for(ACC_AGENT_8K)},
                )
        assert excinfo.value.details["sqlstate"] == "23514"

    def test_a_verified_row_written_by_the_registry_satisfies_every_check(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(ISSUER)
        self.resolve(ACC_AGENT_8K, ISSUER)
        assert self._scalar(
            "SELECT count(*) FROM cii.filing WHERE archive_cik_status = 'verified' AND "
            "archive_header_artifact_id IS NOT NULL AND archive_candidates->>'rule_version' = "
            "'archive_candidates@2.0.0' AND archive_candidates->'selected'->>'basis' = "
            "'first_accepted_in_canonical_order' AND jsonb_array_length("
            "archive_resolution_attempts) = 1"
        ) == 1


def test_the_sec_request_log_stores_one_path_only_row_per_attempt(
    pg_db: PgDatabase, tmp_path: Path
) -> None:
    database = pg_db.database("cii_worker")
    try:
        log = PostgresSecRequestLog(database)
        server = FakeSecServer()
        server.add("/submissions/CIK0009990001.json",
                   status(503, set_cookie=f"s={LEAK_MARKER}"),
                   ok_json(fixture_bytes("submissions_CIK0009990001.json")))
        server.add("/api/xbrl/companyfacts/CIK0009990001.json", status(404))
        base = make_sec_client(tmp_path, server)
        client = HttpSecClient(
            user_agent=f"CII Test {LEAK_MARKER}@example.com",
            egress_authorized=True,
            staging_dir=tmp_path / "staging-pg",
            cache=InMemorySecCache(),
            request_log=log,
            clock=base.clock,
            transport=server.transport(),
            sleep=lambda _s: None,
            random=lambda: 0.0,
        )
        client.get_submissions(ISSUER)
        with pytest.raises(SecError) as excinfo:
            client.get_companyfacts(ISSUER)
        assert excinfo.value.code is ErrorCode.SEC_HTTP_404
        rows = log.since(datetime(2000, 1, 1, tzinfo=UTC))
        assert [(r.path, r.purpose, r.attempt, r.http_status, r.outcome) for r in rows] == [
            ("/submissions/CIK0009990001.json", SecRequestPurpose.submissions, 1, 503,
             SecRequestOutcome.http_error),
            ("/submissions/CIK0009990001.json", SecRequestPurpose.submissions, 2, 200,
             SecRequestOutcome.ok),
            ("/api/xbrl/companyfacts/CIK0009990001.json", SecRequestPurpose.companyfacts, 1, 404,
             SecRequestOutcome.http_error),
        ]
        with database.transaction() as connection:
            dump = connection.execute(
                text("SELECT string_agg(row_to_json(l)::text, '') FROM cii.sec_request_log l")
            ).scalar_one()
        assert LEAK_MARKER not in dump and "example.com" not in dump
    finally:
        database.dispose()


def _submissions_with_quarterlies(extra: int) -> Any:
    """The issuer's submissions fixture plus ``extra`` synthetic 10-Q rows (a large filer's history)."""
    from tests.unit.registry.conformance import submissions

    def edit(data: dict[str, Any]) -> None:
        recent = data["filings"]["recent"]
        source = recent["form"].index("10-Q")
        for n in range(extra):
            for values in recent.values():
                values.append(values[source])
            recent["accessionNumber"][-1] = f"0009990001-25-{900000 + n:06d}"

    return submissions(edit=edit)


def test_a_submissions_upsert_costs_the_same_statements_for_6_or_206_filings(pg_db: PgDatabase) -> None:
    """Daily monitor run 47280044395 spent ~0.95 s per filing on four round trips each from a GitHub-hosted runner.
    The batched upsert reads in two statements and writes in three, whatever the number of filings (an
    executemany is one statement here; psycopg 3 sends its rows in pipeline mode)."""
    from sqlalchemy import event

    from cii.platform.clock import FixedClock
    from cii.platform.db import DatabaseConfig
    from cii.registry.filings import FilingRegistryService
    from tests.integration.pg import _PLACEHOLDER_URL
    from tests.unit.registry.conformance import SNAPSHOT, TRACKED, URLS

    engine = pg_db.engine("cii_worker")
    database = SqlAlchemyDatabase(DatabaseConfig(url=_PLACEHOLDER_URL), engine_factory=lambda *_a, **_k: engine)
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute",
                 lambda _conn, _cur, statement, _params, _ctx, _many: statements.append(statement))
    try:
        _add_issuer(database, ISSUER, "SYNTHETIC POLYMERS CORP")
        registry = FilingRegistryService(PostgresFilingStore(database), urls=URLS, clock=FixedClock(START))
        counts = []
        for doc in (_submissions_with_quarterlies(0), _submissions_with_quarterlies(200)):
            statements.clear()
            summary = registry.upsert_filings_from_submissions(issuer_id_for(ISSUER), ISSUER, doc, SNAPSHOT,
                                                               tracked_forms=TRACKED)
            counts.append(len(statements))
        assert (summary.inserted, summary.unchanged) == (200, 6)
        assert counts[0] == counts[1] <= 10, counts  # independent of the number of filings
        with database.transaction() as connection:
            stored = connection.execute(text(
                "SELECT count(*) FROM cii.filing_issuer WHERE issuer_id = :i"), {"i": issuer_id_for(ISSUER)}).scalar_one()
        assert stored == 206
    finally:
        database.dispose()
