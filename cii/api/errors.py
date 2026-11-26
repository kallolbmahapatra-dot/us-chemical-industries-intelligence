"""The API error envelope and the mapping from ``CIIError`` to HTTP responses.

Every error response of the API has one shape::

    {"error": {"code": "...", "message": "...", "retryable": false, "retry_after_seconds": null,
               "details": {}, "request_id": "..."}}

``retry_after_seconds`` repeats the ``Retry-After`` header in the body (canonical public API v1,
ADR-0018); it is set exactly when the server knows how long to wait.

* ``code`` is a conventions §3.7 ``ErrorCode`` value for a domain error, or an ``ApiErrorCode``
  value for a condition that exists only at the HTTP boundary (unknown route, oversized body,
  missing visitor session, per-address rate limit, …). The two value sets do not overlap.
* ``message`` is safe to show to an anonymous visitor: the ``user_message`` of the ``CIIError``
  or a fixed sentence. It never contains input values, stack traces or upstream text.
* ``details`` carries only short scalar values from an allowlist of keys. Anything else a
  ``CIIError`` carries (provider names, failure slugs, SQLSTATEs) stays in the server log.
* An unexpected exception becomes ``INTERNAL_ERROR`` with a fixed message; its type and text are
  logged (redacted) with the request id and never returned.

F §6 rule 5: clients show ``user_message``; never stack traces.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError


class ApiErrorCode(StrEnum):
    """Error codes of conditions that exist only at the HTTP boundary."""

    request_invalid = "REQUEST_INVALID"
    not_found = "NOT_FOUND"
    method_not_allowed = "METHOD_NOT_ALLOWED"
    payload_too_large = "PAYLOAD_TOO_LARGE"
    unsupported_media_type = "UNSUPPORTED_MEDIA_TYPE"
    rate_limited = "RATE_LIMITED"
    session_required = "SESSION_REQUIRED"
    session_invalid = "SESSION_INVALID"
    advisory_not_accepted = "ADVISORY_NOT_ACCEPTED"
    request_timeout = "REQUEST_TIMEOUT"
    service_unavailable = "SERVICE_UNAVAILABLE"
    internal_error = "INTERNAL_ERROR"
    # Codes of the canonical public API v1 (docs/api/cii-api-v1.yaml; ADR-0018).
    validation_error = "VALIDATION_ERROR"
    session_expired = "SESSION_EXPIRED"
    advisory_required = "ADVISORY_REQUIRED"
    advisory_version_mismatch = "ADVISORY_VERSION_MISMATCH"


class ErrorBody(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(description="An ErrorCode value (domain) or an ApiErrorCode value (HTTP).")
    message: str = Field(max_length=300, description="Safe to show to a visitor.")
    retryable: bool
    retry_after_seconds: int | None = Field(None, ge=0, le=86_400)
    details: dict[str, JsonScalar] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    error: ErrorBody


# Detail keys that may leave the server. Everything else in ``CIIError.details`` is internal.
_PUBLIC_DETAIL_KEYS = frozenset(
    {
        "field",
        "limit",
        "max_length",
        "max_issuers",
        "metric_id",
        "retry_after_s",
        "cooldown_s",
        "issuer_count",
    }
)
_MAX_DETAIL_STRING = 120

_FIXED_MESSAGES: dict[ApiErrorCode, str] = {
    ApiErrorCode.request_invalid: "The request is not valid.",
    ApiErrorCode.not_found: "The requested resource does not exist.",
    ApiErrorCode.method_not_allowed: "This method is not allowed for the resource.",
    ApiErrorCode.payload_too_large: "The request body is too large.",
    ApiErrorCode.unsupported_media_type: "The request body must be JSON.",
    ApiErrorCode.rate_limited: "Too many requests. Please retry later.",
    ApiErrorCode.session_required: "A visitor session is required for this request.",
    ApiErrorCode.session_invalid: "The visitor session is not valid or has expired.",
    ApiErrorCode.advisory_not_accepted: (
        "The data-handling notice must be accepted before a session can be opened."
    ),
    ApiErrorCode.request_timeout: "The request took too long and was stopped.",
    ApiErrorCode.service_unavailable: "The service is temporarily unavailable.",
    ApiErrorCode.internal_error: "The request could not be completed.",
    ApiErrorCode.validation_error: "The request is not valid.",
    ApiErrorCode.session_expired: (
        "The anonymous session is missing or has expired. Please start a new session."
    ),
    ApiErrorCode.advisory_required: (
        "Please read and accept the visitor advisory before asking a question."
    ),
    ApiErrorCode.advisory_version_mismatch: (
        "That advisory version is no longer current. Please read the current advisory and accept it."
    ),
}

_STATUS_BY_API_CODE: dict[ApiErrorCode, int] = {
    ApiErrorCode.request_invalid: 422,
    ApiErrorCode.not_found: 404,
    ApiErrorCode.method_not_allowed: 405,
    ApiErrorCode.payload_too_large: 413,
    ApiErrorCode.unsupported_media_type: 415,
    ApiErrorCode.rate_limited: 429,
    ApiErrorCode.session_required: 401,
    ApiErrorCode.session_invalid: 401,
    ApiErrorCode.advisory_not_accepted: 403,
    ApiErrorCode.request_timeout: 504,
    ApiErrorCode.service_unavailable: 503,
    ApiErrorCode.internal_error: 500,
    ApiErrorCode.validation_error: 422,
    ApiErrorCode.session_expired: 410,
    ApiErrorCode.advisory_required: 403,
    ApiErrorCode.advisory_version_mismatch: 400,
}

_INPUT_CODES = frozenset(
    {
        ErrorCode.INPUT_TOO_LONG,
        ErrorCode.INPUT_EMPTY,
        ErrorCode.INPUT_INVALID_ISSUER,
        ErrorCode.INPUT_TOO_MANY_ISSUERS,
        ErrorCode.TOOL_INPUT_INVALID,
        ErrorCode.CALC_UNKNOWN_METRIC,
        ErrorCode.PLAN_INVALID,
    }
)
_NOT_FOUND_CODES = frozenset({ErrorCode.STORE_NOT_FOUND, ErrorCode.SEC_HTTP_404})
_CONFLICT_CODES = frozenset({ErrorCode.INDEX_NOT_READY, ErrorCode.FACTS_NOT_AVAILABLE})
_TIMEOUT_CODES = frozenset(
    {
        ErrorCode.LLM_TIMEOUT,
        ErrorCode.TOOL_TIMEOUT,
        ErrorCode.GRAPH_DEADLINE_EXCEEDED,
        ErrorCode.SEC_TIMEOUT,
    }
)


def http_status_for(error: CIIError) -> int:
    """HTTP status of a domain error. The body's ``retryable`` flag is the real retry signal."""
    code = error.code
    if code in _INPUT_CODES:
        return 422
    if code in _NOT_FOUND_CODES:
        return 404
    if code is ErrorCode.SESSION_RATE_LIMITED:
        return 429
    if code is ErrorCode.POLICY_REFUSED:
        return 403
    if code in _CONFLICT_CODES:
        return 409
    if code in _TIMEOUT_CODES:
        return 504
    return 503 if error.retryable else 500


def public_details(details: dict[str, JsonScalar]) -> dict[str, JsonScalar]:
    """Only allowlisted keys with short scalar values leave the server."""
    public: dict[str, JsonScalar] = {}
    for key, value in details.items():
        if key not in _PUBLIC_DETAIL_KEYS:
            continue
        if isinstance(value, str) and len(value) > _MAX_DETAIL_STRING:
            continue
        public[key] = value
    return public


def envelope(
    code: str,
    message: str,
    *,
    retryable: bool,
    request_id: str | None,
    details: dict[str, JsonScalar] | None = None,
) -> ErrorEnvelope:
    return ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message,
            retryable=retryable,
            retry_after_seconds=retry_after_of(details),
            details=details or {},
            request_id=request_id,
        )
    )


def retry_after_of(details: dict[str, JsonScalar] | None) -> int | None:
    """The wait in seconds named by ``details["retry_after_s"]``, when it is a sane integer."""
    value = (details or {}).get("retry_after_s")
    if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= 86_400:
        return value
    return None


def api_error_response(
    code: ApiErrorCode,
    *,
    request_id: str | None,
    retryable: bool | None = None,
    details: dict[str, JsonScalar] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """A response for an HTTP-boundary condition, with its fixed message and status."""
    retry = (
        retryable
        if retryable is not None
        else code
        in (
            ApiErrorCode.rate_limited,
            ApiErrorCode.request_timeout,
            ApiErrorCode.service_unavailable,
        )
    )
    body = envelope(
        code.value, _FIXED_MESSAGES[code], retryable=retry, request_id=request_id, details=details
    )
    return JSONResponse(
        body.model_dump(mode="json"), status_code=_STATUS_BY_API_CODE[code], headers=headers
    )


def cii_error_response(error: CIIError, *, request_id: str | None) -> JSONResponse:
    """A response for a domain error: its own code and user message, allowlisted details only."""
    body = envelope(
        error.code.value,
        error.user_message,
        retryable=error.retryable,
        request_id=request_id,
        details=public_details(error.details),
    )
    headers: dict[str, str] = {}
    retry_after = error.details.get("retry_after_s")
    if isinstance(retry_after, int) and not isinstance(retry_after, bool) and retry_after > 0:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        body.model_dump(mode="json"), status_code=http_status_for(error), headers=headers or None
    )


# Descriptions pinned to the committed OpenAPI snapshot. Without an explicit description FastAPI
# copies ``http.HTTPStatus(code).phrase``, which differs between Python versions (3.13 renamed
# 422 "Unprocessable Entity" to "Unprocessable Content"), so the generated document depended on
# the interpreter. These are the Python 3.12 phrases the snapshot already contains.
_RESPONSE_DESCRIPTIONS: dict[int, str] = {
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    409: "Conflict",
    413: "Request Entity Too Large",
    422: "Unprocessable Entity",
    429: "Too Many Requests",
    500: "Internal Server Error",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses`` entries that document the envelope for the given statuses."""
    return {
        status: {"model": ErrorEnvelope, "description": _RESPONSE_DESCRIPTIONS[status]}
        for status in statuses
    }


__all__ = [
    "ApiErrorCode",
    "ErrorBody",
    "ErrorEnvelope",
    "api_error_response",
    "cii_error_response",
    "envelope",
    "error_responses",
    "http_status_for",
    "public_details",
    "retry_after_of",
]
