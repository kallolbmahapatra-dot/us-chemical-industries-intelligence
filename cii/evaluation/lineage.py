"""Lineage acceptance checks LIN-01 and LIN-03 (N §4; G §6.5, §8, §9.4; H §4.4).

LIN-01 — citation lineage (``CitationLineageAuditor``)
    For each sampled answer citation: ``answer_evidence`` → chunk → section → normalized artifact →
    original artifact → primary storage object → SHA-256 **recomputed** from the stored bytes →
    equals the recorded digest → the citation's SEC URL equals the URL built from
    ``filing.archive_cik`` (``cii.sec.urls``, the only URL builder), and that archive CIK is one of
    the filing's header filers. N requires 100 % of 20 random citations to pass. The audit is
    read-only: it reads the stored object through the object store and decodes it itself instead
    of calling ``ArtifactRegistry.verify`` / ``open_bytes``, which record a verification time or
    quarantine the artifact on a mismatch (G §8).

LIN-03 — index rebuild (``compare_index_rebuild``)
    A Qdrant index rebuilt from storage + PostgreSQL into a new collection must hold the same
    point IDs (point = chunk, AMB-08 D04) and give the same top-10 results for the dev subset
    (deterministic retrieval). The comparison is storage-agnostic: it takes the upserted point IDs
    of each index, a collection read-back and the retriever.

Neither check fabricates data. On synthetic fixtures their results are harness evidence; on the
frozen corpus they are the M3/M6 acceptance evidence.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import BinaryIO, Protocol
from uuid import UUID

from cii.agents.models import AnswerEvidenceRecord
from cii.contracts.documents import Chunk, DocumentSection
from cii.contracts.enums import ArtifactClass, ArtifactType, EvidenceKind
from cii.contracts.errors import CIIError
from cii.contracts.filing import Filing, SourceArtifact
from cii.contracts.retrieval import RetrievalRequest, RetrievalResult
from cii.platform.objectstore.codec import original_sha256

LIN01_SAMPLE_SIZE = 20  # N §4 LIN-01
LIN03_TOP_K = 10  # N §4 LIN-03


class _Documents(Protocol):
    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]: ...

    def sections_for_normalized(self, normalized_artifact_id: UUID) -> list[DocumentSection]: ...


class _Artifacts(Protocol):
    def get(self, artifact_id: UUID) -> SourceArtifact: ...


class _Objects(Protocol):
    def get(self, key: str) -> BinaryIO: ...


class _Filings(Protocol):
    def get_filing(self, ref: UUID | str) -> Filing: ...


class _Urls(Protocol):
    def document(self, cik: str, accession: str, document_name: str) -> str: ...


@dataclass(frozen=True, slots=True)
class LineageCheck:
    name: str
    passed: bool


@dataclass(frozen=True, slots=True)
class CitationLineage:
    query_run_id: UUID
    evidence_label: str
    checks: tuple[LineageCheck, ...]

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(check.passed for check in self.checks)

    def failures(self) -> list[str]:
        return [check.name for check in self.checks if not check.passed]


def cited_chunk_evidence(records: Sequence[AnswerEvidenceRecord]) -> list[AnswerEvidenceRecord]:
    """The answer citations LIN-01 samples from: cited chunk evidence."""
    return [
        record
        for record in records
        if record.is_cited and record.evidence_kind is EvidenceKind.chunk
    ]


def sample_citations(
    records: Sequence[AnswerEvidenceRecord], *, size: int = LIN01_SAMPLE_SIZE, seed: int = 0
) -> list[AnswerEvidenceRecord]:
    """A seeded random sample of ``size`` citations (all of them when fewer exist)."""
    cited = sorted(
        cited_chunk_evidence(records), key=lambda r: (str(r.query_run_id), r.evidence_label)
    )
    if len(cited) <= size:
        return cited
    return random.Random(seed).sample(cited, size)


def _without_fragment(url: str | None) -> str | None:
    return None if url is None else url.split("#", 1)[0]


class CitationLineageAuditor:
    """LIN-01 over the production stores (documents, artifact registry, filing registry)."""

    def __init__(
        self,
        *,
        documents: _Documents,
        artifacts: _Artifacts,
        objects: _Objects,
        filings: _Filings,
        urls: _Urls,
    ) -> None:
        self._documents = documents
        self._artifacts = artifacts
        self._objects = objects
        self._filings = filings
        self._urls = urls

    def _artifact(self, artifact_id: UUID) -> SourceArtifact | None:
        try:
            return self._artifacts.get(artifact_id)
        except CIIError:
            return None

    def _stored_sha256(self, artifact: SourceArtifact) -> str | None:
        location = artifact.primary_location
        if location is None:
            return None
        try:
            stream = self._objects.get(location.object_key)
            try:
                stored = stream.read()
            finally:
                stream.close()
            return original_sha256(stored, location.codec)
        except CIIError:
            return None

    def audit(self, record: AnswerEvidenceRecord) -> CitationLineage:
        checks: list[LineageCheck] = []

        def check(name: str, passed: bool) -> bool:
            checks.append(LineageCheck(name, passed))
            return passed

        def done() -> CitationLineage:
            return CitationLineage(record.query_run_id, record.evidence_label, tuple(checks))

        if not check(
            "cited_chunk_evidence",
            record.is_cited and record.evidence_kind is EvidenceKind.chunk and record.chunk_id is not None,
        ):
            return done()
        assert record.chunk_id is not None
        found = self._documents.get_chunks([record.chunk_id])
        if not check("chunk", len(found) == 1 and found[0].chunk_id == record.chunk_id):
            return done()
        chunk = found[0]
        sections = {
            section.section_id: section
            for section in self._documents.sections_for_normalized(chunk.normalized_artifact_id)
        }
        section = sections.get(chunk.section_id)
        check(
            "section",
            section is not None
            and section.filing_id == chunk.filing_id
            and (record.section_code is None or section.section_code == record.section_code),
        )
        normalized = self._artifact(chunk.normalized_artifact_id)
        check(
            "normalized_artifact",
            normalized is not None
            and normalized.artifact_type is ArtifactType.normalized_document
            and normalized.derived_from_artifact_id == chunk.source_artifact_id,
        )
        original = self._artifact(chunk.source_artifact_id)
        if not check(
            "original_artifact",
            original is not None
            and original.artifact_class is ArtifactClass.original
            and original.filing_id == chunk.filing_id
            and (record.filing_id is None or record.filing_id == chunk.filing_id),
        ):
            return done()
        assert original is not None
        if not check("primary_storage_object", original.primary_location is not None):
            return done()
        check("sha256_recomputed", self._stored_sha256(original) == original.sha256)
        try:
            filing: Filing | None = self._filings.get_filing(chunk.filing_id)
        except CIIError:
            filing = None
        if not check("filing", filing is not None):
            return done()
        assert filing is not None
        archive_cik = filing.archive_cik
        check(
            "archive_cik_is_header_filer",
            archive_cik is not None and archive_cik in {filer.cik for filer in filing.header_filers},
        )
        expected: str | None = None
        if archive_cik is not None and original.document_name:
            expected = self._urls.document(
                archive_cik, filing.accession_number, original.document_name
            )
        check(
            "sec_url_from_archive_cik",
            expected is not None
            and _without_fragment(record.sec_document_url) == expected
            and record.accession_number == filing.accession_number,
        )
        return done()

    def audit_all(self, records: Sequence[AnswerEvidenceRecord]) -> list[CitationLineage]:
        return [self.audit(record) for record in records]


# --- LIN-03 ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RebuildComparison:
    original_index_id: str
    rebuilt_index_id: str
    missing_points: tuple[UUID, ...]  # in the original, not in the rebuild
    extra_points: tuple[UUID, ...]  # in the rebuild, not in the original
    collection_mismatches: tuple[str, ...]  # index ids whose collection read-back differs
    queries_compared: int
    differing_queries: tuple[str, ...]  # case ids whose top-10 differ

    @property
    def passed(self) -> bool:
        return (
            not self.missing_points
            and not self.extra_points
            and not self.collection_mismatches
            and self.queries_compared > 0
            and not self.differing_queries
        )


def _top(result: RetrievalResult, k: int) -> list[tuple[UUID, UUID]]:
    ordered = sorted(result.items, key=lambda item: item.scores.final_rank)[:k]
    return [(item.chunk_id, item.point_id) for item in ordered]


def compare_index_rebuild(
    *,
    original_index_id: str,
    rebuilt_index_id: str,
    upserted_points: Callable[[str], set[UUID]],
    collection_points: Callable[[str, Sequence[UUID]], set[UUID]],
    retrieve: Callable[[RetrievalRequest], RetrievalResult],
    dev_queries: Mapping[str, RetrievalRequest],
    top_k: int = LIN03_TOP_K,
) -> RebuildComparison:
    """N §4 LIN-03: same point IDs and the same top-``k`` results for every dev query.

    ``upserted_points(index_id)`` are the points the index manifest records as upserted;
    ``collection_points(index_id, ids)`` are those of ``ids`` present in the index's collection.
    Each dev query is run against both indexes with the request's ``index_id`` replaced.
    """
    if original_index_id == rebuilt_index_id:
        raise ValueError("LIN-03 compares two different indexes")
    original = upserted_points(original_index_id)
    rebuilt = upserted_points(rebuilt_index_id)
    mismatches: list[str] = []
    for index_id, points in ((original_index_id, original), (rebuilt_index_id, rebuilt)):
        if collection_points(index_id, sorted(points, key=str)) != points:
            mismatches.append(index_id)
    differing: list[str] = []
    for case_id, request in sorted(dev_queries.items()):
        before = retrieve(request.model_copy(update={"index_id": original_index_id}))
        after = retrieve(request.model_copy(update={"index_id": rebuilt_index_id}))
        if _top(before, top_k) != _top(after, top_k):
            differing.append(case_id)
    return RebuildComparison(
        original_index_id=original_index_id,
        rebuilt_index_id=rebuilt_index_id,
        missing_points=tuple(sorted(original - rebuilt, key=str)),
        extra_points=tuple(sorted(rebuilt - original, key=str)),
        collection_mismatches=tuple(mismatches),
        queries_compared=len(dev_queries),
        differing_queries=tuple(differing),
    )


__all__ = [
    "LIN01_SAMPLE_SIZE",
    "LIN03_TOP_K",
    "CitationLineage",
    "CitationLineageAuditor",
    "LineageCheck",
    "RebuildComparison",
    "cited_chunk_evidence",
    "compare_index_rebuild",
    "sample_citations",
]
