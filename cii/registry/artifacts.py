"""``ArtifactRegistryService``: ``ArtifactRegistry`` over the ``ObjectStore`` port (F §2.4; G §8-§10).

Put protocol (G §8), atomic from the registry's point of view:

1. SHA-256 of the original (decoded) bytes; for a ``SecDownload`` the staging file is re-hashed
   and must match the download's recorded digest and size;
2. key ``blobs/sha256/{sha[0:2]}/{sha}`` (+ ``.gz``), codec from the content type (gzip for
   text, JSON, XML, HTML); ``head(key)``: absent → encode and ``put`` (the store never
   overwrites); present → its stored size must equal the size recorded by every existing
   location of that key (else ``STORE_HASH_MISMATCH``); a present blob that no location records
   (an orphan of a crash between steps 2 and 3) is re-hashed before it is adopted;
3. one transaction inserts ``source_artifact`` — or finds the existing one by its deterministic
   identity: ``(sec_source_url, sha256)`` for originals, ``(parent, type, producer name, version,
   config hash)`` for derived artifacts (conventions §2.2 ids) — and its primary
   ``storage_location`` (``permanent_source`` for originals, ``rebuildable_derived`` for derived);
4. the staging file of a ``SecDownload`` is deleted.

Revisions (G §9.2): a re-download of an Archive resource (document, exhibit, header, index,
XBRL instance) whose bytes differ for the same URL becomes ``revision + 1`` with
``supersedes_artifact_id``; the previous revision is marked ``superseded``. API JSON snapshots
(submissions, pages, Company Facts, bulk extracts) change routinely and are not revisions.

Reads: ``open_bytes`` returns the decompressed original; with ``verify=True`` (and always in
``verify``) the SHA-256 is recomputed; a mismatch marks the artifact ``quarantined`` and raises /
reports ``STORE_HASH_MISMATCH``. A missing object marks the location ``missing``.

Write gate (ADR-0017): with ``writes_authorized=False`` (``Settings.object_store_writes_authorized``)
every registration is refused with ``StorageError(STORE_WRITE_FAILED, failure=writes_not_authorized)``
before the object store or the database is touched. Reads and verification stay available.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO
from uuid import UUID, uuid4

from cii.contracts.base import JsonScalar
from cii.contracts.enums import (
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    RetentionClass,
    StorageCodec,
    StorageLocationStatus,
    StorageProvider,
)
from cii.contracts.errors import StorageError
from cii.contracts.filing import (
    ArtifactLineage,
    ArtifactVerification,
    FilingLineage,
    HttpProvenance,
    ProducerProvenance,
    SourceArtifact,
    StorageLocation,
)
from cii.contracts.ids import (
    derived_artifact_id,
    original_artifact_id,
    parentless_derived_artifact_id,
)
from cii.contracts.sec_payloads import SecDownload
from cii.platform.clock import Clock
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.codec import (
    DEFAULT_MAX_DECOMPRESSED_BYTES,
    codec_for_content_type,
    decode_from_storage,
    encode_for_storage,
    original_sha256,
)
from cii.platform.objectstore.keys import content_address_key
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.registry.repo import ArtifactStore, ArtifactUnit

REVISIONED_TYPES = frozenset(
    {
        ArtifactType.primary_document,
        ArtifactType.exhibit,
        ArtifactType.filing_header,
        ArtifactType.filing_index_json,
        ArtifactType.xbrl_instance,
    }
)
_ORIGINAL_TYPES = REVISIONED_TYPES | {
    ArtifactType.submissions_json,
    ArtifactType.submissions_page_json,
    ArtifactType.companyfacts_json,
    ArtifactType.bulk_candidate_extract,
}
_PARENT_REQUIRED = frozenset(
    {
        ArtifactType.normalized_document,
        ArtifactType.section_manifest,
        ArtifactType.chunk_set,
        ArtifactType.xbrl_fact_extract,
    }
)
_FALLBACK_MIME = "application/octet-stream"
_READ_CHUNK = 1024 * 1024


def _error(code: ErrorCode, failure: str, message: str, *, retryable: bool = False) -> StorageError:
    details: dict[str, JsonScalar] = {"component": "artifact_registry", "failure": failure}
    return StorageError(code, retryable=retryable, user_message=message, details=details)


def _mime(content_type: str | None) -> str:
    if not content_type:
        return _FALLBACK_MIME
    media = content_type.split(";", 1)[0].strip().lower()
    return media or _FALLBACK_MIME


class ArtifactRegistryService:
    """``ArtifactRegistry`` (F §2.4). See the module docstring for the guarantees."""

    def __init__(
        self,
        store: ArtifactStore,
        object_store: ObjectStore,
        *,
        filings: FilingRegistry,
        clock: Clock,
        provider: StorageProvider,
        bucket: str,
        writes_authorized: bool,
        max_artifact_bytes: int = 256 * 1024 * 1024,
        max_original_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    ) -> None:
        if not bucket or max_artifact_bytes <= 0 or max_original_bytes <= 0:
            raise ValueError("bucket and size limits must be set")
        self._store = store
        self._objects = object_store
        self._filings = filings
        self._clock = clock
        self._provider = provider
        self._bucket = bucket
        self._writes_authorized = writes_authorized is True
        self._max_artifact_bytes = max_artifact_bytes
        self._max_original_bytes = max_original_bytes

    def __repr__(self) -> str:
        return (
            f"ArtifactRegistryService(provider={self._provider.value!r}, "
            f"writes_authorized={self._writes_authorized!r})"
        )

    # --- registration -----------------------------------------------------------------------

    def _require_writes(self) -> None:
        if not self._writes_authorized:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED,
                "writes_not_authorized",
                "Object storage writes are not authorized for this deployment.",
            )

    def _read_file(self, path: Path) -> bytes:
        data: bytes | None = None
        try:
            with path.open("rb") as handle:
                data = handle.read(self._max_artifact_bytes + 1)
        except OSError:
            data = None
        if data is None:
            raise _error(
                ErrorCode.STORE_READ_FAILED, "source_unreadable", "The artifact source is unreadable."
            )
        if len(data) > self._max_artifact_bytes:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED, "artifact_too_large", "The artifact is too large."
            )
        return data

    def register_original(
        self,
        dl: SecDownload,
        *,
        artifact_type: ArtifactType,
        filing_id: UUID | None,
        issuer_id: UUID | None,
        document_name: str | None,
        sec_document_type: str | None,
    ) -> SourceArtifact:
        self._require_writes()
        content = self._read_file(dl.staging_path)
        if len(content) != dl.byte_size or hashlib.sha256(content).hexdigest() != dl.sha256:
            raise _error(
                ErrorCode.STORE_HASH_MISMATCH,
                "staging_hash_mismatch",
                "The staged download does not match its recorded digest.",
            )
        provenance = HttpProvenance(
            sec_source_url=dl.url,
            retrieved_at=dl.retrieved_at,
            http_status=dl.http_status,
            etag=dl.etag,
            last_modified=dl.last_modified,
            content_type=dl.content_type,
        )
        artifact = self._register_original(
            content,
            provenance=provenance,
            artifact_type=artifact_type,
            filing_id=filing_id,
            issuer_id=issuer_id,
            document_name=document_name,
            sec_document_type=sec_document_type,
        )
        dl.staging_path.unlink(missing_ok=True)  # G §8 step 4
        return artifact

    def register_original_bytes(
        self,
        content: bytes,
        *,
        provenance: HttpProvenance,
        artifact_type: ArtifactType,
        issuer_id: UUID | None,
        document_name: str,
    ) -> SourceArtifact:
        self._require_writes()
        if len(content) > self._max_artifact_bytes:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED, "artifact_too_large", "The artifact is too large."
            )
        return self._register_original(
            bytes(content),
            provenance=provenance,
            artifact_type=artifact_type,
            filing_id=None,
            issuer_id=issuer_id,
            document_name=document_name,
            sec_document_type=None,
        )

    def _register_original(
        self,
        content: bytes,
        *,
        provenance: HttpProvenance,
        artifact_type: ArtifactType,
        filing_id: UUID | None,
        issuer_id: UUID | None,
        document_name: str | None,
        sec_document_type: str | None,
    ) -> SourceArtifact:
        if artifact_type not in _ORIGINAL_TYPES:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED,
                "not_an_original_type",
                "The artifact type is not an original SEC artifact.",
            )
        sha = hashlib.sha256(content).hexdigest()
        artifact_id = original_artifact_id(provenance.sec_source_url, sha)
        mime = _mime(provenance.content_type)
        existing = self._existing_with_location(artifact_id)
        if existing is not None:
            return existing
        key, codec, stored_size = self._put(content, sha, mime)
        with self._store.unit() as unit:
            if unit.get(artifact_id) is None:
                revision, supersedes = 1, None
                previous = (
                    unit.latest_original_for_url(provenance.sec_source_url)
                    if artifact_type in REVISIONED_TYPES
                    else None
                )
                if previous is not None:
                    revision, supersedes = previous.revision + 1, previous.artifact_id
                    unit.set_status(previous.artifact_id, ArtifactStatus.superseded)
                unit.insert(
                    SourceArtifact(
                        artifact_id=artifact_id,
                        artifact_class=ArtifactClass.original,
                        artifact_type=artifact_type,
                        filing_id=filing_id,
                        issuer_id=issuer_id,
                        document_name=document_name,
                        sec_document_type=sec_document_type,
                        http=provenance,
                        producer=None,
                        derived_from_artifact_id=None,
                        mime_type=mime,
                        byte_size=len(content),
                        sha256=sha,
                        revision=revision,
                        supersedes_artifact_id=supersedes,
                        status=ArtifactStatus.stored,
                        primary_location=None,
                    )
                )
            self._ensure_location(
                unit, artifact_id, key, codec, stored_size, RetentionClass.permanent_source
            )
            return self._with_location(unit, artifact_id)

    def register_derived(
        self,
        src: Path | bytes,
        *,
        artifact_type: ArtifactType,
        derived_from: UUID | None,
        producer: ProducerProvenance,
        mime_type: str,
        filing_id: UUID | None = None,
        issuer_id: UUID | None = None,
    ) -> SourceArtifact:
        self._require_writes()
        if artifact_type in _ORIGINAL_TYPES:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED,
                "not_a_derived_type",
                "The artifact type is not a derived artifact.",
            )
        if artifact_type in _PARENT_REQUIRED and derived_from is None:
            raise _error(
                ErrorCode.STORE_WRITE_FAILED,
                "derived_parent_required",
                "This derived artifact type needs the artifact it was derived from.",
            )
        if isinstance(src, bytes | bytearray):
            content = bytes(src)
            if len(content) > self._max_artifact_bytes:
                raise _error(
                    ErrorCode.STORE_WRITE_FAILED, "artifact_too_large", "The artifact is too large."
                )
        else:
            content = self._read_file(Path(src))
        sha = hashlib.sha256(content).hexdigest()
        if derived_from is not None:
            artifact_id = derived_artifact_id(
                derived_from,
                artifact_type.value,
                producer.producer_name,
                producer.producer_version,
                producer.producer_config_hash,
            )
        else:
            artifact_id = parentless_derived_artifact_id(artifact_type.value, sha)
        existing = self._existing_with_location(artifact_id)
        if existing is not None:
            return existing  # idempotent by (parent, type, producer, version, config hash)
        mime = _mime(mime_type)
        key, codec, stored_size = self._put(content, sha, mime)
        with self._store.unit() as unit:
            if derived_from is not None and unit.get(derived_from) is None:
                raise _error(
                    ErrorCode.STORE_NOT_FOUND,
                    "parent_artifact_not_found",
                    "The artifact this one was derived from is not registered.",
                )
            if unit.get(artifact_id) is None:
                unit.insert(
                    SourceArtifact(
                        artifact_id=artifact_id,
                        artifact_class=ArtifactClass.derived,
                        artifact_type=artifact_type,
                        filing_id=filing_id,
                        issuer_id=issuer_id,
                        document_name=None,
                        sec_document_type=None,
                        http=None,
                        producer=producer,
                        derived_from_artifact_id=derived_from,
                        mime_type=mime,
                        byte_size=len(content),
                        sha256=sha,
                        revision=1,
                        supersedes_artifact_id=None,
                        status=ArtifactStatus.stored,
                        primary_location=None,
                    )
                )
            self._ensure_location(
                unit, artifact_id, key, codec, stored_size, RetentionClass.rebuildable_derived
            )
            return self._with_location(unit, artifact_id)

    def _existing_with_location(self, artifact_id: UUID) -> SourceArtifact | None:
        with self._store.unit() as unit:
            artifact = unit.get(artifact_id)
            location = unit.primary_location(artifact_id) if artifact is not None else None
        if artifact is None or location is None:
            return None
        return artifact.model_copy(update={"primary_location": location})

    def _put(self, content: bytes, sha: str, mime: str) -> tuple[str, StorageCodec, int]:
        """G §8 step 2: store the blob unless it exists; never overwrite."""
        codec = codec_for_content_type(mime)
        key = content_address_key(sha, codec)
        meta = self._objects.head(key)
        if meta is None:
            result = self._objects.put(
                key, io.BytesIO(encode_for_storage(content, codec)), content_type=mime, codec=codec
            )
            return key, codec, result.stored_byte_size
        with self._store.unit() as unit:
            recorded = unit.locations_for_key(self._provider, self._bucket, key)
        sizes = {loc.stored_byte_size for loc in recorded if loc.stored_byte_size is not None}
        if sizes and sizes != {meta.stored_byte_size}:
            raise _error(
                ErrorCode.STORE_HASH_MISMATCH,
                "stored_size_mismatch",
                "The stored object does not match its recorded size.",
            )
        if not recorded:  # an orphan blob: adopt it only after re-hashing it
            stored = self._objects.get(key).read()
            digest = original_sha256(stored, codec, max_original_bytes=self._max_original_bytes)
            if digest != sha:
                raise _error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    "orphan_hash_mismatch",
                    "The stored object does not match its content address.",
                )
        return key, codec, meta.stored_byte_size

    def _ensure_location(
        self,
        unit: ArtifactUnit,
        artifact_id: UUID,
        key: str,
        codec: StorageCodec,
        stored_size: int,
        retention: RetentionClass,
    ) -> None:
        if unit.primary_location(artifact_id) is not None:
            return
        unit.insert_location(
            StorageLocation(
                location_id=uuid4(),
                artifact_id=artifact_id,
                provider=self._provider,
                bucket=self._bucket,
                object_key=key,
                storage_uri=f"{self._provider.value}://{self._bucket}/{key}",
                codec=codec,
                stored_byte_size=stored_size,
                is_primary=True,
                retention_class=retention,
                status="active",
                checksum_verified_at=None,
            )
        )

    def _with_location(self, unit: ArtifactUnit, artifact_id: UUID) -> SourceArtifact:
        artifact = unit.get(artifact_id)
        if artifact is None:
            raise _error(ErrorCode.STORE_NOT_FOUND, "artifact_not_found", "Artifact not found.")
        return artifact.model_copy(update={"primary_location": unit.primary_location(artifact_id)})

    # --- reads ------------------------------------------------------------------------------

    def get(self, artifact_id: UUID) -> SourceArtifact:
        with self._store.unit() as unit:
            return self._with_location(unit, artifact_id)

    def find(
        self, *, filing_id: UUID, artifact_type: ArtifactType | None = None
    ) -> list[SourceArtifact]:
        with self._store.unit() as unit:
            rows = unit.for_filing(filing_id, artifact_type)
            return [
                row.model_copy(update={"primary_location": unit.primary_location(row.artifact_id)})
                for row in rows
            ]

    def _quarantine(self, artifact_id: UUID) -> None:
        with self._store.unit() as unit:
            unit.set_status(artifact_id, ArtifactStatus.quarantined)

    def _stored_bytes(self, location: StorageLocation) -> bytes:
        stream = self._objects.get(location.object_key)
        try:
            return stream.read()
        finally:
            stream.close()

    def open_bytes(self, artifact_id: UUID, *, verify: bool = False) -> BinaryIO:
        artifact = self.get(artifact_id)
        location = artifact.primary_location
        if location is None:
            raise _error(
                ErrorCode.STORE_NOT_FOUND, "no_primary_location", "The artifact has no stored copy."
            )
        stored = self._stored_bytes(location)
        failure: StorageError | None = None
        original = b""
        try:
            original = decode_from_storage(
                stored, location.codec, max_decompressed_bytes=self._max_original_bytes
            )
        except StorageError as exc:
            failure = exc
        if failure is None and verify and hashlib.sha256(original).hexdigest() != artifact.sha256:
            failure = _error(
                ErrorCode.STORE_HASH_MISMATCH,
                "content_hash_mismatch",
                "The stored object does not match its recorded digest.",
            )
        if failure is not None:
            if failure.code is ErrorCode.STORE_HASH_MISMATCH:
                self._quarantine(artifact_id)
            raise failure
        return io.BytesIO(original)

    def verify(self, artifact_id: UUID) -> ArtifactVerification:
        artifact = self.get(artifact_id)
        location = artifact.primary_location
        now = self._clock.now()

        def failed(code: ErrorCode, actual: str | None) -> ArtifactVerification:
            return ArtifactVerification(
                artifact_id=artifact_id,
                location_id=location.location_id if location else None,
                expected_sha256=artifact.sha256,
                actual_sha256=actual,
                ok=False,
                verified_at=now,
                error_code=code,
            )

        if location is None:
            return failed(ErrorCode.STORE_NOT_FOUND, None)
        read_error: StorageError | None = None
        stored = b""
        try:
            stored = self._stored_bytes(location)
        except StorageError as exc:
            read_error = exc
        if read_error is not None:
            if read_error.code is ErrorCode.STORE_NOT_FOUND:
                with self._store.unit() as unit:
                    unit.set_location_status(location.location_id, StorageLocationStatus.missing)
                    unit.set_status(artifact_id, ArtifactStatus.quarantined)
                return failed(ErrorCode.STORE_NOT_FOUND, None)
            return failed(ErrorCode.STORE_READ_FAILED, None)
        digest_error: StorageError | None = None
        actual: str | None = None
        try:
            actual = original_sha256(
                stored, location.codec, max_original_bytes=self._max_original_bytes
            )
        except StorageError as exc:
            digest_error = exc
        if digest_error is not None or actual != artifact.sha256:
            if digest_error is not None and digest_error.code is ErrorCode.STORE_READ_FAILED:
                return failed(ErrorCode.STORE_READ_FAILED, None)
            self._quarantine(artifact_id)
            return failed(ErrorCode.STORE_HASH_MISMATCH, actual)
        with self._store.unit() as unit:
            unit.mark_location_verified(location.location_id, now)
            if artifact.status in (ArtifactStatus.registered, ArtifactStatus.stored):
                unit.set_status(artifact_id, ArtifactStatus.verified)
        return ArtifactVerification(
            artifact_id=artifact_id,
            location_id=location.location_id,
            expected_sha256=artifact.sha256,
            actual_sha256=actual,
            ok=True,
            verified_at=now,
            error_code=None,
        )

    def lineage(self, filing_id: UUID) -> FilingLineage:
        filing = self._filings.get_filing(filing_id)
        artifacts = self.find(filing_id=filing_id)
        with self._store.unit() as unit:
            counts = unit.derived_row_counts([a.artifact_id for a in artifacts])
        return FilingLineage(
            filing=filing,
            artifacts=[
                ArtifactLineage(
                    artifact=artifact,
                    section_count=counts.get(artifact.artifact_id, (0, 0))[0],
                    chunk_count=counts.get(artifact.artifact_id, (0, 0))[1],
                )
                for artifact in artifacts
            ],
        )


if TYPE_CHECKING:  # static proof that the service satisfies the Protocol of api.py
    _registry: type[ArtifactRegistry] = ArtifactRegistryService

__all__ = ["REVISIONED_TYPES", "ArtifactRegistryService"]
