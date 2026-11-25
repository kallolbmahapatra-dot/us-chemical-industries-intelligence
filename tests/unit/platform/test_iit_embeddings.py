"""IIT BGE adapter contract tests. Every request uses httpx.MockTransport; no network is used."""

from __future__ import annotations

import json
import ssl
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import IndexingError
from cii.contracts.model_gateway import EmbeddingRequest
from cii.platform.models.iit_embeddings import (
    IITEmbeddingConfig,
    IITEmbeddingModel,
)
from tests.helpers import BASE_ENV, IIT_EMBEDDING_TEST_KEY, IIT_TEST_KEY, TEST_CA_BUNDLE

MODEL = "BAAI/bge-small-en-v1.5"  # canonical model identity (index manifests, model_id)
WIRE_MODEL = "bge-small-en-v1.5"  # the name the embedding service documents for requests
DIMENSIONS = 384


def vector(value: float = 1.0) -> list[float]:
    return [value] + [0.0] * (DIMENSIONS - 1)


def payload(
    *,
    model: str = MODEL,
    vectors: list[list[float]] | None = None,
    indices: list[int] | None = None,
    usage: dict[str, int] | None = None,
) -> dict[str, Any]:
    values = vectors or [vector(), vector(0.5)]
    order = indices or list(range(len(values)))
    result = {
        "object": "list",
        "model": model,
        "data": [
            {"object": "embedding", "index": index, "embedding": values[position]}
            for position, index in enumerate(order)
        ],
    }
    if usage is not None:
        result["usage"] = usage
    return result


def request(texts: list[str] | None = None) -> EmbeddingRequest:
    return EmbeddingRequest(
        purpose="embedding_query",
        inputs=texts or ["first query", "second query"],
        timeout_s=10,
    )


def config(**overrides: Any) -> IITEmbeddingConfig:
    values: dict[str, Any] = {
        "base_url": "https://iit.example.test/v1",
        "model": MODEL,
        "dimensions": DIMENSIONS,
        "api_key": IIT_EMBEDDING_TEST_KEY,
        "ca_bundle_path": TEST_CA_BUNDLE,
        "connect_timeout_s": 5,
    }
    values.update(overrides)
    return IITEmbeddingConfig(**values)


def make_model(
    handler: Any, monkeypatch: pytest.MonkeyPatch, **overrides: Any
) -> tuple[IITEmbeddingModel, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def record(request_obj: httpx.Request) -> httpx.Response:
        requests.append(request_obj)
        return handler(request_obj)

    monkeypatch.setattr(
        "cii.platform.models.iit_embeddings.context_with_private_ca",
        lambda _path: ssl.create_default_context(),
    )
    model = IITEmbeddingModel(
        config(**overrides),
        transport=httpx.MockTransport(record),
        clock=lambda: 12.0,
    )
    return model, requests


def test_posts_openai_compatible_payload_to_port_1035_embeddings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model, requests = make_model(
        lambda _request: httpx.Response(200, json=payload(vectors=[vector()], usage={"prompt_tokens": 9, "total_tokens": 9})),
        monkeypatch,
    )
    try:
        result = model.embed(request(["a preprocessed document"]))
    finally:
        model.close()

    sent = requests[0]
    assert sent.method == "POST"
    assert str(sent.url) == "https://iit.example.test/v1/embeddings"
    assert sent.headers["authorization"] == f"Bearer {IIT_EMBEDDING_TEST_KEY}"
    assert json.loads(sent.content) == {
        "model": WIRE_MODEL,
        "input": ["a preprocessed document"],
        "encoding_format": "float",
    }
    assert result.model_id == MODEL
    assert result.dimension == DIMENSIONS
    assert result.vectors == [vector()]
    assert result.usage.prompt_tokens == 9
    assert result.usage.completion_tokens == 0
    assert result.usage.estimated is False



def test_embedding_adapter_uses_official_sdk_with_explicit_httpx_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model, _ = make_model(
        lambda _request: httpx.Response(200, json=payload(vectors=[vector()])),
        monkeypatch,
    )
    try:
        assert model._client._client is model._http
        assert model._client.max_retries == 0
        result = model.embed(request(["sdk request"]))
        assert result.vectors == [vector()]
    finally:
        model.close()


def test_sdk_wrapped_unsafe_response_is_classified_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cii.platform.httpx_guards import UnsafeResponse

    def refuse(request_obj: httpx.Request) -> httpx.Response:
        raise UnsafeResponse("too_large", request_obj)

    model, _ = make_model(refuse, monkeypatch)
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()

    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.retryable is False
    assert caught.value.details["failure"] == "response_too_large"
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None



def test_embedding_usage_is_estimated_when_provider_omits_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inputs = ["12345678", "abcdefgh"]
    model, _ = make_model(
        lambda _request: httpx.Response(200, json=payload(vectors=[vector(), vector()])),
        monkeypatch,
    )
    try:
        result = model.embed(request(inputs))
    finally:
        model.close()
    assert result.usage.prompt_tokens == 4
    assert result.usage.completion_tokens == 0
    assert result.usage.estimated is True


def test_reorders_response_by_index_to_preserve_input_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    second, first = vector(0.5), vector()
    model, _ = make_model(
        lambda _request: httpx.Response(
            200, json=payload(vectors=[second, first], indices=[1, 0])
        ),
        monkeypatch,
    )
    try:
        result = model.embed(request())
    finally:
        model.close()
    assert result.vectors == [first, second]


@pytest.mark.parametrize(
    "response",
    [
        {"model": MODEL, "data": []},
        {"model": "unexpected-model", "data": [{"index": 0, "embedding": vector()}]},
        {"model": MODEL, "data": [{"index": 0, "embedding": vector()}, {"index": 0, "embedding": vector()}]},
        {"model": MODEL, "data": [{"index": True, "embedding": vector()}, {"index": 1, "embedding": vector()}]},
        {"model": MODEL, "data": [{"index": 0, "embedding": vector()}, {"index": 2, "embedding": vector()}]},
    ],
)
def test_rejects_wrong_model_or_incomplete_duplicate_and_invalid_indices(
    response: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    model, _ = make_model(
        lambda _request: httpx.Response(200, json=response), monkeypatch
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.__cause__ is None


def test_rejects_dimension_mismatch_with_specific_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model, _ = make_model(
        lambda _request: httpx.Response(
            200, json=payload(vectors=[[0.1] * 383, vector()])
        ),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_DIM_MISMATCH
    assert caught.value.details["expected_dimensions"] == DIMENSIONS
    assert caught.value.details["actual_dimensions"] == 383


@pytest.mark.parametrize(
    "bad_value",
    [float("nan"), float("inf"), "1.0", True],
)
def test_rejects_non_finite_or_non_numeric_values(
    bad_value: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = vector()
    bad[0] = bad_value
    model, _ = make_model(
        lambda _request: httpx.Response(
            200, json=payload(vectors=[bad, vector()])
        ),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED


@pytest.mark.parametrize(
    ("status", "retryable"),
    [(400, False), (401, False), (403, False), (413, False), (422, False), (429, True), (500, True), (503, True)],
)
def test_maps_http_failures_without_exposing_upstream_body(
    status: int, retryable: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    model, _ = make_model(
        lambda _request: httpx.Response(status, text="private upstream diagnostic"),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.retryable is retryable
    assert "private upstream diagnostic" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_maps_transport_timeout_to_retryable_embedding_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def timeout(request_obj: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private timeout detail", request=request_obj)

    model, _ = make_model(timeout, monkeypatch)
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.retryable is True
    assert caught.value.details["failure"] == "timeout"



def test_classifies_guarded_unsafe_response_as_non_retryable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cii.platform.httpx_guards import UnsafeResponse

    def refuse(request_obj: httpx.Request) -> httpx.Response:
        raise UnsafeResponse("too_large", request_obj)

    model, _ = make_model(refuse, monkeypatch)
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()

    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.retryable is False
    assert caught.value.details["failure"] == "response_too_large"
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_rejects_zero_vector(monkeypatch: pytest.MonkeyPatch) -> None:
    model, _ = make_model(
        lambda _request: httpx.Response(
            200, json=payload(vectors=[[0.0] * DIMENSIONS, vector()])
        ),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.details["failure"] == "invalid_vector_norm"


def test_rejects_vector_norm_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    huge = vector()
    huge[0] = 1e308
    model, _ = make_model(
        lambda _request: httpx.Response(
            200, json=payload(vectors=[huge, vector()])
        ),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as caught:
            model.embed(request())
    finally:
        model.close()
    assert caught.value.code == ErrorCode.EMBED_FAILED
    assert caught.value.details["failure"] == "invalid_vector_norm"


def test_rejects_nul_and_blank_inputs() -> None:
    with pytest.raises(ValidationError):
        request(["contains\x00nul"])
    with pytest.raises(ValidationError):
        request(["   "])


def test_refuses_batch_over_sixteen_before_network() -> None:
    with pytest.raises(ValidationError):
        request([f"text {index}" for index in range(17)])


def test_config_requires_tls_key_and_exact_bge_dimension() -> None:
    with pytest.raises(ConfigurationError):
        config(dimensions=768)
    with pytest.raises(ConfigurationError):
        config(api_key="contains whitespace")
    with pytest.raises(ConfigurationError):
        config(model="some-other-model")


def test_endpoint_path_is_appended_once() -> None:
    assert config().endpoint_url == "https://iit.example.test/v1/embeddings"
    assert config(base_url="https://iit.example.test/v1/").endpoint_url == (
        "https://iit.example.test/v1/embeddings"
    )



EMBEDDING_ENV = {
    **BASE_ENV,
    "CII_IIT_EMBEDDING_API_KEY": IIT_EMBEDDING_TEST_KEY,
    "CII_IIT_EMBEDDING_CA_BUNDLE_PATH": TEST_CA_BUNDLE,
}


def test_settings_route_embedding_service_separately_from_chat() -> None:
    settings = Settings.from_env(EMBEDDING_ENV)
    model_config = IITEmbeddingConfig.from_settings(settings)
    assert settings.iit_base_url.endswith(":1034/v1")
    assert model_config.base_url == "https://103.42.50.41:1035/v1"
    assert model_config.model == MODEL
    assert model_config.wire_model == WIRE_MODEL
    assert model_config.dimensions == DIMENSIONS
    assert model_config.endpoint_url.endswith(":1035/v1/embeddings")
    assert model_config.api_key == IIT_EMBEDDING_TEST_KEY


def test_chat_credentials_are_never_a_fallback_for_the_embedding_service() -> None:
    """ADR-0017: the two IIT services have independent keys and CA certificates."""
    chat_only = Settings.from_env(
        {**BASE_ENV, "CII_IIT_API_KEY": IIT_TEST_KEY, "CII_IIT_CA_BUNDLE_PATH": TEST_CA_BUNDLE}
    )
    assert chat_only.missing_iit_requirements() == ()
    assert chat_only.missing_iit_embedding_requirements() == (
        "CII_IIT_EMBEDDING_API_KEY",
        "CII_IIT_EMBEDDING_CA_BUNDLE_PATH",
    )
    with pytest.raises(ConfigurationError) as excinfo:
        IITEmbeddingConfig.from_settings(chat_only)
    assert "CII_IIT_EMBEDDING_API_KEY" in str(excinfo.value)
    assert IIT_TEST_KEY not in str(excinfo.value)


def test_embedding_credentials_do_not_configure_the_chat_service() -> None:
    from cii.platform.models.iit_chat import IITChatConfig

    embedding_only = Settings.from_env(EMBEDDING_ENV)
    assert embedding_only.missing_iit_requirements() == (
        "CII_IIT_API_KEY",
        "CII_IIT_CA_BUNDLE_PATH",
    )
    with pytest.raises(ConfigurationError):
        IITChatConfig.from_settings(embedding_only)


def test_each_service_sends_only_its_own_key_and_loads_only_its_own_ca(
    tmp_path: Any, ca_bundle_loads: list[tuple[ssl.SSLContext, Any]]
) -> None:
    """With both services configured, neither key and neither CA crosses to the other."""
    from cii.platform.models.iit_chat import IITChatConfig, IITChatModel
    from tests.helpers import chat_request, completion_payload

    chat_ca = tmp_path / "vm04-ca.crt"
    embedding_ca = tmp_path / "vm02-ca.crt"
    bundle = Path(TEST_CA_BUNDLE).read_text(encoding="utf-8")
    chat_ca.write_text(bundle, encoding="utf-8")
    embedding_ca.write_text(bundle, encoding="utf-8")
    settings = Settings.from_env(
        {
            **BASE_ENV,
            "CII_IIT_API_KEY": IIT_TEST_KEY,
            "CII_IIT_CA_BUNDLE_PATH": str(chat_ca),
            "CII_IIT_EMBEDDING_API_KEY": IIT_EMBEDDING_TEST_KEY,
            "CII_IIT_EMBEDDING_CA_BUNDLE_PATH": str(embedding_ca),
        }
    )
    seen: dict[str, httpx.Request] = {}

    def chat_handler(request_obj: httpx.Request) -> httpx.Response:
        seen["chat"] = request_obj
        return httpx.Response(200, json=completion_payload())

    def embedding_handler(request_obj: httpx.Request) -> httpx.Response:
        seen["embedding"] = request_obj
        return httpx.Response(200, json=payload(model=WIRE_MODEL, vectors=[vector()]))

    chat = IITChatModel(
        IITChatConfig.from_settings(settings), transport=httpx.MockTransport(chat_handler)
    )
    chat_loads = [str(cafile) for _context, cafile in ca_bundle_loads]
    del ca_bundle_loads[:]
    embedding = IITEmbeddingModel(
        IITEmbeddingConfig.from_settings(settings),
        transport=httpx.MockTransport(embedding_handler),
    )
    embedding_loads = [str(cafile) for _context, cafile in ca_bundle_loads]
    try:
        chat.complete(chat_request())
        embedding.embed(request(["one input"]))
    finally:
        chat.close()
        embedding.close()

    assert chat_loads == [str(chat_ca)]
    assert embedding_loads == [str(embedding_ca)]
    assert seen["chat"].url.port == 1034
    assert seen["embedding"].url.port == 1035
    assert seen["chat"].headers["authorization"] == f"Bearer {IIT_TEST_KEY}"
    assert seen["embedding"].headers["authorization"] == f"Bearer {IIT_EMBEDDING_TEST_KEY}"
    assert IIT_EMBEDDING_TEST_KEY not in str(seen["chat"].headers)
    assert IIT_TEST_KEY not in str(seen["embedding"].headers)


@pytest.mark.parametrize("reported", [WIRE_MODEL, MODEL])
def test_accepts_either_documented_spelling_of_the_model_and_reports_the_canonical_identity(
    reported: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    model, requests = make_model(
        lambda _request: httpx.Response(200, json=payload(model=reported, vectors=[vector()])),
        monkeypatch,
    )
    try:
        result = model.embed(request(["one input"]))
    finally:
        model.close()
    assert json.loads(requests[0].content)["model"] == WIRE_MODEL
    assert result.model_id == MODEL


def test_the_wire_model_is_configurable_but_limited_to_the_bge_small_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model, requests = make_model(
        lambda _request: httpx.Response(200, json=payload(model=MODEL, vectors=[vector()])),
        monkeypatch,
        wire_model=MODEL,
    )
    try:
        model.embed(request(["one input"]))
    finally:
        model.close()
    assert json.loads(requests[0].content)["model"] == MODEL
    with pytest.raises(ConfigurationError):
        config(wire_model="text-embedding-3-small")
    settings = Settings.from_env({**EMBEDDING_ENV, "CII_IIT_EMBEDDING_WIRE_MODEL": MODEL})
    assert IITEmbeddingConfig.from_settings(settings).wire_model == MODEL


def test_a_response_naming_another_model_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    model, _requests = make_model(
        lambda _request: httpx.Response(
            200, json=payload(model="bge-base-en-v1.5", vectors=[vector()])
        ),
        monkeypatch,
    )
    try:
        with pytest.raises(IndexingError) as excinfo:
            model.embed(request(["one input"]))
    finally:
        model.close()
    assert excinfo.value.code is ErrorCode.EMBED_FAILED
    assert excinfo.value.details["failure"] == "schema_invalid"


def test_settings_refuse_embedding_and_qdrant_model_mismatch() -> None:
    settings = Settings.from_env({**EMBEDDING_ENV, "CII_QDRANT_DENSE_MODEL": "some-other-model"})
    with pytest.raises(ConfigurationError) as excinfo:
        IITEmbeddingConfig.from_settings(settings)
    assert "Qdrant dense model" in str(excinfo.value)
