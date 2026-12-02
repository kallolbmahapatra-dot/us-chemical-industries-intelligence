"""Draft parsing and rendering (I §4.5-§4.7; H §8.1 step 2).

``split_draft`` turns model Markdown into ``DraftSentence`` objects: one per sentence, with the
evidence labels written in or right after it (``[E3]``, ``[E1][E4]``, ``[E1, E4]``; a malformed
label such as ``[E]`` or ``[e3]`` is kept as written so the validator reports it). Label markers are
removed from the sentence text, so a label's digits are never mistaken for a number (H §8.2 V6).

Structure markers: a line starting with ``Interpretation:`` switches to the interpretation part,
``Limitations:`` to the limitations list, ``Source facts:`` / ``Calculated metrics:`` back to facts.
Markdown headings are structure, not claims, and are dropped. Each sentence gets a part:
``interpretation`` after the marker; otherwise ``calculations`` when every label it cites is a
calculation, else ``facts``. The three parts are rendered separately by ``finalize``.

``render_p2`` renders the P2 JSON object deterministically into the same Markdown form.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from cii.agents.runtime import SentencePart
from cii.contracts.citations import DraftAnswer, DraftSentence
from cii.contracts.enums import PromptStrategy

_LABEL = re.compile(r"\[\s*(E[0-9]*(?:\s*[,;]\s*E[0-9]*)*)\s*\]", re.IGNORECASE)
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(?P<text>.*)$")
_MARKER = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*|__)?(?P<name>interpretation|limitations?|source\s+facts|"
    r"calculated\s+metrics)(?:\*\*|__)?\s*:?\s*(?:\*\*|__)?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
# A part marker inside a line needs its colon ("... [E3]. Limitations: ..."); "Limitations in supply ..." is prose.
_INLINE_MARKER = re.compile(
    r"^\s*(?:\*\*|__)?(?P<name>interpretation|limitations?)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?\s*(?P<rest>.*)$",
    re.IGNORECASE,
)
_BULLET = re.compile("^\\s*(?:[-*+\u2022]|\\d{1,2}[.)])\\s+")
_EMPHASIS = re.compile(r"(\*\*|__)")
_BOUNDARY = re.compile("(?<=[.!?])[\"')\\]]*\\s+(?=[\\[(\"'\u201cA-Z0-9$])")
_ABBREVIATIONS = frozenset(
    {
        "inc", "corp", "co", "ltd", "llc", "plc", "no", "mr", "ms", "dr", "vs", "e.g", "i.e",
        "u.s", "approx", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
        "nov", "dec", "st", "fig", "est", "n.v", "s.a", "u.k", "etc",
    }
)


# A sentence about the prompt, the evidence list or the checks rather than about a company (live
# 2026-12-02: "The period for the figure cited as is FY2025.", "No filing evidence was provided to verify
# the accuracy of the calculation table data.", "The evidence provided does not include any data ...").
META_LANGUAGE = re.compile(
    r"\b(?:calculation\s+table|evidence\s+labels?|cited\s+as|cited\s+passages?|these\s+instructions|"
    r"in\s+the\s+(?:provided\s+|given\s+|available\s+|retrieved\s+)?(?:evidence|context|data\s+provided)|"
    r"(?:evidence|data|information|context|passages?)\s+(?:(?:was|were|is|are|has\s+been|have\s+been)\s+(?:not\s+)?)?"
    r"(?:provided|given|supplied|listed)(?!\s+by\b)|"
    r"(?:provided|given|supplied)\s+(?:evidence|data|information|context|passages?)|"
    r"labels?\s+\[?E\d|"
    # "The evidence does not provide specific financial metrics ..." (live 2026-12-02): the prompt's evidence
    # block as the subject of a sentence
    r"^\s*(?:the|this)\s+(?:provided\s+|retrieved\s+|available\s+|cited\s+|sec\s+)?(?:filing\s+)?evidence\b|"
    # "The reporting period for this figure is FY2025." (live 2026-12-02, Scenario 5 turn 1): about the
    # answer's own figure; the period is added to the figure's sentence deterministically
    r"^\s*(?:the\s+)?(?:reporting\s+)?(?:period|fiscal\s+(?:year|period))\s+(?:for|of)\s+"
    r"(?:this|that|the|these|those)\s+(?:figures?|values?|calculations?|metrics?|numbers?|results?|data)\b|"
    # ... and any "The reporting period for this revenue is FY2025." (live 2026-12-02, Run B): a sentence that
    # only restates a period
    r"^\s*(?:the\s+)?(?:reporting\s+)?(?:period|fiscal\s+(?:year|period))\s+(?:for|of)\s+[\w\s.,'\u2019&-]{1,80}?\s+"
    r"(?:is|was|are|were)\s+(?:fy\s?\d{2,4}|fiscal(?:\s+year)?\s+\d{4}|q[1-4]|\d{4}|the\s+(?:fiscal\s+)?year|as\s+of)\b)",
    re.IGNORECASE,
)
# "According to the evidence provided, ..." in front of a real statement: the lead-in goes, the statement stays.
_META_LEAD_IN = re.compile(
    r"^(?:(?:according\s+to|based\s+on|per|from)\s+(?:the\s+)?(?:provided\s+|given\s+|available\s+)?"
    r"(?:evidence|data|information|calculation\s+table|context)(?:\s+(?:provided|given|available))?\s*,\s*|"
    # "The SEC filing evidence shows that Dow Inc. reported ..." (live 2026-12-02)
    r"(?:the\s+)?(?:provided\s+|retrieved\s+|available\s+|sec\s+)?(?:filing\s+)?evidence\s+"
    r"(?:shows|indicates|suggests|states|confirms|demonstrates)\s+(?:that\s+)?)",
    re.IGNORECASE,
)

def without_meta_lead_in(text: str) -> str:
    """``text`` without an "According to the evidence provided," lead-in (first letter re-capitalized)."""
    stripped = _META_LEAD_IN.sub("", text, count=1)
    if stripped == text or not stripped:
        return text
    return stripped[0].upper() + stripped[1:]


def is_meta_language(text: str) -> bool:
    """Whether ``text`` talks about the prompt, its evidence or its checks instead of a company."""
    return bool(META_LANGUAGE.search(without_meta_lead_in(text)))



@dataclass
class SplitDraft:
    sentences: list[DraftSentence] = field(default_factory=list)
    parts: dict[int, SentencePart] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)


def _labels(text: str) -> list[str]:
    found: list[str] = []
    for match in _LABEL.finditer(text):
        for raw in re.split(r"[,;]", match.group(1)):
            label = raw.strip()
            if label and label not in found:
                found.append(label)
    return found


def _clean(text: str) -> str:
    stripped = _LABEL.sub(" ", text)
    stripped = _EMPHASIS.sub("", stripped)
    stripped = " ".join(stripped.split())
    return re.sub(r"\s+([.,;:!?])", r"\1", stripped).strip()


def _sentences_of(line: str) -> list[str]:
    pieces: list[str] = []
    start = 0
    for match in _BOUNDARY.finditer(line):
        before = line[start : match.start()].rstrip("\"')]").rstrip(".!?")
        last_word = before.rsplit(" ", 1)[-1].lower().rstrip(".")
        if last_word in _ABBREVIATIONS or (len(last_word) == 1 and last_word.isalpha()):
            continue
        pieces.append(line[start : match.start()])
        start = match.end()
    pieces.append(line[start:])
    merged: list[str] = []
    for piece in pieces:
        if merged and not _clean(piece) and _labels(piece):
            merged[-1] = f"{merged[-1]} {piece}"  # a label written after the full stop
        elif piece.strip():
            merged.append(piece)
    return merged


def _is_part_marker(line: str, marker: re.Match[str]) -> bool:
    """A part marker has its colon, stands alone on its line, or is emphasized ("**Limitations**")."""
    head = line[: marker.start("rest")]
    return ":" in head or not marker.group("rest").strip() or "**" in head or "__" in head


def split_draft(text: str, is_calculation_label: Callable[[str], bool] | None = None) -> SplitDraft:
    result = SplitDraft()
    mode: str = "facts"
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading = _HEADING.match(line)
        if heading is not None:
            line = heading.group("text").strip()
            marker = _MARKER.match(line)
            if marker is None:
                continue  # headings are structure, not claims
        marker = _MARKER.match(line)
        if marker is not None and not _is_part_marker(line, marker):
            marker = None  # "Limitations in supply could ..." is a sentence, not a part marker
        if marker is not None:
            name = marker.group("name").lower()
            mode = (
                "interpretation"
                if name.startswith("interpretation")
                else "limitations" if name.startswith("limitation") else "facts"
            )
            line = marker.group("rest").strip()
            if not line:
                continue
        line = _BULLET.sub("", line)
        # A limitations line is read sentence by sentence too: "Limitations: The ratio could not be
        # calculated. ... Interpretation: Despite the negative margins, ..." on one line (live 2026-12-02)
        # switches back to interpretation at its marker.
        for piece in _sentences_of(line):
            inline = _INLINE_MARKER.match(piece.strip())
            if inline is not None:
                # "... [E3]. Limitations: Key ratios are missing." on one line (live 2026-12-02): the
                # marker switches the part from here on, as it does at the start of a line
                name = inline.group("name").lower()
                mode = (
                    "interpretation"
                    if name.startswith("interpretation")
                    else "limitations" if name.startswith("limitation") else "facts"
                )
                piece = inline.group("rest")
                if mode == "limitations":
                    cleaned = _clean(piece)
                    if cleaned:
                        result.limitations.append(cleaned)
                    continue
            elif mode == "limitations":
                cleaned = _clean(piece)
                if cleaned:
                    result.limitations.append(cleaned)
                continue
            cleaned = _clean(piece)
            if not cleaned:
                continue
            labels = _labels(piece)
            index = len(result.sentences)
            result.sentences.append(DraftSentence(index=index, text=cleaned, labels=labels))
            if mode == "interpretation":
                part: SentencePart = "interpretation"
            elif labels and is_calculation_label is not None and all(
                is_calculation_label(label) for label in labels
            ):
                part = "calculations"
            else:
                part = "facts"
            result.parts[index] = part
    return result


def make_draft(
    strategy: PromptStrategy,
    text: str,
    is_calculation_label: Callable[[str], bool] | None = None,
) -> tuple[DraftAnswer, dict[int, SentencePart]]:
    split = split_draft(text, is_calculation_label)
    draft = DraftAnswer(
        strategy=strategy, text=text, sentences=split.sentences, limitations=split.limitations
    )
    return draft, split.parts


def sentence_with_labels(sentence: DraftSentence, labels: list[str]) -> str:
    """The sentence with ``labels`` written before its final punctuation."""
    text = sentence.text
    if not labels:
        return text
    markers = "".join(f"[{label}]" for label in labels)
    if text and text[-1] in ".!?":
        return f"{text[:-1]} {markers}{text[-1]}"
    return f"{text} {markers}"


def rebuild_text(sentences: list[DraftSentence], parts: Mapping[int, SentencePart]) -> str:
    """Markdown of the kept sentences (labels as written), interpretation after its marker."""
    facts = [sentence_with_labels(s, s.labels) for s in sentences if parts.get(s.index) != "interpretation"]
    interpretation = [
        sentence_with_labels(s, s.labels) for s in sentences if parts.get(s.index) == "interpretation"
    ]
    lines = [" ".join(facts)] if facts else []
    if interpretation:
        lines.append("Interpretation: " + " ".join(interpretation))
    return "\n".join(lines)


class P2FormatError(ValueError):
    """The P2 JSON object does not have the I §4.5 shape (message is fixed text)."""


def render_p2(obj: Mapping[str, Any]) -> str:
    summary = obj.get("summary")
    claims = obj.get("claims")
    limitations = obj.get("limitations", [])
    if not isinstance(summary, str) or not isinstance(claims, list) or not isinstance(limitations, list):
        raise P2FormatError("summary must be a string, claims and limitations lists")
    if set(obj) - {"summary", "claims", "limitations"}:
        raise P2FormatError("only summary, claims and limitations are allowed")
    lines: list[str] = []
    if summary.strip():
        lines.append(summary.strip())
    interpretation: list[str] = []
    for position, claim in enumerate(claims):
        if not isinstance(claim, dict) or set(claim) - {"text", "evidence"}:
            raise P2FormatError(f"claims[{position}] must have text and evidence only")
        text, evidence = claim.get("text"), claim.get("evidence", [])
        if not isinstance(text, str) or not text.strip():
            raise P2FormatError(f"claims[{position}].text must be a non-empty string")
        if not isinstance(evidence, list) or not all(isinstance(e, str) for e in evidence):
            raise P2FormatError(f"claims[{position}].evidence must be a list of labels")
        body = text.strip()
        is_interpretation = body.lower().startswith("interpretation:")
        if is_interpretation:
            body = body.split(":", 1)[1].strip()
        if body and body[-1] not in ".!?":
            body += "."
        markers = "".join(f"[{label.strip()}]" for label in evidence if label.strip())
        rendered = f"{body[:-1]} {markers}{body[-1]}" if markers else body
        (interpretation if is_interpretation else lines).append(
            rendered if is_interpretation else f"- {rendered}"
        )
    if interpretation:
        lines.append("Interpretation: " + " ".join(interpretation))
    for item in limitations:
        if isinstance(item, str) and item.strip():
            lines.append(f"Limitations: {item.strip()}")
    return "\n".join(lines)


__all__ = [
    "META_LANGUAGE",
    "P2FormatError",
    "SplitDraft",
    "is_meta_language",
    "make_draft",
    "rebuild_text",
    "render_p2",
    "sentence_with_labels",
    "split_draft",
    "without_meta_lead_in",
]
