"""8-K sectioner (H §1.2 codes ``8K.ITEM_{n}_{mm}``, ``8K.SIGNATURES``, ``8K.UNSECTIONED``).

Item headings are heading-like blocks matching ``^\\s*item\\s*([1-9])\\.(0[1-9]|10)\\b``; the
chain is chosen with the shared monotonic selection (items in numeric order). H §1.2 defines no
cover code for 8-K, so text before the first item (the cover page) is ``8K.UNSECTIONED``.

Confidence: ``high`` when every item the filing reports (submissions ``items``) is found, or at
least one item is found and the filing reports none; ``medium`` when some reported items are
found; no item -> one ``8K.UNSECTIONED`` section (method ``unsectioned``, ``low``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from cii.contracts.enums import Confidence, SectionExtractionMethod
from cii.ingestion.models import BlockType, NormalizedDocument, SectioningResult
from cii.ingestion.sectioners.common import (
    FLAG_DUPLICATE_HEADING,
    Boundary,
    Candidate,
    build_sections,
    choose_chain,
    ratio,
    signature_block,
)

ITEM_8K_RE = re.compile(r"^\s*item\s*([1-9])\.(0[1-9]|10)\b", re.IGNORECASE)


def sectionize_current(
    doc: NormalizedDocument, *, expected_items: Sequence[str] = ()
) -> SectioningResult:
    total = len(doc.text)
    candidates: list[Candidate] = []
    for block in doc.content_blocks:
        if block.block_type is not BlockType.heading:
            continue
        match = ITEM_8K_RE.match(block.text)
        if match is None:
            continue
        major, minor = int(match.group(1)), int(match.group(2))
        candidates.append(
            Candidate(
                block_index=block.index,
                char_start=block.char_start,
                char_end=block.char_end,
                code=f"8K.ITEM_{major}_{minor:02d}",
                order=major * 100 + minor,
                title=block.text,
                method=SectionExtractionMethod.item_heading_regex,
            )
        )
    chain = choose_chain(candidates, total)
    blocks_per_code: dict[str, set[int]] = {}
    for candidate in candidates:
        blocks_per_code.setdefault(candidate.code, set()).add(candidate.block_index)
    duplicates = tuple(sorted(code for code, found in blocks_per_code.items() if len(found) > 1))
    chosen = [candidate.code for candidate in chain]
    if not chain:
        sections = build_sections(
            doc,
            (),
            leading_code="8K.UNSECTIONED",
            leading_title=None,
            leading_method=SectionExtractionMethod.unsectioned,
            confidence=Confidence.low,
        )
        return SectioningResult(
            sections=sections,
            extraction_method=SectionExtractionMethod.unsectioned,
            confidence=Confidence.low,
            coverage=ratio(0, total),
            items_found=(),
            order_violation=False,
            toc_blocks=(),
            duplicate_codes=duplicates,
        )
    expected = {_code_of(item) for item in expected_items if _code_of(item)}
    if not expected or expected <= set(chosen):
        confidence = Confidence.high
    elif expected & set(chosen):
        confidence = Confidence.medium
    else:
        confidence = Confidence.low
    order_violation = any(c.code not in chosen for c in candidates)
    if order_violation:
        confidence = Confidence.low
    boundaries = [Boundary(c.block_index, c.code, c.title, (c.title,), c.method) for c in chain]
    signature = signature_block(doc, chain[-1].char_start)
    if signature is not None:
        boundaries.append(
            Boundary(
                signature.index,
                "8K.SIGNATURES",
                signature.text,
                (signature.text,),
                SectionExtractionMethod.item_heading_regex,
            )
        )
    sections = build_sections(
        doc,
        boundaries,
        leading_code="8K.UNSECTIONED",
        leading_title=None,
        leading_method=SectionExtractionMethod.item_heading_regex,
        confidence=confidence,
        extra_flags=lambda code: (FLAG_DUPLICATE_HEADING,) if code in duplicates else (),
    )
    covered = sum(s.char_end - s.char_start for s in sections if "ITEM_" in s.section_code)
    return SectioningResult(
        sections=sections,
        extraction_method=SectionExtractionMethod.item_heading_regex,
        confidence=confidence,
        coverage=ratio(covered, total),
        items_found=tuple(chosen),
        order_violation=order_violation,
        toc_blocks=(),
        duplicate_codes=duplicates,
    )


def _code_of(item: str) -> str | None:
    match = re.fullmatch(r"\s*([1-9])\.(0[1-9]|10)\s*", item)
    if match is None:
        return None
    return f"8K.ITEM_{int(match.group(1))}_{int(match.group(2)):02d}"


__all__ = ["ITEM_8K_RE", "sectionize_current"]
