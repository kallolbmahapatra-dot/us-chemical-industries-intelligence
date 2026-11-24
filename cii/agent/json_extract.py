"""Strict JSON-object extraction for future structured model outputs.

This utility deliberately does not repair malformed JSON, strip arbitrary prose, or coerce
arrays/scalars into objects. Callers remain responsible for validating the returned object
against the relevant Pydantic contract.
"""

from __future__ import annotations

import json
import re
from typing import Any


class JsonExtractionError(ValueError):
    """Raised when model output is not exactly one valid JSON object."""


_FENCED_JSON = re.compile(
    r"\A\x60\x60\x60(?:json)?[ \t]*\r?\n(?P<body>.*?)\r?\n\x60\x60\x60[ \t]*\Z",
    flags=re.IGNORECASE | re.DOTALL,
)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise JsonExtractionError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> None:
    raise JsonExtractionError(f"non-finite JSON number is not permitted: {value}")


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse one JSON object from raw output or a single complete JSON code fence.

    The function is intentionally strict:
    - surrounding whitespace is allowed;
    - one complete optional JSON Markdown fence is allowed;
    - leading/trailing prose, duplicate keys, non-finite numbers and non-object roots fail;
    - no repair, truncation, schema coercion or implicit type conversion is performed.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    candidate = text.strip()
    fence = "\x60\x60\x60"
    if candidate.startswith(fence):
        match = _FENCED_JSON.fullmatch(candidate)
        if match is None:
            raise JsonExtractionError("output must contain one complete JSON code fence")
        candidate = match.group("body").strip()

    try:
        value = json.loads(
            candidate,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_non_finite,
        )
    except JsonExtractionError:
        raise
    except json.JSONDecodeError as exc:
        raise JsonExtractionError(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from exc

    if not isinstance(value, dict):
        raise JsonExtractionError("top-level JSON value must be an object")
    return value


__all__ = ["JsonExtractionError", "extract_json_object"]
