"""Offset-preserving splitting primitives shared by the chunkers (H §2.1).

Every function works on half-open spans ``(start, end)`` of one text and never copies or edits
characters, so a chunk is always a verbatim slice of the normalized text. Spans are trimmed so
they never start or end with whitespace.

``recursive_split`` follows LangChain's ``RecursiveCharacterTextSplitter`` (H §2.1 C2): pick the
first separator present, split, keep pieces that fit, merge them up to ``size`` characters with
``overlap`` characters carried over, and recurse into pieces that do not fit with the remaining
separators. A separator's non-whitespace part (the ``.`` of ``". "``) stays with the piece before
it. A piece that still does not fit after the last separator is kept whole.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence

Span = tuple[int, int]

CHARS_PER_TOKEN = 4


def estimate_tokens(chars: int) -> int:
    """H §2.1 token estimate ``ceil(chars / 4)`` (deterministic; not a model-token count)."""
    return math.ceil(chars / CHARS_PER_TOKEN)


def trim(text: str, start: int, end: int) -> Span:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def pieces(text: str, start: int, end: int, separator: str) -> list[Span]:
    kept = len(separator.rstrip())
    found: list[Span] = []
    position = start
    while True:
        index = text.find(separator, position, end)
        piece_end = end if index == -1 else index + kept
        span = trim(text, position, piece_end)
        if span[1] > span[0]:
            found.append(span)
        if index == -1:
            return found
        position = index + len(separator)


def merge(spans: Sequence[Span], size: int, overlap: int) -> list[Span]:
    out: list[Span] = []
    current: deque[Span] = deque()
    for span in spans:
        if current and span[1] - current[0][0] > size:
            out.append((current[0][0], current[-1][1]))
            while current and (
                current[-1][1] - current[0][0] > overlap or span[1] - current[0][0] > size
            ):
                current.popleft()
        current.append(span)
    if current:
        out.append((current[0][0], current[-1][1]))
    return out


def recursive_split(
    text: str, start: int, end: int, separators: Sequence[str], size: int, overlap: int
) -> list[Span]:
    if not separators:
        span = trim(text, start, end)
        return [span] if span[1] > span[0] else []
    chosen = len(separators) - 1
    for index, separator in enumerate(separators):
        if text.find(separator, start, end) != -1:
            chosen = index
            break
    rest = separators[chosen + 1 :]
    out: list[Span] = []
    good: list[Span] = []
    for span in pieces(text, start, end, separators[chosen]):
        if span[1] - span[0] <= size:
            good.append(span)
            continue
        if good:
            out.extend(merge(good, size, overlap))
            good = []
        if rest:
            out.extend(recursive_split(text, span[0], span[1], rest, size, overlap))
        else:
            out.append(span)
    if good:
        out.extend(merge(good, size, overlap))
    return out


def row_spans(text: str, start: int, end: int) -> list[Span]:
    """The ``\\n``-separated rows of a rendered table block."""
    return pieces(text, start, end, "\n")


__all__ = [
    "CHARS_PER_TOKEN",
    "Span",
    "estimate_tokens",
    "merge",
    "pieces",
    "recursive_split",
    "row_spans",
    "trim",
]
