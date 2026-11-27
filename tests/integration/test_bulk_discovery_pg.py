"""Bulk ``submissions.zip`` discovery over PostgreSQL (ADR-0006; D-7).

Runs only with ``CII_TEST_DATABASE_URL`` (a disposable loopback PostgreSQL, ``tests/integration/
pg.py``). The pipeline writes as ``cii_worker``; the read model is read as ``cii_app``. The census
ZIP is synthetic (``tests/fakes/bulk_zip.py``) and served by the scripted ``FakeSecClient``;
artifacts go to a ``LocalObjectStore`` under ``tmp_path``. No provider is contacted.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from cii.catalogue.census_export import build_census_catalogue, write_census_catalogue
from cii.catalogue.discovery import BULK_SOURCE, RuleBasedDiscoveryService
from cii.catalogue.eligibility import RuleBasedEligibilityService
from cii.catalogue.pg_repo import PostgresCatalogueReadModel, PostgresCatalogueRepository
from cii.contracts.enums import (
    DiscoveryPresence,
    ErrorCode,
    IndustryClassification,
    RunLifecycleStatus,
    StorageProvider,
)
from cii.contracts.errors import SecError
from cii.contracts.filing import FilingQuery
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.objectstore.local import LocalObjectStore
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.repo_pg import PostgresArtifactStore, PostgresFilingStore
from cii.sec.urls import EdgarUrls
from tests.fakes.bulk_zip import BulkZipBuilder, periodic_filings, scik, standard_census
from tests.fakes.catalogue import FakeSecClient
from tests.integration.pg import PgDatabase
from tests.unit.catalogue.support import AVAILABILITY_RULES, ELIGIBILITY_RULES, NOW, SequentialIds

TABLES = (
    "issuer",
    "issuer_alias",
    "issuer_ticker_observation",
    "issuer_sic_observation",
    "issuer_eligibility_decision",
    "discovery_run",
)


@dataclass
class Env:
    db: SqlAlchemyDatabase
    pg: PgDatabase
    repo: PostgresCatalogueRepository
    sec: FakeSecClient
    filings: FilingRegistryService
    discovery: RuleBasedDiscoveryService

    def scalar(self, sql: str, **params: Any) -> Any:
        with self.db.transaction() as conn:
            return conn.execute(text(sql), params).scalar_one()

    def counts(self) -> dict[str, int]:
        # Table names come from the TABLES constant above, never from input.
        return {t: self.scalar(f"SELECT count(*) FROM cii.{t}") for t in TABLES}


@pytest.fixture
def env(pg_db: PgDatabase, tmp_path: Path) -> Iterator[Env]:
    database = pg_db.database("cii_worker")
    clock = FixedClock(NOW)
    ids = SequentialIds(1000)
    repo = PostgresCatalogueRepository(database)
    filings = FilingRegistryService(PostgresFilingStore(database), urls=EdgarUrls(), clock=clock)
    artifacts = ArtifactRegistryService(
        PostgresArtifactStore(database),
        LocalObjectStore(tmp_path / "objects"),
        filings=filings,
        clock=clock,
        provider=StorageProvider.local,
        bucket="cii-artifacts",
        writes_authorized=True,
    )
    sec = FakeSecClient()
    discovery = RuleBasedDiscoveryService(
        repo=repo,
        sec=sec,
        filings=filings,
        artifacts=artifacts,
        eligibility=RuleBasedEligibilityService(
            repo, ELIGIBILITY_RULES, clock=clock, filings=filings, id_factory=ids
        ),
        eligibility_rules=ELIGIBILITY_RULES,
        availability_rules=AVAILABILITY_RULES,
        clock=clock,
        id_factory=ids,
        bulk_staging_dir=tmp_path / "bulk",
    )
    try:
        yield Env(database, pg_db, repo, sec, filings, discovery)
    finally:
        database.dispose()


def test_a_bulk_run_persists_the_run_issuers_observations_and_extracts(env: Env) -> None:
    env.sec.bulk_zip = standard_census().build()
    outcome = env.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.succeeded
    run = env.repo.get_discovery_run(outcome.summary.run_id)
    assert run is not None and run.status is RunLifecycleStatus.succeeded
    assert run.counts["candidates"] == 7 and run.counts["reconciliation_failures"] == 0
    assert run.source_metadata["sha256"] == outcome.source_metadata["sha256"]
    assert run.candidate_manifest_artifact_id == outcome.summary.candidate_manifest_artifact_id
    assert env.scalar("SELECT count(*) FROM cii.issuer") == 7
    assert env.scalar(
        "SELECT count(*) FROM cii.source_artifact WHERE artifact_type = 'bulk_candidate_extract' "
        "AND issuer_id IS NOT NULL AND sec_source_url LIKE '%/bulkdata/submissions.zip'"
    ) == 7
    assert env.scalar(
        "SELECT count(DISTINCT source) FROM cii.issuer_sic_observation WHERE source = :s",
        s=BULK_SOURCE,
    ) == 1
    assert env.scalar(
        "SELECT count(*) FROM cii.issuer_ticker_observation WHERE source <> :s", s=BULK_SOURCE
    ) == 0
    assert env.scalar(
        "SELECT count(*) FROM cii.issuer WHERE first_discovery_run_id = :r", r=run.run_id
    ) == 7
    resins = env.repo.get_issuer(issuer_id_for(scik(1)))
    assert resins is not None and resins.classification is IndustryClassification.core
    assert resins.us_domiciled is True and resins.incorporation_jurisdiction == "Delaware"
    agro = env.repo.get_issuer(issuer_id_for(scik(7)))
    assert agro is not None and agro.us_domiciled is None  # P7 is not in the US seed (D-08)
    filings = env.filings.list_filings(FilingQuery(issuer_ids=[issuer_id_for(scik(1))]))
    assert {f.form for f in filings} >= {"10-K", "10-Q"}


def test_a_rerun_over_the_same_zip_changes_no_catalogue_rows(env: Env) -> None:
    env.sec.bulk_zip = standard_census().build()
    first = env.discovery.run_bulk_census()
    before = env.counts()
    extracts = env.scalar(
        "SELECT count(*) FROM cii.source_artifact WHERE artifact_type = 'bulk_candidate_extract'"
    )
    second = env.discovery.run_bulk_census()
    after = env.counts()
    assert second.candidate_set_sha256 == first.candidate_set_sha256
    assert second.summary.counts["unchanged"] == 7
    assert {k: v for k, v in after.items() if k != "discovery_run"} == {
        k: v for k, v in before.items() if k != "discovery_run"
    }
    assert after["discovery_run"] == before["discovery_run"] + 1
    assert env.scalar(
        "SELECT count(*) FROM cii.source_artifact WHERE artifact_type = 'bulk_candidate_extract'"
    ) == extracts


def test_a_changed_census_appends_history_and_marks_missing_issuers(env: Env) -> None:
    env.sec.bulk_zip = standard_census().build()
    env.discovery.run_bulk_census()
    changed = BulkZipBuilder()
    changed.main(
        scik(1),
        name="Synthetic Resins Holdings Inc",
        sic="2851",
        filings=periodic_filings(),
        tickers=("SYRH",),
        exchanges=("Nasdaq",),
    )
    for n, sic in ((3, "2800"), (7, "2870"), (8, "2860"), (9, "2844"), (10, "2810")):
        changed.main(scik(n), sic=sic, filings=periodic_filings())
    env.sec.bulk_zip = changed.build()
    outcome = env.discovery.run_bulk_census()
    assert outcome.known_absent == (scik(2),)
    issuer_id = issuer_id_for(scik(1))
    assert env.scalar(
        "SELECT count(*) FROM cii.issuer_sic_observation WHERE issuer_id = :i", i=issuer_id
    ) == 2
    assert env.scalar(
        "SELECT sic FROM cii.issuer_sic_observation WHERE issuer_id = :i AND is_current",
        i=issuer_id,
    ) == "2851"
    assert env.scalar(
        "SELECT count(*) FROM cii.issuer_eligibility_decision WHERE issuer_id = :i", i=issuer_id
    ) == 2
    missing = env.repo.get_issuer(issuer_id_for(scik(2)))
    assert missing is not None
    assert missing.discovery_presence is DiscoveryPresence.missing_from_latest_run
    assert env.scalar("SELECT count(*) FROM cii.issuer") == 7  # never deleted


def test_failed_and_partial_runs_are_recorded(env: Env) -> None:
    env.sec.bulk_zip = SecError(ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="down")
    with pytest.raises(SecError):
        env.discovery.run_bulk_census()
    with env.db.transaction() as conn:
        status, error = conn.execute(
            text("SELECT status, error->>'code' FROM cii.discovery_run")
        ).one()
    assert (status, error) == ("failed", "SEC_HTTP_5XX")
    env.sec.bulk_zip = standard_census().raw(f"CIK{scik(40)}.json", b"{oops").build()
    outcome = env.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.partial
    assert env.scalar(
        "SELECT count(*) FROM cii.discovery_run WHERE status = 'partial'"
    ) == 1


def test_the_read_model_shows_bulk_observations(env: Env) -> None:
    env.sec.bulk_zip = standard_census().build()
    env.discovery.run_bulk_census()
    app_db = env.pg.database("cii_app")
    try:
        row = PostgresCatalogueReadModel(app_db).row(issuer_id_for(scik(2)))
    finally:
        app_db.dispose()
    assert row is not None
    assert sorted(row.tickers) == ["SYCO", "SYCP"]
    assert row.classification is IndustryClassification.adjacent


def test_the_catalogue_export_reads_the_stored_decisions(env: Env, tmp_path: Path) -> None:
    env.sec.bulk_zip = standard_census().build()
    outcome = env.discovery.run_bulk_census()
    catalogue = build_census_catalogue(
        outcome,
        rules=ELIGIBILITY_RULES,
        data_label="synthetic_test_data",
        generated_at=NOW,
        repo=env.repo,
    )
    manifest = write_census_catalogue(catalogue, tmp_path / "out")
    assert manifest["all_checks_hold"] is True
    stored = [r for r in catalogue.rows if r["persisted_in_catalogue"]]
    assert len(stored) == 7
    assert {r["decision_source"] for r in stored} == {"stored_decision"}
    resins = next(r for r in catalogue.rows if r["cik"] == scik(1))
    assert resins["incorporation_jurisdiction"] == "Delaware" and resins["us_domiciled"] is True
