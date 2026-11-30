"""Shared sectioning machinery (H §1.3): candidates, TOC suppression, ordered selection, flags.

The algorithm, common to every form:

1. Candidates are heading-like blocks whose text matches the form's item pattern; in-document
   TOC hyperlinks whose context names an item add their target block as a ``toc_anchor``
   candidate (used preferentially, H §1.3 step 2).
2. Table-of-contents suppression: a run of >= 6 candidate headings that occupies < 3 % of the
   document's characters inside its first 15 % is a TOC; its candidates, and every candidate
   before it ends, are discarded.
3. Selection: one candidate per code, codes strictly increasing in form order and positions
   strictly increasing (a longest monotonic chain). Ties prefer TOC-anchored candidates, then
   the candidates followed by the most content before the next different-code candidate
   (H: "resolve duplicates by preferring the candidate followed by the most content before the
   next item"), then the earliest positions.
4. A section runs from its heading block to the block before the next chosen heading; sections
   tile the content blocks (the ``\\n\\n`` separators between sections belong to none).

Integer arithmetic only (no floats); ratios are ``Decimal`` quantized to 4 places.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from cii.contracts.documents import SECTION_TITLE_MAX_CHARS
from cii.contracts.enums import Confidence, SectionExtractionMethod
from cii.ingestion.models import (
    BlockType,
    NormalizedBlock,
    NormalizedDocument,
    SectionDraft,
)

SECTIONER_NAME = "cii.ingestion.sectioner"
SECTIONER_VERSION = "1.1.0"  # 1.1.0: combined and plural 10-K item headings

TOC_MIN_RUN = 6
TOC_REGION_PERCENT = 15
TOC_SPAN_PERCENT = 3
IBR_MAX_CHARS = 1500
STUB_MAX_CHARS = 300
TABLE_HEAVY_PERCENT = 60
TOC_TARGET_LOOKAHEAD = 3

FLAG_INCORPORATED_BY_REFERENCE = "incorporated_by_reference"
FLAG_STUB = "stub"
FLAG_TABLE_HEAVY = "table_heavy"
FLAG_DUPLICATE_HEADING = "duplicate_heading"

SIGNATURES_RE = re.compile(r"^\s*signatures?\s*[\.:]?\s*$", re.IGNORECASE)
_IBR_RE = re.compile(
    r"incorporated\s+(herein\s+)?by\s+reference|exhibit\s+13\b|proxy\s+statement", re.IGNORECASE
)
NOTE_HEADING_RE = re.compile(r"^\s*note\s+[0-9]{1,3}\b", re.IGNORECASE)
_QUANT = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class Candidate:
    """A possible section heading; ``order`` is the code's rank in the form's code order."""

    block_index: int  # index in NormalizedDocument.blocks
    char_start: int
    char_end: int
    code: str
    order: int
    title: str
    method: SectionExtractionMethod
    part_heading: str | None = None


@dataclass(frozen=True, slots=True)
class Boundary:
    """A chosen section start."""

    block_index: int
    code: str
    title: str | None
    heading_path: tuple[str, ...]
    method: SectionExtractionMethod


def ratio(numerator: int, denominator: int) -> Decimal:
    if denominator <= 0:
        return Decimal("0.0000")
    return (Decimal(numerator) / Decimal(denominator)).quantize(_QUANT)


def heading_blocks(doc: NormalizedDocument) -> list[NormalizedBlock]:
    return [block for block in doc.content_blocks if block.block_type is BlockType.heading]


def detect_toc(candidates: Sequence[Candidate], doc_chars: int) -> set[int]:
    """Block indexes of candidate runs that form a table of contents (H §1.3 step 2).

    A run is consecutive candidates in strictly increasing ``order`` (a TOC lists the items in
    form order), so the body heading that restarts the sequence right after the TOC (e.g. the
    real "Item 1" following the TOC's last entry) is never absorbed into the run.
    """
    if doc_chars <= 0:
        return set()
    by_block: dict[int, Candidate] = {}
    for candidate in candidates:
        by_block.setdefault(candidate.block_index, candidate)
    ordered = sorted(by_block.values(), key=lambda c: c.char_start)
    eligible = [c for c in ordered if c.char_end * 100 <= TOC_REGION_PERCENT * doc_chars]
    toc: set[int] = set()
    for first in range(len(eligible)):
        last = first
        while (
            last + 1 < len(eligible)
            and eligible[last + 1].order > eligible[last].order
            and (eligible[last + 1].char_end - eligible[first].char_start) * 100
            < TOC_SPAN_PERCENT * doc_chars
        ):
            last += 1
        if last - first + 1 >= TOC_MIN_RUN:
            toc.update(c.block_index for c in eligible[first : last + 1])
    return toc


def anchor_targets(doc: NormalizedDocument) -> dict[str, int]:
    """Anchor id -> index of the first content block it points at."""
    targets: dict[str, int] = {}
    for block in doc.content_blocks:
        for anchor in block.anchors:
            targets.setdefault(anchor, block.index)
    return targets


def toc_link_targets(doc: NormalizedDocument, item_in_context: re.Pattern[str]) -> dict[int, str]:
    """Block index -> the item token named by a TOC hyperlink that points at it.

    Links are considered only inside the first ``TOC_REGION_PERCENT`` of the document. The
    target is the anchored block or one of the next ``TOC_TARGET_LOOKAHEAD`` content blocks.
    """
    total = len(doc.text)
    targets = anchor_targets(doc)
    content = doc.content_blocks
    position_of = {block.index: position for position, block in enumerate(content)}
    linked: list[tuple[int, str]] = []  # (target block index, item), in TOC order
    for block in content:
        if block.char_start * 100 > TOC_REGION_PERCENT * total:
            break
        for link in block.links:
            match = item_in_context.search(link.text) or item_in_context.search(link.context)
            target = targets.get(link.target)
            if match is None or target is None:
                continue
            linked.append((target, match.group(1).lower()))
    # Sectioner 1.1.0: the block a link points at exactly is assigned first, so the look-ahead of
    # one item's link cannot claim the next item's own heading when the section between them is a
    # one-paragraph stub (1.0.0 labelled "Item 1A" with item 1 and lost the anchor).
    found: dict[int, str] = {}
    for target, item in linked:
        found.setdefault(target, item)
    for target, item in linked:
        start = position_of[target]
        for candidate in content[start + 1 : start + TOC_TARGET_LOOKAHEAD + 1]:
            found.setdefault(candidate.index, item)
    return found


def content_after(candidates: Sequence[Candidate], doc_chars: int) -> list[int]:
    """For each candidate: characters until the next candidate with a different code."""
    result: list[int] = []
    for index, candidate in enumerate(candidates):
        following = doc_chars
        for later in candidates[index + 1 :]:
            if later.code != candidate.code and later.char_start > candidate.char_start:
                following = later.char_start
                break
        result.append(following - candidate.char_start)
    return result


def choose_chain(candidates: Sequence[Candidate], doc_chars: int) -> list[Candidate]:
    """Longest chain with increasing code order and position (H §1.3 step 3); deterministic."""
    ordered = sorted(candidates, key=lambda c: (c.char_start, c.order))
    if not ordered:
        return []
    content = content_after(ordered, doc_chars)
    toc_bonus = [1 if c.method is SectionExtractionMethod.toc_anchor else 0 for c in ordered]
    score: list[tuple[int, int, int]] = []
    previous: list[int | None] = []
    for i, candidate in enumerate(ordered):
        best: tuple[int, int, int] = (1, toc_bonus[i], content[i])
        best_prev: int | None = None
        for j in range(i):
            other = ordered[j]
            if other.order >= candidate.order or other.block_index >= candidate.block_index:
                continue
            count, toc, total = score[j]
            option = (count + 1, toc + toc_bonus[i], total + content[i])
            if option > best:
                best, best_prev = option, j
        score.append(best)
        previous.append(best_prev)
    end = 0
    for i in range(1, len(ordered)):
        if score[i] > score[end]:
            end = i
    chain: list[Candidate] = []
    cursor: int | None = end
    while cursor is not None:
        chain.append(ordered[cursor])
        cursor = previous[cursor]
    return list(reversed(chain))


def section_flags(doc: NormalizedDocument, start: int, end: int) -> tuple[str, ...]:
    """H §1.3 step 5 flags for the section text ``doc.text[start:end]``."""
    length = end - start
    flags: list[str] = []
    text = doc.text[start:end]
    if length < IBR_MAX_CHARS and _IBR_RE.search(text):
        flags.append(FLAG_INCORPORATED_BY_REFERENCE)
    if length < STUB_MAX_CHARS:
        flags.append(FLAG_STUB)
    table_chars = sum(
        min(block.char_end, end) - max(block.char_start, start)
        for block in doc.blocks_overlapping(start, end)
        if block.block_type is BlockType.table
    )
    if length > 0 and table_chars * 100 > TABLE_HEAVY_PERCENT * length:
        flags.append(FLAG_TABLE_HEAVY)
    return tuple(flags)


def clip_title(text: str | None) -> str | None:
    if text is None:
        return None
    text = text.strip()
    return text[:SECTION_TITLE_MAX_CHARS] if text else None


def build_sections(
    doc: NormalizedDocument,
    boundaries: Sequence[Boundary],
    *,
    leading_code: str,
    leading_title: str | None,
    leading_method: SectionExtractionMethod,
    confidence: Confidence,
    extra_flags: Callable[[str], tuple[str, ...]] = lambda _code: (),
) -> tuple[SectionDraft, ...]:
    """Tile the content blocks: a leading section, then one section per boundary."""
    content = doc.content_blocks
    if not content:
        return ()
    position_of = {block.index: position for position, block in enumerate(content)}
    starts = sorted(boundaries, key=lambda b: position_of[b.block_index])
    spans: list[tuple[int, int, Boundary | None]] = []
    first = position_of[starts[0].block_index] if starts else len(content)
    if first > 0:
        spans.append((0, first - 1, None))
    for index, start in enumerate(starts):
        begin = position_of[start.block_index]
        stop = (
            position_of[starts[index + 1].block_index] - 1
            if index + 1 < len(starts)
            else len(content) - 1
        )
        spans.append((begin, stop, start))
    drafts: list[SectionDraft] = []
    for begin, stop, boundary in spans:
        start_block, end_block = content[begin], content[stop]
        char_start, char_end = start_block.char_start, end_block.char_end
        code = boundary.code if boundary else leading_code
        flags = section_flags(doc, char_start, char_end) + extra_flags(code)
        drafts.append(
            SectionDraft(
                section_code=code,
                section_title=clip_title(boundary.title if boundary else leading_title),
                char_start=char_start,
                char_end=char_end,
                anchor_id=start_block.html_anchor,
                page_hint=start_block.page_hint,
                heading_path=boundary.heading_path if boundary else (),
                extraction_method=boundary.method if boundary else leading_method,
                extraction_confidence=confidence,
                flags=tuple(dict.fromkeys(flags)),
                heading_block=boundary.block_index if boundary else None,
            )
        )
    return tuple(drafts)


def whole_document_section(
    doc: NormalizedDocument,
    code: str,
    *,
    method: SectionExtractionMethod,
    confidence: Confidence,
) -> tuple[SectionDraft, ...]:
    return build_sections(
        doc,
        (),
        leading_code=code,
        leading_title=None,
        leading_method=method,
        confidence=confidence,
    )


def section_title(doc: NormalizedDocument, block: NormalizedBlock, title_group: str) -> str:
    """The heading text; when the item heading carries no title, append the next heading."""
    if title_group.strip():
        return block.text
    content = doc.content_blocks
    for position, candidate in enumerate(content):
        if candidate.index == block.index and position + 1 < len(content):
            following = content[position + 1]
            if following.block_type is BlockType.heading and len(following.text) <= 150:
                return f"{block.text} {following.text}"
            break
    return block.text


def signature_block(doc: NormalizedDocument, after_char: int) -> NormalizedBlock | None:
    for block in doc.content_blocks:
        if block.char_start <= after_char:
            continue
        if block.block_type in (BlockType.heading, BlockType.paragraph) and SIGNATURES_RE.match(
            block.text
        ):
            return block
    return None


__all__ = [
    "FLAG_DUPLICATE_HEADING",
    "FLAG_INCORPORATED_BY_REFERENCE",
    "FLAG_STUB",
    "FLAG_TABLE_HEAVY",
    "NOTE_HEADING_RE",
    "SECTIONER_NAME",
    "SECTIONER_VERSION",
    "SIGNATURES_RE",
    "Boundary",
    "Candidate",
    "anchor_targets",
    "build_sections",
    "choose_chain",
    "clip_title",
    "content_after",
    "detect_toc",
    "heading_blocks",
    "ratio",
    "section_flags",
    "section_title",
    "signature_block",
    "toc_link_targets",
    "whole_document_section",
]
