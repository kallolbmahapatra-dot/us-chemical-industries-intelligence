"""EX-99 and EX-13 sectioners (H §1.2 codes ``EX99.BODY``, ``EX13.*``; H §1.3 last paragraph).

* EX-99: heading-based sub-structure only, so the whole exhibit is one ``EX99.BODY`` section
  (method ``heading_fallback``, confidence ``medium``); its headings reach chunks through
  ``heading_path``.
* EX-13: heading-like blocks matched against "management's discussion" (``EX13.MDA``),
  "consolidated statements" (``EX13.FINANCIAL_STATEMENTS``) and "notes to (the) consolidated
  financial statements" (``EX13.NOTES``), chosen in that order with the shared monotonic
  selection; text before the first match is ``EX13.BODY``. Confidence ``high`` with all three,
  ``medium`` with two, ``low`` otherwise.
"""

from __future__ import annotations

import re

from cii.contracts.enums import Confidence, SectionExtractionMethod
from cii.ingestion.models import BlockType, NormalizedDocument, SectioningResult
from cii.ingestion.sectioners.common import (
    Boundary,
    Candidate,
    build_sections,
    choose_chain,
    ratio,
    whole_document_section,
)

_EX13_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EX13.MDA", re.compile(r"management['’]?s\s+discussion", re.IGNORECASE)),
    ("EX13.FINANCIAL_STATEMENTS", re.compile(r"consolidated\s+statements?\b", re.IGNORECASE)),
    (
        "EX13.NOTES",
        re.compile(r"notes\s+to\s+(the\s+)?consolidated\s+financial\s+statements", re.IGNORECASE),
    ),
)


def sectionize_ex99(doc: NormalizedDocument) -> SectioningResult:
    sections = whole_document_section(
        doc,
        "EX99.BODY",
        method=SectionExtractionMethod.heading_fallback,
        confidence=Confidence.medium,
    )
    return SectioningResult(
        sections=sections,
        extraction_method=SectionExtractionMethod.heading_fallback,
        confidence=Confidence.medium,
        coverage=ratio(sum(s.char_end - s.char_start for s in sections), len(doc.text)),
        items_found=(),
        order_violation=False,
        toc_blocks=(),
        duplicate_codes=(),
    )


def sectionize_ex13(doc: NormalizedDocument) -> SectioningResult:
    total = len(doc.text)
    candidates: list[Candidate] = []
    for block in doc.content_blocks:
        if block.block_type is not BlockType.heading:
            continue
        for order, (code, pattern) in enumerate(_EX13_PATTERNS):
            if pattern.search(block.text):
                candidates.append(
                    Candidate(
                        block.index,
                        block.char_start,
                        block.char_end,
                        code,
                        order,
                        block.text,
                        SectionExtractionMethod.heading_fallback,
                    )
                )
                break
    chain = choose_chain(candidates, total)
    confidence = {3: Confidence.high, 2: Confidence.medium}.get(len(chain), Confidence.low)
    boundaries = [Boundary(c.block_index, c.code, c.title, (c.title,), c.method) for c in chain]
    sections = build_sections(
        doc,
        boundaries,
        leading_code="EX13.BODY",
        leading_title=None,
        leading_method=SectionExtractionMethod.heading_fallback,
        confidence=confidence,
    )
    covered = sum(s.char_end - s.char_start for s in sections if s.section_code != "EX13.BODY")
    return SectioningResult(
        sections=sections,
        extraction_method=SectionExtractionMethod.heading_fallback,
        confidence=confidence,
        coverage=ratio(covered, total),
        items_found=tuple(c.code for c in chain),
        order_violation=False,
        toc_blocks=(),
        duplicate_codes=(),
    )


__all__ = ["sectionize_ex13", "sectionize_ex99"]
