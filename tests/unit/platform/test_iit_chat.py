"""IIT chat adapter: construction, request shape, responses, failures and secret handling.

All HTTP traffic goes to ``httpx.MockTransport``; no request leaves the process.
"""

from __future__ import annotations

import json
import logging
import ssl
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from cii.config import ConfigurationError, Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.platform.models.gateway import ChatModel
from cii.platform.models.iit_chat import (
    ChatCapabilities,
    IITChatConfig,
    IITChatModel,
    build_http_client,
)
from cii.platform.tls import context_with_private_ca
from tests.helpers import (
    BASE_ENV,
    IIT_TEST_KEY,
    TEST_CA_BUNDLE,
    chat_request,
    completion_payload,
    iit_config,
)

UPSTREAM_SECRET_BODY = "upstream-detail-must-not-leak"

Handler = Callable[[httpx.Request], httpx.Response]


class Recorder:
    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def make_model(handler: Handler, **config_overrides: Any) -> tuple[IITChatModel, Recorder]:
    recorder = Recorder(handler)
    ticks = iter([10.0, 10.25, 20.0, 20.5, 30.0, 30.5])
    model = IITChatModel(
        iit_config(**config_overrides),
        transport=httpx.MockTransport(recorder),
        clock=lambda: next(ticks),
    )
    return model, recorder


def json_response(payload: Any, status: int = 200) -> Handler:
    return lambda _request: httpx.Response(status, json=payload)


def raising(exc: Exception) -> Handler:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def tls_failure(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("handshake failed") from ssl.SSLCertVerificationError(
        "certificate verify failed"
    )


# --- configuration and construction -------------------------------------------------------


def test_config_from_settings_requires_key_and_ca_bundle_without_echoing_values() -> None:
    with pytest.raises(ConfigurationError) as caught:
        IITChatConfig.from_settings(Settings.from_env(BASE_ENV))
    assert "CII_IIT_API_KEY" in str(caught.value)
    assert "CII_IIT_CA_BUNDLE_PATH" in str(caught.value)


def test_config_from_settings_maps_values_and_hides_key() -> None:
    settings = Settings.from_env({
        **BASE_ENV,
        "CII_IIT_API_KEY": IIT_TEST_KEY,
        "CII_IIT_CA_BUNDLE_PATH": TEST_CA_BUNDLE,
        "CII_IIT_CONNECT_TIMEOUT_SECONDS": "7",
    })
    config = IITChatConfig.from_settings(settings)
    assert config.base_url == "https://103.42.50.41:1034/v1"
    assert config.model == "Qwen/Qwen3-8B"
    assert config.connect_timeout_s == 7.0
    assert config.capabilities == ChatCapabilities(disable_thinking=True)  # Qwen3 default
    assert IIT_TEST_KEY not in repr(config)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"base_url": "http://iit.example.test/v1"}, "HTTPS"),
        ({"model": " "}, "model"),
        ({"api_key": ""}, "API key"),
        ({"ca_bundle_path": ""}, "CA bundle"),
        ({"connect_timeout_s": 0}, "connect timeout"),
        ({"connect_timeout_s": 61}, "connect timeout"),
    ],
)
def test_config_rejects_invalid_values(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        iit_config(**overrides)


def test_construction_makes_no_request_and_satisfies_the_port() -> None:
    model, recorder = make_model(json_response(completion_payload()))
    assert isinstance(model, ChatModel)
    assert recorder.requests == []
    assert IIT_TEST_KEY not in repr(model)
    model.close()


def test_unreadable_ca_bundle_is_a_non_retryable_tls_error(tmp_path) -> None:
    with pytest.raises(ModelError) as caught:
        IITChatModel(iit_config(ca_bundle_path=str(tmp_path / "missing-ca.crt")))
    assert caught.value.code is ErrorCode.LLM_TLS_ERROR
    assert caught.value.retryable is False
    assert caught.value.details["failure"] == "ca_bundle_unreadable"
    assert "missing-ca" not in str(caught.value.to_payload())
    assert caught.value.__context__ is None and caught.value.__cause__ is None


def test_http_client_verifies_tls_with_the_private_ca_and_bounds_timeouts() -> None:
    config = iit_config(connect_timeout_s=4.0)
    context = context_with_private_ca(config.ca_bundle_path)
    client = build_http_client(config, context)
    try:
        used = client._transport._pool._ssl_context  # pinned httpx 0.28 / httpcore 1.0 internals
        assert used is context
        assert used.verify_mode == ssl.CERT_REQUIRED and used.check_hostname
        assert client.timeout.connect == 4.0
        assert client.timeout.read == 120.0
        assert client.follow_redirects is False
    finally:
        client.close()


# --- request shape -----------------------------------------------------------------------


def test_request_targets_chat_completions_with_contract_fields_only() -> None:
    model, recorder = make_model(json_response(completion_payload()))
    model.complete(chat_request(temperature=0.2, json_mode=True))
    request = recorder.requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://iit.example.test/v1/chat/completions"
    body = json.loads(request.content)
    assert body == {
        "model": "Qwen/Qwen3-8B",
        "messages": [
            {"role": "system", "content": "You answer from evidence only."},
            {"role": "user", "content": "Summarize the risk factors."},
        ],
        "max_tokens": 64,
    }


def test_optional_parameters_are_sent_only_when_capabilities_allow() -> None:
    model, recorder = make_model(
        json_response(completion_payload()),
        capabilities=ChatCapabilities(temperature_supported=True, json_mode_supported=True),
    )
    model.complete(chat_request(temperature=0.2, json_mode=True))
    body = json.loads(recorder.requests[0].content)
    assert body["temperature"] == 0.2
    assert body["response_format"] == {"type": "json_object"}


def test_qwen3_thinking_is_switched_off_on_the_last_user_turn_when_configured() -> None:
    model, recorder = make_model(
        json_response(completion_payload()),
        capabilities=ChatCapabilities(disable_thinking=True),
    )
    model.complete(chat_request())
    messages = json.loads(recorder.requests[0].content)["messages"]
    assert messages[0] == {"role": "system", "content": "You answer from evidence only."}
    assert messages[1] == {"role": "user", "content": "Summarize the risk factors.\n/no_think"}


def test_thinking_is_switched_off_by_default_for_qwen3_models_only() -> None:
    base = {"CII_SEC_USER_AGENT_ORG": "CII", "CII_SEC_USER_AGENT_EMAIL": "ops@cii-test.dev"}
    assert Settings.from_env(base).iit_chat_disable_thinking is True
    other = Settings.from_env({**base, "CII_IIT_MODEL": "meta/llama-3"})
    assert other.iit_chat_disable_thinking is False
    forced = Settings.from_env({**base, "CII_IIT_CHAT_DISABLE_THINKING": "false"})
    assert forced.iit_chat_disable_thinking is False


def test_headers_carry_bearer_auth_and_no_vendor_telemetry(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_ORG_ID", "org-should-not-be-sent")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-should-not-be-sent")
    model, recorder = make_model(json_response(completion_payload()))
    model.complete(chat_request())
    headers = {name.lower(): value for name, value in recorder.requests[0].headers.items()}
    assert headers["authorization"] == f"Bearer {IIT_TEST_KEY}"
    assert headers["user-agent"].startswith("cii/")
    leaked = {name for name in headers if name.startswith(("openai-", "x-stainless"))}
    assert leaked <= {"x-stainless-raw-response"}
    assert "org-should-not-be-sent" not in json.dumps(headers)


def test_per_request_timeout_is_bounded_by_the_request_and_connect_setting() -> None:
    model, recorder = make_model(json_response(completion_payload()), connect_timeout_s=5.0)
    model.complete(chat_request(timeout_s=30))
    model.complete(chat_request(timeout_s=2))
    first, second = (request.extensions["timeout"] for request in recorder.requests)
    assert first == {"connect": 5.0, "read": 30.0, "write": 30.0, "pool": 30.0}
    assert second == {"connect": 2.0, "read": 2.0, "write": 2.0, "pool": 2.0}


# --- successful responses ----------------------------------------------------------------


def test_successful_completion_is_sanitized_and_measured() -> None:
    payload = completion_payload(
        "<think>internal plan</think>\n\nThe filing lists three risks.",
        usage={"prompt_tokens": 120, "completion_tokens": 18, "total_tokens": 138},
    )
    model, _ = make_model(json_response(payload))
    response = model.complete(chat_request())
    assert response.text == "The filing lists three risks."
    assert response.raw_reasoning_present is True
    assert response.finish_reason == "stop"
    assert response.model_id == "Qwen/Qwen3-8B"
    assert response.latency_ms == 250
    assert (response.usage.prompt_tokens, response.usage.completion_tokens) == (120, 18)
    assert response.usage.estimated is False


def test_reasoning_content_field_is_flagged_but_never_returned() -> None:
    payload = completion_payload(
        "Answer.", extra_message={"reasoning_content": "hidden chain of thought"}
    )
    model, _ = make_model(json_response(payload))
    response = model.complete(chat_request())
    assert response.text == "Answer."
    assert response.raw_reasoning_present is True
    assert "hidden chain" not in response.model_dump_json()


@pytest.mark.parametrize("usage", [None, {"prompt_tokens": None}, {"prompt_tokens": -1,
                                                                    "completion_tokens": 2}])
def test_missing_or_invalid_usage_is_estimated_and_flagged(usage: Any) -> None:
    payload = completion_payload("x" * 9, usage=usage)
    model, _ = make_model(json_response(payload))
    response = model.complete(chat_request(messages=[{"role": "user", "content": "y" * 10}]))
    assert response.usage.estimated is True
    assert (response.usage.prompt_tokens, response.usage.completion_tokens) == (3, 3)


def test_null_content_is_a_valid_empty_answer_with_its_finish_reason() -> None:
    # OpenAI chat-completions allows content: null, e.g. when a reasoning model spends the
    # whole max_tokens budget on reasoning.
    payload = completion_payload(
        None, finish_reason="length",
        extra_message={"reasoning_content": "r" * 40},
    )
    model, _ = make_model(json_response(payload))
    response = model.complete(chat_request(messages=[{"role": "user", "content": "q" * 8}]))
    assert response.text == ""
    assert response.finish_reason == "length"
    assert response.raw_reasoning_present is True
    # No usage reported: the estimate counts the reasoning text as completion tokens.
    assert response.usage.estimated is True
    assert (response.usage.prompt_tokens, response.usage.completion_tokens) == (2, 10)


def test_estimate_includes_reasoning_text_alongside_content() -> None:
    payload = completion_payload("a" * 8, extra_message={"reasoning": "b" * 8})
    model, _ = make_model(json_response(payload))
    usage = model.complete(chat_request(messages=[{"role": "user", "content": "q"}])).usage
    assert (usage.completion_tokens, usage.estimated) == (4, True)


def test_available_models_and_configured_model_check() -> None:
    model, recorder = make_model(
        json_response({"object": "list", "data": [{"id": "Qwen/Qwen3-8B"}, {"id": 7}, "bad"]})
    )
    assert model.available_models() == ("Qwen/Qwen3-8B",)
    assert model.configured_model_listed() is True
    assert recorder.requests[0].method == "GET"
    assert str(recorder.requests[0].url) == "https://iit.example.test/v1/models"


def test_configured_model_missing_from_list() -> None:
    model, _ = make_model(json_response({"data": [{"id": "other/model"}]}))
    assert model.configured_model_listed() is False


# --- failures ----------------------------------------------------------------------------


def _status(status: int, body: str = UPSTREAM_SECRET_BODY) -> Handler:
    return lambda _request: httpx.Response(status, text=body)


FAILURES = [
    ("auth_401", _status(401), ErrorCode.LLM_HTTP_4XX, False, "authentication"),
    ("auth_403", _status(403), ErrorCode.LLM_HTTP_4XX, False, "authentication"),
    ("rate_limited", _status(429), ErrorCode.LLM_RATE_LIMITED, True, "rate_limited"),
    (
        "context_overflow",
        _status(400, "This model's maximum context length is 32768 tokens."),
        ErrorCode.LLM_CONTEXT_OVERFLOW,
        False,
        "context_overflow",
    ),
    ("bad_request", _status(400), ErrorCode.LLM_HTTP_4XX, False, "http_client_error"),
    ("not_found", _status(404), ErrorCode.LLM_HTTP_4XX, False, "http_client_error"),
    ("server_error", _status(500), ErrorCode.LLM_HTTP_5XX, True, "unavailable"),
    ("unavailable", _status(503), ErrorCode.LLM_HTTP_5XX, True, "unavailable"),
    (
        "redirect_not_followed",
        lambda _r: httpx.Response(302, headers={"location": "https://elsewhere.example/"}),
        ErrorCode.LLM_HTTP_4XX,
        False,
        "http_client_error",
    ),
    ("connect_timeout", raising(httpx.ConnectTimeout("t")), ErrorCode.LLM_TIMEOUT, True, "timeout"),
    ("read_timeout", raising(httpx.ReadTimeout("t")), ErrorCode.LLM_TIMEOUT, True, "timeout"),
    ("connection", raising(httpx.ConnectError("refused")), ErrorCode.LLM_HTTP_5XX, True,
     "connection"),
    ("tls", tls_failure, ErrorCode.LLM_TLS_ERROR, False, "tls"),
    (
        "not_json",
        lambda _r: httpx.Response(200, text=UPSTREAM_SECRET_BODY),
        ErrorCode.LLM_MALFORMED_JSON,
        False,
        "malformed_response",
    ),
]


@pytest.mark.parametrize(
    ("case", "handler", "code", "retryable", "failure"),
    FAILURES,
    ids=[case[0] for case in FAILURES],
)
def test_failures_are_translated_and_sanitized(
    case: str, handler: Handler, code: ErrorCode, retryable: bool, failure: str
) -> None:
    model, recorder = make_model(handler)
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    error = caught.value
    assert error.code is code
    assert error.retryable is retryable
    assert error.details["failure"] == failure
    assert error.details["provider"] == "iit_chat"
    rendered = f"{error} {error!r} {error.to_payload().model_dump_json()}"
    assert IIT_TEST_KEY not in rendered
    assert UPSTREAM_SECRET_BODY not in rendered
    assert error.__cause__ is None
    assert error.__context__ is None
    assert len(recorder.requests) == 1  # no SDK retries, no redirect following


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {"model": "Qwen/Qwen3-8B"},
        completion_payload(model=None),
        completion_payload(model=""),
        {**completion_payload(), "choices": []},
        {**completion_payload(), "choices": ["not an object"]},
        completion_payload(content=["list"]),
        completion_payload(content={"text": "object"}),
        {**completion_payload(), "choices": [{"message": "not an object"}]},
        completion_payload(finish_reason=7),
        {**completion_payload(), "choices": [{"finish_reason": "stop"}]},
    ],
)
def test_malformed_completion_shapes_fail_closed(payload: Any) -> None:
    model, _ = make_model(json_response(payload))
    with pytest.raises(ModelError) as caught:
        model.complete(chat_request())
    assert caught.value.code is ErrorCode.LLM_SCHEMA_INVALID
    assert caught.value.retryable is False


def test_model_list_failures_use_the_same_translation() -> None:
    model, _ = make_model(_status(401))
    with pytest.raises(ModelError) as caught:
        model.available_models()
    assert caught.value.details["failure"] == "authentication"
    model, _ = make_model(json_response({"data": "not a list"}))
    with pytest.raises(ModelError) as caught:
        model.available_models()
    assert caught.value.code is ErrorCode.LLM_SCHEMA_INVALID


def test_credentials_never_appear_in_logs(caplog) -> None:
    caplog.set_level(logging.DEBUG)
    model, _ = make_model(json_response(completion_payload()))
    model.complete(chat_request())
    model, _ = make_model(_status(401))
    with pytest.raises(ModelError):
        model.complete(chat_request())
    assert caplog.records, "expected SDK/adapter log records to inspect"
    assert IIT_TEST_KEY not in caplog.text
    assert UPSTREAM_SECRET_BODY not in caplog.text


def test_prompts_and_completions_are_not_logged_at_info(caplog) -> None:
    """K §7 / T-17: model prompts and completions are not logged at INFO (or above).

    Covers the adapter's own logger and the third-party loggers it drives (``openai``, ``httpx``).
    Known limit, recorded as AMB-21: at DEBUG the OpenAI SDK logs its request options, which
    include the message content. K §7 requires DEBUG prompt logging to be disabled in ``prod`` by
    configuration validation; CII has no logging configuration yet, so that control belongs to
    the observability work and is not claimed here.
    """
    prompt, answer = "PROMPT-CANARY-must-not-be-logged", "COMPLETION-CANARY-must-not-be-logged"
    caplog.set_level(logging.INFO)
    model, _ = make_model(json_response(completion_payload(answer)))
    model.complete(chat_request(messages=[{"role": "user", "content": prompt}]))
    model, _ = make_model(_status(500))
    with pytest.raises(ModelError):
        model.complete(chat_request(messages=[{"role": "user", "content": prompt}]))
    assert caplog.records, "expected INFO-level SDK/httpx/adapter records to inspect"
    assert prompt not in caplog.text
    assert answer not in caplog.text
