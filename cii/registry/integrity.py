"""Storage integrity check (G §8 "Verification", §9.2; job type ``integrity_check``).

``IntegrityService.run`` re-verifies stored original artifacts with ``ArtifactRegistry.verify``:
each blob is read back from the object store, decoded and re-hashed, and the digest is compared
with the registry's SHA-256. ``verify`` itself records the outcome on the registry (a good copy
gets ``checksum_verified_at``; a mismatch or a missing object quarantines the artifact).

Scope (``IntegrityCheckPayload.corpus_manifest_id``):

* a corpus manifest id: the original documents of that corpus (``corpus_document``);
* ``None``: the corpus of the serving index; when no index serves yet (no frozen corpus exists
  before M5/M6), every original artifact that is not ``deleted``.

Reporting is safe and auditable: one ``ingestion_event`` (stage ``integrity``) per failed
artifact with its error code, and one summary event with counts. No event carries object keys,
storage URIs or file contents. A run that finds a mismatch or a missing object ends the job
``failed`` (non-retryable, ``STORE_HASH_MISMATCH`` / ``STORE_NOT_FOUND``) so the failure shows on
the status page; a run with only transient read failures ends retryable.

Not done here: the SEC header re-fetch of G §9.2(a) (detecting post-acceptance corrections). It
needs SEC egress, which stays behind its owner gate, and G marks its scheduling as deferred.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import text

from cii.contracts.enums import ErrorCode, EventStage, EventType
from cii.contracts.errors import StorageError
from cii.contracts.filing import ArtifactVerification
from cii.platform.db import TransactionalDatabase
from cii.platform.jobs.events import JobEvent, JobEventLog
from cii.registry.repo import InMemoryArtifactStore

MAX_FAILURE_EVENTS: Final = 200  # bound the audit trail of one run; the summary keeps the totals


@runtime_checkable
class IntegrityScopeSource(Protocol):
    def corpus_artifact_ids(self, corpus_manifest_id: UUID) -> list[UUID] | None:
        """Original artifacts of a corpus, or ``None`` when the manifest does not exist."""
        ...

    def original_artifact_ids(self) -> list[UUID]:
        """Every original artifact that is not deleted."""
        ...


@runtime_checkable
class ArtifactVerifier(Protocol):
    def verify(self, artifact_id: UUID) -> ArtifactVerification: ...


_MANIFEST_EXISTS = text("SELECT 1 FROM cii.corpus_manifest WHERE corpus_manifest_id = :id")
_CORPUS_ARTIFACTS = text(
    "SELECT DISTINCT artifact_id FROM cii.corpus_document WHERE corpus_manifest_id = :id "
    "ORDER BY artifact_id"
)
_ORIGINALS = text(
    "SELECT artifact_id FROM cii.source_artifact "
    "WHERE artifact_class = 'original' AND status <> 'deleted' ORDER BY artifact_id"
)


class PostgresIntegrityScope:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def __repr__(self) -> str:
        return "PostgresIntegrityScope()"

    def corpus_artifact_ids(self, corpus_manifest_id: UUID) -> list[UUID] | None:
        with self._database.transaction() as connection:
            if connection.execute(_MANIFEST_EXISTS, {"id": corpus_manifest_id}).first() is None:
                return None
            rows = connection.execute(_CORPUS_ARTIFACTS, {"id": corpus_manifest_id}).scalars()
            return [UUID(str(value)) for value in rows]

    def original_artifact_ids(self) -> list[UUID]:
        with self._database.transaction() as connection:
            return [UUID(str(value)) for value in connection.execute(_ORIGINALS).scalars()]


class InMemoryIntegrityScope:
    """Development scope: no corpus manifests exist in memory; originals come from the store."""

    def __init__(self, store: InMemoryArtifactStore) -> None:
        self._store = store

    def corpus_artifact_ids(self, corpus_manifest_id: UUID) -> list[UUID] | None:
        return None

    def original_artifact_ids(self) -> list[UUID]:
        return self._store.original_artifact_ids()


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    scope: str  # 'corpus' | 'serving_corpus' | 'all_originals'
    corpus_manifest_id: UUID | None
    checked: int
    verified: int
    hash_mismatch: tuple[UUID, ...]
    missing: tuple[UUID, ...]
    unreadable: tuple[UUID, ...]

    @property
    def ok(self) -> bool:
        return not (self.hash_mismatch or self.missing or self.unreadable)


def _unknown_corpus() -> StorageError:
    return StorageError(
        ErrorCode.STORE_NOT_FOUND,
        retryable=False,
        user_message="The corpus to verify does not exist.",
        details={"component": "integrity_check", "failure": "unknown_corpus"},
    )


class IntegrityService:
    def __init__(
        self,
        verifier: ArtifactVerifier,
        scope: IntegrityScopeSource,
        events: JobEventLog,
        *,
        serving_corpus: Callable[[], UUID | None] = lambda: None,
    ) -> None:
        self._verifier = verifier
        self._scope = scope
        self._events = events
        self._serving_corpus = serving_corpus

    def _resolve(self, corpus_manifest_id: UUID | None) -> tuple[str, UUID | None, list[UUID]]:
        if corpus_manifest_id is not None:
            ids = self._scope.corpus_artifact_ids(corpus_manifest_id)
            if ids is None:
                raise _unknown_corpus()
            return "corpus", corpus_manifest_id, ids
        serving = self._serving_corpus()
        if serving is not None:
            ids = self._scope.corpus_artifact_ids(serving)
            if ids is not None:
                return "serving_corpus", serving, ids
        return "all_originals", None, self._scope.original_artifact_ids()

    def run(self, corpus_manifest_id: UUID | None, *, job_id: UUID | None = None) -> IntegrityReport:
        scope, corpus, artifact_ids = self._resolve(corpus_manifest_id)
        mismatch: list[UUID] = []
        missing: list[UUID] = []
        unreadable: list[UUID] = []
        verified = 0
        for artifact_id in artifact_ids:
            result = self._verifier.verify(artifact_id)
            if result.ok:
                verified += 1
                continue
            bucket = {
                ErrorCode.STORE_HASH_MISMATCH: mismatch,
                ErrorCode.STORE_NOT_FOUND: missing,
            }.get(result.error_code or ErrorCode.STORE_READ_FAILED, unreadable)
            bucket.append(artifact_id)
            if len(mismatch) + len(missing) + len(unreadable) <= MAX_FAILURE_EVENTS:
                self._events.record(
                    JobEvent(
                        stage=EventStage.integrity,
                        event_type=EventType.failed,
                        job_id=job_id,
                        artifact_id=artifact_id,
                        error_code=result.error_code,
                        retryable=result.error_code is ErrorCode.STORE_READ_FAILED,
                        message="The stored artifact failed verification.",
                        details={"scope": scope},
                    )
                )
        report = IntegrityReport(
            scope=scope,
            corpus_manifest_id=corpus,
            checked=len(artifact_ids),
            verified=verified,
            hash_mismatch=tuple(mismatch),
            missing=tuple(missing),
            unreadable=tuple(unreadable),
        )
        self._events.record(
            JobEvent(
                stage=EventStage.integrity,
                event_type=EventType.succeeded if report.ok else EventType.warning,
                job_id=job_id,
                message=(
                    f"Integrity check: {report.verified} of {report.checked} artifacts verified."
                ),
                details={
                    "scope": scope,
                    "corpus_manifest_id": str(corpus) if corpus else None,
                    "checked": report.checked,
                    "verified": report.verified,
                    "hash_mismatch": len(mismatch),
                    "missing": len(missing),
                    "unreadable": len(unreadable),
                },
            )
        )
        if mismatch or missing:
            raise StorageError(
                ErrorCode.STORE_HASH_MISMATCH if mismatch else ErrorCode.STORE_NOT_FOUND,
                retryable=False,
                user_message=(
                    f"The integrity check found {len(mismatch) + len(missing)} stored artifacts "
                    "that failed verification; they are quarantined."
                ),
                details={
                    "component": "integrity_check",
                    "hash_mismatch": len(mismatch),
                    "missing": len(missing),
                },
            )
        if unreadable:
            raise StorageError(
                ErrorCode.STORE_READ_FAILED,
                retryable=True,
                user_message="The integrity check could not read every stored artifact.",
                details={"component": "integrity_check", "unreadable": len(unreadable)},
            )
        return report


__all__ = [
    "MAX_FAILURE_EVENTS",
    "ArtifactVerifier",
    "InMemoryIntegrityScope",
    "IntegrityReport",
    "IntegrityScopeSource",
    "IntegrityService",
    "PostgresIntegrityScope",
]
