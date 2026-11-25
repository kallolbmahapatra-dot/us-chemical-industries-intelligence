"""Filing, artifact, storage location and corpus contracts (F §4.3, §4.3a, F §2.4; E §3.4, §3.8).

Also the registry operation models F references without defining them (``ProcessingVersions``,
``FilingQuery``, ``FilingUpsertSummary``, ``ArtifactVerification``, ``FilingLineage``,
``CorpusSelectionRules``, ``CorpusManifestRecord``), with the minimum fields the F §2.4
signatures and the DDL imply, and the form-family rule of conventions §3.3.

Validators mirror the DDL CHECK constraints of the table a model is a row of (``ck_archive_*`` on
``filing``, ``ck_original_provenance`` / ``ck_derived_provenance`` / ``ck_derived_parent`` on
``source_artifact``, the ``frozen`` CHECK on ``corpus_manifest``): a row the database would
reject cannot be constructed.
"""

from __future__ import annotations

import warnings
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from cii.contracts.base import ContractModel
from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    CorpusExclusionReason,
    CorpusStatus,
    ErrorCode,
    FilingIssuerEvidence,
    FormFamily,
    IndustryClassification,
    LastSuccessfulStage,
    PublishedTier,
    RetentionClass,
    SecPresence,
    StageStatus,
    StorageCodec,
    StorageProvider,
)
from cii.contracts.ids import (
    CIK,
    Accession,
    ArchiveUrl,
    DocumentName,
    IndexId,
    SecUrl,
    Sha256,
    StorageUri,
    accession_nodash,
    cik_int,
)
from cii.contracts.issuer import IssuerRef
from cii.contracts.sec_payloads import FilingDocumentList, HeaderFiler

# --- Form families (conventions §3.3) --------------------------------------------------------

# The membership lists of the FormFamily row of conventions §3.3, with "/A" spelled out where the
# row says "and /A". The four families the row names without a list (20-F, 40-F, 6-K, DEF14A)
# contain the form of that name and its "/A" amendment (conventions §2.1: an amendment is the
# form with the suffix "/A"; availability_rules.v1.1 tracked_forms.unsupported_periodic lists
# 20-F/A and 40-F/A with their originals). EDGAR reports the definitive proxy statement as
# "DEF 14A"; both spellings map to the DEF14A family. Everything else is OTHER.
FORM_FAMILY_MEMBERS: dict[FormFamily, frozenset[str]] = {
    FormFamily.form_10k: frozenset({"10-K", "10-K/A", "10-KT", "10-KT/A", "10-K405", "10-K405/A"}),
    FormFamily.form_10q: frozenset({"10-Q", "10-Q/A", "10-QT", "10-QT/A"}),
    FormFamily.form_8k: frozenset({"8-K", "8-K/A"}),
    FormFamily.NT: frozenset({"NT 10-K", "NT 10-K/A", "NT 10-Q", "NT 10-Q/A"}),
    FormFamily.form_20f: frozenset({"20-F", "20-F/A"}),
    FormFamily.form_40f: frozenset({"40-F", "40-F/A"}),
    FormFamily.form_6k: frozenset({"6-K", "6-K/A"}),
    FormFamily.DEF14A: frozenset({"DEF14A", "DEF 14A"}),
    FormFamily.DEREG: frozenset({"15-12B", "15-12B/A", "15-12G", "15-12G/A", "15-15D", "15-15D/A"}),
    FormFamily.DELIST: frozenset({"25", "25/A", "25-NSE", "25-NSE/A"}),
}
_FAMILY_BY_FORM: dict[str, FormFamily] = {
    form: family for family, forms in FORM_FAMILY_MEMBERS.items() for form in forms
}


def form_family_of(form: str) -> FormFamily:
    """The ``FormFamily`` of an SEC form type as reported (conventions §3.3); ``OTHER`` if none.

    The match is exact after trimming surrounding whitespace: SEC form types are stored exactly
    as reported and are never case-folded.
    """
    return _FAMILY_BY_FORM.get(form.strip(), FormFamily.OTHER)


def is_amendment_form(form: str) -> bool:
    """``is_amendment``: the form type carries the suffix ``/A`` (conventions §2.1)."""
    return form.strip().endswith("/A")


# --- Filing (F §4.3) -------------------------------------------------------------------------

with warnings.catch_warnings():
    # F §4.3 names the field ``validate`` (the pipeline stage). pydantic warns that it shadows
    # the deprecated ``BaseModel.validate`` classmethod, which nothing in CII calls.
    warnings.filterwarnings("ignore", message='Field name "validate" in "StageStatusSet" shadows')

    class StageStatusSet(ContractModel):
        fetch: StageStatus
        parse: StageStatus
        validate: StageStatus  # type: ignore[assignment]  # shadows BaseModel.validate
        index: StageStatus


class FilingIssuerLink(ContractModel):
    issuer_id: UUID
    cik: CIK
    evidence: FilingIssuerEvidence
    header_filer_ordinal: int | None


class ArchiveProbe(ContractModel):
    """One candidate probe of G §2.1; element of ``filing.archive_resolution_attempts``."""

    ordinal: int = Field(ge=1)
    cik: CIK
    http_status: int | None
    outcome: Literal["accepted", "not_found", "header_mismatch", "transient"]  # ArchiveProbeOutcome
    at: AwareDatetime


class ArchiveCandidate(ContractModel):
    """C-07."""

    ordinal: int = Field(ge=1)
    cik: CIK
    # ArchiveCandidateSource
    source: Literal["submitter_linked", "catalogued_link", "submitter_unlinked_probe"]


class ArchiveCandidatePlan(ContractModel):
    """C-07; persisted in ``filing.archive_candidates``."""

    rule_version: Literal["archive_candidates@2.0.0"]
    submitter_cik: CIK | None
    candidates: list[ArchiveCandidate]  # canonical order; ordinals 1..n
    # {value, reason: invalid_cik | duplicate | known_non_filer_submitter, role}
    excluded: list[dict[str, str]]
    # set after acceptance; basis = first_accepted_in_canonical_order
    selected: ArchiveCandidate | None = None

    @model_validator(mode="after")
    def _ordinals_are_one_to_n(self) -> ArchiveCandidatePlan:
        if [c.ordinal for c in self.candidates] != list(range(1, len(self.candidates) + 1)):
            raise ValueError("candidate ordinals must be 1..n in canonical order")
        return self


_DEFINITIVE_REJECTIONS = ("not_found", "header_mismatch")


class ArchiveCikResolution(ContractModel):
    accession_number: Accession
    submitter_cik: CIK
    status: ArchiveCikStatus  # verified | failed | unresolved (retry pending)
    archive_cik: CIK | None
    submitter_is_filer: bool | None
    header_artifact_id: UUID | None
    plan: ArchiveCandidatePlan
    probes: list[ArchiveProbe]
    # SEC_ARCHIVE_PATH_UNRESOLVED (all rejected) or the transient SEC_* code
    error_code: ErrorCode | None

    @model_validator(mode="after")
    def _status_matches_probes(self) -> ArchiveCikResolution:
        # Only the last probe may be accepted or transient: an accepted probe ends the attempt,
        # and a transient probe aborts it without trying the next candidate (G §2.1).
        if any(probe.outcome not in _DEFINITIVE_REJECTIONS for probe in self.probes[:-1]):
            raise ValueError("every probe before the last one must be not_found or header_mismatch")
        accepted = bool(self.probes) and self.probes[-1].outcome == "accepted"
        if self.status is ArchiveCikStatus.verified:
            if self.archive_cik is None or self.header_artifact_id is None or not accepted:
                raise ValueError(
                    "status verified needs archive_cik, header_artifact_id and an accepted last "
                    "probe"
                )
            if self.probes[-1].cik != self.archive_cik:
                raise ValueError("archive_cik must be the CIK of the accepted probe")
        elif self.archive_cik is not None or self.header_artifact_id is not None or accepted:
            raise ValueError(
                "archive_cik, header_artifact_id and an accepted probe are set only when status "
                "is verified"
            )
        return self


class ProcessingVersions(ContractModel):
    """``filing.processing_versions``: ``{parser, sectioner, chunkers[], serving_index}``.

    Not defined in F; the fields are the ones the DDL comment names. The column defaults to
    ``{}``, so every field has an empty default.
    """

    parser: str | None = None
    sectioner: str | None = None
    chunkers: list[str] = Field(default_factory=list)
    serving_index: IndexId | None = None


class Filing(ContractModel):
    filing_id: UUID
    accession_number: Accession
    form: str
    form_family: FormFamily
    is_amendment: bool
    filing_date: date
    report_date: date | None
    items: list[str]
    primary_document: DocumentName | None
    primary_doc_description: str | None
    is_xbrl: bool | None
    is_inline_xbrl: bool | None
    submitter_cik: CIK  # accession prefix; may be a filing agent
    submitter_is_filer: bool | None
    archive_cik: CIK | None  # the only CIK used in Archive URLs
    archive_cik_status: ArchiveCikStatus
    linked_issuers: list[FilingIssuerLink]
    header_filers: list[HeaderFiler]  # empty until resolved
    sec_filing_index_url: ArchiveUrl | None
    sec_primary_document_url: ArchiveUrl | None
    sec_filing_directory_url: ArchiveUrl | None  # all None unless archive_cik_status == verified
    sec_presence: SecPresence
    amends_filing_id: UUID | None
    stage_status: StageStatusSet
    last_successful_stage: LastSuccessfulStage
    last_error_code: ErrorCode | None
    processing_versions: ProcessingVersions

    @model_validator(mode="after")
    def _archive_consistency(self) -> Filing:
        if self.submitter_cik != self.accession_number[:10]:
            # DDL: submitter_cik is generated as left(accession_number, 10).
            raise ValueError("submitter_cik must be the first 10 digits of the accession number")
        urls = (
            self.sec_filing_index_url,
            self.sec_primary_document_url,
            self.sec_filing_directory_url,
        )
        verified = self.archive_cik_status is ArchiveCikStatus.verified
        if (self.archive_cik is not None) != verified:  # DDL ck_archive_verified
            raise ValueError("archive_cik is set if and only if archive_cik_status is verified")
        if self.archive_cik is None:  # DDL ck_urls_need_archive
            if any(url is not None for url in urls):
                raise ValueError("SEC Archive URLs are set only for a verified archive CIK")
            return self
        if self.sec_filing_index_url is None or self.sec_filing_directory_url is None:
            raise ValueError("a verified filing has its filing index and directory URLs")
        directory = archive_directory_url(self.archive_cik, self.accession_number)
        if (  # DDL ck_archive_url_cik
            self.sec_filing_directory_url != directory
            or not self.sec_filing_index_url.startswith(directory)
            or (
                self.sec_primary_document_url is not None
                and not self.sec_primary_document_url.startswith(directory)
            )
        ):
            raise ValueError(
                "SEC Archive URLs must lie in the directory of the verified archive CIK"
            )
        return self


def archive_directory_url(archive_cik: str, accession: str) -> str:
    """The accession directory URL the DDL constraint ``ck_archive_url_cik`` requires.

    ``https://www.sec.gov/Archives/edgar/data/{cik_int}/{accession_nodash}/``. This is the
    constraint's expression, for validation; ``cii.sec.urls`` stays the only URL builder.
    """
    return (
        f"https://www.sec.gov/Archives/edgar/data/{cik_int(archive_cik)}/"
        f"{accession_nodash(accession)}/"
    )


class FilingRef(ContractModel):
    filing_id: UUID
    accession_number: Accession
    form: str
    filing_date: date
    report_date: date | None
    archive_cik: CIK | None
    sec_primary_document_url: ArchiveUrl | None  # None until verified
    sec_filing_index_url: ArchiveUrl | None
    # other catalogued header filers (co-registrants)
    joint_filers: list[IssuerRef] = Field(default_factory=list)


# --- Artifacts and storage (F §4.3) ----------------------------------------------------------


class HttpProvenance(ContractModel):
    sec_source_url: SecUrl
    retrieved_at: AwareDatetime
    http_status: int
    etag: str | None
    last_modified: str | None
    content_type: str | None


class ProducerProvenance(ContractModel):
    producer_name: str
    producer_version: str
    producer_config_hash: Sha256


class StorageLocation(ContractModel):
    location_id: UUID
    artifact_id: UUID
    provider: StorageProvider
    bucket: str
    object_key: str
    storage_uri: StorageUri
    codec: StorageCodec
    stored_byte_size: int | None
    is_primary: bool
    retention_class: RetentionClass
    status: Literal["active", "missing", "deleted"]
    checksum_verified_at: AwareDatetime | None

    @model_validator(mode="after")
    def _storage_uri_is_generated(self) -> StorageLocation:
        # DDL: storage_uri is generated as provider || '://' || bucket || '/' || object_key.
        if self.storage_uri != f"{self.provider.value}://{self.bucket}/{self.object_key}":
            raise ValueError("storage_uri must equal provider://bucket/object_key")
        return self


_DERIVED_TYPES_WITH_PARENT = frozenset(
    {
        ArtifactType.normalized_document,
        ArtifactType.section_manifest,
        ArtifactType.chunk_set,
        ArtifactType.xbrl_fact_extract,
    }
)


class SourceArtifact(ContractModel):
    artifact_id: UUID
    artifact_class: ArtifactClass
    artifact_type: ArtifactType
    filing_id: UUID | None
    issuer_id: UUID | None
    document_name: str | None
    sec_document_type: str | None
    http: HttpProvenance | None  # required iff artifact_class == original
    producer: ProducerProvenance | None  # required iff artifact_class == derived
    derived_from_artifact_id: UUID | None
    mime_type: str
    byte_size: int = Field(ge=0)
    sha256: Sha256
    revision: int = Field(ge=1)
    supersedes_artifact_id: UUID | None
    status: ArtifactStatus
    primary_location: StorageLocation | None

    @model_validator(mode="after")
    def _provenance_by_class(self) -> SourceArtifact:
        original = self.artifact_class is ArtifactClass.original
        if (self.http is not None) != original:
            raise ValueError("http provenance is required if and only if the artifact is original")
        if (self.producer is not None) == original:
            raise ValueError(
                "producer provenance is required if and only if the artifact is derived"
            )
        if (
            self.artifact_type in _DERIVED_TYPES_WITH_PARENT
            and self.derived_from_artifact_id is None
        ):
            raise ValueError(
                f"a {self.artifact_type.value} artifact needs derived_from_artifact_id"
            )
        return self


class PrimaryDocumentRef(ContractModel):
    """Result of ``IngestionPipeline.fetch_primary``."""

    filing_id: UUID
    header: FilingDocumentList
    original_artifact_id: UUID
    normalized_artifact_id: UUID


# --- Corpus counts and retrieval readiness (F §4.3a) -----------------------------------------


class CorpusPlan(ContractModel):
    """G §6.2 (metadata only)."""

    rules_version: str
    corpus_start: date
    corpus_end: date
    issuer_ids: list[UUID]
    accessions: int  # level 1: distinct accessions
    planned_documents: int
    estimated_documents: int  # level 2; estimated = not yet refined by headers
    target_min: int
    target_max: int
    safety_margin: Decimal
    within_target: bool
    notes: list[str]


class CorpusCounts(ContractModel):
    """G §6.3 (verified; no index involved)."""

    corpus_manifest_id: UUID
    verified_documents: int
    excluded_documents: int
    by_exclusion_reason: dict[CorpusExclusionReason, int]
    by_form_family: dict[str, int]
    by_filing_year: dict[int, int]
    by_issuer: dict[UUID, int]
    co_registrant_documents: int
    target_min: int
    target_max: int


class CorpusReadiness(ContractModel):
    """G §6.5 (M6 exit criterion)."""

    corpus_manifest_id: UUID
    index_id: IndexId
    verified_documents: int
    retrieval_ready_documents: int
    not_ready: list[UUID]  # artifact IDs, each listed with its reason in the M6 report
    measured_at: AwareDatetime


# --- Registry operation models (F §2.4; not defined in F) ------------------------------------


class FilingQuery(ContractModel):
    """Filter of ``FilingRegistry.list_filings``; results are newest filing date first.

    The fields are those of the ``filing_registry_lookup`` tool (F §5), which this query serves.
    """

    issuer_ids: list[UUID] = Field(default_factory=list)  # empty = every issuer
    form_families: list[FormFamily] | None = None
    filing_date_from: date | None = None
    filing_date_to: date | None = None
    report_period_from: date | None = None
    report_period_to: date | None = None
    only_indexed: bool = False  # index_status == succeeded
    limit: int | None = Field(None, ge=1)


class FilingUpsertSummary(ContractModel):
    """Result of ``FilingRegistry.upsert_filings_from_submissions``."""

    issuer_id: UUID
    snapshot_artifact_id: UUID
    inserted: int = Field(ge=0)
    updated: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    skipped_untracked: int = Field(ge=0)  # form not in tracked_forms


class ArtifactVerification(ContractModel):
    """Result of ``ArtifactRegistry.verify``: stored bytes re-hashed against ``sha256``."""

    artifact_id: UUID
    location_id: UUID | None
    expected_sha256: Sha256
    actual_sha256: Sha256 | None  # None when the object could not be read
    ok: bool
    verified_at: AwareDatetime
    error_code: ErrorCode | None  # STORE_HASH_MISMATCH | STORE_NOT_FOUND | STORE_READ_FAILED

    @model_validator(mode="after")
    def _ok_means_equal_hashes(self) -> ArtifactVerification:
        if self.ok != (self.actual_sha256 == self.expected_sha256):
            raise ValueError("ok must be true exactly when actual_sha256 equals expected_sha256")
        if self.ok == (self.error_code is not None):
            raise ValueError("error_code is set exactly when the verification failed")
        return self


class ArtifactLineage(ContractModel):
    """One artifact of ``v_filing_lineage`` with its active section and chunk counts."""

    artifact: SourceArtifact
    section_count: int = Field(ge=0)
    chunk_count: int = Field(ge=0)


class FilingLineage(ContractModel):
    """Result of ``ArtifactRegistry.lineage``: a filing and its artifacts (``v_filing_lineage``)."""

    filing: Filing
    artifacts: list[ArtifactLineage]


class CorpusSelectionRules(ContractModel):
    """``corpus_manifest.selection_rules``: the resolved rules a plan was computed with.

    Not defined in F. The DDL names the content ("issuer criteria, forms, windows, 8-K items,
    exhibit allowlist, min text"); the field names are those of
    ``specs/corpus_selection.v1.0.yaml`` with the window resolved to dates.
    """

    rules_version: str
    corpus_start: date  # inclusive
    corpus_end: date  # inclusive
    classification_in: list[IndustryClassification]
    published_tier_in: list[PublishedTier]
    forms: list[str] = Field(min_length=1)
    eight_k_items: list[str]
    exhibit_type_patterns: list[str]
    verified_documents_min: int = Field(ge=0)
    verified_documents_max: int = Field(ge=0)
    planning_safety_margin: Decimal = Field(ge=0)
    min_normalized_chars: int = Field(ge=0)
    min_normalized_chars_8k_primary: int = Field(ge=0)

    @model_validator(mode="after")
    def _ranges_are_ordered(self) -> CorpusSelectionRules:
        if self.corpus_end < self.corpus_start:
            raise ValueError("corpus_end must not be before corpus_start")
        if self.verified_documents_max < self.verified_documents_min:
            raise ValueError("verified_documents_max must not be below verified_documents_min")
        return self


class CorpusManifestRecord(ContractModel):
    """Row of ``corpus_manifest`` (E §3.8)."""

    corpus_manifest_id: UUID
    name: str
    version: str
    status: CorpusStatus
    selection_rules: CorpusSelectionRules
    planned_document_count: int | None
    verified_document_count: int | None
    counts_breakdown: CorpusCounts | None  # None until the first recount
    manifest_artifact_id: UUID | None
    frozen_at: AwareDatetime | None
    frozen_by: str | None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _frozen_is_complete(self) -> CorpusManifestRecord:
        if self.status is CorpusStatus.frozen and (
            self.frozen_at is None
            or self.frozen_by is None
            or self.manifest_artifact_id is None
            or self.verified_document_count is None
        ):
            raise ValueError(
                "a frozen corpus manifest has frozen_at, frozen_by, manifest_artifact_id and "
                "verified_document_count"
            )
        return self


__all__ = [
    "FORM_FAMILY_MEMBERS",
    "ArchiveCandidate",
    "ArchiveCandidatePlan",
    "ArchiveCikResolution",
    "ArchiveProbe",
    "ArtifactLineage",
    "ArtifactVerification",
    "CorpusCounts",
    "CorpusManifestRecord",
    "CorpusPlan",
    "CorpusReadiness",
    "CorpusSelectionRules",
    "Filing",
    "FilingIssuerLink",
    "FilingLineage",
    "FilingQuery",
    "FilingRef",
    "FilingUpsertSummary",
    "HttpProvenance",
    "PrimaryDocumentRef",
    "ProcessingVersions",
    "ProducerProvenance",
    "SourceArtifact",
    "StageStatusSet",
    "StorageLocation",
    "archive_directory_url",
    "form_family_of",
    "is_amendment_form",
]
