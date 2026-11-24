"""Strict JSON-object extraction for structured model outputs (agent skeleton; O §2, M §1).

Accepted input, and nothing else:

* one JSON object, optionally surrounded by JSON whitespace (space, tab, CR, LF); or
* exactly one complete Markdown code fence, labelled ``json`` (any case) or unlabelled, whose body
  is one JSON object.

Rejected, each with a fixed ``reason`` (see ``JsonExtractionError``): prose before or after the
object or fence, an incomplete, mislabelled or repeated fence, malformed JSON, a non-object root,
a duplicate key at any depth (also when spelled with escapes), any non-finite number (``NaN``,
``Infinity``, and literals such as ``1e999`` that overflow to infinity), integer literals too long
to convert, nesting deeper than ``max_depth``, text longer than ``max_chars``, and unpaired UTF-16
surrogates (raw or escaped), which cannot be encoded as UTF-8 by any downstream store or log.

Nothing is repaired, truncated, coerced or converted: on every accepted input the result equals
``json.loads`` of the object text. Schema validation stays with the caller's Pydantic model
(I §4.3: JSON extraction, then Pydantic, then semantic checks).

Relation to I §8 (malformed-JSON handling), recorded as an open decision in
``docs/implementation/m8-agent-skeleton.md``: I §8 extracts "the first balanced top-level
``{…}`` object by bracket matching" from surrounding text and parses it with ``json.loads`` "(no
custom hooks)". This function is deliberately stricter: it rejects surrounding prose, and its
hooks only *reject* (duplicates, non-finite numbers); they never change a value. Every input it
accepts is accepted by I §8 with the same result; the converse does not hold.

Resource boundary: input length is checked before parsing; depth is checked after parsing, and an
input nested beyond the interpreter's recursion limit is rejected (``RecursionError`` is caught),
so no exception other than ``JsonExtractionError`` (or ``TypeError``/``ValueError`` for invalid
arguments) leaves this function. Error messages never contain model output, and no library
exception is chained to the raised error.

No model is called and nothing is imported beyond the standard library.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

# The IIT adapter refuses response bodies over 2 MiB (cii.platform.models.iit_chat), and a
# completion's text is part of that body, so a completion longer than this cannot arrive through
# the adapter. The bound is repeated here so the limit also holds for any other caller.
DEFAULT_MAX_CHARS = 2 * 1024 * 1024
# Implementation choice, not an architecture value: plan.v1 (I §3) nests about six levels deep
# (Plan -> steps -> step -> args -> value -> period fields) and the P2 synthesis object (I §4.5)
# about four, so 32 leaves wide headroom while staying far below the interpreter's recursion limit.
DEFAULT_MAX_DEPTH = 32

_JSON_WHITESPACE = " \t\r\n"
_FENCE = "\x60\x60\x60"
_FENCED_JSON = re.compile(
    r"\A\x60\x60\x60(?:json)?[ \t]*\r?\n(?P<body>.*?)\r?\n\x60\x60\x60[ \t]*\Z",
    flags=re.IGNORECASE | re.DOTALL,
)

_MESSAGES = {
    "too_long": "output exceeds the maximum accepted length",
    "unpaired_surrogate": "output contains an unpaired UTF-16 surrogate",
    "fence": "output must be one JSON object or exactly one complete JSON code fence",
    "invalid_json": "output is not valid JSON",
    "duplicate_key": "JSON object contains a duplicate key",
    "non_finite": "non-finite JSON number is not permitted",
    "number_too_long": "JSON integer literal is too long to convert",
    "too_deep": "JSON value is nested too deeply",
    "not_object": "top-level JSON value must be an object",
}


class JsonExtractionError(ValueError):
    """Model output is not exactly one acceptable JSON object.

    ``reason`` is one fixed category (the keys of ``_MESSAGES``); the message is fixed text plus,
    for malformed JSON, the line and column. Neither ever contains model output, so the error may
    be logged or returned to a repair prompt (I §8 step 5) without echoing the response.
    Callers map it to ``ErrorCode.LLM_MALFORMED_JSON`` (or ``PLAN_INVALID`` after the planner's
    repair is exhausted).
    """

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(_MESSAGES[reason] + (f" ({detail})" if detail else ""))
        self.reason = reason


class _Rejected(Exception):
    """Internal signal raised from the parser hooks; converted outside every ``except`` block."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _Rejected("duplicate_key")
        result[key] = value
    return result


def _reject_constant(_name: str) -> Any:
    raise _Rejected("non_finite")  # NaN, Infinity, -Infinity


def _finite_float(literal: str) -> float:
    value = float(literal)
    if not math.isfinite(value):  # e.g. 1e999 overflows to inf without parse_constant being called
        raise _Rejected("non_finite")
    return value


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _check_tree(value: Any, max_depth: int) -> str | None:
    """Iterative walk: the first violated rule (depth or surrogates), else ``None``."""
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            if depth > max_depth:
                return "too_deep"
            for key, child in node.items():
                if not _encodable(key):
                    return "unpaired_surrogate"
                stack.append((child, depth + 1))
        elif isinstance(node, list):
            if depth > max_depth:
                return "too_deep"
            stack.extend((child, depth + 1) for child in node)
        elif isinstance(node, str) and not _encodable(node):
            return "unpaired_surrogate"
    return None


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def extract_json_object(
    text: str, *, max_chars: int = DEFAULT_MAX_CHARS, max_depth: int = DEFAULT_MAX_DEPTH
) -> dict[str, Any]:
    """Return the one JSON object in ``text`` or raise ``JsonExtractionError`` (see module doc)."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    max_chars = _positive_int(max_chars, "max_chars")
    max_depth = _positive_int(max_depth, "max_depth")

    if len(text) > max_chars:
        raise JsonExtractionError("too_long")
    if not _encodable(text):
        raise JsonExtractionError("unpaired_surrogate")

    candidate = text.strip(_JSON_WHITESPACE)
    if candidate.startswith(_FENCE):
        match = _FENCED_JSON.fullmatch(candidate)
        if match is None:
            raise JsonExtractionError("fence")
        candidate = match.group("body")

    reason: str | None = None
    detail = ""
    value: Any = None
    try:
        value = json.loads(
            candidate,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
        )
    except _Rejected as exc:
        reason = exc.reason
    except json.JSONDecodeError as exc:
        reason, detail = "invalid_json", f"line {exc.lineno}, column {exc.colno}"
    except RecursionError:
        reason = "too_deep"
    except ValueError:
        # int() refuses literals longer than sys.get_int_max_str_digits() (4300 by default).
        reason = "number_too_long"
    # Raised here, outside the except blocks, so the decoder error (whose ``doc`` attribute holds
    # the whole output) is neither the cause nor the context of the error the caller sees.
    if reason is not None:
        raise JsonExtractionError(reason, detail)

    if not isinstance(value, dict):
        raise JsonExtractionError("not_object")
    violation = _check_tree(value, max_depth)
    if violation is not None:
        raise JsonExtractionError(violation)
    return value


__all__ = [
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_DEPTH",
    "JsonExtractionError",
    "extract_json_object",
]
