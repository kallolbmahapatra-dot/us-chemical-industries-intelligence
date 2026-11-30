"""10-K and 10-Q sectioners (H §1.2 codes, H §1.3 algorithm; 10-Q with Part I/II tracking).

Confidence (H §1.3 step 6): 10-K ``high`` when Items 1, 1A, 7 and 8 are chosen (necessarily in
order) and recognized items cover >= 60 % of the characters; ``medium`` with >= 3 items in
order; ``low`` otherwise. For 10-Q, "analogous" is read as: ``high`` when Part I Items 1 and 2
are chosen and coverage >= 50 % (the G §7.3 10-Q coverage threshold), ``medium`` with >= 2
items, ``low`` otherwise (consistent with the G §5.4 smoke test, which accepts >= 2 10-Q items).
The G §7.3 order gate demotes to ``low`` when an item had candidates after the TOC but none fit
the monotonic order. No item at all -> one ``{form}.UNSECTIONED`` section, method
``unsectioned``, confidence ``low``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from cii.contracts.enums import Confidence, SectionExtractionMethod
from cii.ingestion.models import (
    BlockType,
    NormalizedBlock,
    NormalizedDocument,
    SectionDraft,
    SectioningResult,
)
from cii.ingestion.sectioners.common import (
    FLAG_DUPLICATE_HEADING,
    Boundary,
    Candidate,
    build_sections,
    choose_chain,
    detect_toc,
    ratio,
    section_title,
    signature_block,
    toc_link_targets,
    whole_document_section,
)

_ITEMS = r"1a|1b|1c|1|2|3|4|5|6|7a|7|8|9a|9b|9c|9|10|11|12|13|14|15|16"
# Sectioner 1.1.0: also "Items 1 and 2. Business and Properties" (one heading for two items; the
# section takes the first item's code, LyondellBasell's 10-K) and the plural "Items 1. Business"
# (Gevo's 10-K). Version 1.0.0 matched neither, so their Item 1 text fell into the cover section.
ITEM_RE = re.compile(
    rf"^\s*items?\s*({_ITEMS})\b"
    rf"(?:\s*\.?\s*(?:and|&)\s*(?:{_ITEMS})\b)?"
    r"\s*[\.\:\-–—]?\s*(.{0,150})$",
    re.IGNORECASE,
)
ITEM_IN_CONTEXT_RE = re.compile(rf"\bitems?\s*({_ITEMS})\b", re.IGNORECASE)
PART_RE = re.compile(r"^\s*part\s+(i|ii)\b", re.IGNORECASE)

TEN_K_ITEMS = (
    "1", "1a", "1b", "1c", "2", "3", "4", "5", "6", "7", "7a", "8", "9", "9a", "9b", "9c",
    "10", "11", "12", "13", "14", "15", "16",
)  # fmt: skip
TEN_Q_PART_ITEMS = {"i": ("1", "2", "3", "4"), "ii": ("1", "1a", "2", "3", "4", "5", "6")}
TEN_K_HIGH = ("10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7", "10K.ITEM_8")
TEN_Q_HIGH = ("10Q.P1_ITEM_1", "10Q.P1_ITEM_2")


@dataclass(frozen=True, slots=True)
class _FormRules:
    prefix: str
    high_codes: tuple[str, ...]
    high_coverage_percent: int
    medium_items: int


_TEN_K = _FormRules("10K", TEN_K_HIGH, 60, 3)
_TEN_Q = _FormRules("10Q", TEN_Q_HIGH, 50, 2)


def _ten_k_code(item: str) -> tuple[str, int] | None:
    if item not in TEN_K_ITEMS:
        return None
    return f"10K.ITEM_{item.upper()}", TEN_K_ITEMS.index(item)


def _ten_q_codes(item: str, part: str | None) -> list[tuple[str, int]]:
    codes: list[tuple[str, int]] = []
    order = 0
    for part_name, items in TEN_Q_PART_ITEMS.items():
        for candidate in items:
            if candidate == item and part in (None, part_name):
                label = "P1" if part_name == "i" else "P2"
                codes.append((f"10Q.{label}_ITEM_{item.upper()}", order))
            order += 1
    return codes


def sectionize_periodic(doc: NormalizedDocument, *, quarterly: bool) -> SectioningResult:
    rules = _TEN_Q if quarterly else _TEN_K
    total = len(doc.text)
    toc_targets = toc_link_targets(doc, ITEM_IN_CONTEXT_RE)
    matches: list[tuple[int, str, str, SectionExtractionMethod]] = []  # block, item, title, method
    parts: list[tuple[int, int, str, str]] = []  # start, end, part, text
    for block in doc.content_blocks:
        if block.block_type not in (BlockType.heading, BlockType.paragraph):
            continue
        if quarterly and block.block_type is BlockType.heading:
            part_match = PART_RE.match(block.text)
            if part_match:
                parts.append(
                    (block.char_start, block.char_end, part_match.group(1).lower(), block.text)
                )
                continue
        match = ITEM_RE.match(block.text)
        if match is None:
            continue
        item = match.group(1).lower()
        anchored = toc_targets.get(block.index) == item
        if block.block_type is BlockType.paragraph and not anchored:
            continue
        method = (
            SectionExtractionMethod.toc_anchor
            if anchored
            else SectionExtractionMethod.item_heading_regex
        )
        matches.append((block.index, item, section_title(doc, block, match.group(2)), method))
    blocks = {block.index: block for block in doc.content_blocks}
    # TOC suppression over item candidates and (10-Q) part headings.
    toc = detect_toc(_toc_probe(blocks, matches, parts, quarterly), total)
    toc_end = max(
        [blocks[index].char_end for index in toc if index >= 0]
        + [parts[-1 - index][1] for index in toc if index < 0],
        default=-1,
    )
    live_parts = [part for part in parts if part[0] > toc_end]
    candidates: list[Candidate] = []
    for index, item, title, method in matches:
        block = blocks[index]
        if block.char_start <= toc_end:
            continue
        part_name: str | None = None
        part_text: str | None = None
        for start, _end, name, text in live_parts:
            if start < block.char_start:
                part_name, part_text = name, text
        if quarterly:
            codes = _ten_q_codes(item, part_name)
        else:
            single = _ten_k_code(item)
            codes = [single] if single else []
        for code, order in codes:
            candidates.append(
                Candidate(
                    index, block.char_start, block.char_end, code, order, title, method, part_text
                )
            )
    chain = choose_chain(candidates, total)
    chosen_blocks = {candidate.block_index for candidate in chain}
    chosen_codes = [candidate.code for candidate in chain]
    order_violation = any(
        candidate.block_index not in chosen_blocks and candidate.code not in chosen_codes
        for candidate in candidates
    )
    blocks_per_code: dict[str, set[int]] = {}
    for candidate in candidates:
        blocks_per_code.setdefault(candidate.code, set()).add(candidate.block_index)
    duplicates = tuple(sorted(code for code, found in blocks_per_code.items() if len(found) > 1))
    toc_blocks = tuple(sorted(index for index in toc if index >= 0))
    if not chain:
        sections = whole_document_section(
            doc,
            f"{rules.prefix}.UNSECTIONED",
            method=SectionExtractionMethod.unsectioned,
            confidence=Confidence.low,
        )
        return SectioningResult(
            sections=sections,
            extraction_method=SectionExtractionMethod.unsectioned,
            confidence=Confidence.low,
            coverage=ratio(0, total),
            items_found=(),
            order_violation=False,
            toc_blocks=toc_blocks,
            duplicate_codes=duplicates,
        )
    doc_method = (
        SectionExtractionMethod.toc_anchor
        if all(c.method is SectionExtractionMethod.toc_anchor for c in chain)
        else SectionExtractionMethod.item_heading_regex
    )
    boundaries = [
        Boundary(
            block_index=candidate.block_index,
            code=candidate.code,
            title=candidate.title,
            heading_path=tuple(p for p in (candidate.part_heading, candidate.title) if p),
            method=candidate.method,
        )
        for candidate in chain
    ]
    signature = signature_block(doc, chain[-1].char_start)
    if signature is not None:
        boundaries.append(
            Boundary(
                signature.index,
                f"{rules.prefix}.SIGNATURES",
                signature.text,
                (signature.text,),
                doc_method,
            )
        )
    # Coverage is measured on the tiling before confidence is known.
    provisional = build_sections(
        doc,
        boundaries,
        leading_code=f"{rules.prefix}.COVER",
        leading_title=None,
        leading_method=doc_method,
        confidence=Confidence.low,
    )
    covered = sum(s.char_end - s.char_start for s in provisional if "ITEM_" in s.section_code)
    coverage = ratio(covered, total)
    confidence = _confidence(rules, chosen_codes, covered, total, order_violation)
    sections = build_sections(
        doc,
        boundaries,
        leading_code=f"{rules.prefix}.COVER",
        leading_title=None,
        leading_method=doc_method,
        confidence=confidence,
        extra_flags=lambda code: (FLAG_DUPLICATE_HEADING,) if code in duplicates else (),
    )
    return SectioningResult(
        sections=sections,
        extraction_method=doc_method,
        confidence=confidence,
        coverage=coverage,
        items_found=tuple(chosen_codes),
        order_violation=order_violation,
        toc_blocks=toc_blocks,
        duplicate_codes=duplicates,
    )


def _toc_probe(
    blocks: dict[int, NormalizedBlock],
    matches: list[tuple[int, str, str, SectionExtractionMethod]],
    parts: list[tuple[int, int, str, str]],
    quarterly: bool,
) -> list[Candidate]:
    """TOC-detection candidates ordered by form position; part headings get negative indexes.

    10-K: the item's rank. 10-Q: ``part x 100 + rank``, with the part taken from the latest part
    heading before the candidate (part headings themselves rank 0 within their part).
    """
    events: list[tuple[int, int, int, str, str | None]] = []  # start, end, index, kind, value
    for index, item, _title, found_by in matches:
        if found_by is SectionExtractionMethod.toc_anchor:
            # Sectioner 1.1.0: a block that the document's own TOC hyperlinks point at is a body
            # heading, never a TOC entry. A short 10-K whose Items 1A-5 are stubs (Blue Biofuels,
            # FY2025) otherwise looks like a ">= 6 headings in < 3 %" TOC run, and Items 1-5 are
            # discarded with it.
            continue
        events.append((blocks[index].char_start, blocks[index].char_end, index, "item", item))
    for number, (start, end, name, _text) in enumerate(parts):
        events.append((start, end, -1 - number, "part", name))
    probe: list[Candidate] = []
    part = 0
    method = SectionExtractionMethod.item_heading_regex
    for start, end, index, kind, value in sorted(events):
        if kind == "part":
            part = 1 if value == "i" else 2
            probe.append(Candidate(index, start, end, "part", part * 100, "", method))
            continue
        assert value is not None
        if quarterly:
            items = TEN_Q_PART_ITEMS["ii" if part == 2 else "i"]
            rank = items.index(value) + 1 if value in items else 99
            order = part * 100 + rank
        else:
            order = TEN_K_ITEMS.index(value) if value in TEN_K_ITEMS else 99
        probe.append(Candidate(index, start, end, "item", order, "", method))
    return probe


def _confidence(
    rules: _FormRules, chosen: list[str], covered: int, total: int, order_violation: bool
) -> Confidence:
    if order_violation:
        return Confidence.low
    if all(code in chosen for code in rules.high_codes) and (
        covered * 100 >= rules.high_coverage_percent * total
    ):
        return Confidence.high
    if len(chosen) >= rules.medium_items:
        return Confidence.medium
    return Confidence.low


def item_sections(result: SectioningResult) -> list[SectionDraft]:
    return [section for section in result.sections if "ITEM_" in section.section_code]


__all__ = [
    "ITEM_IN_CONTEXT_RE",
    "ITEM_RE",
    "PART_RE",
    "TEN_K_ITEMS",
    "item_sections",
    "sectionize_periodic",
]
