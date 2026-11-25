"""Hidden-reasoning removal for anything that is logged or traced (K §6; L §7.1 "never traced").

The model gateway already strips reasoning blocks from completions (ADR-0013 decision 4). This
module repeats the removal at the observability boundary, because a caller can hand the tracer or
a logger text that never went through the gateway. It is a separate implementation on purpose:
``cii.observability`` imports nothing from ``cii.platform`` (M §3).

Only the boolean "reasoning was present" survives. The removed text is not returned, hashed,
measured or stored.

Recognised tags are ``<think>``, ``<thinking>`` and ``<reasoning>`` in any letter case, with
optional whitespace or attributes inside the angle brackets. Three shapes are handled: a complete
block, a closing tag without an opening tag (chat templates that open the block in the prompt:
everything before the closing tag is reasoning) and an opening tag without a closing tag (a
truncated generation: everything after the opening tag is reasoning).

Not handled: reasoning that is not delimited by one of these tags. A model that writes its
reasoning as ordinary prose cannot be recognised here.

Every position comes from one scan of the original string, so the work is linear in its length
and no position is computed on a case-converted copy (which can change the length of the text).
"""

from __future__ import annotations

import re

_TAG = re.compile(r"<\s*(/?)\s*(?:think|thinking|reasoning)\b[^<>]{0,64}>", re.IGNORECASE)
# Mapping keys whose value is reasoning text by name; such values are dropped, never inspected.
REASONING_KEYS = frozenset({
    "reasoning", "reasoning_content", "reasoning_text", "raw_reasoning", "thinking", "thoughts",
    "chain_of_thought", "scratchpad",
})


def strip_reasoning(text: str) -> tuple[str, bool]:
    """Return ``(text_without_reasoning, reasoning_found)``; the kept text is stripped."""
    if "<" not in text:
        return text, False
    pieces: list[str] = []
    cursor = 0
    opened = False
    found = False
    for tag in _TAG.finditer(text):
        found = True
        closing = bool(tag.group(1))
        if opened:
            if closing:
                opened = False
                cursor = tag.end()
            continue
        if closing:
            # No opening tag: everything kept so far was reasoning.
            pieces.clear()
        else:
            pieces.append(text[cursor : tag.start()])
            opened = True
        cursor = tag.end()
    if not found:
        return text, False
    if not opened:
        pieces.append(text[cursor:])
    return "".join(pieces).strip(), True


def is_reasoning_key(key: object) -> bool:
    """True for a mapping key that names hidden reasoning (``reasoning_content``, ``thinking``)."""
    if not isinstance(key, str):
        return False
    return key.strip().lower().replace("-", "_") in REASONING_KEYS


__all__ = ["REASONING_KEYS", "is_reasoning_key", "strip_reasoning"]
