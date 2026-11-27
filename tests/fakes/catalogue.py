"""In-memory fakes of the interfaces ``cii.catalogue`` depends on, plus synthetic builders.

* ``FakeSecClient`` (``cii.sec.api.SecClient``): scripted submissions, pages and Company Facts;
  scripted ``SecError`` responses; never touches the network.
* ``FakeFilingRegistry`` (``cii.registry.api.FilingRegistry``): builds ``Filing`` rows from
  submissions rows; filings can also be added directly.
* ``FakeArtifactRegistry`` (``cii.registry.api.ArtifactRegistry``): deterministic artifact ids.
* ``FakeIngestionPipeline`` (``cii.ingestion.api.IngestionPipeline``): scripted download tests.

All CIKs, names and accessions are synthetic.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO
from uuid import UUID

from cii.contracts.availability import DownloadTest
from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    DownloadTestStatus,
    ErrorCode,
    FilingIssuerEvidence,
    LastSuccessfulStage,
    PipelineStage,
    SecPresence,
    StageStatus,
)
from cii.contracts.errors import CIIError, SecError, StorageError
from cii.contracts.filing import (
    ArchiveCandidatePlan,
    ArchiveCikResolution,
    Filing,
    FilingIssuerLink,
    FilingQuery,
    FilingUpsertSummary,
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
    original_artifact_id,
    parentless_derived_artifact_id,
    sha256_hex,
)
from cii.contracts.sec_payloads import (
    CompanyFactsDoc,
    FilingDocumentList,
    SecDownload,
    SecJson,
    SubmissionsDoc,
    SubmissionsPage,
)
from tests.fakes.xbrl import companyfacts_json, sec_download

_STAGES = StageStatusSet(
    fetch=StageStatus.not_requested,
    parse=StageStatus.not_requested,
    validate=StageStatus.not_requested,
    index=StageStatus.not_requested,
)


BULK_URL = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
BULK_RETRIEVED_AT = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)


def sec_not_found() -> SecError:
    return SecError(ErrorCode.SEC_HTTP_404, retryable=False, user_message="Not found at SEC.")


def sec_unavailable() -> SecError:
    return SecError(ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="SEC is unavailable.")


# --- builders -------------------------------------------------------------------------------


@dataclass(frozen=True)
class FilingSpec:
    form: str
    filing_date: date
    report_date: date | None = None
    items: tuple[str, ...] = ()
    accession: str | None = None
    primary_document: str | None = "doc.htm"


def accession_for(cik: str, index: int, year: int = 25) -> str:
    return f"{cik}-{year:02d}-{index:06d}"


def submissions_payload(
    cik: str,
    *,
    name: str = "Synthetic Chemical Co",
    sic: str | None = "2821",
    sic_description: str | None = "Plastics Materials",
    entity_type: str | None = "operating",
    tickers: Sequence[str] = ("SYNC",),
    exchanges: Sequence[str | None] = ("NYSE",),
    category: str | None = "Large accelerated filer",
    fiscal_year_end: str | None = "1231",
    state_of_incorporation: str | None = "DE",
    business_state: str | None = "TX",
    business_foreign: int | None = 0,
    former_names: Sequence[dict[str, str]] = (),
    filings: Sequence[FilingSpec] = (),
    files: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    recent: dict[str, list[Any]] = {
        "accessionNumber": [],
        "filingDate": [],
        "reportDate": [],
        "form": [],
        "items": [],
        "primaryDocument": [],
    }
    for index, spec in enumerate(filings, start=1):
        recent["accessionNumber"].append(spec.accession or accession_for(cik, index))
        recent["filingDate"].append(spec.filing_date.isoformat())
        recent["reportDate"].append(spec.report_date.isoformat() if spec.report_date else "")
        recent["form"].append(spec.form)
        recent["items"].append(",".join(spec.items))
        recent["primaryDocument"].append(spec.primary_document or "")
    return {
        "cik": cik,
        "name": name,
        "entityType": entity_type,
        "sic": sic or "",
        "sicDescription": sic_description or "",
        "tickers": list(tickers),
        "exchanges": list(exchanges),
        "category": category or "",
        "fiscalYearEnd": fiscal_year_end or "",
        "stateOfIncorporation": state_of_incorporation or "",
        "addresses": {
            "business": {"stateOrCountry": business_state, "isForeignLocation": business_foreign}
        },
        "formerNames": list(former_names),
        "filings": {"recent": recent, "files": list(files)},
    }


def submissions_doc(cik: str, **kwargs: Any) -> SubmissionsDoc:
    return SubmissionsDoc.model_validate(submissions_payload(cik, **kwargs))


def make_filing(
    issuer_id: UUID,
    cik: str,
    spec: FilingSpec,
    *,
    index: int = 1,
    indexed: bool = False,
    linked: Sequence[tuple[UUID, str]] = (),
) -> Filing:
    accession = spec.accession or accession_for(cik, index)
    stages = _STAGES
    if indexed:
        stages = StageStatusSet(
            fetch=StageStatus.succeeded,
            parse=StageStatus.succeeded,
            validate=StageStatus.succeeded,
            index=StageStatus.succeeded,
        )
    links = [
        FilingIssuerLink(
            issuer_id=issuer_id,
            cik=cik,
            evidence=FilingIssuerEvidence.submissions,
            header_filer_ordinal=None,
        )
    ] + [
        FilingIssuerLink(
            issuer_id=other_id,
            cik=other_cik,
            evidence=FilingIssuerEvidence.header,
            header_filer_ordinal=None,
        )
        for other_id, other_cik in linked
    ]
    return Filing(
        filing_id=filing_id_for(accession),
        accession_number=accession,
        form=spec.form,
        form_family=form_family_of(spec.form),
        is_amendment=is_amendment_form(spec.form),
        filing_date=spec.filing_date,
        report_date=spec.report_date,
        items=list(spec.items),
        primary_document=spec.primary_document,
        primary_doc_description=None,
        is_xbrl=None,
        is_inline_xbrl=None,
        submitter_cik=accession[:10],
        submitter_is_filer=None,
        archive_cik=None,
        archive_cik_status=ArchiveCikStatus.unresolved,
        linked_issuers=links,
        header_filers=[],
        sec_filing_index_url=None,
        sec_primary_document_url=None,
        sec_filing_directory_url=None,
        sec_presence=SecPresence.listed,
        amends_filing_id=None,
        stage_status=stages,
        last_successful_stage=LastSuccessfulStage.index if indexed else LastSuccessfulStage.none,
        last_error_code=None,
        processing_versions=ProcessingVersions(),
    )


# --- SEC client -----------------------------------------------------------------------------


@dataclass
class FakeSecClient:
    submissions: dict[str, SubmissionsDoc | CIIError] = field(default_factory=dict)
    pages: dict[str, SubmissionsPage] = field(default_factory=dict)
    companyfacts: dict[str, CompanyFactsDoc | CIIError] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    # The census ZIP: bytes served by ``download_bulk_submissions`` (or a scripted error).
    bulk_zip: bytes | CIIError | None = None
    bulk_downloads: list[Path] = field(default_factory=list)

    def get_submissions(
        self, cik: str, *, max_age: timedelta | None = None
    ) -> SecJson[SubmissionsDoc]:
        self.calls.append(("submissions", cik))
        value = self.submissions.get(cik)
        if value is None:
            raise sec_not_found()
        if isinstance(value, CIIError):
            raise value
        url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        return SecJson[SubmissionsDoc](
            download=sec_download(url, value.model_dump(mode="json", by_alias=True)),
            from_cache=False,
            snapshot_artifact_id=None,
            parsed=value,
        )

    def get_submissions_page(self, file_name: str) -> SecJson[SubmissionsPage]:
        self.calls.append(("page", file_name))
        page = self.pages.get(file_name)
        if page is None:
            raise sec_not_found()
        url = f"https://data.sec.gov/submissions/{file_name}"
        return SecJson[SubmissionsPage](
            download=sec_download(url, page.model_dump(mode="json")),
            from_cache=False,
            snapshot_artifact_id=None,
            parsed=page,
        )

    def get_companyfacts(
        self, cik: str, *, max_age: timedelta | None = None
    ) -> SecJson[CompanyFactsDoc]:
        self.calls.append(("companyfacts", cik))
        value = self.companyfacts.get(cik)
        if value is None:
            raise sec_not_found()
        if isinstance(value, CIIError):
            raise value
        return companyfacts_json(value, snapshot_artifact_id=None)

    def get_companyconcept(self, cik: str, taxonomy: str, tag: str) -> Any:
        raise AssertionError("not used by the catalogue")

    def get_filing_document_list(self, cik: str, accession: str) -> Any:
        raise AssertionError("not used by the catalogue")

    def get_filing_index(self, cik: str, accession: str) -> Any:
        raise AssertionError("not used by the catalogue")

    def download_document(
        self, cik: str, accession: str, document_name: str, *, max_bytes: int
    ) -> SecDownload:
        raise AssertionError("not used by the catalogue")

    def download_bulk_submissions(self, dest_dir: Path) -> SecDownload:
        """Writes the scripted ZIP to a random name in ``dest_dir``, like ``HttpSecClient``."""
        self.calls.append(("bulk_submissions", ""))
        if self.bulk_zip is None:
            raise sec_not_found()
        if isinstance(self.bulk_zip, CIIError):
            raise self.bulk_zip
        if not dest_dir.is_dir():
            raise ValueError("dest_dir must be an existing directory")
        path = dest_dir / f"sec-bulk-{len(self.bulk_downloads):04d}"
        path.write_bytes(self.bulk_zip)
        self.bulk_downloads.append(path)
        return SecDownload(
            url=BULK_URL,
            http_status=200,
            retrieved_at=BULK_RETRIEVED_AT,
            etag='"synthetic-etag"',
            last_modified="Wed, 25 Nov 2026 08:00:00 GMT",
            content_type="application/zip",
            byte_size=len(self.bulk_zip),
            sha256=sha256_hex(self.bulk_zip),
            staging_path=path,
        )


# --- registries -----------------------------------------------------------------------------


@dataclass
class FakeFilingRegistry:
    filings: dict[UUID, Filing] = field(default_factory=dict)
    upserts: list[tuple[UUID, UUID, int]] = field(default_factory=list)

    def add(self, filing: Filing) -> Filing:
        self.filings[filing.filing_id] = filing
        return filing

    def upsert_filings_from_submissions(
        self,
        issuer_id: UUID,
        cik: str,
        doc: SubmissionsDoc,
        snapshot_artifact_id: UUID,
        *,
        tracked_forms: set[str],
    ) -> FilingUpsertSummary:
        inserted = updated = unchanged = skipped = 0
        for row in doc.filings.recent.rows():
            if row.form not in tracked_forms:
                skipped += 1
                continue
            spec = FilingSpec(
                form=row.form,
                filing_date=row.filing_date,
                report_date=row.report_date,
                items=tuple(row.items),
                accession=row.accession_number,
                primary_document=row.primary_document,
            )
            filing = make_filing(issuer_id, cik, spec)
            existing = self.filings.get(filing.filing_id)
            if existing is None:
                self.filings[filing.filing_id] = filing
                inserted += 1
            elif any(link.issuer_id == issuer_id for link in existing.linked_issuers):
                unchanged += 1
            else:
                links = [*existing.linked_issuers, *filing.linked_issuers]
                self.filings[filing.filing_id] = existing.model_copy(
                    update={"linked_issuers": links}
                )
                updated += 1
        self.upserts.append((issuer_id, snapshot_artifact_id, inserted + updated + unchanged))
        return FilingUpsertSummary(
            issuer_id=issuer_id,
            snapshot_artifact_id=snapshot_artifact_id,
            inserted=inserted,
            updated=updated,
            unchanged=unchanged,
            skipped_untracked=skipped,
        )

    def get_filing(self, ref: UUID | str) -> Filing:
        if isinstance(ref, UUID):
            found = self.filings.get(ref)
        else:
            found = next((f for f in self.filings.values() if f.accession_number == ref), None)
        if found is None:
            raise StorageError(
                ErrorCode.STORE_NOT_FOUND, retryable=False, user_message="Filing not registered."
            )
        return found

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        rows = [
            f
            for f in self.filings.values()
            if (not q.issuer_ids or any(l.issuer_id in q.issuer_ids for l in f.linked_issuers))
            and (q.form_families is None or f.form_family in q.form_families)
            and (q.filing_date_from is None or f.filing_date >= q.filing_date_from)
            and (q.filing_date_to is None or f.filing_date <= q.filing_date_to)
            and (not q.only_indexed or f.stage_status.index is StageStatus.succeeded)
        ]
        rows.sort(key=lambda f: (f.filing_date, f.accession_number), reverse=True)
        return rows[: q.limit] if q.limit else rows

    def set_stage_status(
        self,
        filing_id: UUID,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None:
        raise AssertionError("not used by the catalogue")

    def archive_candidates(self, filing_id: UUID) -> ArchiveCandidatePlan:
        raise AssertionError("not used by the catalogue")

    def record_archive_resolution(
        self, filing_id: UUID, res: ArchiveCikResolution, header: FilingDocumentList | None
    ) -> Filing:
        raise AssertionError("not used by the catalogue")


@dataclass
class FakeArtifactRegistry:
    artifacts: dict[UUID, SourceArtifact] = field(default_factory=dict)
    fail: bool = False
    original_bytes: dict[UUID, bytes] = field(default_factory=dict)
    derived_bytes: dict[UUID, bytes] = field(default_factory=dict)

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
        if self.fail:
            raise StorageError(
                ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="Store failed."
            )
        artifact_id = original_artifact_id(dl.url, dl.sha256)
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
            mime_type="application/json",
            byte_size=dl.byte_size,
            sha256=dl.sha256,
            revision=1,
            supersedes_artifact_id=None,
            status=ArtifactStatus.stored,
            primary_location=None,
        )
        self.artifacts[artifact_id] = artifact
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
        if self.fail:
            raise StorageError(
                ErrorCode.STORE_WRITE_FAILED, retryable=True, user_message="Store failed."
            )
        digest = sha256_hex(content)
        artifact_id = original_artifact_id(provenance.sec_source_url, digest)
        artifact = SourceArtifact(
            artifact_id=artifact_id,
            artifact_class=ArtifactClass.original,
            artifact_type=artifact_type,
            filing_id=None,
            issuer_id=issuer_id,
            document_name=document_name,
            sec_document_type=None,
            http=provenance,
            producer=None,
            derived_from_artifact_id=None,
            mime_type=provenance.content_type or "application/octet-stream",
            byte_size=len(content),
            sha256=digest,
            revision=1,
            supersedes_artifact_id=None,
            status=ArtifactStatus.stored,
            primary_location=None,
        )
        self.artifacts[artifact_id] = artifact
        self.original_bytes[artifact_id] = bytes(content)
        return artifact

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
        content = src if isinstance(src, bytes) else src.read_bytes()
        digest = sha256_hex(content)
        if derived_from is None:
            artifact_id = parentless_derived_artifact_id(artifact_type, digest)
        else:
            artifact_id = derived_artifact_id(
                derived_from,
                artifact_type,
                producer.producer_name,
                producer.producer_version,
                producer.producer_config_hash,
            )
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
            sha256=digest,
            revision=1,
            supersedes_artifact_id=None,
            status=ArtifactStatus.stored,
            primary_location=None,
        )
        self.artifacts[artifact_id] = artifact
        self.derived_bytes[artifact_id] = bytes(content)
        return artifact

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
        data = self.original_bytes.get(artifact_id, self.derived_bytes.get(artifact_id))
        if data is None:
            raise StorageError(
                ErrorCode.STORE_WRITE_FAILED, retryable=False, user_message="No such artifact."
            )
        return io.BytesIO(data)

    def verify(self, artifact_id: UUID) -> Any:
        raise AssertionError("not used by the catalogue")

    def lineage(self, filing_id: UUID) -> Any:
        raise AssertionError("not used by the catalogue")


# --- ingestion --------------------------------------------------------------------------------


@dataclass
class FakeIngestionPipeline:
    """``fetch_and_smoke_test`` returns ``outcomes[filing_id]`` (default ``ok``) or raises."""

    filings: FakeFilingRegistry
    outcomes: dict[UUID, DownloadTestStatus | CIIError] = field(default_factory=dict)
    calls: list[UUID] = field(default_factory=list)

    def fetch_and_smoke_test(self, filing_id: UUID) -> DownloadTest:
        self.calls.append(filing_id)
        outcome = self.outcomes.get(filing_id, DownloadTestStatus.ok)
        if isinstance(outcome, CIIError):
            raise outcome
        filing = self.filings.get_filing(filing_id)
        cik = filing.linked_issuers[0].cik
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_int(cik)}/"
            f"{accession_nodash(filing.accession_number)}/{filing.primary_document or 'doc.htm'}"
        )
        return DownloadTest(
            accession_number=filing.accession_number,
            url=url,
            outcome=outcome,
            http_status=200 if outcome is not DownloadTestStatus.failed else 404,
            artifact_id=None,
            smoke_sections_found=5 if outcome is DownloadTestStatus.ok else 0,
            error_code=None
            if outcome is DownloadTestStatus.ok
            else (
                ErrorCode.PARSE_SECTION_LOW_CONFIDENCE
                if outcome is DownloadTestStatus.partial
                else ErrorCode.SEC_HTTP_404
            ),
        )

    def resolve_archive_cik(self, filing_id: UUID) -> Any:
        raise AssertionError("not used by the catalogue")

    def ingest_filing(self, filing_id: UUID, *, options: Any = None) -> Any:
        raise AssertionError("not used by the catalogue")

    def fetch_primary(self, filing_id: UUID) -> Any:
        raise AssertionError("not used by the catalogue")

    def reparse(self, filing_id: UUID, *, parser_version: str) -> Any:
        raise AssertionError("not used by the catalogue")


__all__ = [
    "FakeArtifactRegistry",
    "FakeFilingRegistry",
    "FakeIngestionPipeline",
    "FakeSecClient",
    "FilingSpec",
    "accession_for",
    "make_filing",
    "sec_not_found",
    "sec_unavailable",
    "submissions_doc",
    "submissions_payload",
]
