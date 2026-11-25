"""``QdrantVectorStore``: filter construction, point validation, the write gate and error mapping.

Every request goes to the synthetic ``FakeQdrantServer`` through ``httpx.MockTransport``; no
network is used. Request shapes follow decision log BE-D-08 (offline evidence, not live).
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import uuid4

import httpx
import pytest

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ChunkContentType, DocStatus, ErrorCode, FormFamily
from cii.contracts.errors import IndexingError
from cii.contracts.ids import issuer_id_for
from cii.contracts.payload import (
    PAYLOAD_INDEXES_V1,
    CollectionSpec,
    LexicalQuery,
    PointRecord,
)
from cii.contracts.retrieval import RetrievalFilters
from cii.platform.vectorstore.qdrant_schema_v2 import validate_collection_schema_v2
from cii.platform.vectorstore.qdrant_search import (
    TEXT_INDEX_SCHEMA,
    QdrantStoreConfig,
    QdrantVectorStore,
    WriteNotAuthorized,
    build_qdrant_filter,
    validate_scored_points,
)
from cii.platform.vectorstore.search_port import (
    Bm25Params,
    DenseLayout,
    MultiVectorPointRecord,
    VectorIndexStore,
)
from tests.fakes.qdrant_search import BASE_URL, FakeQdrantServer, make_payload
from tests.helpers import BASE_ENV, QDRANT_TEST_KEY

COLLECTION = "cii_prod_c2_v1_e1"
ISSUER = issuer_id_for("0000012345")
OTHER = issuer_id_for("0000067890")


def filters(**overrides: Any) -> RetrievalFilters:
    values: dict[str, Any] = {"issuer_ids": [ISSUER]}
    values.update(overrides)
    return RetrievalFilters(**values)


def unit(index: int, dimension: int = 384) -> list[float]:
    vector = [0.0] * dimension
    vector[index] = 1.0
    return vector


def ready_server(*, multivector: bool = False) -> tuple[FakeQdrantServer, QdrantVectorStore]:
    server = FakeQdrantServer()
    store = server.store(authorized={COLLECTION})
    layout = DenseLayout.multivector_maxsim if multivector else DenseLayout.single_vector
    store.ensure_collection(CollectionSpec(collection=COLLECTION, dense_size=384), layout=layout)
    store.create_payload_indexes(COLLECTION, PAYLOAD_INDEXES_V1)
    return server, store


# --- configuration -----------------------------------------------------------------------


def test_config_hides_the_key_and_requires_https() -> None:
    config = QdrantStoreConfig(url=BASE_URL, api_key=QDRANT_TEST_KEY)
    assert QDRANT_TEST_KEY not in repr(config)
    store = QdrantVectorStore(config, writes_authorized_for=lambda _c: False)
    assert QDRANT_TEST_KEY not in repr(store)
    store.close()
    with pytest.raises(ConfigurationError):
        QdrantStoreConfig(url="http://qdrant.example.test", api_key=QDRANT_TEST_KEY)
    with pytest.raises(ConfigurationError):
        QdrantStoreConfig(url=BASE_URL, api_key="key with space")


def test_config_from_settings_needs_url_and_key() -> None:
    with pytest.raises(ConfigurationError, match="CII_QDRANT_URL"):
        QdrantStoreConfig.from_settings(Settings.from_env(BASE_ENV))
    settings = Settings.from_env(
        {**BASE_ENV, "CII_QDRANT_URL": BASE_URL, "CII_QDRANT_API_KEY": QDRANT_TEST_KEY}
    )
    assert QdrantStoreConfig.from_settings(settings).url == BASE_URL


def test_the_store_satisfies_the_index_store_port() -> None:
    assert isinstance(FakeQdrantServer().store(), VectorIndexStore)


# --- filter construction -----------------------------------------------------------------


def test_filter_always_has_issuer_scope_and_active_status() -> None:
    built = build_qdrant_filter(filters(issuer_ids=[ISSUER, OTHER]))
    assert built == {
        "must": [
            {"key": "issuer_ids", "match": {"any": [str(ISSUER), str(OTHER)]}},
            {"key": "doc_status", "match": {"value": "active"}},
        ]
    }


def test_an_empty_issuer_scope_is_refused() -> None:
    bypassed = RetrievalFilters.model_construct(issuer_ids=[], include_amendments=True)
    with pytest.raises(IndexingError) as excinfo:
        build_qdrant_filter(bypassed)
    assert excinfo.value.details["failure"] == "unscoped_query_refused"


def test_unscoped_query_sends_no_request() -> None:
    server, store = ready_server()
    before = len(server.requests)
    bypassed = RetrievalFilters.model_construct(issuer_ids=[], include_amendments=True)
    with pytest.raises(IndexingError):
        store.query_dense(COLLECTION, unit(0), bypassed, 5)
    assert len(server.requests) == before


def test_every_filter_maps_to_a_must_condition() -> None:
    built = build_qdrant_filter(
        filters(
            form_families=[FormFamily.form_10k, FormFamily.form_10q],
            include_amendments=False,
            filing_date_from=date(2024, 1, 1),
            filing_date_to=date(2025, 3, 31),
            report_period_from=date(2023, 12, 31),
            fiscal_years=[2023, 2024],
            section_codes=["10K.ITEM_1A"],
            content_types=[ChunkContentType.table],
            accessions=["0000012345-25-000001"],
        )
    )
    must = built["must"]
    assert {"key": "form_family", "match": {"any": ["10-K", "10-Q"]}} in must
    assert {"key": "is_amendment", "match": {"value": False}} in must
    assert {"key": "filing_date_int", "range": {"gte": 20240101, "lte": 20250331}} in must
    assert {"key": "report_period_end_int", "range": {"gte": 20231231}} in must
    assert {"key": "fiscal_year", "match": {"any": [2023, 2024]}} in must
    assert {"key": "section_code", "match": {"any": ["10K.ITEM_1A"]}} in must
    assert {"key": "content_type", "match": {"any": ["table"]}} in must
    assert {"key": "accession_number", "match": {"any": ["0000012345-25-000001"]}} in must
    assert set(built) == {"must"}  # never should/is_empty: omitted keys can never match


def test_amendments_are_not_filtered_when_included() -> None:
    keys = [c["key"] for c in build_qdrant_filter(filters())["must"]]
    assert "is_amendment" not in keys


def test_points_without_period_keys_never_match_period_filters() -> None:
    server, store = ready_server()
    dated = make_payload(text="Dated chunk text.", char_start=0)
    undated = make_payload(
        text="Undated chunk text.", char_start=100, report_period_end_int=None, fiscal_year=None
    )
    store.upsert(COLLECTION, [
        PointRecord(point_id=dated.chunk_id, vector=unit(0), payload=dated),
        PointRecord(point_id=undated.chunk_id, vector=unit(0), payload=undated),
    ])
    stored = server.collections[COLLECTION].points[str(undated.chunk_id)]["payload"]
    assert "report_period_end_int" not in stored and "fiscal_year" not in stored
    by_period = store.query_dense(
        COLLECTION, unit(0), filters(report_period_from=date(2000, 1, 1)), 10
    )
    by_year = store.query_dense(COLLECTION, unit(0), filters(fiscal_years=[2024]), 10)
    unfiltered = store.query_dense(COLLECTION, unit(0), filters(), 10)
    assert [p.point_id for p in by_period.points] == [dated.chunk_id]
    assert [p.point_id for p in by_year.points] == [dated.chunk_id]
    assert len(unfiltered.points) == 2


def test_an_empty_list_filter_matches_nothing_without_a_request() -> None:
    server, store = ready_server()
    before = len(server.requests)
    outcome = store.query_dense(COLLECTION, unit(0), filters(section_codes=[]), 5)
    assert outcome.points == () and len(server.requests) == before


# --- query shapes and validation ---------------------------------------------------------


def test_dense_and_lexical_request_shapes_follow_be_d_08() -> None:
    server, store = ready_server()
    store.query_dense(COLLECTION, unit(1), filters(), 7)
    store.query_lexical(COLLECTION, LexicalQuery(text="revenue"), filters(), 9, bm25=Bm25Params())
    dense, lexical = server.bodies("query")
    assert dense["using"] == "dense" and dense["limit"] == 7 and dense["with_payload"] is True
    assert dense["query"] == unit(1)
    assert lexical["query"] == {
        "text": {"query": "revenue", "scoring": {"bm25": {"k": 1.2, "b": 0.75}}}
    }
    assert lexical["using"] == "lexical_text"
    assert dense["filter"] == lexical["filter"] == build_qdrant_filter(filters())


def test_multivector_layout_creation_and_one_row_query() -> None:
    server, store = ready_server(multivector=True)
    create = server.bodies("create")[0]
    assert create == {
        "vectors": {
            "dense": {
                "size": 384,
                "distance": "Cosine",
                "on_disk": False,
                "multivector_config": {"comparator": "max_sim"},
            }
        }
    }
    payload = make_payload()
    store.upsert(COLLECTION, [
        MultiVectorPointRecord(point_id=payload.chunk_id, rows=[unit(0), unit(5)], payload=payload)
    ])
    outcome = store.query_dense_multivector(COLLECTION, [unit(5)], filters(), 3)
    assert server.bodies("query")[-1]["query"] == [unit(5)]
    assert [p.point_id for p in outcome.points] == [payload.chunk_id]
    assert outcome.points[0].score == pytest.approx(1.0)


def test_payload_indexes_and_read_back_satisfy_the_proposed_v2_contract() -> None:
    server, store = ready_server(multivector=True)
    text_index = next(b for b in server.bodies("index") if b["field_name"] == "lexical_text")
    assert text_index["field_schema"] == TEXT_INDEX_SCHEMA
    assert TEXT_INDEX_SCHEMA["phrase_matching"] is False
    report = validate_collection_schema_v2(store.collection_info(COLLECTION))
    assert report.ok, report.failures
    assert report.layout == DenseLayout.multivector_maxsim.value


def _raw_point(payload: Any, *, point_id: Any = None, score: Any = 0.5) -> dict[str, Any]:
    return {"id": point_id, "version": 1, "score": score, "payload": payload}


def test_invalid_points_are_dropped_and_counted() -> None:
    good = make_payload(text="Good chunk.")
    withdrawn = make_payload(text="Withdrawn chunk.", char_start=50, doc_status=DocStatus.withdrawn)
    raw_good = good.to_qdrant_payload()
    missing_status = make_payload(text="No status.", char_start=90).to_qdrant_payload()
    del missing_status["doc_status"]
    unknown_status = make_payload(text="Odd status.", char_start=120).to_qdrant_payload()
    unknown_status["doc_status"] = "archived"
    outcome = validate_scored_points([
        _raw_point(raw_good, point_id=str(good.chunk_id)),
        _raw_point(withdrawn.to_qdrant_payload(), point_id=str(withdrawn.chunk_id)),
        _raw_point(missing_status, point_id=missing_status["chunk_id"]),
        _raw_point(unknown_status, point_id=unknown_status["chunk_id"]),
        _raw_point(raw_good, point_id=str(uuid4())),  # point_id != chunk_id
        _raw_point(None, point_id=str(good.chunk_id)),  # no payload
        _raw_point(raw_good, point_id=17),  # integer point ids are never CII points
        _raw_point(raw_good, point_id=str(good.chunk_id), score=float("nan")),
        "not-an-object",
    ])
    assert [p.point_id for p in outcome.points] == [good.chunk_id]
    assert outcome.dropped.inactive_status == 1
    assert outcome.dropped.invalid_payload == 3
    assert outcome.dropped.id_mismatch == 1
    assert outcome.dropped.malformed_point == 3
    assert outcome.dropped.total == 8


def test_stored_points_with_broken_payloads_never_reach_the_caller() -> None:
    server, store = ready_server()
    good = make_payload(text="Revenue grew.")
    store.upsert(COLLECTION, [PointRecord(point_id=good.chunk_id, vector=unit(0), payload=good)])
    broken = good.to_qdrant_payload() | {"text_sha256": "not-a-hash"}
    other_id = str(uuid4())
    server.put_raw_point(COLLECTION, other_id, broken | {"chunk_id": other_id}, unit(0))
    outcome = store.query_dense(COLLECTION, unit(0), filters(), 10)
    assert [p.point_id for p in outcome.points] == [good.chunk_id]
    assert outcome.dropped.invalid_payload == 1


def test_count_and_retrieve_payloads_are_reads() -> None:
    server, store = ready_server()
    payload = make_payload()
    store.upsert(COLLECTION, [PointRecord(point_id=payload.chunk_id, vector=unit(0), payload=payload)])
    assert store.count(COLLECTION) == 1
    assert store.count(COLLECTION, filters(issuer_ids=[OTHER])) == 0
    found = store.retrieve_payloads(COLLECTION, [payload.chunk_id, uuid4()])
    assert list(found) == [payload.chunk_id]
    reader = server.store(authorized=False)
    assert reader.count(COLLECTION) == 1  # read-only POSTs pass the request hook


# --- the write gate ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "operation",
    [
        lambda s: s.ensure_collection(
            CollectionSpec(collection=COLLECTION, dense_size=384), layout=DenseLayout.single_vector
        ),
        lambda s: s.create_payload_indexes(COLLECTION, PAYLOAD_INDEXES_V1),
        lambda s: s.upsert(COLLECTION, []),
        lambda s: s.set_payload(COLLECTION, {"issuer_ids": []}, [uuid4()]),
        lambda s: s.delete_points(COLLECTION, [uuid4()]),
        lambda s: s.drop_collection(COLLECTION),
    ],
)
def test_writes_are_refused_before_any_request_without_authorization(operation: Any) -> None:
    server = FakeQdrantServer()
    store = server.store(authorized={"cii_prod_some_other_index"})
    with pytest.raises(IndexingError) as excinfo:
        operation(store)
    error = excinfo.value
    assert error.code is ErrorCode.INDEX_NOT_READY
    assert error.details["failure"] == "writes_not_authorized"
    assert error.retryable is False
    assert server.requests == []


def test_the_request_hook_refuses_unauthorized_writes_as_defence_in_depth() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"result": True, "status": "ok"})

    store = QdrantVectorStore(
        QdrantStoreConfig(url=BASE_URL, api_key=QDRANT_TEST_KEY),
        writes_authorized_for=lambda _c: False,
        transport=httpx.MockTransport(handler),
    )
    for method, path in [
        ("PUT", f"/collections/{COLLECTION}"),
        ("PUT", f"/collections/{COLLECTION}/points"),
        ("POST", f"/collections/{COLLECTION}/points/delete"),
        ("POST", f"/collections/{COLLECTION}/points/payload"),
        ("DELETE", f"/collections/{COLLECTION}"),
        ("POST", "/unknown"),
    ]:
        with pytest.raises(WriteNotAuthorized):
            store._http.request(method, path)
        with pytest.raises(IndexingError) as excinfo:
            store._request(method, path, collection=COLLECTION)
        assert excinfo.value.details["failure"] == "writes_not_authorized"
    assert seen == []


def test_a_failing_gate_callable_is_a_closed_gate() -> None:
    def broken(_collection: str) -> bool:
        raise RuntimeError("gate failure")

    server = FakeQdrantServer()
    store = server.store(authorized=broken)
    with pytest.raises(IndexingError):
        store.drop_collection(COLLECTION)
    assert server.requests == []


def test_writes_go_through_when_the_collection_is_authorized() -> None:
    server, store = ready_server()
    payload = make_payload()
    result = store.upsert(
        COLLECTION, [PointRecord(point_id=payload.chunk_id, vector=unit(0), payload=payload)]
    )
    assert result.upserted == 1
    upsert = server.bodies("upsert")[0]
    assert upsert["points"][0]["id"] == str(payload.chunk_id)
    assert upsert["points"][0]["payload"] == payload.to_qdrant_payload()
    assert dict(server.requests[-1].url.params) == {"wait": "true"}
    store.set_payload(COLLECTION, {"issuer_ids": [str(ISSUER)]}, [payload.chunk_id])
    store.delete_points(COLLECTION, [payload.chunk_id])
    assert store.count(COLLECTION) == 0
    store.drop_collection(COLLECTION)
    assert COLLECTION not in server.collections


def test_ensure_collection_is_idempotent_and_refuses_an_incompatible_one() -> None:
    server, store = ready_server()
    store.ensure_collection(
        CollectionSpec(collection=COLLECTION, dense_size=384), layout=DenseLayout.single_vector
    )
    assert len(server.bodies("create")) == 1
    with pytest.raises(IndexingError) as excinfo:
        store.ensure_collection(
            CollectionSpec(collection=COLLECTION, dense_size=384),
            layout=DenseLayout.multivector_maxsim,
        )
    assert excinfo.value.details["failure"] == "collection_incompatible"


def test_non_finite_vectors_are_refused_before_sending() -> None:
    server, store = ready_server()
    payload = make_payload()
    bad = PointRecord(point_id=payload.chunk_id, vector=[float("nan")] * 384, payload=payload)
    before = len(server.requests)
    with pytest.raises(IndexingError) as excinfo:
        store.upsert(COLLECTION, [bad])
    assert excinfo.value.code is ErrorCode.EMBED_FAILED
    assert len(server.requests) == before


def test_invalid_collection_names_are_refused_before_any_request() -> None:
    server = FakeQdrantServer()
    store = server.store()
    with pytest.raises(IndexingError) as excinfo:
        store.query_dense("../admin", unit(0), filters(), 3)
    assert excinfo.value.details["failure"] == "invalid_collection_name"
    assert server.requests == []


# --- error translation -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code", "failure", "retryable"),
    [
        (401, ErrorCode.QDRANT_UNAVAILABLE, "authentication", False),
        (429, ErrorCode.QDRANT_UNAVAILABLE, "rate_limited", True),
        (503, ErrorCode.QDRANT_UNAVAILABLE, "unavailable", True),
        (400, ErrorCode.QDRANT_UNAVAILABLE, "bad_request", False),
        (418, ErrorCode.QDRANT_UNAVAILABLE, "unexpected_status", False),
        (404, ErrorCode.INDEX_NOT_READY, "collection_missing", False),
    ],
)
def test_http_failures_are_sanitized(
    status: int, code: ErrorCode, failure: str, retryable: bool
) -> None:
    server, store = ready_server()
    server.status_for["query"] = status
    with pytest.raises(IndexingError) as excinfo:
        store.query_dense(COLLECTION, unit(0), filters(), 3)
    error = excinfo.value
    assert (error.code, error.details["failure"], error.retryable) == (code, failure, retryable)
    assert error.__cause__ is None and error.__context__ is None
    assert "synthetic upstream detail" not in repr(error)
    assert QDRANT_TEST_KEY not in repr(error)


def test_connection_failures_are_retryable_and_not_chained() -> None:
    server, store = ready_server()
    server.connection_error_for.add("query")
    with pytest.raises(IndexingError) as excinfo:
        store.query_lexical(COLLECTION, LexicalQuery(text="x"), filters(), 3)
    assert excinfo.value.details["failure"] == "connection"
    assert excinfo.value.retryable is True
    assert excinfo.value.__context__ is None


def test_malformed_responses_are_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, json={"title": "x"})
        return httpx.Response(200, content=json.dumps({"result": {"points": "nope"}, "status": "ok"}))

    store = QdrantVectorStore(
        QdrantStoreConfig(url=BASE_URL, api_key=QDRANT_TEST_KEY),
        writes_authorized_for=lambda _c: False,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(IndexingError) as excinfo:
        store.query_dense(COLLECTION, unit(0), filters(), 3)
    assert excinfo.value.details["failure"] == "malformed_response"
    with pytest.raises(IndexingError):
        store.server_version()


def test_server_version_is_read_from_the_root() -> None:
    server = FakeQdrantServer(version="1.20.2")
    assert server.store().server_version() == "1.20.2"


def test_oversized_responses_are_refused() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 64, headers={"content-length": "64"})

    store = QdrantVectorStore(
        QdrantStoreConfig(url=BASE_URL, api_key=QDRANT_TEST_KEY, max_response_bytes=16),
        writes_authorized_for=lambda _c: False,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(IndexingError) as excinfo:
        store.count(COLLECTION)
    assert excinfo.value.details["failure"] == "response_too_large"
