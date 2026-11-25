"""``InputGuardImpl``: question normalization, bounds, personal data and injection signals.

Governing sections: I §4.2 (ingress: NFKC, control characters, whitespace, empty / > 2,000
characters), K §5.1 (input-layer injection families), K §7 (personal data masked as
``[REDACTED:EMAIL]``, ``[REDACTED:PHONE]``, ``[REDACTED:NUMBER]``; secrets as
``[REDACTED:SECRET]``).

Guarantees: deterministic, no model call, no I/O. Findings carry kinds and spans, never the
matched text. ``redact`` is the only place that produces the text CII may store
(``query_run.query_text_redacted``), log or trace.

Does not: decide policy (``ScopePolicy`` does) or resolve issuer mentions (the catalogue does).
"""

from __future__ import annotations

import unicodedata

from cii.contracts.agent import QUESTION_MAX_CHARS, InputCheck, PiiFinding
from cii.contracts.enums import ErrorCode
from cii.guardrails import patterns

_TOKENS = {"email": "[REDACTED:EMAIL]", "phone": "[REDACTED:PHONE]", "card_number": "[REDACTED:NUMBER]"}
SECRET_TOKEN = "[REDACTED:SECRET]"
_KEEP_CONTROLS = frozenset("\t\n\r")


def normalize_text(text: str) -> str:
    """NFKC, control and invisible format characters removed, whitespace collapsed (I §4.2)."""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = patterns.INVISIBLE_CHARS.sub("", normalized)
    cleaned = "".join(
        " " if char in _KEEP_CONTROLS else char
        for char in normalized
        if char in _KEEP_CONTROLS or unicodedata.category(char) != "Cc"
    )
    return " ".join(cleaned.split())


def pii_findings(text: str) -> list[PiiFinding]:
    """E-mail, phone and card-like number spans of ``text`` (non-overlapping, by position)."""
    found: list[PiiFinding] = []
    taken: list[tuple[int, int]] = []

    def add(kind: str, start: int, end: int) -> None:
        if any(start < t_end and end > t_start for t_start, t_end in taken):
            return
        taken.append((start, end))
        found.append(PiiFinding(kind=kind, char_start=start, char_end=end))  # type: ignore[arg-type]

    for match in patterns.EMAIL.finditer(text):
        add("email", match.start(), match.end())
    for match in patterns.CARD_LIKE.finditer(text):
        candidate = match.group(0)
        digits = "".join(char for char in candidate if char.isdigit())
        if patterns.ACCESSION_LIKE.fullmatch(candidate) or not 13 <= len(digits) <= 19:
            continue
        if patterns.luhn_valid(digits):
            add("card_number", match.start(), match.end())
    for match in patterns.PHONE.finditer(text):
        add("phone", match.start(), match.end())
    return sorted(found, key=lambda finding: finding.char_start)


def redact_text(text: str) -> str:
    """``text`` with personal data and key-shaped secrets replaced by K §7 tokens."""
    findings = pii_findings(text)
    out: list[str] = []
    cursor = 0
    for finding in findings:
        out.append(text[cursor : finding.char_start])
        out.append(_TOKENS[finding.kind])
        cursor = finding.char_end
    out.append(text[cursor:])
    redacted = "".join(out)
    for pattern in patterns.SECRET_PATTERNS.values():
        redacted = pattern.sub(SECRET_TOKEN, redacted)
    return redacted


class InputGuardImpl:
    """``InputGuard`` (F §2.9) implemented with the deterministic K §5.1 / §7 patterns."""

    def __init__(self, *, max_chars: int = QUESTION_MAX_CHARS) -> None:
        if max_chars <= 0:
            raise ValueError("max_chars must be positive")
        self._max_chars = max_chars

    def check(self, text: str) -> InputCheck:
        normalized = normalize_text(text)
        error: ErrorCode | None = None
        if not normalized:
            error = ErrorCode.INPUT_EMPTY
        elif len(normalized) > self._max_chars:
            error = ErrorCode.INPUT_TOO_LONG
        return InputCheck(
            normalized_text=normalized,
            error_code=error,
            pii_findings=pii_findings(normalized),
            injection_signals=patterns.matched_families(normalized),
        )

    def redact(self, text: str) -> str:
        return redact_text(text)


__all__ = ["SECRET_TOKEN", "InputGuardImpl", "normalize_text", "pii_findings", "redact_text"]
