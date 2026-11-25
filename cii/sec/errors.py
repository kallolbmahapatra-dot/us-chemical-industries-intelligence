"""``SecError`` construction for the SEC connector (G §3.2; F §6; conventions §2).

Every error the connector raises is a ``SecError`` with a G §3.2 code, a fixed user message and
``details`` restricted to ``{component, failure, http_status, url_path}``. ``url_path`` is the path
of an SEC URL built by ``EdgarUrls`` (SEC URLs carry no query and no credentials); headers,
response bodies and library exception texts never appear in an error.
"""

from __future__ import annotations

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError

_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.SEC_HTTP_403: "SEC refused the request.",
    ErrorCode.SEC_HTTP_404: "The SEC resource does not exist.",
    ErrorCode.SEC_HTTP_429: "SEC is rate limiting requests; the request will be retried later.",
    ErrorCode.SEC_HTTP_5XX: "SEC is temporarily unavailable; the request will be retried later.",
    ErrorCode.SEC_TIMEOUT: "The SEC request timed out.",
    ErrorCode.SEC_CONNECTION: "The SEC request failed; it will be retried later.",
    ErrorCode.SEC_TOO_LARGE: "The SEC response exceeds the configured size limit.",
    ErrorCode.SEC_BAD_CONTENT_TYPE: "The SEC response has an unexpected content type.",
    ErrorCode.SEC_SCHEMA_MISMATCH: "The SEC response does not match the expected format.",
    ErrorCode.SEC_CIRCUIT_OPEN: "SEC requests are paused after a refusal; retry later.",
    ErrorCode.SEC_EGRESS_LOCK_HELD: "SEC access is not authorized for this process.",
    ErrorCode.SEC_USER_AGENT_MISSING: "The SEC User-Agent is not configured.",
}


def sec_error(
    code: ErrorCode,
    *,
    retryable: bool,
    failure: str,
    component: str = "sec_client",
    http_status: int | None = None,
    url_path: str | None = None,
) -> SecError:
    """A ``SecError`` whose details are the fixed, secret-free set of G §3.2 slugs."""
    details: dict[str, JsonScalar] = {"component": component, "failure": failure}
    if http_status is not None:
        details["http_status"] = http_status
    if url_path is not None:
        details["url_path"] = url_path
    return SecError(
        code,
        retryable=retryable,
        user_message=_MESSAGES.get(code, "The SEC request failed."),
        details=details,
    )


__all__ = ["sec_error"]
