"""Error model (F §6)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import (
    CalculationError,
    CIIError,
    ErrorPayload,
    FactsError,
    IndexingError,
    ModelError,
    ParseError,
    PolicyError,
    SecError,
    StorageError,
    ToolInputError,
)


def test_error_exposes_contract_fields_and_payload() -> None:
    error = ModelError(
        ErrorCode.LLM_TIMEOUT,
        retryable=True,
        user_message="The model did not respond.",
        details={"provider": "iit_chat", "attempt": 1, "ratio": 0.5, "flag": False, "none": None},
    )
    assert error.code is ErrorCode.LLM_TIMEOUT
    assert error.retryable is True
    payload = error.to_payload()
    assert isinstance(payload, ErrorPayload)
    assert payload.model_dump(mode="json") == {
        "code": "LLM_TIMEOUT",
        "retryable": True,
        "user_message": "The model did not respond.",
        "details": {"provider": "iit_chat", "attempt": 1, "ratio": 0.5, "flag": False, "none": None},
    }
    assert str(error) == "LLM_TIMEOUT: The model did not respond."
    assert "ModelError(code='LLM_TIMEOUT'" in repr(error)


def test_user_message_is_bounded_to_300_characters() -> None:
    with pytest.raises(ValidationError):
        StorageError(ErrorCode.STORE_READ_FAILED, retryable=False, user_message="x" * 301)


def test_details_accept_only_json_scalars() -> None:
    with pytest.raises(ValidationError):
        StorageError(
            ErrorCode.STORE_READ_FAILED,
            retryable=False,
            user_message="bad",
            details={"nested": {"a": 1}},  # type: ignore[dict-item]
        )


def test_unknown_error_code_is_rejected() -> None:
    with pytest.raises(ValidationError):
        CIIError("NOT_A_CODE", retryable=False, user_message="x")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "cls",
    [SecError, StorageError, ParseError, FactsError, CalculationError, IndexingError, ModelError,
     ToolInputError, PolicyError],
)
def test_f6_subclasses_are_cii_errors(cls: type[CIIError]) -> None:
    error = cls(ErrorCode.TOOL_FAILED, retryable=False, user_message="failed")
    assert isinstance(error, CIIError)
    assert isinstance(error, Exception)


def test_payload_is_frozen_and_forbids_extra_fields() -> None:
    payload = ErrorPayload(code=ErrorCode.TOOL_FAILED, retryable=False, user_message="x")
    with pytest.raises(ValidationError):
        payload.retryable = True  # type: ignore[misc]
    with pytest.raises(ValidationError):
        ErrorPayload(code=ErrorCode.TOOL_FAILED, retryable=False, user_message="x", extra=1)
