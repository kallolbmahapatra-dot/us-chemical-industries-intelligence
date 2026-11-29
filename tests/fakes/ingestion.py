"""Fakes of the ``cii.sec`` and ``cii.registry`` Protocols used by the ingestion tests.

They follow the public contracts only (``cii/sec/api.py``, ``cii/registry/api.py``), never the
implementations other agents are writing:

* ``FakeSecUrls``: the URL patterns of G §2 built from validated components.
* ``FakeSecClient``: scripted header pages and documents per (CIK, accession[, name]); a scripted
  ``SecError`` is raised instead of a response. Responses are written to staging files under a
  temporary directory, exactly like a real ``SecDownload``. Every call is recorded.
* ``FakeFilingRegistry``: filings in memory; ``archive_candidates`` implements rule
  ``archive_candidates@2.0.0`` (reference model ``reference/cii_ref/archive_cik.py``);
  ``record_archive_resolution`` applies the G §2.1 "on acceptance" row; ``set_stage_status``
  maintains the stage columns. It also implements the contract candidates ``FilingQuarantine``
  and ``StoredArchiveResolutionReader`` so the pipeline can be tested with and without them.
* ``FakeArtifactRegistry``: idempotent registration with the conventions §2.2 identifiers;
  registering an existing id with different bytes raises (an artifact is never overwritten).
  ``crash_on`` injects a crash (``RuntimeError``) into a chosen call, to test resumability.
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, BinaryIO
from uuid import UUID

from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    FilingIssuerEvidence,
    LastSuccessfulStage,
    PipelineStage,
    SecPresence,
    StageStatus,
)
from cii.contracts.errors import CIIError, SecError
from cii.contracts.filing import (
    ArchiveCandidate,
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    ArtifactVerification,
    Filing,
    FilingIssuerLink,
    FilingLineage,
    FilingQuery,
    HttpProvenance,
    ProcessingVersions,
    ProducerProvenance,
    SourceArtifact,
    StageStatusSet,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import (
    accession_nodash,
    cik_int,
    derived_artifact_id,
    filing_id_for,
    issuer_id_for,
    original_artifact_id,
    sha256_hex,
)
from cii.contracts.sec_payloads import (
    FilingDocument,
    FilingDocumentList,
    HeaderFiler,
    SecDownload,
    SecParsed,
)

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
ARCHIVES = "https://www.sec.gov/Archives/edgar/data"


class FakeSecUrls:
    def submissions(self, cik: str) -> str:
        return f"https://data.sec.gov/submissions/CIK{cik}.json"

    def submissions_page(self, file_name: str) -> str:
        return f"https://data.sec.gov/submissions/{file_name}"

    def companyfacts(self, cik: str) -> str:
        return f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

    def companyconcept(self, cik: str, taxonomy: str, tag: str) -> str:
        return f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json"

    def filing_directory(self, cik: str, accession: str) -> str:
        return f"{ARCHIVES}/{cik_int(cik)}/{accession_nodash(accession)}/"

    def filing_index_headers(self, cik: str, accession: str) -> str:
        return self.filing_directory(cik, accession) + f"{accession}-index-headers.html"

    def filing_index_json(self, cik: str, accession: str) -> str:
        return self.filing_directory(cik, accession) + "index.json"

    def filing_index_page(self, cik: str, accession: str) -> str:
        return self.filing_directory(cik, accession) + f"{accession}-index.html"

    def document(self, cik: str, accession: str, document_name: str) -> str:
        return self.filing_directory(cik, accession) + document_name


def sec_error(code: ErrorCode, *, retryable: bool, http_status: int | None = None) -> SecError:
    details: dict[str, Any] = {"component": "sec"}
    if http_status is not None:
        details["http_status"] = http_status
    return SecError(code, retryable=retryable, user_message="SEC request failed.", details=details)


def header_filer(ordinal: int, cik: str, name: str) -> HeaderFiler:
    return HeaderFiler(
        ordinal=ordinal,
        cik=cik,
        conformed_name=name,
        sic="2821",
        state_of_incorporation="DE",
        fiscal_year_end_mmdd="1231",
        form_type=None,
        file_number=None,
        film_number=None,
    )


def document_list(
    accession: str,
    *,
    form: str,
    filers: list[tuple[str, str]],
    documents: list[tuple[str, str]],
    items: list[str] | None = None,
) -> FilingDocumentList:
    return FilingDocumentList(
        accession_number=accession,
        submission_type=form,
        period_of_report=date(2025, 12, 31),
        filed_as_of_date=date(2026, 2, 20),
        date_as_of_change=None,
        filers=[header_filer(i + 1, cik, name) for i, (cik, name) in enumerate(filers)],
        item_information=items or [],
        documents=[
            FilingDocument(sequence=i + 1, sec_document_type=t, file_name=n, description=None)
            for i, (t, n) in enumerate(documents)
        ],
    )


@dataclass
class FakeSecClient:
    staging: Path
    urls: FakeSecUrls = field(default_factory=FakeSecUrls)
    headers: dict[tuple[str, str], FilingDocumentList | CIIError | list[Any]] = field(
        default_factory=dict
    )
    documents: dict[tuple[str, str, str], bytes | CIIError] = field(default_factory=dict)
    content_types: dict[str, str] = field(default_factory=dict)
    calls: list[tuple[str, ...]] = field(default_factory=list)

    def _download(self, url: str, content: bytes, content_type: str) -> SecDownload:
        digest = sha256_hex(content)
        path = self.staging / f"{digest}-{len(self.calls)}"
        path.write_bytes(content)
        return SecDownload(
            url=url,
            http_status=200,
            retrieved_at=NOW,
            etag=None,
            last_modified=None,
            content_type=content_type,
            byte_size=len(content),
            sha256=digest,
            staging_path=path,
        )

    def get_filing_document_list(self, cik: str, accession: str) -> SecParsed[FilingDocumentList]:
        self.calls.append(("header", cik, accession))
        scripted = self.headers.get((cik, accession))
        if isinstance(scripted, list):  # a queue of responses, consumed in order
            scripted = scripted.pop(0) if len(scripted) > 1 else scripted[0]
        if scripted is None:
            raise sec_error(ErrorCode.SEC_HTTP_404, retryable=False, http_status=404)
        if isinstance(scripted, CIIError):
            raise scripted
        url = self.urls.filing_index_headers(cik, accession)
        body = json.dumps(scripted.model_dump(mode="json"), sort_keys=True).encode()
        return SecParsed(download=self._download(url, body, "text/html"), parsed=scripted)

    def download_document(
        self, cik: str, accession: str, document_name: str, *, max_bytes: int
    ) -> SecDownload:
        self.calls.append(("document", cik, accession, document_name))
        scripted = self.documents.get((cik, accession, document_name))
        if scripted is None:
            raise sec_error(ErrorCode.SEC_HTTP_404, retryable=False, http_status=404)
        if isinstance(scripted, CIIError):
            raise scripted
        if len(scripted) > max_bytes:
            raise sec_error(ErrorCode.SEC_TOO_LARGE, retryable=False)
        url = self.urls.document(cik, accession, document_name)
        return self._download(url, scripted, self.content_types.get(document_name, "text/html"))

    def calls_of(self, kind: str) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[0] == kind]

    # The other SecClient methods: ingestion never calls them.
    def get_submissions(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call get_submissions")

    def get_submissions_page(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call get_submissions_page")

    def get_companyfacts(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call get_companyfacts")

    def get_companyconcept(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call get_companyconcept")

    def get_filing_index(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call get_filing_index")

    def download_bulk_submissions(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ingestion must not call download_bulk_submissions")


def make_filing(
    accession: str,
    *,
    form: str = "10-K",
    linked: list[str] | None = None,
    items: list[str] | None = None,
    filing_date: date = date(2026, 2, 20),
    report_date: date | None = date(2025, 12, 31),
    primary_document: str | None = "doc.htm",
) -> Filing:
    linked = linked if linked is not None else [accession[:10]]
    return Filing(
        filing_id=filing_id_for(accession),
        accession_number=accession,
        form=form,
        form_family=form_family_of(form),
        is_amendment=is_amendment_form(form),
        filing_date=filing_date,
        report_date=report_date,
        items=items or [],
        primary_document=primary_document,
        primary_doc_description=None,
        is_xbrl=True,
        is_inline_xbrl=True,
        submitter_cik=accession[:10],
        submitter_is_filer=None,
        archive_cik=None,
        archive_cik_status=ArchiveCikStatus.unresolved,
        linked_issuers=[
            FilingIssuerLink(
                issuer_id=issuer_id_for(cik),
                cik=cik,
                evidence=FilingIssuerEvidence.submissions,
                header_filer_ordinal=None,
            )
            for cik in linked
        ],
        header_filers=[],
        sec_filing_index_url=None,
        sec_primary_document_url=None,
        sec_filing_directory_url=None,
        sec_presence=SecPresence.listed,
        amends_filing_id=None,
        stage_status=StageStatusSet(
            fetch=StageStatus.not_requested,
            parse=StageStatus.not_requested,
            validate=StageStatus.not_requested,
            index=StageStatus.not_requested,
        ),
        last_successful_stage=LastSuccessfulStage.none,
        last_error_code=None,
        processing_versions=ProcessingVersions(),
    )


def _normalize_cik(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, str | int):
        return None
    text = str(value).strip()
    if not text.isascii() or not text.isdigit() or not 1 <= len(text) <= 10 or int(text) == 0:
        return None
    return text.zfill(10)


_STAGE_ORDER = ("fetch", "parse", "validate", "index")


@dataclass
class FakeFilingRegistry:
    urls: FakeSecUrls = field(default_factory=FakeSecUrls)
    filings: dict[UUID, Filing] = field(default_factory=dict)
    resolutions: dict[UUID, list[ArchiveCikResolution]] = field(default_factory=dict)
    stage_calls: list[tuple[UUID, PipelineStage, StageStatus, ErrorCode | None]] = field(
        default_factory=list
    )
    quarantined: dict[UUID, ErrorCode] = field(default_factory=dict)
    known_non_filer: set[UUID] = field(default_factory=set)
    crash_on_stage: tuple[PipelineStage, StageStatus] | None = None

    def add(self, filing: Filing) -> Filing:
        self.filings[filing.filing_id] = filing
        return filing

    def get_filing(self, ref: UUID | str) -> Filing:
        if isinstance(ref, str):
            ref = filing_id_for(ref)
        return self.filings[ref]

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        """The subset of ``FilingRegistry.list_filings`` the services use: issuer and indexed filters."""
        found = []
        for filing in self.filings.values():
            linked = {link.issuer_id for link in filing.linked_issuers}
            if q.issuer_ids and not linked & set(q.issuer_ids):
                continue
            if q.only_indexed and filing.stage_status.index is not StageStatus.succeeded:
                continue
            found.append(filing)
        return found[: q.limit] if q.limit else found

    def set_stage_status(
        self,
        filing_id: UUID,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None:
        if self.crash_on_stage == (stage, status):
            self.crash_on_stage = None
            raise RuntimeError("injected crash")
        filing = self.filings[filing_id]
        self.stage_calls.append((filing_id, stage, status, error.code if error else None))
        stages = filing.stage_status.model_dump()
        stages[stage.value] = status
        update: dict[str, Any] = {"stage_status": StageStatusSet(**stages)}
        if error is not None:
            update["last_error_code"] = error.code
        if versions is not None:
            update["processing_versions"] = versions
        last = LastSuccessfulStage.none
        for name in _STAGE_ORDER:
            if stages[name] is StageStatus.succeeded:
                last = LastSuccessfulStage(name)
            else:
                break
        update["last_successful_stage"] = last
        self.filings[filing_id] = filing.model_copy(update=update)

    def archive_candidates(self, filing_id: UUID) -> ArchiveCandidatePlan:
        filing = self.filings[filing_id]
        excluded: list[dict[str, str]] = []
        submitter = _normalize_cik(filing.submitter_cik)
        linked: set[str] = set()
        for link in filing.linked_issuers:
            cik = _normalize_cik(link.cik)
            if cik is None:
                excluded.append(
                    {"value": str(link.cik), "reason": "invalid_cik", "role": "catalogued_link"}
                )
            elif cik in linked:
                excluded.append({"value": cik, "reason": "duplicate", "role": "catalogued_link"})
            else:
                linked.add(cik)
        ordered: list[tuple[str, str]] = []
        if submitter is not None and submitter in linked:
            ordered.append((submitter, "submitter_linked"))
        ordered += [(cik, "catalogued_link") for cik in sorted(linked - {submitter or ""}, key=int)]
        if submitter is not None and submitter not in linked:
            if filing_id in self.known_non_filer:
                excluded.append(
                    {"value": submitter, "reason": "known_non_filer_submitter", "role": "submitter"}
                )
            else:
                ordered.append((submitter, "submitter_unlinked_probe"))
        return ArchiveCandidatePlan(
            rule_version="archive_candidates@2.0.0",
            submitter_cik=submitter,
            candidates=[
                ArchiveCandidate(ordinal=i + 1, cik=cik, source=source)  # type: ignore[arg-type]
                for i, (cik, source) in enumerate(ordered)
            ],
            excluded=sorted(excluded, key=lambda e: (e["role"], e["reason"], e["value"])),
        )

    def record_archive_resolution(
        self, filing_id: UUID, res: ArchiveCikResolution, header: FilingDocumentList | None
    ) -> Filing:
        self.resolutions.setdefault(filing_id, []).append(res)
        filing = self.filings[filing_id]
        if res.status is ArchiveCikStatus.verified:
            assert res.archive_cik is not None and header is not None
            directory = self.urls.filing_directory(res.archive_cik, filing.accession_number)
            filing = filing.model_copy(
                update={
                    "archive_cik": res.archive_cik,
                    "archive_cik_status": ArchiveCikStatus.verified,
                    "submitter_is_filer": res.submitter_is_filer,
                    "header_filers": list(header.filers),
                    "sec_filing_directory_url": directory,
                    "sec_filing_index_url": self.urls.filing_index_page(
                        res.archive_cik, filing.accession_number
                    ),
                    "sec_primary_document_url": (
                        directory + filing.primary_document if filing.primary_document else None
                    ),
                }
            )
        else:
            filing = filing.model_copy(update={"archive_cik_status": res.status})
        self.filings[filing_id] = filing
        return filing

    # --- contract candidates ---------------------------------------------------------------

    def quarantine_reason(self, filing_id: UUID) -> ErrorCode | None:
        return self.quarantined.get(filing_id)

    def quarantine(self, filing_id: UUID, *, stage: PipelineStage, error_code: ErrorCode) -> None:
        self.quarantined[filing_id] = error_code

    def stored_archive_resolution(self, filing_id: UUID) -> ArchiveCikResolution | None:
        verified = [
            r for r in self.resolutions.get(filing_id, []) if r.status is ArchiveCikStatus.verified
        ]
        return verified[-1] if verified else None


@dataclass
class FakeArtifactRegistry:
    blobs: dict[UUID, bytes] = field(default_factory=dict)
    artifacts: dict[UUID, SourceArtifact] = field(default_factory=dict)
    registrations: list[tuple[str, UUID]] = field(default_factory=list)
    crash_on: Callable[[str, ArtifactType], bool] | None = None
    opened: list[UUID] = field(default_factory=list)

    def _maybe_crash(self, operation: str, artifact_type: ArtifactType) -> None:
        if self.crash_on is not None and self.crash_on(operation, artifact_type):
            self.crash_on = None
            raise RuntimeError("injected crash")

    def _store(self, artifact: SourceArtifact, content: bytes) -> SourceArtifact:
        existing = self.artifacts.get(artifact.artifact_id)
        if existing is not None:
            if self.blobs[artifact.artifact_id] != content:
                raise AssertionError("an artifact must never be overwritten with other bytes")
            return existing
        self.artifacts[artifact.artifact_id] = artifact
        self.blobs[artifact.artifact_id] = content
        return artifact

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
        self._maybe_crash("original", artifact_type)
        content = dl.staging_path.read_bytes()
        assert sha256_hex(content) == dl.sha256
        artifact_id = original_artifact_id(dl.url, dl.sha256)
        self.registrations.append(("original", artifact_id))
        artifact = SourceArtifact(
            artifact_id=artifact_id,
            artifact_class=ArtifactClass.original,
            artifact_type=artifact_type,
            filing_id=filing_id,
            issuer_id=issuer_id,
            document_name=document_name,
            sec_document_type=sec_document_type,
            http=HttpProvenance(
                sec_source_url=dl.url,
                retrieved_at=dl.retrieved_at,
                http_status=dl.http_status,
                etag=dl.etag,
                last_modified=dl.last_modified,
                content_type=dl.content_type,
            ),
            producer=None,
            derived_from_artifact_id=None,
            mime_type=dl.content_type or "application/octet-stream",
            byte_size=len(content),
            sha256=dl.sha256,
            revision=1,
            supersedes_artifact_id=None,
            status=ArtifactStatus.verified,
            primary_location=None,
        )
        return self._store(artifact, content)

    def register_original_bytes(self, *args: Any, **kwargs: Any) -> SourceArtifact:
        raise AssertionError("ingestion does not register raw bytes as originals")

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
        self._maybe_crash("derived", artifact_type)
        content = src.read_bytes() if isinstance(src, Path) else src
        assert derived_from is not None
        artifact_id = derived_artifact_id(
            derived_from,
            artifact_type.value,
            producer.producer_name,
            producer.producer_version,
            producer.producer_config_hash,
        )
        self.registrations.append(("derived", artifact_id))
        existing = self.artifacts.get(artifact_id)
        if existing is not None:  # idempotent by (parent, type, producer, version, config hash)
            return existing
        artifact = SourceArtifact(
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
            mime_type=mime_type,
            byte_size=len(content),
            sha256=sha256_hex(content),
            revision=1,
            supersedes_artifact_id=None,
            status=ArtifactStatus.verified,
            primary_location=None,
        )
        return self._store(artifact, content)

    def get(self, artifact_id: UUID) -> SourceArtifact:
        return self.artifacts[artifact_id]

    def find(
        self, *, filing_id: UUID, artifact_type: ArtifactType | None = None
    ) -> list[SourceArtifact]:
        return [
            a
            for a in self.artifacts.values()
            if a.filing_id == filing_id
            and (artifact_type is None or a.artifact_type is artifact_type)
        ]

    def open_bytes(self, artifact_id: UUID, *, verify: bool = False) -> BinaryIO:
        self.opened.append(artifact_id)
        content = self.blobs[artifact_id]
        if verify:
            assert sha256_hex(content) == self.artifacts[artifact_id].sha256
        return io.BytesIO(content)

    def verify(self, artifact_id: UUID) -> ArtifactVerification:
        raise AssertionError("not used by ingestion")

    def lineage(self, filing_id: UUID) -> FilingLineage:
        raise AssertionError("not used by ingestion")

    def registration_count(self, artifact_id: UUID) -> int:
        return sum(1 for _, registered in self.registrations if registered == artifact_id)

    def of_type(self, artifact_type: ArtifactType) -> list[SourceArtifact]:
        return [a for a in self.artifacts.values() if a.artifact_type is artifact_type]


__all__ = [
    "NOW",
    "FakeArtifactRegistry",
    "FakeFilingRegistry",
    "FakeSecClient",
    "FakeSecUrls",
    "document_list",
    "header_filer",
    "make_filing",
    "sec_error",
]
