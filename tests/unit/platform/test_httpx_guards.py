"""Total request deadlines, header-safe credentials and catch-all translation (review fixes)."""

from __future__ import annotations

import itertools
import pickle
import ssl
from collections.abc import Iterator

import httpx
import pytest

from cii.config import ConfigurationError
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError, ModelError, StorageError
from cii.platform import httpx_guards
from cii.platform.models.iit_chat import IITChatModel
from cii.platform.tls import default_verified_context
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


def test_iit_requests_have_a_total_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_clock(monkeypatch)  # every clock read advances 10 s; budget = timeout_s = 30 s
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_trickle))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request(timeout_s=30))
    assert caught.value.code is ErrorCode.LLM_TIMEOUT
    assert caught.value.retryable is True


def test_qdrant_requests_have_a_total_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_clock(monkeypatch, step=2.0)  # budget = configured timeout 5 s
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_trickle))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert (caught.value.code, caught.value.details["failure"]) == (
        ErrorCode.QDRANT_UNAVAILABLE, "timeout",
    )


def test_deadline_is_enforced_when_headers_arrive_late(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 31.0])  # stamped at 0 s, headers seen at 31 s, budget 30 s
    monkeypatch.setattr(httpx_guards, "_clock", lambda: next(clock))
    model = IITChatModel(iit_config(), transport=httpx.MockTransport(
        lambda _r: httpx.Response(200, json={})))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request(timeout_s=30))
    assert caught.value.code is ErrorCode.LLM_TIMEOUT


def _bad_gzip(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=b"not gzip", headers={"content-encoding": "gzip"})


def test_decoding_errors_never_escape_with_the_key() -> None:
    client = QdrantReadOnlyClient(qdrant_config(), transport=httpx.MockTransport(_bad_gzip))
    with pytest.raises(IndexingError) as caught:
        client.server_version()
    assert caught.value.details["failure"] == "malformed_response"
    assert caught.value.__context__ is None
    assert QDRANT_TEST_KEY not in repr(caught.value)

    model = IITChatModel(iit_config(), transport=httpx.MockTransport(_bad_gzip))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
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


def test_the_model_uses_its_own_verifying_client_with_the_private_ca() -> None:
    model = IITChatModel(iit_config())
    try:
        assert model._client._client is model._http  # SDK sends through the explicit client
        context = model._http._transport._pool._ssl_context  # pinned httpx/httpcore internals
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        baseline = default_verified_context().cert_store_stats()["x509_ca"]
        assert context.cert_store_stats()["x509_ca"] > baseline
    finally:
        model.close()


@pytest.mark.parametrize("cls", [ModelError, IndexingError, StorageError])
def test_cii_errors_survive_pickling(cls: type) -> None:
    error = cls(ErrorCode.TOOL_FAILED, retryable=True, user_message="failed",
                details={"failure": "x", "attempt": 2})
    restored = pickle.loads(pickle.dumps(error))
    assert type(restored) is cls
    assert restored.to_payload() == error.to_payload()
