"""Error constructors of ``cii.ingestion`` (F §6; conventions §2.2).

Every error leaving the module is a ``CIIError`` subclass with a conventions §3.7 code, a fixed
``user_message`` and short scalar ``details`` (slugs, counts, codes, identifiers). No library
exception, document text, URL with user information or response body is ever attached.
"""

from __future__ import annotations

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ParseError, StorageError, ToolInputError


def parse_error(code: ErrorCode, user_message: str, **details: JsonScalar) -> ParseError:
    return ParseError(
        code,
        retryable=False,
        user_message=user_message,
        details={"component": "ingestion", **details},
    )


def storage_error(
    code: ErrorCode, user_message: str, *, retryable: bool = False, **details: JsonScalar
) -> StorageError:
    return StorageError(
        code,
        retryable=retryable,
        user_message=user_message,
        details={"component": "ingestion", **details},
    )


def unknown_chunker(chunker_id_valid: bool) -> ToolInputError:
    return ToolInputError(
        ErrorCode.TOOL_INPUT_INVALID,
        retryable=False,
        user_message="The requested chunker is not configured.",
        details={
            "component": "ingestion",
            "reason": "unknown_chunker",
            "id_valid": chunker_id_valid,
        },
    )


__all__ = ["parse_error", "storage_error", "unknown_chunker"]
