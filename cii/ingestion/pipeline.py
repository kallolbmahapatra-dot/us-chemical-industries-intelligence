"""Filing ingestion pipeline (G §7; G §2.1; F §2.3; H §1-§2; D.2 sequence).

``IngestionPipelineService`` implements ``IngestionPipeline`` and ``ChunkingService``.

Stages of ``ingest_filing`` (G §7.1), each with ``FilingRegistry.set_stage_status`` and
``ingestion_event`` rows (``started``/``succeeded``/``failed``/``warning``/``skipped``; fixed,
redacted messages and scalar details):

* fetch - resolve the archive CIK (G §2.1; the accepted probe is the ``filing_header``
  artifact), select documents (G §7.2: primary = header document whose TYPE equals the form;
  EX-99 for 8-Ks reporting a selected exhibit item), download them from the VERIFIED archive CIK
  only, ``register_original``.
* parse - normalize (H §1.1) -> ``normalized_document``; sectionize (H §1.2-§1.3) ->
  ``section_manifest`` + ``document_section`` rows; 10-K: EX-13 is fetched and parsed only when
  Item 7 or 8 is flagged ``incorporated_by_reference``. chunk (part of ``parse_status``): one
  ``chunk_set`` per normalized document and chunker + ``document_chunk`` rows; duplicate texts
  within an issuer point at the earliest-filed occurrence (G §10).
* validate - the G §7.3 gates; warnings do not fail the stage, hard gates do.

Failure handling (G §7.4): a retryable ``CIIError`` puts the stage back to ``pending`` with the
error and is re-raised so the job framework re-queues; a terminal error sets the stage
``failed`` and the outcome carries its code; the second terminal failure of the same stage with
the same code quarantines the filing when a ``FilingQuarantine`` collaborator is wired. A failed
exhibit is a warning (partial success); a failed primary document fails the stage.

Resumability: every step first looks for its own result (stored original by URL, derived
artifact by its deterministic id, sections by normalized artifact, chunks by normalized artifact
and chunker) and skips what exists, so a re-run after a crash at any point repeats no completed
SEC download or registration and never overwrites an artifact. One exception, reported: when
the archive CIK was verified in an earlier run and the document list is needed again (exhibit
selection), the header page is requested once more under the verified CIK, because the stored
header cannot be re-parsed outside ``cii.sec``.

Never done here: Qdrant writes, metric arithmetic, Archive URLs from an unverified CIK.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import NoReturn
from uuid import UUID

from cii.contracts.availability import DownloadTest
from cii.contracts.base import JsonScalar
from cii.contracts.documents import (
    Chunk,
    ChunkSetSummary,
    DocumentSection,
    IngestOptions,
    IngestOutcome,
)
from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactStatus,
    ArtifactType,
    Confidence,
    DownloadTestStatus,
    ErrorCode,
    EventStage,
    EventType,
    FormFamily,
    PipelineStage,
    StageStatus,
)
from cii.contracts.errors import CIIError, SecError
from cii.contracts.filing import (
    ArchiveCikResolution,
    Filing,
    PrimaryDocumentRef,
    ProcessingVersions,
    ProducerProvenance,
    SourceArtifact,
)
from cii.contracts.ids import canonical_json, derived_artifact_id, section_id_for, sha256_hex
from cii.contracts.sec_payloads import FilingDocumentList
from cii.ingestion.archive import ArchiveResolver, header_document_name, http_status_of, issuer_for
from cii.ingestion.chunking import (
    CHUNKER_PRODUCER_NAME,
    chunk_producer_config_hash,
    chunk_set_bytes,
    draft_chunks,
    estimate_tokens,
    hard_cap_tokens,
    issuer_names,
    materialize,
)
from cii.ingestion.errors import parse_error, storage_error, unknown_chunker
from cii.ingestion.html_normalizer import NORMALIZER_NAME, NORMALIZER_VERSION, HtmlNormalizer
from cii.ingestion.models import (
    ChunkContext,
    ChunkerConfig,
    DisseminationWindow,
    DocumentRole,
    FilingQuarantine,
    IngestionConfig,
    NormalizedDocument,
    SectioningResult,
    StoredArchiveResolutionReader,
    WeekdayDisseminationWindow,
)
from cii.ingestion.quality import QualityReport, evaluate_quality
from cii.ingestion.repo import DocumentRepository
from cii.ingestion.sectioners import SECTIONER_NAME, sectionize
from cii.ingestion.sectioners.common import FLAG_INCORPORATED_BY_REFERENCE
from cii.platform.clock import Clock
from cii.platform.jobs.events import JobEvent, JobEventLog
from cii.registry.api import ArtifactRegistry, FilingRegistry
from cii.sec.api import SecClient, SecUrls

JSONL_MIME = "application/x-ndjson"
INGESTIBLE_FAMILIES = frozenset({FormFamily.form_10k, FormFamily.form_10q, FormFamily.form_8k})
_EX99_RE = re.compile(r"^EX-99(\.[0-9]+)?$")
_EX13_RE = re.compile(r"^EX-13$")
_UNUSABLE = frozenset(
    {
        ArtifactStatus.failed,
        ArtifactStatus.quarantined,
        ArtifactStatus.superseded,
        ArtifactStatus.deleted,
    }
)
_SMOKE_MIN_ITEMS = {FormFamily.form_10k: 3, FormFamily.form_10q: 2}


class _StageAbort(Exception):
    """A terminal stage failure already recorded; ends ``ingest_filing`` with an outcome."""

    def __init__(self, error: CIIError) -> None:
        super().__init__(error.code.value)
        self.error = error


@dataclass(frozen=True)
class _Original:
    artifact: SourceArtifact
    role: DocumentRole


@dataclass
class _Parsed:
    source_artifact_id: UUID
    role: DocumentRole
    normalized_artifact_id: UUID
    sections: list[DocumentSection]
    doc: NormalizedDocument | None = None
    result: SectioningResult | None = None


@dataclass
class _Run:
    initial: Filing  # the filing as it was when the call started
    filing: Filing  # refreshed after resolution
    header: FilingDocumentList | None = None
    header_artifact: SourceArtifact | None = None
    originals: list[_Original] = field(default_factory=list)
    parsed: list[_Parsed] = field(default_factory=list)
    chunk_sets: dict[str, list[UUID]] = field(default_factory=dict)
    chunk_counts: dict[str, int] = field(default_factory=dict)

    @property
    def filing_id(self) -> UUID:
        return self.initial.filing_id


class IngestionPipelineService:
    """``IngestionPipeline`` + ``ChunkingService`` (see the module docstring)."""

    def __init__(
        self,
        *,
        sec: SecClient,
        urls: SecUrls,
        filings: FilingRegistry,
        artifacts: ArtifactRegistry,
        documents: DocumentRepository,
        events: JobEventLog,
        clock: Clock,
        config: IngestionConfig,
        quarantine: FilingQuarantine | None = None,
        stored_resolutions: StoredArchiveResolutionReader | None = None,
        dissemination: DisseminationWindow | None = None,
    ) -> None:
        self._sec = sec
        self._urls = urls
        self._filings = filings
        self._artifacts = artifacts
        self._documents = documents
        self._events = events
        self._clock = clock
        self._config = config
        self._quarantine = quarantine
        self._parser_version = config.parser_version or NORMALIZER_VERSION
        self._normalizer = HtmlNormalizer(
            version=self._parser_version, max_input_bytes=config.max_document_bytes
        )
        self._resolver = ArchiveResolver(
            sec=sec,
            urls=urls,
            filings=filings,
            artifacts=artifacts,
            events=events,
            clock=clock,
            dissemination=dissemination or WeekdayDisseminationWindow(),
            stored_resolutions=stored_resolutions,
        )

    @property
    def parser_version(self) -> str:
        return self._parser_version

    # === IngestionPipeline ===============================================================

    def resolve_archive_cik(self, filing_id: UUID) -> ArchiveCikResolution:
        attempt = self._resolver.resolve(filing_id)
        if attempt.resolution.status is ArchiveCikStatus.failed and attempt.error is not None:
            self._filings.set_stage_status(
                filing_id, PipelineStage.fetch, StageStatus.failed, error=attempt.error
            )
        return attempt.resolution

    def ingest_filing(
        self, filing_id: UUID, *, options: IngestOptions | None = None
    ) -> IngestOutcome:
        options = options or (
            IngestOptions(chunker_ids=list(self._config.default_chunker_ids))
            if self._config.default_chunker_ids
            else IngestOptions()
        )
        chunkers = self._chunkers(options.chunker_ids)
        patterns = _patterns(options.exhibit_type_patterns)
        filing = self._filings.get_filing(filing_id)
        run = _Run(initial=filing, filing=filing)
        reason = self._quarantine.quarantine_reason(filing_id) if self._quarantine else None
        if reason is not None:
            self._event(
                run,
                EventStage.fetch,
                EventType.skipped,
                "The filing is quarantined.",
                error_code=reason,
            )
            return self._outcome(run, reason)
        if filing.form_family not in INGESTIBLE_FAMILIES:
            self._filings.set_stage_status(filing_id, PipelineStage.fetch, StageStatus.skipped)
            self._event(
                run,
                EventStage.fetch,
                EventType.skipped,
                "No documents are ingested for this form family.",
                form_family=filing.form_family.value,
            )
            return self._outcome(run, None)
        try:
            self._fetch_stage(run, options, patterns)
            self._parse_stage(run, options, patterns, chunkers, force=False)
            self._validate_stage(run, chunkers, force=False)
        except _StageAbort as abort:
            return self._outcome(run, abort.error.code)
        return self._outcome(run, None)

    def fetch_and_smoke_test(self, filing_id: UUID) -> DownloadTest:
        filing = self._filings.get_filing(filing_id)
        run = _Run(initial=filing, filing=filing)
        attempt = self._resolver.resolve(filing_id)
        resolution = attempt.resolution
        if resolution.status is not ArchiveCikStatus.verified:
            if not resolution.probes:
                raise attempt.error or _unresolved_error(retryable=False)
            last = resolution.probes[-1]
            return DownloadTest(
                accession_number=filing.accession_number,
                url=self._urls.filing_index_headers(last.cik, filing.accession_number),
                outcome=DownloadTestStatus.failed,
                http_status=last.http_status,
                artifact_id=None,
                smoke_sections_found=None,
                error_code=resolution.error_code,
            )
        self._after_resolution(run, attempt.header, attempt.header_artifact)
        archive_cik = run.filing.archive_cik
        assert archive_cik is not None
        name = self._primary_name(run)
        url = self._urls.document(archive_cik, filing.accession_number, name)
        original: _Original | None = None
        failure: CIIError | None = None
        try:
            original = self._download(
                run,
                name,
                ArtifactType.primary_document,
                filing.form,
                DocumentRole.primary,
                force=False,
            )
        except CIIError as error:
            failure = error
        if original is None:
            assert failure is not None
            return DownloadTest(
                accession_number=filing.accession_number,
                url=url,
                outcome=DownloadTestStatus.failed,
                http_status=http_status_of(failure),
                artifact_id=None,
                smoke_sections_found=None,
                error_code=failure.code,
            )
        http_status = original.artifact.http.http_status if original.artifact.http else None
        result: SectioningResult | None = None
        try:
            doc = self._normalize(original.artifact)
            result = sectionize(
                doc,
                form_family=filing.form_family,
                role=DocumentRole.primary,
                expected_items=filing.items,
            )
        except CIIError as error:
            failure = error
        if result is None:
            assert failure is not None
            self._event(
                run,
                EventStage.parse,
                EventType.failed,
                "The parse smoke test failed.",
                error_code=failure.code,
                artifact_id=original.artifact.artifact_id,
            )
            return DownloadTest(
                accession_number=filing.accession_number,
                url=url,
                outcome=DownloadTestStatus.partial,
                http_status=http_status,
                artifact_id=original.artifact.artifact_id,
                smoke_sections_found=0,
                error_code=failure.code,
            )
        found = len(set(result.items_found))
        needed = _SMOKE_MIN_ITEMS.get(filing.form_family, 1)
        passed = found >= needed and result.confidence in (Confidence.medium, Confidence.high)
        self._event(
            run,
            EventStage.parse,
            EventType.succeeded if passed else EventType.warning,
            "The parse smoke test ran.",
            artifact_id=original.artifact.artifact_id,
            sections_found=found,
            confidence=result.confidence.value,
        )
        return DownloadTest(
            accession_number=filing.accession_number,
            url=url,
            outcome=DownloadTestStatus.ok if passed else DownloadTestStatus.partial,
            http_status=http_status,
            artifact_id=original.artifact.artifact_id,
            smoke_sections_found=found,
            error_code=None if passed else ErrorCode.PARSE_SECTION_LOW_CONFIDENCE,
        )

    def fetch_primary(self, filing_id: UUID) -> PrimaryDocumentRef:
        filing = self._filings.get_filing(filing_id)
        run = _Run(initial=filing, filing=filing)
        attempt = self._resolver.resolve(filing_id)
        if attempt.resolution.status is not ArchiveCikStatus.verified:
            raise attempt.error or _unresolved_error(retryable=False)
        self._after_resolution(run, attempt.header, attempt.header_artifact)
        header = self._header(run)
        name = self._primary_name(run)
        original = self._download(
            run, name, ArtifactType.primary_document, filing.form, DocumentRole.primary, force=False
        )
        normalized, _doc = self._normalized(run, original)
        return PrimaryDocumentRef(
            filing_id=filing_id,
            header=header,
            original_artifact_id=original.artifact.artifact_id,
            normalized_artifact_id=normalized,
        )

    def reparse(self, filing_id: UUID, *, parser_version: str) -> IngestOutcome:
        if parser_version != self._parser_version:
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "The requested parser version is not the installed parser version.",
                reason="parser_version_not_installed",
            )
        filing = self._filings.get_filing(filing_id)
        run = _Run(initial=filing, filing=filing)
        run.originals = self._stored_originals(run)
        if not any(original.role is DocumentRole.primary for original in run.originals):
            raise storage_error(
                ErrorCode.STORE_NOT_FOUND,
                "The filing has no stored primary document to re-parse.",
                reason="originals_missing",
            )
        chunker_ids = [
            c for c in filing.processing_versions.chunkers if self._config.chunking.get(c)
        ]
        chunkers = self._chunkers(chunker_ids or IngestOptions().chunker_ids)
        options = IngestOptions(chunker_ids=[c.chunker_id for c in chunkers])
        patterns = _patterns(options.exhibit_type_patterns)
        try:
            self._parse_stage(run, options, patterns, chunkers, force=True)
            keep = {parsed.normalized_artifact_id for parsed in run.parsed}
            sections, chunks = self._documents.supersede(filing_id, keep_normalized_ids=keep)
            self._event(
                run,
                EventStage.parse,
                EventType.succeeded,
                "Older sections and chunks were superseded.",
                superseded_sections=sections,
                superseded_chunks=chunks,
            )
            self._validate_stage(run, chunkers, force=True)
        except _StageAbort as abort:
            return self._outcome(run, abort.error.code)
        return self._outcome(run, None)

    # === ChunkingService ====================================================================

    def chunk_filing(self, filing_id: UUID, chunker_id: str) -> ChunkSetSummary:
        (chunker,) = self._chunkers([chunker_id])
        filing = self._filings.get_filing(filing_id)
        run = _Run(initial=filing, filing=filing)
        for parsed in self._parsed_from_repository(run):
            self._chunk_document(run, parsed, chunker)
        if filing.stage_status.parse is StageStatus.succeeded:
            versions = filing.processing_versions
            if chunker_id not in versions.chunkers:
                self._filings.set_stage_status(
                    filing_id,
                    PipelineStage.parse,
                    StageStatus.succeeded,
                    versions=versions.model_copy(
                        update={"chunkers": [*versions.chunkers, chunker_id]}
                    ),
                )
        return ChunkSetSummary(
            filing_id=filing_id,
            chunker_id=chunker_id,
            chunk_set_artifact_ids=run.chunk_sets.get(chunker_id, []),
            chunk_count=run.chunk_counts.get(chunker_id, 0),
        )

    # === fetch stage ======================================================================

    def _fetch_stage(
        self, run: _Run, options: IngestOptions, patterns: list[re.Pattern[str]]
    ) -> None:
        filing = run.initial
        if (
            filing.stage_status.fetch is StageStatus.succeeded
            and filing.archive_cik is not None
            and not options.force_refetch
        ):
            stored = self._stored_originals(run)
            if any(original.role is DocumentRole.primary for original in stored):
                run.originals = stored
                run.header_artifact = self._resolver.stored_header_artifact(filing)
                self._event(
                    run,
                    EventStage.fetch,
                    EventType.skipped,
                    "The fetch stage already succeeded.",
                    documents=len(stored),
                )
                return
        self._set(run, PipelineStage.fetch, StageStatus.running)
        self._event(run, EventStage.fetch, EventType.started, "The fetch stage started.")
        try:
            attempt = self._resolver.resolve(run.filing_id)
        except CIIError as error:
            self._stage_error(run, PipelineStage.fetch, EventStage.fetch, error)
        if attempt.resolution.status is not ArchiveCikStatus.verified:
            unresolved = attempt.error or _unresolved_error(
                retryable=attempt.resolution.status is ArchiveCikStatus.unresolved
            )
            self._stage_error(run, PipelineStage.fetch, EventStage.fetch, unresolved)
        try:
            self._after_resolution(run, attempt.header, attempt.header_artifact)
            name = self._primary_name(run)
            run.originals = [
                self._download(
                    run,
                    name,
                    ArtifactType.primary_document,
                    run.filing.form,
                    DocumentRole.primary,
                    force=options.force_refetch,
                )
            ]
            if run.filing.form_family is FormFamily.form_8k and set(run.filing.items) & set(
                self._config.ex99_items
            ):
                run.originals.extend(
                    self._fetch_exhibits(
                        run, DocumentRole.exhibit_99, patterns, options.force_refetch
                    )
                )
        except CIIError as error:
            self._stage_error(run, PipelineStage.fetch, EventStage.fetch, error)
        self._set(run, PipelineStage.fetch, StageStatus.succeeded)
        self._event(
            run,
            EventStage.fetch,
            EventType.succeeded,
            "The fetch stage succeeded.",
            documents=len(run.originals),
        )

    def _after_resolution(
        self, run: _Run, header: FilingDocumentList | None, header_artifact: SourceArtifact | None
    ) -> None:
        run.filing = self._filings.get_filing(run.filing_id)
        run.header = header
        run.header_artifact = header_artifact or self._resolver.stored_header_artifact(run.filing)

    def _header(self, run: _Run) -> FilingDocumentList:
        """The document list; requested again under the VERIFIED archive CIK when not in hand."""
        if run.header is not None:
            return run.header
        archive_cik = run.filing.archive_cik
        if archive_cik is None:
            raise _unresolved_error(retryable=False)
        parsed = self._sec.get_filing_document_list(archive_cik, run.filing.accession_number)
        if parsed.parsed.accession_number != run.filing.accession_number:
            raise SecError(
                ErrorCode.SEC_ARCHIVE_HEADER_MISMATCH,
                retryable=False,
                user_message="The SEC filing header does not match the filing.",
                details={"component": "ingestion"},
            )
        run.header_artifact = self._artifacts.register_original(
            parsed.download,
            artifact_type=ArtifactType.filing_header,
            filing_id=run.filing_id,
            issuer_id=issuer_for(run.filing, archive_cik),
            document_name=header_document_name(run.filing.accession_number),
            sec_document_type=None,
        )
        run.header = parsed.parsed
        return run.header

    def _primary_name(self, run: _Run) -> str:
        """G §7.2: the header document whose SEC TYPE equals the form; else submissions' name."""
        if run.header is not None:
            typed = sorted(
                (d for d in run.header.documents if d.sec_document_type.strip() == run.filing.form),
                key=lambda d: d.sequence,
            )
            if typed:
                return typed[0].file_name
        if run.filing.primary_document:
            return run.filing.primary_document
        header = self._header(run)
        typed = sorted(
            (d for d in header.documents if d.sec_document_type.strip() == run.filing.form),
            key=lambda d: d.sequence,
        )
        if not typed:
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "The filing's primary document could not be identified.",
                reason="primary_document_unknown",
            )
        return typed[0].file_name

    def _fetch_exhibits(
        self, run: _Run, role: DocumentRole, patterns: list[re.Pattern[str]], force: bool
    ) -> list[_Original]:
        family = _EX99_RE if role is DocumentRole.exhibit_99 else _EX13_RE
        header = self._header(run)
        fetched: list[_Original] = []
        for document in sorted(header.documents, key=lambda d: d.sequence):
            doc_type = document.sec_document_type.strip()
            if not family.match(doc_type) or not any(p.search(doc_type) for p in patterns):
                continue
            try:
                fetched.append(
                    self._download(
                        run, document.file_name, ArtifactType.exhibit, doc_type, role, force=force
                    )
                )
            except CIIError as error:
                if error.retryable:
                    raise
                self._event(
                    run,
                    EventStage.fetch,
                    EventType.warning,
                    "An exhibit could not be fetched; it is not counted.",
                    error_code=error.code,
                    document_role=role.value,
                )
        return fetched

    def _download(
        self,
        run: _Run,
        name: str,
        artifact_type: ArtifactType,
        sec_document_type: str | None,
        role: DocumentRole,
        *,
        force: bool,
    ) -> _Original:
        archive_cik = run.filing.archive_cik
        if archive_cik is None:  # never build an Archive URL from an unverified CIK
            raise _unresolved_error(retryable=False)
        accession = run.filing.accession_number
        url = self._urls.document(archive_cik, accession, name)
        if not force:
            existing = self._existing_original(run, name, artifact_type, url)
            if existing is not None:
                self._event(
                    run,
                    EventStage.store,
                    EventType.skipped,
                    "The document is already stored.",
                    artifact_id=existing.artifact_id,
                    document_role=role.value,
                )
                return _Original(existing, role)
        download = self._sec.download_document(
            archive_cik, accession, name, max_bytes=self._config.max_document_bytes
        )
        artifact = self._artifacts.register_original(
            download,
            artifact_type=artifact_type,
            filing_id=run.filing_id,
            issuer_id=issuer_for(run.filing, archive_cik),
            document_name=name,
            sec_document_type=sec_document_type,
        )
        self._event(
            run,
            EventStage.store,
            EventType.succeeded,
            "The document was stored.",
            artifact_id=artifact.artifact_id,
            document_role=role.value,
        )
        return _Original(artifact, role)

    def _existing_original(
        self, run: _Run, name: str, artifact_type: ArtifactType, url: str
    ) -> SourceArtifact | None:
        matches = [
            artifact
            for artifact in self._artifacts.find(
                filing_id=run.filing_id, artifact_type=artifact_type
            )
            if artifact.document_name == name
            and artifact.http is not None
            and artifact.http.sec_source_url == url
            and artifact.status not in _UNUSABLE
        ]
        return max(matches, key=lambda a: a.revision) if matches else None

    def _stored_originals(self, run: _Run) -> list[_Original]:
        """Stored primary/exhibit originals downloaded from the verified archive directory."""
        filing = run.initial
        if filing.archive_cik is None:
            return []
        directory = self._urls.filing_directory(filing.archive_cik, filing.accession_number)
        found: dict[str, SourceArtifact] = {}
        roles: dict[str, DocumentRole] = {}
        for artifact_type in (ArtifactType.primary_document, ArtifactType.exhibit):
            for artifact in self._artifacts.find(
                filing_id=filing.filing_id, artifact_type=artifact_type
            ):
                if (
                    artifact.http is None
                    or not artifact.http.sec_source_url.startswith(directory)
                    or artifact.status in _UNUSABLE
                    or artifact.document_name is None
                ):
                    continue
                doc_type = (artifact.sec_document_type or "").strip()
                if artifact_type is ArtifactType.primary_document:
                    role = DocumentRole.primary
                elif _EX99_RE.match(doc_type):
                    role = DocumentRole.exhibit_99
                elif _EX13_RE.match(doc_type):
                    role = DocumentRole.exhibit_13
                else:
                    continue
                key = artifact.document_name
                if key not in found or artifact.revision > found[key].revision:
                    found[key], roles[key] = artifact, role
        order = {DocumentRole.primary: 0, DocumentRole.exhibit_99: 1, DocumentRole.exhibit_13: 2}
        originals = [_Original(found[key], roles[key]) for key in found]
        return sorted(originals, key=lambda o: (order[o.role], o.artifact.document_name or ""))

    # === parse + chunk stage ==================================================================

    def _parse_stage(
        self,
        run: _Run,
        options: IngestOptions,
        patterns: list[re.Pattern[str]],
        chunkers: Sequence[ChunkerConfig],
        *,
        force: bool,
    ) -> None:
        filing = run.initial
        versions = self._versions([c.chunker_id for c in chunkers])
        done = filing.processing_versions
        if (
            not force
            and filing.stage_status.parse is StageStatus.succeeded
            and done.parser == versions.parser
            and set(versions.chunkers) <= set(done.chunkers)
        ):
            run.parsed = self._parsed_from_repository(run)
            if run.parsed:
                for parsed in run.parsed:
                    for chunker in chunkers:
                        self._chunk_document(run, parsed, chunker)
                self._event(
                    run,
                    EventStage.parse,
                    EventType.skipped,
                    "The parse stage already succeeded.",
                    documents=len(run.parsed),
                )
                return
        self._set(run, PipelineStage.parse, StageStatus.running)
        self._event(run, EventStage.parse, EventType.started, "The parse stage started.")
        try:
            run.parsed = []
            for original in run.originals:
                document = self._parse_one(run, original)
                if document is not None:
                    run.parsed.append(document)
            if filing.form_family is FormFamily.form_10k and _needs_ex13(run.parsed):
                for exhibit in self._fetch_exhibits(
                    run, DocumentRole.exhibit_13, patterns, options.force_refetch
                ):
                    run.originals.append(exhibit)
                    parsed_exhibit = self._parse_one(run, exhibit)
                    if parsed_exhibit is not None:
                        run.parsed.append(parsed_exhibit)
            for document_parsed in run.parsed:
                for chunker in chunkers:
                    self._chunk_document(run, document_parsed, chunker)
        except CIIError as error:
            self._stage_error(run, PipelineStage.parse, EventStage.parse, error)
        self._set(run, PipelineStage.parse, StageStatus.succeeded, versions=versions)
        self._event(
            run,
            EventStage.parse,
            EventType.succeeded,
            "The parse stage succeeded.",
            documents=len(run.parsed),
        )

    def _parse_one(self, run: _Run, original: _Original) -> _Parsed | None:
        """Normalize + sectionize one document; an exhibit failure is a warning (skipped)."""
        try:
            return self._parse_document(run, original)
        except CIIError as error:
            if original.role is DocumentRole.primary or error.retryable:
                raise
            self._event(
                run,
                EventStage.parse,
                EventType.warning,
                "An exhibit could not be parsed; it is not counted.",
                error_code=error.code,
                artifact_id=original.artifact.artifact_id,
                document_role=original.role.value,
            )
            return None

    def _parse_document(self, run: _Run, original: _Original) -> _Parsed:
        normalized_id, doc = self._normalized(run, original)
        existing = self._documents.sections_for_normalized(normalized_id)
        active = {s.section_id for s in self._documents.sections_for_filing(run.filing_id)}
        if existing and all(s.section_id in active for s in existing):
            self._event(
                run,
                EventStage.section,
                EventType.skipped,
                "The document is already sectioned.",
                artifact_id=normalized_id,
            )
            return _Parsed(
                original.artifact.artifact_id, original.role, normalized_id, existing, doc
            )
        if doc is None:
            doc = self._load_normalized(normalized_id)
        result = sectionize(
            doc,
            form_family=run.filing.form_family,
            role=original.role,
            expected_items=run.filing.items,
        )
        sections = self._section_rows(run, original, normalized_id, doc, result)
        self._register_derived_once(
            run,
            _section_manifest(normalized_id, result, sections, self._parser_version),
            ArtifactType.section_manifest,
            normalized_id,
            self._sectioner_producer(run, original.role),
            "The section manifest was stored.",
        )
        self._documents.add_sections(sections)
        warning = result.confidence is Confidence.low or result.order_violation
        self._event(
            run,
            EventStage.section,
            EventType.warning if warning else EventType.succeeded,
            "The document was sectioned.",
            artifact_id=normalized_id,
            error_code=ErrorCode.PARSE_SECTION_LOW_CONFIDENCE if warning else None,
            sections=len(sections),
            confidence=result.confidence.value,
            method=result.extraction_method.value,
            coverage=str(result.coverage),
            document_role=original.role.value,
        )
        return _Parsed(
            original.artifact.artifact_id, original.role, normalized_id, sections, doc, result
        )

    def _normalized(self, run: _Run, original: _Original) -> tuple[UUID, NormalizedDocument | None]:
        """The normalized artifact id; normalizes and registers it only when it does not exist."""
        producer = self._normalizer_producer()
        expected = derived_artifact_id(
            original.artifact.artifact_id,
            ArtifactType.normalized_document.value,
            producer.producer_name,
            producer.producer_version,
            producer.producer_config_hash,
        )
        stored = {
            a.artifact_id
            for a in self._artifacts.find(
                filing_id=run.filing_id, artifact_type=ArtifactType.normalized_document
            )
            if a.status not in _UNUSABLE
        }
        if expected in stored:
            self._event(
                run,
                EventStage.parse,
                EventType.skipped,
                "The document is already normalized.",
                artifact_id=expected,
            )
            return expected, None
        doc = self._normalize(original.artifact)
        if not doc.content_blocks:
            raise parse_error(
                ErrorCode.PARSE_EMPTY_DOCUMENT,
                "The document contains no text after normalization.",
                reason="no_content_blocks",
            )
        artifact = self._artifacts.register_derived(
            doc.to_jsonl(),
            artifact_type=ArtifactType.normalized_document,
            derived_from=original.artifact.artifact_id,
            producer=producer,
            mime_type=JSONL_MIME,
            filing_id=run.filing_id,
            issuer_id=issuer_for(run.filing, run.filing.archive_cik),
        )
        self._event(
            run,
            EventStage.store,
            EventType.succeeded,
            "The normalized document was stored.",
            artifact_id=artifact.artifact_id,
            charset=doc.decode.charset,
            decode_source=doc.decode.source,
            blocks=len(doc.blocks),
        )
        return artifact.artifact_id, doc

    def _normalize(self, artifact: SourceArtifact) -> NormalizedDocument:
        data = self._read(artifact.artifact_id, verify=True)
        content_type = artifact.http.content_type if artifact.http else artifact.mime_type
        return self._normalizer.normalize(data, content_type=content_type)

    def _load_normalized(self, normalized_id: UUID) -> NormalizedDocument:
        return NormalizedDocument.from_jsonl(self._read(normalized_id, verify=False))

    def _read(self, artifact_id: UUID, *, verify: bool) -> bytes:
        limit = max(self._config.max_document_bytes * 8, self._config.max_document_bytes)
        stream = self._artifacts.open_bytes(artifact_id, verify=verify)
        try:
            data = stream.read(limit + 1)
        finally:
            stream.close()
        if len(data) > limit:
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "A stored artifact is larger than the parser accepts.",
                reason="too_large",
            )
        return data

    def _section_rows(
        self,
        run: _Run,
        original: _Original,
        normalized_id: UUID,
        doc: NormalizedDocument,
        result: SectioningResult,
    ) -> list[DocumentSection]:
        rows: list[DocumentSection] = []
        for ordinal, draft in enumerate(result.sections):
            text = doc.text[draft.char_start : draft.char_end]
            rows.append(
                DocumentSection(
                    section_id=section_id_for(normalized_id, ordinal),
                    filing_id=run.filing_id,
                    source_artifact_id=original.artifact.artifact_id,
                    normalized_artifact_id=normalized_id,
                    section_code=draft.section_code,
                    section_title=draft.section_title,
                    ordinal=ordinal,
                    char_start=draft.char_start,
                    char_end=draft.char_end,
                    anchor_id=draft.anchor_id,
                    page_hint=draft.page_hint,
                    heading_path=list(draft.heading_path),
                    text_sha256=sha256_hex(text),
                    char_count=len(text),
                    token_estimate=estimate_tokens(len(text)),
                    extraction_method=draft.extraction_method,
                    extraction_confidence=draft.extraction_confidence,
                    flags=list(draft.flags),
                    parser_name=SECTIONER_NAME,
                    parser_version=self._parser_version,
                )
            )
        return rows

    def _parsed_from_repository(self, run: _Run) -> list[_Parsed]:
        by_normalized: dict[UUID, list[DocumentSection]] = {}
        for section in self._documents.sections_for_filing(run.filing_id):
            by_normalized.setdefault(section.normalized_artifact_id, []).append(section)
        parsed: list[_Parsed] = []
        for normalized_id, sections in by_normalized.items():
            ordered = sorted(sections, key=lambda s: s.ordinal)
            parsed.append(
                _Parsed(ordered[0].source_artifact_id, _role_of(ordered), normalized_id, ordered)
            )
        order = {DocumentRole.primary: 0, DocumentRole.exhibit_99: 1, DocumentRole.exhibit_13: 2}
        return sorted(parsed, key=lambda p: (order[p.role], str(p.normalized_artifact_id)))

    def _chunk_document(self, run: _Run, parsed: _Parsed, chunker: ChunkerConfig) -> None:
        self._documents.ensure_chunker_config(chunker)
        context = self._context(run)
        producer = ProducerProvenance(
            producer_name=CHUNKER_PRODUCER_NAME,
            producer_version=chunker.version,
            producer_config_hash=chunk_producer_config_hash(chunker, _context_fields(context)),
        )
        expected = derived_artifact_id(
            parsed.normalized_artifact_id,
            ArtifactType.chunk_set.value,
            producer.producer_name,
            producer.producer_version,
            producer.producer_config_hash,
        )
        existing = self._documents.chunks_for_normalized(
            parsed.normalized_artifact_id, chunker.chunker_id
        )
        if existing and all(chunk.chunk_set_artifact_id == expected for chunk in existing):
            self._reconcile_duplicates(run, chunker.chunker_id, existing)
            self._record_chunk_set(run, chunker.chunker_id, expected, len(existing))
            self._event(
                run,
                EventStage.chunk,
                EventType.skipped,
                "The chunk set already exists.",
                artifact_id=expected,
                chunker_id=chunker.chunker_id,
            )
            return
        doc = parsed.doc or self._load_normalized(parsed.normalized_artifact_id)
        parsed.doc = doc
        drafts = draft_chunks(
            doc,
            parsed.sections,
            chunker,
            context,
            max_input_tokens=self._config.embedding_max_input_tokens,
        )
        chunks = materialize(
            doc,
            drafts,
            parsed.sections,
            chunker,
            normalized_artifact_id=parsed.normalized_artifact_id,
        )
        if not chunks:
            self._event(
                run,
                EventStage.chunk,
                EventType.warning,
                "The document produced no chunks.",
                artifact_id=parsed.normalized_artifact_id,
                chunker_id=chunker.chunker_id,
            )
            return
        artifact_id = self._register_derived_once(
            run,
            chunk_set_bytes(chunks),
            ArtifactType.chunk_set,
            parsed.normalized_artifact_id,
            producer,
            "The chunk set was stored.",
        )
        rows = [chunk.to_chunk(artifact_id, None) for chunk in chunks]
        self._documents.add_chunks(rows)
        self._reconcile_duplicates(run, chunker.chunker_id, rows)
        self._record_chunk_set(run, chunker.chunker_id, artifact_id, len(rows))
        self._event(
            run,
            EventStage.chunk,
            EventType.succeeded,
            "The chunk rows were written.",
            artifact_id=artifact_id,
            chunker_id=chunker.chunker_id,
            chunks=len(rows),
        )

    def _register_derived_once(
        self,
        run: _Run,
        content: bytes,
        artifact_type: ArtifactType,
        parent: UUID,
        producer: ProducerProvenance,
        message: str,
    ) -> UUID:
        """Register a derived artifact unless a crash-interrupted run already did.

        The id is deterministic (conventions §2.2), so an existing artifact is found by it and
        reused after checking that its bytes are exactly the ones recomputed now.
        """
        expected = derived_artifact_id(
            parent,
            artifact_type.value,
            producer.producer_name,
            producer.producer_version,
            producer.producer_config_hash,
        )
        existing = next(
            (
                artifact
                for artifact in self._artifacts.find(
                    filing_id=run.filing_id, artifact_type=artifact_type
                )
                if artifact.artifact_id == expected and artifact.status not in _UNUSABLE
            ),
            None,
        )
        if existing is not None:
            if existing.sha256 != sha256_hex(content):
                raise storage_error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    "A stored derived artifact differs from its recomputation.",
                    reason="derived_artifact_mismatch",
                    artifact_type=artifact_type.value,
                )
            self._event(
                run,
                EventStage.store,
                EventType.skipped,
                "The derived artifact is already stored.",
                artifact_id=expected,
            )
            return expected
        artifact = self._artifacts.register_derived(
            content,
            artifact_type=artifact_type,
            derived_from=parent,
            producer=producer,
            mime_type=JSONL_MIME,
            filing_id=run.filing_id,
            issuer_id=issuer_for(run.filing, run.filing.archive_cik),
        )
        self._event(
            run, EventStage.store, EventType.succeeded, message, artifact_id=artifact.artifact_id
        )
        return artifact.artifact_id

    def _record_chunk_set(self, run: _Run, chunker_id: str, artifact_id: UUID, count: int) -> None:
        ids = run.chunk_sets.setdefault(chunker_id, [])
        if artifact_id not in ids:
            ids.append(artifact_id)
            run.chunk_counts[chunker_id] = run.chunk_counts.get(chunker_id, 0) + count

    def _reconcile_duplicates(self, run: _Run, chunker_id: str, chunks: Sequence[Chunk]) -> None:
        """G §10: identical ``text_sha256`` across filings of the same issuer points at the
        earliest-filed occurrence (filing date, accession, offset, id); the canonical has none."""
        issuers = {link.issuer_id for link in run.filing.linked_issuers}
        if not issuers or not chunks:
            return
        candidates = self._documents.active_chunks_by_text_sha256(
            chunker_id, {chunk.text_sha256 for chunk in chunks}
        )
        filings: dict[UUID, Filing] = {run.filing_id: run.filing}
        groups: dict[str, list[tuple[Chunk, Filing]]] = {}
        for chunk in candidates:
            if chunk.filing_id not in filings:
                filings[chunk.filing_id] = self._filings.get_filing(chunk.filing_id)
            other = filings[chunk.filing_id]
            if chunk.filing_id != run.filing_id and not issuers & {
                link.issuer_id for link in other.linked_issuers
            }:
                continue
            groups.setdefault(chunk.text_sha256, []).append((chunk, other))
        updates: dict[UUID, UUID | None] = {}
        for members in groups.values():
            if len({chunk.filing_id for chunk, _ in members}) < 2:
                continue
            canonical, _ = min(
                members,
                key=lambda m: (
                    m[1].filing_date,
                    m[1].accession_number,
                    m[0].char_start,
                    str(m[0].chunk_id),
                ),
            )
            for chunk, _filing in members:
                target = None if chunk.chunk_id == canonical.chunk_id else canonical.chunk_id
                if chunk.duplicate_of_chunk_id != target:
                    updates[chunk.chunk_id] = target
        if updates:
            self._documents.set_duplicate_of(updates)

    # === validate stage =======================================================================

    def _validate_stage(self, run: _Run, chunkers: Sequence[ChunkerConfig], *, force: bool) -> None:
        if (
            not force
            and run.initial.stage_status.validate is StageStatus.succeeded
            and run.initial.stage_status.parse is StageStatus.succeeded
        ):
            self._event(
                run, EventStage.validate, EventType.skipped, "The validate stage already succeeded."
            )
            return
        self._set(run, PipelineStage.validate, StageStatus.running)
        self._event(run, EventStage.validate, EventType.started, "The validate stage started.")
        report: QualityReport | None = None
        try:
            for parsed in run.parsed:
                if parsed.result is None:
                    doc = parsed.doc or self._load_normalized(parsed.normalized_artifact_id)
                    parsed.doc = doc
                    parsed.result = sectionize(
                        doc,
                        form_family=run.filing.form_family,
                        role=parsed.role,
                        expected_items=run.filing.items,
                    )
            report = evaluate_quality(
                form_family=run.filing.form_family,
                documents=[
                    (
                        p.role,
                        p.sections,
                        p.result,
                        self._documents.chunks_for_normalized(
                            p.normalized_artifact_id, c.chunker_id
                        ),
                        c,
                    )
                    for p in run.parsed
                    for c in chunkers
                ],
                min_chars=self._config.min_normalized_chars,
                cap_tokens={
                    c.chunker_id: hard_cap_tokens(c, self._config.embedding_max_input_tokens)
                    for c in chunkers
                },
            )
        except CIIError as error:
            self._stage_error(run, PipelineStage.validate, EventStage.validate, error)
        assert report is not None
        for warning in report.warnings:
            self._event(
                run,
                EventStage.validate,
                EventType.warning,
                "A quality gate warned.",
                error_code=warning.code,
                gate=warning.gate,
            )
        if report.failure is not None:
            self._stage_error(run, PipelineStage.validate, EventStage.validate, report.failure)
        self._set(run, PipelineStage.validate, StageStatus.succeeded)
        self._event(
            run,
            EventStage.validate,
            EventType.succeeded,
            "The validate stage succeeded.",
            details=report.details,
        )

    # === helpers ===========================================================================

    def _chunkers(self, chunker_ids: Sequence[str]) -> list[ChunkerConfig]:
        chunkers: list[ChunkerConfig] = []
        for chunker_id in dict.fromkeys(chunker_ids):
            chunker = self._config.chunking.get(chunker_id)
            if chunker is None:
                raise unknown_chunker(bool(re.fullmatch(r"[a-z0-9_]{1,64}", chunker_id)))
            chunkers.append(chunker)
        return chunkers

    def _versions(self, chunker_ids: Sequence[str]) -> ProcessingVersions:
        return ProcessingVersions(
            parser=f"{NORMALIZER_NAME}@{self._parser_version}",
            sectioner=f"{SECTIONER_NAME}@{self._parser_version}",
            chunkers=list(chunker_ids),
        )

    def _normalizer_producer(self) -> ProducerProvenance:
        return ProducerProvenance(
            producer_name=NORMALIZER_NAME,
            producer_version=self._parser_version,
            producer_config_hash=sha256_hex(canonical_json(self._normalizer.config())),
        )

    def _sectioner_producer(self, run: _Run, role: DocumentRole) -> ProducerProvenance:
        config = {
            "sectioner_version": self._parser_version,
            "form_family": run.filing.form_family.value,
            "role": role.value,
            "expected_items": sorted(run.filing.items),
        }
        return ProducerProvenance(
            producer_name=SECTIONER_NAME,
            producer_version=self._parser_version,
            producer_config_hash=sha256_hex(canonical_json(config)),
        )

    def _context(self, run: _Run) -> ChunkContext:
        filers = sorted(run.filing.header_filers, key=lambda f: f.ordinal)
        if not filers and run.header is not None:
            filers = list(run.header.filers)
        return ChunkContext(
            issuer_names=issuer_names([filer.conformed_name for filer in filers]),
            form=run.filing.form,
            report_date=run.filing.report_date,
            filing_date=run.filing.filing_date,
        )

    def _set(
        self,
        run: _Run,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None:
        self._filings.set_stage_status(run.filing_id, stage, status, error=error, versions=versions)

    def _stage_error(
        self, run: _Run, stage: PipelineStage, event_stage: EventStage, error: CIIError
    ) -> NoReturn:
        if error.retryable:
            self._set(run, stage, StageStatus.pending, error=error)
            self._event(
                run,
                event_stage,
                EventType.failed,
                "The stage failed and will be retried.",
                error_code=error.code,
                retryable=True,
            )
            raise error
        repeated = (
            getattr(run.initial.stage_status, stage.value) is StageStatus.failed
            and run.initial.last_error_code is error.code
        )
        self._set(run, stage, StageStatus.failed, error=error)
        self._event(
            run,
            event_stage,
            EventType.failed,
            "The stage failed.",
            error_code=error.code,
            retryable=False,
        )
        if repeated and self._quarantine is not None:
            self._quarantine.quarantine(run.filing_id, stage=stage, error_code=error.code)
            self._event(
                run,
                event_stage,
                EventType.warning,
                "The filing was quarantined after a repeated failure.",
                error_code=error.code,
                retryable=False,
            )
        raise _StageAbort(error)

    def _event(
        self,
        run: _Run,
        stage: EventStage,
        event_type: EventType,
        message: str,
        *,
        artifact_id: UUID | None = None,
        error_code: ErrorCode | None = None,
        retryable: bool | None = None,
        details: Mapping[str, JsonScalar] | None = None,
        **extra: JsonScalar,
    ) -> None:
        self._events.record(
            JobEvent(
                stage=stage,
                event_type=event_type,
                filing_id=run.filing_id,
                artifact_id=artifact_id,
                error_code=error_code,
                retryable=retryable,
                message=message,
                details={**dict(details or {}), **extra},
            )
        )

    def _outcome(self, run: _Run, error_code: ErrorCode | None) -> IngestOutcome:
        filing = self._filings.get_filing(run.filing_id)
        originals = [o.artifact.artifact_id for o in run.originals]
        if run.header_artifact is not None:
            originals.insert(0, run.header_artifact.artifact_id)
        return IngestOutcome(
            filing_id=run.filing_id,
            stage_status=filing.stage_status,
            last_successful_stage=filing.last_successful_stage,
            original_artifact_ids=list(dict.fromkeys(originals)),
            normalized_artifact_ids=[p.normalized_artifact_id for p in run.parsed],
            chunk_sets=[
                ChunkSetSummary(
                    filing_id=run.filing_id,
                    chunker_id=chunker_id,
                    chunk_set_artifact_ids=ids,
                    chunk_count=run.chunk_counts.get(chunker_id, 0),
                )
                for chunker_id, ids in run.chunk_sets.items()
            ],
            error_code=error_code,
        )


def _unresolved_error(*, retryable: bool) -> SecError:
    return SecError(
        ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED,
        retryable=retryable,
        user_message="No SEC archive path could be verified for this filing.",
        details={"component": "ingestion"},
    )


def _patterns(values: Sequence[str]) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    for value in values:
        compiled: re.Pattern[str] | None = None
        try:
            compiled = re.compile(value) if len(value) <= 200 else None
        except re.error:
            compiled = None
        if compiled is None:
            raise parse_error(
                ErrorCode.PARSE_UNSUPPORTED_FORMAT,
                "An exhibit type pattern is not a valid expression.",
                reason="invalid_exhibit_pattern",
            )
        patterns.append(compiled)
    return patterns


def _needs_ex13(parsed: Sequence[_Parsed]) -> bool:
    for document in parsed:
        if document.role is not DocumentRole.primary:
            continue
        for section in document.sections:
            if section.section_code in ("10K.ITEM_7", "10K.ITEM_8") and (
                FLAG_INCORPORATED_BY_REFERENCE in section.flags
            ):
                return True
    return False


def _role_of(sections: Sequence[DocumentSection]) -> DocumentRole:
    codes = {section.section_code.split(".", 1)[0] for section in sections}
    if codes == {"EX99"}:
        return DocumentRole.exhibit_99
    if codes == {"EX13"}:
        return DocumentRole.exhibit_13
    return DocumentRole.primary


def _context_fields(context: ChunkContext) -> dict[str, str | None]:
    return {
        "issuer_names": context.issuer_names,
        "form": context.form,
        "report_date": context.report_date.isoformat() if context.report_date else None,
        "filing_date": context.filing_date.isoformat(),
    }


def _section_manifest(
    normalized_id: UUID,
    result: SectioningResult,
    sections: Sequence[DocumentSection],
    version: str,
) -> bytes:
    header = {
        "record": "header",
        "schema": "section_manifest.v1",
        "producer": f"{SECTIONER_NAME}@{version}",
        "normalized_artifact_id": normalized_id,
        "extraction_method": result.extraction_method.value,
        "confidence": result.confidence.value,
        "coverage": str(result.coverage),
        "items_found": list(result.items_found),
        "order_violation": result.order_violation,
        "toc_blocks": list(result.toc_blocks),
        "duplicate_codes": list(result.duplicate_codes),
    }
    lines = [canonical_json(header)]
    lines.extend(
        canonical_json({"record": "section", **s.model_dump(mode="json")}) for s in sections
    )
    return ("\n".join(lines) + "\n").encode("utf-8")


__all__ = ["INGESTIBLE_FAMILIES", "IngestionPipelineService"]
