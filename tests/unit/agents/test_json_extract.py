"""Tests for strict structured-output JSON extraction."""

from __future__ import annotations

import pytest

from cii.agents.json_extract import JsonExtractionError, extract_json_object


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
