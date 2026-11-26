"""LIN-01, LIN-03 and IDX-I-06 on PostgreSQL with the production stores (N §3, §4; G §6.5, §9.4).

The synthetic scenario of ``tests/e2e_offline/scenario.py`` runs through the composition root on a
disposable database: the worker application (``cii_worker``) discovers, ingests and indexes; the
API application (``cii_app``) answers research questions. Qdrant is the HTTP-level fake, the chat
and embedding models are deterministic fakes, artifacts live in a local object store.

* LIN-01: every answer citation traces from ``answer_evidence`` to the stored original object and
  to the SEC URL of the verified archive CIK (read as the API role).
* LIN-03: an index rebuilt from storage + PostgreSQL into a new collection has the same point IDs
  and returns the same top 10 for every dev query.
* IDX-I-06: ``v_corpus_retrieval_readiness`` and ``IndexService.verify`` report the verified count
  when every corpus document has an upserted chunk, list the document whose chunks failed to
  embed, and write ``corpus_documents_total/ready`` on the manifest.

Every identity, document and number is synthetic; no result is corpus evidence.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, text

from cii.app_services.composition import Application, build_application
from cii.contracts.enums import ChunkIndexStatus, ErrorCode, IndexPurpose
from cii.contracts.errors import IndexingError
from cii.contracts.indexing import IndexScope, IndexSpec
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest
from cii.evaluation.lineage import compare_index_rebuild, sample_citations
from cii.indexing.repo import PostgresIndexRepository
from cii.platform.db import SqlAlchemyDatabase
from tests.e2e_offline.scenario import (
    CHUNKER_ID,
    INDEX_ID,
    ISSUER_ID,
    TENK,
    TENQ,
    Providers,
    providers,
    run_pipeline,
    settings,
)
from tests.integration.pg import PgDatabase
from tests.unit.retrieval.test_lin01_citation_lineage import (
    answered_evidence,
    auditor_for,
    scenario_overrides,
)

LEXICAL = {"tokenizer": "word", "stemmer": "snowball_english", "k": 1.2, "b": 0.75}
DEV_QUERIES = {  # synthetic dev questions about the synthetic issuer
    "SYN-DEV-1": "What environmental risks does Synthetic Polymers Corp describe?",
    "SYN-DEV-2": "environmental permits emissions monitoring",
    "SYN-DEV-3": "revenue and cost of revenue for fiscal 2025",
}


class SwitchableEmbedder:
    """The scenario's embedder; while ``failing`` is set, index embeddings fail (EMBED_FAILED)."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.failing = False

    def embed(self, inputs: Sequence[str], *, purpose: str) -> Any:
        if self.failing and purpose == "embedding_index":
            raise IndexingError(
                ErrorCode.EMBED_FAILED,
                retryable=True,
                user_message="Synthetic embedding failure.",
                details={"failure": "synthetic"},
            )
        return self._inner.embed(inputs, purpose=purpose)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


@dataclasses.dataclass
class Apps:
    worker: Application
    api: Application
    worker_db: SqlAlchemyDatabase
    pg: PgDatabase
    fakes: Providers
    embedder: SwitchableEmbedder
    admin: Engine  # the disposable database's superuser, for seeding and reading the sealed view


@pytest.fixture
def apps(pg_db: PgDatabase, tmp_path: Path) -> Iterator[Apps]:
    fakes = providers(tmp_path)
    worker_db = pg_db.database("cii_worker")
    api_db = pg_db.database("cii_app")
    base = scenario_overrides(fakes, worker_db)
    embedder = SwitchableEmbedder(base.embedder)  # type: ignore[attr-defined]
    worker = build_application(
        settings(tmp_path / "worker"),
        overrides=dataclasses.replace(base, embedder=embedder),  # type: ignore[type-var]
    )
    api = build_application(
        settings(tmp_path / "api"), overrides=scenario_overrides(fakes, api_db)  # type: ignore[arg-type]
    )
    admin = pg_db.engine()
    try:
        run_pipeline(worker)
        yield Apps(worker, api, worker_db, pg_db, fakes, embedder, admin)
    finally:
        admin.dispose()
        worker.close()
        api.close()
        worker_db.dispose()
        api_db.dispose()


def test_lin01_every_answer_citation_traces_to_the_stored_source_on_postgresql(apps: Apps) -> None:
    records = answered_evidence(apps.api)  # query_run / answer_evidence written as cii_app
    sample = sample_citations(records)
    assert sample, "the synthetic answers cite at least one chunk"
    results = auditor_for(apps.api).audit_all(sample)
    assert all(result.passed for result in results), [r.failures() for r in results]


def _spec(index_id: str, *, purpose: IndexPurpose, corpus: UUID | None = None) -> IndexSpec:
    return IndexSpec(
        index_id=index_id,
        purpose=purpose,
        chunker_id=CHUNKER_ID,
        corpus_manifest_id=corpus,
        embedding_model_id="BAAI/bge-small-en-v1.5",
        embedding_dim=384,
        embedding_canary_hash="a" * 64,
        lexical_config=LEXICAL,
    )


def test_lin03_a_rebuilt_index_has_the_same_points_and_the_same_top_10(apps: Apps) -> None:
    service = apps.worker.index_service
    assert service is not None and apps.worker.retriever is not None
    rebuilt = "c2_v1_e2"
    tenk = apps.worker.filings.get_filing(TENK)
    service.create_index(_spec(rebuilt, purpose=IndexPurpose.serving))
    service.enqueue_work_items(rebuilt, [tenk.filing_id])
    summary = service.build(rebuilt, IndexScope())
    assert summary.failed == 0 and summary.pending == 0
    assert service.verify(rebuilt).ok
    original_collection = service.get_index(INDEX_ID).qdrant_collection
    rebuilt_collection = service.get_index(rebuilt).qdrant_collection
    assert original_collection != rebuilt_collection  # a new collection, rebuilt from storage + SQL
    repo = PostgresIndexRepository(apps.worker_db)
    collections = {INDEX_ID: original_collection, rebuilt: rebuilt_collection}

    def upserted(index_id: str) -> set[UUID]:
        return {e.point_id for e in repo.entries(index_id, statuses=[ChunkIndexStatus.upserted])}

    def present(index_id: str, ids: Sequence[UUID]) -> set[UUID]:
        stored = apps.fakes.qdrant.collections[collections[index_id]].points
        return {point_id for point_id in ids if str(point_id) in stored}

    requests = {
        case_id: RetrievalRequest(
            query_text=query, filters=RetrievalFilters(issuer_ids=[ISSUER_ID]), final_k=10
        )
        for case_id, query in DEV_QUERIES.items()
    }
    comparison = compare_index_rebuild(
        original_index_id=INDEX_ID,
        rebuilt_index_id=rebuilt,
        upserted_points=upserted,
        collection_points=present,
        retrieve=apps.worker.retriever.retrieve,
        dev_queries=requests,
    )
    assert comparison.passed, comparison
    assert upserted(INDEX_ID) and comparison.queries_compared == len(DEV_QUERIES)

    # the comparison notices a point lost from the rebuilt collection
    lost = min(upserted(rebuilt), key=str)
    del apps.fakes.qdrant.collections[rebuilt_collection].points[str(lost)]
    broken = compare_index_rebuild(
        original_index_id=INDEX_ID, rebuilt_index_id=rebuilt, upserted_points=upserted,
        collection_points=present, retrieve=apps.worker.retriever.retrieve, dev_queries=requests,
    )
    assert not broken.passed and broken.collection_mismatches == (rebuilt,)


def _seed_corpus(apps: Apps, documents: Sequence[tuple[UUID, UUID, str]]) -> UUID:
    corpus_id = UUID("00000000-0000-4000-8000-00000000c0a5")
    with apps.admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, selection_rules) "
                "VALUES (:id, 'synthetic-readiness-corpus', '0.0.1', 'draft', '{}'::jsonb)"
            ),
            {"id": corpus_id},
        )
        for artifact_id, filing_id, sha in documents:
            connection.execute(
                text(
                    "INSERT INTO cii.corpus_document (corpus_manifest_id, artifact_id, filing_id, issuer_id, "
                    "document_role, sha256, counted) VALUES (:corpus, :artifact, :filing, :issuer, "
                    "'primary_document', :sha, true)"
                ),
                {"corpus": corpus_id, "artifact": artifact_id, "filing": filing_id, "issuer": ISSUER_ID, "sha": sha},
            )
    return corpus_id


def _view(apps: Apps, index_id: str) -> tuple[int, int]:
    with apps.admin.begin() as connection:
        row = connection.execute(
            text(
                "SELECT verified_documents, retrieval_ready_documents "
                "FROM cii.v_corpus_retrieval_readiness WHERE index_id = :id"
            ),
            {"id": index_id},
        ).one()
    return int(row[0]), int(row[1])


def test_idx_i06_readiness_equals_verified_documents_and_lists_the_document_that_failed_to_embed(
    apps: Apps,
) -> None:
    worker = apps.worker
    service = worker.index_service
    assert service is not None
    tenk, tenq = worker.filings.get_filing(TENK), worker.filings.get_filing(TENQ)
    assert worker.ingestion.ingest_filing(tenq.filing_id).error_code is None
    documents: list[tuple[UUID, UUID, str]] = []
    for filing in (tenk, tenq):
        chunks = worker.documents.chunks_for_filing(filing.filing_id, CHUNKER_ID)
        assert chunks
        artifact = worker.artifacts.get(chunks[0].source_artifact_id)
        documents.append((artifact.artifact_id, filing.filing_id, artifact.sha256))
    corpus_id = _seed_corpus(apps, documents)
    index_id = "c2_v1_corpus"
    service.create_index(_spec(index_id, purpose=IndexPurpose.experiment, corpus=corpus_id))

    service.build(index_id, IndexScope(filing_ids=[tenk.filing_id]))
    apps.embedder.failing = True  # the 10-Q's chunks fail to embed
    failed = service.build(index_id, IndexScope(filing_ids=[tenq.filing_id]))
    assert failed.failed > 0 and failed.upserted == 0
    apps.embedder.failing = False
    verification = service.verify(index_id)
    assert verification.readiness is not None
    assert (verification.readiness.verified_documents, verification.readiness.retrieval_ready_documents) == (2, 1)
    assert verification.readiness.not_ready == [documents[1][0]]  # the 10-Q primary document
    assert _view(apps, index_id) == (2, 1)
    record = service.get_index(index_id)
    assert (record.corpus_documents_total, record.corpus_documents_ready) == (2, 1)
    assert record.coverage_measured_at is not None

    retried = service.build(index_id, IndexScope())  # failed entries are retried on the next build
    assert retried.failed == 0 and retried.pending == 0
    verification = service.verify(index_id)
    assert verification.readiness is not None and verification.readiness.not_ready == []
    assert _view(apps, index_id) == (2, 2)
    record = service.get_index(index_id)
    assert (record.corpus_documents_total, record.corpus_documents_ready) == (2, 2)
