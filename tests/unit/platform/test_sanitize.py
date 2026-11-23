"""Reasoning-block removal (ADR-0013 decision 4; RES-07)."""

from __future__ import annotations

import pytest

from cii.platform.models.sanitize import strip_reasoning


@pytest.mark.parametrize(
    ("raw", "expected", "found"),
    [
        ("Plain answer.", "Plain answer.", False),
        ("<think>step 1\nstep 2</think>\n\nFinal answer.", "Final answer.", True),
        ("<THINK>upper</THINK>Answer", "Answer", True),
        ("A <think>x</think> B <think>y</think> C", "A  B  C", True),
        ("reasoning emitted after a template-opened block</think>Answer", "Answer", True),
        ("Answer start <think>truncated reasoning without end", "Answer start", True),
        ("<think>only reasoning</think>", "", True),
        ("", "", False),
    ],
)
def test_strip_reasoning(raw: str, expected: str, found: bool) -> None:
    assert strip_reasoning(raw) == (expected, found)


def test_no_reasoning_text_survives_any_shape() -> None:
    for raw in ("<think>SECRET-PLAN</think>ok", "SECRET-PLAN</think>ok", "ok<think>SECRET-PLAN"):
        text, found = strip_reasoning(raw)
        assert "SECRET-PLAN" not in text
        assert found
