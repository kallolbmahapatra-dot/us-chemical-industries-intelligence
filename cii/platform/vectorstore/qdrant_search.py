"""Qdrant search and (gated) write adapter over the REST API (F §3 ``VectorStore``; AMB-08; H §4).

Guarantees
    * Transport hardening identical to ``QdrantReadOnlyClient``: verified TLS (never
      configurable), ``trust_env=False``, no redirects, ``Accept-Encoding: identity``, bounded
      response bodies, a checked deadline, and sanitized ``IndexingError`` values raised OUTSIDE
      the ``except`` block, so no library exception, request, header or response body is chained.
    * Retrieval scope is mandatory: every query filter carries ``issuer_ids`` MatchAny (an empty
      scope is refused, there is no unscoped retrieval) and ``doc_status == active`` (fail closed:
      a point without a status, or with an unknown one, never matches). Dates are integer
      ``YYYYMMDD`` ranges on ``filing_date_int`` / ``report_period_end_int`` (AMB-08 D02); a
      point whose key is omitted never matches a range or MatchAny condition.
    * Every returned point is validated into a ``ScoredPoint`` with a ``PayloadV1``. A point with
      an invalid or missing payload, an inactive ``doc_status`` or ``point_id != chunk_id`` is
      DROPPED and counted in ``QueryOutcome.dropped``.
    * Writes (``ensure_collection``, ``create_payload_indexes``, ``upsert``, ``set_payload``,
      ``delete_points``, ``drop_collection``) first check the constructor-supplied
      ``writes_authorized_for(collection)`` (the composition root passes
      ``Settings.qdrant_writes_authorized_for``) and raise ``INDEX_NOT_READY`` /
      ``writes_not_authorized`` BEFORE any request. A request hook additionally refuses any
      request other than ``GET`` and the read-only ``POST`` search endpoints for a collection
      that is not authorized (defence in depth).

Not guaranteed
    The request shapes come from the generated REST models of the official ``qdrant-client``
    1.20.0 wheel, inspected offline (decision log BE-D-08); the collection-create, payload-index,
    upsert, set-payload, delete and count shapes follow the same models. No live Qdrant server
    has been contacted: nothing here proves live behaviour. The v2.0.0 collection specification
    is PROPOSED, not normative (ADR-0017 D-03); this adapter never assumes it is live.

Transport choice: plain httpx REST (AMB-07), no ``qdrant-client`` dependency.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Self
from urllib.parse import quote
from uuid import UUID

import httpx
from pydantic import ValidationError

from cii import __version__
from cii.config import (
    ConfigurationError,
    Settings,
    validate_collection_name,
    validate_https_base_url,
)
from cii.contracts.enums import DocStatus, ErrorCode, LexicalMode, VectorDistance
from cii.contracts.errors import IndexingError
from cii.contracts.payload import (
    DENSE_VECTOR_NAME,
    CollectionSpec,
    LexicalQuery,
    PayloadIndexSpec,
    PayloadV1,
    PointRecord,
    ScoredPoint,
    UpsertResult,
    yyyymmdd,
)
from cii.contracts.retrieval import RetrievalFilters
from cii.platform.httpx_guards import (
    UnsafeResponse,
    header_value_is_safe,
    request_identity_encoding,
    response_guard,
    stamp_deadline,
)
from cii.platform.tls import default_verified_context, has_tls_cause
from cii.platform.vectorstore.search_port import (
    DEFAULT_BM25,
    Bm25Params,
    DenseLayout,
    MultiVectorPointRecord,
    PointDrops,
    QueryOutcome,
    UpsertPoint,
)

_PROVIDER = "qdrant"
LEXICAL_FIELD = "lexical_text"
DEFAULT_MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # up to 200 hits with verbatim chunk text
MAX_QUERY_LIMIT = 1000

# D07 / BE-D-08: the exact full-text index of the proposed v2.0.0 lexical contract.
TEXT_INDEX_SCHEMA: dict[str, Any] = {
    "type": "text",
    "tokenizer": "word",
    "lowercase": True,
    "phrase_matching": False,
    "stemmer": {"type": "snowball", "language": "english"},
    "stopwords": "english",
    "scoring": True,
}
_INDEX_SCHEMAS: dict[str, Any] = {
    "keyword": "keyword",
    "integer": "integer",
    "bool": "bool",
    "text_bm25": TEXT_INDEX_SCHEMA,
}
_DISTANCES = {
    VectorDistance.cosine: "Cosine",
    VectorDistance.dot: "Dot",
    VectorDistance.euclid: "Euclid",
}
# Read-only POST endpoints: query, count, scroll and retrieve-by-id.
_READ_POST = re.compile(r"/collections/([^/]+)/points(?:/(?:query|count|scroll))?")
_COLLECTION_PATH = re.compile(r"/collections/([^/]+)(?:/.*)?")


class WriteNotAuthorized(PermissionError):
    """Raised by the request hook for a write to a collection the owner has not authorized."""


@dataclass(frozen=True, slots=True)
class QdrantStoreConfig:
    url: str
    api_key: str = field(repr=False)
    timeout_s: float = 10.0
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        validate_https_base_url(self.url, "Qdrant URL")
        if not self.api_key.strip():
            raise ConfigurationError("Qdrant API key must not be empty")
        if not header_value_is_safe(self.api_key):
            raise ConfigurationError(
                "Qdrant API key must contain only printable ASCII characters and no whitespace"
            )
        if not 0 < self.timeout_s <= 60:
            raise ConfigurationError("Qdrant timeout must be greater than 0 and at most 60")
        if not 0 < self.max_response_bytes <= 64 * 1024 * 1024:
            raise ConfigurationError("Qdrant response limit must be between 1 byte and 64 MiB")

    @classmethod
    def from_settings(cls, settings: Settings) -> QdrantStoreConfig:
        missing = settings.missing_qdrant_requirements()
        if missing:
            raise ConfigurationError(
                "Qdrant provider is not configured; missing: " + ", ".join(missing)
            )
        assert settings.qdrant_url is not None and settings.qdrant_api_key is not None
        return cls(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            timeout_s=float(settings.qdrant_timeout_seconds),
        )


def _error(
    code: ErrorCode, *, retryable: bool, message: str, failure: str, **details: Any
) -> IndexingError:
    return IndexingError(
        code,
        retryable=retryable,
        user_message=message,
        details={"provider": _PROVIDER, "failure": failure, **details},
    )


def _malformed() -> IndexingError:
    return _error(
        ErrorCode.QDRANT_UNAVAILABLE,
        retryable=False,
        message="Qdrant returned a response with an unexpected shape.",
        failure="malformed_response",
    )


def _not_authorized(collection: str) -> IndexingError:
    return _error(
        ErrorCode.INDEX_NOT_READY,
        retryable=False,
        message="Writes to this Qdrant collection are not authorized.",
        failure="writes_not_authorized",
        collection=collection,
    )


def checked_collection(collection: str) -> str:
    """``validate_collection_name`` translated to ``IndexingError`` (the name is a path segment)."""
    error: IndexingError | None = None
    try:
        validate_collection_name(collection)
    except ConfigurationError:
        error = _error(
            ErrorCode.INDEX_NOT_READY,
            retryable=False,
            message="The Qdrant collection name is invalid.",
            failure="invalid_collection_name",
        )
    if error is not None:
        raise error
    return collection


# --- filters (H §4.3, AMB-08 D01/D02/D10) ----------------------------------------------------


def unscoped_refusal() -> IndexingError:
    return IndexingError(
        ErrorCode.INPUT_INVALID_ISSUER,
        retryable=False,
        user_message="Retrieval needs at least one issuer in scope.",
        details={"provider": _PROVIDER, "failure": "unscoped_query_refused"},
    )


def filters_are_satisfiable(filters: RetrievalFilters) -> bool:
    """False when an explicit empty list makes the filter match nothing (no request is sent)."""
    lists = (
        filters.form_families,
        filters.fiscal_years,
        filters.section_codes,
        filters.content_types,
        filters.accessions,
    )
    return all(values is None or len(values) > 0 for values in lists)


def _match_any(key: str, values: Sequence[Any]) -> dict[str, Any]:
    return {"key": key, "match": {"any": list(values)}}


def _range(key: str, lower: int | None, upper: int | None) -> dict[str, Any] | None:
    bounds: dict[str, int] = {}
    if lower is not None:
        bounds["gte"] = lower
    if upper is not None:
        bounds["lte"] = upper
    return {"key": key, "range": bounds} if bounds else None


def build_qdrant_filter(filters: RetrievalFilters) -> dict[str, Any]:
    """The Qdrant ``filter`` of a ``RetrievalFilters`` (H §4.3; only ``must`` conditions).

    ``issuer_ids`` MatchAny and ``doc_status == active`` are always present. Only ``must`` is
    used: a ``should``/``is_empty`` clause could make a point with an omitted key match.
    """
    if not filters.issuer_ids:  # the contract requires one; refuse even a bypassed model
        raise unscoped_refusal()
    must: list[dict[str, Any]] = [
        _match_any("issuer_ids", [str(issuer) for issuer in filters.issuer_ids]),
        {"key": "doc_status", "match": {"value": DocStatus.active.value}},
    ]
    if filters.form_families is not None:
        must.append(_match_any("form_family", [family.value for family in filters.form_families]))
    if not filters.include_amendments:
        must.append({"key": "is_amendment", "match": {"value": False}})
    filing = _range(
        "filing_date_int",
        yyyymmdd(filters.filing_date_from) if filters.filing_date_from else None,
        yyyymmdd(filters.filing_date_to) if filters.filing_date_to else None,
    )
    if filing is not None:
        must.append(filing)
    period = _range(
        "report_period_end_int",
        yyyymmdd(filters.report_period_from) if filters.report_period_from else None,
        yyyymmdd(filters.report_period_to) if filters.report_period_to else None,
    )
    if period is not None:
        must.append(period)
    if filters.fiscal_years is not None:
        must.append(_match_any("fiscal_year", list(filters.fiscal_years)))
    if filters.section_codes is not None:
        must.append(_match_any("section_code", list(filters.section_codes)))
    if filters.content_types is not None:
        must.append(_match_any("content_type", [kind.value for kind in filters.content_types]))
    if filters.accessions is not None:
        must.append(_match_any("accession_number", list(filters.accessions)))
    return {"must": must}


# --- point validation ------------------------------------------------------------------------


def _finite_number(value: Any) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def validate_scored_points(raw_points: Any) -> QueryOutcome:
    """Validate a Qdrant ``result.points`` list; untrusted points are dropped and counted."""
    if not isinstance(raw_points, list):
        raise _malformed()
    kept: list[ScoredPoint] = []
    malformed = invalid = mismatch = inactive = 0
    for raw in raw_points:
        if not isinstance(raw, dict) or not _finite_number(raw.get("score")):
            malformed += 1
            continue
        point_id: UUID | None = None
        try:
            point_id = UUID(str(raw.get("id")))
        except ValueError:
            point_id = None
        if point_id is None or not isinstance(raw.get("id"), str):
            malformed += 1
            continue
        payload_raw = raw.get("payload")
        payload: PayloadV1 | None = None
        if isinstance(payload_raw, dict):
            try:
                payload = PayloadV1.from_qdrant_payload(payload_raw)
            except ValidationError:
                payload = None
        if payload is None:
            invalid += 1
            continue
        if payload.chunk_id != point_id:
            mismatch += 1
            continue
        if payload.doc_status is not DocStatus.active:
            inactive += 1
            continue
        kept.append(ScoredPoint(point_id=point_id, score=float(raw["score"]), payload=payload))
    return QueryOutcome(
        points=tuple(kept),
        dropped=PointDrops(
            malformed_point=malformed,
            invalid_payload=invalid,
            id_mismatch=mismatch,
            inactive_status=inactive,
        ),
    )


def _vector(values: Sequence[float], *, label: str) -> list[float]:
    vector = list(values)
    if not vector or not all(_finite_number(value) for value in vector):
        raise IndexingError(
            ErrorCode.EMBED_FAILED,
            retryable=False,
            user_message="A vector is empty or contains a non-finite value.",
            details={"provider": _PROVIDER, "failure": f"invalid_{label}"},
        )
    return [float(value) for value in vector]


def _limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_QUERY_LIMIT:
        raise IndexingError(
            ErrorCode.QDRANT_UNAVAILABLE,
            retryable=False,
            user_message="The Qdrant query limit is out of range.",
            details={"provider": _PROVIDER, "failure": "invalid_limit"},
        )
    return limit


class QdrantVectorStore:
    """``VectorIndexStore`` over the Qdrant REST API (search open; writes gated per collection)."""

    def __init__(
        self,
        config: QdrantStoreConfig,
        *,
        writes_authorized_for: Callable[[str], bool],
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._writes_authorized_for = writes_authorized_for
        self._http = httpx.Client(
            base_url=config.url,
            headers={
                "api-key": config.api_key,
                "Accept": "application/json",
                "User-Agent": f"cii/{__version__}",
            },
            verify=default_verified_context(),
            timeout=httpx.Timeout(config.timeout_s),
            follow_redirects=False,
            trust_env=False,  # the route of a keyed request is CII's configuration only (AMB-20)
            transport=transport,
            event_hooks={
                "request": [self._guard_request, request_identity_encoding, stamp_deadline],
                "response": [response_guard(config.max_response_bytes)],
            },
        )

    def __repr__(self) -> str:
        return f"QdrantVectorStore(url={self._config.url!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # -- write authorization ------------------------------------------------------------------

    def writes_authorized(self, collection: str) -> bool:
        try:
            return bool(self._writes_authorized_for(collection))
        except Exception:  # noqa: BLE001 - a failing gate is a closed gate
            return False

    def _require_writes(self, collection: str) -> str:
        checked_collection(collection)
        if not self.writes_authorized(collection):
            raise _not_authorized(collection)
        return collection

    def _guard_request(self, request: httpx.Request) -> None:
        """Request hook: only GET and read-only search POSTs pass without write authorization."""
        path = request.url.path
        if request.method == "GET":
            return
        if request.method == "POST" and _READ_POST.fullmatch(path):
            return
        match = _COLLECTION_PATH.fullmatch(path)
        if match is None or not self.writes_authorized(match.group(1)):
            raise WriteNotAuthorized("Qdrant write refused: collection not authorized")

    # -- transport ----------------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Mapping[str, Any] | None = None,
        params: Mapping[str, str] | None = None,
        collection: str | None = None,
        allow_missing: bool = False,
        require_status_ok: bool = True,
    ) -> dict[str, Any] | None:
        error: IndexingError | None = None
        response: httpx.Response | None = None
        content: bytes | None = None
        if body is not None:
            try:
                content = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
            except (TypeError, ValueError):
                content = None
            if content is None:
                raise _error(
                    ErrorCode.QDRANT_UNAVAILABLE,
                    retryable=False,
                    message="A Qdrant request could not be encoded.",
                    failure="request_encoding",
                )
        headers = {"Content-Type": "application/json"} if content is not None else None
        try:
            response = self._http.request(
                method, path, content=content, params=params, headers=headers
            )
        except WriteNotAuthorized:
            error = _not_authorized(collection or "unknown")
        except httpx.TimeoutException:
            error = _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=True,
                message="Qdrant did not respond within the timeout.",
                failure="timeout",
            )
        except UnsafeResponse as exc:
            error = _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant returned a response that CII refuses to read.",
                failure="response_too_large"
                if exc.reason == "too_large"
                else "content_encoding_refused",
            )
        except httpx.TransportError as exc:
            if has_tls_cause(exc):
                error = _error(
                    ErrorCode.QDRANT_UNAVAILABLE,
                    retryable=False,
                    message="TLS verification of the Qdrant endpoint failed.",
                    failure="tls",
                )
            else:
                error = _error(
                    ErrorCode.QDRANT_UNAVAILABLE,
                    retryable=True,
                    message="Qdrant is unreachable.",
                    failure="connection",
                )
        except httpx.HTTPError:
            error = _malformed()
        except Exception:  # noqa: BLE001 - F §6 rule 1: no raw library exception escapes
            error = _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="The Qdrant client failed unexpectedly.",
                failure="client_error",
            )
        if error is not None:
            raise error
        assert response is not None
        status = response.status_code
        if status == 404 and collection is not None:
            if allow_missing:
                return None
            raise _error(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                message="The Qdrant collection does not exist.",
                failure="collection_missing",
                http_status=status,
                collection=collection,
            )
        self._check_status(status)
        decoded: Any = None
        malformed = False
        try:
            decoded = json.loads(response.content)
        except (ValueError, UnicodeDecodeError, RecursionError):
            malformed = True
        if malformed or not isinstance(decoded, dict):
            raise _malformed()
        if require_status_ok and decoded.get("status") != "ok":
            raise _malformed()
        return decoded

    @staticmethod
    def _check_status(status: int) -> None:
        if status == 200:
            return
        if status in (401, 403):
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant rejected the configured API key.",
                failure="authentication",
                http_status=status,
            )
        if status == 429:
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=True,
                message="Qdrant is rate limiting requests.",
                failure="rate_limited",
                http_status=status,
            )
        if status >= 500:
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=True,
                message="Qdrant is unavailable.",
                failure="unavailable",
                http_status=status,
            )
        if status in (400, 422):
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant rejected the request.",
                failure="bad_request",
                http_status=status,
            )
        raise _error(
            ErrorCode.QDRANT_UNAVAILABLE,
            retryable=False,
            message="Qdrant returned an unexpected HTTP status.",
            failure="unexpected_status",
            http_status=status,
        )

    @staticmethod
    def _path(collection: str, suffix: str = "") -> str:
        return f"/collections/{quote(collection, safe='')}{suffix}"

    @staticmethod
    def _result(payload: dict[str, Any] | None) -> Any:
        if payload is None or "result" not in payload:
            raise _malformed()
        return payload["result"]

    # -- read side ----------------------------------------------------------------------------

    def server_version(self) -> str:
        # The root endpoint answers {"title", "version", ...} without a "status" key.
        payload = self._request("GET", "/", require_status_ok=False)
        version = payload.get("version") if payload is not None else None
        if not isinstance(version, str) or not version.strip():
            raise _malformed()
        return version.strip()

    def collection_info(self, collection: str) -> Mapping[str, Any]:
        checked_collection(collection)
        result = self._result(self._request("GET", self._path(collection), collection=collection))
        if not isinstance(result, dict):
            raise _malformed()
        return result

    def _query(self, collection: str, body: dict[str, Any]) -> QueryOutcome:
        result = self._result(
            self._request(
                "POST", self._path(collection, "/points/query"), body=body, collection=collection
            )
        )
        if not isinstance(result, dict):
            raise _malformed()
        return validate_scored_points(result.get("points"))

    def _scoped(
        self, collection: str, filters: RetrievalFilters, limit: int
    ) -> dict[str, Any] | None:
        checked_collection(collection)
        query_filter = build_qdrant_filter(filters)  # refuses an empty issuer scope first
        _limit(limit)
        if not filters_are_satisfiable(filters):
            return None
        return query_filter

    def query_dense(
        self, collection: str, vector: Sequence[float], filters: RetrievalFilters, limit: int
    ) -> QueryOutcome:
        query_filter = self._scoped(collection, filters, limit)
        dense = _vector(vector, label="query_vector")
        if query_filter is None:
            return QueryOutcome.empty()
        body = {
            "query": dense,
            "using": DENSE_VECTOR_NAME,
            "filter": query_filter,
            "limit": limit,
            "with_payload": True,
        }
        return self._query(collection, body)

    def query_dense_multivector(
        self,
        collection: str,
        rows: Sequence[Sequence[float]],
        filters: RetrievalFilters,
        limit: int,
    ) -> QueryOutcome:
        query_filter = self._scoped(collection, filters, limit)
        matrix = [_vector(row, label="query_vector") for row in rows]
        if not matrix or len({len(row) for row in matrix}) != 1:
            raise IndexingError(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                user_message="A multivector query needs rows of one dimension.",
                details={"provider": _PROVIDER, "failure": "invalid_query_rows"},
            )
        if query_filter is None:
            return QueryOutcome.empty()
        body = {
            "query": matrix,
            "using": DENSE_VECTOR_NAME,
            "filter": query_filter,
            "limit": limit,
            "with_payload": True,
        }
        return self._query(collection, body)

    def query_lexical(
        self,
        collection: str,
        query: LexicalQuery,
        filters: RetrievalFilters,
        limit: int,
        *,
        bm25: Bm25Params = DEFAULT_BM25,
    ) -> QueryOutcome:
        query_filter = self._scoped(collection, filters, limit)
        if query_filter is None:
            return QueryOutcome.empty()
        body = {
            "query": {
                "text": {"query": query.text, "scoring": {"bm25": {"k": bm25.k, "b": bm25.b}}}
            },
            "using": LEXICAL_FIELD,
            "filter": query_filter,
            "limit": limit,
            "with_payload": True,
        }
        return self._query(collection, body)

    def count(self, collection: str, filters: RetrievalFilters | None = None) -> int:
        checked_collection(collection)
        body: dict[str, Any] = {"exact": True}
        if filters is not None:
            body["filter"] = build_qdrant_filter(filters)
            if not filters_are_satisfiable(filters):
                return 0
        result = self._result(
            self._request(
                "POST", self._path(collection, "/points/count"), body=body, collection=collection
            )
        )
        count = result.get("count") if isinstance(result, dict) else None
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise _malformed()
        return count

    def retrieve_payloads(
        self, collection: str, point_ids: Sequence[UUID]
    ) -> dict[UUID, Mapping[str, Any]]:
        """Raw payloads of the given points (read-only ``POST .../points``); missing ids omitted."""
        checked_collection(collection)
        if not point_ids:
            return {}
        body = {"ids": [str(point) for point in point_ids], "with_payload": True}
        result = self._result(
            self._request(
                "POST", self._path(collection, "/points"), body=body, collection=collection
            )
        )
        if not isinstance(result, list):
            raise _malformed()
        found: dict[UUID, Mapping[str, Any]] = {}
        for raw in result:
            point_id: UUID | None = None
            if isinstance(raw, dict) and isinstance(raw.get("id"), str):
                try:
                    point_id = UUID(raw["id"])
                except ValueError:
                    point_id = None
            if point_id is not None and isinstance(raw.get("payload"), dict):
                found[point_id] = raw["payload"]
        return found

    # -- write side (gated) -------------------------------------------------------------------

    def ensure_collection(self, spec: CollectionSpec, *, layout: DenseLayout) -> None:
        """Create the collection unless an identical one exists (idempotent; gated)."""
        collection = self._require_writes(spec.collection)
        if spec.lexical_mode is not LexicalMode.qdrant_fulltext_bm25:
            raise _error(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                message="Only the Qdrant full-text BM25 lexical mode is supported (AMB-08 D07).",
                failure="lexical_mode_unsupported",
            )
        vector: dict[str, Any] = {
            "size": spec.dense_size,
            "distance": _DISTANCES[spec.distance],
            "on_disk": spec.on_disk,
        }
        if layout is DenseLayout.multivector_maxsim:
            vector["multivector_config"] = {"comparator": "max_sim"}
        existing = self._request(
            "GET", self._path(collection), collection=collection, allow_missing=True
        )
        if existing is not None:
            self._check_existing(existing, spec, layout)
            return
        body = {"vectors": {spec.dense_vector_name: vector}}
        self._request("PUT", self._path(collection), body=body, collection=collection)

    @staticmethod
    def _check_existing(
        existing: dict[str, Any], spec: CollectionSpec, layout: DenseLayout
    ) -> None:
        result = existing.get("result")
        config = result.get("config", {}) if isinstance(result, dict) else {}
        params = config.get("params", {}) if isinstance(config, dict) else {}
        vectors = params.get("vectors", {}) if isinstance(params, dict) else {}
        vector = vectors.get(spec.dense_vector_name) if isinstance(vectors, dict) else None
        compatible = (
            isinstance(vector, dict)
            and vector.get("size") == spec.dense_size
            and str(vector.get("distance", "")).lower() == spec.distance.value
            and (vector.get("multivector_config") is not None)
            == (layout is DenseLayout.multivector_maxsim)
        )
        if not compatible:
            raise _error(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                message="An existing Qdrant collection has an incompatible dense-vector schema.",
                failure="collection_incompatible",
                collection=spec.collection,
            )

    def create_payload_indexes(self, collection: str, indexes: Sequence[PayloadIndexSpec]) -> None:
        self._require_writes(collection)
        for index in indexes:
            body = {"field_name": index.field, "field_schema": _INDEX_SCHEMAS[index.kind]}
            self._request(
                "PUT",
                self._path(collection, "/index"),
                body=body,
                params={"wait": "true"},
                collection=collection,
            )

    def upsert(self, collection: str, points: Sequence[UpsertPoint]) -> UpsertResult:
        self._require_writes(collection)
        if not points:
            return UpsertResult(upserted=0)
        encoded: list[dict[str, Any]] = []
        for point in points:
            vector: Any
            if isinstance(point, MultiVectorPointRecord):
                vector = [_vector(row, label="point_vector") for row in point.rows]
            elif isinstance(point, PointRecord):
                vector = _vector(point.vector, label="point_vector")
            else:  # pragma: no cover - typing guards this
                raise _malformed()
            encoded.append(
                {
                    "id": str(point.point_id),
                    "vector": {DENSE_VECTOR_NAME: vector},
                    "payload": point.payload.to_qdrant_payload(),
                }
            )
        result = self._result(
            self._request(
                "PUT",
                self._path(collection, "/points"),
                body={"points": encoded},
                params={"wait": "true"},
                collection=collection,
            )
        )
        self._require_completed(result)
        return UpsertResult(upserted=len(encoded))

    @staticmethod
    def _require_completed(result: Any) -> None:
        if not isinstance(result, dict) or result.get("status") != "completed":
            raise _malformed()

    def set_payload(
        self, collection: str, payload: Mapping[str, Any], point_ids: Sequence[UUID]
    ) -> None:
        self._require_writes(collection)
        if not point_ids:
            return
        body = {"payload": dict(payload), "points": [str(point) for point in point_ids]}
        result = self._result(
            self._request(
                "POST",
                self._path(collection, "/points/payload"),
                body=body,
                params={"wait": "true"},
                collection=collection,
            )
        )
        self._require_completed(result)

    def delete_points(self, collection: str, point_ids: Sequence[UUID]) -> None:
        self._require_writes(collection)
        if not point_ids:
            return
        body = {"points": [str(point) for point in point_ids]}
        result = self._result(
            self._request(
                "POST",
                self._path(collection, "/points/delete"),
                body=body,
                params={"wait": "true"},
                collection=collection,
            )
        )
        self._require_completed(result)

    def drop_collection(self, collection: str) -> None:
        self._require_writes(collection)
        self._request("DELETE", self._path(collection), collection=collection, allow_missing=True)


__all__ = [
    "DEFAULT_MAX_RESPONSE_BYTES",
    "LEXICAL_FIELD",
    "TEXT_INDEX_SCHEMA",
    "QdrantStoreConfig",
    "QdrantVectorStore",
    "WriteNotAuthorized",
    "build_qdrant_filter",
    "checked_collection",
    "filters_are_satisfiable",
    "unscoped_refusal",
    "validate_scored_points",
]
