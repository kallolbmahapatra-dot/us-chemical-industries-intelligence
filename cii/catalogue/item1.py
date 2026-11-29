"""Item 1 (Business) excerpts for the eligibility keyword signals (ADR-0007, G §4.7).

The eligibility rules scan ``keyword_signals.scope = [conformed_name, item1_excerpt]``, where the
excerpt is the first 4,000 characters of ``10K.ITEM_1`` "when ingested". The rule engine accepted
an excerpt provider, but none was wired, so signals such as ``KW_SHELL`` ("shell company"),
``KW_PHARMA`` ("biotechnolog", "clinical trial") or ``KW_CONSUMER`` never saw a business
description: every filer in an auto-approved SIC (2860, 2870, ...) was classified ``core`` from its
SIC alone, shell companies included.

This provider returns the stored Item 1 text of the issuer's most recent ingested 10-K (the same
chunk texts retrieval quotes), or ``None`` when no 10-K has been ingested yet. It never downloads.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from cii.contracts.documents import Chunk, ChunkText, DocumentSection
from cii.contracts.enums import FormFamily
from cii.contracts.errors import CIIError
from cii.contracts.filing import Filing, FilingQuery

ITEM1_SECTION = "10K.ITEM_1"
ITEM1_EXCERPT_CHARS = 4000
# The chunker whose chunks are cited first (cii.app_services.public_views.PREFERRED_CHUNKERS).
_CHUNKERS = ("c2_section_recursive_v1", "c3_section_paragraph_table_v1", "c1_fixed_window_v1")


class _Filings(Protocol):
    def list_filings(self, q: FilingQuery) -> list[Filing]: ...


class _Documents(Protocol):
    def sections_for_filing(self, filing_id: UUID) -> list[DocumentSection]: ...

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]: ...


class _Texts(Protocol):
    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]: ...


class Item1ExcerptProvider:
    """``issuer_id -> str | None``; bound to the document stores after they are constructed."""

    def __init__(self, filings: _Filings) -> None:
        self._filings = filings
        self._documents: _Documents | None = None
        self._texts: _Texts | None = None

    def bind(self, documents: _Documents, texts: _Texts) -> None:
        self._documents, self._texts = documents, texts

    def __call__(self, issuer_id: UUID) -> str | None:
        if self._documents is None or self._texts is None:
            return None
        try:
            tenks = self._filings.list_filings(
                FilingQuery(issuer_ids=[issuer_id], form_families=[FormFamily.form_10k], limit=5)
            )
            for filing in tenks:  # newest first; the first one with a parsed Item 1 wins
                excerpt = self._excerpt(filing)
                if excerpt:
                    return excerpt
        except CIIError:
            return None
        return None

    def _excerpt(self, filing: Filing) -> str | None:
        assert self._documents is not None and self._texts is not None
        sections = [
            s for s in self._documents.sections_for_filing(filing.filing_id)
            if s.section_code == ITEM1_SECTION
        ]
        if not sections:
            return None
        section_ids = {s.section_id for s in sections}
        for chunker in _CHUNKERS:
            chunks = sorted(
                (
                    c
                    for c in self._documents.chunks_for_filing(filing.filing_id, chunker)
                    if c.section_id in section_ids
                ),
                key=lambda c: c.ordinal_in_section,
            )
            if not chunks:
                continue
            parts: list[str] = []
            size = 0
            for text in self._texts.read([c.chunk_id for c in chunks]):
                parts.append(text.text.strip())
                size += len(parts[-1]) + 2
                if size >= ITEM1_EXCERPT_CHARS:
                    break
            joined = "\n\n".join(p for p in parts if p)
            return joined[:ITEM1_EXCERPT_CHARS] or None
        return None


__all__ = ["ITEM1_EXCERPT_CHARS", "ITEM1_SECTION", "Item1ExcerptProvider"]
