"""Tests for strict structured-output JSON extraction."""

from __future__ import annotations

import json

import pytest

from cii.agents.json_extract import (
    DEFAULT_MAX_CHARS,
    JsonExtractionError,
    extract_json_object,
)


def test_extracts_raw_json_object() -> None:
    assert extract_json_object('{"issuer": "DOW", "period": 2025}') == {
        "issuer": "DOW",
        "period": 2025,
    }


def test_allows_surrounding_whitespace() -> None:
    assert extract_json_object(' \n {"ok": true} \t') == {"ok": True}


def test_extracts_complete_json_fence() -> None:
    fence = "\x60" * 3
    assert extract_json_object(f" {fence}json\n{{\"ok\": true}}\n{fence} ") == {"ok": True}


def test_extracts_unlabelled_complete_fence() -> None:
    fence = "\x60" * 3
    assert extract_json_object(f"{fence}\n{{\"ok\": true}}\n{fence}") == {"ok": True}


@pytest.mark.parametrize(
    "text",
    [
        "Here is the JSON: {\"ok\": true}",
        "{\"ok\": true} trailing text",
        "\x60\x60\x60json\n{\"ok\": true}\n\x60\x60\x60 explanation",
        "\x60\x60\x60json {\"ok\": true} \x60\x60\x60",
        "",
        "not JSON",
    ],
)
def test_rejects_prose_or_incomplete_output(text: str) -> None:
    with pytest.raises(JsonExtractionError):
        extract_json_object(text)


@pytest.mark.parametrize("text", ['[]', '"value"', "null", "42", "true"])
def test_requires_top_level_object(text: str) -> None:
    with pytest.raises(JsonExtractionError, match="top-level"):
        extract_json_object(text)


@pytest.mark.parametrize(
    "text",
    [
        '{"a": 1, "a": 2}',
        '{"outer": {"a": 1, "a": 2}}',
    ],
)
def test_rejects_duplicate_keys_at_any_depth(text: str) -> None:
    with pytest.raises(JsonExtractionError, match="duplicate"):
        extract_json_object(text)


@pytest.mark.parametrize("text", ['{"value": NaN}', '{"value": Infinity}', '{"value": -Infinity}'])
def test_rejects_non_finite_numbers(text: str) -> None:
    with pytest.raises(JsonExtractionError, match="non-finite"):
        extract_json_object(text)


def test_does_not_mutate_or_coerce_values() -> None:
    result = extract_json_object('{"count": 3, "enabled": false, "value": null}')
    assert result == {"count": 3, "enabled": False, "value": None}
    assert type(result["count"]) is int


def test_rejects_non_string_input() -> None:
    with pytest.raises(TypeError, match="string"):
        extract_json_object({"ok": True})  # type: ignore[arg-type]


# --- Review round (2026-11-24): defects demonstrated against the first version ------------------

FENCE = "\x60" * 3


def _reason(text: str, **kwargs: object) -> str:
    with pytest.raises(JsonExtractionError) as caught:
        extract_json_object(text, **kwargs)  # type: ignore[arg-type]
    return caught.value.reason


@pytest.mark.parametrize(
    "text",
    ['{"v": 1e999}', '{"v": -1e999}', '{"v": 1.5E+400}', '{"outer": [0, {"v": 9e9999}]}'],
)
def test_overflowing_float_literals_are_rejected_not_turned_into_infinity(text: str) -> None:
    # The first version returned {"v": inf}: parse_constant only sees NaN/Infinity tokens.
    assert _reason(text) == "non_finite"


def test_finite_floats_and_large_but_finite_values_are_kept_exactly() -> None:
    result = extract_json_object('{"a": 1e308, "b": -0.0, "c": 2.5e-320, "d": 0.1}')
    assert result == {"a": 1e308, "b": -0.0, "c": 2.5e-320, "d": 0.1}
    assert str(result["b"]) == "-0.0"


def test_integer_literal_beyond_the_conversion_limit_is_an_extraction_error() -> None:
    # The first version let int()'s ValueError escape instead of JsonExtractionError.
    assert _reason('{"v": ' + "1" * 5000 + "}") == "number_too_long"


@pytest.mark.parametrize("text", ["[" * 100_000, '{"a":' * 100_000 + "1" + "}" * 100_000])
def test_nesting_beyond_the_interpreter_limit_is_an_extraction_error(text: str) -> None:
    # The first version let RecursionError escape for arrays; deep objects were accepted.
    assert _reason(text) in {"too_deep", "invalid_json"}


def test_depth_bound_is_explicit_and_configurable() -> None:
    def nested(depth: int) -> str:
        return '{"a":' * depth + "1" + "}" * depth

    assert extract_json_object(nested(32))  # DEFAULT_MAX_DEPTH
    assert _reason(nested(33)) == "too_deep"
    assert _reason('{"a": [[1]]}', max_depth=2) == "too_deep"
    assert extract_json_object('{"a": [[1]]}', max_depth=3) == {"a": [[1]]}


def test_length_bound_is_checked_before_parsing() -> None:
    text = '{"a": "' + "x" * 50 + '"}'
    assert _reason(text, max_chars=len(text) - 1) == "too_long"
    assert extract_json_object(text, max_chars=len(text)) == {"a": "x" * 50}
    assert _reason(" " * (DEFAULT_MAX_CHARS + 1)) == "too_long"


@pytest.mark.parametrize(
    "text",
    ['{"a": "\\ud800"}', '{"\\udfff": 1}', '{"a": ["ok", "\\ud800x"]}', '{"a": "' + "\ud800" + '"}'],
)
def test_unpaired_surrogates_are_rejected(text: str) -> None:
    assert _reason(text) == "unpaired_surrogate"


def test_paired_surrogate_escapes_are_a_normal_character() -> None:
    assert extract_json_object('{"emoji": "\\ud83d\\ude00"}') == {"emoji": "\U0001f600"}


def test_duplicate_keys_spelled_with_escapes_are_detected() -> None:
    assert _reason('{"a": 1, "\\u0061": 2}') == "duplicate_key"


def test_messages_never_echo_model_output_and_nothing_is_chained() -> None:
    secret = "MODEL-OUTPUT-CANARY"
    for text in (
        '{"' + secret + '": 1, "' + secret + '": 2}',  # duplicate key
        '{"' + secret + '": tru}',  # malformed
        f"{secret} {{}}",  # prose
        f'{FENCE}json\n{{"{secret}": 1}}\n{FENCE} {secret}',  # incomplete fence
    ):
        with pytest.raises(JsonExtractionError) as caught:
            extract_json_object(text)
        assert secret not in str(caught.value)
        assert caught.value.__cause__ is None
        assert caught.value.__context__ is None  # the decoder error holds the whole output


def test_malformed_json_reports_position_only() -> None:
    with pytest.raises(JsonExtractionError) as caught:
        extract_json_object('{"a": 1,\n "b": }')
    assert caught.value.reason == "invalid_json"
    assert "line 2, column" in str(caught.value)


@pytest.mark.parametrize(
    "text",
    [
        " {\"a\": 1}",  # NO-BREAK SPACE is not JSON whitespace
        "{\"a\": 1} ",
        "﻿{\"a\": 1}",  # a byte-order mark is not JSON whitespace either
    ],
)
def test_only_json_whitespace_may_surround_the_object(text: str) -> None:
    assert _reason(text) == "invalid_json"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"{FENCE}JSON\n{{\"ok\": 1}}\n{FENCE}", {"ok": 1}),
        (f"{FENCE}json  \r\n{{\"ok\": 1}}\r\n{FENCE}\t", {"ok": 1}),
        (f"{FENCE}json\n{{\"code\": \"{FENCE}\"}}\n{FENCE}", {"code": FENCE}),
        (f"{FENCE}json\n\n  {{\"ok\": 1}}  \n\n{FENCE}", {"ok": 1}),
    ],
)
def test_fence_variants_that_are_still_one_complete_json_fence(
    text: str, expected: dict[str, object]
) -> None:
    assert extract_json_object(text) == expected


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (f"{FENCE}jsonc\n{{}}\n{FENCE}", "fence"),
        (f"{FENCE}python\n{{}}\n{FENCE}", "fence"),
        (f"{FENCE} json\n{{}}\n{FENCE}", "fence"),
        (f"{FENCE}json\n{{}}", "fence"),
        (f"{FENCE}json\n{FENCE}", "fence"),
        (f"{FENCE}json\n{{\"a\": 1}}\n{FENCE}\n{FENCE}json\n{{\"b\": 2}}\n{FENCE}", "invalid_json"),
        ("``json\n{}\n``", "invalid_json"),
        (f"{FENCE}json\n[1]\n{FENCE}", "not_object"),
        ("{} {}", "invalid_json"),
        ('{"a": 1}\n{"b": 2}', "invalid_json"),
        ("  \t\r\n ", "invalid_json"),
    ],
)
def test_malformed_repeated_or_mislabelled_fences_and_multiple_values_fail(
    text: str, reason: str
) -> None:
    assert _reason(text) == reason


@pytest.mark.parametrize(
    "text",
    [
        '{"plan_version": "plan.v1", "steps": [{"args": {"period": {"kind": "latest_fy"}}}]}',
        '{"n": -12, "x": 3.25, "e": 1E-3, "s": "caf\\u00e9", "u": "\\u00e9", "z": null}',
        '{"a": {"b": {"c": [1, 2, {"d": true}]}}}',
    ],
)
def test_accepted_output_equals_json_loads_without_hooks(text: str) -> None:
    # No repair or coercion: the result is exactly what the standard parser returns.
    assert extract_json_object(text) == json.loads(text)
    assert extract_json_object(f"{FENCE}json\n{text}\n{FENCE}") == json.loads(text)


@pytest.mark.parametrize(("kwargs"), [{"max_chars": 0}, {"max_depth": -1}, {"max_chars": True}])
def test_invalid_bounds_are_programming_errors(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="positive integer") as caught:
        extract_json_object("{}", **kwargs)  # type: ignore[arg-type]
    assert not isinstance(caught.value, JsonExtractionError)


def test_every_reason_has_a_fixed_message() -> None:
    reasons = {
        "too_long", "unpaired_surrogate", "fence", "invalid_json", "duplicate_key",
        "non_finite", "number_too_long", "too_deep", "not_object",
    }
    for reason in reasons:
        assert JsonExtractionError(reason).reason == reason
