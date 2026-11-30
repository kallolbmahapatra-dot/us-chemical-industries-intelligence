"""Read-only Qdrant adapter for the owner-selected IIT BGE retrieval architecture.

The adapter issues HTTPS ``GET`` requests only (``/`` and ``/collections/{name}``). It has no
method that creates, modifies or deletes a collection, index or point, and an httpx request hook
rejects any non-``GET`` request made through its client (defence in depth). Collection creation
and canary writes remain separately reviewed setup steps (spec §1, §9).

Transport: plain REST over httpx rather than ``qdrant-client`` (F §3 names qdrant-client for the
full ``VectorStore`` adapter). Schema validation must operate on the raw REST read-back so that it
can be checked against Qdrant 1.20.x payload fixtures, and the existing preflight already uses the
REST shape. This choice is recorded for owner review as AMB-07.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Self
from urllib.parse import quote

import httpx

from cii import __version__
from cii.config import (
    ConfigurationError,
    Settings,
    validate_collection_name,
    validate_https_base_url,
)
from cii.contracts.enums import ErrorCode, LexicalMode
from cii.contracts.errors import IndexingError
from cii.platform.httpx_guards import (
    UnsafeResponse,
    header_value_is_safe,
    request_identity_encoding,
    response_guard,
    stamp_deadline,
)
from cii.platform.tls import default_verified_context, has_tls_cause
from cii.platform.vectorstore.base import VectorStoreInspector
from cii.platform.vectorstore.qdrant_schema import (
    MINIMUM_SERVER_VERSION,
    QDRANT_DEV_COLLECTION_SPEC_V1_0_1,
    SPEC_VERSION,
    ExpectedCollectionSchema,
    SchemaReport,
    server_version_supported,
    validate_collection_schema,
)

_PROVIDER = "qdrant"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # a collection description is a few kilobytes
# Owner-selected dense embedding model. This read-only adapter validates configuration only;
# it does not call IIT or generate embeddings.
APPROVED_DENSE_MODEL = "BAAI/bge-small-en-v1.5"


class ReadOnlyViolation(PermissionError):
    """Raised if anything attempts a non-GET request through the read-only client."""


def _enforce_read_only(request: httpx.Request) -> None:
    if request.method != "GET":
        raise ReadOnlyViolation("The Qdrant adapter is read-only; only GET requests are allowed")


@dataclass(frozen=True, slots=True)
class QdrantConfig:
    url: str
    api_key: str = field(repr=False)
    collection: str
    timeout_s: float = 10.0
    expected: ExpectedCollectionSchema = QDRANT_DEV_COLLECTION_SPEC_V1_0_1

    def __post_init__(self) -> None:
        validate_https_base_url(self.url, "Qdrant URL")
        if not self.api_key.strip():
            raise ConfigurationError("Qdrant API key must not be empty")
        if not header_value_is_safe(self.api_key):
            raise ConfigurationError(
                "Qdrant API key must contain only printable ASCII characters and no whitespace"
            )
        validate_collection_name(self.collection)
        if not 0 < self.timeout_s <= 60:
            raise ConfigurationError("Qdrant timeout must be greater than 0 and at most 60")

    @classmethod
    def from_settings(cls, settings: Settings) -> QdrantConfig:
        missing = settings.missing_qdrant_requirements()
        if missing:
            raise ConfigurationError(
                "Qdrant provider is not configured; missing: " + ", ".join(missing)
            )
        spec = QDRANT_DEV_COLLECTION_SPEC_V1_0_1
        deviations = [
            name
            for name, ok in (
                ("CII_QDRANT_DENSE_VECTOR_NAME", settings.qdrant_dense_vector_name
                 == spec.dense_vector_name),
                ("CII_QDRANT_DENSE_DIMENSIONS", settings.qdrant_dense_dimensions
                 == spec.dense_dimensions),
                ("CII_QDRANT_DENSE_MODEL", settings.qdrant_dense_model == APPROVED_DENSE_MODEL),
                ("CII_QDRANT_LEXICAL_MODE", settings.qdrant_lexical_mode
                 == LexicalMode.qdrant_fulltext_bm25.value),
            )
            if not ok
        ]
        if deviations:
            raise ConfigurationError(
                f"Settings deviate from the approved Qdrant collection spec v{SPEC_VERSION}: "
                + ", ".join(deviations)
            )
        assert settings.qdrant_url is not None and settings.qdrant_api_key is not None
        return cls(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            collection=settings.qdrant_collection,
            timeout_s=float(settings.qdrant_timeout_seconds),
            expected=spec,
        )


@dataclass(frozen=True, slots=True)
class CollectionInspection:
    collection: str
    server_version: str
    server_version_supported: bool
    schema: SchemaReport

    @property
    def failures(self) -> tuple[str, ...]:
        version_failure: tuple[str, ...] = ()
        if not self.server_version_supported:
            minimum = ".".join(str(part) for part in MINIMUM_SERVER_VERSION)
            version_failure = (f"Qdrant server version must be {minimum} or later",)
        return version_failure + self.schema.failures

    @property
    def warnings(self) -> tuple[str, ...]:
        return self.schema.warnings

    @property
    def ok(self) -> bool:
        return not self.failures


def _error(
    code: ErrorCode, *, retryable: bool, message: str, failure: str, **details: Any
) -> IndexingError:
    return IndexingError(
        code,
        retryable=retryable,
        user_message=message,
        details={"provider": _PROVIDER, "failure": failure, **details},
    )


def inspect_collection(
    inspector: VectorStoreInspector,
    collection: str,
    expected: ExpectedCollectionSchema = QDRANT_DEV_COLLECTION_SPEC_V1_0_1,
) -> CollectionInspection:
    """Read the server version and collection schema and validate them (read-only)."""
    version = inspector.server_version()
    info = inspector.collection_info(collection)
    return CollectionInspection(
        collection=collection,
        server_version=version,
        server_version_supported=server_version_supported(version),
        schema=validate_collection_schema(info, expected),
    )


def require_ready(inspection: CollectionInspection) -> CollectionInspection:
    """Raise ``INDEX_NOT_READY`` unless the inspection passes the legacy schema check.

    This legacy validator has not yet been reconciled with the complete v2.0.0 contract. Passing it
    does not establish M6 readiness and must not be used to approve a collection.
    """
    if inspection.ok:
        return inspection
    raise _error(
        ErrorCode.INDEX_NOT_READY,
        retryable=False,
        message=(
            "The Qdrant collection does not conform to interim checks derived from spec v1.0.1 "
            "(temporary check; AMB-08)."
        ),
        failure="schema_mismatch",
        collection=inspection.collection,
        failures="; ".join(inspection.failures),
    )


class QdrantReadOnlyClient:
    """``VectorStoreInspector`` adapter over the Qdrant REST API (GET only)."""

    def __init__(
        self, config: QdrantConfig, *, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._config = config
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
            # No proxy from the process environment (HTTP(S)_PROXY, ALL_PROXY, NO_PROXY or, on
            # macOS and Windows, the system proxy settings): the route of a request that carries
            # an API key is decided by CII's own configuration only (AMB-20).
            trust_env=False,
            transport=transport,
            event_hooks={
                "request": [_enforce_read_only, request_identity_encoding, stamp_deadline],
                "response": [response_guard(_MAX_RESPONSE_BYTES)],
            },
        )

    def __repr__(self) -> str:
        return f"QdrantReadOnlyClient(url={self._config.url!r}, collection={self._config.collection!r})"

    def collections_inventory(self, prefix: str = "cii_") -> list[dict[str, Any]]:
        """Read-only capacity view (GET only): every collection whose name starts with ``prefix``,
        with its status, point and indexed-vector counts and segment count."""
        listing = self._http.get("/collections")
        listing.raise_for_status()
        names = sorted(
            c["name"] for c in listing.json().get("result", {}).get("collections", [])
            if str(c.get("name", "")).startswith(prefix)
        )
        found: list[dict[str, Any]] = []
        for name in names:
            response = self._http.get(f"/collections/{name}")
            response.raise_for_status()
            result = response.json().get("result", {})
            found.append(
                {
                    "name": name,
                    "status": result.get("status"),
                    "points_count": result.get("points_count"),
                    "indexed_vectors_count": result.get("indexed_vectors_count"),
                    "segments_count": result.get("segments_count"),
                }
            )
        return found

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str, *, collection: str | None = None) -> Any:
        error: IndexingError | None = None
        response: httpx.Response | None = None
        try:
            response = self._http.get(path)
        except httpx.TimeoutException:
            error = _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=True,
                message="Qdrant did not respond within the timeout.",
                failure="timeout",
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
        except UnsafeResponse as exc:
            error = _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant returned a response that CII refuses to read.",
                failure="response_too_large" if exc.reason == "too_large"
                else "content_encoding_refused",
            )
        except httpx.HTTPError:
            error = self._malformed()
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
        if status in (401, 403):
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant rejected the configured API key.",
                failure="authentication",
                http_status=status,
            )
        if status == 404 and collection is not None:
            raise _error(
                ErrorCode.INDEX_NOT_READY,
                retryable=False,
                message="The configured Qdrant collection does not exist.",
                failure="collection_missing",
                http_status=status,
                collection=collection,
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
        if status != 200:
            raise _error(
                ErrorCode.QDRANT_UNAVAILABLE,
                retryable=False,
                message="Qdrant returned an unexpected HTTP status.",
                failure="unexpected_status",
                http_status=status,
            )
        decoded: Any = None
        malformed = False
        try:
            decoded = json.loads(response.content)
        except (ValueError, UnicodeDecodeError, RecursionError):
            malformed = True
        if malformed or not isinstance(decoded, dict):
            raise self._malformed()
        return decoded

    @staticmethod
    def _malformed() -> IndexingError:
        return _error(
            ErrorCode.QDRANT_UNAVAILABLE,
            retryable=False,
            message="Qdrant returned a response with an unexpected shape.",
            failure="malformed_response",
        )

    def server_version(self) -> str:
        payload = self._get("/")
        version = payload.get("version")
        if not isinstance(version, str) or not version.strip():
            raise self._malformed()
        return version.strip()

    def collection_info(self, collection: str) -> Mapping[str, Any]:
        validate_collection_name(collection)  # before any request: it becomes a path segment
        payload = self._get(f"/collections/{quote(collection, safe='')}", collection=collection)
        result = payload.get("result")
        if payload.get("status") != "ok" or not isinstance(result, dict):
            raise self._malformed()
        return result

    def inspect(self) -> CollectionInspection:
        return inspect_collection(self, self._config.collection, self._config.expected)


__all__ = [
    "APPROVED_DENSE_MODEL",
    "CollectionInspection",
    "QdrantConfig",
    "QdrantReadOnlyClient",
    "ReadOnlyViolation",
    "inspect_collection",
    "require_ready",
]
