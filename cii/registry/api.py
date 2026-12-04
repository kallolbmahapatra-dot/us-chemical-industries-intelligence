"""Public interface of ``cii.registry`` (F §2.4): filing registry, artifact registry, corpus.

The registry never calls SEC and never overwrites an object key. It owns ``filing``,
``filing_issuer``, ``filing_header_filer``, ``source_artifact``, ``storage_location``,
``corpus_manifest`` and ``corpus_document`` (F §1).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import BinaryIO, Protocol, runtime_checkable
from uuid import UUID

from cii.contracts.enums import ArtifactType, PipelineStage, StageStatus
from cii.contracts.errors import CIIError
from cii.contracts.filing import (
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    ArtifactVerification,
    CorpusCounts,
    CorpusManifestRecord,
    CorpusPlan,
    CorpusSelectionRules,
    Filing,
    FilingLineage,
    FilingQuery,
    FilingUpsertSummary,
    HttpProvenance,
    ProcessingVersions,
    ProducerProvenance,
    SourceArtifact,
)
from cii.contracts.ids import CIK, Accession
from cii.contracts.sec_payloads import FilingDocumentList, SecDownload, SubmissionsDoc

# Additive (backend phase): the pure G §2.1 selection, re-exported so that ``cii.ingestion`` can
# run the archive-CIK contract through this public interface. ``ArchiveProbeResult`` and
# ``ArchiveSelection`` are contract candidates for ``cii.contracts.filing``.
from cii.registry.archive import (
    ArchiveProbeResult,
    ArchiveSelection,
    normalize_candidate_cik,
    plan_archive_candidates,
    select_archive_cik,
)


@runtime_checkable
class FilingRegistry(Protocol):
    def upsert_filings_from_submissions(
        self,
        issuer_id: UUID,
        cik: CIK,
        doc: SubmissionsDoc,
        snapshot_artifact_id: UUID,
        *,
        tracked_forms: set[str],
    ) -> FilingUpsertSummary: ...

    def get_filing(self, ref: UUID | Accession) -> Filing: ...

    def list_filings(self, q: FilingQuery) -> list[Filing]: ...

    def set_stage_status(
        self,
        filing_id: UUID,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None: ...

    def archive_candidates(self, filing_id: UUID) -> ArchiveCandidatePlan:
        """G §2.1, rule ``archive_candidates@2.0.0``: a pure function of the submitter CIK, the
        SET of linked CIKs and the known-non-filer flag; database row order never matters."""
        ...

    def record_archive_resolution(
        self, filing_id: UUID, res: ArchiveCikResolution, header: FilingDocumentList | None
    ) -> Filing: ...


@runtime_checkable
class ArtifactRegistry(Protocol):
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
        """Idempotent. Stores the bytes (G §8 put protocol) and registers artifact + location."""
        ...

    def register_original_bytes(
        self,
        content: bytes,
        *,
        provenance: HttpProvenance,
        artifact_type: ArtifactType,
        issuer_id: UUID | None,
        document_name: str,
    ) -> SourceArtifact: ...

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
        """Idempotent by (parent, type, producer name, version, config hash)."""
        ...

    def get(self, artifact_id: UUID) -> SourceArtifact: ...

    def find(
        self, *, filing_id: UUID, artifact_type: ArtifactType | None = None
    ) -> list[SourceArtifact]: ...

    def open_bytes(self, artifact_id: UUID, *, verify: bool = False) -> BinaryIO:
        """Decompressed original bytes."""
        ...

    def verify(self, artifact_id: UUID) -> ArtifactVerification: ...

    def lineage(self, filing_id: UUID) -> FilingLineage: ...


@runtime_checkable
class CorpusService(Protocol):
    def plan(
        self,
        rules: CorpusSelectionRules,
        *,
        header_lists: Mapping[Accession, FilingDocumentList] | None = None,
    ) -> CorpusPlan: ...

    def create_manifest(self, plan: CorpusPlan, *, name: str, version: str) -> UUID: ...

    def recount(self, corpus_manifest_id: UUID) -> CorpusCounts: ...

    def freeze(self, corpus_manifest_id: UUID, *, frozen_by: str) -> CorpusManifestRecord: ...


@runtime_checkable
class FilingIssuerLinks(Protocol):
    """Read side used by indexing and retrieval for co-registrant attribution (H §4.3)."""

    def issuer_ids_for(self, filing_ids: Sequence[UUID]) -> dict[UUID, list[UUID]]: ...


@runtime_checkable
class FilingAccessionLookup(Protocol):
    """Read side used by the Company Facts projection to link facts to registered filings."""

    def filing_ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]: ...


__all__ = [
    "ArchiveProbeResult",
    "ArchiveSelection",
    "ArtifactRegistry",
    "CorpusService",
    "FilingAccessionLookup",
    "FilingIssuerLinks",
    "FilingRegistry",
    "normalize_candidate_cik",
    "plan_archive_candidates",
    "select_archive_cik",
]
