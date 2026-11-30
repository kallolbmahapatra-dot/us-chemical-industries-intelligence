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
        if mode == "limitations":
            cleaned = _clean(line)
            if cleaned:
                result.limitations.append(cleaned)
            continue
        for piece in _sentences_of(line):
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
    "P2FormatError",
    "SplitDraft",
    "make_draft",
    "rebuild_text",
    "render_p2",
    "sentence_with_labels",
    "split_draft",
]
