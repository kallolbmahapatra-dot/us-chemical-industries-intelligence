"""Value types of ``cii.ingestion`` that do not cross a module boundary (F §2.3, H §1-§2).

What lives here:

* the normalized document (H §1.1): blocks with character offsets into one concatenated text,
  serialized as the ``normalized_document`` JSONL artifact (``to_jsonl`` / ``from_jsonl``);
* section and chunk drafts produced by the sectioners and chunkers before identifiers exist;
* the chunker configuration loaded from ``config/chunking.v1.0.yaml``;
* stored dense-unit plan records (the ``dense_unit_plan`` / ``dense_unit`` rows, which hold no
  text: input texts are re-serialized from the chunk-set artifact and checked by SHA-256);
* the pipeline configuration and three narrow collaborator Protocols the pipeline accepts
  optionally (quarantine, stored archive resolutions, the dissemination window). These three are
  CONTRACT CANDIDATES: ``cii.registry.api`` does not offer them yet (see the module report).

Nothing here is imported by another module; cross-module shapes live in ``cii.contracts``.
"""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.enums import (
    ChunkContentType,
    ChunkStrategy,
    Confidence,
    DenseUnitReason,
    ErrorCode,
    PipelineStage,
    SectionExtractionMethod,
)
from cii.contracts.filing import ArchiveCikResolution
from cii.contracts.ids import canonical_json, sha256_hex
from cii.ingestion.errors import parse_error

NORMALIZED_SCHEMA = "normalized_document.v1"
PARAGRAPH_SEPARATOR = "\n\n"
TABLE_ROW_SEPARATOR = "\n"
MAX_NORMALIZED_ARTIFACT_BYTES = 256 * 1024 * 1024  # bound when reading a stored artifact back


class BlockType(StrEnum):
    """H §1.1 block kinds."""

    heading = "heading"
    paragraph = "paragraph"
    list_item = "list_item"
    table = "table"
    page_break = "page_break"


class DocumentRole(StrEnum):
    """Which sectioner applies to a document of a filing (H §1.2)."""

    primary = "primary"
    exhibit_99 = "exhibit_99"
    exhibit_13 = "exhibit_13"


@dataclass(frozen=True, slots=True)
class TableData:
    """A data table: rendered cell matrix (empty cells dropped, currency/percent cells merged)."""

    cells: tuple[tuple[str, ...], ...]
    header_rows: int


@dataclass(frozen=True, slots=True)
class BlockLink:
    """An in-document hyperlink (``href="#target"``); TOC links give ``toc_anchor`` targets."""

    target: str
    text: str
    context: str  # the text of the block or table row that holds the link


@dataclass(frozen=True, slots=True)
class DecodeDecision:
    """How the source bytes were decoded (H §1.1 "record the decision")."""

    charset: str
    source: Literal["bom", "http_header", "meta", "fallback"]
    declared: str | None


@dataclass(frozen=True, slots=True)
class NormalizedBlock:
    index: int
    block_type: BlockType
    text: str
    char_start: int
    char_end: int
    html_anchor: str | None  # nearest preceding id/name anchor (H §1.1)
    anchors: tuple[str, ...]  # anchors that point at this block
    level: int | None  # h1-h6 level when known
    page_hint: str | None  # always labelled approximate
    table: TableData | None
    links: tuple[BlockLink, ...]
    bold: bool  # every character of the block is bold

    @property
    def is_content(self) -> bool:
        return self.block_type is not BlockType.page_break

    def to_record(self) -> dict[str, Any]:
        return {
            "record": "block",
            "index": self.index,
            "type": self.block_type.value,
            "text": self.text,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "html_anchor": self.html_anchor,
            "anchors": list(self.anchors),
            "level": self.level,
            "page_hint": self.page_hint,
            "table": None
            if self.table is None
            else {
                "cells": [list(row) for row in self.table.cells],
                "header_rows": self.table.header_rows,
            },
            "links": [
                {"target": link.target, "text": link.text, "context": link.context}
                for link in self.links
            ],
            "bold": self.bold,
        }


@dataclass(frozen=True)
class NormalizedDocument:
    """H §1.1 output. ``text`` is the concatenation of the content blocks joined by ``\\n\\n``.

    Every block's ``char_start``/``char_end`` addresses ``text``; sections, chunks and citations
    use these offsets. Page-break blocks are zero-length markers.
    """

    producer_name: str
    producer_version: str
    source_sha256: str
    decode: DecodeDecision
    blocks: tuple[NormalizedBlock, ...]
    text: str
    _starts: tuple[int, ...] = field(init=False, repr=False, compare=False)
    _content: tuple[NormalizedBlock, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        content = tuple(block for block in self.blocks if block.is_content)
        object.__setattr__(self, "_content", content)
        object.__setattr__(self, "_starts", tuple(block.char_start for block in content))

    @property
    def producer(self) -> str:
        return f"{self.producer_name}@{self.producer_version}"

    @property
    def text_sha256(self) -> str:
        return sha256_hex(self.text)

    @property
    def content_blocks(self) -> tuple[NormalizedBlock, ...]:
        return self._content

    def content_index_at(self, offset: int) -> int | None:
        """Position in ``content_blocks`` of the block containing ``offset`` (or the next one)."""
        if not self._content:
            return None
        position = bisect_right(self._starts, offset) - 1
        if position < 0:
            return 0
        if offset >= self._content[position].char_end and position + 1 < len(self._content):
            return position + 1
        return position

    def blocks_overlapping(self, start: int, end: int) -> list[NormalizedBlock]:
        if not self._content or end <= start:
            return []
        first = max(0, bisect_right(self._starts, start) - 1)
        found: list[NormalizedBlock] = []
        for block in self._content[first:]:
            if block.char_start >= end:
                break
            if block.char_end > start:
                found.append(block)
        return found

    def table_ordinal(self, block: NormalizedBlock) -> int:
        """Document-level 0-based ordinal of a table block (``Locator.table_index``)."""
        ordinal = 0
        for candidate in self._content:
            if candidate.index == block.index:
                return ordinal
            if candidate.block_type is BlockType.table:
                ordinal += 1
        raise ValueError("block is not part of this document")

    def header_record(self) -> dict[str, Any]:
        return {
            "record": "header",
            "schema": NORMALIZED_SCHEMA,
            "producer": self.producer,
            "producer_name": self.producer_name,
            "producer_version": self.producer_version,
            "source_sha256": self.source_sha256,
            "decode": {
                "charset": self.decode.charset,
                "source": self.decode.source,
                "declared": self.decode.declared,
            },
            "text_sha256": self.text_sha256,
            "char_count": len(self.text),
            "block_count": len(self.blocks),
        }

    def to_jsonl(self) -> bytes:
        """The ``normalized_document`` artifact: one header line, then one line per block."""
        lines = [canonical_json(self.header_record())]
        lines.extend(canonical_json(block.to_record()) for block in self.blocks)
        return ("\n".join(lines) + "\n").encode("utf-8")

    @classmethod
    def from_jsonl(cls, data: bytes) -> NormalizedDocument:
        """Parse and verify a stored artifact: offsets and ``text_sha256`` must reproduce."""
        if len(data) > MAX_NORMALIZED_ARTIFACT_BYTES:
            raise _invalid_artifact("too_large")
        records: list[Any] = []
        failed = False
        try:
            records = [json.loads(line) for line in data.decode("utf-8").splitlines() if line]
        except (UnicodeDecodeError, ValueError):
            failed = True
        if failed or not records or not isinstance(records[0], dict):
            raise _invalid_artifact("unreadable")
        header = records[0]
        if header.get("record") != "header" or header.get("schema") != NORMALIZED_SCHEMA:
            raise _invalid_artifact("schema")
        blocks = [_block_from_record(record) for record in records[1:]]
        text = PARAGRAPH_SEPARATOR.join(block.text for block in blocks if block.is_content)
        position = 0
        for block in blocks:
            if not block.is_content:
                continue
            if block.char_start != position or block.char_end != position + len(block.text):
                raise _invalid_artifact("offsets")
            position = block.char_end + len(PARAGRAPH_SEPARATOR)
        decode = header.get("decode")
        if not isinstance(decode, dict) or sha256_hex(text) != header.get("text_sha256"):
            raise _invalid_artifact("text_sha256")
        source = decode.get("source")
        if source not in ("bom", "http_header", "meta", "fallback"):
            raise _invalid_artifact("decode")
        return cls(
            producer_name=_str(header.get("producer_name")),
            producer_version=_str(header.get("producer_version")),
            source_sha256=_str(header.get("source_sha256")),
            decode=DecodeDecision(
                charset=_str(decode.get("charset")),
                source=source,
                declared=_opt_str(decode.get("declared")),
            ),
            blocks=tuple(blocks),
            text=text,
        )


def _invalid_artifact(reason: str) -> Exception:
    return parse_error(
        ErrorCode.PARSE_UNSUPPORTED_FORMAT,
        "A stored normalized document could not be read.",
        reason=f"normalized_document_{reason}",
    )


def _str(value: Any) -> str:
    if not isinstance(value, str):
        raise _invalid_artifact("field_type")
    return value


def _opt_str(value: Any) -> str | None:
    return None if value is None else _str(value)


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid_artifact("field_type")
    return value


def _block_from_record(record: Any) -> NormalizedBlock:
    if not isinstance(record, dict) or record.get("record") != "block":
        raise _invalid_artifact("block")
    table_value = record.get("table")
    table: TableData | None = None
    if table_value is not None:
        if not isinstance(table_value, dict) or not isinstance(table_value.get("cells"), list):
            raise _invalid_artifact("table")
        table = TableData(
            cells=tuple(tuple(_str(cell) for cell in row) for row in table_value["cells"]),
            header_rows=_int(table_value.get("header_rows")),
        )
    links_value = record.get("links")
    anchors_value = record.get("anchors")
    if not isinstance(links_value, list) or not isinstance(anchors_value, list):
        raise _invalid_artifact("block")
    level = record.get("level")
    bold = record.get("bold")
    if not isinstance(bold, bool):
        raise _invalid_artifact("field_type")
    block_type: BlockType | None = None
    try:
        block_type = BlockType(_str(record.get("type")))
    except ValueError:
        block_type = None
    if block_type is None:
        raise _invalid_artifact("block_type")
    return NormalizedBlock(
        index=_int(record.get("index")),
        block_type=block_type,
        text=_str(record.get("text")),
        char_start=_int(record.get("char_start")),
        char_end=_int(record.get("char_end")),
        html_anchor=_opt_str(record.get("html_anchor")),
        anchors=tuple(_str(anchor) for anchor in anchors_value),
        level=None if level is None else _int(level),
        page_hint=_opt_str(record.get("page_hint")),
        table=table,
        links=tuple(
            BlockLink(
                target=_str(link.get("target")),
                text=_str(link.get("text")),
                context=_str(link.get("context")),
            )
            for link in links_value
            if isinstance(link, dict)
        ),
        bold=bold,
    )


# --- Sections ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SectionDraft:
    """A section before identifiers exist; offsets address ``NormalizedDocument.text``."""

    section_code: str
    section_title: str | None
    char_start: int
    char_end: int
    anchor_id: str | None
    page_hint: str | None
    heading_path: tuple[str, ...]
    extraction_method: SectionExtractionMethod
    extraction_confidence: Confidence
    flags: tuple[str, ...]
    heading_block: int | None  # index (in NormalizedDocument.blocks) of the section heading


@dataclass(frozen=True, slots=True)
class SectioningResult:
    sections: tuple[SectionDraft, ...]
    extraction_method: SectionExtractionMethod
    confidence: Confidence
    coverage: Decimal  # characters of recognized item sections / document characters (4 dp)
    items_found: tuple[str, ...]  # recognized item section codes in document order
    order_violation: bool  # an item had candidates but none fitted the monotonic order
    toc_blocks: tuple[int, ...]  # block indexes discarded as table of contents
    duplicate_codes: tuple[str, ...]  # codes that had more than one candidate after the TOC


# --- Chunks ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChunkContext:
    """Filing facts rendered into the contextual header (H §2.1)."""

    issuer_names: str
    form: str
    report_date: date | None
    filing_date: date


@dataclass(frozen=True, slots=True)
class ChunkDraft:
    """A chunk before identifiers exist: ``embed_text = embed_prefix + text``."""

    section_index: int
    char_start: int
    char_end: int
    content_type: ChunkContentType
    embed_prefix: str
    table_index: int | None
    crosses_section: bool = False


@dataclass(frozen=True)
class ChunkerConfig:
    """One ``chunkers[]`` entry of ``config/chunking.v1.0.yaml`` (a ``chunker_config`` row)."""

    chunker_id: str
    strategy: ChunkStrategy
    version: str
    params: Mapping[str, Any]
    token_estimate: str
    contextual_header_template: str
    embedding_input_cap_factor: Decimal
    config_version: str

    @property
    def config_hash(self) -> str:
        return sha256_hex(canonical_json(self.hash_input()))

    def hash_input(self) -> dict[str, Any]:
        return {
            "chunker_id": self.chunker_id,
            "strategy": self.strategy.value,
            "version": self.version,
            "params": dict(self.params),
            "token_estimate": self.token_estimate,
            "contextual_header_template": self.contextual_header_template,
            "embedding_input_cap_factor": self.embedding_input_cap_factor,
            "config_version": self.config_version,
        }

    def stored_params(self) -> dict[str, Any]:
        """``chunker_config.params``: the strategy parameters plus the header template."""
        return {
            **dict(self.params),
            "header_template": self.contextual_header_template,
            "token_estimate": self.token_estimate,
            "embedding_input_cap_factor": str(self.embedding_input_cap_factor),
            "config_version": self.config_version,
        }

    def int_param(self, name: str) -> int:
        value = self.params.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"chunker {self.chunker_id}: parameter {name} must be an integer")
        return value

    @property
    def contextual_header(self) -> bool:
        return bool(self.params.get("contextual_header", False))


@dataclass(frozen=True)
class ChunkingConfig:
    version: str
    chunkers: Mapping[str, ChunkerConfig]

    def get(self, chunker_id: str) -> ChunkerConfig | None:
        return self.chunkers.get(chunker_id)


# --- Dense-unit plan records (rows of dense_unit_plan / dense_unit; no text) ---------------


@dataclass(frozen=True, slots=True)
class DenseUnitRecord:
    dense_unit_id: UUID
    ordinal: int
    span_start: int
    span_end: int
    input_sha256: str
    token_count: int


@dataclass(frozen=True, slots=True)
class DenseUnitPlanRecord:
    chunk_id: UUID
    planner_version: str
    serializer_version: str
    tokenizer_id: str | None
    token_budget: int | None
    status: Literal["planned", "unprocessable"]
    reason: DenseUnitReason
    units: tuple[DenseUnitRecord, ...]


# --- Pipeline configuration and optional collaborators (contract candidates) -----------------

DEFAULT_MAX_DOCUMENT_BYTES = 52_428_800  # sec_access_policy.v1.1 size_limits_bytes.document


@dataclass(frozen=True)
class IngestionConfig:
    """Constructor configuration of ``IngestionPipelineService``.

    ``embedding_max_input_tokens`` is the preflight-measured capability (H §2.1 hard cap =
    ``embedding_input_cap_factor`` x it). ``None`` means it has not been measured: the chunk
    sanity gate then checks emptiness and offsets only, and the D06 dense-unit planner remains
    the place where model-token limits are enforced.
    """

    chunking: ChunkingConfig
    max_document_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES
    parser_version: str | None = None  # None = the installed normalizer/sectioner version
    ex99_items: tuple[str, ...] = ("2.02", "8.01")  # corpus_selection.v1.0 documents.exhibits
    min_normalized_chars: int = 1000  # G §7.3 non-empty gate
    embedding_max_input_tokens: int | None = None
    # Chunkers used when a caller passes no IngestOptions; empty = IngestOptions' default (all three).
    default_chunker_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.max_document_bytes < 1:
            raise ValueError("max_document_bytes must be positive")
        if self.embedding_max_input_tokens is not None and self.embedding_max_input_tokens < 1:
            raise ValueError("embedding_max_input_tokens must be positive when set")


@runtime_checkable
class FilingQuarantine(Protocol):
    """CONTRACT CANDIDATE for ``FilingRegistry`` (G §7.4): read and set ``filing.quarantined_*``."""

    def quarantine_reason(self, filing_id: UUID) -> ErrorCode | None: ...

    def quarantine(
        self, filing_id: UUID, *, stage: PipelineStage, error_code: ErrorCode
    ) -> None: ...


@runtime_checkable
class StoredArchiveResolutionReader(Protocol):
    """CONTRACT CANDIDATE for ``FilingRegistry`` (G §2.1 Provenance): the persisted resolution."""

    def stored_archive_resolution(self, filing_id: UUID) -> ArchiveCikResolution | None: ...


@runtime_checkable
class DisseminationWindow(Protocol):
    """G §2.1 "retryable while the filing date is within 2 business days" (E-12)."""

    def still_disseminating(self, filing_date: date, now: datetime) -> bool: ...


class WeekdayDisseminationWindow:
    """Counts Monday-Friday days after ``filing_date`` up to ``now``'s UTC date.

    It does not know EDGAR holidays, so it can end the window up to one day early around a
    holiday. The composition root should inject the EDGAR business calendar when one exists.
    """

    def __init__(self, business_days: int = 2) -> None:
        if business_days < 0:
            raise ValueError("business_days must not be negative")
        self._business_days = business_days

    def still_disseminating(self, filing_date: date, now: datetime) -> bool:
        today = now.date()
        elapsed = 0
        day = filing_date
        while day < today:
            day = day + timedelta(days=1)
            if day.weekday() < 5:
                elapsed += 1
                if elapsed > self._business_days:
                    return False
        return True


def ordered_unique(values: Sequence[str]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for value in values:
        seen.setdefault(value, None)
    return tuple(seen)


__all__ = [
    "DEFAULT_MAX_DOCUMENT_BYTES",
    "NORMALIZED_SCHEMA",
    "PARAGRAPH_SEPARATOR",
    "TABLE_ROW_SEPARATOR",
    "BlockLink",
    "BlockType",
    "ChunkContext",
    "ChunkDraft",
    "ChunkerConfig",
    "ChunkingConfig",
    "DecodeDecision",
    "DenseUnitPlanRecord",
    "DenseUnitRecord",
    "DisseminationWindow",
    "DocumentRole",
    "FilingQuarantine",
    "IngestionConfig",
    "NormalizedBlock",
    "NormalizedDocument",
    "SectionDraft",
    "SectioningResult",
    "StoredArchiveResolutionReader",
    "TableData",
    "WeekdayDisseminationWindow",
    "ordered_unique",
]
