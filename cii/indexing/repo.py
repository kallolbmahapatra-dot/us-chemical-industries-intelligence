"""Index manifests and chunk index entries (E §3.9 ``index_manifest``, ``chunk_index_entry``;
migration 0015 ``index_manifest.dense_config``). ``cii.indexing`` is the only writer.

One ``IndexRepository`` Protocol, two implementations that pass one conformance suite
(``tests/unit/indexing/repo_conformance.py``): ``InMemoryIndexRepository`` (unit tests, offline
composition) and ``PostgresIndexRepository`` (SQLAlchemy Core ``text()`` with bound parameters
only, inside ``TransactionalDatabase.transaction()``; connect as ``cii_worker``).

Semantics
    * ``insert_manifest`` is idempotent by ``index_id`` (``ON CONFLICT DO NOTHING``); it returns
      whether a row was inserted.
    * ``activate`` switches the serving index atomically: the previous active row is cleared and
      the new one set in one transaction; only a ``ready`` ``serving`` manifest can be activated
      (DDL CHECK, ``ux_one_serving_index``).
    * ``enqueue`` creates ``pending`` entries (``point_id = chunk_id``) and leaves existing entries
      untouched; it returns the number created.
    * ``record_results`` sets status, error code and ``indexed_at`` and increments ``attempts``.
    * Timestamps come from the caller's ``Clock``; the SQL never calls ``now()``.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Row

from cii.contracts.enums import ChunkIndexStatus, ErrorCode, IndexPurpose, IndexStatus
from cii.contracts.errors import IndexingError
from cii.contracts.ids import IndexId
from cii.contracts.indexing import IndexManifestRecord
from cii.indexing.models import (
    ChunkIndexEntry,
    CorpusReadinessCounts,
    DenseConfig,
    EntryResult,
    IndexManifest,
)
from cii.platform.db import TransactionalDatabase


def _not_ready(failure: str, message: str, **details: Any) -> IndexingError:
    return IndexingError(
        ErrorCode.INDEX_NOT_READY,
        retryable=False,
        user_message=message,
        details={"failure": failure, **details},
    )


def activation_refused(index_id: str) -> IndexingError:
    return _not_ready(
        "index_not_activatable",
        "Only a ready serving index can become the active serving index.",
        index_id=index_id,
    )


@runtime_checkable
class IndexRepository(Protocol):
    def insert_manifest(self, manifest: IndexManifest) -> bool: ...

    def get_manifest(self, index_id: IndexId) -> IndexManifest | None: ...

    def serving_manifest(self) -> IndexManifest | None: ...

    def list_manifests(self, *, include_retired: bool = False) -> list[IndexManifest]: ...

    def set_status(
        self,
        index_id: IndexId,
        status: IndexStatus,
        *,
        ready_at: datetime | None = None,
        retired_at: datetime | None = None,
    ) -> None: ...

    def set_verification(
        self,
        index_id: IndexId,
        *,
        point_count: int,
        corpus_documents_total: int | None,
        corpus_documents_ready: int | None,
        measured_at: datetime,
    ) -> None: ...

    def activate(self, index_id: IndexId) -> None: ...

    def enqueue(self, index_id: IndexId, chunk_ids: Sequence[UUID]) -> int: ...

    def entries(
        self,
        index_id: IndexId,
        *,
        statuses: Sequence[ChunkIndexStatus] | None = None,
        chunk_ids: Sequence[UUID] | None = None,
    ) -> list[ChunkIndexEntry]: ...

    def record_results(self, index_id: IndexId, results: Sequence[EntryResult]) -> None: ...

    def status_counts(
        self, index_id: IndexId, *, chunk_ids: Sequence[UUID] | None = None
    ) -> dict[ChunkIndexStatus, int]: ...

    def corpus_readiness(self, index_id: IndexId) -> CorpusReadinessCounts | None: ...


def _with_record(manifest: IndexManifest, **changes: Any) -> IndexManifest:
    record = IndexManifestRecord.model_validate(manifest.record.model_dump() | changes)
    return IndexManifest(record=record, dense_config=manifest.dense_config)


class InMemoryIndexRepository:
    """Plain-Python ``IndexRepository`` with the same semantics as the PostgreSQL one."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._manifests: dict[str, IndexManifest] = {}
        self._entries: dict[str, dict[UUID, ChunkIndexEntry]] = {}
        # corpus_manifest_id -> {counted artifact_id: chunk_ids of that artifact}
        self._corpus: dict[UUID, dict[UUID, set[UUID]]] = {}

    def seed_corpus(self, corpus_manifest_id: UUID, documents: dict[UUID, set[UUID]]) -> None:
        """Test/offline helper: the counted documents of a corpus and their chunk IDs."""
        with self._lock:
            self._corpus[corpus_manifest_id] = {key: set(value) for key, value in documents.items()}

    def insert_manifest(self, manifest: IndexManifest) -> bool:
        with self._lock:
            if manifest.index_id in self._manifests:
                return False
            if any(
                existing.collection == manifest.collection for existing in self._manifests.values()
            ):
                raise _not_ready(
                    "collection_name_taken",
                    "Another index already uses this Qdrant collection.",
                )
            self._manifests[manifest.index_id] = manifest
            self._entries.setdefault(manifest.index_id, {})
            return True

    def get_manifest(self, index_id: IndexId) -> IndexManifest | None:
        with self._lock:
            return self._manifests.get(index_id)

    def serving_manifest(self) -> IndexManifest | None:
        with self._lock:
            active = [m for m in self._manifests.values() if m.record.is_serving_active]
            return active[0] if active else None

    def list_manifests(self, *, include_retired: bool = False) -> list[IndexManifest]:
        with self._lock:
            manifests = sorted(self._manifests.values(), key=lambda m: m.index_id)
        return [
            m for m in manifests if include_retired or m.record.status is not IndexStatus.retired
        ]

    def set_status(
        self,
        index_id: IndexId,
        status: IndexStatus,
        *,
        ready_at: datetime | None = None,
        retired_at: datetime | None = None,
    ) -> None:
        with self._lock:
            manifest = self._require(index_id)
            changes: dict[str, Any] = {"status": status}
            if ready_at is not None:
                changes["ready_at"] = ready_at
            if retired_at is not None:
                changes["retired_at"] = retired_at
            if status is not IndexStatus.ready:
                changes["is_serving_active"] = False
            self._manifests[index_id] = _with_record(manifest, **changes)

    def set_verification(
        self,
        index_id: IndexId,
        *,
        point_count: int,
        corpus_documents_total: int | None,
        corpus_documents_ready: int | None,
        measured_at: datetime,
    ) -> None:
        with self._lock:
            manifest = self._require(index_id)
            self._manifests[index_id] = _with_record(
                manifest,
                point_count=point_count,
                corpus_documents_total=corpus_documents_total,
                corpus_documents_ready=corpus_documents_ready,
                coverage_measured_at=measured_at,
            )

    def activate(self, index_id: IndexId) -> None:
        with self._lock:
            manifest = self._require(index_id)
            record = manifest.record
            if record.status is not IndexStatus.ready or record.purpose is not IndexPurpose.serving:
                raise activation_refused(index_id)
            for other_id, other in list(self._manifests.items()):
                if other.record.is_serving_active and other_id != index_id:
                    self._manifests[other_id] = _with_record(other, is_serving_active=False)
            self._manifests[index_id] = _with_record(manifest, is_serving_active=True)

    def enqueue(self, index_id: IndexId, chunk_ids: Sequence[UUID]) -> int:
        with self._lock:
            self._require(index_id)
            entries = self._entries.setdefault(index_id, {})
            created = 0
            for chunk_id in dict.fromkeys(chunk_ids):
                if chunk_id in entries:
                    continue
                entries[chunk_id] = ChunkIndexEntry(
                    index_id=index_id,
                    chunk_id=chunk_id,
                    point_id=chunk_id,
                    status=ChunkIndexStatus.pending,
                    attempts=0,
                    error_code=None,
                    indexed_at=None,
                )
                created += 1
            return created

    def entries(
        self,
        index_id: IndexId,
        *,
        statuses: Sequence[ChunkIndexStatus] | None = None,
        chunk_ids: Sequence[UUID] | None = None,
    ) -> list[ChunkIndexEntry]:
        with self._lock:
            rows = list(self._entries.get(index_id, {}).values())
        wanted = set(chunk_ids) if chunk_ids is not None else None
        allowed = set(statuses) if statuses is not None else None
        return sorted(
            (
                row
                for row in rows
                if (wanted is None or row.chunk_id in wanted)
                and (allowed is None or row.status in allowed)
            ),
            key=lambda row: str(row.chunk_id),
        )

    def record_results(self, index_id: IndexId, results: Sequence[EntryResult]) -> None:
        with self._lock:
            entries = self._entries.setdefault(index_id, {})
            for result in results:
                current = entries.get(result.chunk_id)
                if current is None:
                    raise _not_ready(
                        "entry_missing", "A chunk index entry is missing.", index_id=index_id
                    )
                entries[result.chunk_id] = current.model_copy(
                    update={
                        "status": result.status,
                        "error_code": result.error_code,
                        "indexed_at": result.indexed_at,
                        "attempts": current.attempts + 1,
                    }
                )

    def status_counts(
        self, index_id: IndexId, *, chunk_ids: Sequence[UUID] | None = None
    ) -> dict[ChunkIndexStatus, int]:
        counts = dict.fromkeys(ChunkIndexStatus, 0)
        for row in self.entries(index_id, chunk_ids=chunk_ids):
            counts[row.status] += 1
        return counts

    def corpus_readiness(self, index_id: IndexId) -> CorpusReadinessCounts | None:
        manifest = self.get_manifest(index_id)
        if manifest is None or manifest.record.corpus_manifest_id is None:
            return None
        corpus_id = manifest.record.corpus_manifest_id
        with self._lock:
            documents = self._corpus.get(corpus_id)
            entries = self._entries.get(index_id, {})
            if not documents:  # PostgreSQL: no counted document, no row
                return None
            upserted = {
                chunk for chunk, row in entries.items() if row.status is ChunkIndexStatus.upserted
            }
        not_ready = sorted(
            (artifact for artifact, chunks in documents.items() if not chunks & upserted), key=str
        )
        return CorpusReadinessCounts(
            corpus_manifest_id=corpus_id,
            verified_documents=len(documents),
            retrieval_ready_documents=len(documents) - len(not_ready),
            not_ready=not_ready,
        )

    def _require(self, index_id: IndexId) -> IndexManifest:
        manifest = self._manifests.get(index_id)
        if manifest is None:
            raise _not_ready("index_unknown", "The index does not exist.", index_id=index_id)
        return manifest


# --- PostgreSQL ------------------------------------------------------------------------------

_MANIFEST_COLUMNS = (
    "index_id, qdrant_collection, purpose, chunker_id, corpus_manifest_id, embedding_model_id, "
    "embedding_dim, embedding_canary_hash, distance, lexical_mode, lexical_config, "
    "payload_schema_version, qdrant_server_version, status, is_serving_active, point_count, "
    "corpus_documents_total, corpus_documents_ready, coverage_measured_at, created_at, ready_at, "
    "retired_at, dense_config"
)
_INSERT_MANIFEST = text(
    "INSERT INTO cii.index_manifest (" + _MANIFEST_COLUMNS + ") VALUES ("
    ":index_id, :qdrant_collection, :purpose, :chunker_id, :corpus_manifest_id, "
    ":embedding_model_id, :embedding_dim, :embedding_canary_hash, :distance, :lexical_mode, "
    "CAST(:lexical_config AS jsonb), :payload_schema_version, :qdrant_server_version, :status, "
    ":is_serving_active, :point_count, :corpus_documents_total, :corpus_documents_ready, "
    ":coverage_measured_at, :created_at, :ready_at, :retired_at, CAST(:dense_config AS jsonb)) "
    "ON CONFLICT (index_id) DO NOTHING"
)
_SELECT_MANIFEST = text(
    "SELECT " + _MANIFEST_COLUMNS + " FROM cii.index_manifest WHERE index_id = :index_id"
)
_SELECT_SERVING = text(
    "SELECT " + _MANIFEST_COLUMNS + " FROM cii.index_manifest WHERE is_serving_active"
)
_SELECT_ALL = text("SELECT " + _MANIFEST_COLUMNS + " FROM cii.index_manifest ORDER BY index_id")
_SELECT_COLLECTION_OWNER = text(
    "SELECT index_id FROM cii.index_manifest WHERE qdrant_collection = :collection"
)
_SET_STATUS = text(
    "UPDATE cii.index_manifest SET status = :status, "
    "ready_at = COALESCE(:ready_at, ready_at), retired_at = COALESCE(:retired_at, retired_at), "
    "is_serving_active = CASE WHEN :status = 'ready' THEN is_serving_active ELSE false END "
    "WHERE index_id = :index_id"
)
_SET_VERIFICATION = text(
    "UPDATE cii.index_manifest SET point_count = :point_count, "
    "corpus_documents_total = :total, corpus_documents_ready = :ready, "
    "coverage_measured_at = :measured_at WHERE index_id = :index_id"
)
_DEACTIVATE_OTHERS = text(
    "UPDATE cii.index_manifest SET is_serving_active = false "
    "WHERE is_serving_active AND index_id <> :index_id"
)
_ACTIVATE = text(
    "UPDATE cii.index_manifest SET is_serving_active = true "
    "WHERE index_id = :index_id AND status = 'ready' AND purpose = 'serving'"
)
_ENQUEUE = text(
    "INSERT INTO cii.chunk_index_entry (index_id, chunk_id, point_id, status, attempts) "
    "SELECT :index_id, chunk, chunk, 'pending', 0 FROM unnest(CAST(:chunk_ids AS uuid[])) AS chunk "
    "ON CONFLICT (index_id, chunk_id) DO NOTHING"
)
_ENTRY_COLUMNS = "index_id, chunk_id, point_id, status, attempts, error_code, indexed_at"
_SELECT_ENTRIES = text(
    "SELECT " + _ENTRY_COLUMNS + " FROM cii.chunk_index_entry WHERE index_id = :index_id "
    "AND (CAST(:statuses AS text[]) IS NULL OR status = ANY(CAST(:statuses AS text[]))) "
    "AND (CAST(:chunk_ids AS uuid[]) IS NULL OR chunk_id = ANY(CAST(:chunk_ids AS uuid[]))) "
    "ORDER BY chunk_id::text"
)
_RECORD_RESULT = text(
    "UPDATE cii.chunk_index_entry SET status = :status, error_code = :error_code, "
    "indexed_at = :indexed_at, attempts = attempts + 1 "
    "WHERE index_id = :index_id AND chunk_id = :chunk_id"
)
_STATUS_COUNTS = text(
    "SELECT status, count(*) FROM cii.chunk_index_entry WHERE index_id = :index_id "
    "AND (CAST(:chunk_ids AS uuid[]) IS NULL OR chunk_id = ANY(CAST(:chunk_ids AS uuid[]))) "
    "GROUP BY status"
)
# G §6.5, the predicate of the sealed view ``v_corpus_retrieval_readiness``, evaluated on the base
# tables: migration 0013 grants that view to the UI role only, not to ``cii_worker``.
_READINESS = text(
    "SELECT im.corpus_manifest_id, cd.artifact_id, EXISTS ("
    " SELECT 1 FROM cii.document_chunk c JOIN cii.chunk_index_entry e"
    " ON e.chunk_id = c.chunk_id AND e.index_id = im.index_id AND e.status = 'upserted'"
    " WHERE c.source_artifact_id = cd.artifact_id AND c.chunker_id = im.chunker_id"
    " AND c.status = 'active') AS ready "
    "FROM cii.index_manifest im "
    "JOIN cii.corpus_document cd ON cd.corpus_manifest_id = im.corpus_manifest_id AND cd.counted "
    "WHERE im.index_id = :index_id ORDER BY cd.artifact_id::text"
)


def _json(value: Any) -> Any:
    return value if not isinstance(value, str) else json.loads(value)


def _manifest_from_row(row: Row[Any]) -> IndexManifest:
    data = dict(row._mapping)
    dense = DenseConfig.model_validate(_json(data.pop("dense_config")))
    data["lexical_config"] = _json(data["lexical_config"])
    data["embedding_canary_hash"] = str(data["embedding_canary_hash"]).strip()
    record = IndexManifestRecord.model_validate(data)
    return IndexManifest(record=record, dense_config=dense)


def _entry_from_row(row: Row[Any]) -> ChunkIndexEntry:
    return ChunkIndexEntry.model_validate(dict(row._mapping))


def _uuid_array(values: Sequence[UUID] | None) -> list[str] | None:
    return None if values is None else [str(value) for value in dict.fromkeys(values)]


class PostgresIndexRepository:
    """``IndexRepository`` on ``cii.index_manifest`` / ``cii.chunk_index_entry``."""

    def __init__(self, db: TransactionalDatabase) -> None:
        self._db = db

    def insert_manifest(self, manifest: IndexManifest) -> bool:
        record = manifest.record.model_dump(mode="json")
        params = {
            **record,
            "corpus_manifest_id": manifest.record.corpus_manifest_id,
            "created_at": manifest.record.created_at,
            "ready_at": manifest.record.ready_at,
            "retired_at": manifest.record.retired_at,
            "coverage_measured_at": manifest.record.coverage_measured_at,
            "lexical_config": json.dumps(record["lexical_config"], sort_keys=True),
            "dense_config": json.dumps(
                manifest.dense_config.model_dump(mode="json"), sort_keys=True
            ),
        }
        with self._db.transaction() as connection:
            owner = connection.execute(
                _SELECT_COLLECTION_OWNER, {"collection": manifest.collection}
            ).first()
            if owner is not None and owner[0] != manifest.index_id:
                raise _not_ready(
                    "collection_name_taken", "Another index already uses this Qdrant collection."
                )
            inserted = connection.execute(_INSERT_MANIFEST, params).rowcount
        return bool(inserted)

    def get_manifest(self, index_id: IndexId) -> IndexManifest | None:
        with self._db.transaction() as connection:
            row = connection.execute(_SELECT_MANIFEST, {"index_id": index_id}).first()
        return _manifest_from_row(row) if row is not None else None

    def serving_manifest(self) -> IndexManifest | None:
        with self._db.transaction() as connection:
            row = connection.execute(_SELECT_SERVING).first()
        return _manifest_from_row(row) if row is not None else None

    def list_manifests(self, *, include_retired: bool = False) -> list[IndexManifest]:
        with self._db.transaction() as connection:
            rows = connection.execute(_SELECT_ALL).all()
        manifests = [_manifest_from_row(row) for row in rows]
        return [
            m for m in manifests if include_retired or m.record.status is not IndexStatus.retired
        ]

    def set_status(
        self,
        index_id: IndexId,
        status: IndexStatus,
        *,
        ready_at: datetime | None = None,
        retired_at: datetime | None = None,
    ) -> None:
        with self._db.transaction() as connection:
            updated = connection.execute(
                _SET_STATUS,
                {
                    "index_id": index_id,
                    "status": status.value,
                    "ready_at": ready_at,
                    "retired_at": retired_at,
                },
            ).rowcount
        if not updated:
            raise _not_ready("index_unknown", "The index does not exist.", index_id=index_id)

    def set_verification(
        self,
        index_id: IndexId,
        *,
        point_count: int,
        corpus_documents_total: int | None,
        corpus_documents_ready: int | None,
        measured_at: datetime,
    ) -> None:
        with self._db.transaction() as connection:
            updated = connection.execute(
                _SET_VERIFICATION,
                {
                    "index_id": index_id,
                    "point_count": point_count,
                    "total": corpus_documents_total,
                    "ready": corpus_documents_ready,
                    "measured_at": measured_at,
                },
            ).rowcount
        if not updated:
            raise _not_ready("index_unknown", "The index does not exist.", index_id=index_id)

    def activate(self, index_id: IndexId) -> None:
        refused: IndexingError | None = None
        with self._db.transaction() as connection:
            exists = connection.execute(_SELECT_MANIFEST, {"index_id": index_id}).first()
            if exists is None:
                refused = _not_ready(
                    "index_unknown", "The index does not exist.", index_id=index_id
                )
            else:
                connection.execute(_DEACTIVATE_OTHERS, {"index_id": index_id})
                if connection.execute(_ACTIVATE, {"index_id": index_id}).rowcount != 1:
                    refused = activation_refused(index_id)
            if refused is not None:
                raise refused  # rolls the deactivation back with the transaction

    def enqueue(self, index_id: IndexId, chunk_ids: Sequence[UUID]) -> int:
        if not chunk_ids:
            return 0
        with self._db.transaction() as connection:
            if connection.execute(_SELECT_MANIFEST, {"index_id": index_id}).first() is None:
                raise _not_ready("index_unknown", "The index does not exist.", index_id=index_id)
            created = connection.execute(
                _ENQUEUE, {"index_id": index_id, "chunk_ids": _uuid_array(chunk_ids)}
            ).rowcount
        return int(created)

    def entries(
        self,
        index_id: IndexId,
        *,
        statuses: Sequence[ChunkIndexStatus] | None = None,
        chunk_ids: Sequence[UUID] | None = None,
    ) -> list[ChunkIndexEntry]:
        params = {
            "index_id": index_id,
            "statuses": None if statuses is None else [status.value for status in statuses],
            "chunk_ids": _uuid_array(chunk_ids),
        }
        with self._db.transaction() as connection:
            rows = connection.execute(_SELECT_ENTRIES, params).all()
        return [_entry_from_row(row) for row in rows]

    def record_results(self, index_id: IndexId, results: Sequence[EntryResult]) -> None:
        if not results:
            return
        missing: IndexingError | None = None
        with self._db.transaction() as connection:
            for result in results:
                updated = connection.execute(
                    _RECORD_RESULT,
                    {
                        "index_id": index_id,
                        "chunk_id": result.chunk_id,
                        "status": result.status.value,
                        "error_code": result.error_code,
                        "indexed_at": result.indexed_at,
                    },
                ).rowcount
                if updated != 1:
                    missing = _not_ready(
                        "entry_missing", "A chunk index entry is missing.", index_id=index_id
                    )
                    break
            if missing is not None:
                raise missing

    def status_counts(
        self, index_id: IndexId, *, chunk_ids: Sequence[UUID] | None = None
    ) -> dict[ChunkIndexStatus, int]:
        counts = dict.fromkeys(ChunkIndexStatus, 0)
        with self._db.transaction() as connection:
            rows = connection.execute(
                _STATUS_COUNTS, {"index_id": index_id, "chunk_ids": _uuid_array(chunk_ids)}
            ).all()
        for status, count in rows:
            counts[ChunkIndexStatus(status)] = int(count)
        return counts

    def corpus_readiness(self, index_id: IndexId) -> CorpusReadinessCounts | None:
        with self._db.transaction() as connection:
            rows = connection.execute(_READINESS, {"index_id": index_id}).all()
        if not rows:
            return None
        not_ready = [row[1] for row in rows if not row[2]]
        return CorpusReadinessCounts(
            corpus_manifest_id=rows[0][0],
            verified_documents=len(rows),
            retrieval_ready_documents=len(rows) - len(not_ready),
            not_ready=not_ready,
        )


__all__ = [
    "InMemoryIndexRepository",
    "IndexRepository",
    "PostgresIndexRepository",
    "activation_refused",
]
