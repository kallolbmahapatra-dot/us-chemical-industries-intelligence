"""IIT BAAI bge-small-en-v1.5 embedding adapter.

The application calls IIT's embedding service through the official OpenAI SDK and an explicit
hardened HTTPX client; Qdrant only stores and retrieves the resulting numeric vectors. This adapter
does not tokenize, truncate, add prefixes, split chunks or decide D06 dense-unit boundaries. Callers
supply final, contract-preprocessed inputs. The service documents a 512-model-token input limit;
D06 requires a pinned tokenizer and measured application budget before client-side token counting
can be claimed. Provider rejection is surfaced without truncation.

Independent service (ADR-0017): the embedding service has its own base URL, API key
(``CII_IIT_EMBEDDING_API_KEY``) and private CA certificate (``CII_IIT_EMBEDDING_CA_BUNDLE_PATH``).
``from_settings`` never falls back to the chat service's key or certificate: a missing embedding
credential is a configuration error, not a reason to send the chat key to another service.

Model naming: ``model`` is the canonical model identity, ``BAAI/bge-small-en-v1.5``. It is what
``EmbeddingResponse.model_id`` reports and what index manifests record, so vectors of one
generation are always labelled the same way. ``wire_model`` is the name the service documents for
the request body (``bge-small-en-v1.5`` in the service quickstart). A response is accepted only
when its ``model`` field equals one of those two spellings; anything else fails closed.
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
from cii.contracts.errors import IndexingError
from cii.contracts.model_gateway import EmbeddingRequest, EmbeddingResponse, TokenUsage
from cii.platform.httpx_guards import (
    header_value_is_safe,
    request_identity_encoding,
    response_guard,
    stamp_deadline,
    unsafe_response_in,
)
from cii.platform.tls import TlsConfigurationError, context_with_private_ca, has_tls_cause

_log = logging.getLogger(__name__)

_PROVIDER = "iit_bge_embeddings"
_MODEL_ID = "BAAI/bge-small-en-v1.5"
_DEFAULT_WIRE_MODEL = "bge-small-en-v1.5"
_ENDPOINT_PATH = "/embeddings"
_MAX_BATCH_SIZE = 16
_MAX_REQUEST_TIMEOUT_S = 120.0
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class IITEmbeddingConfig:
    """Configuration for the independent IIT embedding endpoint."""

    base_url: str
    model: str
    dimensions: int
    api_key: str = field(repr=False)
    ca_bundle_path: str
    connect_timeout_s: float = 10.0
    wire_model: str = _DEFAULT_WIRE_MODEL

    def __post_init__(self) -> None:
        validate_https_base_url(self.base_url, "IIT embedding base URL")
        if self.model != _MODEL_ID:
            raise ConfigurationError("IIT embedding model must be BAAI/bge-small-en-v1.5")
        if self.wire_model not in (_DEFAULT_WIRE_MODEL, _MODEL_ID):
            raise ConfigurationError(
                "IIT embedding wire model must be bge-small-en-v1.5 or BAAI/bge-small-en-v1.5"
            )
        if not self.api_key.strip() or not header_value_is_safe(self.api_key):
            raise ConfigurationError(
                "IIT embedding API key must contain only safe printable ASCII"
            )
        if not self.ca_bundle_path.strip():
            raise ConfigurationError("IIT embedding CA bundle path must not be empty")
        if self.dimensions != 384:
            raise ConfigurationError("IIT BGE embedding dimensions must be 384")
        if not 0 < self.connect_timeout_s <= 60:
            raise ConfigurationError("IIT embedding connect timeout must be greater than 0 and at most 60")

    @classmethod
    def from_settings(cls, settings: Settings) -> IITEmbeddingConfig:
        missing = settings.missing_iit_embedding_requirements()
        if missing:
            raise ConfigurationError(
                "IIT embedding provider is not configured; missing: " + ", ".join(missing)
            )
        if settings.qdrant_dense_model != settings.iit_embedding_model:
            raise ConfigurationError(
                "Qdrant dense model must match the configured IIT embedding model"
            )
        if settings.qdrant_dense_dimensions != settings.iit_embedding_dimensions:
            raise ConfigurationError(
                "Qdrant dense dimensions must match the configured IIT embedding dimensions"
            )
        assert settings.iit_embedding_api_key is not None
        assert settings.iit_embedding_ca_bundle_path is not None
        return cls(
            base_url=settings.iit_embedding_base_url,
            model=settings.iit_embedding_model,
            dimensions=settings.iit_embedding_dimensions,
            api_key=settings.iit_embedding_api_key,
            ca_bundle_path=settings.iit_embedding_ca_bundle_path,
            connect_timeout_s=float(settings.iit_connect_timeout_seconds),
            wire_model=settings.iit_embedding_wire_model,
        )

    @property
    def endpoint_url(self) -> str:
        return self.base_url.rstrip("/") + _ENDPOINT_PATH


_SDK_RAW_RESPONSE_HEADER = "x-stainless-raw-response"


def _strip_vendor_headers(request: httpx.Request) -> None:
    for name in list(request.headers.keys()):
        lowered = name.lower()
        if lowered == _SDK_RAW_RESPONSE_HEADER:
            continue
        if lowered.startswith(("x-stainless", "openai-")):
            del request.headers[name]


def build_http_client(
    config: IITEmbeddingConfig,
    ssl_context: ssl.SSLContext,
    *,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    """Build a verified, bounded client without ambient proxy configuration."""
    return httpx.Client(
        verify=ssl_context,
        timeout=httpx.Timeout(
            _MAX_REQUEST_TIMEOUT_S, connect=config.connect_timeout_s
        ),
        follow_redirects=False,
        trust_env=False,
        transport=transport,
        event_hooks={
            "request": [_strip_vendor_headers, request_identity_encoding, stamp_deadline],
            "response": [response_guard(_MAX_RESPONSE_BYTES)],
        },
    )


def _failure(
    code: ErrorCode,
    *,
    retryable: bool,
    failure: str,
    message: str,
    **details: Any,
) -> IndexingError:
    return IndexingError(
        code,
        retryable=retryable,
        user_message=message,
        details={"provider": _PROVIDER, "failure": failure, **details},
    )


def _status_failure(status: int) -> IndexingError:
    if status in (401, 403):
        return _failure(
            ErrorCode.EMBED_FAILED,
            retryable=False,
            failure="authentication",
            message="The IIT embedding service rejected the configured credentials.",
            http_status=status,
        )
    if status == 429:
        return _failure(
            ErrorCode.EMBED_FAILED,
            retryable=True,
            failure="rate_limited",
            message="The IIT embedding service is rate limiting requests.",
            http_status=status,
        )
    if status >= 500:
        return _failure(
            ErrorCode.EMBED_FAILED,
            retryable=True,
            failure="unavailable",
            message="The IIT embedding service is temporarily unavailable.",
            http_status=status,
        )
    return _failure(
        ErrorCode.EMBED_FAILED,
        retryable=False,
        failure="request_rejected",
        message="The IIT embedding service rejected the embedding request.",
        http_status=status,
    )


class IITEmbeddingModel:
    """Validated synchronous adapter for IIT's OpenAI-compatible embeddings endpoint."""

    def __init__(
        self,
        config: IITEmbeddingConfig,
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
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="ca_bundle_unreadable",
                message="The IIT embedding CA bundle could not be loaded; TLS cannot be verified.",
            )
        self._config = config
        self._clock = clock
        self._http = build_http_client(config, ssl_context, transport=transport)
        self._client = openai.OpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            max_retries=0,
            timeout=httpx.Timeout(
                _MAX_REQUEST_TIMEOUT_S, connect=config.connect_timeout_s
            ),
            http_client=self._http,
            default_headers={"User-Agent": f"cii/{__version__}"},
        )

    def __repr__(self) -> str:
        return (
            f"IITEmbeddingModel(base_url={self._config.base_url!r}, "
            f"model={self._config.model!r}, wire_model={self._config.wire_model!r}, "
            f"dimensions={self._config.dimensions})"
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    @property
    def model(self) -> str:
        return self._config.model

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """Embed 1–16 final-preprocessed inputs, preserving input order exactly."""
        if not 1 <= len(request.inputs) <= _MAX_BATCH_SIZE:
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="batch_size",
                message="An IIT embedding request must contain between 1 and 16 texts.",
            )
        if any(not text.strip() or "\x00" in text for text in request.inputs):
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="invalid_input",
                message="Embedding inputs must be non-empty text without NUL characters.",
            )

        timeout_s = min(float(request.timeout_s), _MAX_REQUEST_TIMEOUT_S)
        started = self._clock()
        error: IndexingError | None = None
        response_body: bytes = b""
        try:
            raw_response = self._client.embeddings.with_raw_response.create(
                model=self._config.wire_model,
                input=request.inputs,
                encoding_format="float",
                timeout=httpx.Timeout(
                    timeout_s,
                    connect=min(self._config.connect_timeout_s, timeout_s),
                ),
            )
            response_body = raw_response.http_response.content
        except openai.APIStatusError as exc:
            error = _status_failure(exc.status_code)
        except openai.APITimeoutError:
            error = _failure(
                ErrorCode.EMBED_FAILED,
                retryable=True,
                failure="timeout",
                message="The IIT embedding service did not respond within the timeout.",
            )
        except openai.APIConnectionError as exc:
            refused = unsafe_response_in(exc)
            if refused is not None:
                error = _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    failure="response_too_large" if refused.reason == "too_large" else "content_encoding_refused",
                    message="The IIT embedding service returned a response CII refuses to read.",
                )
            elif has_tls_cause(exc):
                error = _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    failure="tls",
                    message="TLS verification of the IIT embedding service failed.",
                )
            else:
                error = _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=True,
                    failure="connection",
                    message="The IIT embedding service is unreachable.",
                )
        except openai.OpenAIError:
            error = _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="client_error",
                message="The IIT embedding client failed unexpectedly.",
            )
        except Exception:  # noqa: BLE001 - never leak transport or serialization details
            error = _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="client_error",
                message="The IIT embedding client failed unexpectedly.",
            )

        if error is not None:
            _log.warning(
                "iit_embedding call failed code=%s retryable=%s failure=%s",
                error.code.value,
                error.retryable,
                error.details.get("failure"),
            )
            raise error from None

        payload: Any = None
        try:
            payload = json.loads(response_body)
        except (ValueError, UnicodeDecodeError, RecursionError, AssertionError):
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="malformed_json",
                message="The IIT embedding service returned malformed JSON.",
            ) from None

        return self._parse_response(
            payload,
            expected_count=len(request.inputs),
            inputs=request.inputs,
            latency_ms=max(0, round((self._clock() - started) * 1000)),
        )

    def _parse_response(
        self, payload: Any, *, expected_count: int, inputs: list[str], latency_ms: int
    ) -> EmbeddingResponse:
        if not isinstance(payload, dict):
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="schema_invalid",
                message="The IIT embedding response has an unexpected shape.",
            )
        reported_model = payload.get("model")
        data = payload.get("data")
        if (
            reported_model not in (self._config.wire_model, self._config.model)
            or not isinstance(data, list)
            or len(data) != expected_count
        ):
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="schema_invalid",
                message="The IIT embedding response does not match the requested model and batch.",
            )

        vectors: list[list[float] | None] = [None] * expected_count
        for item in data:
            if not isinstance(item, dict):
                raise _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    failure="schema_invalid",
                    message="The IIT embedding response contains an invalid item.",
                )
            index = item.get("index")
            vector = item.get("embedding")
            if (
                not isinstance(index, int)
                or isinstance(index, bool)
                or not 0 <= index < expected_count
                or vectors[index] is not None
                or not isinstance(vector, list)
            ):
                raise _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    failure="ordering_or_shape",
                    message="The IIT embedding response has missing, duplicate or invalid items.",
                )
            if len(vector) != self._config.dimensions:
                raise _failure(
                    ErrorCode.EMBED_DIM_MISMATCH,
                    retryable=False,
                    failure="dimension_mismatch",
                    message="The IIT embedding service returned a vector with the wrong dimensions.",
                    expected_dimensions=self._config.dimensions,
                    actual_dimensions=len(vector),
                )
            converted: list[float] = []
            for value in vector:
                if isinstance(value, bool) or not isinstance(value, int | float):
                    raise _failure(
                        ErrorCode.EMBED_FAILED,
                        retryable=False,
                        failure="non_numeric_vector",
                        message="The IIT embedding service returned a non-numeric vector value.",
                    )
                try:
                    number = float(value)
                except (OverflowError, ValueError):
                    raise _failure(
                        ErrorCode.EMBED_FAILED,
                        retryable=False,
                        failure="non_finite_vector",
                        message="The IIT embedding service returned an invalid numeric value.",
                    ) from None
                if not math.isfinite(number):
                    raise _failure(
                        ErrorCode.EMBED_FAILED,
                        retryable=False,
                        failure="non_finite_vector",
                        message="The IIT embedding service returned a non-finite vector value.",
                    )
                converted.append(number)
            try:
                squared_norm = math.fsum(value * value for value in converted)
            except (OverflowError, ValueError):
                squared_norm = math.inf
            if not math.isfinite(squared_norm) or squared_norm <= 0.0:
                raise _failure(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    failure="invalid_vector_norm",
                    message="The IIT embedding service returned a zero or invalid vector.",
                )
            vectors[index] = converted

        if any(vector is None for vector in vectors):
            raise _failure(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                failure="incomplete_batch",
                message="The IIT embedding service returned an incomplete batch.",
            )
        return EmbeddingResponse(
            vectors=[vector for vector in vectors if vector is not None],
            model_id=self._config.model,  # canonical identity, whatever spelling the wire used
            dimension=self._config.dimensions,
            latency_ms=latency_ms,
            usage=self._usage(payload.get("usage"), inputs),
        )

    @staticmethod
    def _usage(raw: Any, inputs: list[str]) -> TokenUsage:
        """Use provider-reported prompt usage, else ADR-0013's deterministic estimate."""
        prompt_tokens = raw.get("prompt_tokens") if isinstance(raw, dict) else None
        if (
            isinstance(prompt_tokens, int)
            and not isinstance(prompt_tokens, bool)
            and prompt_tokens >= 0
        ):
            return TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=0,
                estimated=False,
            )
        estimated = math.ceil(sum(len(value) for value in inputs) / 4)
        return TokenUsage(
            prompt_tokens=estimated,
            completion_tokens=0,
            estimated=True,
        )


__all__ = ["IITEmbeddingConfig", "IITEmbeddingModel", "build_http_client"]
