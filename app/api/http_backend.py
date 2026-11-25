"""Real backend: HTTP/JSON over ``httpx`` against the documented ``/api/v1`` routes.

This is the **only** module of the UI that opens a network connection. Hardening (mirrors the backend's own
provider-client rules, ADR-0013):

* TLS verification is always on; an optional private CA bundle may be supplied, verification cannot be disabled.
* Redirects are not followed and ambient proxy settings are ignored.
* Every request has connect/read/write/pool timeouts; response bodies are size-capped.
* Transient failures of *idempotent* operations are retried at most twice with short bounded backoff
  (0.5 s, then 1 s). Non-idempotent operations (submitting a question) are never retried.
* Errors become ``ApiError`` subclasses with user-safe text. Headers, request bodies and raw response bodies are
  never logged and never placed in an exception.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from datetime import date
from enum import Enum
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from api_contract.models import ErrorEnvelope
from api_contract.models.research import QueryStateResponse
from api_contract.routes import REQUEST_ID_HEADER, SESSION_HEADER, Operation

from . import visitor_address
from .errors import (
    GENERIC_MESSAGES,
    ApiAdvisoryRequiredError,
    ApiConnectionError,
    ApiContractError,
    ApiError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiServerError,
    ApiSessionExpiredError,
    ApiTimeoutError,
    ApiValidationError,
)

log = logging.getLogger("cii.ui.api")

MAX_RESPONSE_BYTES = 4 * 1024 * 1024
RETRY_DELAYS_SECONDS = (0.5, 1.0)
RETRYABLE_STATUS = frozenset({502, 503, 504})
MAX_HONOURED_RETRY_AFTER = 5  # seconds; a longer Retry-After is surfaced to the user instead of slept through


def _query_params(model: BaseModel | None) -> list[tuple[str, str]]:
    """Flatten a query model to repeated ``key=value`` pairs (arrays repeat the key); omit unset/None/empty."""
    if model is None:
        return []
    out: list[tuple[str, str]] = []
    for key, value in model.model_dump(mode="python", exclude_none=True).items():
        if isinstance(value, (list, tuple, set)):
            out.extend((key, _scalar(v)) for v in value)
        else:
            out.append((key, _scalar(value)))
    return out


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


class HttpBackend:
    mode = "live"

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 20.0,
        ca_bundle_path: str | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._sleep = sleep
        self._client = httpx.Client(
            base_url=base_url,
            timeout=httpx.Timeout(connect=5.0, read=timeout_seconds, write=10.0, pool=5.0),
            follow_redirects=False,
            trust_env=False,  # no ambient proxy or CA environment variables
            verify=ca_bundle_path if ca_bundle_path else True,
            headers={"Accept": "application/json", "User-Agent": "cii-streamlit-ui/1"},
            transport=transport,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------------------------------------
    def execute(
        self,
        op: Operation,
        *,
        path_params: Mapping[str, str] | None = None,
        query: BaseModel | None = None,
        body: BaseModel | None = None,
        session_id: str | None = None,
    ) -> BaseModel:
        path = op.url_path(**(path_params or {}))
        headers: dict[str, str] = {}
        if op.needs_session and session_id:
            headers[SESSION_HEADER] = session_id
        visitor = visitor_address.current()
        if visitor:  # set per script run only when CII_UI_TRUSTED_PROXY_HOPS > 0
            headers[visitor_address.FORWARDED_FOR] = visitor
        content = body.model_dump_json(exclude_none=True).encode() if body is not None else None
        if content is not None:
            headers["Content-Type"] = "application/json"
        params = _query_params(query)

        attempts = 1 + (len(RETRY_DELAYS_SECONDS) if op.idempotent else 0)
        for attempt in range(attempts):
            try:
                response, payload = self._send(op, path, params, headers, content)
            except (ApiConnectionError, ApiTimeoutError):
                if attempt + 1 < attempts:
                    self._sleep(RETRY_DELAYS_SECONDS[attempt])
                    continue
                raise
            if response.status_code in RETRYABLE_STATUS and attempt + 1 < attempts:
                self._sleep(RETRY_DELAYS_SECONDS[attempt])
                continue
            return self._finish(op, response, payload)
        raise AssertionError("unreachable")  # pragma: no cover

    # ------------------------------------------------------------------------------------------------
    def _send(
        self,
        op: Operation,
        path: str,
        params: list[tuple[str, str]],
        headers: dict[str, str],
        content: bytes | None,
    ) -> tuple[httpx.Response, bytes]:
        try:
            with self._client.stream(op.method, path, params=params, headers=headers, content=content) as response:
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise ApiContractError(
                            "The response was larger than the UI accepts and was discarded.",
                            code="RESPONSE_TOO_LARGE",
                            status=response.status_code,
                        )
                    chunks.append(chunk)
                return response, b"".join(chunks)
        except httpx.TimeoutException as exc:
            log.warning("api timeout op=%s", op.operation_id)
            raise ApiTimeoutError(GENERIC_MESSAGES[ApiTimeoutError]) from exc
        except httpx.ConnectError as exc:
            # TLS verification failures also arrive here; they are reported neutrally, never bypassed.
            log.warning("api connection error op=%s kind=%s", op.operation_id, type(exc).__name__)
            raise ApiConnectionError(GENERIC_MESSAGES[ApiConnectionError]) from exc
        except httpx.HTTPError as exc:
            log.warning("api transport error op=%s kind=%s", op.operation_id, type(exc).__name__)
            raise ApiConnectionError(GENERIC_MESSAGES[ApiConnectionError]) from exc

    # ------------------------------------------------------------------------------------------------
    def _finish(self, op: Operation, response: httpx.Response, payload: bytes) -> BaseModel:
        request_id = _safe_header(response, REQUEST_ID_HEADER)
        status = response.status_code
        if status >= 400:
            raise self._error_for(op, response, payload, request_id)
        if 300 <= status < 400:
            raise ApiContractError(
                "The service answered with a redirect, which the UI does not follow.",
                code="UNEXPECTED_REDIRECT",
                status=status,
                request_id=request_id,
            )
        # 200 / 201 / 202 (the body of 204 is empty, which no documented operation returns).
        model: type[BaseModel] = op.response
        if op.operation_id == "submitResearchQuery" and status == 200:
            model = QueryStateResponse  # synchronous completion is allowed by the contract
        try:
            return model.model_validate_json(payload)
        except ValidationError as exc:
            paths = sorted({".".join(str(p) for p in err["loc"]) + f" ({err['type']})" for err in exc.errors()})
            log.error("contract violation op=%s fields=%s", op.operation_id, paths[:10])
            raise ApiContractError(
                GENERIC_MESSAGES[ApiContractError],
                status=status,
                request_id=request_id,
                details={"fields": "; ".join(paths[:5])},
            ) from exc

    def _error_for(
        self, op: Operation, response: httpx.Response, payload: bytes, request_id: str | None
    ) -> ApiError:
        status = response.status_code
        body: ErrorEnvelope | None = None
        try:
            body = ErrorEnvelope.model_validate_json(payload)
        except ValidationError:
            body = None
        message = body.error.message if body else None
        code = body.error.code if body else None
        request_id = (body.error.request_id if body else None) or request_id
        retry_after = (body.error.retry_after_seconds if body else None) or _retry_after(response)
        common = {"code": code, "request_id": request_id, "status": status, "retry_after_seconds": retry_after}
        if status == 429:
            return ApiRateLimitedError(message or GENERIC_MESSAGES[ApiRateLimitedError], **common)
        if code == "ADVISORY_REQUIRED" or (status == 403 and code in (None, "FORBIDDEN") and op.needs_session):
            return ApiAdvisoryRequiredError(message or GENERIC_MESSAGES[ApiAdvisoryRequiredError], **common)
        if code == "SESSION_EXPIRED" or status == 410:
            return ApiSessionExpiredError(message or GENERIC_MESSAGES[ApiSessionExpiredError], **common)
        if status == 404:
            return ApiNotFoundError(message or GENERIC_MESSAGES[ApiNotFoundError], **common)
        if status in (400, 413, 422):
            return ApiValidationError(message or GENERIC_MESSAGES[ApiValidationError], **common)
        if status >= 500:
            return ApiServerError(message or GENERIC_MESSAGES[ApiServerError], **common)
        return ApiError(message or "The request could not be completed.", **common)


def _safe_header(response: httpx.Response, name: str) -> str | None:
    value = response.headers.get(name)
    if value and len(value) <= 64 and all(c.isalnum() or c in "-_" for c in value):
        return value
    return None


def _retry_after(response: httpx.Response) -> int | None:
    raw = response.headers.get("Retry-After")
    if raw and raw.isdigit():
        return min(int(raw), 86_400)
    return None
