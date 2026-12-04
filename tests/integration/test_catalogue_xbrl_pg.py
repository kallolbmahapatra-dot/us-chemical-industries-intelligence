"""PostgreSQL conformance of the catalogue and fact repositories and of the catalogue read model.

Runs only when ``CII_TEST_DATABASE_URL`` names a disposable loopback PostgreSQL (see
``tests/integration/pg.py``). Writes connect as ``cii_worker`` (the production writer of these
pipeline tables), the read side as ``cii_app`` (E §3.13), so privileges and row-level security are
exercised. Rows of tables owned by other modules (``source_artifact``, ``filing``) that the foreign
keys require are inserted as the superuser by the fixtures only.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text

from cii.catalogue.models import DecisionWrite, StoredAvailabilityRun
from cii.catalogue.pg_repo import PostgresCatalogueReadModel, PostgresCatalogueRepository
from cii.catalogue.query import RepositoryCatalogueQuery
from cii.catalogue.repo import CatalogueRepository
from cii.contracts.app_views import CatalogueSearch
from cii.contracts.enums import (
    IndustryClassification,
    PublishedTier,
    SecReportingStatus,
)
from cii.contracts.ids import original_artifact_id, sha256_hex
from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.xbrl.repo import PostgresFactRepository
from tests.integration.pg import PgDatabase
from tests.unit.catalogue.repo_conformance import CatalogueRepositoryConformance, decision
from tests.unit.catalogue.support import NOW, availability_result, cik, issuer_record
from tests.unit.xbrl.fact_repo_conformance import FactEnv, FactRepositoryConformance


@pytest.fixture
def worker_db(pg_db: PgDatabase) -> Iterator[SqlAlchemyDatabase]:
    database = pg_db.database("cii_worker")
    try:
        yield database
    finally:
        database.dispose()


@pytest.fixture
def app_db(pg_db: PgDatabase) -> Iterator[SqlAlchemyDatabase]:
    database = pg_db.database("cii_app")
    try:
        yield database
    finally:
        database.dispose()


def insert_source_artifact(pg_db: PgDatabase, n: int, issuer_id: UUID | None = None) -> UUID:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{n:010d}.json"
    digest = sha256_hex(f"synthetic-{n}")
    artifact_id = original_artifact_id(url, digest)
    engine = pg_db.engine()
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, "
                    "issuer_id, sec_source_url, retrieved_at, http_status, mime_type, byte_size, "
                    "sha256, status) VALUES (:id, 'original', 'companyfacts_json', :issuer, :url, "
                    ":at, 200, 'application/json', 10, :sha, 'stored')"
                ),
                {"id": artifact_id, "issuer": issuer_id, "url": url, "at": NOW, "sha": digest},
            )
    finally:
        engine.dispose()
    return artifact_id


class TestPostgresCatalogueRepository(CatalogueRepositoryConformance):
    @pytest.fixture
    def repo(self, worker_db: SqlAlchemyDatabase) -> CatalogueRepository:
        return PostgresCatalogueRepository(worker_db)


class TestPostgresFactRepository(FactRepositoryConformance):
    @pytest.fixture
    def env(
        self, pg_db: PgDatabase, worker_db: SqlAlchemyDatabase, app_db: SqlAlchemyDatabase
    ) -> FactEnv:
        issuer = issuer_record(cik(4242), "Facts Test Co")
        PostgresCatalogueRepository(worker_db).save_issuer(issuer)
        first = insert_source_artifact(pg_db, 1, issuer.issuer_id)
        second = insert_source_artifact(pg_db, 2, issuer.issuer_id)
        return FactEnv(
            repo=PostgresFactRepository(worker_db),
            reader=PostgresFactRepository(app_db),
            issuer_id=issuer.issuer_id,
            cik=issuer.cik,
            artifacts=(first, second),
        )


def test_view_privileges_of_migration_0017(pg_db: PgDatabase) -> None:
    # Migration 0017: caller-rights views, SELECT per role, nothing for PUBLIC.
    engine = pg_db.engine()
    try:
        with engine.connect() as conn:

            def can(role: str, view: str) -> bool:
                return bool(
                    conn.execute(
                        text("SELECT has_table_privilege(:r, :v, 'SELECT')"),
                        {"r": role, "v": f"cii.{view}"},
                    ).scalar_one()
                )

            for view in ("v_catalogue", "v_issuer_availability_current", "v_filing_lineage"):
                assert all(can(role, view) for role in ("cii_app", "cii_worker", "cii_eval"))
            for view in ("v_review_queue", "v_model_usage_daily", "v_corpus_counts"):
                assert not can("cii_app", view)
                assert can("cii_worker", view) and can("cii_eval", view)
            options = conn.execute(
                text(
                    "SELECT c.relname, c.reloptions FROM pg_class c JOIN pg_namespace n "
                    "ON n.oid = c.relnamespace WHERE n.nspname = 'cii' AND c.relkind = 'v'"
                )
            ).all()
            assert options
            assert all("security_invoker=true" in (opts or []) for _name, opts in options)
    finally:
        engine.dispose()


def test_read_model_over_v_catalogue_as_the_app_role(
    pg_db: PgDatabase, worker_db: SqlAlchemyDatabase, app_db: SqlAlchemyDatabase
) -> None:
    writer = PostgresCatalogueRepository(worker_db)
    ready = issuer_record(
        cik(5001),
        "Beta Resins Inc",
        us_domiciled=True,
        sec_reporting_status=SecReportingStatus.active,
    )
    pending = issuer_record(cik(5002), "Gamma Holdings", us_domiciled=True)
    writer.save_issuer(ready)
    writer.save_issuer(pending)
    writer.append_decisions([DecisionWrite(decision=decision(ready.issuer_id, 1))])
    writer.save_availability(
        StoredAvailabilityRun(
            result=availability_result(
                ready.issuer_id,
                ready.cik,
                run_id=UUID(int=9001),
                check_time=NOW - timedelta(hours=1),
            )
        )
    )
    writer.save_availability(
        StoredAvailabilityRun(
            result=availability_result(
                pending.issuer_id,
                pending.cik,
                run_id=UUID(int=9002),
                run_status="failed",
                tier=PublishedTier.C,
            )
        )
    )
    reader = PostgresCatalogueReadModel(app_db)
    rows = {row.cik: row for row in reader.rows()}
    assert set(rows) == {ready.cik, pending.cik}
    beta = rows[ready.cik]
    assert beta.classification is IndustryClassification.core
    assert beta.published_tier is PublishedTier.A
    assert beta.tenq_filing_dates == (date(2026, 5, 1), date(2026, 8, 1), date(2026, 11, 1))
    assert beta.research_readiness == "metadata_only"
    gamma = rows[pending.cik]
    assert gamma.published_tier is None and gamma.last_attempt_status == "failed"
    assert reader.row(ready.issuer_id) == beta

    query = RepositoryCatalogueQuery(
        read_model=reader,
        repo=PostgresCatalogueRepository(app_db),
        clock=FixedClock(NOW),
    )
    page = query.search(CatalogueSearch())
    assert [e.issuer.cik for e in page.items] == [ready.cik]
    entry = page.items[0]
    assert entry.selectable and not entry.chat_enabled and not entry.calc_enabled
    assert not entry.is_stale
    assert query.get_entry(ready.cik) == entry


def test_a_companyfacts_load_resolves_every_accession_in_one_registry_read(pg_db: PgDatabase) -> None:
    """Daily monitor run 47299479987: issuers whose Company Facts were projected took ~100 s longer than
    the others. The projection read the registry once per distinct accession (``get_filing``: ~6 round
    trips, ~0.24 s each from a GitHub-hosted runner). It now resolves them in one read, so a load is
    three statements whatever the number of accessions, and it links the same filings as before."""
    from sqlalchemy import event

    from cii.contracts.errors import CIIError
    from cii.contracts.sec_payloads import SubmissionsDoc
    from cii.platform.db import DatabaseConfig
    from cii.registry.filings import FilingRegistryService
    from cii.registry.repo_pg import PostgresFilingStore
    from cii.xbrl.companyfacts import parse_companyfacts_json
    from cii.xbrl.concept_groups import default_projection, load_concept_groups
    from cii.xbrl.service import CompanyFactsService
    from tests.fakes.sec import fixture_bytes
    from tests.fakes.xbrl import companyfacts_json
    from tests.integration.pg import _PLACEHOLDER_URL
    from tests.unit.registry.conformance import SNAPSHOT, URLS

    engine = pg_db.engine("cii_worker")
    database = SqlAlchemyDatabase(
        DatabaseConfig(url=_PLACEHOLDER_URL), engine_factory=lambda *_a, **_k: engine
    )
    statements: list[str] = []
    event.listen(engine, "before_cursor_execute",
                 lambda _conn, _cur, statement, _params, _ctx, _many: statements.append(statement))
    try:
        issuer = issuer_record(cik(2969), "AIR PRODUCTS & CHEMICALS, INC.")
        PostgresCatalogueRepository(database).save_issuer(issuer)
        artifact = insert_source_artifact(pg_db, 2969, issuer.issuer_id)
        registry = FilingRegistryService(PostgresFilingStore(database), urls=URLS,
                                         clock=FixedClock(NOW))
        registry.upsert_filings_from_submissions(
            issuer.issuer_id, issuer.cik,
            SubmissionsDoc.model_validate_json(fixture_bytes("truth/submissions_CIK0000002969.json")),
            SNAPSHOT, tracked_forms={"10-K"},  # the 10-Q accessions stay unregistered
        )
        service = CompanyFactsService(PostgresFactRepository(database), filings=registry,
                                      clock=FixedClock(NOW))
        doc = companyfacts_json(
            parse_companyfacts_json(fixture_bytes("truth/companyfacts_CIK0000002969.json")),
            snapshot_artifact_id=artifact,
        )
        projection = default_projection(load_concept_groups())
        for expected in ("INSERT INTO cii.financial_fact", "UPDATE cii.financial_fact"):
            statements.clear()
            service.load_companyfacts(issuer.issuer_id, doc, projection)
            assert len(statements) == 3, statements
            assert "FROM cii.filing" in statements[0] and statements[2].startswith(expected)

        with database.transaction() as connection:
            stored: dict[str, UUID | None] = {
                str(row[0]): row[1]
                for row in connection.execute(text(
                    "SELECT DISTINCT accession_number, filing_id FROM cii.financial_fact"))
            }

        def one_by_one(accession: str) -> UUID | None:
            try:
                return registry.get_filing(accession).filing_id
            except CIIError:
                return None

        assert len(stored) >= 10  # one read for all of them, not one each
        assert stored == {accession: one_by_one(accession) for accession in stored}
        assert None in stored.values() and len(set(stored.values())) > 1  # linked and unlinked
    finally:
        database.dispose()
