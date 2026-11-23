"""Deadline checks, response limits, proxy isolation, header-safe credentials (review fixes).

What the deadline tests prove, precisely: with a fake clock and an in-memory transport, a body
that keeps arriving past ``start + read timeout`` is cut off between chunks, and headers that
arrive after that instant are refused. They do NOT prove a strict total deadline: no hook runs
while headers are still arriving. The real-socket measurements are in
``tests/tools/measure_http_deadlines.py`` and the verification report (AMB-19).
"""

from __future__ import annotations

import gzip
import itertools
import pickle
import ssl
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError, ModelError, StorageError
from cii.platform import httpx_guards
from cii.platform.models.iit_chat import IITChatModel
from cii.platform.vectorstore.qdrant import QdrantReadOnlyClient
from tests.fakes.qdrant_http import qdrant_config
from tests.helpers import IIT_TEST_KEY, QDRANT_TEST_KEY, chat_request, iit_config


@pytest.mark.parametrize(
    ("value", "safe"),
    [("abc-123_XYZ.=", True), ("", False), ("key with space", False), ("key\u200b", False),
     ("ключ", False), ("tab\tkey", False), ("newline\n", False)],
)
def test_header_value_is_safe(value: str, safe: bool) -> None:
    assert httpx_guards.header_value_is_safe(value) is safe


@pytest.mark.parametrize("bad_key", [f"{IIT_TEST_KEY}\u200b", f"{IIT_TEST_KEY} x", "клю"])
def test_unsafe_api_keys_are_rejected_without_echoing_them(bad_key: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        iit_config(api_key=bad_key)
    assert bad_key not in str(caught.value)
    with pytest.raises(ConfigurationError) as caught:
        qdrant_config(api_key=bad_key)
    assert bad_key not in str(caught.value)


def _fake_clock(monkeypatch: pytest.MonkeyPatch, step: float = 10.0) -> None:
    ticks = itertools.count(start=step, step=step)
    monkeypatch.setattr(httpx_guards, "_clock", lambda: float(next(ticks)))


def _trickle(_request: httpx.Request) -> httpx.Response:
    def body() -> Iterator[bytes]:
        for _ in range(50):
            yield b" "

    return httpx.Response(200, content=body())


def test_iit_body_that_outlasts_the_deadline_is_cut_off_between_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_clock(monkeypatch)  # every clock read advances 10 s; budget = timeout_s = 30 s
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_trickle))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request(timeout_s=30))
    assert caught.value.code is ErrorCode.LLM_TIMEOUT
    assert caught.value.retryable is True


def test_qdrant_body_that_outlasts_the_deadline_is_cut_off_between_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_clock(monkeypatch, step=2.0)  # budget = configured timeout 5 s
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_trickle))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert (caught.value.code, caught.value.details["failure"]) == (
        ErrorCode.QDRANT_UNAVAILABLE, "timeout",
    )


def test_headers_that_arrive_after_the_deadline_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 31.0])  # stamped at 0 s, headers seen at 31 s, budget 30 s
    monkeypatch.setattr(httpx_guards, "_clock", lambda: next(clock))
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(
        lambda _r: httpx.Response(200, json={})))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request(timeout_s=30))
    assert caught.value.code is ErrorCode.LLM_TIMEOUT


def _streamed(content: bytes, **headers: str) -> httpx.Response:
    """A response whose body is a stream, as a real transport returns it.

    ``httpx.Response(content=bytes)`` decodes the body immediately, inside the fake transport,
    which would hide whether the guard (a response hook) runs before any decoding.
    """
    return httpx.Response(200, content=iter([content]), headers=headers)


def _bad_gzip(_request: httpx.Request) -> httpx.Response:
    return _streamed(b"not gzip", **{"content-encoding": "gzip"})


def test_compressed_responses_are_refused_and_never_escape_with_the_key() -> None:
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_bad_gzip))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert caught.value.details["failure"] == "content_encoding_refused"
    assert caught.value.retryable is False
    assert caught.value.__context__ is None
    assert QDRANT_TEST_KEY not in repr(caught.value)

    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_bad_gzip))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    assert caught.value.code is ErrorCode.LLM_SCHEMA_INVALID
    assert caught.value.details["failure"] == "content_encoding_refused"
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert IIT_TEST_KEY not in repr(caught.value)


def _deep_json(_request: httpx.Request) -> httpx.Response:
    depth = 100_000
    return httpx.Response(200, content=b"[" * depth + b"]" * depth,
                          headers={"content-type": "application/json"})


def test_deeply_nested_json_is_a_malformed_response() -> None:
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_deep_json))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert caught.value.details["failure"] == "malformed_response"
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_deep_json))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    assert caught.value.code is ErrorCode.LLM_MALFORMED_JSON


def test_the_model_uses_its_own_verifying_client_with_the_private_ca(ca_bundle_loads) -> None:
    config = iit_config()
    model = IITChatModel(config)
    try:
        assert model._client._client is model._http  # SDK sends through the explicit client
        context = model._http._transport._pool._ssl_context  # pinned httpx/httpcore internals
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        assert (context, config.ca_bundle_path) in ca_bundle_loads
    finally:
        model.close()


@pytest.mark.parametrize("cls", [ModelError, IndexingError, StorageError])
def test_cii_errors_survive_pickling(cls: type) -> None:
    error = cls(ErrorCode.TOOL_FAILED, retryable=True, user_message="failed",
                details={"failure": "x", "attempt": 2})
    restored = pickle.loads(pickle.dumps(error))
    assert type(restored) is cls
    assert restored.to_payload() == error.to_payload()


# --- response size and compression limits ---------------------------------------------------

_LIMIT = httpx_guards.DEFAULT_MAX_RESPONSE_BYTES


def _client_with_guard(handler: Any, limit: int) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(handler),
        event_hooks={"response": [httpx_guards.response_guard(limit)]},
    )


def test_a_body_exactly_at_the_limit_is_read_and_one_byte_more_is_refused() -> None:
    def respond(size: int) -> Any:
        return lambda _request: httpx.Response(200, content=b"x" * size)

    with _client_with_guard(respond(10), 10) as client:
        assert client.get("https://h.example.test/").content == b"x" * 10
    with _client_with_guard(respond(11), 10) as client, pytest.raises(
        httpx_guards.UnsafeResponse
    ) as caught:
        client.get("https://h.example.test/")
    assert caught.value.reason == "too_large"


def test_a_declared_length_over_the_limit_is_refused_before_any_body_is_read() -> None:
    reads: list[int] = []

    def body() -> Iterator[bytes]:
        reads.append(1)
        yield b"never read"

    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body(), headers={"content-length": str(_LIMIT + 1)})

    with _client_with_guard(respond, _LIMIT) as client, pytest.raises(
        httpx_guards.UnsafeResponse
    ) as caught:
        client.get("https://h.example.test/")
    assert caught.value.reason == "too_large" and reads == []


def _oversized_chunked(_request: httpx.Request) -> httpx.Response:
    def body() -> Iterator[bytes]:
        for _ in range(3):  # no Content-Length: the size is only known by counting
            yield b"x" * (_LIMIT // 2)

    return httpx.Response(200, content=body())


def test_an_undeclared_oversized_body_is_cut_off_as_it_streams() -> None:
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_oversized_chunked))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert (caught.value.code, caught.value.details["failure"], caught.value.retryable) == (
        ErrorCode.QDRANT_UNAVAILABLE, "response_too_large", False,
    )
    assert caught.value.__context__ is None

    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_oversized_chunked))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    assert (caught.value.code, caught.value.details["failure"], caught.value.retryable) == (
        ErrorCode.LLM_SCHEMA_INVALID, "response_too_large", False,
    )
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    with pytest.raises(ModelError) as caught:
        model.available_models()
    assert caught.value.details["failure"] == "response_too_large"


def test_a_compression_bomb_is_refused_without_being_decompressed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bomb = gzip.compress(b"\x00" * (64 * 1024 * 1024))  # ~64 KiB on the wire, 64 MiB decoded
    assert len(bomb) < 100_000
    decoded_calls: list[int] = []
    original_decode = httpx._decoders.GZipDecoder.decode

    def counting_decode(self: Any, data: bytes) -> bytes:
        decoded_calls.append(len(data))
        return original_decode(self, data)

    monkeypatch.setattr(httpx._decoders.GZipDecoder, "decode", counting_decode)

    def respond(_request: httpx.Request) -> httpx.Response:
        return _streamed(bomb, **{"content-encoding": "gzip"})

    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(respond))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert caught.value.details["failure"] == "content_encoding_refused"
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(respond))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    assert caught.value.details["failure"] == "content_encoding_refused"
    assert decoded_calls == [], "the body must be refused before any decoder sees it"


@pytest.mark.parametrize("encoding", ["br", "deflate", "zstd", "GZIP", "gzip, identity"])
def test_every_content_encoding_except_identity_is_refused(encoding: str) -> None:
    with _client_with_guard(
        lambda _r: _streamed(b"{}", **{"content-encoding": encoding}),
        _LIMIT,
    ) as client, pytest.raises(httpx_guards.UnsafeResponse) as caught:
        client.get("https://h.example.test/")
    assert caught.value.reason == "content_encoding"


def test_an_identity_encoded_response_is_accepted() -> None:
    with _client_with_guard(
        lambda _r: _streamed(b"{}", **{"content-encoding": "identity"}),
        _LIMIT,
    ) as client:
        assert client.get("https://h.example.test/").content == b"{}"


def test_both_adapters_ask_for_an_uncompressed_response() -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("accept-encoding"))
        return httpx.Response(200, json={"version": "1.20.2", "data": [], "status": "ok"})

    QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(handler)).server_version()
    IITChatModel(iit_config(), transport=httpx.MockTransport(handler)).available_models()
    assert seen == ["identity", "identity"]


def test_a_normal_response_is_unaffected_by_the_guard() -> None:
    client = QdrantReadOnlyClient(
        qdrant_config(),
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"version": "1.20.2"})),
    )
    assert client.server_version() == "1.20.2"


def test_unsafe_response_is_found_through_wrapping_exceptions() -> None:
    request = httpx.Request("GET", "https://h.example.test/")
    inner = httpx_guards.UnsafeResponse("too_large", request)
    outer = RuntimeError("wrapped")
    outer.__cause__ = inner
    assert httpx_guards.unsafe_response_in(outer) is inner
    assert httpx_guards.unsafe_response_in(RuntimeError("other")) is None
    loop = RuntimeError("loop")
    loop.__cause__ = loop
    assert httpx_guards.unsafe_response_in(loop) is None  # a cycle terminates


def test_the_guard_requires_a_positive_limit() -> None:
    with pytest.raises(ValueError, match="positive"):
        httpx_guards.response_guard(0)


# --- proxy isolation (AMB-20) -----------------------------------------------------------------

_PROXY_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


@pytest.fixture
def proxy_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _PROXY_ENV:
        monkeypatch.setenv(name, "http://proxy.example.test:3128")
    monkeypatch.setenv("NO_PROXY", "")


def test_the_premise_a_default_httpx_client_would_use_the_environment_proxy(
    proxy_environment: None,
) -> None:
    with httpx.Client() as default_client:
        assert default_client.trust_env is True
        assert any(mount is not None for mount in default_client._mounts.values())


def test_neither_adapter_takes_a_proxy_from_the_environment(proxy_environment: None) -> None:
    qdrant = QdrantReadOnlyClient(qdrant_config())
    model = IITChatModel(iit_config())
    try:
        for client in (qdrant._http, model._http):
            assert client.trust_env is False
            assert not client._mounts, "a proxy mount means traffic would leave via the proxy"
        assert model._client._client is model._http
    finally:
        qdrant.close()
        model.close()
