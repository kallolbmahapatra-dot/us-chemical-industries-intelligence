"""Chunk drafts -> ``ChunkText`` lines and ``document_chunk`` rows (H §2.1; conventions §2.2).

* ``chunk_id = chunk_id_for(normalized_artifact_id, chunker_id, char_start, char_end)``.
* ``text`` is ``normalized_text[char_start:char_end]`` (verbatim), so ``text_sha256`` re-verifies
  against the normalized document; ``embed_text = embed_prefix + text``.
* ``token_estimate`` is ``ceil(len(embed_text) / 4)``: the estimate of what is embedded.
* The ``chunk_set`` artifact is JSONL: one canonical-JSON ``ChunkText`` per line, in
  ``(char_start, char_end)`` order. The database stores no chunk text.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from cii.contracts.documents import Chunk, ChunkText, DocumentSection, Locator
from cii.contracts.enums import ChunkContentType, ErrorCode
from cii.contracts.ids import canonical_json, chunk_id_for, sha256_hex
from cii.ingestion.chunking.splitting import estimate_tokens
from cii.ingestion.chunking.strategies import heading_path_at
from cii.ingestion.errors import storage_error
from cii.ingestion.models import ChunkDraft, ChunkerConfig, NormalizedDocument

MAX_CHUNK_SET_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class MaterializedChunk:
    """A chunk with its identity, text and metadata, before the chunk-set artifact id exists."""

    chunk_id: UUID
    chunker_id: str
    section: DocumentSection
    ordinal_in_section: int
    char_start: int
    char_end: int
    content_type: ChunkContentType
    text: str
    embed_text: str
    locator: Locator

    @property
    def text_sha256(self) -> str:
        return sha256_hex(self.text)

    def chunk_text(self) -> ChunkText:
        return ChunkText(chunk_id=self.chunk_id, text=self.text, embed_text=self.embed_text)

    def to_chunk(self, chunk_set_artifact_id: UUID, duplicate_of: UUID | None) -> Chunk:
        return Chunk(
            chunk_id=self.chunk_id,
            section_id=self.section.section_id,
            filing_id=self.section.filing_id,
            source_artifact_id=self.section.source_artifact_id,
            normalized_artifact_id=self.section.normalized_artifact_id,
            chunk_set_artifact_id=chunk_set_artifact_id,
            chunker_id=self.chunker_id,
            ordinal_in_section=self.ordinal_in_section,
            char_start=self.char_start,
            char_end=self.char_end,
            content_type=self.content_type,
            text_sha256=sha256_hex(self.text),
            embed_text_sha256=sha256_hex(self.embed_text),
            token_estimate=estimate_tokens(len(self.embed_text)),
            locator=self.locator,
            duplicate_of_chunk_id=duplicate_of,
        )


def materialize(
    doc: NormalizedDocument,
    drafts: Sequence[ChunkDraft],
    sections: Sequence[DocumentSection],
    chunker: ChunkerConfig,
    *,
    normalized_artifact_id: UUID,
) -> list[MaterializedChunk]:
    ordered_sections = sorted(sections, key=lambda section: section.char_start)
    ordinals: dict[int, int] = {}
    chunks: list[MaterializedChunk] = []
    for draft in sorted(drafts, key=lambda d: (d.char_start, d.char_end)):
        section = ordered_sections[draft.section_index]
        ordinal = ordinals.get(draft.section_index, 0)
        ordinals[draft.section_index] = ordinal + 1
        position = doc.content_index_at(draft.char_start)
        block = doc.content_blocks[position] if position is not None else None
        text = doc.text[draft.char_start : draft.char_end]
        locator = Locator(
            section_code=section.section_code,
            section_title=section.section_title,
            heading_path=heading_path_at(doc, section, draft.char_start),
            anchor_id=block.html_anchor if block else None,
            page_hint=block.page_hint if block else None,
            table_index=draft.table_index,
            char_start=draft.char_start,
            char_end=draft.char_end,
            crosses_section=draft.crosses_section,
        )
        chunks.append(
            MaterializedChunk(
                chunk_id=chunk_id_for(
                    normalized_artifact_id, chunker.chunker_id, draft.char_start, draft.char_end
                ),
                chunker_id=chunker.chunker_id,
                section=section,
                ordinal_in_section=ordinal,
                char_start=draft.char_start,
                char_end=draft.char_end,
                content_type=draft.content_type,
                text=text,
                embed_text=draft.embed_prefix + text,
                locator=locator,
            )
        )
    return chunks


def chunk_set_bytes(chunks: Sequence[MaterializedChunk]) -> bytes:
    lines = [canonical_json(chunk.chunk_text()) for chunk in chunks]
    return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""


def parse_chunk_set(data: bytes) -> dict[UUID, ChunkText]:
    """Parse a stored ``chunk_set`` artifact; a malformed line raises ``STORE_READ_FAILED``."""
    if len(data) > MAX_CHUNK_SET_BYTES:
        raise _unreadable("too_large")
    texts: dict[UUID, ChunkText] = {}
    failed = False
    try:
        for line in data.decode("utf-8").split("\n"):
            if not line:
                continue
            record: Any = json.loads(line)
            if not isinstance(record, dict) or set(record) != {"chunk_id", "text", "embed_text"}:
                failed = True
                break
            text = ChunkText.model_validate(record)
            texts[text.chunk_id] = text
    except (UnicodeDecodeError, ValueError):
        failed = True
    if failed:
        raise _unreadable("malformed")
    return texts


def _unreadable(reason: str) -> Exception:
    return storage_error(
        ErrorCode.STORE_READ_FAILED,
        "A stored chunk set could not be read.",
        reason=f"chunk_set_{reason}",
    )


def chunk_producer_config_hash(
    chunker: ChunkerConfig, context_fields: Mapping[str, str | None]
) -> str:
    """``producer_config_hash`` of a chunk-set artifact: chunker config + contextual-header inputs.

    The contextual header embeds filing facts (header filers, form, dates), so they are part of
    the producer configuration: a change in them yields a new derived artifact instead of a
    silent mismatch between stored embed texts and the filing.
    """
    return sha256_hex(
        canonical_json(
            {"chunker_config_hash": chunker.config_hash, "context": dict(context_fields)}
        )
    )


__all__ = [
    "MAX_CHUNK_SET_BYTES",
    "MaterializedChunk",
    "chunk_producer_config_hash",
    "chunk_set_bytes",
    "materialize",
    "parse_chunk_set",
]
