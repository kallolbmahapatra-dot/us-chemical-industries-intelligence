"""``FilingRegistryService``: ``FilingRegistry``, ``FilingIssuerLinks`` and ``FilingAccessionLookup``
(F §2.4; G §2.1, §7.4, §9.3).

Guarantees
    * Submissions upsert (E §3.4): one ``filing`` row per accession (``filing_id_for``), one
      ``filing_issuer`` row per (filing, issuer) with ``evidence = submissions`` (or
      ``submissions_and_header`` once a verified header listed the issuer); ``form_family`` and
      ``is_amendment`` by conventions §3.3; empty ``reportDate`` stored as NULL; items split on
      commas; forms outside ``tracked_forms`` skipped and counted; an invalid
      ``primaryDocument`` is stored as NULL (it could never be used in a URL);
      ``first_seen_at`` / ``last_seen_at`` from the clock; idempotent.
    * Amendment links (G §9.3): an amendment gets ``amends_filing_id`` with basis
      ``heuristic_same_period`` when exactly one original of the same form family and
      ``report_date`` exists for the issuer; otherwise NULL. A ``manual`` link is never touched.
    * Stage bookkeeping (G §7.4): see ``set_stage_status``.
    * Archive candidates are a pure function (``archive.plan_archive_candidates``) of the
      submitter, the SET of linked CIKs and the known-non-filer flag.
    * ``record_archive_resolution`` writes, in one transaction, the archive columns, the Archive
      URLs built only by the injected ``ArchiveUrlBuilder`` (``EdgarUrls``) from the verified
      ``archive_cik``, every FILER section of the header, the ``filing_issuer`` evidence and
      ordinals, and ``submitter_is_filer``; rows always satisfy the ``ck_archive_*`` CHECKs.

Not done here: no SEC access, no business-day rule (the caller decides ``failed`` versus
``unresolved``), no ``ingestion_event`` rows (a submissions-linked CIK missing from the header
filers — ``SEC_FILER_SET_MISMATCH`` — is visible in the returned ``Filing``: its link keeps
``evidence = submissions`` and no ordinal).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from cii.contracts.base import JsonScalar
from cii.contracts.enums import (
    AmendsLinkBasis,
    ArchiveCikStatus,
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
    ArchiveProbe,
    Filing,
    FilingIssuerLink,
    FilingQuery,
    FilingUpsertSummary,
    ProcessingVersions,
    StageStatusSet,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import ACCESSION_RE, filing_id_for, issuer_id_for
from cii.contracts.sec_payloads import (
    FilingDocumentList,
    SubmissionsDoc,
    SubmissionsFilingRow,
    SubmissionsPage,
    SubmissionsRecent,
)
from cii.platform.clock import Clock
from cii.platform.request_cache import memo
from cii.registry.api import FilingAccessionLookup, FilingIssuerLinks, FilingRegistry
from cii.registry.archive import plan_archive_candidates
from cii.registry.models import (
    ArchiveUrlBuilder,
    FilingIssuerRow,
    FilingProcessingState,
    FilingRollup,
    FilingRow,
    FilingSlice,
    HeaderFilerRow,
)
from cii.registry.repo import FilingStore, FilingUnit

_STAGES: tuple[PipelineStage, ...] = (
    PipelineStage.fetch,
    PipelineStage.parse,
    PipelineStage.validate,
    PipelineStage.index,
)
_STATUS_FIELD = {
    PipelineStage.fetch: "fetch_status",
    PipelineStage.parse: "parse_status",
    PipelineStage.validate: "validate_status",
    PipelineStage.index: "index_status",
}
_QUARANTINE_AFTER = 2
_SMALLINT_MAX = 32767
# DocumentName (F §4.1), the same pattern as the ``filing.primary_document`` CHECK.
_DOCUMENT_NAME = re.compile(r"(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._\-]{0,199}")


def registry_error(
    code: ErrorCode, failure: str, message: str, *, retryable: bool = False
) -> StorageError:
    details: dict[str, JsonScalar] = {"component": "registry", "failure": failure}
    return StorageError(code, retryable=retryable, user_message=message, details=details)


def _not_found() -> StorageError:
    return registry_error(
        ErrorCode.STORE_NOT_FOUND, "filing_not_found", "The filing is not in the registry."
    )


def _valid_document_name(value: str | None) -> str | None:
    """``DocumentName`` (F §4.1) or ``None``; mirrors the ``filing.primary_document`` CHECK."""
    if value is None or _DOCUMENT_NAME.fullmatch(value) is None:
        return None
    return value


def _merge_evidence(
    current: FilingIssuerEvidence | None, add: FilingIssuerEvidence
) -> FilingIssuerEvidence:
    if current is None or current is add:
        return add
    return FilingIssuerEvidence.submissions_and_header


def _has(evidence: FilingIssuerEvidence, part: FilingIssuerEvidence) -> bool:
    return evidence is part or evidence is FilingIssuerEvidence.submissions_and_header


def to_filing(
    row: FilingRow, links: Iterable[FilingIssuerRow], filers: Iterable[HeaderFilerRow]
) -> Filing:
    ordered_links = sorted(
        links,
        key=lambda link: (link.header_filer_ordinal is None, link.header_filer_ordinal or 0,
                          link.cik),
    )
    return Filing(
        filing_id=row.filing_id,
        accession_number=row.accession_number,
        form=row.form,
        form_family=row.form_family,
        is_amendment=row.is_amendment,
        filing_date=row.filing_date,
        report_date=row.report_date,
        items=list(row.items),
        primary_document=row.primary_document,
        primary_doc_description=row.primary_doc_description,
        is_xbrl=row.is_xbrl,
        is_inline_xbrl=row.is_inline_xbrl,
        submitter_cik=row.submitter_cik,
        submitter_is_filer=row.submitter_is_filer,
        archive_cik=row.archive_cik,
        archive_cik_status=row.archive_cik_status,
        linked_issuers=[
            FilingIssuerLink(
                issuer_id=link.issuer_id,
                cik=link.cik,
                evidence=link.evidence,
                header_filer_ordinal=link.header_filer_ordinal,
            )
            for link in ordered_links
        ],
        header_filers=[f.filer for f in sorted(filers, key=lambda f: f.filer.ordinal)],
        sec_filing_index_url=row.sec_filing_index_url,
        sec_primary_document_url=row.sec_primary_document_url,
        sec_filing_directory_url=row.sec_filing_directory_url,
        sec_presence=row.sec_presence,
        amends_filing_id=row.amends_filing_id,
        stage_status=StageStatusSet(
            fetch=row.fetch_status,
            parse=row.parse_status,
            validate=row.validate_status,
            index=row.index_status,
        ),
        last_successful_stage=row.last_successful_stage,
        last_error_code=row.last_error_code,
        processing_versions=row.processing_versions,
    )


class FilingRegistryService:
    """``FilingRegistry`` + ``FilingIssuerLinks`` + ``FilingAccessionLookup`` over a ``FilingStore``."""

    def __init__(self, store: FilingStore, *, urls: ArchiveUrlBuilder, clock: Clock) -> None:
        self._store = store
        self._urls = urls
        self._clock = clock

    def __repr__(self) -> str:
        return "FilingRegistryService()"

    # --- reads ------------------------------------------------------------------------------

    def _load(self, unit: FilingUnit, row: FilingRow) -> Filing:
        return to_filing(row, unit.links([row.filing_id]), unit.header_filers([row.filing_id]))

    def _row(self, unit: FilingUnit, ref: UUID | str, *, for_update: bool = False) -> FilingRow:
        row: FilingRow | None = None
        if isinstance(ref, UUID):
            row = unit.get(ref, for_update=for_update)
        elif isinstance(ref, str) and ACCESSION_RE.fullmatch(ref):
            row = unit.get_by_accession(ref)
        if row is None:
            raise _not_found()
        return row

    def get_filing(self, ref: UUID | str) -> Filing:
        return memo(("filing", str(ref)), lambda: self._get_filing(ref))

    def _get_filing(self, ref: UUID | str) -> Filing:
        with self._store.unit() as unit:
            return self._load(unit, self._row(unit, ref))

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        return memo(("filings", q.model_dump_json()), lambda: self._list_filings(q))

    def _list_filings(self, q: FilingQuery) -> list[Filing]:
        with self._store.unit() as unit:
            return self._hydrate(unit, unit.query(q))

    @staticmethod
    def _hydrate(unit: FilingUnit, rows: Sequence[FilingRow]) -> list[Filing]:
        ids = [row.filing_id for row in rows]
        links: dict[UUID, list[FilingIssuerRow]] = {fid: [] for fid in ids}
        filers: dict[UUID, list[HeaderFilerRow]] = {fid: [] for fid in ids}
        for link in unit.links(ids):
            links[link.filing_id].append(link)
        for filer in unit.header_filers(ids):
            filers[filer.filing_id].append(filer)
        return [to_filing(row, links[row.filing_id], filers[row.filing_id]) for row in rows]

    def page_filings(
        self,
        q: FilingQuery,
        *,
        forms: Sequence[str] | None = None,
        index_requested: bool | None = None,
        unindexed_processing: Sequence[str] | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Filing]:
        """One page of ``list_filings`` (same order) narrowed by ``FilingSlice`` filters."""
        s = _slice(forms, index_requested, unindexed_processing)
        with self._store.unit() as unit:
            return self._hydrate(unit, unit.page(q, s, max(offset, 0), max(limit, 0)))

    def count_filings(
        self,
        q: FilingQuery,
        *,
        forms: Sequence[str] | None = None,
        index_requested: bool | None = None,
        unindexed_processing: Sequence[str] | None = None,
    ) -> int:
        """How many filings ``page_filings`` pages through (``q.limit`` is ignored)."""
        with self._store.unit() as unit:
            return unit.count(q, _slice(forms, index_requested, unindexed_processing))

    def form_rollup(self, issuer_ids: Sequence[UUID]) -> FilingRollup:
        """Per-form counts over the filings linked to ``issuer_ids``, computed in the store."""
        with self._store.unit() as unit:
            return unit.rollup(issuer_ids)

    def filing_ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
        """``filing_id`` per registered accession, in one read; malformed or unregistered accessions
        are absent. The same answer as ``get_filing(accession).filing_id`` for each accession, without
        loading the filings (the Company Facts projection links ~65 accessions per issuer)."""
        wanted = sorted({a for a in accessions if ACCESSION_RE.fullmatch(a)})
        if not wanted:
            return {}
        with self._store.unit() as unit:
            return unit.ids_by_accession(wanted)

    def issuer_ids_for(self, filing_ids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        """Every linked issuer per filing (header order first, then CIK); ``[]`` when none."""
        with self._store.unit() as unit:
            found = unit.links(list(filing_ids))
        out: dict[UUID, list[FilingIssuerRow]] = {fid: [] for fid in filing_ids}
        for link in found:
            out.setdefault(link.filing_id, []).append(link)
        return {
            fid: [
                link.issuer_id
                for link in sorted(
                    links,
                    key=lambda link: (link.header_filer_ordinal is None,
                                      link.header_filer_ordinal or 0, link.cik),
                )
            ]
            for fid, links in out.items()
        }

    def processing_state(self, filing_id: UUID) -> FilingProcessingState:
        """Stage bookkeeping and archive provenance (not part of the ``Filing`` contract)."""
        with self._store.unit() as unit:
            row = self._row(unit, filing_id)
        return FilingProcessingState(
            filing_id=row.filing_id,
            retry_count=row.retry_count,
            last_error_code=row.last_error_code,
            last_error_at=row.last_error_at,
            quarantined_at=row.quarantined_at,
            quarantine_reason=row.quarantine_reason,
            first_seen_at=row.first_seen_at,
            last_seen_at=row.last_seen_at,
            amends_link_basis=row.amends_link_basis,
            archive_cik_verified_at=row.archive_cik_verified_at,
            archive_header_artifact_id=row.archive_header_artifact_id,
            archive_candidates=row.archive_candidates,
            archive_resolution_attempts=list(row.archive_resolution_attempts),
        )

    # --- submissions ------------------------------------------------------------------------

    def upsert_filings_from_submissions(
        self,
        issuer_id: UUID,
        cik: str,
        doc: SubmissionsDoc,
        snapshot_artifact_id: UUID,
        *,
        tracked_forms: set[str],
    ) -> FilingUpsertSummary:
        if doc.cik != cik:
            raise SecError(
                ErrorCode.SEC_SCHEMA_MISMATCH,
                retryable=False,
                user_message="The submissions document belongs to another CIK.",
                details={"component": "registry", "failure": "cik_mismatch"},
            )
        return self._upsert(issuer_id, cik, doc.filings.recent, snapshot_artifact_id,
                            tracked_forms)

    def upsert_filings_from_page(
        self,
        issuer_id: UUID,
        cik: str,
        page: SubmissionsPage,
        snapshot_artifact_id: UUID,
        *,
        tracked_forms: set[str],
    ) -> FilingUpsertSummary:
        """The same upsert for a ``filings.files[]`` page (older filings, G §2 table)."""
        return self._upsert(issuer_id, cik, page, snapshot_artifact_id, tracked_forms)

    def _rows(self, recent: SubmissionsRecent) -> list[SubmissionsFilingRow]:
        rows: list[SubmissionsFilingRow] | None = None
        try:
            rows = list(recent.rows())
        except ValueError:  # pydantic's ValidationError is a ValueError
            rows = None
        if rows is None:
            raise SecError(
                ErrorCode.SEC_SCHEMA_MISMATCH,
                retryable=False,
                user_message="The submissions document does not match the expected format.",
                details={"component": "registry", "failure": "submissions_rows_invalid"},
            )
        return rows

    def _upsert(
        self,
        issuer_id: UUID,
        cik: str,
        recent: SubmissionsRecent,
        snapshot_artifact_id: UUID,
        tracked_forms: set[str],
    ) -> FilingUpsertSummary:
        if issuer_id != issuer_id_for(cik):
            raise registry_error(
                ErrorCode.STORE_WRITE_FAILED,
                "issuer_cik_mismatch",
                "The issuer identifier does not belong to the CIK.",
            )
        tracked = {form.strip() for form in tracked_forms}
        seen: set[str] = set()
        selected: list[SubmissionsFilingRow] = []
        skipped = 0
        for item in self._rows(recent):
            if item.form.strip() not in tracked:
                skipped += 1
            elif item.accession_number not in seen:
                seen.add(item.accession_number)
                selected.append(item)
        now = self._clock.now()
        inserted = updated = unchanged = 0
        # Read every selected filing and its links in two statements and write in three, instead of four round
        # trips per filing (daily monitor run 47280044395: ~0.95 s per filing from a GitHub-hosted runner). The
        # decisions per filing are unchanged; filings are written before their links (foreign key).
        filing_ids = [filing_id_for(item.accession_number) for item in selected]
        with self._store.unit() as unit:
            existing_rows = unit.get_many(filing_ids, for_update=True)
            own_links = {
                link.filing_id: link for link in unit.links(filing_ids) if link.issuer_id == issuer_id
            }
            inserts: list[FilingRow] = []
            updates: list[FilingRow] = []
            link_rows: list[FilingIssuerRow] = []
            for filing_id, item in zip(filing_ids, selected, strict=True):
                desired = self._row_from_submissions(filing_id, item, now)
                existing = existing_rows.get(filing_id)
                link = own_links.get(filing_id)
                link_changed = link is None or not _has(
                    link.evidence, FilingIssuerEvidence.submissions
                )
                if existing is None:
                    inserts.append(desired)
                    inserted += 1
                else:
                    changed = (
                        existing.metadata() != desired.metadata()
                        or existing.sec_presence is not SecPresence.listed
                    )
                    updates.append(
                        replace(
                            existing,
                            **_metadata_fields(desired),
                            sec_presence=SecPresence.listed,
                            last_seen_at=now,
                        )
                    )
                    if changed or link_changed:
                        updated += 1
                    else:
                        unchanged += 1
                link_rows.append(
                    FilingIssuerRow(
                        filing_id=filing_id,
                        issuer_id=issuer_id,
                        cik=cik,
                        evidence=_merge_evidence(
                            link.evidence if link else None, FilingIssuerEvidence.submissions
                        ),
                        header_filer_ordinal=link.header_filer_ordinal if link else None,
                        first_seen_at=link.first_seen_at if link else now,
                    )
                )
            unit.insert_many(inserts)
            unit.update_many(updates)
            unit.upsert_links(link_rows)
            self._relink_amendments(unit, issuer_id)
        return FilingUpsertSummary(
            issuer_id=issuer_id,
            snapshot_artifact_id=snapshot_artifact_id,
            inserted=inserted,
            updated=updated,
            unchanged=unchanged,
            skipped_untracked=skipped,
        )

    def _row_from_submissions(
        self, filing_id: UUID, item: SubmissionsFilingRow, now: datetime
    ) -> FilingRow:
        form = item.form.strip()
        return FilingRow(
            filing_id=filing_id,
            accession_number=item.accession_number,
            form=form,
            form_family=form_family_of(form),
            is_amendment=is_amendment_form(form),
            filing_date=item.filing_date,
            report_date=item.report_date,
            acceptance_datetime_raw=item.acceptance_datetime_raw,
            act=item.act,
            file_number=item.file_number,
            film_number=item.film_number,
            items=tuple(item.items),
            sec_reported_size=item.sec_reported_size,
            is_xbrl=item.is_xbrl,
            is_inline_xbrl=item.is_inline_xbrl,
            primary_document=_valid_document_name(item.primary_document),
            primary_doc_description=item.primary_doc_description,
            first_seen_at=now,
            last_seen_at=now,
        )

    def _relink_amendments(self, unit: FilingUnit, issuer_id: UUID) -> None:
        rows = unit.issuer_filings(issuer_id)
        originals: dict[tuple[Any, Any], list[UUID]] = {}
        for row in rows:
            if not row.is_amendment and row.report_date is not None:
                originals.setdefault((row.form_family, row.report_date), []).append(row.filing_id)
        for row in rows:
            if not row.is_amendment or row.amends_link_basis is AmendsLinkBasis.manual:
                continue
            candidates = (
                originals.get((row.form_family, row.report_date), [])
                if row.report_date is not None
                else []
            )
            target = candidates[0] if len(candidates) == 1 else None
            basis = AmendsLinkBasis.heuristic_same_period if target is not None else None
            if (row.amends_filing_id, row.amends_link_basis) != (target, basis):
                unit.update(replace(row, amends_filing_id=target, amends_link_basis=basis))

    # --- stages (G §7.4) --------------------------------------------------------------------

    def set_stage_status(
        self,
        filing_id: UUID,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None:
        """Set ``<stage>_status`` and the G §7.4 bookkeeping.

        * ``succeeded``: ``last_successful_stage = stage``; the failure streak (``retry_count``,
          ``last_error_code``, ``last_error_at``) is reset unless a later stage is still
          ``failed`` (re-running earlier stages of a filing whose later stage failed does not
          forget that failure).
        * ``failed`` (terminal failures only; retryable ones are re-queued by the job queue):
          ``retry_count`` counts consecutive failures with the same code, ``last_error_code`` /
          ``last_error_at`` are set; the second failure with the same code quarantines the
          filing (``quarantined_at``, ``quarantine_reason`` = the code).
        * other statuses only change the status column.
        * ``versions``: the given non-empty fields replace those of ``processing_versions``.
        """
        now = self._clock.now()
        with self._store.unit() as unit:
            row = self._row(unit, filing_id, for_update=True)
            changes: dict[str, Any] = {_STATUS_FIELD[stage]: status}
            if status is StageStatus.succeeded:
                changes["last_successful_stage"] = LastSuccessfulStage(stage.value)
                later = _STAGES[_STAGES.index(stage) + 1 :]
                if not any(
                    getattr(row, _STATUS_FIELD[s]) is StageStatus.failed for s in later
                ):
                    changes.update(retry_count=0, last_error_code=None, last_error_at=None)
            elif status is StageStatus.failed:
                code = error.code if error is not None else None
                same = code is not None and code is row.last_error_code and row.retry_count >= 1
                count = min(row.retry_count + 1, _SMALLINT_MAX) if same else 1
                changes.update(retry_count=count, last_error_code=code, last_error_at=now)
                if code is not None and count >= _QUARANTINE_AFTER and row.quarantined_at is None:
                    changes.update(quarantined_at=now, quarantine_reason=code.value)
            if versions is not None:
                current = row.processing_versions
                changes["processing_versions"] = ProcessingVersions(
                    parser=versions.parser or current.parser,
                    sectioner=versions.sectioner or current.sectioner,
                    chunkers=list(versions.chunkers) or list(current.chunkers),
                    serving_index=versions.serving_index or current.serving_index,
                )
            unit.update(replace(row, **changes))

    def clear_quarantine(self, filing_id: UUID) -> None:
        """Operator action after fixing the cause (G §7.4): the streak starts again."""
        with self._store.unit() as unit:
            row = self._row(unit, filing_id, for_update=True)
            unit.update(
                replace(row, quarantined_at=None, quarantine_reason=None, retry_count=0)
            )

    # --- archive CIK (G §2.1) ---------------------------------------------------------------

    def archive_candidates(self, filing_id: UUID) -> ArchiveCandidatePlan:
        with self._store.unit() as unit:
            row = self._row(unit, filing_id)
            linked = [link.cik for link in unit.links([filing_id])]
        return plan_archive_candidates(
            row.submitter_cik,
            linked,
            submitter_known_non_filer=row.submitter_is_filer is False,
        )

    def record_archive_resolution(
        self, filing_id: UUID, res: ArchiveCikResolution, header: FilingDocumentList | None
    ) -> Filing:
        now = self._clock.now()
        with self._store.unit() as unit:
            row = self._row(unit, filing_id, for_update=True)
            if res.accession_number != row.accession_number or res.submitter_cik != (
                row.submitter_cik
            ):
                raise registry_error(
                    ErrorCode.STORE_WRITE_FAILED,
                    "resolution_accession_mismatch",
                    "The archive resolution belongs to another filing.",
                )
            attempts = row.archive_resolution_attempts + tuple(res.probes)
            if res.status is ArchiveCikStatus.verified:
                updated = self._verified(unit, row, res, header, attempts, now)
            elif res.status is ArchiveCikStatus.failed:
                updated = replace(
                    row,
                    archive_cik=None,
                    archive_cik_status=ArchiveCikStatus.failed,
                    archive_cik_verified_at=None,
                    archive_header_artifact_id=None,
                    sec_filing_index_url=None,
                    sec_primary_document_url=None,
                    sec_filing_directory_url=None,
                    archive_resolution_attempts=attempts,
                    archive_candidates=res.plan,
                )
            elif row.archive_cik_status is ArchiveCikStatus.verified:
                # A transient failure while re-probing never undoes a verified selection.
                updated = replace(row, archive_resolution_attempts=attempts)
            else:
                updated = replace(
                    row,
                    archive_cik_status=ArchiveCikStatus.unresolved,
                    archive_resolution_attempts=attempts,
                    archive_candidates=res.plan,
                )
            unit.update(updated)
            return self._load(unit, updated)

    def _verified(
        self,
        unit: FilingUnit,
        row: FilingRow,
        res: ArchiveCikResolution,
        header: FilingDocumentList | None,
        attempts: tuple[ArchiveProbe, ...],
        now: datetime,
    ) -> FilingRow:
        archive_cik = res.archive_cik
        assert archive_cik is not None and res.header_artifact_id is not None  # contract rule
        filer_ciks = [filer.cik for filer in header.filers] if header is not None else []
        if header is None or header.accession_number != row.accession_number or (
            archive_cik not in filer_ciks
        ):
            raise SecError(
                ErrorCode.SEC_ARCHIVE_HEADER_MISMATCH,
                retryable=False,
                user_message="The filing header does not confirm the archive CIK.",
                details={"component": "registry", "failure": "header_does_not_confirm"},
            )
        accession = row.accession_number
        primary = (
            self._urls.document(archive_cik, accession, row.primary_document)
            if row.primary_document is not None
            else None
        )
        selected = res.plan.selected or next(
            (c for c in res.plan.candidates if c.cik == archive_cik), None
        )
        updated = replace(
            row,
            archive_cik=archive_cik,
            archive_cik_status=ArchiveCikStatus.verified,
            archive_cik_verified_at=now,
            archive_header_artifact_id=res.header_artifact_id,
            archive_resolution_attempts=attempts,
            archive_candidates=res.plan.model_copy(update={"selected": selected}),
            sec_filing_directory_url=self._urls.filing_directory(archive_cik, accession),
            sec_filing_index_url=self._urls.filing_index_page(archive_cik, accession),
            sec_primary_document_url=primary,
            submitter_is_filer=row.submitter_cik in filer_ciks,
        )
        _require_consistent_archive_columns(updated)
        issuers = unit.issuer_ids_by_cik(filer_ciks)
        unit.replace_header_filers(
            row.filing_id,
            [
                HeaderFilerRow(
                    filing_id=row.filing_id,
                    filer=filer,
                    issuer_id=issuers.get(filer.cik),
                    header_artifact_id=res.header_artifact_id,
                )
                for filer in header.filers
            ],
        )
        existing = {link.issuer_id: link for link in unit.links([row.filing_id])}
        header_issuers: set[UUID] = set()
        for filer in header.filers:
            issuer_id = issuers.get(filer.cik)
            if issuer_id is None:
                continue  # an uncatalogued co-registrant: header row only
            header_issuers.add(issuer_id)
            link = existing.get(issuer_id)
            unit.upsert_link(
                FilingIssuerRow(
                    filing_id=row.filing_id,
                    issuer_id=issuer_id,
                    cik=filer.cik,
                    evidence=(
                        FilingIssuerEvidence.submissions_and_header
                        if link is not None
                        and _has(link.evidence, FilingIssuerEvidence.submissions)
                        else FilingIssuerEvidence.header
                    ),
                    header_filer_ordinal=filer.ordinal,
                    first_seen_at=link.first_seen_at if link else now,
                )
            )
        for issuer_id, link in existing.items():
            if issuer_id not in header_issuers and link.header_filer_ordinal is not None:
                unit.upsert_link(replace(link, header_filer_ordinal=None))
        return updated


def _require_consistent_archive_columns(row: FilingRow) -> None:
    """Re-check ``ck_archive_*`` through the ``Filing`` contract before anything is written."""
    consistent = True
    try:
        to_filing(row, [], [])
    except ValueError:  # pydantic's ValidationError
        consistent = False
    if not consistent:
        raise registry_error(
            ErrorCode.STORE_WRITE_FAILED,
            "archive_columns_inconsistent",
            "The archive columns of the filing would be inconsistent.",
        )


def _metadata_fields(row: FilingRow) -> dict[str, Any]:
    return {
        "form": row.form,
        "form_family": row.form_family,
        "is_amendment": row.is_amendment,
        "filing_date": row.filing_date,
        "report_date": row.report_date,
        "acceptance_datetime_raw": row.acceptance_datetime_raw,
        "act": row.act,
        "file_number": row.file_number,
        "film_number": row.film_number,
        "items": row.items,
        "sec_reported_size": row.sec_reported_size,
        "is_xbrl": row.is_xbrl,
        "is_inline_xbrl": row.is_inline_xbrl,
        "primary_document": row.primary_document,
        "primary_doc_description": row.primary_doc_description,
    }


if TYPE_CHECKING:  # static proof that the service satisfies the Protocols of api.py
    _registry: type[FilingRegistry] = FilingRegistryService
    _links: type[FilingIssuerLinks] = FilingRegistryService
    _accessions: type[FilingAccessionLookup] = FilingRegistryService


def _slice(
    forms: Sequence[str] | None, index_requested: bool | None, unindexed: Sequence[str] | None
) -> FilingSlice:
    return FilingSlice(
        forms=tuple(forms) if forms is not None else None,
        index_requested=index_requested,
        unindexed_processing=tuple(unindexed) if unindexed is not None else None,
    )

__all__ = ["FilingRegistryService", "registry_error", "to_filing"]

