"""Hidden-reasoning removal at the observability boundary (K §6; OBS-U-02)."""

from __future__ import annotations

import pytest

from cii.observability.reasoning import REASONING_KEYS, is_reasoning_key, strip_reasoning

DOTTED_I = "İ"  # str.lower() turns it into two code points (review finding F-01)


@pytest.mark.parametrize(
    ("raw", "expected", "found"),
    [
        ("Plain answer.", "Plain answer.", False),
        ("", "", False),
        ("a < b and b > c", "a < b and b > c", False),
        ("  untouched spacing  ", "  untouched spacing  ", False),
        ("<think>step 1\nstep 2</think>\n\nFinal answer.", "Final answer.", True),
        ("<THINK>upper</THINK>Answer", "Answer", True),
        ("< think >spaced</ think >Answer", "Answer", True),
        ("<thinking>x</thinking>Answer", "Answer", True),
        ("<reasoning effort='high'>x</reasoning>Answer", "Answer", True),
        ("A <think>x</think> B <think>y</think> C", "A  B  C", True),
        ("<think>outer <think>inner</think>Answer", "Answer", True),
        ("reasoning emitted after a template-opened block</think>Answer", "Answer", True),
        ("Answer start <think>truncated reasoning without end", "Answer start", True),
        ("<think>only reasoning</think>", "", True),
        ("X<think>S1</think>S2</think>answer<think>S3", "answer", True),
        ("<thinker>not a reasoning tag</thinker>", "<thinker>not a reasoning tag</thinker>", False),
    ],
)
def test_strip_reasoning(raw: str, expected: str, found: bool) -> None:
    assert strip_reasoning(raw) == (expected, found)


def test_no_reasoning_text_survives_any_shape() -> None:
    for raw in ("<think>SECRET-PLAN</think>ok", "SECRET-PLAN</think>ok", "ok<think>SECRET-PLAN"):
        text, found = strip_reasoning(raw)
        assert "SECRET-PLAN" not in text
        assert found


@pytest.mark.parametrize("count", [1, 2, 7, 200])
def test_positions_are_not_shifted_by_length_changing_case_conversion(count: int) -> None:
    prefix = DOTTED_I * count
    assert strip_reasoning(f"{prefix}<think>SECRET</think>answer") == (f"{prefix}answer", True)
    assert strip_reasoning(f"{prefix}<THINK>SECRET</THINK>answer") == (f"{prefix}answer", True)


def test_many_unclosed_tags_are_handled_in_one_scan() -> None:
    # 100,000 opening tags: a per-tag rescan of the rest of the text would not finish.
    text, found = strip_reasoning("answer " + "<think>" * 100_000)
    assert (text, found) == ("answer", True)
    text, found = strip_reasoning("</think>" * 100_000 + "answer")
    assert (text, found) == ("answer", True)


@pytest.mark.parametrize("key", sorted(REASONING_KEYS) + ["Reasoning", "reasoning-content", " thinking "])
def test_reasoning_keys_are_recognised(key: str) -> None:
    assert is_reasoning_key(key) is True


@pytest.mark.parametrize("key", ["reason", "reasonable", "status", "think_time_ms", 7, None])
def test_other_keys_are_not_reasoning_keys(key: object) -> None:
    assert is_reasoning_key(key) is False
