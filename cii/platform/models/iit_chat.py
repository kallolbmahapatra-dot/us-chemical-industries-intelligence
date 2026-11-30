"""IIT ``Qwen/Qwen3-8B`` chat-completions adapter (ADR-0017 D-06; ADR-0013 decisions 1, 4, 6).

Implementation of the ``ChatModel`` port over the official OpenAI Python SDK (pinned 2.x) with an
explicit ``httpx`` client:

* TLS: system trust store plus the configured IIT CA bundle, ``CERT_REQUIRED``, hostname check on;
  verification cannot be disabled (K §4, T-15).
* No SDK retries (``max_retries=0``); CII owns retries and back-off (ADR-0013).
* Bounded timeouts: a connect bound from configuration, per-operation bounds from
  ``ChatRequest.timeout_s`` (at most 120 s, F §3) and a deadline check of the same length once the
  response headers have arrived (``cii.platform.httpx_guards``). This is not a strict total
  deadline: a peer that trickles *headers* is not stopped by it (AMB-19); the measured bounds are
  in the guards module and the verification report.
* Bounded responses: uncompressed only, at most 2 MiB; anything else is refused. No proxy
  setting is taken from the process environment (``trust_env=False``, AMB-20).
* Vendor telemetry and organisation headers are stripped before sending (minimum disclosure).
* Responses are validated by CII, not trusted: malformed JSON and missing fields fail closed.
* Errors are ``ModelError`` with conventions §3.7 codes. They are raised outside the ``except``
  block, so no library exception, request, header or response body is chained to them.

Endpoint compatibility (A-01) is not verified by this module's unit tests: the IIT endpoint
requires credentials and a private CA that are not available to CI. The live checks are the
preflight P-CHAT-01 … P-CHAT-04; see docs/implementation/pr5-integration-persistence-foundation.md.
"""

from __future__ import annotations

import json
import logging
import math
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Self

import httpx
import openai

from cii import __version__
from cii.config import ConfigurationError, Settings, validate_https_base_url
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.contracts.model_gateway import ChatRequest, ChatResponse, TokenUsage
from cii.platform.httpx_guards import (
    header_value_is_safe,
    request_identity_encoding,
    response_guard,
    stamp_deadline,
    unsafe_response_in,
)
from cii.platform.models.sanitize import strip_reasoning
from cii.platform.tls import TlsConfigurationError, context_with_private_ca, has_tls_cause

_log = logging.getLogger(__name__)

_PROVIDER = "iit_chat"
_MAX_REQUEST_TIMEOUT_S = 120.0  # F §3 ChatRequest.timeout_s upper bound
_MODELS_LIST_TIMEOUT_S = 30.0
_BODY_SNIFF_LIMIT = 4096
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # max_tokens <= 4096, so a completion is tens of kilobytes
_CONTEXT_OVERFLOW_MARKERS = (
    "context length",
    "context window",
    "maximum context",
    "too many tokens",
    "prompt is too long",
)
# The SDK reads this header back from the request object to decide whether to return the raw
# response, so it is the only SDK header kept. Its value is the constant "true".
_SDK_RAW_RESPONSE_HEADER = "x-stainless-raw-response"


@dataclass(frozen=True, slots=True)
class ChatCapabilities:
    """Capability flags (ADR-0013 decision 3). Defaults are fail-safe until preflight measures them."""

    temperature_supported: bool = False
    json_mode_supported: bool = False
    # Qwen3 thinks by default. CII's output caps (classifier 50, planner 400, synthesis 700 tokens)
    # sit inside the provider's 8,192-token window, and a reasoning trace can spend the whole cap,
    # leaving an empty answer after the <think> block is stripped. When set, the documented Qwen3
    # soft switch ``/no_think`` is appended to the last user turn. It is plain prompt text, so no
    # server can reject it (unlike the vLLM-only ``chat_template_kwargs``).
    disable_thinking: bool = False


@dataclass(frozen=True, slots=True)
class IITChatConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False)
    ca_bundle_path: str
    connect_timeout_s: float = 10.0
    capabilities: ChatCapabilities = field(default_factory=ChatCapabilities)

    def __post_init__(self) -> None:
        validate_https_base_url(self.base_url, "IIT base URL")
        if not self.model.strip():
            raise ConfigurationError("IIT model ID must not be empty")
        if not self.api_key.strip():
            raise ConfigurationError("IIT API key must not be empty")
        if not header_value_is_safe(self.api_key):
            raise ConfigurationError(
                "IIT API key must contain only printable ASCII characters and no whitespace"
            )
        if not self.ca_bundle_path.strip():
            raise ConfigurationError("IIT CA bundle path must not be empty")
        if not 0 < self.connect_timeout_s <= 60:
            raise ConfigurationError("IIT connect timeout must be greater than 0 and at most 60")

    @classmethod
    def from_settings(
        cls, settings: Settings, *, capabilities: ChatCapabilities | None = None
    ) -> IITChatConfig:
        missing = settings.missing_iit_requirements()
        if missing:
            raise ConfigurationError(
                "IIT chat provider is not configured; missing: " + ", ".join(missing)
            )
        assert settings.iit_api_key is not None and settings.iit_ca_bundle_path is not None
        return cls(
            base_url=settings.iit_base_url,
            model=settings.iit_model,
            api_key=settings.iit_api_key,
            ca_bundle_path=settings.iit_ca_bundle_path,
            connect_timeout_s=float(settings.iit_connect_timeout_seconds),
            capabilities=capabilities
            or ChatCapabilities(disable_thinking=settings.iit_chat_disable_thinking),
        )


NO_THINK_SWITCH = "/no_think"


def _with_no_think(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append the Qwen3 ``/no_think`` soft switch to the last user turn (else the last turn)."""
    if not messages:
        return messages
    target = max(
        (i for i, m in enumerate(messages) if m.get("role") == "user"), default=len(messages) - 1
    )
    content = messages[target].get("content")
    if not isinstance(content, str) or content.rstrip().endswith(NO_THINK_SWITCH):
        return messages
    updated = list(messages)
    updated[target] = {**messages[target], "content": f"{content.rstrip()}\n{NO_THINK_SWITCH}"}
    return updated


def _strip_vendor_headers(request: httpx.Request) -> None:
    for name in list(request.headers.keys()):
        lowered = name.lower()
        if lowered == _SDK_RAW_RESPONSE_HEADER:
            continue
        if lowered.startswith(("x-stainless", "openai-")):
            del request.headers[name]


def build_http_client(
    config: IITChatConfig,
    ssl_context: ssl.SSLContext,
    *,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    """The explicit httpx client required by ADR-0013 decision 1."""
    return httpx.Client(
        verify=ssl_context,
        timeout=httpx.Timeout(_MAX_REQUEST_TIMEOUT_S, connect=config.connect_timeout_s),
        follow_redirects=False,
        # No proxy from the process environment (HTTP(S)_PROXY, ALL_PROXY, NO_PROXY or, on macOS
        # and Windows, the system proxy settings): the route of a request that carries the API
        # key is decided by CII's own configuration only (AMB-20).
        trust_env=False,
        transport=transport,
        event_hooks={
            "request": [_strip_vendor_headers, request_identity_encoding, stamp_deadline],
            "response": [response_guard(_MAX_RESPONSE_BYTES)],
        },
    )


def _error(
    code: ErrorCode, *, retryable: bool, message: str, failure: str, **details: Any
) -> ModelError:
    return ModelError(
        code,
        retryable=retryable,
        user_message=message,
        details={"provider": _PROVIDER, "failure": failure, **details},
    )


def _status_error(status: int, response: httpx.Response | None) -> ModelError:
    if status in (401, 403):
        return _error(
            ErrorCode.LLM_HTTP_4XX,
            retryable=False,
            message="The IIT chat endpoint rejected the configured credentials.",
            failure="authentication",
            http_status=status,
        )
    if status == 429:
        return _error(
            ErrorCode.LLM_RATE_LIMITED,
            retryable=True,
            message="The IIT chat endpoint is rate limiting requests.",
            failure="rate_limited",
            http_status=status,
        )
    if status in (400, 413, 422) and response is not None:
        sniff = response.text[:_BODY_SNIFF_LIMIT].lower()  # inspected only, never stored
        if any(marker in sniff for marker in _CONTEXT_OVERFLOW_MARKERS):
            return _error(
                ErrorCode.LLM_CONTEXT_OVERFLOW,
                retryable=False,
                message="The request exceeds the IIT model's accepted context.",
                failure="context_overflow",
                http_status=status,
            )
    if status >= 500:
        return _error(
            ErrorCode.LLM_HTTP_5XX,
            retryable=True,
            message="The IIT chat endpoint is unavailable.",
            failure="unavailable",
            http_status=status,
        )
    return _error(
        ErrorCode.LLM_HTTP_4XX,
        retryable=False,
        message="The IIT chat endpoint rejected the request.",
        failure="http_client_error",
        http_status=status,
    )


def _estimate_tokens(chars: int) -> int:
    return math.ceil(chars / 4)  # ADR-0013 decision 6


class IITChatModel:
    """``ChatModel`` adapter for the IIT OpenAI-compatible chat-completions endpoint."""

    def __init__(
        self,
        config: IITChatConfig,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        ssl_context: ssl.SSLContext | None = None
        try:
            ssl_context = context_with_private_ca(config.ca_bundle_path)
        except TlsConfigurationError:
            pass
        if ssl_context is None:
            raise _error(
                ErrorCode.LLM_TLS_ERROR,
                retryable=False,
                message="The IIT CA bundle could not be loaded; TLS cannot be verified.",
                failure="ca_bundle_unreadable",
            )
        self._config = config
        self._clock = clock
        self._http = build_http_client(config, ssl_context, transport=transport)
        self._client = openai.OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            max_retries=0,
            timeout=httpx.Timeout(_MAX_REQUEST_TIMEOUT_S, connect=config.connect_timeout_s),
            http_client=self._http,
            default_headers={"User-Agent": f"cii/{__version__}"},
        )

    def __repr__(self) -> str:
        return f"IITChatModel(base_url={self._config.base_url!r}, model={self._config.model!r})"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    @property
    def model(self) -> str:
        return self._config.model

    def _timeout(self, seconds: float) -> httpx.Timeout:
        bounded = min(seconds, _MAX_REQUEST_TIMEOUT_S)
        return httpx.Timeout(bounded, connect=min(self._config.connect_timeout_s, bounded))

    def _invoke(self, call: Callable[[], Any]) -> Any:
        """Run one SDK call; return the decoded JSON body or raise a sanitized ``ModelError``."""
        error: ModelError | None = None
        content: bytes = b""
        try:
            content = call().http_response.content
        except openai.APIStatusError as exc:
            error = _status_error(exc.status_code, exc.response)
        except openai.APITimeoutError:
            error = _error(
                ErrorCode.LLM_TIMEOUT,
                retryable=True,
                message="The IIT chat endpoint did not respond within the timeout.",
                failure="timeout",
            )
        except openai.APIConnectionError as exc:
            refused = unsafe_response_in(exc)
            if refused is not None:
                error = _error(
                    ErrorCode.LLM_SCHEMA_INVALID,
                    retryable=False,
                    message="The IIT chat endpoint returned a response that CII refuses to read.",
                    failure="response_too_large" if refused.reason == "too_large"
                    else "content_encoding_refused",
                )
            elif has_tls_cause(exc):
                error = _error(
                    ErrorCode.LLM_TLS_ERROR,
                    retryable=False,
                    message="TLS verification of the IIT chat endpoint failed.",
                    failure="tls",
                )
            else:
                # Conventions §3.7 has no LLM connection code; see AMB-02.
                error = _error(
                    ErrorCode.LLM_HTTP_5XX,
                    retryable=True,
                    message="The IIT chat endpoint is unreachable.",
                    failure="connection",
                )
        except openai.OpenAIError:
            error = _error(
                ErrorCode.LLM_HTTP_5XX,
                retryable=False,
                message="The IIT chat client failed unexpectedly.",
                failure="client_error",
            )
        except Exception:  # noqa: BLE001 - F §6 rule 1: no raw library exception escapes
            error = _error(
                ErrorCode.LLM_HTTP_5XX,
                retryable=False,
                message="The IIT chat client failed unexpectedly.",
                failure="client_error",
            )
        if error is not None:
            _log.warning(
                "iit_chat call failed code=%s retryable=%s failure=%s",
                error.code.value,
                error.retryable,
                error.details.get("failure"),
            )
            raise error
        decoded: Any = None
        malformed = False
        try:
            decoded = json.loads(content)
        except (ValueError, UnicodeDecodeError, RecursionError):
            malformed = True
        if malformed:
            raise _error(
                ErrorCode.LLM_MALFORMED_JSON,
                retryable=False,
                message="The IIT chat endpoint returned a response that is not valid JSON.",
                failure="malformed_response",
            )
        return decoded

    def available_models(self) -> tuple[str, ...]:
        """Model IDs from ``GET /models`` (preflight P-CHAT-03)."""
        payload = self._invoke(
            lambda: self._client.models.with_raw_response.list(
                timeout=self._timeout(_MODELS_LIST_TIMEOUT_S)
            )
        )
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise _error(
                ErrorCode.LLM_SCHEMA_INVALID,
                retryable=False,
                message="The IIT model list response has an unexpected shape.",
                failure="schema_invalid",
            )
        return tuple(
            item["id"] for item in data if isinstance(item, dict) and isinstance(item.get("id"), str)
        )

    def configured_model_listed(self) -> bool:
        return self._config.model in self.available_models()

    def _request_body(self, req: ChatRequest) -> dict[str, Any]:
        messages = [{"role": m.role, "content": m.content} for m in req.messages]
        capabilities = self._config.capabilities
        if capabilities.disable_thinking:
            messages = _with_no_think(messages)
        body: dict[str, Any] = {
            "model": self._config.model,
            "messages": messages,
            "max_tokens": req.max_tokens,
        }
        if req.temperature is not None and capabilities.temperature_supported:
            body["temperature"] = req.temperature
        if req.json_mode and capabilities.json_mode_supported:
            body["response_format"] = {"type": "json_object"}
        return body

    def complete(self, req: ChatRequest) -> ChatResponse:
        body = self._request_body(req)
        started = self._clock()
        payload = self._invoke(
            lambda: self._client.chat.completions.with_raw_response.create(
                **body, timeout=self._timeout(req.timeout_s)
            )
        )
        latency_ms = max(0, round((self._clock() - started) * 1000))
        return self._to_response(payload, req, latency_ms)

    def _to_response(self, payload: Any, req: ChatRequest, latency_ms: int) -> ChatResponse:
        invalid = _error(
            ErrorCode.LLM_SCHEMA_INVALID,
            retryable=False,
            message="The IIT chat response does not match the chat-completions schema.",
            failure="schema_invalid",
        )
        if not isinstance(payload, dict):
            raise invalid
        model_id = payload.get("model")
        choices = payload.get("choices")
        if not isinstance(model_id, str) or not model_id.strip():
            raise invalid
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise invalid
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise invalid
        # The chat-completions schema allows ``content: null``: a reasoning model can spend the
        # whole token budget on reasoning and return no answer (``finish_reason == "length"``).
        # That is a valid empty answer, not a schema error; the finish reason explains it.
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise invalid
        finish_reason = choice.get("finish_reason")
        if finish_reason is not None and not isinstance(finish_reason, str):
            raise invalid

        raw_content: str = content or ""
        text, tagged_reasoning = strip_reasoning(raw_content)
        reasoning_fields = [
            message[key]
            for key in ("reasoning_content", "reasoning")
            if isinstance(message.get(key), str) and message[key].strip()
        ]
        return ChatResponse(
            text=text,
            finish_reason=finish_reason,
            model_id=model_id,
            latency_ms=latency_ms,
            usage=self._usage(
                payload.get("usage"), req, raw_content + "".join(reasoning_fields)
            ),
            raw_reasoning_present=tagged_reasoning or bool(reasoning_fields),
        )

    @staticmethod
    def _usage(raw: Any, req: ChatRequest, generated_text: str) -> TokenUsage:
        """Endpoint-reported usage, else ``ceil(chars / 4)`` estimates (ADR-0013 decision 6).

        ``generated_text`` includes reasoning text: reasoning tokens are completion tokens.
        """
        if isinstance(raw, dict):
            prompt, completion = raw.get("prompt_tokens"), raw.get("completion_tokens")
            if (
                isinstance(prompt, int)
                and isinstance(completion, int)
                and not isinstance(prompt, bool)
                and not isinstance(completion, bool)
                and prompt >= 0
                and completion >= 0
            ):
                return TokenUsage(prompt_tokens=prompt, completion_tokens=completion, estimated=False)
        prompt_chars = sum(len(m.content) for m in req.messages)
        return TokenUsage(
            prompt_tokens=_estimate_tokens(prompt_chars),
            completion_tokens=_estimate_tokens(len(generated_text)),
            estimated=True,
        )


__all__ = ["ChatCapabilities", "IITChatConfig", "IITChatModel", "build_http_client"]
