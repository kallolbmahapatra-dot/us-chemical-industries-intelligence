"""Reasoning-block removal (ADR-0013 decision 4; RES-07; review finding F-01)."""

from __future__ import annotations

import random
import re

import pytest

from cii.platform.models.sanitize import strip_reasoning

DOTTED_I = "İ"  # İ: str.lower() turns it into two code points, shifting every later index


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


# --- F-01: length-changing case conversion ------------------------------------------------


def test_the_premise_holds_dotted_i_changes_length_under_lower() -> None:
    # If this ever stops being true the F-01 tests below would no longer exercise the defect.
    assert len(DOTTED_I) == 1 and len(DOTTED_I.lower()) == 2


COUNTS = [1, 2, 3, 7, 25, 200]


@pytest.mark.parametrize("count", COUNTS)
def test_dotted_i_before_complete_blocks(count: int) -> None:
    prefix = DOTTED_I * count
    assert strip_reasoning(f"{prefix}<think>SECRET</think>answer") == (f"{prefix}answer", True)
    assert strip_reasoning(f"{prefix}<THINK>SECRET</THINK>answer") == (f"{prefix}answer", True)
    # A complete block followed by a dangling close and an unterminated open, all after the İ run.
    raw = f"{prefix}<think>SECRET-1</think>SECRET-2</think>answer<think>SECRET-3"
    assert strip_reasoning(raw) == ("answer", True)


@pytest.mark.parametrize("count", COUNTS)
def test_dotted_i_before_a_dangling_closing_tag(count: int) -> None:
    prefix = DOTTED_I * count
    # The İ run is hidden reasoning that precedes the dangling close: it must go with it, and the
    # whole answer must survive (the defect cut ``count`` characters from its start).
    assert strip_reasoning(f"{prefix}SECRET</think>answer") == ("answer", True)
    assert strip_reasoning(f"{prefix}SECRET</THINK>the whole answer") == ("the whole answer", True)
    # İ inside the answer after the close is kept intact.
    assert strip_reasoning(f"SECRET</think>{prefix} answer") == (f"{prefix} answer", True)


@pytest.mark.parametrize("count", COUNTS)
def test_dotted_i_before_an_unterminated_opening_tag(count: int) -> None:
    prefix = DOTTED_I * count
    # The defect kept ``count`` extra characters, i.e. the start of the tag and then the reasoning.
    assert strip_reasoning(f"{prefix}<think>SECRET-PLAN") == (prefix, True)
    assert strip_reasoning(f"answer {prefix}<think>SECRET-PLAN") == (f"answer {prefix}", True)
    assert strip_reasoning(f"SECRET</think>{prefix} answer <think>SECRET-PLAN") == (
        f"{prefix} answer", True,
    )


@pytest.mark.parametrize("count", COUNTS)
@pytest.mark.parametrize(
    "template",
    [
        "{p}<think>SECRET-PLAN</think>answer",
        "{p}SECRET-PLAN</think>answer",
        "answer{p}<think>SECRET-PLAN",
        "{p}<think>SECRET-PLAN</think>{p}answer{p}<think>SECRET-PLAN",
        "{p}SECRET-PLAN</think>{p}answer{p}<think>SECRET-PLAN",
    ],
)
def test_no_hidden_reasoning_survives_and_the_answer_is_preserved(
    template: str, count: int
) -> None:
    text, found = strip_reasoning(template.format(p=DOTTED_I * count))
    assert found
    assert "SECRET" not in text and "PLAN" not in text
    assert "<" not in text and "think" not in text.lower()  # not even a fragment of a tag
    if "answer" in template:
        assert "answer" in text  # the legitimate text is whole, not truncated


# --- behaviour on ordinary text is unchanged -----------------------------------------------


def _legacy(text: str) -> tuple[str, bool]:
    """The implementation before F-01. Correct for any text whose ``lower()`` keeps its length
    (e.g. ASCII), which is what the differential test below restricts itself to."""
    open_tag, close_tag = "<think>", "</think>"
    cleaned, count = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL).subn("", text)
    found = count > 0
    lowered = cleaned.lower()
    close_at = lowered.rfind(close_tag)
    if close_at != -1:
        cleaned = cleaned[close_at + len(close_tag):]
        found = True
        lowered = cleaned.lower()
    open_at = lowered.find(open_tag)
    if open_at != -1:
        cleaned = cleaned[:open_at]
        found = True
    return cleaned.strip(), found


_ASCII_PIECES = ["<think>", "</think>", "<THINK>", "</Think>", "a", "b c", " ", "\n", "<", ">",
                 "think", "</", "x<y", "SECRET", "answer"]


def test_ascii_behaviour_is_identical_to_the_previous_implementation() -> None:
    rng = random.Random(20261123)
    for _ in range(5000):
        raw = "".join(rng.choice(_ASCII_PIECES) for _ in range(rng.randint(0, 12)))
        assert strip_reasoning(raw) == _legacy(raw), raw


# An oracle that works on token lists, so it has no string offsets that could be shifted.
_OPEN, _CLOSE = "<think>", "</think>"
_LEGIT = ["ans", " ", "İ", "İİ", "line\n", "ok.", "ß", "ǅ", "Σ"]
_HIDDEN = ["SECRET", "PLAN"]


def _oracle(tokens: list[str]) -> tuple[str, bool]:
    kept: list[str] = []
    found = False
    index = 0
    while index < len(tokens):  # 1. complete blocks, leftmost and non-greedy
        if tokens[index] == _OPEN and _CLOSE in tokens[index + 1:]:
            index = tokens.index(_CLOSE, index + 1) + 1
            found = True
        else:
            kept.append(tokens[index])
            index += 1
    if _CLOSE in kept:  # 2. dangling close: drop everything up to the last one
        last = len(kept) - 1 - kept[::-1].index(_CLOSE)
        kept = kept[last + 1:]
        found = True
    if _OPEN in kept:  # 3. unterminated open: drop it and everything after
        kept = kept[: kept.index(_OPEN)]
        found = True
    return "".join(kept).strip(), found


def test_random_mixtures_match_an_offset_free_oracle_and_never_leak() -> None:
    rng = random.Random(7)
    pool = [_OPEN, _CLOSE, *_LEGIT, *_HIDDEN]
    for _ in range(5000):
        tokens = [rng.choice(pool) for _ in range(rng.randint(0, 14))]
        raw = "".join(tokens)
        text, found = strip_reasoning(raw)
        assert (text, found) == _oracle(tokens), tokens
        assert _OPEN not in text.lower() and _CLOSE not in text.lower()


@pytest.mark.parametrize("variant", ["<thinK>", "<thınk>", "<thİnk>"])
def test_look_alike_tags_are_treated_consistently_in_all_three_shapes(variant: str) -> None:
    """Whatever the tag patterns decide about a look-alike character, they decide it the same way
    for complete blocks, dangling closes and unterminated opens (they share one flag set)."""
    close = variant.replace("<", "</", 1)
    shapes = {
        "complete": f"{variant}SECRET{close}answer",
        "dangling": f"SECRET{close}answer",
        "unterminated": f"answer{variant}SECRET",
    }
    outcomes = {name: strip_reasoning(raw) for name, raw in shapes.items()}
    recognised = {found for _, found in outcomes.values()}
    assert len(recognised) == 1
    for name, (text, found) in outcomes.items():
        if found:
            assert "SECRET" not in text, name
        else:
            assert text == shapes[name], name  # not a tag: left exactly as it was
