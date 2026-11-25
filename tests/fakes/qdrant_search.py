"""``FakeQdrantServer``: an in-memory Qdrant REST double for ``httpx.MockTransport``.

Synthetic, offline. It serves the request shapes ``QdrantVectorStore`` sends (decision log
BE-D-08) so that the real adapter, ``IndexServiceImpl`` and ``HybridRetrieverImpl`` can be
exercised end to end without a network:

* collections with a named dense vector, plain or multivector (``max_sim``), and a payload-index
  read-back in the Qdrant 1.20.x REST form (``data_type`` + typed ``params``);
* ``must`` filters with ``match.value``, ``match.any`` and ``range`` where, as in Qdrant, a point
  whose key is missing (or null) never matches a condition;
* dense queries (cosine; for multivectors the MaxSim sum over query rows of the best row);
* lexical queries with a small BM25 (lower-case word tokens, English stopwords, a light plural
  rule; IDF over the whole collection). It approximates Qdrant's analyzer; it is not Qdrant.

It records every request, can inject an HTTP status per operation, and can store raw points that
bypass the adapter (broken payloads for the drop tests). It never touches a socket.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx

from cii.contracts.documents import Locator
from cii.contracts.enums import ChunkContentType, DocStatus, FormFamily
from cii.contracts.filing import archive_directory_url
from cii.contracts.ids import chunk_id_for, filing_id_for, issuer_id_for, sha256_hex
from cii.contracts.payload import PayloadV1
from cii.platform.vectorstore.qdrant_search import QdrantStoreConfig, QdrantVectorStore
from tests.helpers import QDRANT_TEST_KEY

BASE_URL = "https://qdrant.example.test:6333"
STOPWORDS = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has", "have", "in", "into", "is", "it", "its", "of", "on", "or", "that", "the", "their", "there", "these", "this", "to", "was", "were", "which", "will", "with"]
)
_WORD = re.compile(r"[a-z0-9]+")
_COLLECTION_ROUTE = re.compile(r"/collections/([^/]+)(/.*)?")


def make_payload(
    *,
    text: str = "Revenue increased due to higher volumes.",
    header: str = "Acme Chemical | 10-K | period 2024-12-31 | filed 2025-02-20 | MD&A",
    ciks: list[str] | None = None,
    archive_cik: str | None = None,
    accession: str = "0000012345-25-000001",
    form: str = "10-K",
    form_family: FormFamily = FormFamily.form_10k,
    is_amendment: bool = False,
    filing_date_int: int = 20250220,
    report_period_end_int: int | None = 20241231,
    fiscal_year: int | None = 2024,
    section_code: str = "10K.ITEM_7",
    section_title: str | None = "Management's Discussion and Analysis",
    content_type: ChunkContentType = ChunkContentType.narrative,
    chunker_id: str = "c2_section_recursive_v1",
    doc_status: DocStatus = DocStatus.active,
    char_start: int = 0,
    anchor_id: str | None = "item7",
    document_name: str = "acme-20241231.htm",
    normalized_artifact_id: Any = None,
) -> PayloadV1:
    """A valid synthetic ``payload.v1`` (deterministic identifiers, aligned issuer IDs/CIKs)."""
    from uuid import uuid5

    from cii.contracts.ids import NS_CII

    ciks = ciks or ["0000012345"]
    archive_cik = archive_cik or ciks[0]
    normalized = normalized_artifact_id or uuid5(NS_CII, f"synthetic-normalized:{accession}:{document_name}")
    lexical = f"{header}\n\n{text}"
    directory = archive_directory_url(archive_cik, accession)
    return PayloadV1(
        chunk_id=chunk_id_for(normalized, chunker_id, char_start, char_start + len(text)),
        filing_id=filing_id_for(accession),
        normalized_artifact_id=normalized,
        issuer_ids=[issuer_id_for(cik) for cik in ciks],
        ciks=ciks,
        issuer_names=None,
        archive_cik=archive_cik,
        accession_number=accession,
        form=form,
        form_family=form_family,
        is_amendment=is_amendment,
        filing_date_int=filing_date_int,
        report_period_end_int=report_period_end_int,
        fiscal_year=fiscal_year,
        section_code=section_code,
        content_type=content_type,
        chunker_id=chunker_id,
        locator=Locator(
            section_code=section_code,
            section_title=section_title,
            heading_path=[],
            anchor_id=anchor_id,
            page_hint=None,
            table_index=None,
            char_start=char_start,
            char_end=char_start + len(text),
        ),
        text=text,
        text_sha256=sha256_hex(text),
        lexical_text=lexical,
        embed_text_sha256=sha256_hex(lexical),
        sec_document_url=directory + document_name,
        sec_filing_index_url=directory + f"{accession}-index.htm",
        doc_status=doc_status,
    )


def analyze(text: str) -> list[str]:
    tokens = []
    for token in _WORD.findall(text.lower()):
        if token in STOPWORDS:
            continue
        if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
            token = token[:-1]
        tokens.append(token)
    return tokens


def _cosine(left: list[float], right: list[float]) -> float:
    dot = math.fsum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(math.fsum(a * a for a in left)) * math.sqrt(math.fsum(b * b for b in right))
    return dot / norm if norm else 0.0


def _values(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def condition_matches(payload: dict[str, Any], condition: dict[str, Any]) -> bool:
    key = condition["key"]
    if key not in payload or payload[key] is None:
        return False  # Qdrant: a missing key never satisfies a condition
    values = _values(payload[key])
    if "match" in condition:
        match = condition["match"]
        if "value" in match:
            expected = match["value"]
            return any(type(v) is type(expected) and v == expected for v in values)
        if "any" in match:
            allowed = match["any"]
            return any(
                any(type(v) is type(a) and v == a for a in allowed) for v in values
            )
        raise AssertionError(f"unsupported match: {match}")
    if "range" in condition:
        bounds = condition["range"]
        for value in values:
            if not _number(value):
                continue
            if "gte" in bounds and value < bounds["gte"]:
                continue
            if "lte" in bounds and value > bounds["lte"]:
                continue
            return True
        return False
    raise AssertionError(f"unsupported condition: {condition}")


def filter_matches(payload: dict[str, Any], query_filter: dict[str, Any] | None) -> bool:
    if not query_filter:
        return True
    assert set(query_filter) <= {"must"}, "the adapter uses must conditions only"
    return all(condition_matches(payload, cond) for cond in query_filter.get("must", []))


def _index_readback(schema: Any, points: int) -> dict[str, Any]:
    if schema == "keyword":
        return {"data_type": "keyword", "points": points}
    if schema == "bool":
        return {"data_type": "bool", "points": points}
    if schema == "integer":
        return {
            "data_type": "integer",
            "params": {"type": "integer", "lookup": True, "range": True, "on_disk": False},
            "points": points,
        }
    if isinstance(schema, dict) and schema.get("type") == "text":
        return {"data_type": "text", "params": dict(schema), "points": points}
    raise AssertionError(f"unsupported field schema: {schema}")


@dataclass
class FakeCollection:
    vector_name: str
    size: int
    distance: str
    multivector: bool
    on_disk: bool = False
    indexes: dict[str, Any] = field(default_factory=dict)
    points: dict[str, dict[str, Any]] = field(default_factory=dict)

    def info(self) -> dict[str, Any]:
        vector: dict[str, Any] = {"size": self.size, "distance": self.distance, "on_disk": self.on_disk}
        if self.multivector:
            vector["multivector_config"] = {"comparator": "max_sim"}
        return {
            "status": "green",
            "optimizer_status": "ok",
            "points_count": len(self.points),
            "segments_count": 1,
            "config": {
                "params": {
                    "vectors": {self.vector_name: vector},
                    "shard_number": 1,
                    "replication_factor": 1,
                },
            },
            "payload_schema": {
                name: _index_readback(schema, len(self.points))
                for name, schema in self.indexes.items()
            },
        }


class FakeQdrantServer:
    def __init__(self, *, version: str = "1.20.2") -> None:
        self.version = version
        self.collections: dict[str, FakeCollection] = {}
        self.requests: list[httpx.Request] = []
        self.status_for: dict[str, int] = {}  # operation -> HTTP status to return
        self.connection_error_for: set[str] = set()

    # -- test helpers -------------------------------------------------------------------------

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def store(
        self, authorized: bool | Iterable[str] | Callable[[str], bool] = True
    ) -> QdrantVectorStore:
        gate: Callable[[str], bool]
        if callable(authorized):
            gate = authorized
        elif isinstance(authorized, bool):
            flag = authorized
            gate = lambda _c: flag
        else:
            names = set(authorized)
            gate = names.__contains__
        return QdrantVectorStore(
            QdrantStoreConfig(url=BASE_URL, api_key=QDRANT_TEST_KEY, timeout_s=5.0),
            writes_authorized_for=gate,
            transport=self.transport(),
        )

    def create_raw_collection(
        self, name: str, *, multivector: bool = False, size: int = 384
    ) -> FakeCollection:
        collection = FakeCollection(
            vector_name="dense", size=size, distance="Cosine", multivector=multivector
        )
        self.collections[name] = collection
        return collection

    def put_raw_point(
        self, collection: str, point_id: str, payload: Any, vector: Any
    ) -> None:
        self.collections[collection].points[point_id] = {"vector": {"dense": vector}, "payload": payload}

    def operations(self) -> list[tuple[str, str]]:
        return [(request.method, request.url.path) for request in self.requests]

    def bodies(self, operation: str) -> list[dict[str, Any]]:
        return [
            json.loads(request.content)
            for request in self.requests
            if self._operation(request.method, request.url.path) == operation and request.content
        ]

    # -- routing ------------------------------------------------------------------------------

    @staticmethod
    def _operation(method: str, path: str) -> str:
        if path == "/":
            return "root"
        match = _COLLECTION_ROUTE.fullmatch(path)
        if match is None:
            return "unknown"
        suffix = match.group(2) or ""
        return {
            ("GET", ""): "info",
            ("PUT", ""): "create",
            ("DELETE", ""): "drop",
            ("PUT", "/index"): "index",
            ("PUT", "/points"): "upsert",
            ("POST", "/points"): "retrieve",
            ("POST", "/points/query"): "query",
            ("POST", "/points/count"): "count",
            ("POST", "/points/payload"): "set_payload",
            ("POST", "/points/delete"): "delete",
        }.get((method, suffix), "unknown")

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        operation = self._operation(request.method, request.url.path)
        if operation in self.connection_error_for:
            raise httpx.ConnectError("synthetic connection failure", request=request)
        if operation in self.status_for:
            return httpx.Response(self.status_for[operation], text="synthetic upstream detail")
        if operation == "root":
            return httpx.Response(200, json={"title": "qdrant - synthetic", "version": self.version})
        match = _COLLECTION_ROUTE.fullmatch(request.url.path)
        if match is None or operation == "unknown":
            return httpx.Response(404, json={"status": {"error": "unknown route"}})
        name = match.group(1)
        body = json.loads(request.content) if request.content else {}
        if operation == "create":
            return self._create(name, body)
        collection = self.collections.get(name)
        if collection is None:
            return httpx.Response(404, json={"status": {"error": "Not found: collection"}})
        handler = getattr(self, f"_{operation}")
        result: httpx.Response = handler(name, collection, body)
        return result

    @staticmethod
    def _ok(result: Any) -> httpx.Response:
        return httpx.Response(200, json={"result": result, "status": "ok", "time": 0.0})

    @staticmethod
    def _completed() -> httpx.Response:
        return FakeQdrantServer._ok({"operation_id": 1, "status": "completed"})

    @staticmethod
    def _bad(reason: str) -> httpx.Response:
        return httpx.Response(400, json={"status": {"error": reason}})

    def _create(self, name: str, body: dict[str, Any]) -> httpx.Response:
        if name in self.collections:
            return httpx.Response(409, json={"status": {"error": "already exists"}})
        vectors = body.get("vectors", {})
        assert len(vectors) == 1, "one named dense vector"
        (vector_name, config), = vectors.items()
        self.collections[name] = FakeCollection(
            vector_name=vector_name,
            size=config["size"],
            distance=config["distance"],
            multivector=config.get("multivector_config", {}).get("comparator") == "max_sim",
            on_disk=bool(config.get("on_disk", False)),
        )
        return self._ok(True)

    def _info(self, _name: str, collection: FakeCollection, _body: Any) -> httpx.Response:
        return self._ok(collection.info())

    def _drop(self, name: str, _collection: FakeCollection, _body: Any) -> httpx.Response:
        del self.collections[name]
        return self._ok(True)

    def _index(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        collection.indexes[body["field_name"]] = body["field_schema"]
        return self._completed()

    def _check_vector(self, collection: FakeCollection, vector: Any) -> bool:
        rows = vector if collection.multivector else [vector]
        if not isinstance(rows, list) or not rows:
            return False
        return all(
            isinstance(row, list) and len(row) == collection.size and all(_number(v) for v in row)
            for row in rows
        )

    def _upsert(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        for point in body["points"]:
            vector = point["vector"][collection.vector_name]
            if not self._check_vector(collection, vector):
                return self._bad("wrong vector shape")
        for point in body["points"]:
            collection.points[point["id"]] = {"vector": point["vector"], "payload": point["payload"]}
        return self._completed()

    def _retrieve(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        found = [
            {"id": point_id, "payload": collection.points[point_id]["payload"]}
            for point_id in body["ids"]
            if point_id in collection.points
        ]
        return self._ok(found)

    def _count(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        query_filter = body.get("filter")
        count = sum(
            1
            for point in collection.points.values()
            if isinstance(point["payload"], dict) and filter_matches(point["payload"], query_filter)
        )
        return self._ok({"count": count})

    def _set_payload(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        for point_id in body["points"]:
            if point_id in collection.points:
                collection.points[point_id]["payload"].update(body["payload"])
        return self._completed()

    def _delete(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        for point_id in body["points"]:
            collection.points.pop(point_id, None)
        return self._completed()

    # -- queries ------------------------------------------------------------------------------

    def _candidates(self, collection: FakeCollection, query_filter: Any) -> list[tuple[str, dict]]:
        return [
            (point_id, point)
            for point_id, point in sorted(collection.points.items())
            if isinstance(point["payload"], dict) and filter_matches(point["payload"], query_filter)
        ]

    def _query(self, _name: str, collection: FakeCollection, body: dict[str, Any]) -> httpx.Response:
        query = body["query"]
        limit = body["limit"]
        candidates = self._candidates(collection, body.get("filter"))
        scored: list[tuple[float, str, dict]] = []
        if isinstance(query, dict):
            assert body["using"] == "lexical_text"
            text = query["text"]
            bm25 = text["scoring"]["bm25"]
            scored = self._bm25(collection, candidates, text["query"], bm25["k"], bm25["b"])
        else:
            assert body["using"] == collection.vector_name
            is_matrix = bool(query) and isinstance(query[0], list)
            if is_matrix != collection.multivector:
                return self._bad("query shape does not match the vector configuration")
            for point_id, point in candidates:
                stored = point["vector"][collection.vector_name]
                if collection.multivector:
                    score = math.fsum(max(_cosine(q, row) for row in stored) for q in query)
                else:
                    score = _cosine(query, stored)
                scored.append((score, point_id, point))
        scored.sort(key=lambda item: (-item[0], item[1]))
        points = [
            {"id": point_id, "version": 1, "score": score, "payload": point["payload"]}
            for score, point_id, point in scored[:limit]
        ]
        return self._ok({"points": points})

    @staticmethod
    def _bm25(
        collection: FakeCollection,
        candidates: list[tuple[str, dict]],
        text: str,
        k: float,
        b: float,
    ) -> list[tuple[float, str, dict]]:
        documents = {
            point_id: analyze(str(point["payload"].get("lexical_text", "")))
            for point_id, point in collection.points.items()
            if isinstance(point["payload"], dict)
        }
        total = len(documents) or 1
        average = (sum(len(tokens) for tokens in documents.values()) / total) or 1.0
        terms = sorted(set(analyze(text)))
        frequency = {term: sum(1 for tokens in documents.values() if term in tokens) for term in terms}
        scored = []
        for point_id, point in candidates:
            tokens = documents.get(point_id, [])
            score = 0.0
            for term in terms:
                tf = tokens.count(term)
                if not tf:
                    continue
                idf = math.log(1 + (total - frequency[term] + 0.5) / (frequency[term] + 0.5))
                score += idf * tf * (k + 1) / (tf + k * (1 - b + b * len(tokens) / average))
            if score > 0:
                scored.append((score, point_id, point))
        return scored


__all__ = [
    "BASE_URL",
    "FakeCollection",
    "FakeQdrantServer",
    "analyze",
    "condition_matches",
    "filter_matches",
    "make_payload",
]
