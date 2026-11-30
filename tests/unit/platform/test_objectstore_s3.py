"""``S3ObjectStore`` (Supabase Storage through its S3-compatible API), fully offline.

Every exchange goes through ``httpx.MockTransport``: either the SigV4-verifying in-memory service
of ``tests/fakes/s3_http.py`` or a canned handler for one failure. No test reaches a network.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import logging
import ssl
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode, StorageCodec
from cii.contracts.errors import StorageError
from cii.contracts.storage import PutResult
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.codec import gzip_deterministic
from cii.platform.objectstore.keys import content_address_key
from cii.platform.objectstore.s3 import S3ObjectStore, S3ObjectStoreConfig, S3RequestRefused
from tests.fakes.s3_http import (
    FIXED_NOW,
    S3_TEST_ACCESS_KEY_ID,
    S3_TEST_BUCKET,
    S3_TEST_ENDPOINT,
    S3_TEST_SECRET_KEY,
    UPSTREAM_SECRET_BODY,
    FakeS3Service,
    error_response,
    fixed_clock,
    s3_config,
)

Handler = Callable[[httpx.Request], httpx.Response]

ORIGINAL = b"<html>synthetic filing text, not SEC data</html>" * 20
SHA = hashlib.sha256(ORIGINAL).hexdigest()
GZ_BYTES = gzip_deterministic(ORIGINAL)
GZ_KEY = content_address_key(SHA, StorageCodec.gzip)
ID_KEY = content_address_key(SHA, StorageCodec.identity)
# The same original content in a different, equally valid gzip encoding (different stored size).
OTHER_GZ_BYTES = gzip.compress(ORIGINAL, 1, mtime=0)
assert len(OTHER_GZ_BYTES) != len(GZ_BYTES)

BUCKET_URL = f"{S3_TEST_ENDPOINT}/{S3_TEST_BUCKET}"
BUCKET_PATH = f"/storage/v1/s3/{S3_TEST_BUCKET}"
SECRETS = (S3_TEST_SECRET_KEY, S3_TEST_ACCESS_KEY_ID)
NEVER_RENDERED = (*SECRETS, UPSTREAM_SECRET_BODY, "Signature=", "AWS4-HMAC-SHA256", "Credential=")


def make_store(
    service: FakeS3Service | None = None, *, handler: Handler | None = None, **config: Any
) -> S3ObjectStore:
    transport = httpx.MockTransport(handler) if handler is not None else (
        service or FakeS3Service()
    ).transport()
    return S3ObjectStore(s3_config(**config), transport=transport, clock=fixed_clock)


def _put(
    store: S3ObjectStore, key: str, data: bytes, codec: StorageCodec, **kwargs: str
) -> PutResult:
    content_type = kwargs.get("content_type", "text/html")
    return store.put(key, io.BytesIO(data), content_type=content_type, codec=codec)


def _other_key(index: int) -> tuple[str, bytes]:
    data = f"other synthetic bytes {index}".encode()
    return content_address_key(hashlib.sha256(data).hexdigest(), StorageCodec.identity), data


def _assert_sanitized(
    error: StorageError, code: ErrorCode, retryable: bool, failure: str,
    http_status: int | None = None,
) -> None:
    assert (error.code, error.retryable, error.details["failure"]) == (code, retryable, failure)
    expected: dict[str, Any] = {"component": "object_store", "provider": "s3", "failure": failure}
    if http_status is not None:
        expected["http_status"] = http_status
    assert error.details == expected
    rendered = f"{error} {error!r} {error.to_payload().model_dump_json()}"
    for hidden in NEVER_RENDERED:
        assert hidden not in rendered
    assert error.__cause__ is None and error.__context__ is None


# --- configuration -------------------------------------------------------------------------


def test_config_hides_both_credentials_in_repr() -> None:
    config = s3_config()
    rendered = f"{config!r} {config}"
    for secret in SECRETS:
        assert secret not in rendered
    assert "bucket='cii-test-artifacts'" in rendered and "region='us-east-1'" in rendered
    assert (config.timeout_s, config.connect_timeout_s) == (5.0, 2.0)
    assert config.max_object_bytes == 256 * 1024 * 1024


def test_config_defaults() -> None:
    config = S3ObjectStoreConfig(
        endpoint_url=S3_TEST_ENDPOINT, region="us-east-1", bucket="cii-dev-artifacts",
        access_key_id=S3_TEST_ACCESS_KEY_ID, secret_access_key=S3_TEST_SECRET_KEY,
    )
    assert (config.timeout_s, config.connect_timeout_s) == (60.0, 10.0)
    assert config.max_original_bytes == 1024**3 and config.max_list_pages == 10_000


CANARY = "s3-config-canary-DO-NOT-ECHO"


@pytest.mark.parametrize(
    "overrides",
    [
        {"endpoint_url": "http://project.example.test/storage/v1/s3"},
        {"endpoint_url": "project.example.test/storage/v1/s3"},
        {"endpoint_url": f"https://user:{CANARY}@project.example.test/storage/v1/s3"},
        {"endpoint_url": f"https://project.example.test/storage/v1/s3?token={CANARY}"},
        {"endpoint_url": "https://project.example.test/storage/v1/s3#fragment"},
        {"endpoint_url": "https://[::1]/storage/v1/s3"},
        {"endpoint_url": "https://пример.example.test/storage/v1/s3"},
        {"endpoint_url": "https://project_ref.example.test/storage/v1/s3"},
        {"endpoint_url": "https://project.example.test/storage/../s3"},
        {"endpoint_url": "https://project.example.test/storage/./s3"},
        {"endpoint_url": "https://project.example.test/storage//s3"},
        {"endpoint_url": "https://project.example.test/storage/%2e%2e/s3"},
        {"endpoint_url": "https://project.example.test/storage/v1/s 3"},
        {"endpoint_url": "https://project.example.test:notaport/s3"},
        {"region": ""}, {"region": "US-EAST-1"}, {"region": "us east"}, {"region": "us/east"},
        {"bucket": "ab"}, {"bucket": "Upper-Case"}, {"bucket": "a" * 64}, {"bucket": "a..b"},
        {"bucket": ".leading"}, {"bucket": "trailing-"}, {"bucket": "with/slash"},
        {"bucket": "with space"}, {"bucket": "under_score"},
        {"access_key_id": ""}, {"access_key_id": "ab"}, {"access_key_id": f"{CANARY} space"},
        {"access_key_id": f"{CANARY}/slash"}, {"access_key_id": f"{CANARY},comma"},
        {"access_key_id": f"{CANARY}\u200b"}, {"access_key_id": f"{CANARY}\n"},
        {"secret_access_key": ""}, {"secret_access_key": "   "},
        {"secret_access_key": f"{CANARY} space"}, {"secret_access_key": f"{CANARY}\u200b"},
        {"secret_access_key": f"{CANARY}\r\n"}, {"secret_access_key": "ключ"},
        {"timeout_s": 0}, {"timeout_s": -1}, {"timeout_s": 120.5}, {"timeout_s": float("nan")},
        {"connect_timeout_s": 0}, {"connect_timeout_s": 61},
        {"max_object_bytes": 0}, {"max_object_bytes": 5 * 1024**3 + 1}, {"max_object_bytes": True},
        {"max_object_bytes": 1.5}, {"max_original_bytes": 0},
        {"max_list_pages": 0}, {"max_list_pages": 1_000_001},
    ],
)
def test_config_rejects_invalid_values_without_echoing_them(overrides: dict[str, Any]) -> None:
    with pytest.raises(ConfigurationError) as caught:
        s3_config(**overrides)
    assert CANARY not in str(caught.value)
    for secret in SECRETS:
        assert secret not in str(caught.value)


@pytest.mark.parametrize(
    ("endpoint", "service_path", "host"),
    [
        ("https://project-ref.storage.example.test/storage/v1/s3", "/storage/v1/s3",
         "project-ref.storage.example.test"),
        ("https://project-ref.storage.example.test/storage/v1/s3/", "/storage/v1/s3",
         "project-ref.storage.example.test"),
        ("https://S3.Example.Test", "", "s3.example.test"),
        ("https://s3.example.test:443/", "", "s3.example.test"),
        ("https://s3.example.test:8443/prefix", "/prefix", "s3.example.test:8443"),
    ],
)
def test_endpoint_path_prefix_and_port_are_part_of_every_signed_request(
    endpoint: str, service_path: str, host: str
) -> None:
    service = FakeS3Service(endpoint_path=service_path)
    with make_store(service, endpoint_url=endpoint) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        assert store.get(GZ_KEY).read() == GZ_BYTES
        assert list(store.iter_keys("")) == [GZ_KEY]
    assert service.rejected_signatures == 0
    assert {request.headers["host"] for request in service.requests} == {host}
    object_paths = {r.url.path for r in service.requests if r.method != "GET" or not r.url.query}
    assert object_paths == {f"{service_path}/{S3_TEST_BUCKET}/{GZ_KEY}"}


def test_client_is_hardened_and_ignores_ambient_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://ambient-proxy.invalid:3128")
    store = S3ObjectStore(s3_config())  # real transport; no request is made
    try:
        http: Any = store._http
        context = http._transport._pool._ssl_context  # pinned httpx/httpcore internals
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        assert context.minimum_version == ssl.TLSVersion.TLSv1_2
        assert http.trust_env is False
        assert http._mounts == {}  # no proxy transport was mounted from the environment
        assert http.follow_redirects is False
        assert http.timeout == httpx.Timeout(5.0, connect=2.0)
        for secret in SECRETS:
            assert secret not in f"{store!r} {store}"
        assert repr(store) == (
            f"S3ObjectStore(endpoint_url='{S3_TEST_ENDPOINT}', region='us-east-1', "
            f"bucket='{S3_TEST_BUCKET}')"
        )
    finally:
        store.close()


def test_ambient_aws_environment_is_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    canaries = {
        "AWS_ACCESS_KEY_ID": "AMBIENT-ACCESS-KEY-CANARY",
        "AWS_SECRET_ACCESS_KEY": "ambient-secret-canary",
        "AWS_SESSION_TOKEN": "ambient-session-token-canary",
        "AWS_PROFILE": "ambient-profile-canary",
        "AWS_ENDPOINT_URL": "https://ambient-endpoint.invalid",
        "AWS_DEFAULT_REGION": "ambient-region-1",
    }
    for name, value in canaries.items():
        monkeypatch.setenv(name, value)
    service = FakeS3Service()
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        store.get(GZ_KEY)
    assert service.rejected_signatures == 0  # signed with the configured credentials
    for request in service.requests:
        wire = f"{request.url} {dict(request.headers)}"
        assert not any(value in wire for value in canaries.values())
        assert "x-amz-security-token" not in request.headers
        assert request.url.host == "project-ref.storage.example.test"


def test_public_surface_has_no_bucket_acl_or_presign_operation() -> None:
    public = {name for name in dir(S3ObjectStore) if not name.startswith("_")}
    assert public == {"close", "delete", "get", "head", "iter_keys", "put", "storage_uri"}
    with make_store() as store:
        assert isinstance(store, ObjectStore)
        assert store.storage_uri(GZ_KEY) == f"s3://{S3_TEST_BUCKET}/{GZ_KEY}"
        with pytest.raises(StorageError):
            store.storage_uri("../other")


# --- put protocol --------------------------------------------------------------------------


def test_put_is_head_then_conditional_put_then_verifying_head() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        result = _put(
            store, GZ_KEY, GZ_BYTES, StorageCodec.gzip, content_type="text/html; charset=utf-8"
        )
    assert (result.key, result.existed, result.stored_byte_size, result.codec) == (
        GZ_KEY, False, len(GZ_BYTES), StorageCodec.gzip,
    )
    assert service.methods() == ["HEAD", "PUT", "HEAD"]
    assert service.rejected_signatures == 0
    assert {request.url.raw_path for request in service.requests} == {
        f"{BUCKET_PATH}/{GZ_KEY}".encode()
    }
    put = service.requests[1]
    assert put.headers["if-none-match"] == "*"
    assert put.headers["content-type"] == "text/html; charset=utf-8"
    assert put.headers["content-length"] == str(len(GZ_BYTES))
    assert put.headers["x-amz-content-sha256"] == hashlib.sha256(GZ_BYTES).hexdigest()
    assert put.headers["x-amz-meta-cii-codec"] == "gzip"
    assert put.headers["x-amz-meta-cii-sha256"] == SHA  # digest of the ORIGINAL bytes
    assert "content-encoding" not in put.headers  # gzip is a storage codec, not a transfer coding
    assert (
        "SignedHeaders=content-type;host;if-none-match;x-amz-content-sha256;x-amz-date;"
        "x-amz-meta-cii-codec;x-amz-meta-cii-sha256,"
    ) in put.headers["authorization"]
    for request in service.requests:
        assert request.headers["accept-encoding"] == "identity"
        assert request.headers["x-amz-date"] == FIXED_NOW.strftime("%Y%m%dT%H%M%SZ")
        assert request.headers["user-agent"].startswith("cii/")
    stored = service.objects[GZ_KEY]
    assert stored.body == GZ_BYTES and stored.content_type == "text/html; charset=utf-8"


def test_round_trip_returns_the_stored_bytes_and_metadata() -> None:
    with make_store() as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity, content_type="application/pdf")
        meta = store.head(GZ_KEY)
        assert meta is not None
        assert (meta.key, meta.stored_byte_size, meta.content_type) == (
            GZ_KEY, len(GZ_BYTES), "text/html",
        )
        assert store.get(GZ_KEY).read() == GZ_BYTES  # stored (compressed) bytes, undecoded
        assert gzip.decompress(store.get(GZ_KEY).read()) == ORIGINAL
        plain = store.head(ID_KEY)
        assert plain is not None and plain.content_type == "application/pdf"
        assert store.get(ID_KEY).read() == ORIGINAL


def test_an_empty_object_is_stored_with_an_explicit_zero_content_length() -> None:
    service = FakeS3Service()
    key = content_address_key(hashlib.sha256(b"").hexdigest(), StorageCodec.identity)
    with make_store(service) as store:
        result = _put(
            store, key, b"", StorageCodec.identity, content_type="application/octet-stream"
        )
        assert result.stored_byte_size == 0 and result.existed is False
        assert store.get(key).read() == b""
    assert service.requests[1].headers["content-length"] == "0"


@pytest.mark.parametrize(
    ("key", "data", "codec", "content_type", "code", "failure"),
    [
        (ID_KEY, ORIGINAL + b"tampered", StorageCodec.identity, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, gzip_deterministic(ORIGINAL + b"tampered"), StorageCodec.gzip, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        # The digest is over the ORIGINAL bytes: gzip bytes under an identity key do not match.
        (ID_KEY, GZ_BYTES, StorageCodec.identity, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "content_hash_mismatch"),
        (GZ_KEY, ORIGINAL, StorageCodec.gzip, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (GZ_KEY, GZ_BYTES[:-2], StorageCodec.gzip, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (GZ_KEY, GZ_BYTES + GZ_BYTES, StorageCodec.gzip, "text/html",
         ErrorCode.STORE_HASH_MISMATCH, "invalid_gzip"),
        (ID_KEY, ORIGINAL, StorageCodec.gzip, "text/html",
         ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        (GZ_KEY, GZ_BYTES, StorageCodec.identity, "text/html",
         ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        (f"../{ID_KEY}", ORIGINAL, StorageCodec.identity, "text/html",
         ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        ("raw/0000029915/doc.htm", ORIGINAL, StorageCodec.identity, "text/html",
         ErrorCode.STORE_WRITE_FAILED, "invalid_key"),
        (ID_KEY, ORIGINAL, StorageCodec.identity, "text/html\r\nx-amz-acl: public-read",
         ErrorCode.STORE_WRITE_FAILED, "invalid_content_type"),
        (ID_KEY, ORIGINAL, StorageCodec.identity, "", ErrorCode.STORE_WRITE_FAILED,
         "invalid_content_type"),
    ],
)
def test_invalid_puts_are_rejected_before_any_request_is_sent(
    key: str, data: bytes, codec: StorageCodec, content_type: str, code: ErrorCode, failure: str
) -> None:
    service = FakeS3Service()
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, key, data, codec, content_type=content_type)
    _assert_sanitized(caught.value, code, False, failure)
    assert service.requests == [] and service.objects == {}


def test_oversized_and_unverifiable_sources_are_rejected_before_any_request() -> None:
    service = FakeS3Service()
    with (
        make_store(service, max_object_bytes=len(ORIGINAL) - 1) as store,
        pytest.raises(StorageError) as caught,
    ):
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    _assert_sanitized(caught.value, ErrorCode.STORE_WRITE_FAILED, False, "object_too_large")

    zeros = bytes(8 * 1024 * 1024)
    bomb_key = content_address_key(hashlib.sha256(zeros).hexdigest(), StorageCodec.gzip)
    with (
        make_store(service, max_original_bytes=1024 * 1024) as store,
        pytest.raises(StorageError) as caught,
    ):
        _put(store, bomb_key, gzip_deterministic(zeros), StorageCodec.gzip)
    _assert_sanitized(caught.value, ErrorCode.STORE_WRITE_FAILED, False, "decompressed_too_large")
    assert service.requests == []


def test_re_put_of_an_existing_object_is_a_no_op_without_any_write() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        again = _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip, content_type="text/plain")
    assert again.existed is True and again.stored_byte_size == len(GZ_BYTES)
    assert service.methods() == ["HEAD", "PUT", "HEAD", "HEAD"]  # the second put only looked
    assert service.objects[GZ_KEY].content_type == "text/html"
    assert service.overwrites == 0 and service.unconditional_puts == 0


def test_an_existing_key_with_a_different_stored_size_is_a_hash_mismatch_and_no_write() -> None:
    service = FakeS3Service()
    service.seed(GZ_KEY, OTHER_GZ_BYTES)
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(caught.value, ErrorCode.STORE_HASH_MISMATCH, False, "size_mismatch")
    assert service.methods() == ["HEAD"]
    assert service.objects[GZ_KEY].body == OTHER_GZ_BYTES


def _another_writer_wins(winner_bytes: bytes) -> Callable[[FakeS3Service, httpx.Request], None]:
    """Create the object between this writer's HEAD and its conditional PUT."""

    def intercept(service: FakeS3Service, request: httpx.Request) -> None:
        if request.method == "PUT":
            service.seed(request.url.path.split(f"/{S3_TEST_BUCKET}/", 1)[1], winner_bytes)

    return intercept


def test_a_lost_create_race_is_reported_as_existing_and_never_overwrites() -> None:
    winner = bytes(len(GZ_BYTES))  # same size, recognisably the other writer's bytes
    service = FakeS3Service(intercept=_another_writer_wins(winner))
    with make_store(service) as store:
        result = _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    assert result.existed is True and result.stored_byte_size == len(GZ_BYTES)
    assert service.methods() == ["HEAD", "PUT", "HEAD"]  # 404, 412 Precondition Failed, 200
    assert service.objects[GZ_KEY].body == winner
    assert service.overwrites == 0 and service.unconditional_puts == 0


def test_a_lost_create_race_with_a_different_size_is_a_hash_mismatch() -> None:
    service = FakeS3Service(intercept=_another_writer_wins(OTHER_GZ_BYTES))
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(caught.value, ErrorCode.STORE_HASH_MISMATCH, False, "size_mismatch")
    assert service.objects[GZ_KEY].body == OTHER_GZ_BYTES
    assert service.overwrites == 0


@pytest.mark.parametrize("status", [409, 412])
def test_a_conflict_without_a_visible_object_is_retryable(status: int) -> None:
    def intercept(_service: FakeS3Service, request: httpx.Request) -> httpx.Response | None:
        if request.method != "PUT":
            return None
        return error_response(status, "ConditionalRequestConflict")

    service = FakeS3Service(intercept=intercept)
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(
        caught.value, ErrorCode.STORE_WRITE_FAILED, True, "conditional_write_conflict", status
    )
    assert service.objects == {}


def test_every_put_is_conditional_even_if_the_server_would_ignore_the_precondition() -> None:
    # A server that does not implement If-None-Match would let a racing PUT through. The adapter
    # cannot detect that, but it never sends an unconditional PUT, and the key is a content
    # address, so both writers hold the same original content.
    service = FakeS3Service(
        enforce_if_none_match=False, intercept=_another_writer_wins(GZ_BYTES)
    )
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    puts = [request for request in service.requests if request.method == "PUT"]
    assert len(puts) == 2 and all(request.headers["if-none-match"] == "*" for request in puts)
    assert service.unconditional_puts == 0
    assert gzip.decompress(service.objects[GZ_KEY].body) == ORIGINAL


def test_a_stored_size_that_differs_after_the_write_is_a_hash_mismatch() -> None:
    heads = iter(range(10))

    def intercept(service: FakeS3Service, request: httpx.Request) -> None:
        if request.method == "HEAD" and next(heads) == 1:
            service.seed(GZ_KEY, GZ_BYTES[:-5])  # what the store holds is not what was sent

    service = FakeS3Service(intercept=intercept)
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(caught.value, ErrorCode.STORE_HASH_MISMATCH, False, "stored_size_mismatch")
    assert service.methods() == ["HEAD", "PUT", "HEAD"]


def test_an_accepted_write_that_is_not_visible_is_retryable() -> None:
    def intercept(_service: FakeS3Service, request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(200) if request.method == "PUT" else None  # accepted, not stored

    service = FakeS3Service(intercept=intercept)
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(caught.value, ErrorCode.STORE_WRITE_FAILED, True, "write_not_visible")


PUT_FAILURES = [
    (401, ErrorCode.STORE_WRITE_FAILED, False, "authentication"),
    (403, ErrorCode.STORE_WRITE_FAILED, False, "authentication"),
    (404, ErrorCode.STORE_WRITE_FAILED, False, "bucket_missing"),
    (408, ErrorCode.STORE_WRITE_FAILED, True, "request_timeout"),
    (429, ErrorCode.STORE_WRITE_FAILED, True, "rate_limited"),
    (500, ErrorCode.STORE_WRITE_FAILED, True, "unavailable"),
    (503, ErrorCode.STORE_WRITE_FAILED, True, "unavailable"),
    (307, ErrorCode.STORE_WRITE_FAILED, False, "redirect_refused"),
    (400, ErrorCode.STORE_WRITE_FAILED, False, "unexpected_status"),
    (411, ErrorCode.STORE_WRITE_FAILED, False, "unexpected_status"),
]


@pytest.mark.parametrize(("status", "code", "retryable", "failure"), PUT_FAILURES)
def test_a_failed_put_request_is_translated_and_leaves_nothing_behind(
    status: int, code: ErrorCode, retryable: bool, failure: str
) -> None:
    def intercept(_service: FakeS3Service, request: httpx.Request) -> httpx.Response | None:
        if request.method != "PUT":
            return None
        return httpx.Response(
            status, text=UPSTREAM_SECRET_BODY, headers={"Location": "https://elsewhere.invalid/"}
        )

    service = FakeS3Service(intercept=intercept)
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
    _assert_sanitized(caught.value, code, retryable, failure, status)
    assert service.methods() == ["HEAD", "PUT"] and service.objects == {}


# --- get, head, delete ---------------------------------------------------------------------


def test_missing_objects() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        assert store.head(ID_KEY) is None
        with pytest.raises(StorageError) as caught:
            store.get(ID_KEY)
        _assert_sanitized(caught.value, ErrorCode.STORE_NOT_FOUND, False, "not_found", 404)
        store.delete(ID_KEY)  # deleting a missing object is not an error
    assert service.methods() == ["HEAD", "GET", "DELETE"]


def test_a_missing_bucket_is_not_reported_as_a_missing_object() -> None:
    service = FakeS3Service(bucket="some-other-bucket")
    with (
        make_store(service) as store,
        pytest.raises(StorageError) as caught,
    ):
        store.get(ID_KEY)
        _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "bucket_missing", 404)
        with pytest.raises(StorageError) as caught:
            store.delete(ID_KEY)
        _assert_sanitized(caught.value, ErrorCode.STORE_WRITE_FAILED, False, "bucket_missing", 404)
        with pytest.raises(StorageError) as caught:
            list(store.iter_keys(""))
        _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "bucket_missing", 404)
        with pytest.raises(StorageError) as caught:
            _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        _assert_sanitized(caught.value, ErrorCode.STORE_WRITE_FAILED, False, "bucket_missing", 404)


def test_delete_is_idempotent_and_removes_only_the_named_object() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        store.delete(ID_KEY)
        store.delete(ID_KEY)
        assert store.head(ID_KEY) is None and store.head(GZ_KEY) is not None
    assert list(service.objects) == [GZ_KEY]


def test_delete_treats_a_404_for_the_key_as_success() -> None:
    with make_store(handler=lambda _r: error_response(404, "NoSuchKey")) as store:
        store.delete(ID_KEY)
    with make_store(handler=lambda _r: httpx.Response(404, text=UPSTREAM_SECRET_BODY)) as store:
        store.delete(ID_KEY)


@pytest.mark.parametrize(
    "key",
    ["../outside", f"../{ID_KEY}", f"blobs/sha256/{SHA[:2]}/../{SHA}", f"/{ID_KEY}",
     f"blobs/sha256/zz/{SHA}", ID_KEY + "?acl", ID_KEY + "/x", "raw/doc.htm", ""],
)
def test_keys_that_are_not_content_addresses_are_refused_before_any_request(key: str) -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        for call, code in [
            (lambda: store.get(key), ErrorCode.STORE_READ_FAILED),
            (lambda: store.head(key), ErrorCode.STORE_READ_FAILED),
            (lambda: store.delete(key), ErrorCode.STORE_WRITE_FAILED),
        ]:
            with pytest.raises(StorageError) as caught:
                call()
            _assert_sanitized(caught.value, code, False, "invalid_key")
    assert service.requests == []


class _RecordingStream(httpx.SyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.delivered = 0

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._chunks:
            self.delivered += 1
            yield chunk


def test_an_object_with_a_larger_declared_length_is_refused_before_reading() -> None:
    stream = _RecordingStream([b"x" * 1024] * 8)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Length": "8192"}, stream=stream)

    with (
        make_store(handler=handler, max_object_bytes=4096) as store,
        pytest.raises(StorageError) as caught,
    ):
        store.get(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "object_too_large")
    assert stream.delivered == 0


def test_an_object_without_a_declared_length_is_cut_off_while_streaming() -> None:
    stream = _RecordingStream([b"x" * 1024] * 64)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Transfer-Encoding": "chunked"}, stream=stream)

    with (
        make_store(handler=handler, max_object_bytes=4096) as store,
        pytest.raises(StorageError) as caught,
    ):
        store.get(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "object_too_large")
    assert stream.delivered == 5  # stopped at the first chunk past the limit, not at the end


def test_an_object_of_exactly_the_maximum_size_is_returned() -> None:
    service = FakeS3Service()
    service.seed(ID_KEY, ORIGINAL)
    with make_store(service, max_object_bytes=len(ORIGINAL)) as store:
        assert store.get(ID_KEY).read() == ORIGINAL
    with (
        make_store(service, max_object_bytes=len(ORIGINAL) - 1) as store,
        pytest.raises(StorageError) as caught,
    ):
        store.get(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "object_too_large")


def test_a_truncated_object_body_is_a_retryable_failure_not_a_short_object() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"Content-Length": "100"}, stream=_RecordingStream([b"x" * 40])
        )

    with make_store(handler=handler) as store, pytest.raises(StorageError) as caught:
        store.get(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, True, "connection")


def test_an_encoded_response_is_refused_so_get_never_returns_decoded_bytes() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=GZ_BYTES, headers={"Content-Encoding": "gzip"})

    with make_store(handler=handler) as store, pytest.raises(StorageError) as caught:
        store.get(GZ_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "content_encoding_refused")


def test_head_reports_the_declared_size_of_objects_larger_than_the_read_limit() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"Content-Length": str(3 * 1024**3), "Content-Type": "application/zip"}
        )

    with make_store(handler=handler, max_object_bytes=1024) as store:
        meta = store.head(ID_KEY)
    assert meta is not None
    assert (meta.stored_byte_size, meta.content_type) == (3 * 1024**3, "application/zip")


@pytest.mark.parametrize(
    "headers",
    [{}, {"Content-Length": "not-a-number"}, {"Content-Length": "-5"}, {"Content-Length": ""}],
)
def test_head_without_a_usable_content_length_is_malformed(headers: dict[str, str]) -> None:
    with (
        make_store(handler=lambda _r: httpx.Response(200, headers=headers)) as store,
        pytest.raises(StorageError) as caught,
    ):
        store.head(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "malformed_response")


def test_head_without_a_content_type_reports_none() -> None:
    service = FakeS3Service()
    service.seed(ID_KEY, ORIGINAL, content_type=None)
    with make_store(service) as store:
        meta = store.head(ID_KEY)
    assert meta is not None and meta.content_type is None


# --- listing -------------------------------------------------------------------------------


def test_iter_keys_follows_continuation_tokens_across_pages() -> None:
    service = FakeS3Service(page_size=2)
    keys = [GZ_KEY, ID_KEY]
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        for index in range(5):
            key, data = _other_key(index)
            _put(store, key, data, StorageCodec.identity, content_type="application/octet-stream")
            keys.append(key)
        service.requests.clear()
        assert list(store.iter_keys("")) == sorted(keys)
        listings = [dict(request.url.params) for request in service.requests]
        assert len(listings) == 4  # 7 keys, 2 per page
        assert service.rejected_signatures == 0  # tokens with "+/= " were encoded and signed
        assert all(request.url.path == BUCKET_PATH for request in service.requests)
        assert [params["list-type"] for params in listings] == ["2"] * 4
        assert "continuation-token" not in listings[0]
        assert all(params["continuation-token"].startswith("tok+/= ") for params in listings[1:])

        service.requests.clear()
        assert list(store.iter_keys(f"blobs/sha256/{SHA[:2]}/")) == sorted([GZ_KEY, ID_KEY])
        assert list(store.iter_keys(GZ_KEY)) == [GZ_KEY]
        assert list(store.iter_keys("blobs/sha256/" + "0" * 2 + "/" + "f" * 64)) == []


def test_iter_keys_is_lazy_and_never_lists_outside_the_content_address_namespace() -> None:
    service = FakeS3Service(page_size=1)
    service.seed("raw/0000029915/doc.htm", b"x")
    service.seed("blobs/other/thing", b"x")
    service.seed(ID_KEY, ORIGINAL)
    service.seed(GZ_KEY, GZ_BYTES)
    with make_store(service) as store:
        listing = store.iter_keys("")
        assert service.requests == []  # nothing is requested until the iterator is consumed
        assert next(listing) == ID_KEY
        assert len(service.requests) == 1
        assert list(store.iter_keys("blobs/")) == [ID_KEY, GZ_KEY]
    for request in service.requests:
        assert request.url.params["prefix"].startswith("blobs/sha256/")


@pytest.mark.parametrize(
    "prefix", ["raw/", "../", "blobs/sha256/../", "blobs/sha256/zz", "/blobs/sha256/", "blobx"]
)
def test_iter_keys_refuses_other_prefixes_without_any_request(prefix: str) -> None:
    service = FakeS3Service()
    with make_store(service) as store, pytest.raises(StorageError) as caught:
        store.iter_keys(prefix)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "invalid_prefix")
    assert service.requests == []


def _listing(*keys: str, truncated: str = "false", token: str | None = None) -> bytes:
    contents = "".join(f"<Contents><Key>{key}</Key><Size>1</Size></Contents>" for key in keys)
    next_token = f"<NextContinuationToken>{token}</NextContinuationToken>" if token else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?><ListBucketResult>'
        f"<IsTruncated>{truncated}</IsTruncated>{contents}{next_token}</ListBucketResult>"
    ).encode()


def _xml(body: bytes) -> Handler:
    return lambda _request: httpx.Response(
        200, content=body, headers={"Content-Type": "application/xml"}
    )


def test_listed_keys_that_are_not_matching_content_addresses_are_skipped() -> None:
    other, _ = _other_key(0)
    body = _listing(
        ID_KEY, "raw/doc.htm", f"blobs/sha256/zz/{SHA}", ID_KEY + ".meta.json", "../../etc/passwd",
        GZ_KEY, other,
    )
    with make_store(handler=_xml(body)) as store:
        assert list(store.iter_keys("")) == [ID_KEY, GZ_KEY, other]
        assert list(store.iter_keys(f"blobs/sha256/{SHA[:2]}/")) == [ID_KEY, GZ_KEY]


def test_a_listing_without_a_namespace_declaration_or_with_one_is_understood() -> None:
    namespaced = _listing(ID_KEY).replace(
        b"<ListBucketResult>", b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    )
    for body in (_listing(ID_KEY), namespaced):
        with make_store(handler=_xml(body)) as store:
            assert list(store.iter_keys("")) == [ID_KEY]


BILLION_LAUGHS = (
    b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
    b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
    b'<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
    b"<ListBucketResult><IsTruncated>false</IsTruncated>"
    b"<Contents><Key>&lol3;</Key></Contents></ListBucketResult>"
)
EXTERNAL_ENTITY = (
    b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
    b"<ListBucketResult><IsTruncated>false</IsTruncated>"
    b"<Contents><Key>&xxe;</Key></Contents></ListBucketResult>"
)
_LISTING_HEAD = b"<ListBucketResult><IsTruncated>false</IsTruncated>"
MALFORMED_LISTINGS = [
    ("empty", b""),
    ("not_xml", UPSTREAM_SECRET_BODY.encode()),
    ("json", b'{"Contents": []}'),
    ("unclosed", b"<ListBucketResult><IsTruncated>false</IsTruncated>"),
    ("wrong_root", b"<Error><Code>InternalError</Code></Error>"),
    (
        "other_root",
        b"<ListAllMyBucketsResult><IsTruncated>false</IsTruncated></ListAllMyBucketsResult>",
    ),
    ("billion_laughs", BILLION_LAUGHS),
    ("external_entity", EXTERNAL_ENTITY),
    ("truncation_unknown", b"<ListBucketResult></ListBucketResult>"),
    ("truncation_garbage", _listing(ID_KEY, truncated="maybe")),
    ("truncated_without_token", _listing(ID_KEY, truncated="true")),
    ("token_too_long", _listing(ID_KEY, truncated="true", token="t" * 5000)),
    (
        "contents_without_key",
        _LISTING_HEAD + b"<Contents><Size>1</Size></Contents></ListBucketResult>",
    ),
    (
        "undefined_entity",
        _LISTING_HEAD + b"<Contents><Key>&nope;</Key></Contents></ListBucketResult>",
    ),
]


@pytest.mark.parametrize(
    ("case", "body"), MALFORMED_LISTINGS, ids=[case for case, _ in MALFORMED_LISTINGS]
)
def test_malformed_listings_are_rejected(case: str, body: bytes) -> None:
    with make_store(handler=_xml(body)) as store, pytest.raises(StorageError) as caught:
        list(store.iter_keys(""))
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "malformed_response")


def test_a_repeated_continuation_token_does_not_loop_forever() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _xml(_listing(ID_KEY, truncated="true", token="same-token"))(request)

    with make_store(handler=handler) as store, pytest.raises(StorageError) as caught:
        list(store.iter_keys(""))
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "malformed_response")
    assert len(seen) == 2


def test_the_number_of_listing_pages_is_bounded() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _xml(_listing(ID_KEY, truncated="true", token=f"token-{len(seen)}"))(request)

    with (
        make_store(handler=handler, max_list_pages=3) as store,
        pytest.raises(StorageError) as caught,
    ):
        list(store.iter_keys(""))
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "listing_too_long")
    assert len(seen) == 3


# --- transport and HTTP failures -----------------------------------------------------------


def _raising(exc: Exception) -> Handler:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def _tls(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("handshake") from ssl.SSLCertVerificationError("verify failed")


def _status(status: int) -> Handler:
    return lambda _request: httpx.Response(
        status,
        text=UPSTREAM_SECRET_BODY,
        headers={"Location": "https://elsewhere.invalid/steal", "WWW-Authenticate": "secret"},
    )


# (case, handler, retryable, failure, http_status)
FAILURES: list[tuple[str, Handler, bool, str, int | None]] = [
    ("http_401", _status(401), False, "authentication", 401),
    ("http_403", _status(403), False, "authentication", 403),
    ("http_408", _status(408), True, "request_timeout", 408),
    ("http_429", _status(429), True, "rate_limited", 429),
    ("http_500", _status(500), True, "unavailable", 500),
    ("http_502", _status(502), True, "unavailable", 502),
    ("http_503", _status(503), True, "unavailable", 503),
    ("http_301", _status(301), False, "redirect_refused", 301),
    ("http_302", _status(302), False, "redirect_refused", 302),
    ("http_307", _status(307), False, "redirect_refused", 307),
    ("http_400", _status(400), False, "unexpected_status", 400),
    ("http_405", _status(405), False, "unexpected_status", 405),
    ("http_206", _status(206), False, "unexpected_status", 206),
    ("connect_timeout", _raising(httpx.ConnectTimeout("t")), True, "timeout", None),
    ("read_timeout", _raising(httpx.ReadTimeout("t")), True, "timeout", None),
    ("write_timeout", _raising(httpx.WriteTimeout("t")), True, "timeout", None),
    ("pool_timeout", _raising(httpx.PoolTimeout("t")), True, "timeout", None),
    ("connect_error", _raising(httpx.ConnectError("refused")), True, "connection", None),
    ("read_error", _raising(httpx.ReadError("reset")), True, "connection", None),
    ("protocol_error", _raising(httpx.RemoteProtocolError("bad")), True, "connection", None),
    ("tls", _tls, False, "tls", None),
    ("decoding_error", _raising(httpx.DecodingError("bad")), False, "malformed_response", None),
    ("unexpected_exception", _raising(RuntimeError(f"boom {S3_TEST_SECRET_KEY}")), False,
     "client_error", None),
]
OPERATIONS: list[tuple[str, Callable[[S3ObjectStore], Any], ErrorCode]] = [
    ("get", lambda store: store.get(ID_KEY), ErrorCode.STORE_READ_FAILED),
    ("head", lambda store: store.head(ID_KEY), ErrorCode.STORE_READ_FAILED),
    ("list", lambda store: list(store.iter_keys("")), ErrorCode.STORE_READ_FAILED),
    ("delete", lambda store: store.delete(ID_KEY), ErrorCode.STORE_WRITE_FAILED),
    ("put", lambda store: _put(store, ID_KEY, ORIGINAL, StorageCodec.identity),
     ErrorCode.STORE_WRITE_FAILED),
]


@pytest.mark.parametrize("operation", OPERATIONS, ids=[operation[0] for operation in OPERATIONS])
@pytest.mark.parametrize("failure", FAILURES, ids=[failure[0] for failure in FAILURES])
def test_failures_are_translated_and_sanitized(
    failure: tuple[str, Handler, bool, str, int | None],
    operation: tuple[str, Callable[[S3ObjectStore], Any], ErrorCode],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _case, handler, retryable, slug, http_status = failure
    name, call, code = operation
    caplog.set_level(logging.DEBUG)
    with make_store(handler=handler) as store, pytest.raises(StorageError) as caught:
        call(store)
    _assert_sanitized(caught.value, code, retryable, slug, http_status)
    logged = [record.getMessage() for record in caplog.records]
    assert any(
        f"operation={name} code={code.value} retryable={retryable} failure={slug}" in message
        for message in logged
    )
    for message in logged:
        for hidden in NEVER_RENDERED:
            assert hidden not in message


@pytest.mark.parametrize("operation", [op for op in OPERATIONS if op[0] != "head"],
                         ids=[op[0] for op in OPERATIONS if op[0] != "head"])
def test_an_oversized_control_or_error_body_is_refused(
    operation: tuple[str, Callable[[S3ObjectStore], Any], ErrorCode],
) -> None:
    stream = _RecordingStream([b"x" * 1024 * 1024] * 3)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(404)
        # An error document, a listing or a PUT/DELETE answer never needs megabytes.
        status = 500 if request.method == "GET" and not request.url.query else 200
        return httpx.Response(
            status, headers={"Content-Length": str(3 * 1024 * 1024)}, stream=stream
        )

    _name, call, code = operation
    with make_store(handler=handler) as store, pytest.raises(StorageError) as caught:
        call(store)
    _assert_sanitized(caught.value, code, False, "response_too_large")
    assert stream.delivered == 0


def test_a_wrong_secret_key_is_an_authentication_failure() -> None:
    service = FakeS3Service()
    with (
        make_store(service, secret_access_key="another-test-secret-DO-NOT-LEAK-00ff") as store,
        pytest.raises(StorageError) as caught,
    ):
        store.head(ID_KEY)
        _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "authentication", 403)
        assert "another-test-secret-DO-NOT-LEAK-00ff" not in f"{caught.value!r} {store!r}"
    assert service.rejected_signatures == 1


def test_a_skewed_clock_is_an_authentication_failure() -> None:
    service = FakeS3Service()
    store = S3ObjectStore(
        s3_config(), transport=service.transport(), clock=lambda: FIXED_NOW + timedelta(hours=1)
    )
    with store, pytest.raises(StorageError) as caught:
        store.get(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "authentication", 403)


def test_a_naive_clock_fails_closed_without_sending_anything() -> None:
    service = FakeS3Service()
    store = S3ObjectStore(
        s3_config(), transport=service.transport(), clock=lambda: FIXED_NOW.replace(tzinfo=None)
    )
    with store, pytest.raises(StorageError) as caught:
        store.head(ID_KEY)
    _assert_sanitized(caught.value, ErrorCode.STORE_READ_FAILED, False, "client_error")
    assert service.requests == []


def test_redirects_are_never_followed() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            302, headers={"Location": f"https://attacker.example.test{request.url.path}"}
        )

    with make_store(handler=handler) as store:
        assert store._http.follow_redirects is False
        for call in (
            lambda: store.get(ID_KEY),
            lambda: store.head(ID_KEY),
            lambda: store.delete(ID_KEY),
            lambda: list(store.iter_keys("")),
            lambda: _put(store, ID_KEY, ORIGINAL, StorageCodec.identity),
        ):
            with pytest.raises(StorageError) as caught:
                call()
            assert caught.value.details["failure"] == "redirect_refused"
            assert caught.value.retryable is False
    assert len(seen) == 5  # one request per call; the Location was never requested
    assert {request.url.host for request in seen} == {"project-ref.storage.example.test"}


# --- secret hygiene --------------------------------------------------------------------------


def test_secrets_never_appear_in_urls_errors_reprs_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)  # includes httpx and httpcore loggers
    service = FakeS3Service(page_size=1)
    errors: list[StorageError] = []
    with make_store(service) as store:
        _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        store.get(GZ_KEY)
        store.head(GZ_KEY)
        list(store.iter_keys(""))
        store.delete(ID_KEY)
        for call in (
            lambda: store.get(ID_KEY),
            lambda: _put(store, ID_KEY, ORIGINAL + b"x", StorageCodec.identity),
            lambda: store.get("../x"),
        ):
            with pytest.raises(StorageError) as caught:
                call()
            errors.append(caught.value)
        rendered = [repr(store), str(store), repr(store._config), repr(store._signer)]
    with make_store(handler=_status(403)) as failing:
        with pytest.raises(StorageError) as caught:
            failing.get(ID_KEY)
        errors.append(caught.value)
    rendered += [f"{error} {error!r} {error.details} {error.to_payload()}" for error in errors]
    rendered += [record.getMessage() for record in caplog.records]
    rendered += [str(record.args) for record in caplog.records]
    assert any("object_store call failed" in text for text in rendered)
    for text in rendered:
        for secret in SECRETS:
            assert secret not in text
        assert "Signature=" not in text

    assert service.rejected_signatures == 0 and len(service.requests) > 10
    for request in service.requests:
        url = str(request.url)
        assert S3_TEST_SECRET_KEY not in url and S3_TEST_ACCESS_KEY_ID not in url
        assert "x-amz-signature" not in url.lower() and "x-amz-credential" not in url.lower()
        # The secret key is used only as an HMAC key: it is in no header and no body.
        assert S3_TEST_SECRET_KEY not in str(dict(request.headers))
        assert S3_TEST_SECRET_KEY.encode() not in request.content
        # The access key id identifies the credential in the Authorization header only.
        carriers = [n for n, value in request.headers.items() if S3_TEST_ACCESS_KEY_ID in value]
        assert carriers == ["authorization"]


def test_no_overwriting_or_bucket_level_request_is_ever_sent() -> None:
    service = FakeS3Service(page_size=2)
    with make_store(service) as store:
        for _ in range(2):
            _put(store, GZ_KEY, GZ_BYTES, StorageCodec.gzip)
            _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
        with pytest.raises(StorageError):
            _put(store, GZ_KEY, OTHER_GZ_BYTES, StorageCodec.gzip)
        list(store.iter_keys(""))
        store.delete(ID_KEY)
        _put(store, ID_KEY, ORIGINAL, StorageCodec.identity)
    assert service.unconditional_puts == 0 and service.overwrites == 0
    assert service.unsupported_calls == []
    assert set(service.methods()) == {"HEAD", "PUT", "GET", "DELETE"}
    assert service.objects[GZ_KEY].body == GZ_BYTES


# --- request confinement (defence in depth) ----------------------------------------------------

OBJECT_URL = f"{BUCKET_URL}/{ID_KEY}"
REFUSED_REQUESTS = [
    ("POST", OBJECT_URL),
    ("PATCH", OBJECT_URL),
    ("OPTIONS", OBJECT_URL),
    ("POST", f"{BUCKET_URL}?delete"),
    ("GET", f"https://attacker.example.test/storage/v1/s3/{S3_TEST_BUCKET}/{ID_KEY}"),
    ("GET", OBJECT_URL.replace(".example.test/", ".example.test:8443/")),
    ("GET", f"http://project-ref.storage.example.test/storage/v1/s3/{S3_TEST_BUCKET}/{ID_KEY}"),
    ("GET", S3_TEST_ENDPOINT),  # ListBuckets
    ("GET", f"{S3_TEST_ENDPOINT}/"),
    ("GET", "https://project-ref.storage.example.test/"),
    ("GET", f"{S3_TEST_ENDPOINT}/other-bucket/{ID_KEY}"),
    ("PUT", f"{S3_TEST_ENDPOINT}/other-bucket"),  # CreateBucket
    ("GET", f"{BUCKET_URL}/../other-bucket/{ID_KEY}"),
    ("GET", f"{S3_TEST_ENDPOINT}/{S3_TEST_BUCKET}x/{ID_KEY}"),
    ("PUT", BUCKET_URL),  # CreateBucket
    ("DELETE", BUCKET_URL),  # DeleteBucket
    ("HEAD", BUCKET_URL),
    ("GET", BUCKET_URL),  # ListObjects (v1)
    ("GET", f"{BUCKET_URL}/"),
    ("GET", f"{BUCKET_URL}?acl"),
    ("PUT", f"{BUCKET_URL}?acl"),
    ("PUT", f"{BUCKET_URL}?policy"),
    ("GET", f"{BUCKET_URL}?location"),
    ("GET", f"{BUCKET_URL}?uploads"),
    ("GET", f"{BUCKET_URL}?versions"),
    ("GET", f"{BUCKET_URL}?list-type=1"),
    ("GET", f"{BUCKET_URL}?list-type=2&delimiter=%2F"),
    ("GET", f"{BUCKET_URL}?list-type=2&list-type=2"),
    ("GET", f"{BUCKET_URL}?list-type=2&acl"),
    ("PUT", f"{BUCKET_URL}?list-type=2"),
    ("GET", f"{OBJECT_URL}?acl"),
    ("PUT", f"{OBJECT_URL}?acl"),
    ("PUT", f"{OBJECT_URL}?tagging"),
    ("PUT", f"{OBJECT_URL}?uploadId=1&partNumber=1"),
    ("GET", f"{OBJECT_URL}?X-Amz-Signature=abc&X-Amz-Credential=abc"),
    ("GET", f"{OBJECT_URL}?versionId=1"),
    ("GET", f"{BUCKET_URL}/raw/0000029915/doc.htm"),
    ("PUT", f"{BUCKET_URL}/raw/0000029915/doc.htm"),
    ("GET", f"{BUCKET_URL}/blobs/sha256/zz/{SHA}"),
    ("GET", f"{BUCKET_URL}/blobs/sha256/{SHA[:2]}/{SHA}.bz2"),
    ("GET", f"{OBJECT_URL}/extra"),
    ("GET", f"{BUCKET_URL}/blobs/sha256/{SHA[:2]}/../../x"),
    ("GET", f"{BUCKET_URL}/blobs/sha256/{SHA[:2]}/%2e%2e/{SHA}"),
    ("DELETE", f"{BUCKET_URL}/blobs/sha256/{SHA[:2]}/"),
]


@pytest.mark.parametrize(("method", "url"), REFUSED_REQUESTS)
def test_requests_outside_the_adapters_fixed_set_never_reach_the_transport(
    method: str, url: str
) -> None:
    service = FakeS3Service()
    with make_store(service) as store, pytest.raises(S3RequestRefused):
        store._http.request(method, url)
    assert service.requests == []


def test_the_adapters_own_requests_pass_the_confinement_hook() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        # Unsigned on purpose: the hook lets them through and the service answers 403.
        for method, url in [
            ("GET", OBJECT_URL), ("HEAD", OBJECT_URL), ("PUT", OBJECT_URL), ("DELETE", OBJECT_URL),
            ("GET", f"{BUCKET_URL}?list-type=2&max-keys=1000&prefix=blobs%2Fsha256%2F"),
            ("GET", f"{BUCKET_URL}?continuation-token=abc&list-type=2&prefix=blobs%2Fsha256%2F"),
        ]:
            assert store._http.request(method, url).status_code == 403
    assert len(service.requests) == 6 and service.rejected_signatures == 6


def test_a_request_the_hook_refuses_becomes_a_non_retryable_storage_error() -> None:
    service = FakeS3Service()
    with make_store(service) as store:
        store._bucket_path = "/storage/v1/s3/some-other-bucket"  # simulate an internal defect
        for call, code in [
            (lambda: store.get(ID_KEY), ErrorCode.STORE_READ_FAILED),
            (lambda: _put(store, ID_KEY, ORIGINAL, StorageCodec.identity),
             ErrorCode.STORE_WRITE_FAILED),
        ]:
            with pytest.raises(StorageError) as caught:
                call()
            _assert_sanitized(caught.value, code, False, "request_refused")
    assert service.requests == []
