"""One behavioural suite for every ``IndexRepository`` implementation (conventions §3).

Subclasses provide ``make_repo()``, ``seed_documents(spec)`` (chunks grouped under source
artifacts; PostgreSQL inserts the parent rows the foreign keys need) and
``seed_corpus(corpus_manifest_id, artifact_ids)``. The in-memory implementation runs in the
default suite (``tests/unit/indexing/test_repo.py``); PostgreSQL runs the same tests in
``tests/integration/test_indexing_pg.py`` as ``cii_worker``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from cii.contracts.enums import (
    ChunkIndexStatus,
    ErrorCode,
    IndexPurpose,
    IndexStatus,
    LexicalMode,
    VectorDistance,
)
from cii.contracts.errors import IndexingError
from cii.contracts.indexing import IndexManifestRecord
from cii.indexing.models import DenseConfig, EntryResult, IndexManifest
from cii.indexing.repo import IndexRepository
from cii.platform.vectorstore.search_port import DenseLayout
from tests.unit.indexing.builders import (
    CANARY,
    CHUNKER_ID,
    MODEL_ID,
    PLANNER_VERSION,
    SERIALIZER_VERSION,
    START,
    TOKENIZER_ID,
)


def manifest(
    index_id: str = "c2_v1_e1",
    *,
    purpose: IndexPurpose = IndexPurpose.serving,
    status: IndexStatus = IndexStatus.building,
    corpus_manifest_id: UUID | None = None,
    layout: DenseLayout = DenseLayout.multivector_maxsim,
) -> IndexManifest:
    record = IndexManifestRecord(
        index_id=index_id,
        qdrant_collection=f"cii_prod_{index_id}",
        purpose=purpose,
        chunker_id=CHUNKER_ID,
        corpus_manifest_id=corpus_manifest_id,
        embedding_model_id=MODEL_ID,
        embedding_dim=384,
        embedding_canary_hash=CANARY,
        distance=VectorDistance.cosine,
        lexical_mode=LexicalMode.qdrant_fulltext_bm25,
        lexical_config={"tokenizer": "word", "k": 1.2, "b": 0.75},
        payload_schema_version="payload.v1",
        qdrant_server_version="1.20.2",
        status=status,
        is_serving_active=False,
        point_count=None,
        corpus_documents_total=None,
        corpus_documents_ready=None,
        coverage_measured_at=None,
        created_at=START,
        ready_at=START if status is IndexStatus.ready else None,
        retired_at=None,
    )
    dense = DenseConfig(
        provider="iit",
        model_id=MODEL_ID,
        dimension=384,
        preprocessing_version="bge_raw_v1",
        serializer_version=SERIALIZER_VERSION,
        planner_version=PLANNER_VERSION,
        tokenizer_id=TOKENIZER_ID,
        layout=layout,
        generation=1,
    )
    return IndexManifest(record=record, dense_config=dense)


class IndexRepositoryConformance:
    """Mixin: define ``make_repo``, ``seed_documents`` and ``seed_corpus`` in the subclass."""

    def make_repo(self) -> IndexRepository:  # pragma: no cover - overridden
        raise NotImplementedError

    def seed_documents(self, spec: dict[str, int]) -> dict[str, tuple[UUID, list[UUID]]]:
        raise NotImplementedError  # pragma: no cover - overridden

    def seed_corpus(self, corpus_manifest_id: UUID, artifact_ids: list[UUID]) -> None:
        raise NotImplementedError  # pragma: no cover - overridden

    def chunks(self, count: int) -> list[UUID]:
        return self.seed_documents({"doc": count})["doc"][1]

    # -- manifests ----------------------------------------------------------------------------

    def test_insert_is_idempotent_and_round_trips_dense_config(self) -> None:
        repo = self.make_repo()
        original = manifest()
        assert repo.insert_manifest(original) is True
        assert repo.insert_manifest(original) is False
        loaded = repo.get_manifest("c2_v1_e1")
        assert loaded == original
        assert loaded is not None and loaded.dense_config.layout is DenseLayout.multivector_maxsim
        assert repo.get_manifest("unknown_index") is None

    def test_a_collection_name_belongs_to_one_index(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest("c2_v1_e1"))
        clash = manifest("c2_v1_e2")
        clash = IndexManifest(
            record=clash.record.model_copy(update={"qdrant_collection": "cii_prod_c2_v1_e1"}),
            dense_config=clash.dense_config,
        )
        with pytest.raises(IndexingError) as excinfo:
            repo.insert_manifest(clash)
        assert excinfo.value.details["failure"] == "collection_name_taken"

    def test_status_and_verification_updates(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest())
        repo.set_verification(
            "c2_v1_e1",
            point_count=3,
            corpus_documents_total=None,
            corpus_documents_ready=None,
            measured_at=START,
        )
        repo.set_status("c2_v1_e1", IndexStatus.ready, ready_at=START + timedelta(minutes=1))
        loaded = repo.get_manifest("c2_v1_e1")
        assert loaded is not None
        assert loaded.record.point_count == 3
        assert loaded.record.coverage_measured_at == START
        assert loaded.record.status is IndexStatus.ready
        assert loaded.record.ready_at == START + timedelta(minutes=1)
        with pytest.raises(IndexingError):
            repo.set_status("unknown_index", IndexStatus.ready)

    def test_list_hides_retired_manifests_by_default(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest("c2_v1_e1"))
        repo.insert_manifest(manifest("c3_v1_e1"))
        repo.set_status("c3_v1_e1", IndexStatus.retired, retired_at=START)
        assert [m.index_id for m in repo.list_manifests()] == ["c2_v1_e1"]
        assert [m.index_id for m in repo.list_manifests(include_retired=True)] == [
            "c2_v1_e1",
            "c3_v1_e1",
        ]

    # -- serving switch -----------------------------------------------------------------------

    def test_activation_switches_the_single_serving_index(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest("c2_v1_e1", status=IndexStatus.ready))
        repo.insert_manifest(manifest("c3_v1_e1", status=IndexStatus.ready))
        assert repo.serving_manifest() is None
        repo.activate("c2_v1_e1")
        serving = repo.serving_manifest()
        assert serving is not None and serving.index_id == "c2_v1_e1"
        repo.activate("c3_v1_e1")
        serving = repo.serving_manifest()
        assert serving is not None and serving.index_id == "c3_v1_e1"
        previous = repo.get_manifest("c2_v1_e1")
        assert previous is not None and previous.record.is_serving_active is False

    @pytest.mark.parametrize(
        "overrides",
        [{"status": IndexStatus.building}, {"purpose": IndexPurpose.experiment, "status": IndexStatus.ready}],
    )
    def test_only_a_ready_serving_index_can_be_activated(self, overrides: dict[str, Any]) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest("c2_v1_e1", status=IndexStatus.ready))
        repo.activate("c2_v1_e1")
        repo.insert_manifest(manifest("c3_v1_e1", **overrides))
        with pytest.raises(IndexingError) as excinfo:
            repo.activate("c3_v1_e1")
        assert excinfo.value.code is ErrorCode.INDEX_NOT_READY
        serving = repo.serving_manifest()
        assert serving is not None and serving.index_id == "c2_v1_e1"  # unchanged (rolled back)

    def test_activating_an_unknown_index_is_refused(self) -> None:
        with pytest.raises(IndexingError) as excinfo:
            self.make_repo().activate("unknown_index")
        assert excinfo.value.details["failure"] == "index_unknown"

    def test_leaving_ready_clears_the_serving_flag(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest(status=IndexStatus.ready))
        repo.activate("c2_v1_e1")
        repo.set_status("c2_v1_e1", IndexStatus.failed)
        assert repo.serving_manifest() is None

    # -- entries ------------------------------------------------------------------------------

    def test_enqueue_creates_pending_entries_once(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest())
        chunk_ids = self.chunks(3)
        assert repo.enqueue("c2_v1_e1", chunk_ids) == 3
        assert repo.enqueue("c2_v1_e1", chunk_ids + chunk_ids[:1]) == 0
        entries = repo.entries("c2_v1_e1")
        assert {e.chunk_id for e in entries} == set(chunk_ids)
        assert all(e.status is ChunkIndexStatus.pending and e.point_id == e.chunk_id for e in entries)
        assert all(e.attempts == 0 and e.error_code is None for e in entries)
        assert repo.enqueue("c2_v1_e1", []) == 0

    def test_enqueue_needs_a_manifest(self) -> None:
        repo = self.make_repo()
        with pytest.raises(IndexingError):
            repo.enqueue("unknown_index", self.chunks(1))

    def test_results_update_status_and_count_attempts(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest())
        first, second, third = self.chunks(3)
        repo.enqueue("c2_v1_e1", [first, second, third])
        repo.record_results(
            "c2_v1_e1",
            [
                EntryResult(chunk_id=first, status=ChunkIndexStatus.upserted, indexed_at=START),
                EntryResult(
                    chunk_id=second, status=ChunkIndexStatus.failed, error_code="empty_input"
                ),
            ],
        )
        repo.record_results(
            "c2_v1_e1",
            [EntryResult(chunk_id=second, status=ChunkIndexStatus.failed, error_code="EMBED_FAILED")],
        )
        by_id = {e.chunk_id: e for e in repo.entries("c2_v1_e1")}
        assert by_id[first].status is ChunkIndexStatus.upserted
        assert by_id[first].indexed_at == START and by_id[first].attempts == 1
        assert by_id[second].error_code == "EMBED_FAILED" and by_id[second].attempts == 2
        retry = repo.entries(
            "c2_v1_e1", statuses=[ChunkIndexStatus.pending, ChunkIndexStatus.failed]
        )
        assert {e.chunk_id for e in retry} == {second, third}
        scoped = repo.entries("c2_v1_e1", chunk_ids=[first, uuid4()])
        assert [e.chunk_id for e in scoped] == [first]
        counts = repo.status_counts("c2_v1_e1")
        assert counts[ChunkIndexStatus.upserted] == 1
        assert counts[ChunkIndexStatus.failed] == 1
        assert counts[ChunkIndexStatus.pending] == 1
        assert repo.status_counts("c2_v1_e1", chunk_ids=[third])[ChunkIndexStatus.pending] == 1

    def test_results_for_unknown_entries_are_refused(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest())
        with pytest.raises(IndexingError):
            repo.record_results(
                "c2_v1_e1", [EntryResult(chunk_id=uuid4(), status=ChunkIndexStatus.upserted)]
            )

    # -- corpus readiness (G §6.5) ------------------------------------------------------------

    def test_corpus_readiness_counts_documents_with_an_upserted_chunk(self) -> None:
        repo = self.make_repo()
        documents = self.seed_documents({"ready": 2, "not_ready": 1})
        corpus_id = uuid4()
        self.seed_corpus(corpus_id, [documents["ready"][0], documents["not_ready"][0]])
        repo.insert_manifest(manifest(corpus_manifest_id=corpus_id))
        ready_chunks = documents["ready"][1]
        repo.enqueue("c2_v1_e1", ready_chunks + documents["not_ready"][1])
        repo.record_results(
            "c2_v1_e1",
            [EntryResult(chunk_id=ready_chunks[0], status=ChunkIndexStatus.upserted, indexed_at=START)],
        )
        readiness = repo.corpus_readiness("c2_v1_e1")
        assert readiness is not None
        assert readiness.corpus_manifest_id == corpus_id
        assert readiness.verified_documents == 2
        assert readiness.retrieval_ready_documents == 1
        assert readiness.not_ready == [documents["not_ready"][0]]

    def test_an_index_without_a_corpus_has_no_readiness(self) -> None:
        repo = self.make_repo()
        repo.insert_manifest(manifest())
        assert repo.corpus_readiness("c2_v1_e1") is None
