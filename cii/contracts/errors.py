"""Error model (F §6).

Adapters catch library exceptions and raise the matching ``CIIError`` subclass with a code from
conventions §3.7. ``user_message`` must be safe to show and ``details`` must already be redacted:
neither may contain credentials, connection strings, request headers or upstream response bodies.
"""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import Field

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.enums import ErrorCode


class ErrorPayload(ContractModel):
    """Serialized form stored in JSONB columns and traces (F §6)."""

    code: ErrorCode
    retryable: bool
    user_message: str = Field(max_length=300)
    details: dict[str, JsonScalar] = Field(default_factory=dict)  # F §6: `= {}`


class CIIError(Exception):
    """Base class of every error that may cross a CII module boundary (F §6)."""

    code: ErrorCode
    retryable: bool
    user_message: str
    details: dict[str, JsonScalar]

    def __init__(
        self,
        code: ErrorCode,
        *,
        retryable: bool,
        user_message: str,
        details: Mapping[str, JsonScalar] | None = None,
    ) -> None:
        payload = ErrorPayload(
            code=code,
            retryable=retryable,
            user_message=user_message,
            details=dict(details or {}),
        )
        super().__init__(f"{payload.code.value}: {payload.user_message}")
        self.code = payload.code
        self.retryable = payload.retryable
        self.user_message = payload.user_message
        self.details = dict(payload.details)

    def __reduce__(self) -> tuple[object, ...]:
        # Keyword-only constructor: rebuild explicitly so errors survive pickling (process pools).
        return (
            _rebuild_error,
            (type(self), self.code, self.retryable, self.user_message, self.details),
        )

    def to_payload(self) -> ErrorPayload:
        return ErrorPayload(
            code=self.code,
            retryable=self.retryable,
            user_message=self.user_message,
            details=self.details,
        )

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(code={self.code.value!r}, retryable={self.retryable!r}, "
            f"user_message={self.user_message!r}, details={self.details!r})"
        )


def _rebuild_error(
    cls: type[CIIError],
    code: ErrorCode,
    retryable: bool,
    user_message: str,
    details: dict[str, JsonScalar],
) -> CIIError:
    return cls(code, retryable=retryable, user_message=user_message, details=details)


class SecError(CIIError): ...


class StorageError(CIIError): ...


class ParseError(CIIError): ...


class FactsError(CIIError): ...


class CalculationError(CIIError): ...


class IndexingError(CIIError): ...


class ModelError(CIIError): ...


class ToolInputError(CIIError): ...


class PolicyError(CIIError): ...


__all__ = [
    "CIIError",
    "CalculationError",
    "ErrorPayload",
    "FactsError",
    "IndexingError",
    "ModelError",
    "ParseError",
    "PolicyError",
    "SecError",
    "StorageError",
    "ToolInputError",
]
