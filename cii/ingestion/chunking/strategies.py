"""The three chunking strategies of H §2.1 (parameters from ``config/chunking.v1.0.yaml``).

* ``fixed_window`` (C1): windows of ``target_tokens x 4`` characters ending at whitespace,
  ``overlap_tokens x 4`` characters of overlap, sections ignored; each chunk is tagged with the
  section containing its start and ``crosses_section`` when it runs past that section's end.
  Embedded text = chunk text.
* ``section_recursive`` (C2): per section, LangChain-style recursive split (paragraph, line,
  sentence, word) with character limits derived from the token estimate. Tables that fit are
  kept whole; an oversized table is split only at row boundaries, and continuation chunks repeat
  the table header rows in the embedded text.
* ``section_paragraph_table_aware`` (C3): per section, whole paragraphs packed up to the target;
  every data table is its own chunk (row groups of at most ``table_rows_per_chunk`` data rows,
  header rows repeated in the embedded text of continuation groups). A paragraph longer than the
  target is split at sentence, then word boundaries (no overlap).

For C2/C3 the text budget is ``target x 4`` characters minus the contextual header, so the
estimated tokens of the embedded text stay within the target; when the embedding capability is
known the target is clamped to the H §2.1 hard cap (``cap_factor x max_input_tokens``).
``text`` is always a verbatim slice; the contextual header (and any repeated table header) lives
only in ``embed_text`` and is never quoted.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence

from cii.contracts.documents import SECTION_TITLE_MAX_CHARS, DocumentSection
from cii.contracts.enums import ChunkContentType, ChunkStrategy
from cii.ingestion.chunking.splitting import (
    CHARS_PER_TOKEN,
    Span,
    merge,
    recursive_split,
    row_spans,
    trim,
)
from cii.ingestion.html_normalizer import normalize_text
from cii.ingestion.models import (
    BlockType,
    ChunkContext,
    ChunkDraft,
    ChunkerConfig,
    NormalizedBlock,
    NormalizedDocument,
)
from cii.ingestion.sectioners.common import NOTE_HEADING_RE

MIN_TEXT_BUDGET_CHARS = 200
C2_SUBSEPARATORS = ("\n", ". ", " ")  # after the paragraph level, which is the block level
C3_PARAGRAPH_SEPARATORS = (". ", " ")
DEFAULT_TABLE_ROWS_PER_CHUNK = 40


def effective_target_tokens(chunker: ChunkerConfig, max_input_tokens: int | None) -> int:
    target = chunker.int_param("target_tokens")
    if max_input_tokens is None:
        return target
    cap = math.floor(chunker.embedding_input_cap_factor * max_input_tokens)
    return max(1, min(target, cap))


def hard_cap_tokens(chunker: ChunkerConfig, max_input_tokens: int | None) -> int | None:
    if max_input_tokens is None:
        return None
    return math.floor(chunker.embedding_input_cap_factor * max_input_tokens)


def issuer_names(conformed_names: Sequence[str]) -> str:
    """H §2.1: header filers in header order, " / "-joined; more than two -> first two + "+n"."""
    names = [normalize_text(name) for name in conformed_names if normalize_text(name)]
    if len(names) > 2:
        return f"{names[0]} / {names[1]} +{len(names) - 2}"
    return " / ".join(names)


def contextual_header(
    chunker: ChunkerConfig, context: ChunkContext, section: DocumentSection
) -> str:
    """The H §2.1 contextual header; values are flattened to one line. Never quoted."""
    title = section.section_title or section.section_code
    values = {
        "issuer_names": normalize_text(context.issuer_names) or "unknown issuer",
        "form": normalize_text(context.form),
        "report_date": context.report_date.isoformat() if context.report_date else "n/a",
        "filing_date": context.filing_date.isoformat(),
        "section_title": normalize_text(title),
    }
    return normalize_text(chunker.contextual_header_template.format(**values))


def content_type_of(doc: NormalizedDocument, start: int, end: int) -> ChunkContentType:
    table = other = 0
    for block in doc.blocks_overlapping(start, end):
        overlap = min(block.char_end, end) - max(block.char_start, start)
        if block.block_type is BlockType.table:
            table += overlap
        else:
            other += overlap
    if table and other:
        return ChunkContentType.mixed
    return ChunkContentType.table if table else ChunkContentType.narrative


def table_index_at(doc: NormalizedDocument, offset: int) -> int | None:
    position = doc.content_index_at(offset)
    if position is None:
        return None
    block = doc.content_blocks[position]
    if block.block_type is BlockType.table and block.char_start <= offset < block.char_end:
        return doc.table_ordinal(block)
    return None


def heading_path_at(doc: NormalizedDocument, section: DocumentSection, offset: int) -> list[str]:
    """Section path plus sub-structure: the last "Note N" heading and the last other heading."""
    path = [element[:SECTION_TITLE_MAX_CHARS] for element in section.heading_path]
    has_heading = bool(section.heading_path)
    title = section.section_title or ""
    note: NormalizedBlock | None = None
    latest: NormalizedBlock | None = None
    for block in doc.blocks_overlapping(section.char_start, min(offset + 1, section.char_end)):
        if block.block_type is not BlockType.heading or block.char_start > offset:
            continue
        if has_heading and block.char_start == section.char_start:
            continue
        if block.text in title:
            continue
        if NOTE_HEADING_RE.match(block.text):
            note, latest = block, None
        else:
            latest = block
    if note is not None:
        path.append(note.text[:SECTION_TITLE_MAX_CHARS])
    if latest is not None:
        path.append(latest.text[:SECTION_TITLE_MAX_CHARS])
    return path


def _section_blocks(doc: NormalizedDocument, section: DocumentSection) -> list[NormalizedBlock]:
    return [
        block
        for block in doc.blocks_overlapping(section.char_start, section.char_end)
        if block.char_start >= section.char_start and block.char_end <= section.char_end
    ]


def _table_header(
    doc: NormalizedDocument, block: NormalizedBlock
) -> tuple[list[Span], Span | None]:
    rows = row_spans(doc.text, block.char_start, block.char_end)
    count = block.table.header_rows if block.table else 0
    count = min(count, max(len(rows) - 1, 0))
    if count <= 0:
        return rows, None
    return rows, (rows[0][0], rows[count - 1][1])


def _budget(prefix: str, target_tokens: int) -> int:
    return max(target_tokens * CHARS_PER_TOKEN - len(prefix), MIN_TEXT_BUDGET_CHARS)


# --- C1 -------------------------------------------------------------------------------------


def fixed_window(
    doc: NormalizedDocument,
    sections: Sequence[DocumentSection],
    target_tokens: int,
    overlap_tokens: int,
) -> list[ChunkDraft]:
    text = doc.text
    total = len(text)
    size = target_tokens * CHARS_PER_TOKEN
    overlap = min(overlap_tokens * CHARS_PER_TOKEN, size // 2)
    starts = [section.char_start for section in sections]
    drafts: list[ChunkDraft] = []
    start, _ = trim(text, 0, total)
    while start < total:
        end = min(start + size, total)
        if end < total:
            cut = end
            while cut > start and not text[cut].isspace():
                cut -= 1
            end = cut if cut > start else end
        span = trim(text, start, end)
        if span[1] > span[0]:
            index = max(0, bisect_right(starts, span[0]) - 1)
            if span[0] >= sections[index].char_end and index + 1 < len(sections):
                index += 1
            section = sections[index]
            drafts.append(
                ChunkDraft(
                    section_index=index,
                    char_start=span[0],
                    char_end=span[1],
                    content_type=content_type_of(doc, span[0], span[1]),
                    embed_prefix="",
                    table_index=table_index_at(doc, span[0]),
                    crosses_section=span[1] > section.char_end,
                )
            )
        if end >= total:
            break
        following = max(end - overlap, start + 1)
        while following < end and not text[following - 1].isspace():
            following += 1
        while following < total and text[following].isspace():
            following += 1
        start = following if following > start else end
    return drafts


# --- C2 -------------------------------------------------------------------------------------


def section_recursive(
    doc: NormalizedDocument,
    sections: Sequence[DocumentSection],
    chunker: ChunkerConfig,
    context: ChunkContext,
    target_tokens: int,
) -> list[ChunkDraft]:
    overlap_tokens = chunker.int_param("overlap_tokens")
    drafts: list[ChunkDraft] = []
    for index, section in enumerate(sections):
        prefix = _prefix(chunker, context, section)
        size = _budget(prefix, target_tokens)
        overlap = min(overlap_tokens * CHARS_PER_TOKEN, size // 2)
        spans: list[tuple[Span, str]] = []
        good: list[Span] = []
        for block in _section_blocks(doc, section):
            length = block.char_end - block.char_start
            if length <= size:
                good.append((block.char_start, block.char_end))
                continue
            if good:
                spans.extend((span, prefix) for span in merge(good, size, overlap))
                good = []
            if block.block_type is BlockType.table:
                spans.extend(_table_groups(doc, block, prefix, size, overlap, max_rows=None))
            else:
                spans.extend(
                    (span, prefix)
                    for span in recursive_split(
                        doc.text, block.char_start, block.char_end, C2_SUBSEPARATORS, size, overlap
                    )
                )
        if good:
            spans.extend((span, prefix) for span in merge(good, size, overlap))
        drafts.extend(_drafts(doc, index, spans))
    return drafts


# --- C3 -------------------------------------------------------------------------------------


def section_paragraph_table(
    doc: NormalizedDocument,
    sections: Sequence[DocumentSection],
    chunker: ChunkerConfig,
    context: ChunkContext,
    target_tokens: int,
) -> list[ChunkDraft]:
    rows_per_chunk = (
        chunker.int_param("table_rows_per_chunk")
        if "table_rows_per_chunk" in chunker.params
        else DEFAULT_TABLE_ROWS_PER_CHUNK
    )
    drafts: list[ChunkDraft] = []
    for index, section in enumerate(sections):
        prefix = _prefix(chunker, context, section)
        size = _budget(prefix, target_tokens)
        spans: list[tuple[Span, str]] = []
        pack: list[NormalizedBlock] = []
        for block in _section_blocks(doc, section):
            if block.block_type is BlockType.table and block.table is not None:
                _flush_pack(pack, spans, prefix)
                spans.extend(
                    _table_groups(doc, block, prefix, size, 0, max_rows=max(rows_per_chunk, 1))
                )
                continue
            if block.char_end - block.char_start > size:
                _flush_pack(pack, spans, prefix)
                spans.extend(
                    (span, prefix)
                    for span in recursive_split(
                        doc.text, block.char_start, block.char_end, C3_PARAGRAPH_SEPARATORS, size, 0
                    )
                )
                continue
            if pack and block.char_end - pack[0].char_start > size:
                carry: NormalizedBlock | None = None
                if (
                    len(pack) > 1
                    and pack[-1].block_type is BlockType.heading
                    and block.char_end - pack[-1].char_start <= size
                ):
                    carry = pack.pop()
                _flush_pack(pack, spans, prefix)
                if carry is not None:
                    pack.append(carry)
            pack.append(block)
        _flush_pack(pack, spans, prefix)
        drafts.extend(_drafts(doc, index, spans))
    return drafts


def _flush_pack(pack: list[NormalizedBlock], spans: list[tuple[Span, str]], prefix: str) -> None:
    if pack:
        spans.append(((pack[0].char_start, pack[-1].char_end), prefix))
        pack.clear()


# --- shared -----------------------------------------------------------------------------------


def _prefix(chunker: ChunkerConfig, context: ChunkContext, section: DocumentSection) -> str:
    if not chunker.contextual_header:
        return ""
    return contextual_header(chunker, context, section) + "\n\n"


def _table_groups(
    doc: NormalizedDocument,
    block: NormalizedBlock,
    prefix: str,
    size: int,
    overlap: int,
    *,
    max_rows: int | None,
) -> list[tuple[Span, str]]:
    """Row groups of one table; never mid-row. Continuations repeat the header rows (embed only)."""
    rows, header = _table_header(doc, block)
    header_text = doc.text[header[0] : header[1]] if header else ""
    data_rows = [row for row in rows if header is None or row[0] > header[1]]
    if block.char_end - block.char_start <= size and (
        max_rows is None or len(data_rows) <= max_rows
    ):
        return [((block.char_start, block.char_end), prefix)]
    continuation_prefix = prefix + (header_text + "\n" if header_text else "")
    continuation_size = max(size - (len(header_text) + 1 if header_text else 0), 1)
    groups: list[tuple[Span, str]] = []
    if max_rows is None:
        units = ([header] if header else []) + data_rows
        for span in merge(units, continuation_size, overlap):
            starts_with_header = header is not None and span[0] == header[0]
            groups.append(
                (span, prefix if starts_with_header or header is None else continuation_prefix)
            )
        return groups
    current: list[Span] = []
    first = True
    for row in data_rows:
        if current:
            start = header[0] if first and header else current[0][0]
            budget = size if first else continuation_size
            if len(current) >= max_rows or row[1] - start > budget:
                groups.append(((start, current[-1][1]), prefix if first else continuation_prefix))
                first = False
                current = []
        current.append(row)
    if current:
        start = header[0] if first and header else current[0][0]
        groups.append(((start, current[-1][1]), prefix if first else continuation_prefix))
    return groups


def _drafts(
    doc: NormalizedDocument, section_index: int, spans: Sequence[tuple[Span, str]]
) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []
    seen: set[Span] = set()
    for (start, end), prefix in spans:
        if end <= start or (start, end) in seen:
            continue
        seen.add((start, end))
        drafts.append(
            ChunkDraft(
                section_index=section_index,
                char_start=start,
                char_end=end,
                content_type=content_type_of(doc, start, end),
                embed_prefix=prefix,
                table_index=table_index_at(doc, start),
            )
        )
    return drafts


def draft_chunks(
    doc: NormalizedDocument,
    sections: Sequence[DocumentSection],
    chunker: ChunkerConfig,
    context: ChunkContext,
    *,
    max_input_tokens: int | None = None,
) -> list[ChunkDraft]:
    """Chunk drafts of one normalized document for one chunker (deterministic)."""
    ordered = sorted(sections, key=lambda section: section.char_start)
    if not ordered or not doc.text:
        return []
    target = effective_target_tokens(chunker, max_input_tokens)
    if chunker.strategy is ChunkStrategy.fixed_window:
        return fixed_window(doc, ordered, target, chunker.int_param("overlap_tokens"))
    if chunker.strategy is ChunkStrategy.section_recursive:
        return section_recursive(doc, ordered, chunker, context, target)
    return section_paragraph_table(doc, ordered, chunker, context, target)


__all__ = [
    "content_type_of",
    "contextual_header",
    "draft_chunks",
    "effective_target_tokens",
    "hard_cap_tokens",
    "heading_path_at",
    "issuer_names",
    "table_index_at",
]
