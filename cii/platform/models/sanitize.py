"""Response sanitation (ADR-0013 decision 4; ADR-0011 decision 8; K §6 hidden reasoning).

Reasoning blocks are removed before anything is stored, traced or shown; only the boolean
``raw_reasoning_present`` survives.
"""

from __future__ import annotations

import re

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.IGNORECASE | re.DOTALL)
_OPEN = "<think>"
_CLOSE = "</think>"


def strip_reasoning(text: str) -> tuple[str, bool]:
    """Return ``(sanitized_text, reasoning_found)``.

    Handles complete ``<think>…</think>`` blocks, a dangling ``</think>`` (chat templates that
    open the block in the prompt) and an unterminated ``<think>`` (truncated generations), so no
    reasoning text survives in any of the three shapes.
    """
    cleaned, count = _THINK_BLOCK.subn("", text)
    found = count > 0
    lowered = cleaned.lower()
    close_at = lowered.rfind(_CLOSE)
    if close_at != -1:
        cleaned = cleaned[close_at + len(_CLOSE):]
        found = True
        lowered = cleaned.lower()
    open_at = lowered.find(_OPEN)
    if open_at != -1:
        cleaned = cleaned[:open_at]
        found = True
    return cleaned.strip(), found


__all__ = ["strip_reasoning"]
