"""``PostgresCalculationRepository`` against the shared conformance suite, as ``cii_app`` (E §3.13).

The UI role inserts ``calculation_result`` / ``calculation_input`` and may not update them, so the
insert-once rule is also enforced by privileges. Parent rows (issuer, source artifact, financial
facts) are created with plain SQL as the superuser by the test-local helper below; facts are
inserted with ``filing_id`` NULL so no filing rows are needed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import text

from cii.contracts.calc import CalculationResult
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import StorageError
from cii.contracts.facts import FinancialFact
from cii.finance.repo import CalculationRepository, PostgresCalculationRepository
from tests.fakes.finance import SNAPSHOT_ARTIFACT
from tests.integration.pg import PgDatabase
from tests.unit.finance.repo_conformance import CalculationRepositoryConformance, engine_outputs
from tests.unit.finance.world import ISSUER_A, LATEST_INSTANT, standard_world

SEEN = datetime(2026, 11, 1, tzinfo=UTC)


def _facts(results: Sequence[CalculationResult]) -> list[FinancialFact]:
    found: dict[UUID, FinancialFact] = {}
    for result in results:
        for item in result.trace.inputs:
            if item.fact is not None:
                found[item.fact.fact_id] = item.fact
    return list(found.values())


def seed_parents(pg_db: PgDatabase, results: Sequence[CalculationResult]) -> None:
    """Superuser inserts of the minimal parent rows the calculation rows reference."""
    engine = pg_db.engine()
    try:
        with engine.begin() as connection:
            issuers = {
                (r.issuer_id, item.fact.cik)
                for r in results
                for item in r.trace.inputs
                if item.fact is not None
            }
            for issuer_id, cik in sorted(issuers):
                connection.execute(
                    text(
                        "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, "
                        "last_seen_at) VALUES (:id, :cik, 'Synthetic Chemical Co', :t, :t) "
                        "ON CONFLICT DO NOTHING"
                    ),
                    {"id": issuer_id, "cik": cik, "t": SEEN},
                )
            connection.execute(
                text(
                    "INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, "
                    "sec_source_url, retrieved_at, http_status, mime_type, byte_size, sha256, "
                    "status) VALUES (:id, 'original', 'companyfacts_json', "
                    "'https://data.sec.gov/api/xbrl/companyfacts/CIK0000900001.json', :t, 200, "
                    "'application/json', 10, :sha, 'verified') ON CONFLICT DO NOTHING"
                ),
                {"id": SNAPSHOT_ARTIFACT, "t": SEEN, "sha": "ab" * 32},
            )
            for fact in _facts(results):
                connection.execute(
                    text(
                        "INSERT INTO cii.financial_fact (fact_id, issuer_id, cik, taxonomy, tag, "
                        "is_custom_taxonomy, unit, value_numeric, decimals, period_type, "
                        "period_start, period_end, reported_fiscal_year, reported_fiscal_period, "
                        "form, filed_date, accession_number, filing_id, frame, dimensions, "
                        "dims_hash, source_kind, source_artifact_id, first_source_artifact_id, "
                        "extraction_version, status, first_seen_at, last_seen_at) VALUES "
                        "(:fact_id, :issuer_id, :cik, :taxonomy, :tag, false, :unit, :value, NULL, "
                        ":period_type, :start, :end, :fy, :fp, :form, :filed, :accession, NULL, "
                        "NULL, CAST(:dims AS jsonb), :dims_hash, 'companyfacts', :artifact, "
                        ":artifact, :version, :status, :t, :t) ON CONFLICT DO NOTHING"
                    ),
                    {
                        "fact_id": fact.fact_id,
                        "issuer_id": fact.issuer_id,
                        "cik": fact.cik,
                        "taxonomy": fact.taxonomy,
                        "tag": fact.tag,
                        "unit": fact.unit,
                        "value": fact.value_numeric,
                        "period_type": fact.period_type.value,
                        "start": fact.period_start,
                        "end": fact.period_end,
                        "fy": fact.reported_fiscal_year,
                        "fp": fact.reported_fiscal_period,
                        "form": fact.form,
                        "filed": fact.filed_date,
                        "accession": fact.accession_number,
                        "dims": json.dumps(fact.dimensions),
                        "dims_hash": fact.dims_hash,
                        "artifact": SNAPSHOT_ARTIFACT,
                        "version": fact.extraction_version,
                        "status": fact.status.value,
                        "t": SEEN,
                    },
                )
    finally:
        engine.dispose()


class TestPostgresCalculationRepository(CalculationRepositoryConformance):
    @pytest.fixture(autouse=True)
    def _database(self, pg_db: PgDatabase) -> Iterator[None]:
        self._pg = pg_db
        self._db = pg_db.database("cii_app")
        yield
        self._db.dispose()

    def make_repository(self) -> CalculationRepository:
        return PostgresCalculationRepository(self._db)

    def prepare(self, results: Sequence[CalculationResult]) -> None:
        seed_parents(self._pg, results)


def test_the_engine_persists_insert_once_as_the_ui_role(pg_db: PgDatabase) -> None:
    world = standard_world()
    seed_parents(pg_db, [result for result, _ in engine_outputs(standard_world())])
    database = pg_db.database("cii_app")
    try:
        repository = PostgresCalculationRepository(database)
        engine = world.engine(repository=repository)
        first = world.calc("debt_to_equity_v1", LATEST_INSTANT, engine=engine)
        second = world.calc(
            "debt_to_equity_v1", LATEST_INSTANT, engine=world.engine(repository=repository)
        )
        assert second.calc_id == first.calc_id and second == first
        assert first.citations and first.citations[0].sec_filing_index_url is not None
        debt = world.calc("total_debt_v1", LATEST_INSTANT, engine=engine)
        rows = repository.inputs(first.calc_id)
        assert {(row.role, row.input_calc_id) for row in rows if row.input_calc_id} == {
            ("debt", debt.calc_id)
        }
        with database.transaction() as connection:
            count = connection.execute(
                text("SELECT count(*) FROM cii.calculation_result WHERE issuer_id = :i"),
                {"i": ISSUER_A},
            ).scalar_one()
            stored = connection.execute(
                text(
                    "SELECT value, selection_policy, definition_hash, period_end "
                    "FROM cii.calculation_result WHERE calc_id = :c"
                ),
                {"c": first.calc_id},
            ).one()
        assert count == 2  # debt-to-equity and its total_debt_v1 input
        assert stored.value == first.value
        assert stored.selection_policy == "latest_quarterly_report_basis"
        assert stored.definition_hash == first.trace.definition_hash
        assert stored.period_end == first.trace.period_end
    finally:
        database.dispose()


def test_the_ui_role_cannot_rewrite_a_stored_calculation(pg_db: PgDatabase) -> None:
    outputs = engine_outputs()
    seed_parents(pg_db, [result for result, _ in outputs])
    database = pg_db.database("cii_app")
    try:
        repository = PostgresCalculationRepository(database)
        result, links = outputs[0]
        repository.insert_once(result, links)
        with pytest.raises(StorageError) as excinfo, database.transaction() as connection:
            connection.execute(
                text("UPDATE cii.calculation_result SET value = 0 WHERE calc_id = :c"),
                {"c": result.calc_id},
            )
        assert excinfo.value.code is ErrorCode.STORE_WRITE_FAILED
        assert excinfo.value.details["sqlstate"] == "42501"
    finally:
        database.dispose()


def test_no_float_reaches_the_jsonb_columns(pg_db: PgDatabase) -> None:
    outputs = engine_outputs()
    seed_parents(pg_db, [result for result, _ in outputs])
    database = pg_db.database("cii_app")
    try:
        repository = PostgresCalculationRepository(database)
        for result, links in outputs:
            repository.insert_once(result, links)
        with database.transaction() as connection:
            kinds = (
                connection.execute(
                    text(
                        "WITH RECURSIVE walk(v) AS ("
                        "  SELECT doc FROM (SELECT trace AS doc FROM cii.calculation_result "
                        "    UNION ALL SELECT warnings FROM cii.calculation_result) roots "
                        "  UNION ALL "
                        "  SELECT child.v FROM walk, LATERAL ("
                        "    SELECT e.value FROM jsonb_each(CASE WHEN "
                        "      jsonb_typeof(walk.v) = 'object' THEN walk.v ELSE '{}'::jsonb END) e "
                        "    UNION ALL SELECT a.value FROM jsonb_array_elements(CASE WHEN "
                        "      jsonb_typeof(walk.v) = 'array' THEN walk.v ELSE '[]'::jsonb END) a"
                        "  ) child(v)) "
                        "SELECT DISTINCT v::text FROM walk WHERE jsonb_typeof(v) = 'number'"
                    )
                )
                .scalars()
                .all()
            )
        # JSON numbers are only integers (counts, decimals, fiscal years); every Decimal is a
        # JSON string, so no binary float can come back from the column.
        assert kinds and all(value.lstrip("-").isdigit() for value in kinds)
    finally:
        database.dispose()
