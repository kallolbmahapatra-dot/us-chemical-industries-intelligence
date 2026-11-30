"""Repositories of the tables ``cii.ingestion`` owns (F §1; E §3.6; migration 0015).

* ``DocumentRepository``: ``chunker_config``, ``document_section``, ``document_chunk``. It also
  satisfies the ``ChunkQuery`` read Protocol of ``cii.ingestion.api``.
* ``DenseUnitRepository``: ``dense_unit_plan`` and ``dense_unit`` (proposed; D06 gates open).

Each Protocol has an in-memory implementation (unit tests, offline composition) and a PostgreSQL
implementation (SQLAlchemy Core ``text()`` with bound parameters only, inside
``TransactionalDatabase.transaction()``). Both pass the same conformance suite
(``tests/unit/ingestion/repo_conformance.py``). The in-memory versions mirror the DDL keys,
foreign keys within these tables and CHECKs, raising ``StorageError(STORE_WRITE_FAILED)`` with
the SQLSTATE PostgreSQL would report (foreign keys to registry-owned tables are not mirrored).

Rows are never deleted: re-parsing marks older sections and chunks ``superseded``. Writes are
idempotent (``INSERT ... ON CONFLICT``); re-inserting an existing row re-activates it.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, Row

from cii.contracts.documents import Chunk, DocumentSection, Locator
from cii.contracts.enums import (
    ChunkContentType,
    Confidence,
    DenseUnitReason,
    ErrorCode,
    SectionExtractionMethod,
)
from cii.contracts.errors import StorageError
from cii.ingestion.models import ChunkerConfig, DenseUnitPlanRecord, DenseUnitRecord
from cii.platform.db import TransactionalDatabase

ACTIVE = "active"
SUPERSEDED = "superseded"


def _constraint_error(sqlstate: str) -> StorageError:
    """The error ``TransactionalDatabase.transaction()`` raises for an integrity violation."""
    return StorageError(
        ErrorCode.STORE_WRITE_FAILED,
        retryable=False,
        user_message="The database reported an error.",
        details={"component": "postgres", "failure": "database_error", "sqlstate": sqlstate},
    )


@runtime_checkable
class DocumentRepository(Protocol):
    def ensure_chunker_config(self, config: ChunkerConfig) -> None: ...

    def add_sections(self, sections: Sequence[DocumentSection]) -> None: ...

    def sections_for_normalized(self, normalized_artifact_id: UUID) -> list[DocumentSection]: ...

    def sections_for_filing(self, filing_id: UUID) -> list[DocumentSection]:
        """Active sections, ordered by normalized artifact and ordinal."""
        ...

    def add_chunks(self, chunks: Sequence[Chunk]) -> None: ...

    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]:
        """Chunks by id whatever their status (identifiers are immutable), in request order."""
        ...

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]: ...

    def chunks_for_normalized(
        self, normalized_artifact_id: UUID, chunker_id: str
    ) -> list[Chunk]: ...

    def active_chunks_by_text_sha256(
        self, chunker_id: str, text_sha256s: Collection[str]
    ) -> list[Chunk]: ...

    def set_duplicate_of(self, updates: Mapping[UUID, UUID | None]) -> None: ...

    def supersede(
        self, filing_id: UUID, *, keep_normalized_ids: Collection[UUID]
    ) -> tuple[int, int]:
        """Mark active sections/chunks of the filing whose normalized artifact is not kept as
        ``superseded``; returns ``(sections, chunks)`` changed."""
        ...


@runtime_checkable
class DenseUnitRepository(Protocol):
    def save_plan(self, record: DenseUnitPlanRecord) -> None:
        """Insert or replace the plan of ``(chunk_id, planner_version)`` and its units."""
        ...

    def plans_for(
        self, chunk_ids: Sequence[UUID], planner_version: str
    ) -> list[DenseUnitPlanRecord]: ...


# --- in-memory ---------------------------------------------------------------------------------


@dataclass
class _SectionRow:
    section: DocumentSection
    status: str


@dataclass
class _ChunkRow:
    chunk: Chunk
    status: str


def _section_key(section: DocumentSection) -> tuple[str, int]:
    return (str(section.normalized_artifact_id), section.ordinal)


def _chunk_key(chunk: Chunk) -> tuple[str, int, int, str]:
    return (
        str(chunk.normalized_artifact_id),
        chunk.char_start,
        chunk.char_end,
        str(chunk.chunk_id),
    )


class InMemoryDocumentRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._configs: dict[str, ChunkerConfig] = {}
        self._config_hashes: dict[str, str] = {}
        self._sections: dict[UUID, _SectionRow] = {}
        self._chunks: dict[UUID, _ChunkRow] = {}

    def ensure_chunker_config(self, config: ChunkerConfig) -> None:
        with self._lock:
            owner = self._config_hashes.get(config.config_hash)
            if owner is not None and owner != config.chunker_id:
                raise _constraint_error("23505")
            if config.chunker_id not in self._configs:
                self._configs[config.chunker_id] = config
                self._config_hashes[config.config_hash] = config.chunker_id

    def add_sections(self, sections: Sequence[DocumentSection]) -> None:
        with self._lock:
            keys = {
                _section_key(row.section): section_id for section_id, row in self._sections.items()
            }
            staged: dict[UUID, _SectionRow] = {}
            for section in sections:
                other = keys.get(_section_key(section))
                if other is not None and other != section.section_id:
                    raise _constraint_error("23505")
                keys[_section_key(section)] = section.section_id
                existing = self._sections.get(section.section_id) or staged.get(section.section_id)
                staged[section.section_id] = _SectionRow(
                    existing.section if existing else section, ACTIVE
                )
            self._sections.update(staged)

    def sections_for_normalized(self, normalized_artifact_id: UUID) -> list[DocumentSection]:
        with self._lock:
            rows = [
                row.section
                for row in self._sections.values()
                if row.section.normalized_artifact_id == normalized_artifact_id
            ]
        return sorted(rows, key=lambda section: section.ordinal)

    def sections_for_filing(self, filing_id: UUID) -> list[DocumentSection]:
        with self._lock:
            rows = [
                row.section
                for row in self._sections.values()
                if row.section.filing_id == filing_id and row.status == ACTIVE
            ]
        return sorted(rows, key=_section_key)

    def add_chunks(self, chunks: Sequence[Chunk]) -> None:
        with self._lock:
            slots = {
                (row.chunk.section_id, row.chunk.chunker_id, row.chunk.ordinal_in_section): chunk_id
                for chunk_id, row in self._chunks.items()
            }
            staged: dict[UUID, _ChunkRow] = {}
            batch = {chunk.chunk_id for chunk in chunks}
            for chunk in chunks:
                if chunk.section_id not in self._sections or chunk.chunker_id not in self._configs:
                    raise _constraint_error("23503")
                duplicate = chunk.duplicate_of_chunk_id
                if (
                    duplicate is not None
                    and duplicate not in self._chunks
                    and duplicate not in batch
                ):
                    raise _constraint_error("23503")
                slot = (chunk.section_id, chunk.chunker_id, chunk.ordinal_in_section)
                other = slots.get(slot)
                if other is not None and other != chunk.chunk_id:
                    raise _constraint_error("23505")
                slots[slot] = chunk.chunk_id
                existing = self._chunks.get(chunk.chunk_id) or staged.get(chunk.chunk_id)
                staged[chunk.chunk_id] = _ChunkRow(existing.chunk if existing else chunk, ACTIVE)
            self._chunks.update(staged)

    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]:
        with self._lock:
            return [
                self._chunks[chunk_id].chunk
                for chunk_id in dict.fromkeys(chunk_ids)
                if chunk_id in self._chunks
            ]

    def _active(self, predicate: Any) -> list[Chunk]:
        with self._lock:
            rows = [
                row.chunk
                for row in self._chunks.values()
                if row.status == ACTIVE and predicate(row.chunk)
            ]
        return sorted(rows, key=_chunk_key)

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]:
        return self._active(lambda c: c.filing_id == filing_id and c.chunker_id == chunker_id)

    def chunks_for_normalized(self, normalized_artifact_id: UUID, chunker_id: str) -> list[Chunk]:
        return self._active(
            lambda c: (
                c.normalized_artifact_id == normalized_artifact_id and c.chunker_id == chunker_id
            )
        )

    def active_chunks_by_text_sha256(
        self, chunker_id: str, text_sha256s: Collection[str]
    ) -> list[Chunk]:
        wanted = set(text_sha256s)
        return self._active(lambda c: c.chunker_id == chunker_id and c.text_sha256 in wanted)

    def set_duplicate_of(self, updates: Mapping[UUID, UUID | None]) -> None:
        with self._lock:
            for chunk_id, duplicate in updates.items():
                if chunk_id not in self._chunks or (
                    duplicate is not None and duplicate not in self._chunks
                ):
                    raise _constraint_error("23503")
            for chunk_id, duplicate in updates.items():
                row = self._chunks[chunk_id]
                row.chunk = row.chunk.model_copy(update={"duplicate_of_chunk_id": duplicate})

    def supersede(
        self, filing_id: UUID, *, keep_normalized_ids: Collection[UUID]
    ) -> tuple[int, int]:
        keep = set(keep_normalized_ids)
        sections = chunks = 0
        with self._lock:
            for row in self._sections.values():
                if (
                    row.section.filing_id == filing_id
                    and row.status == ACTIVE
                    and row.section.normalized_artifact_id not in keep
                ):
                    row.status = SUPERSEDED
                    sections += 1
            for chunk_row in self._chunks.values():
                if (
                    chunk_row.chunk.filing_id == filing_id
                    and chunk_row.status == ACTIVE
                    and chunk_row.chunk.normalized_artifact_id not in keep
                ):
                    chunk_row.status = SUPERSEDED
                    chunks += 1
        return sections, chunks

    def chunk_exists(self, chunk_id: UUID) -> bool:
        with self._lock:
            return chunk_id in self._chunks


class InMemoryDenseUnitRepository:
    def __init__(self, documents: InMemoryDocumentRepository | None = None) -> None:
        self._lock = threading.Lock()
        self._documents = documents
        self._plans: dict[tuple[UUID, str], DenseUnitPlanRecord] = {}

    def save_plan(self, record: DenseUnitPlanRecord) -> None:
        _check_plan(record)
        if self._documents is not None and not self._documents.chunk_exists(record.chunk_id):
            raise _constraint_error("23503")
        with self._lock:
            for (chunk_id, version), other in self._plans.items():
                if (chunk_id, version) == (record.chunk_id, record.planner_version):
                    continue
                ids = {unit.dense_unit_id for unit in other.units}
                if any(unit.dense_unit_id in ids for unit in record.units):
                    raise _constraint_error("23505")
            self._plans[(record.chunk_id, record.planner_version)] = record

    def plans_for(
        self, chunk_ids: Sequence[UUID], planner_version: str
    ) -> list[DenseUnitPlanRecord]:
        with self._lock:
            return [
                self._plans[(chunk_id, planner_version)]
                for chunk_id in dict.fromkeys(chunk_ids)
                if (chunk_id, planner_version) in self._plans
            ]


def _check_plan(record: DenseUnitPlanRecord) -> None:
    """The DDL CHECKs of ``dense_unit_plan``/``dense_unit`` (migration 0015)."""
    planned = record.status == "planned"
    if (
        planned != (record.reason is DenseUnitReason.ok)
        or planned != bool(record.units)
        or (planned and (record.tokenizer_id is None or record.token_budget is None))
        or (record.token_budget is not None and record.token_budget <= 0)
    ):
        raise _constraint_error("23514")
    for unit in record.units:
        if (
            unit.ordinal < 0
            or unit.span_start < 0
            or unit.span_end <= unit.span_start
            or unit.token_count <= 0
        ):
            raise _constraint_error("23514")
    if len({unit.ordinal for unit in record.units}) != len(record.units):
        raise _constraint_error("23505")


# --- PostgreSQL --------------------------------------------------------------------------------

_SECTION_COLUMNS = (
    "section_id, filing_id, source_artifact_id, normalized_artifact_id, section_code, "
    "section_title, ordinal, char_start, char_end, anchor_id, page_hint, heading_path, "
    "text_sha256, char_count, token_estimate, extraction_method, extraction_confidence, flags, "
    "parser_name, parser_version"
)
_CHUNK_COLUMNS = (
    "chunk_id, section_id, filing_id, source_artifact_id, normalized_artifact_id, "
    "chunk_set_artifact_id, chunker_id, ordinal_in_section, char_start, char_end, content_type, "
    "text_sha256, embed_text_sha256, token_estimate, locator, duplicate_of_chunk_id"
)
_INSERT_CONFIG = text(
    "INSERT INTO cii.chunker_config (chunker_id, strategy, params, version, config_hash, status) "
    "VALUES (:chunker_id, :strategy, CAST(:params AS jsonb), :version, :config_hash, "
    "'experimental') ON CONFLICT (chunker_id) DO NOTHING"
)
_INSERT_SECTION = text(
    f"INSERT INTO cii.document_section ({_SECTION_COLUMNS}) VALUES (:section_id, :filing_id, "
    ":source_artifact_id, :normalized_artifact_id, :section_code, :section_title, :ordinal, "
    ":char_start, :char_end, :anchor_id, :page_hint, CAST(:heading_path AS text[]), "
    ":text_sha256, :char_count, :token_estimate, :extraction_method, :extraction_confidence, "
    "CAST(:flags AS text[]), :parser_name, :parser_version) "
    "ON CONFLICT (section_id) DO UPDATE SET status = 'active'"
)
_INSERT_CHUNK = text(
    f"INSERT INTO cii.document_chunk ({_CHUNK_COLUMNS}) VALUES (:chunk_id, :section_id, "
    ":filing_id, :source_artifact_id, :normalized_artifact_id, :chunk_set_artifact_id, "
    ":chunker_id, :ordinal_in_section, :char_start, :char_end, :content_type, :text_sha256, "
    ":embed_text_sha256, :token_estimate, CAST(:locator AS jsonb), :duplicate_of_chunk_id) "
    "ON CONFLICT (chunk_id) DO UPDATE SET status = 'active'"
)
_CHUNK_ORDER = "ORDER BY normalized_artifact_id::text, char_start, char_end, chunk_id::text"


def _section_params(section: DocumentSection) -> dict[str, Any]:
    return {
        "section_id": section.section_id,
        "filing_id": section.filing_id,
        "source_artifact_id": section.source_artifact_id,
        "normalized_artifact_id": section.normalized_artifact_id,
        "section_code": section.section_code,
        "section_title": section.section_title,
        "ordinal": section.ordinal,
        "char_start": section.char_start,
        "char_end": section.char_end,
        "anchor_id": section.anchor_id,
        "page_hint": section.page_hint,
        "heading_path": list(section.heading_path),
        "text_sha256": section.text_sha256,
        "char_count": section.char_count,
        "token_estimate": section.token_estimate,
        "extraction_method": section.extraction_method.value,
        "extraction_confidence": section.extraction_confidence.value,
        "flags": list(section.flags),
        "parser_name": section.parser_name,
        "parser_version": section.parser_version,
    }


def _chunk_params(chunk: Chunk) -> dict[str, Any]:
    return {
        "chunk_id": chunk.chunk_id,
        "section_id": chunk.section_id,
        "filing_id": chunk.filing_id,
        "source_artifact_id": chunk.source_artifact_id,
        "normalized_artifact_id": chunk.normalized_artifact_id,
        "chunk_set_artifact_id": chunk.chunk_set_artifact_id,
        "chunker_id": chunk.chunker_id,
        "ordinal_in_section": chunk.ordinal_in_section,
        "char_start": chunk.char_start,
        "char_end": chunk.char_end,
        "content_type": chunk.content_type.value,
        "text_sha256": chunk.text_sha256,
        "embed_text_sha256": chunk.embed_text_sha256,
        "token_estimate": chunk.token_estimate,
        "locator": json.dumps(chunk.locator.model_dump(mode="json"), sort_keys=True),
        "duplicate_of_chunk_id": chunk.duplicate_of_chunk_id,
    }


def _section_from_row(row: Row[Any]) -> DocumentSection:
    return DocumentSection(
        section_id=row.section_id,
        filing_id=row.filing_id,
        source_artifact_id=row.source_artifact_id,
        normalized_artifact_id=row.normalized_artifact_id,
        section_code=row.section_code,
        section_title=row.section_title,
        ordinal=row.ordinal,
        char_start=row.char_start,
        char_end=row.char_end,
        anchor_id=row.anchor_id,
        page_hint=row.page_hint,
        heading_path=list(row.heading_path),
        text_sha256=row.text_sha256.strip(),
        char_count=row.char_count,
        token_estimate=row.token_estimate,
        extraction_method=SectionExtractionMethod(row.extraction_method),
        extraction_confidence=Confidence(row.extraction_confidence),
        flags=list(row.flags),
        parser_name=row.parser_name,
        parser_version=row.parser_version,
    )


def _chunk_from_row(row: Row[Any]) -> Chunk:
    return Chunk(
        chunk_id=row.chunk_id,
        section_id=row.section_id,
        filing_id=row.filing_id,
        source_artifact_id=row.source_artifact_id,
        normalized_artifact_id=row.normalized_artifact_id,
        chunk_set_artifact_id=row.chunk_set_artifact_id,
        chunker_id=row.chunker_id,
        ordinal_in_section=row.ordinal_in_section,
        char_start=row.char_start,
        char_end=row.char_end,
        content_type=ChunkContentType(row.content_type),
        text_sha256=row.text_sha256.strip(),
        embed_text_sha256=row.embed_text_sha256.strip(),
        token_estimate=row.token_estimate,
        locator=Locator.model_validate(row.locator),
        duplicate_of_chunk_id=row.duplicate_of_chunk_id,
    )


class PostgresDocumentRepository:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def ensure_chunker_config(self, config: ChunkerConfig) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                _INSERT_CONFIG,
                {
                    "chunker_id": config.chunker_id,
                    "strategy": config.strategy.value,
                    "params": json.dumps(config.stored_params(), sort_keys=True),
                    "version": config.version,
                    "config_hash": config.config_hash,
                },
            )

    def add_sections(self, sections: Sequence[DocumentSection]) -> None:
        if not sections:
            return
        with self._database.transaction() as connection:
            connection.execute(_INSERT_SECTION, [_section_params(s) for s in sections])

    def _sections(self, where: str, params: dict[str, Any]) -> list[DocumentSection]:
        with self._database.transaction() as connection:
            rows = connection.execute(
                text(
                    f"SELECT {_SECTION_COLUMNS} FROM cii.document_section WHERE {where} "
                    "ORDER BY normalized_artifact_id::text, ordinal"
                ),
                params,
            ).all()
        return [_section_from_row(row) for row in rows]

    def sections_for_normalized(self, normalized_artifact_id: UUID) -> list[DocumentSection]:
        return self._sections("normalized_artifact_id = :id", {"id": normalized_artifact_id})

    def sections_for_filing(self, filing_id: UUID) -> list[DocumentSection]:
        return self._sections("filing_id = :id AND status = 'active'", {"id": filing_id})

    def add_chunks(self, chunks: Sequence[Chunk]) -> None:
        if not chunks:
            return
        # Insert canonical chunks first so that duplicate_of references resolve in one batch.
        ordered = sorted(chunks, key=lambda c: c.duplicate_of_chunk_id is not None)
        with self._database.transaction() as connection:
            connection.execute(_INSERT_CHUNK, [_chunk_params(c) for c in ordered])

    def _chunks(self, connection: Connection, where: str, params: dict[str, Any]) -> list[Chunk]:
        rows = connection.execute(
            text(f"SELECT {_CHUNK_COLUMNS} FROM cii.document_chunk WHERE {where} {_CHUNK_ORDER}"),
            params,
        ).all()
        return [_chunk_from_row(row) for row in rows]

    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]:
        wanted = list(dict.fromkeys(chunk_ids))
        if not wanted:
            return []
        with self._database.transaction() as connection:
            found = {
                chunk.chunk_id: chunk
                for chunk in self._chunks(
                    connection, "chunk_id = ANY (CAST(:ids AS uuid[]))", {"ids": wanted}
                )
            }
        return [found[chunk_id] for chunk_id in wanted if chunk_id in found]

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]:
        with self._database.transaction() as connection:
            return self._chunks(
                connection,
                "filing_id = :filing_id AND chunker_id = :chunker_id AND status = 'active'",
                {"filing_id": filing_id, "chunker_id": chunker_id},
            )

    def chunks_for_normalized(self, normalized_artifact_id: UUID, chunker_id: str) -> list[Chunk]:
        with self._database.transaction() as connection:
            return self._chunks(
                connection,
                "normalized_artifact_id = :id AND chunker_id = :chunker_id AND status = 'active'",
                {"id": normalized_artifact_id, "chunker_id": chunker_id},
            )

    def active_chunks_by_text_sha256(
        self, chunker_id: str, text_sha256s: Collection[str]
    ) -> list[Chunk]:
        wanted = sorted(set(text_sha256s))
        if not wanted:
            return []
        with self._database.transaction() as connection:
            return self._chunks(
                connection,
                "chunker_id = :chunker_id AND status = 'active' "
                "AND text_sha256 = ANY (CAST(:hashes AS text[]))",
                {"chunker_id": chunker_id, "hashes": wanted},
            )

    def set_duplicate_of(self, updates: Mapping[UUID, UUID | None]) -> None:
        if not updates:
            return
        with self._database.transaction() as connection:
            for chunk_id, duplicate in updates.items():
                updated = connection.execute(
                    text(
                        "UPDATE cii.document_chunk SET duplicate_of_chunk_id = :duplicate "
                        "WHERE chunk_id = :chunk_id"
                    ),
                    {"chunk_id": chunk_id, "duplicate": duplicate},
                ).rowcount
                if updated != 1:
                    raise _constraint_error("23503")

    def supersede(
        self, filing_id: UUID, *, keep_normalized_ids: Collection[UUID]
    ) -> tuple[int, int]:
        params = {"filing_id": filing_id, "keep": list(keep_normalized_ids)}
        keep = "NOT (normalized_artifact_id = ANY (CAST(:keep AS uuid[])))"
        with self._database.transaction() as connection:
            chunks = connection.execute(
                text(
                    "UPDATE cii.document_chunk SET status = 'superseded' WHERE filing_id = "
                    f":filing_id AND status = 'active' AND {keep}"
                ),
                params,
            ).rowcount
            sections = connection.execute(
                text(
                    "UPDATE cii.document_section SET status = 'superseded' WHERE filing_id = "
                    f":filing_id AND status = 'active' AND {keep}"
                ),
                params,
            ).rowcount
        return sections, chunks


class PostgresDenseUnitRepository:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def save_plan(self, record: DenseUnitPlanRecord) -> None:
        _check_plan(record)
        key = {"chunk_id": record.chunk_id, "planner_version": record.planner_version}
        with self._database.transaction() as connection:
            connection.execute(
                text(
                    "DELETE FROM cii.dense_unit WHERE chunk_id = :chunk_id "
                    "AND planner_version = :planner_version"
                ),
                key,
            )
            connection.execute(
                text(
                    "INSERT INTO cii.dense_unit_plan (chunk_id, planner_version, "
                    "serializer_version, tokenizer_id, token_budget, status, reason, unit_count) "
                    "VALUES (:chunk_id, :planner_version, :serializer_version, :tokenizer_id, "
                    ":token_budget, :status, :reason, :unit_count) "
                    "ON CONFLICT (chunk_id, planner_version) DO UPDATE SET "
                    "serializer_version = EXCLUDED.serializer_version, "
                    "tokenizer_id = EXCLUDED.tokenizer_id, token_budget = EXCLUDED.token_budget, "
                    "status = EXCLUDED.status, reason = EXCLUDED.reason, "
                    "unit_count = EXCLUDED.unit_count, planned_at = now()"
                ),
                {
                    **key,
                    "serializer_version": record.serializer_version,
                    "tokenizer_id": record.tokenizer_id,
                    "token_budget": record.token_budget,
                    "status": record.status,
                    "reason": record.reason.value,
                    "unit_count": len(record.units),
                },
            )
            if record.units:
                connection.execute(
                    text(
                        "INSERT INTO cii.dense_unit (dense_unit_id, chunk_id, planner_version, "
                        "ordinal, span_start, span_end, input_sha256, token_count) VALUES "
                        "(:dense_unit_id, :chunk_id, :planner_version, :ordinal, :span_start, "
                        ":span_end, :input_sha256, :token_count)"
                    ),
                    [
                        {
                            **key,
                            "dense_unit_id": unit.dense_unit_id,
                            "ordinal": unit.ordinal,
                            "span_start": unit.span_start,
                            "span_end": unit.span_end,
                            "input_sha256": unit.input_sha256,
                            "token_count": unit.token_count,
                        }
                        for unit in record.units
                    ],
                )

    def plans_for(
        self, chunk_ids: Sequence[UUID], planner_version: str
    ) -> list[DenseUnitPlanRecord]:
        wanted = list(dict.fromkeys(chunk_ids))
        if not wanted:
            return []
        params = {"ids": wanted, "planner_version": planner_version}
        with self._database.transaction() as connection:
            plans = connection.execute(
                text(
                    "SELECT chunk_id, serializer_version, tokenizer_id, token_budget, status, "
                    "reason FROM cii.dense_unit_plan WHERE planner_version = :planner_version "
                    "AND chunk_id = ANY (CAST(:ids AS uuid[]))"
                ),
                params,
            ).all()
            units = connection.execute(
                text(
                    "SELECT dense_unit_id, chunk_id, ordinal, span_start, span_end, input_sha256, "
                    "token_count FROM cii.dense_unit WHERE planner_version = :planner_version "
                    "AND chunk_id = ANY (CAST(:ids AS uuid[])) ORDER BY chunk_id::text, ordinal"
                ),
                params,
            ).all()
        by_chunk: dict[UUID, list[DenseUnitRecord]] = {}
        for row in units:
            by_chunk.setdefault(row.chunk_id, []).append(
                DenseUnitRecord(
                    dense_unit_id=row.dense_unit_id,
                    ordinal=row.ordinal,
                    span_start=row.span_start,
                    span_end=row.span_end,
                    input_sha256=row.input_sha256.strip(),
                    token_count=row.token_count,
                )
            )
        records = {
            row.chunk_id: DenseUnitPlanRecord(
                chunk_id=row.chunk_id,
                planner_version=planner_version,
                serializer_version=row.serializer_version,
                tokenizer_id=row.tokenizer_id,
                token_budget=row.token_budget,
                status=row.status,
                reason=DenseUnitReason(row.reason),
                units=tuple(by_chunk.get(row.chunk_id, [])),
            )
            for row in plans
        }
        return [records[chunk_id] for chunk_id in wanted if chunk_id in records]


__all__ = [
    "DenseUnitRepository",
    "DocumentRepository",
    "InMemoryDenseUnitRepository",
    "InMemoryDocumentRepository",
    "PostgresDenseUnitRepository",
    "PostgresDocumentRepository",
]
