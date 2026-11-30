"""Read-only Qdrant adapter: configuration, GET-only traffic, inspection and error translation."""

from __future__ import annotations

import ssl
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError
from cii.platform.vectorstore.base import VectorStoreInspector
from cii.platform.vectorstore.qdrant import (
    QdrantConfig,
    QdrantReadOnlyClient,
    ReadOnlyViolation,
    require_ready,
)
from tests.fakes.qdrant_http import UPSTREAM_SECRET_BODY, fixture_server, qdrant_config
from tests.helpers import BASE_ENV, QDRANT_TEST_KEY, load_qdrant_fixture

Handler = Callable[[httpx.Request], httpx.Response]


def make_client(handler: Handler, **overrides: Any) -> QdrantReadOnlyClient:
    return QdrantReadOnlyClient(qdrant_config(**overrides), transport=httpx.MockTransport(handler))


# --- configuration -----------------------------------------------------------------------


def _settings(**env: str) -> Settings:
    return Settings.from_env({
        **BASE_ENV,
        "CII_QDRANT_URL": "https://cluster.example.test:6333",
        "CII_QDRANT_API_KEY": QDRANT_TEST_KEY,
        **env,
    })


def test_config_from_settings_uses_the_approved_spec_and_hides_the_key() -> None:
    config = QdrantConfig.from_settings(_settings(CII_QDRANT_TIMEOUT_SECONDS="7"))
    assert config.collection == "cii_dev_v1"
    assert config.timeout_s == 7.0
    assert config.expected.dense_dimensions == 384
    assert QDRANT_TEST_KEY not in repr(config)


def test_config_requires_url_and_key() -> None:
    with pytest.raises(ConfigurationError, match="CII_QDRANT_URL, CII_QDRANT_API_KEY"):
        QdrantConfig.from_settings(Settings.from_env(BASE_ENV))


@pytest.mark.parametrize(
    ("env", "name"),
    [
        ({"CII_QDRANT_DENSE_DIMENSIONS": "768"}, "CII_QDRANT_DENSE_DIMENSIONS"),
        ({"CII_QDRANT_DENSE_VECTOR_NAME": "vec"}, "CII_QDRANT_DENSE_VECTOR_NAME"),
        ({"CII_QDRANT_DENSE_MODEL": "other/model"}, "CII_QDRANT_DENSE_MODEL"),
        ({"CII_QDRANT_LEXICAL_MODE": "qdrant_sparse_idf"}, "CII_QDRANT_LEXICAL_MODE"),
    ],
)
def test_settings_that_deviate_from_spec_v1_0_1_are_rejected(env: dict, name: str) -> None:
    with pytest.raises(ConfigurationError, match=name):
        QdrantConfig.from_settings(_settings(**env))


@pytest.mark.parametrize(
    "overrides",
    [{"url": "http://cluster.example.test"}, {"api_key": " "}, {"collection": ""},
     {"timeout_s": 0}, {"timeout_s": 120}],
)
def test_config_rejects_invalid_values(overrides: dict) -> None:
    with pytest.raises(ConfigurationError):
        qdrant_config(**overrides)


def test_client_verifies_tls_with_the_system_trust_store_and_makes_no_request() -> None:
    client = QdrantReadOnlyClient(qdrant_config())
    try:
        context = client._http._transport._pool._ssl_context  # pinned httpx/httpcore internals
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        assert client._http.follow_redirects is False
        assert QDRANT_TEST_KEY not in repr(client)
    finally:
        client.close()


# --- read-only inspection ----------------------------------------------------------------


def test_inspection_of_a_compliant_collection_uses_only_authenticated_gets() -> None:
    handler, seen = fixture_server()
    client = make_client(handler)
    assert isinstance(client, VectorStoreInspector)
    inspection = client.inspect()
    assert inspection.ok
    assert inspection.server_version == "1.20.2"
    assert inspection.warnings == ()
    assert [request.method for request in seen] == ["GET", "GET"]
    assert [request.url.path for request in seen] == ["/", "/collections/cii_dev_v1"]
    assert all(request.headers["api-key"] == QDRANT_TEST_KEY for request in seen)
    assert require_ready(inspection) is inspection


def test_a_conforming_collection_name_is_one_path_segment() -> None:
    handler, seen = fixture_server()
    make_client(handler).collection_info("cii_prod_c2_v1_e1")
    assert seen[0].url.raw_path == b"/collections/cii_prod_c2_v1_e1"


@pytest.mark.parametrize("name", ["odd/name ../x", "..", ".", "%2e%2e", "cii_dev/../x", ""])
def test_a_non_conforming_collection_name_is_refused_before_any_request(name: str) -> None:
    handler, seen = fixture_server()
    with pytest.raises(ConfigurationError):
        make_client(handler).collection_info(name)
    assert seen == []


def test_old_server_version_fails_the_inspection() -> None:
    handler, _ = fixture_server(root={"title": "qdrant", "version": "1.19.4"})
    inspection = make_client(handler).inspect()
    assert not inspection.ok
    assert inspection.failures[0] == "Qdrant server version must be 1.20.0 or later"


def test_schema_mismatch_raises_index_not_ready_with_the_failures() -> None:
    collection = load_qdrant_fixture("synthetic_collection_cii_dev_v1_rest.json")
    collection["result"]["payload_schema"].pop("chunk_id")
    handler, _ = fixture_server(collection=collection)
    inspection = make_client(handler).inspect()
    with pytest.raises(IndexingError) as caught:
        require_ready(inspection)
    assert caught.value.code is ErrorCode.INDEX_NOT_READY
    assert "required keyword index is missing: chunk_id" in caught.value.details["failures"]
    # The message must not present spec v1.0.1 as the approved collection contract (AMB-08).
    message = caught.value.user_message
    assert "spec v1.0.1" in message and "temporary" in message and "AMB-08" in message
    assert "approved" not in message


def test_non_get_requests_are_refused_before_reaching_the_transport() -> None:
    handler, seen = fixture_server()
    client = make_client(handler)
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ReadOnlyViolation):
            client._http.request(method, "/collections/cii_dev_v1")
    assert seen == []
    public = {name for name in dir(QdrantReadOnlyClient) if not name.startswith("_")}
    assert public == {"close", "collection_info", "collections_inventory", "inspect", "server_version"}  # all GET-only


# --- failures ----------------------------------------------------------------------------


def _raising(exc: Exception) -> Handler:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def _tls(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("handshake") from ssl.SSLCertVerificationError("verify failed")


COLLECTION_PATH = "/collections/cii_dev_v1"

FAILURES = [
    ("auth_401", fixture_server(status={"/": 401})[0], "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, False, "authentication"),
    ("auth_403", fixture_server(status={COLLECTION_PATH: 403})[0], "collection_info",
     ErrorCode.QDRANT_UNAVAILABLE, False, "authentication"),
    ("collection_missing", fixture_server(status={COLLECTION_PATH: 404})[0], "collection_info",
     ErrorCode.INDEX_NOT_READY, False, "collection_missing"),
    ("root_404", fixture_server(status={"/": 404})[0], "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, False, "unexpected_status"),
    ("rate_limited", fixture_server(status={"/": 429})[0], "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, True, "rate_limited"),
    ("server_error", fixture_server(status={COLLECTION_PATH: 503})[0], "collection_info",
     ErrorCode.QDRANT_UNAVAILABLE, True, "unavailable"),
    ("timeout", _raising(httpx.ReadTimeout("t")), "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, True, "timeout"),
    ("connection", _raising(httpx.ConnectError("refused")), "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, True, "connection"),
    ("tls", _tls, "server_version", ErrorCode.QDRANT_UNAVAILABLE, False, "tls"),
    ("not_json", lambda _r: httpx.Response(200, text=UPSTREAM_SECRET_BODY), "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, False, "malformed_response"),
    ("root_without_version", fixture_server(root={"title": "qdrant"})[0], "server_version",
     ErrorCode.QDRANT_UNAVAILABLE, False, "malformed_response"),
    ("status_not_ok", fixture_server(collection={"status": "error", "result": {}})[0],
     "collection_info", ErrorCode.QDRANT_UNAVAILABLE, False, "malformed_response"),
    ("result_not_object", fixture_server(collection={"status": "ok", "result": []})[0],
     "collection_info", ErrorCode.QDRANT_UNAVAILABLE, False, "malformed_response"),
]


@pytest.mark.parametrize(
    ("case", "handler", "method", "code", "retryable", "failure"),
    FAILURES,
    ids=[case[0] for case in FAILURES],
)
def test_failures_are_translated_and_sanitized(
    case: str, handler: Handler, method: str, code: ErrorCode, retryable: bool, failure: str
) -> None:
    client = make_client(handler)
    call = client.server_version if method == "server_version" else (
        lambda: client.collection_info("cii_dev_v1")
    )
    with pytest.raises(IndexingError) as caught:
        call()
    error = caught.value
    assert (error.code, error.retryable, error.details["failure"]) == (code, retryable, failure)
    rendered = f"{error} {error!r} {error.to_payload().model_dump_json()}"
    assert QDRANT_TEST_KEY not in rendered
    assert UPSTREAM_SECRET_BODY not in rendered
    assert error.__cause__ is None and error.__context__ is None


def test_collections_inventory_reads_counts_with_gets_only() -> None:
    """Capstone capacity gate: the bootstrap preflight reports Qdrant usage without any write."""
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        if request.url.path == "/collections":
            names = [{"name": "cii_prod_c2_v1_e1"}, {"name": "other"}, {"name": "cii_prod_c2_v1_e2"}]
            return httpx.Response(200, json={"result": {"collections": names}})
        name = request.url.path.rsplit("/", 1)[1]
        points = {"cii_prod_c2_v1_e1": 3734, "cii_prod_c2_v1_e2": 17300}[name]
        return httpx.Response(
            200,
            json={"result": {"status": "green", "points_count": points, "indexed_vectors_count": 0, "segments_count": 2}},
        )

    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(handler))
    inventory = client.collections_inventory("cii_")
    assert [(c["name"], c["points_count"]) for c in inventory] == [
        ("cii_prod_c2_v1_e1", 3734),
        ("cii_prod_c2_v1_e2", 17300),
    ]
    assert set(methods) == {"GET"}
