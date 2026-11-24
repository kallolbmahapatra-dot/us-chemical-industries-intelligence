"""Error model (F §6). The UI shows `user_message` only — never stack traces (F §6 rule 5)."""

from __future__ import annotations

from pydantic import Field

from cii.contracts.enums import ErrorCode
from cii.contracts.ids import ContractModel, JsonScalar


class ErrorPayload(ContractModel):
    code: ErrorCode
    retryable: bool
    user_message: str = Field(max_length=300)
    details: dict[str, JsonScalar] = Field(default_factory=dict)


class CIIError(Exception):
    """Base of every error crossing a module boundary."""

    def __init__(
        self,
        code: ErrorCode,
        user_message: str,
        *,
        retryable: bool = False,
        details: dict[str, JsonScalar] | None = None,
    ) -> None:
        super().__init__(f"{code}: {user_message}")
        self.code = code
        self.retryable = retryable
        self.user_message = user_message[:300]
        self.details = dict(details or {})

    def to_payload(self) -> ErrorPayload:
        return ErrorPayload(
            code=self.code, retryable=self.retryable, user_message=self.user_message, details=self.details
        )


class SecError(CIIError): ...


class StorageError(CIIError): ...


class ParseError(CIIError): ...


class FactsError(CIIError): ...


class CalculationError(CIIError): ...


class IndexingError(CIIError): ...


class ModelError(CIIError): ...


class ToolInputError(CIIError): ...


class PolicyError(CIIError): ...
