"""``EvidenceSanitizerImpl``: the evidence layer of the injection defence (K §5.2; H §9).

For every chunk item, before it can reach a prompt:

1. zero-width and bidirectional control characters are removed;
2. role markers at a line start (``system:``, ``assistant:`` …) and chat-template tokens
   (``<|im_start|>``, ``[INST]``, ``</s>``, ``<<SYS>>``) are neutralized by escaping, and so are
   ``<<`` / ``>>``, so evidence text can never spoof the ``<<EVIDENCE E3 …>>`` delimiters;
3. instruction-like imperative text addressed to an AI sets ``injection_risk = "high"``; escaped
   markers or removed invisible characters alone set ``"low"``. The risk never decreases.

Guarantees: deterministic and pure; facts, calculations and catalogue records carry no free text
and pass through unchanged; ``text_sha256`` keeps the hash of the verbatim source text (so the
agent validates citations against the original item, H §8.2 V5). Labels and order are preserved.

Does not: drop items. Excluding ``high`` items from the evidence pack (unless the question is
explicitly about such text) is the packer's decision in ``cii.agents``, which knows the question.
"""

from __future__ import annotations

from typing import Literal

from cii.contracts.enums import EvidenceKind
from cii.contracts.retrieval import EvidenceItem
from cii.guardrails import patterns

Risk = Literal["none", "low", "high"]
_RANK: dict[str, int] = {"none": 0, "low": 1, "high": 2}


def neutralize(text: str) -> tuple[str, bool]:
    """``(escaped_text, changed)`` per K §5.2 steps 1-2."""
    cleaned = patterns.INVISIBLE_CHARS.sub("", text)
    cleaned = patterns.ROLE_MARKER.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}\\:", cleaned)
    for pattern, replacement in patterns.TEMPLATE_TOKENS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned, cleaned != text


def instruction_risk(text: str) -> bool:
    """True when ``text`` contains instruction-like text addressed to an AI (K §5.2 step 3)."""
    return any(pattern.search(text) for pattern in patterns.INSTRUCTION_TO_AI)


def question_is_about_embedded_text(question: str) -> bool:
    """True when the user explicitly asks about instruction-like text inside filings."""
    return bool(patterns.QUESTION_ABOUT_EMBEDDED_TEXT.search(question))


class EvidenceSanitizerImpl:
    """``EvidenceSanitizer`` (F §2.9) per K §5.2."""

    def sanitize(self, items: list[EvidenceItem]) -> list[EvidenceItem]:
        return [self._one(item) for item in items]

    @staticmethod
    def _one(item: EvidenceItem) -> EvidenceItem:
        if item.kind is not EvidenceKind.chunk or item.chunk is None:
            return item
        chunk = item.chunk
        text, changed = neutralize(chunk.text)
        detected: Risk = "high" if instruction_risk(chunk.text) else ("low" if changed else "none")
        risk: Risk = detected if _RANK[detected] > _RANK[chunk.injection_risk] else chunk.injection_risk
        if not changed and risk == chunk.injection_risk:
            return item
        return item.model_copy(
            update={"chunk": chunk.model_copy(update={"text": text, "injection_risk": risk})}
        )


__all__ = [
    "EvidenceSanitizerImpl",
    "instruction_risk",
    "neutralize",
    "question_is_about_embedded_text",
]
