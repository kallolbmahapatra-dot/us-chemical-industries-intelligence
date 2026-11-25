"""The API error envelope: one shape, safe messages, allowlisted details."""

from __future__ import annotations

import json

import pytest

from cii.api.errors import (
    ApiErrorCode,
    ErrorEnvelope,
    api_error_response,
    cii_error_response,
    error_responses,
    http_status_for,
    public_details,
)
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import (
    CalculationError,
    CIIError,
    IndexingError,
    ModelError,
    StorageError,
    ToolInputError,
)

SECRET = "error-detail-DO-NOT-LEAK-aa11"


def _body(response) -> dict:
    return json.loads(response.body)


def test_http_codes_and_domain_codes_do_not_overlap() -> None:
    assert {code.value for code in ApiErrorCode}.isdisjoint({code.value for code in ErrorCode})


def test_every_http_boundary_code_has_a_fixed_message_and_status() -> None:
    for code in ApiErrorCode:
        response = api_error_response(code, request_id="r1")
        body = ErrorEnvelope.model_validate(_body(response))
        assert body.error.code == code.value
        assert body.error.message and len(body.error.message) <= 300
        assert body.error.request_id == "r1"
        assert 400 <= response.status_code < 600


@pytest.mark.parametrize(
    ("code", "retryable"),
    [
        (ApiErrorCode.rate_limited, True),
        (ApiErrorCode.request_timeout, True),
        (ApiErrorCode.service_unavailable, True),
        (ApiErrorCode.not_found, False),
        (ApiErrorCode.session_required, False),
        (ApiErrorCode.internal_error, False),
    ],
)
def test_default_retry_flags(code: ApiErrorCode, retryable: bool) -> None:
    assert _body(api_error_response(code, request_id=None))["error"]["retryable"] is retryable


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ToolInputError(ErrorCode.INPUT_TOO_LONG, retryable=False, user_message="m"), 422),
        (ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, retryable=False, user_message="m"), 422),
        (CalculationError(ErrorCode.CALC_UNKNOWN_METRIC, retryable=False, user_message="m"), 422),
        (StorageError(ErrorCode.STORE_NOT_FOUND, retryable=False, user_message="m"), 404),
        (CIIError(ErrorCode.SESSION_RATE_LIMITED, retryable=True, user_message="m"), 429),
        (CIIError(ErrorCode.POLICY_REFUSED, retryable=False, user_message="m"), 403),
        (IndexingError(ErrorCode.INDEX_NOT_READY, retryable=False, user_message="m"), 409),
        (ModelError(ErrorCode.LLM_TIMEOUT, retryable=True, user_message="m"), 504),
        (ModelError(ErrorCode.LLM_RATE_LIMITED, retryable=True, user_message="m"), 503),
        (IndexingError(ErrorCode.QDRANT_UNAVAILABLE, retryable=True, user_message="m"), 503),
        (StorageError(ErrorCode.STORE_READ_FAILED, retryable=True, user_message="m"), 503),
        (StorageError(ErrorCode.STORE_READ_FAILED, retryable=False, user_message="m"), 500),
        (ModelError(ErrorCode.LLM_TLS_ERROR, retryable=False, user_message="m"), 500),
    ],
)
def test_domain_errors_map_to_http_statuses(error: CIIError, status: int) -> None:
    assert http_status_for(error) == status
    assert cii_error_response(error, request_id="r").status_code == status


def test_a_domain_error_keeps_its_code_and_user_message_but_not_internal_details() -> None:
    error = StorageError(
        ErrorCode.STORE_READ_FAILED,
        retryable=True,
        user_message="The database is unavailable.",
        details={
            "component": "postgres",
            "failure": "unavailable",
            "sqlstate": "57P01",
            "provider": SECRET,
            "limit": 5,
        },
    )
    body = _body(cii_error_response(error, request_id="req-1"))
    assert body == {
        "error": {
            "code": "STORE_READ_FAILED",
            "message": "The database is unavailable.",
            "retryable": True,
            "retry_after_seconds": None,
            "details": {"limit": 5},
            "request_id": "req-1",
        }
    }
    assert SECRET not in json.dumps(body)


def test_only_allowlisted_short_details_are_public() -> None:
    assert public_details({"limit": 3, "failure": "x", "http_status": 500, "field": "text"}) == {
        "limit": 3,
        "field": "text",
    }
    assert public_details({"field": "y" * 500}) == {}


def test_a_retry_after_detail_becomes_a_header() -> None:
    error = CIIError(
        ErrorCode.SESSION_RATE_LIMITED,
        retryable=True,
        user_message="Slow down.",
        details={"retry_after_s": 120},
    )
    response = cii_error_response(error, request_id=None)
    assert response.headers["retry-after"] == "120"
    plain = CIIError(ErrorCode.SESSION_RATE_LIMITED, retryable=True, user_message="Slow down.")
    assert "retry-after" not in cii_error_response(plain, request_id=None).headers


def test_error_responses_helper_documents_the_envelope() -> None:
    documented = error_responses(404, 422)
    assert set(documented) == {404, 422}
    assert all(entry["model"] is ErrorEnvelope for entry in documented.values())


def test_retry_after_from_details_is_repeated_in_the_body() -> None:
    body = _body(
        api_error_response(
            ApiErrorCode.rate_limited, request_id="req-2", details={"retry_after_s": 17}
        )
    )
    assert body["error"]["retry_after_seconds"] == 17
    assert body["error"]["details"] == {"retry_after_s": 17}

