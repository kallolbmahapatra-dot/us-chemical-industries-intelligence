"""Response sanitation (ADR-0013 decision 4; ADR-0011 decision 8; K §6 hidden reasoning).

Reasoning blocks are removed before anything is stored, traced or shown; only the boolean
``raw_reasoning_present`` survives.

Every cut position comes from a regular-expression match on the string that is being cut. Do not
compute positions on a transformed copy (``text.lower()``): case conversion can change the length
of the text (``"\\u0130".lower()`` is two code points), which moves every later position and either
truncates the legitimate answer or leaves reasoning in it (review finding F-01).
"""

from __future__ import annotations

import re

# One flag set for all three patterns, so a tag that one of them recognises is recognised by the
# others too. Matching is Unicode case-insensitive; it is not a case conversion of the text.
_FLAGS = re.IGNORECASE
_THINK_BLOCK = re.compile(r"<think>.*?</think>", _FLAGS | re.DOTALL)
_CLOSE_TAG = re.compile(r"</think>", _FLAGS)
_OPEN_TAG = re.compile(r"<think>", _FLAGS)


def strip_reasoning(text: str) -> tuple[str, bool]:
    """Return ``(sanitized_text, reasoning_found)``.

    Handles complete ``<think>…</think>`` blocks, a dangling ``</think>`` (chat templates that
    open the block in the prompt) and an unterminated ``<think>`` (truncated generations), so no
    reasoning text survives in any of the three shapes.
    """
    cleaned, count = _THINK_BLOCK.subn("", text)
    found = count > 0
    last_close: re.Match[str] | None = None
    for last_close in _CLOSE_TAG.finditer(cleaned):
        pass
    if last_close is not None:
        cleaned = cleaned[last_close.end():]
        found = True
    first_open = _OPEN_TAG.search(cleaned)
    if first_open is not None:
        cleaned = cleaned[: first_open.start()]
        found = True
    return cleaned.strip(), found


__all__ = ["strip_reasoning"]
