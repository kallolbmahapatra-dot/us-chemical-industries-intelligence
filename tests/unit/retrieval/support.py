"""Shared harness of the retrieval tests (synthetic data, no network, no real time)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from cii.contracts.enums import ErrorCode, IndexPurpose, IndexStatus, LexicalMode, VectorDistance
from cii.contracts.errors import IndexingError
from cii.contracts.indexing import IndexManifestRecord
from cii.contracts.issuer import IssuerRef
from cii.contracts.payload import (
    PAYLOAD_INDEXES_V1,
    CollectionSpec,
    PayloadV1,
    PointRecord,
    date_from_yyyymmdd,
)
from cii.contracts.retrieval import RetrievalFilters, RetrievalRequest
from cii.indexing.models import DenseConfig
from cii.platform.models.embedding_batch import BatchingEmbedder
from cii.platform.vectorstore.search_port import (
    DenseLayout,
    MultiVectorPointRecord,
    QueryOutcome,
)
from cii.retrieval.hybrid import HybridRetrieverImpl, RetrievalConfig
from cii.retrieval.ports import ChunkUrlIndex
from tests.fakes.embeddings import FakeEmbeddingModel
from tests.fakes.qdrant_search import FakeQdrantServer, make_payload
from tests.unit.indexing.builders import (
    CANARY,
    MODEL_ID,
    PLANNER_VERSION,
    SERIALIZER_VERSION,
    START,
    TOKENIZER_ID,
    FakeFilingRegistry,
    make_filing,
)

INDEX_ID = "c2_v1_e1"
COLLECTION = f"cii_prod_{INDEX_ID}"
ACME, BETA, GAMMA = "0000012345", "0000067890", "0000099999"
QUERY = "revenue growth"


def unit(*weights: float, dimension: int = 384) -> list[float]:
    """A normalized vector from leading weights (e.g. unit(1) = e0, unit(1, 1) = (e0+e1)/sqrt2)."""
    vector = [0.0] * dimension
    for index, weight in enumerate(weights):
        vector[index] = weight
    norm = math.sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


def record(status: IndexStatus = IndexStatus.ready, **overrides: Any) -> IndexManifestRecord:
    values: dict[str, Any] = {
        "index_id": INDEX_ID,
        "qdrant_collection": COLLECTION,
        "purpose": IndexPurpose.serving,
        "chunker_id": "c2_section_recursive_v1",
        "corpus_manifest_id": None,
        "embedding_model_id": MODEL_ID,
        "embedding_dim": 384,
        "embedding_canary_hash": CANARY,
        "distance": VectorDistance.cosine,
        "lexical_mode": LexicalMode.qdrant_fulltext_bm25,
        "lexical_config": {"k": 1.2, "b": 0.75},
        "payload_schema_version": "payload.v1",
        "qdrant_server_version": "1.20.2",
        "status": status,
        "is_serving_active": status is IndexStatus.ready,
        "point_count": None,
        "corpus_documents_total": None,
        "corpus_documents_ready": None,
        "coverage_measured_at": None,
        "created_at": START,
        "ready_at": START if status is IndexStatus.ready else None,
        "retired_at": None,
    }
    values.update(overrides)
    return IndexManifestRecord(**values)


@dataclass
class FakeIndexService:
    manifest: IndexManifestRecord | None
    layout: DenseLayout = DenseLayout.multivector_maxsim

    def _require(self) -> IndexManifestRecord:
        if self.manifest is None:
            raise IndexingError(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                user_message="No serving index is active.",
                details={"failure": "no_serving_index"},
            )
        return self.manifest

    def serving_index(self) -> IndexManifestRecord:
        return self._require()

    def get_index(self, index_id: str) -> IndexManifestRecord:
        return self._require()

    def dense_config(self, index_id: str) -> DenseConfig:
        return DenseConfig(
            provider="iit",
            model_id=MODEL_ID,
            dimension=384,
            preprocessing_version="bge_raw_v1",
            serializer_version=SERIALIZER_VERSION,
            planner_version=PLANNER_VERSION,
            tokenizer_id=TOKENIZER_ID,
            layout=self.layout,
            generation=1,
        )


@dataclass
class FakeDirectory:
    known: dict[UUID, IssuerRef] = field(default_factory=dict)

    def refs(self, issuer_ids: list[UUID]) -> dict[UUID, IssuerRef]:
        return {issuer: self.known[issuer] for issuer in issuer_ids if issuer in self.known}


@dataclass
class ScriptedStore:
    """A misbehaving store double: returns the scripted outcomes regardless of filters."""

    dense: QueryOutcome = field(default_factory=QueryOutcome.empty)
    lexical: QueryOutcome = field(default_factory=QueryOutcome.empty)

    def query_dense(self, *_a: Any, **_k: Any) -> QueryOutcome:
        return self.dense

    def query_dense_multivector(self, *_a: Any, **_k: Any) -> QueryOutcome:
        return self.dense

    def query_lexical(self, *_a: Any, **_k: Any) -> QueryOutcome:
        return self.lexical

    def count(self, *_a: Any, **_k: Any) -> int:
        return 0


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        self.now += 0.005
        return self.now


@dataclass
class World:
    server: FakeQdrantServer
    registry: FakeFilingRegistry
    model: FakeEmbeddingModel
    indexes: FakeIndexService
    url_index: ChunkUrlIndex
    retriever: HybridRetrieverImpl
    layout: DenseLayout

    def add(
        self,
        payload: PayloadV1,
        vector: list[float] | list[list[float]],
        *,
        register: bool = True,
        filing_overrides: dict[str, Any] | None = None,
    ) -> PayloadV1:
        store = self.server.store(authorized=True)
        if self.layout is DenseLayout.multivector_maxsim:
            rows = vector if vector and isinstance(vector[0], list) else [vector]
            point: Any = MultiVectorPointRecord(point_id=payload.chunk_id, rows=rows, payload=payload)
        else:
            point = PointRecord(point_id=payload.chunk_id, vector=vector, payload=payload)
        store.upsert(COLLECTION, [point])
        if register:
            self.register(payload, **(filing_overrides or {}))
        return payload

    def register(self, payload: PayloadV1, **overrides: Any) -> None:
        values: dict[str, Any] = {
            "accession": payload.accession_number,
            "ciks": tuple(payload.ciks),
            "form": payload.form,
            "filing_date": date_from_yyyymmdd(payload.filing_date_int),
            "report_date": (
                date_from_yyyymmdd(payload.report_period_end_int)
                if payload.report_period_end_int
                else None
            ),
            "archive_cik": payload.archive_cik,
        }
        values.update(overrides)
        self.registry.add(make_filing(**values))


def world(
    *,
    layout: DenseLayout = DenseLayout.multivector_maxsim,
    config: RetrievalConfig | None = None,
    model: FakeEmbeddingModel | None = None,
    manifest: IndexManifestRecord | None = None,
    directory: FakeDirectory | None = None,
    query_vector: list[float] | None = None,
) -> World:
    server = FakeQdrantServer()
    store = server.store(authorized=True)
    store.ensure_collection(CollectionSpec(collection=COLLECTION, dense_size=384), layout=layout)
    store.create_payload_indexes(COLLECTION, PAYLOAD_INDEXES_V1)
    model = model or FakeEmbeddingModel(vectors={QUERY: query_vector or unit(1)})
    registry = FakeFilingRegistry()
    indexes = FakeIndexService(manifest if manifest is not None else record(), layout)
    url_index = ChunkUrlIndex()
    retriever = HybridRetrieverImpl(
        index_service=indexes,
        store=server.store(authorized=False),  # retrieval never needs write authorization
        embedder=BatchingEmbedder(model, dimension=384, sleep=lambda _s: None),
        filings=registry,
        directory=directory,
        url_index=url_index,
        config=config or RetrievalConfig(),
        monotonic=Clock(),
    )
    return World(server, registry, model, indexes, url_index, retriever, layout)


def request(*, issuers: list[str] | None = None, query: str = QUERY, **overrides: Any) -> RetrievalRequest:
    from cii.contracts.ids import issuer_id_for

    filter_values = overrides.pop("filters", {})
    filters = RetrievalFilters(
        issuer_ids=[issuer_id_for(cik) for cik in (issuers or [ACME])], **filter_values
    )
    return RetrievalRequest(query_text=query, filters=filters, **overrides)


def payload(text: str, *, char_start: int = 0, **overrides: Any) -> PayloadV1:
    return make_payload(text=text, char_start=char_start, **overrides)


def day(value: int) -> date:
    return date_from_yyyymmdd(value)
