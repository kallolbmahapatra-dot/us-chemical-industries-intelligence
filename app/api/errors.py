"""Consistent API error model for the UI.

Every failure the UI can meet — network, timeout, HTTP error, rate limit, malformed payload — reaches a page as
one ``ApiError`` subclass with a **user-safe** ``message``. Rules (ADR-0017, K §3):

* Messages never contain credentials, headers, URLs with credentials, or response bodies. Server-provided text
  is accepted only from the structured ``error.message`` field (≤ 300 characters, contract-limited).
* A malformed response is reported by field path and error type only, never by value.
* ``retryable`` tells the UI whether offering "Try again" makes sense.
"""

from __future__ import annotations

from collections.abc import Mapping


class ApiError(Exception):
    """Base class. ``str(error)`` is the user-safe message."""

    code = "API_ERROR"
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        retryable: bool | None = None,
        retry_after_seconds: int | None = None,
        request_id: str | None = None,
        status: int | None = None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if retryable is not None:
            self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.request_id = request_id
        self.status = status
        self.details = dict(details or {})

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, status={self.status!r}, retryable={self.retryable!r})"


class ApiConnectionError(ApiError):
    code = "API_UNREACHABLE"
    retryable = True


class ApiTimeoutError(ApiError):
    code = "API_TIMEOUT"
    retryable = True


class ApiRateLimitedError(ApiError):
    code = "RATE_LIMITED"
    retryable = True


class ApiServerError(ApiError):
    code = "API_SERVER_ERROR"
    retryable = True


class ApiNotFoundError(ApiError):
    code = "NOT_FOUND"


class ApiValidationError(ApiError):
    code = "VALIDATION_ERROR"


class ApiAdvisoryRequiredError(ApiError):
    code = "ADVISORY_REQUIRED"


class ApiSessionExpiredError(ApiError):
    code = "SESSION_EXPIRED"
    retryable = True


class ApiContractError(ApiError):
    """The backend answered, but not in the shape ``cii-api-v1.yaml`` promises."""

    code = "API_CONTRACT_VIOLATION"


class ApiDeadlineError(ApiError):
    """The query did not finish inside the server-declared deadline; the UI stopped polling."""

    code = "QUERY_DEADLINE"
    retryable = True


GENERIC_MESSAGES: dict[type[ApiError], str] = {
    ApiConnectionError: "The CII service could not be reached. Check that the backend is running, then try again.",
    ApiTimeoutError: "The CII service did not answer in time. Please try again.",
    ApiRateLimitedError: "Too many requests. Please wait a moment before trying again.",
    ApiServerError: "The CII service reported an internal problem. Please try again later.",
    ApiNotFoundError: "That item was not found.",
    ApiValidationError: "The request was not accepted. Please check your input.",
    ApiAdvisoryRequiredError: "Please read and accept the visitor advisory before asking a question.",
    ApiSessionExpiredError: "Your anonymous session expired. It will be renewed automatically.",
    ApiContractError: "The CII service returned data in an unexpected format, so it was not shown.",
    ApiDeadlineError: "The research request is taking longer than expected and was stopped.",
}
