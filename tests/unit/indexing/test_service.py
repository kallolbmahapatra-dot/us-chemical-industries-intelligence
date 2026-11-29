"""``IndexServiceImpl``: gated creation, resumable all-or-nothing builds, verification, lifecycle.

The real ``QdrantVectorStore`` talks to the synthetic ``FakeQdrantServer`` through
``httpx.MockTransport``; embeddings come from ``FakeEmbeddingModel`` through the real
``BatchingEmbedder``. No network, no real time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from cii.contracts.enums import (
    ChunkIndexStatus,
    DenseUnitReason,
    ErrorCode,
    IndexPurpose,
    IndexStatus,
    PipelineStage,
    StageStatus,
)
from cii.contracts.errors import IndexingError
from cii.contracts.filing import ProcessingVersions
from cii.contracts.ids import issuer_id_for
from cii.contracts.indexing import IndexScope
from cii.indexing.api import IndexService
from cii.indexing.repo import InMemoryIndexRepository
from cii.indexing.service import IndexServiceImpl
from cii.platform.clock import FixedClock
from cii.platform.models.embedding_batch import BatchingEmbedder
from cii.platform.vectorstore.search_port import DenseLayout
from tests.fakes.embeddings import FakeEmbeddingModel
from tests.fakes.qdrant_search import FakeQdrantServer
from tests.unit.indexing.builders import (
    MODEL_ID,
    START,
    ChunkFixture,
    FakeArtifacts,
    FakeChunks,
    FakeFilingRegistry,
    FakeLinks,
    FakePlanner,
    FakeSecUrls,
    index_spec,
    indexing_config,
    make_chunk,
    make_filing,
    make_plan,
)

COLLECTION = "cii_prod_c2_v1_e1"
ACME, BETA = "0000012345", "0000067890"


@dataclass
class Harness:
    server: FakeQdrantServer
    repo: InMemoryIndexRepository
    registry: FakeFilingRegistry
    links: FakeLinks
    chunks: FakeChunks
    planner: FakePlanner
    artifacts: FakeArtifacts
    model: FakeEmbeddingModel
    clock: FixedClock
    service: IndexServiceImpl

    def add(self, filing: Any, texts: list[str], *, units: int = 1) -> list[ChunkFixture]:
        self.registry.add(filing)
        self.artifacts.register(filing, filing.primary_document)
        fixtures = []
        start = 0
        for text in texts:
            fixture = self.chunks.add(make_chunk(filing, text, char_start=start))
            self.planner.plans[fixture.chunk.chunk_id] = make_plan(fixture, units=units)
            fixtures.append(fixture)
            start += len(text) + 2
        return fixtures

    def points(self) -> dict[str, Any]:
        return self.server.collections[COLLECTION].points


def harness(
    *,
    layout: DenseLayout = DenseLayout.multivector_maxsim,
    authorized: Any = True,
    model: FakeEmbeddingModel | None = None,
    dimension: int = 384,
) -> Harness:
    server = FakeQdrantServer()
    registry = FakeFilingRegistry()
    chunks = FakeChunks()
    model = model or FakeEmbeddingModel()
    clock = FixedClock(START)
    repo = InMemoryIndexRepository()
    planner = FakePlanner(chunks)
    artifacts = FakeArtifacts(chunks)
    links = FakeLinks(registry)
    service = IndexServiceImpl(
        repo=repo,
        store=server.store(authorized=authorized),
        embedder=BatchingEmbedder(model, dimension=dimension, sleep=lambda _s: None),
        planner=planner,
        chunks=chunks,
        texts=chunks,
        filings=registry,
        links=links,
        artifacts=artifacts,
        urls=FakeSecUrls(),
        clock=clock,
        config=indexing_config(layout),
    )
    return Harness(server, repo, registry, links, chunks, planner, artifacts, model, clock, service)


def created(layout: DenseLayout = DenseLayout.multivector_maxsim, **kwargs: Any) -> Harness:
    h = harness(layout=layout, **kwargs)
    h.service.create_index(index_spec())
    return h


def entry_status(h: Harness, fixture: ChunkFixture) -> tuple[ChunkIndexStatus, str | None]:
    (entry,) = h.repo.entries("c2_v1_e1", chunk_ids=[fixture.chunk.chunk_id])
    return entry.status, entry.error_code


def test_the_implementation_satisfies_the_public_protocol() -> None:
    assert isinstance(harness().service, IndexService)


# --- create_index ------------------------------------------------------------------------


def test_create_index_is_refused_without_authorization_before_any_request() -> None:
    h = harness(authorized=False)
    with pytest.raises(IndexingError) as excinfo:
        h.service.create_index(index_spec())
    assert excinfo.value.code is ErrorCode.INDEX_NOT_READY
    assert excinfo.value.details["failure"] == "writes_not_authorized"
    assert h.server.requests == []
    assert h.repo.get_manifest("c2_v1_e1") is None


def test_create_index_builds_collection_indexes_and_manifest() -> None:
    h = harness()
    record = h.service.create_index(index_spec())
    assert record.qdrant_collection == COLLECTION
    assert record.status is IndexStatus.building and record.is_serving_active is False
    assert record.qdrant_server_version == "1.20.2"
    assert record.created_at == START
    assert len(h.server.bodies("index")) == 11
    dense = h.service.dense_config("c2_v1_e1")
    assert dense.layout is DenseLayout.multivector_maxsim
    assert dense.layout_status == "selected"  # D06 benchmark decision (ADR-0019 §2)
    assert dense.model_id == MODEL_ID and dense.dimension == 384
    assert dense.planner_version and dense.serializer_version and dense.tokenizer_id
    assert "proposed" in dense.collection_contract
    assert h.service.get_index("c2_v1_e1") == record


def test_create_index_is_idempotent_and_refuses_a_different_spec() -> None:
    h = created()
    again = h.service.create_index(index_spec())
    assert again.index_id == "c2_v1_e1"
    assert len(h.server.bodies("create")) == 1
    with pytest.raises(IndexingError) as excinfo:
        h.service.create_index(index_spec(embedding_canary_hash="b" * 64))
    assert excinfo.value.details["failure"] == "index_exists_with_other_spec"


def test_create_index_refuses_an_old_server() -> None:
    h = harness()
    h.server.version = "1.19.4"
    with pytest.raises(IndexingError) as excinfo:
        h.service.create_index(index_spec())
    assert excinfo.value.details["failure"] == "server_version_unsupported"
    assert h.server.collections == {}


def test_create_index_refuses_a_collection_that_does_not_read_back_as_v2() -> None:
    h = harness()
    with pytest.raises(IndexingError) as excinfo:
        h.service.create_index(index_spec(embedding_dim=768))
    assert excinfo.value.details["failure"] == "schema_mismatch"
    assert h.repo.get_manifest("c2_v1_e1") is None


def test_unknown_indexes_and_missing_serving_index_raise_index_not_ready() -> None:
    h = harness()
    for call in (lambda: h.service.get_index("nope"), h.service.serving_index):
        with pytest.raises(IndexingError) as excinfo:
            call()
        assert excinfo.value.code is ErrorCode.INDEX_NOT_READY


# --- enqueue and build -------------------------------------------------------------------


def test_enqueue_writes_pending_entries_without_contacting_providers() -> None:
    h = created()
    filing = make_filing()
    h.add(filing, ["First chunk.", "Second chunk."])
    before = len(h.server.requests)
    assert h.service.enqueue_work_items("c2_v1_e1", [filing.filing_id]) == 2
    assert h.service.enqueue_work_items("c2_v1_e1", [filing.filing_id]) == 0
    assert h.model.requests == []
    assert len(h.server.requests) == before
    assert {e.status for e in h.repo.entries("c2_v1_e1")} == {ChunkIndexStatus.pending}


def test_multivector_build_upserts_one_point_per_chunk_with_one_row_per_unit() -> None:
    h = created()
    filing = make_filing()
    one = h.add(filing, ["Revenue increased."], units=1)[0]
    three = h.chunks.add(make_chunk(filing, "Margins expanded. Costs fell. Volumes rose.", char_start=100))
    h.planner.plans[three.chunk.chunk_id] = make_plan(three, units=3)
    summary = h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert (summary.chunks_total, summary.upserted, summary.failed, summary.pending) == (2, 2, 0, 0)
    assert summary.filings == 1
    points = h.points()
    assert len(points[str(one.chunk.chunk_id)]["vector"]["dense"]) == 1
    assert len(points[str(three.chunk.chunk_id)]["vector"]["dense"]) == 3
    stored = points[str(three.chunk.chunk_id)]["payload"]
    assert stored["chunk_id"] == str(three.chunk.chunk_id)
    assert stored["text"] == three.text.text
    assert stored["lexical_text"] == three.text.embed_text
    assert h.model.embedded_texts == [u.input_text for f in (one, three)
                                      for u in h.planner.plans[f.chunk.chunk_id].units]
    assert all(r.purpose == "embedding_index" for r in h.model.requests)
    status, _ = entry_status(h, three)
    assert status is ChunkIndexStatus.upserted


def test_an_unprocessable_plan_fails_its_entry_with_the_reason_and_is_not_indexed() -> None:
    h = created()
    filing = make_filing()
    good, bad = h.add(filing, ["Good chunk.", "Over-limit chunk."])
    h.planner.plans[bad.chunk.chunk_id] = make_plan(
        bad, unprocessable=DenseUnitReason.token_budget_not_approved
    )
    summary = h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert (summary.upserted, summary.failed) == (1, 1)
    assert entry_status(h, bad) == (ChunkIndexStatus.failed, "token_budget_not_approved")
    assert str(bad.chunk.chunk_id) not in h.points()
    assert str(good.chunk.chunk_id) in h.points()


def test_single_vector_layout_reports_multi_unit_chunks_as_unindexable() -> None:
    h = created(layout=DenseLayout.single_vector)
    filing = make_filing()
    single = h.add(filing, ["One unit."], units=1)[0]
    double = h.chunks.add(make_chunk(filing, "Two units here. Really.", char_start=50))
    h.planner.plans[double.chunk.chunk_id] = make_plan(double, units=2)
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert entry_status(h, double) == (ChunkIndexStatus.failed, "layout_single_vector_multi_unit")
    stored = h.points()[str(single.chunk.chunk_id)]["vector"]["dense"]
    assert isinstance(stored[0], float) and len(stored) == 384


def test_a_plan_of_another_generation_is_never_mixed_in() -> None:
    h = created()
    filing = make_filing()
    (fixture,) = h.add(filing, ["Chunk text."])
    h.planner.plans[fixture.chunk.chunk_id] = make_plan(fixture, planner_version="dense_unit_planner_v2")
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert entry_status(h, fixture) == (ChunkIndexStatus.failed, "dense_plan_generation_mismatch")
    assert h.model.requests == []


def test_missing_plans_are_planned_on_demand() -> None:
    h = created()
    filing = make_filing()
    (fixture,) = h.add(filing, ["Chunk without a stored plan."])
    del h.planner.plans[fixture.chunk.chunk_id]
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert h.planner.planned_on_demand == [fixture.chunk.chunk_id]
    assert entry_status(h, fixture)[0] is ChunkIndexStatus.upserted


def test_a_chunk_with_one_invalid_unit_vector_is_not_partially_ready() -> None:
    filing = make_filing()
    probe = make_chunk(filing, "Two units chunk. Second half.", char_start=40)
    plan = make_plan(probe, units=2)
    model = FakeEmbeddingModel(vectors={plan.units[1].input_text: [float("nan")] * 384})
    h = created(model=model)
    good = h.add(filing, ["Healthy chunk."])[0]
    h.chunks.add(probe)
    h.planner.plans[probe.chunk.chunk_id] = plan
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert entry_status(h, probe) == (ChunkIndexStatus.failed, "invalid_vector")
    assert str(probe.chunk.chunk_id) not in h.points()
    assert entry_status(h, good)[0] is ChunkIndexStatus.upserted


def test_build_is_resumable_and_only_retries_pending_and_failed_entries() -> None:
    failure = IndexingError(ErrorCode.EMBED_FAILED, retryable=False, user_message="Rejected.")
    h = created(model=FakeEmbeddingModel(errors=[failure]))
    filing = make_filing()
    fixtures = h.add(filing, [f"Chunk number {i}." for i in range(6)])  # batches of 4
    first = h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert (first.upserted, first.failed) == (2, 4)
    assert entry_status(h, fixtures[0]) == (ChunkIndexStatus.failed, "EMBED_FAILED")
    embedded_before = len(h.model.embedded_texts)
    second = h.service.build("c2_v1_e1", IndexScope())
    assert (second.upserted, second.failed, second.pending) == (6, 0, 0)
    assert len(h.model.embedded_texts) - embedded_before == 4  # upserted chunks not re-embedded
    (entry,) = h.repo.entries("c2_v1_e1", chunk_ids=[fixtures[0].chunk.chunk_id])
    assert entry.attempts == 2


def test_a_different_embedding_model_stops_the_build_before_any_upsert() -> None:
    h = created(model=FakeEmbeddingModel(model_id="other/model"))
    filing = make_filing()
    (fixture,) = h.add(filing, ["Chunk text."])
    with pytest.raises(IndexingError) as excinfo:
        h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert excinfo.value.details["failure"] == "embedding_model_mismatch"
    assert h.server.bodies("upsert") == []
    assert entry_status(h, fixture) == (ChunkIndexStatus.failed, "embedding_model_mismatch")


def test_a_dimension_change_stops_the_build() -> None:
    h = created(model=FakeEmbeddingModel(dimension=256))
    filing = make_filing()
    h.add(filing, ["Chunk text.", "More text."])
    with pytest.raises(IndexingError) as excinfo:
        h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert excinfo.value.code is ErrorCode.EMBED_DIM_MISMATCH
    assert h.server.bodies("upsert") == []


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("unverified", "archive_cik_unverified"),
        ("tampered", "text_hash_mismatch"),
        ("no_document_name", "document_url_unavailable"),
        ("no_links", "issuer_links_missing"),
    ],
)
def test_payload_problems_fail_the_entry_with_a_reason(case: str, reason: str) -> None:
    h = created()
    filing = make_filing()
    (fixture,) = h.add(filing, ["Chunk text."])
    if case == "unverified":
        h.registry.add(make_filing(verified=False))
    elif case == "tampered":
        h.chunks.broken_text.add(fixture.chunk.chunk_id)
    elif case == "no_document_name":
        h.artifacts.names.clear()
    elif case == "no_links":
        h.links.overrides[filing.filing_id] = []
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert entry_status(h, fixture) == (ChunkIndexStatus.failed, reason)
    assert h.model.requests == []


def test_build_is_refused_without_authorization_before_embedding() -> None:
    h = created(authorized=True)
    filing = make_filing()
    h.add(filing, ["Chunk text."])
    h.service._store = h.server.store(authorized=False)  # the owner revoked the gate
    with pytest.raises(IndexingError) as excinfo:
        h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert excinfo.value.details["failure"] == "writes_not_authorized"
    assert h.model.requests == []


def test_a_store_failure_marks_the_batch_failed_and_stops_the_build() -> None:
    h = created()
    filing = make_filing()
    (fixture,) = h.add(filing, ["Chunk text."])
    h.server.status_for["upsert"] = 503
    with pytest.raises(IndexingError) as excinfo:
        h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert excinfo.value.code is ErrorCode.QDRANT_UNAVAILABLE
    assert entry_status(h, fixture) == (ChunkIndexStatus.failed, "QDRANT_UNAVAILABLE")
    del h.server.status_for["upsert"]
    assert h.service.build("c2_v1_e1", IndexScope()).upserted == 1


# --- verify, activate, retire ------------------------------------------------------------


def built() -> tuple[Harness, list[ChunkFixture]]:
    h = created()
    filing = make_filing()
    fixtures = h.add(filing, ["Revenue increased.", "Costs decreased."])
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    return h, fixtures


def test_verify_marks_a_consistent_index_ready() -> None:
    h, _ = built()
    verification = h.service.verify("c2_v1_e1")
    assert verification.ok
    assert (verification.point_count, verification.expected_point_count) == (2, 2)
    assert verification.sampled_points == 2
    assert verification.readiness is None
    record = h.service.get_index("c2_v1_e1")
    assert record.status is IndexStatus.ready and record.point_count == 2
    assert record.ready_at == START


def test_verify_detects_tampered_payloads_and_text() -> None:
    h, fixtures = built()
    stored = h.points()[str(fixtures[0].chunk.chunk_id)]["payload"]
    stored["text"] = "Tampered text."
    verification = h.service.verify("c2_v1_e1")
    assert not verification.ok
    assert verification.text_hash_mismatches == 1
    assert verification.payload_mismatches == 1
    assert h.service.get_index("c2_v1_e1").status is IndexStatus.building


def test_verify_detects_a_point_count_mismatch() -> None:
    h, fixtures = built()
    del h.points()[str(fixtures[1].chunk.chunk_id)]
    verification = h.service.verify("c2_v1_e1")
    assert not verification.ok and verification.point_count == 1


def test_verify_measures_corpus_readiness() -> None:
    from uuid import uuid4

    h = harness()
    corpus = uuid4()
    h.service.create_index(index_spec(corpus_manifest_id=corpus))
    filing = make_filing()
    fixtures = h.add(filing, ["Ready document chunk."])
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    missing_artifact = uuid4()
    h.repo.seed_corpus(
        corpus, {fixtures[0].chunk.source_artifact_id: {fixtures[0].chunk.chunk_id},
                 missing_artifact: {uuid4()}}
    )
    readiness = h.service.verify("c2_v1_e1").readiness
    assert readiness is not None
    assert (readiness.verified_documents, readiness.retrieval_ready_documents) == (2, 1)
    assert readiness.not_ready == [missing_artifact]
    assert h.service.get_index("c2_v1_e1").corpus_documents_ready == 1


def test_activation_needs_a_verified_ready_serving_index() -> None:
    h, _ = built()
    with pytest.raises(IndexingError):
        h.service.activate("c2_v1_e1")
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    assert h.service.serving_index().index_id == "c2_v1_e1"


def test_activation_marks_the_fully_upserted_filings_of_the_serving_index_indexed() -> None:
    # D.7.1: index_status follows the serving index only; without it no issuer is research-ready
    h, fixtures = built()
    filing_id = fixtures[0].chunk.filing_id
    h.service.verify("c2_v1_e1")
    assert h.registry.stage_calls == []  # building a not-yet-serving index changes no filing
    h.service.activate("c2_v1_e1")
    assert h.registry.stage_calls == [
        (
            filing_id,
            PipelineStage.index,
            StageStatus.succeeded,
            ProcessingVersions(serving_index="c2_v1_e1"),
        )
    ]
    assert h.registry.filings[filing_id].stage_status.index is StageStatus.succeeded


def test_builds_of_the_serving_index_record_indexed_and_failed_filings() -> None:
    h, _ = built()
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    h.registry.stage_calls.clear()
    good = make_filing(accession="0000012345-25-000002")
    h.add(good, ["A later annual report chunk."])
    partial = make_filing(accession="0000067890-25-000003", ciks=(BETA,))
    ok_chunk, bad_chunk = h.add(partial, ["Good chunk.", "Over-limit chunk."])
    h.planner.plans[bad_chunk.chunk.chunk_id] = make_plan(
        bad_chunk, unprocessable=DenseUnitReason.token_budget_not_approved
    )
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[good.filing_id, partial.filing_id]))
    recorded = {filing_id: status for filing_id, _stage, status, _v in h.registry.stage_calls}
    assert recorded == {
        good.filing_id: StageStatus.succeeded,
        partial.filing_id: StageStatus.failed,
    }
    assert str(ok_chunk.chunk.chunk_id) in h.points()  # the other chunk is still searchable


def test_an_experiment_index_cannot_serve() -> None:
    h = harness()
    h.service.create_index(index_spec(purpose=IndexPurpose.experiment))
    h.service.verify("c2_v1_e1")  # empty but consistent
    with pytest.raises(IndexingError):
        h.service.activate("c2_v1_e1")


def test_retire_refuses_the_active_index_and_drops_only_when_authorized() -> None:
    h, _ = built()
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    with pytest.raises(IndexingError) as excinfo:
        h.service.retire("c2_v1_e1", drop_collection=True)
    assert excinfo.value.details["failure"] == "serving_index_active"
    h.repo.set_status("c2_v1_e1", IndexStatus.failed)  # clears the serving flag
    h.service._store = h.server.store(authorized=False)
    with pytest.raises(IndexingError):
        h.service.retire("c2_v1_e1", drop_collection=True)
    assert COLLECTION in h.server.collections
    h.service._store = h.server.store(authorized=True)
    h.service.retire("c2_v1_e1", drop_collection=True)
    assert COLLECTION not in h.server.collections
    assert h.service.get_index("c2_v1_e1").status is IndexStatus.retired


def test_retire_without_dropping_keeps_the_collection() -> None:
    h, _ = built()
    h.service.retire("c2_v1_e1", drop_collection=False)
    assert COLLECTION in h.server.collections
    assert h.service.get_index("c2_v1_e1").retired_at == START


def test_refresh_payload_issuers_sets_new_co_registrant_links() -> None:
    h, fixtures = built()
    filing = make_filing()
    joint = make_filing(ciks=(ACME, BETA), archive_cik=ACME)
    h.registry.add(joint)  # same accession: the filing gained a linked co-registrant
    assert h.service.refresh_payload_issuers([filing.filing_id]) == 2
    stored = h.points()[str(fixtures[0].chunk.chunk_id)]["payload"]
    assert stored["issuer_ids"] == [str(issuer_id_for(ACME)), str(issuer_id_for(BETA))]
    assert stored["ciks"] == [ACME, BETA]


def test_refresh_payload_issuers_is_gated_and_reports_unresolved_filings() -> None:
    h, _ = built()
    filing = make_filing()
    h.links.overrides[filing.filing_id] = []
    with pytest.raises(IndexingError) as excinfo:
        h.service.refresh_payload_issuers([filing.filing_id])
    assert excinfo.value.details["failure"] == "issuer_links_unresolved"
    h.service._store = h.server.store(authorized=False)
    before = len(h.server.requests)
    with pytest.raises(IndexingError) as excinfo:
        h.service.refresh_payload_issuers([filing.filing_id])
    assert excinfo.value.details["failure"] == "writes_not_authorized"
    assert len(h.server.requests) == before


@pytest.mark.parametrize(
    "reason",
    [DenseUnitReason.over_limit_no_safe_split, DenseUnitReason.over_limit_table_row],
)
def test_a_chunk_the_planner_can_never_embed_does_not_fail_its_filing(
    reason: DenseUnitReason,
) -> None:
    # Observed on Dow Inc.'s 10-K: 252 of 253 chunks planned, one over-limit sentence. The filing
    # stays searchable through its other chunks and counts as indexed for research readiness.
    h, _ = built()
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    h.registry.stage_calls.clear()
    filing = make_filing(accession="0000067890-25-000004", ciks=(BETA,))
    ok_chunk, long_chunk = h.add(filing, ["Good chunk.", "One very long sentence."])
    h.planner.plans[long_chunk.chunk.chunk_id] = make_plan(long_chunk, unprocessable=reason)
    built_summary = h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    assert built_summary.failed == 1
    recorded = {filing_id: status for filing_id, _stage, status, _v in h.registry.stage_calls}
    assert recorded == {filing.filing_id: StageStatus.succeeded}
    assert str(ok_chunk.chunk.chunk_id) in h.points()


def test_a_filing_whose_every_chunk_is_unembeddable_is_failed() -> None:
    h, _ = built()
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    h.registry.stage_calls.clear()
    filing = make_filing(accession="0000067890-25-000005", ciks=(BETA,))
    (only,) = h.add(filing, ["One very long sentence."])
    h.planner.plans[only.chunk.chunk_id] = make_plan(
        only, unprocessable=DenseUnitReason.over_limit_no_safe_split
    )
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    recorded = {filing_id: status for filing_id, _stage, status, _v in h.registry.stage_calls}
    assert recorded == {filing.filing_id: StageStatus.failed}


def test_filing_completeness_reports_partial_with_counts_from_the_serving_index() -> None:
    h, _ = built()
    h.service.verify("c2_v1_e1")
    h.service.activate("c2_v1_e1")
    filing = make_filing(accession="0000067890-25-000006", ciks=(BETA,))
    _ok_chunk, long_chunk = h.add(filing, ["Good chunk.", "One very long sentence."])
    h.planner.plans[long_chunk.chunk.chunk_id] = make_plan(
        long_chunk, unprocessable=DenseUnitReason.over_limit_no_safe_split
    )
    h.service.build("c2_v1_e1", IndexScope(filing_ids=[filing.filing_id]))
    result = h.service.filing_completeness([filing.filing_id])[filing.filing_id]
    assert (result.total_chunks, result.upserted, result.unembeddable) == (2, 1, 1)
    assert result.state == "partial"  # stage status says done; the filing is NOT fully indexed
    assert result.reasons == ("over_limit_no_safe_split",)
    assert len(h.points()) >= result.upserted  # the counts come from the same entries verify uses


def test_filing_completeness_is_empty_without_a_serving_index() -> None:
    h, fixtures = built()
    assert h.service.filing_completeness([fixtures[0].chunk.filing_id]) == {}
