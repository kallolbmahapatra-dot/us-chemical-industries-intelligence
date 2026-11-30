"""``cii.ingestion`` repositories on PostgreSQL (migrations 0006 + 0015), as ``cii_worker``.

The registry owns ``filing`` and ``source_artifact``; the minimal parent rows the document tables
reference are inserted here with plain SQL as the superuser (test-local helpers, not registry
code). The end-to-end test wires the pipeline to the PostgreSQL document and dense-unit
repositories and the PostgreSQL event log, with the SEC/registry fakes mirroring each registered
artifact into ``source_artifact``.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from cii.contracts.enums import ArtifactType, DenseUnitReason
from cii.contracts.filing import ProducerProvenance, SourceArtifact
from cii.contracts.sec_payloads import SecDownload
from cii.ingestion.dense_units import TokenBudgetDenseUnitPlanner
from cii.ingestion.reader import ArtifactChunkTextReader
from cii.ingestion.repo import (
    DenseUnitRepository,
    DocumentRepository,
    PostgresDenseUnitRepository,
    PostgresDocumentRepository,
)
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.jobs.events import PostgresJobEventLog
from tests.fakes.ingestion import FakeArtifactRegistry
from tests.fakes.tokenizer import WhitespaceTokenCounter
from tests.integration.pg import PgDatabase
from tests.unit.ingestion import repo_conformance as rc
from tests.unit.ingestion.helpers import make_world, script_10k

_T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def insert_filing(engine: Engine, filing_id: UUID, accession: str, form: str = "10-K") -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO cii.filing (filing_id, accession_number, form, form_family, "
                "is_amendment, filing_date, first_seen_at, last_seen_at) VALUES (:id, :accession, "
                ":form, :family, false, DATE '2026-02-20', :t, :t) ON CONFLICT DO NOTHING"
            ),
            {"id": filing_id, "accession": accession, "form": form, "family": form, "t": _T0},
        )


def insert_artifact(
    engine: Engine,
    artifact_id: UUID,
    *,
    artifact_type: str,
    filing_id: UUID | None,
    derived_from: UUID | None = None,
    url: str | None = None,
    sha256: str | None = None,
    producer: ProducerProvenance | None = None,
) -> None:
    original = derived_from is None and producer is None
    digest = sha256 or artifact_id.hex * 2
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, "
                "filing_id, sec_source_url, retrieved_at, http_status, mime_type, byte_size, "
                "sha256, derived_from_artifact_id, producer_name, producer_version, "
                "producer_config_hash, status) VALUES (:id, :class, :type, :filing, :url, "
                ":retrieved, :status_code, 'text/html', 1, :sha, :parent, :pname, :pversion, "
                ":phash, 'verified') ON CONFLICT DO NOTHING"
            ),
            {
                "id": artifact_id,
                "class": "original" if original else "derived",
                "type": artifact_type,
                "filing": filing_id,
                "url": (url or f"https://www.sec.gov/Archives/edgar/data/1/{artifact_id.hex}")
                if original
                else None,
                "retrieved": _T0 if original else None,
                "status_code": 200 if original else None,
                "sha": digest,
                "parent": derived_from,
                "pname": producer.producer_name
                if producer
                else (None if original else "test.producer"),
                "pversion": producer.producer_version if producer else (None if original else "1"),
                "phash": producer.producer_config_hash
                if producer
                else (None if original else artifact_id.hex * 2),
            },
        )


class TestPostgresRepositories(rc.DocumentRepositoryConformance):
    @pytest.fixture(autouse=True)
    def _database(self, pg_db: PgDatabase) -> Iterator[None]:
        self._pg = pg_db
        self._db = pg_db.database("cii_worker")
        yield
        self._db.dispose()

    def make_repositories(self) -> tuple[DocumentRepository, DenseUnitRepository]:
        return PostgresDocumentRepository(self._db), PostgresDenseUnitRepository(self._db)

    def create_parents(self) -> None:
        engine = self._pg.engine()
        try:
            insert_filing(engine, rc.FILING_A, "0000777001-26-000001")
            insert_filing(engine, rc.FILING_B, "0000777001-26-000002")
            insert_artifact(
                engine, rc.SOURCE_A, artifact_type="primary_document", filing_id=rc.FILING_A
            )
            insert_artifact(
                engine, rc.SOURCE_B, artifact_type="primary_document", filing_id=rc.FILING_B
            )
            for normalized, source, filing in (
                (rc.NORMALIZED_A, rc.SOURCE_A, rc.FILING_A),
                (rc.NORMALIZED_A2, rc.SOURCE_A, rc.FILING_A),
                (rc.NORMALIZED_B, rc.SOURCE_B, rc.FILING_B),
            ):
                insert_artifact(
                    engine,
                    normalized,
                    artifact_type="normalized_document",
                    filing_id=filing,
                    derived_from=source,
                )
            insert_artifact(
                engine,
                rc.CHUNK_SET_A,
                artifact_type="chunk_set",
                filing_id=rc.FILING_A,
                derived_from=rc.NORMALIZED_A,
            )
            insert_artifact(
                engine,
                rc.CHUNK_SET_B,
                artifact_type="chunk_set",
                filing_id=rc.FILING_B,
                derived_from=rc.NORMALIZED_B,
            )
        finally:
            engine.dispose()


class _MirroringArtifacts(FakeArtifactRegistry):
    """The artifact fake, also inserting each registered artifact into ``source_artifact``."""

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self._engine = engine

    def register_original(self, dl: SecDownload, **kwargs: Any) -> SourceArtifact:
        artifact = super().register_original(dl, **kwargs)
        insert_artifact(
            self._engine,
            artifact.artifact_id,
            artifact_type=artifact.artifact_type.value,
            filing_id=artifact.filing_id,
            url=dl.url,
            sha256=artifact.sha256,
        )
        return artifact

    def register_derived(self, src: Path | bytes, **kwargs: Any) -> SourceArtifact:
        artifact = super().register_derived(src, **kwargs)
        insert_artifact(
            self._engine,
            artifact.artifact_id,
            artifact_type=artifact.artifact_type.value,
            filing_id=artifact.filing_id,
            derived_from=artifact.derived_from_artifact_id,
            sha256=artifact.sha256,
            producer=artifact.producer,
        )
        return artifact


def test_pipeline_end_to_end_on_postgres_then_dense_plans(
    pg_db: PgDatabase, tmp_path: Path
) -> None:
    superuser = pg_db.engine()
    database: SqlAlchemyDatabase = pg_db.database("cii_worker")
    try:
        world = make_world(tmp_path)
        documents = PostgresDocumentRepository(database)
        artifacts = _MirroringArtifacts(superuser)
        world.documents = documents  # type: ignore[assignment]
        world.artifacts = artifacts
        world.events = PostgresJobEventLog(database, world.clock)  # type: ignore[assignment]
        world.rebuild()
        filing = script_10k(world)
        insert_filing(superuser, filing.filing_id, filing.accession_number)
        pipeline = world.pipeline
        outcome = pipeline.ingest_filing(filing.filing_id)
        assert outcome.error_code is None
        again = pipeline.ingest_filing(filing.filing_id)  # idempotent on the real tables
        assert again.model_dump() == outcome.model_dump()
        sections = documents.sections_for_filing(filing.filing_id)
        assert sections[0].section_code == "10K.COVER"
        chunks = documents.chunks_for_filing(filing.filing_id, "c3_section_paragraph_table_v1")
        assert len(chunks) == next(
            s.chunk_count
            for s in outcome.chunk_sets
            if s.chunker_id == "c3_section_paragraph_table_v1"
        )
        with superuser.connect() as connection:
            stages = (
                connection.execute(
                    text("SELECT DISTINCT stage FROM cii.ingestion_event WHERE filing_id = :f"),
                    {"f": filing.filing_id},
                )
                .scalars()
                .all()
            )
        assert {"fetch", "parse", "validate", "chunk", "store"} <= set(stages)
        reader = ArtifactChunkTextReader(documents, artifacts)
        planner = TokenBudgetDenseUnitPlanner(
            WhitespaceTokenCounter(),
            120,
            repository=PostgresDenseUnitRepository(database),
            chunk_texts=reader,
        )
        texts = {t.chunk_id: t for t in reader.read([c.chunk_id for c in chunks])}
        plans = [planner.plan(c, texts[c.chunk_id]) for c in chunks]
        assert all(p.status == "planned" and p.reason is DenseUnitReason.ok for p in plans)
        assert planner.plans_for([c.chunk_id for c in chunks]) == plans
        # Re-parse with a new parser version supersedes the old rows on PostgreSQL too.
        world.rebuild(parser_version="1.1.0")
        reparsed = world.pipeline.reparse(filing.filing_id, parser_version="1.1.0")
        (new_normalized,) = reparsed.normalized_artifact_ids
        assert {
            s.normalized_artifact_id for s in documents.sections_for_filing(filing.filing_id)
        } == {new_normalized}
        with superuser.connect() as connection:
            superseded = connection.execute(
                text(
                    "SELECT count(*) FROM cii.document_chunk WHERE filing_id = :f "
                    "AND status = 'superseded'"
                ),
                {"f": filing.filing_id},
            ).scalar_one()
        assert superseded == sum(s.chunk_count for s in outcome.chunk_sets)
        assert len(artifacts.of_type(ArtifactType.normalized_document)) == 2
    finally:
        database.dispose()
        superuser.dispose()
