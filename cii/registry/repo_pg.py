"""PostgreSQL registry repositories (conventions §3; DDL ``0004_registry.sql``, E §3.4).

SQLAlchemy Core ``text()`` statements with bound parameters only, executed inside
``TransactionalDatabase.transaction()``: one unit of work = one database transaction (commit on
success, rollback on any error; driver errors leave as sanitized ``StorageError``). Table and column
names are constants of this file; caller values are always parameters. Idempotency uses
``INSERT … ON CONFLICT`` (never a caught unique violation). Runs as ``cii_worker`` in production
(the role that owns pipeline writes, E §3.13).
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from cii.contracts.enums import (
    AmendsLinkBasis,
    ArchiveCikStatus,
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    FilingIssuerEvidence,
    FormFamily,
    LastSuccessfulStage,
    RetentionClass,
    SecPresence,
    StageStatus,
    StorageCodec,
    StorageLocationStatus,
    StorageProvider,
)
from cii.contracts.filing import (
    ArchiveCandidatePlan,
    ArchiveProbe,
    FilingQuery,
    HttpProvenance,
    ProcessingVersions,
    ProducerProvenance,
    SourceArtifact,
    StorageLocation,
)
from cii.contracts.sec_payloads import HeaderFiler
from cii.platform.db import TransactionalDatabase
from cii.registry.archive import SELECTION_BASIS
from cii.registry.models import (
    FilingIssuerRow,
    FilingRollup,
    FilingRow,
    FilingSlice,
    FormRollup,
    HeaderFilerRow,
)
from cii.registry.repo import ArtifactUnit, FilingUnit, artifact_sort_key

# --- JSON columns ------------------------------------------------------------------------------


def _plan_to_json(plan: ArchiveCandidatePlan | None) -> str:
    if plan is None:
        return "{}"
    data = plan.model_dump(mode="json")
    if data.get("selected") is not None:
        data["selected"]["basis"] = SELECTION_BASIS
    return json.dumps(data, sort_keys=True)


def _plan_from_json(value: Any) -> ArchiveCandidatePlan | None:
    if not value:
        return None
    data = dict(value)
    selected = data.get("selected")
    if isinstance(selected, Mapping):
        data["selected"] = {k: v for k, v in selected.items() if k != "basis"}
    return ArchiveCandidatePlan.model_validate(data)


def _probes_to_json(probes: Sequence[ArchiveProbe]) -> str:
    return json.dumps([probe.model_dump(mode="json") for probe in probes])


def _versions_to_json(versions: ProcessingVersions) -> str:
    return json.dumps(versions.model_dump(mode="json", exclude_defaults=True), sort_keys=True)


# --- filings -----------------------------------------------------------------------------------

_FILING_COLUMNS = (
    "filing_id, accession_number, form, form_family, is_amendment, filing_date, report_date, "
    "acceptance_datetime_raw, act, file_number, film_number, items, sec_reported_size, is_xbrl, "
    "is_inline_xbrl, primary_document, primary_doc_description, submitter_is_filer, archive_cik, "
    "archive_cik_status, archive_cik_verified_at, archive_header_artifact_id, "
    "archive_resolution_attempts, archive_candidates, sec_filing_index_url, "
    "sec_primary_document_url, sec_filing_directory_url, sec_presence, amends_filing_id, "
    "amends_link_basis, fetch_status, parse_status, validate_status, index_status, "
    "last_successful_stage, processing_versions, quarantined_at, quarantine_reason, retry_count, "
    "last_error_code, last_error_at, first_seen_at, last_seen_at"
)
_F_COLUMNS = ", ".join(f"f.{name.strip()}" for name in _FILING_COLUMNS.split(","))

_SELECT_FILING = text(f"SELECT {_FILING_COLUMNS} FROM cii.filing WHERE filing_id = :filing_id")
_SELECT_FILING_FOR_UPDATE = text(
    f"SELECT {_FILING_COLUMNS} FROM cii.filing WHERE filing_id = :filing_id FOR UPDATE"
)
_SELECT_FILING_BY_ACCESSION = text(
    f"SELECT {_FILING_COLUMNS} FROM cii.filing WHERE accession_number = :accession"
)
# One statement for every accession of a Company Facts projection (served by the unique index on
# accession_number).
_SELECT_IDS_BY_ACCESSION = text(
    "SELECT accession_number, filing_id FROM cii.filing "
    "WHERE accession_number = ANY(CAST(:accessions AS char(20)[]))"
)
# Batched reads for the submissions upsert. Rows are locked in filing_id order, so two writers locking the same
# filings never wait on each other in opposite orders.
_SELECT_FILINGS = text(
    f"SELECT {_FILING_COLUMNS} FROM cii.filing WHERE filing_id = ANY(CAST(:ids AS uuid[])) "
    "ORDER BY filing_id"
)
_SELECT_FILINGS_FOR_UPDATE = text(
    f"SELECT {_FILING_COLUMNS} FROM cii.filing WHERE filing_id = ANY(CAST(:ids AS uuid[])) "
    "ORDER BY filing_id FOR UPDATE"
)
_INSERT_FILING = text(
    "INSERT INTO cii.filing (filing_id, accession_number, form, form_family, is_amendment, "
    "filing_date, report_date, acceptance_datetime_raw, act, file_number, film_number, items, "
    "sec_reported_size, is_xbrl, is_inline_xbrl, primary_document, primary_doc_description, "
    "submitter_is_filer, archive_cik, archive_cik_status, archive_cik_verified_at, "
    "archive_header_artifact_id, archive_resolution_attempts, archive_candidates, "
    "sec_filing_index_url, sec_primary_document_url, sec_filing_directory_url, sec_presence, "
    "amends_filing_id, amends_link_basis, fetch_status, parse_status, validate_status, "
    "index_status, last_successful_stage, processing_versions, quarantined_at, quarantine_reason, "
    "retry_count, last_error_code, last_error_at, first_seen_at, last_seen_at) VALUES ("
    ":filing_id, :accession_number, :form, :form_family, :is_amendment, :filing_date, "
    ":report_date, :acceptance_datetime_raw, :act, :file_number, :film_number, "
    "CAST(:items AS text[]), :sec_reported_size, :is_xbrl, :is_inline_xbrl, :primary_document, "
    ":primary_doc_description, :submitter_is_filer, :archive_cik, :archive_cik_status, "
    ":archive_cik_verified_at, :archive_header_artifact_id, "
    "CAST(:archive_resolution_attempts AS jsonb), CAST(:archive_candidates AS jsonb), "
    ":sec_filing_index_url, :sec_primary_document_url, :sec_filing_directory_url, :sec_presence, "
    ":amends_filing_id, :amends_link_basis, :fetch_status, :parse_status, :validate_status, "
    ":index_status, :last_successful_stage, CAST(:processing_versions AS jsonb), "
    ":quarantined_at, :quarantine_reason, :retry_count, :last_error_code, :last_error_at, "
    ":first_seen_at, :last_seen_at)"
)
_UPDATE_FILING = text(
    "UPDATE cii.filing SET form = :form, form_family = :form_family, "
    "is_amendment = :is_amendment, filing_date = :filing_date, report_date = :report_date, "
    "acceptance_datetime_raw = :acceptance_datetime_raw, act = :act, "
    "file_number = :file_number, film_number = :film_number, items = CAST(:items AS text[]), "
    "sec_reported_size = :sec_reported_size, is_xbrl = :is_xbrl, "
    "is_inline_xbrl = :is_inline_xbrl, primary_document = :primary_document, "
    "primary_doc_description = :primary_doc_description, "
    "submitter_is_filer = :submitter_is_filer, archive_cik = :archive_cik, "
    "archive_cik_status = :archive_cik_status, archive_cik_verified_at = :archive_cik_verified_at, "
    "archive_header_artifact_id = :archive_header_artifact_id, "
    "archive_resolution_attempts = CAST(:archive_resolution_attempts AS jsonb), "
    "archive_candidates = CAST(:archive_candidates AS jsonb), "
    "sec_filing_index_url = :sec_filing_index_url, "
    "sec_primary_document_url = :sec_primary_document_url, "
    "sec_filing_directory_url = :sec_filing_directory_url, sec_presence = :sec_presence, "
    "amends_filing_id = :amends_filing_id, amends_link_basis = :amends_link_basis, "
    "fetch_status = :fetch_status, parse_status = :parse_status, "
    "validate_status = :validate_status, index_status = :index_status, "
    "last_successful_stage = :last_successful_stage, "
    "processing_versions = CAST(:processing_versions AS jsonb), "
    "quarantined_at = :quarantined_at, quarantine_reason = :quarantine_reason, "
    "retry_count = :retry_count, last_error_code = :last_error_code, "
    "last_error_at = :last_error_at, first_seen_at = :first_seen_at, "
    "last_seen_at = :last_seen_at, updated_at = now() WHERE filing_id = :filing_id"
)
_SELECT_LINKS = text(
    "SELECT filing_id, issuer_id, cik, evidence, header_filer_ordinal, first_seen_at "
    "FROM cii.filing_issuer WHERE filing_id = ANY(CAST(:ids AS uuid[])) "
    "ORDER BY filing_id, header_filer_ordinal NULLS LAST, cik"
)
_UPSERT_LINK = text(
    "INSERT INTO cii.filing_issuer (filing_id, issuer_id, cik, evidence, header_filer_ordinal, "
    "first_seen_at) VALUES (:filing_id, :issuer_id, :cik, :evidence, :header_filer_ordinal, "
    ":first_seen_at) ON CONFLICT (filing_id, issuer_id) DO UPDATE SET cik = EXCLUDED.cik, "
    "evidence = EXCLUDED.evidence, header_filer_ordinal = EXCLUDED.header_filer_ordinal"
)
_SELECT_HEADER_FILERS = text(
    "SELECT filing_id, ordinal, cik, conformed_name, sic, state_of_incorporation, "
    "fiscal_year_end_mmdd, form_type, file_number, film_number, issuer_id, header_artifact_id "
    "FROM cii.filing_header_filer WHERE filing_id = ANY(CAST(:ids AS uuid[])) "
    "ORDER BY filing_id, ordinal"
)
_DELETE_HEADER_FILERS = text("DELETE FROM cii.filing_header_filer WHERE filing_id = :filing_id")
_INSERT_HEADER_FILER = text(
    "INSERT INTO cii.filing_header_filer (filing_id, ordinal, cik, conformed_name, sic, "
    "state_of_incorporation, fiscal_year_end_mmdd, form_type, file_number, film_number, "
    "issuer_id, header_artifact_id) VALUES (:filing_id, :ordinal, :cik, :conformed_name, :sic, "
    ":state_of_incorporation, :fiscal_year_end_mmdd, :form_type, :file_number, :film_number, "
    ":issuer_id, :header_artifact_id)"
)
_SELECT_ISSUERS_BY_CIK = text(
    "SELECT cik, issuer_id FROM cii.issuer WHERE cik = ANY(CAST(:ciks AS bpchar[]))"
)
_SELECT_ISSUER_FILINGS = text(
    f"SELECT {_F_COLUMNS} FROM cii.filing f JOIN cii.filing_issuer fi "
    "ON fi.filing_id = f.filing_id WHERE fi.issuer_id = :issuer_id ORDER BY f.accession_number"
)
# One static statement: every filter is a bound parameter that is NULL when not used.
_FILING_FILTER = (
    "(CAST(:issuer_ids AS uuid[]) IS NULL OR EXISTS (SELECT 1 FROM cii.filing_issuer fi "
    "WHERE fi.filing_id = f.filing_id AND fi.issuer_id = ANY(CAST(:issuer_ids AS uuid[])))) "
    "AND (CAST(:families AS text[]) IS NULL OR f.form_family = ANY(CAST(:families AS text[]))) "
    "AND (CAST(:date_from AS date) IS NULL OR f.filing_date >= CAST(:date_from AS date)) "
    "AND (CAST(:date_to AS date) IS NULL OR f.filing_date <= CAST(:date_to AS date)) "
    "AND (CAST(:period_from AS date) IS NULL OR f.report_date >= CAST(:period_from AS date)) "
    "AND (CAST(:period_to AS date) IS NULL OR f.report_date <= CAST(:period_to AS date)) "
    "AND (NOT CAST(:only_indexed AS boolean) OR f.index_status = 'succeeded') "
)
_QUERY_FILINGS = text(
    f"SELECT {_F_COLUMNS} FROM cii.filing f WHERE {_FILING_FILTER}"
    "ORDER BY f.filing_date DESC, f.accession_number DESC LIMIT CAST(:limit AS integer)"
)
# Paging and counting for the public filing list and the dashboard (live acceptance 2026-11-30:
# loading all 27,981 registered filings per request exhausted the 512 MiB instance).
_FORMS_FILTER = (
    "AND (CAST(:forms AS text[]) IS NULL OR f.form = ANY(CAST(:forms AS text[]))) "
    "AND (CAST(:index_requested AS boolean) IS NULL "
    "OR (f.index_status <> 'not_requested') = CAST(:index_requested AS boolean)) "
    # cii.registry.models.unindexed_processing_of, in SQL (a filing without an index stage)
    "AND (CAST(:unindexed AS text[]) IS NULL OR f.index_status <> 'not_requested' OR (CASE "
    "WHEN 'failed' IN (f.fetch_status, f.parse_status, f.validate_status) THEN 'failed' "
    "WHEN 'running' IN (f.fetch_status, f.parse_status, f.validate_status) THEN 'in_progress' "
    "WHEN 'succeeded' IN (f.fetch_status, f.parse_status, f.validate_status) THEN 'partial' "
    "ELSE 'not_started' END) = ANY(CAST(:unindexed AS text[]))) "
)
_PAGE_FILINGS = text(
    f"SELECT {_F_COLUMNS} FROM cii.filing f WHERE {_FILING_FILTER}{_FORMS_FILTER}"
    "ORDER BY f.filing_date DESC, f.accession_number DESC "
    "LIMIT CAST(:limit AS integer) OFFSET CAST(:offset AS integer)"
)
_COUNT_FILINGS = text(f"SELECT count(*) AS n FROM cii.filing f WHERE {_FILING_FILTER}{_FORMS_FILTER}")
_ROLLUP_FORMS = text(
    "SELECT f.form, count(*) AS filings, "
    "count(*) FILTER (WHERE f.index_status = 'succeeded') AS indexed FROM cii.filing f "
    "WHERE EXISTS (SELECT 1 FROM cii.filing_issuer fi WHERE fi.filing_id = f.filing_id "
    "AND fi.issuer_id = ANY(CAST(:issuer_ids AS uuid[]))) GROUP BY f.form"
)
_ROLLUP_CIKS = text(
    "SELECT f.form, fi.cik, bool_or(f.parse_status = 'succeeded') AS parsed FROM cii.filing f "
    "JOIN cii.filing_issuer fi ON fi.filing_id = f.filing_id "
    "WHERE fi.issuer_id = ANY(CAST(:issuer_ids AS uuid[])) GROUP BY f.form, fi.cik"
)


def _filing_params(row: FilingRow) -> dict[str, Any]:
    return {
        "filing_id": row.filing_id,
        "accession_number": row.accession_number,
        "form": row.form,
        "form_family": row.form_family.value,
        "is_amendment": row.is_amendment,
        "filing_date": row.filing_date,
        "report_date": row.report_date,
        "acceptance_datetime_raw": row.acceptance_datetime_raw,
        "act": row.act,
        "file_number": row.file_number,
        "film_number": row.film_number,
        "items": list(row.items),
        "sec_reported_size": row.sec_reported_size,
        "is_xbrl": row.is_xbrl,
        "is_inline_xbrl": row.is_inline_xbrl,
        "primary_document": row.primary_document,
        "primary_doc_description": row.primary_doc_description,
        "submitter_is_filer": row.submitter_is_filer,
        "archive_cik": row.archive_cik,
        "archive_cik_status": row.archive_cik_status.value,
        "archive_cik_verified_at": row.archive_cik_verified_at,
        "archive_header_artifact_id": row.archive_header_artifact_id,
        "archive_resolution_attempts": _probes_to_json(row.archive_resolution_attempts),
        "archive_candidates": _plan_to_json(row.archive_candidates),
        "sec_filing_index_url": row.sec_filing_index_url,
        "sec_primary_document_url": row.sec_primary_document_url,
        "sec_filing_directory_url": row.sec_filing_directory_url,
        "sec_presence": row.sec_presence.value,
        "amends_filing_id": row.amends_filing_id,
        "amends_link_basis": row.amends_link_basis.value if row.amends_link_basis else None,
        "fetch_status": row.fetch_status.value,
        "parse_status": row.parse_status.value,
        "validate_status": row.validate_status.value,
        "index_status": row.index_status.value,
        "last_successful_stage": row.last_successful_stage.value,
        "processing_versions": _versions_to_json(row.processing_versions),
        "quarantined_at": row.quarantined_at,
        "quarantine_reason": row.quarantine_reason,
        "retry_count": row.retry_count,
        "last_error_code": row.last_error_code.value if row.last_error_code else None,
        "last_error_at": row.last_error_at,
        "first_seen_at": row.first_seen_at,
        "last_seen_at": row.last_seen_at,
    }


def _filing_row(m: RowMapping) -> FilingRow:
    basis = m["amends_link_basis"]
    error_code = m["last_error_code"]
    return FilingRow(
        filing_id=m["filing_id"],
        accession_number=m["accession_number"],
        form=m["form"],
        form_family=FormFamily(m["form_family"]),
        is_amendment=m["is_amendment"],
        filing_date=m["filing_date"],
        report_date=m["report_date"],
        acceptance_datetime_raw=m["acceptance_datetime_raw"],
        act=m["act"],
        file_number=m["file_number"],
        film_number=m["film_number"],
        items=tuple(m["items"] or ()),
        sec_reported_size=m["sec_reported_size"],
        is_xbrl=m["is_xbrl"],
        is_inline_xbrl=m["is_inline_xbrl"],
        primary_document=m["primary_document"],
        primary_doc_description=m["primary_doc_description"],
        submitter_is_filer=m["submitter_is_filer"],
        archive_cik=m["archive_cik"],
        archive_cik_status=ArchiveCikStatus(m["archive_cik_status"]),
        archive_cik_verified_at=m["archive_cik_verified_at"],
        archive_header_artifact_id=m["archive_header_artifact_id"],
        archive_resolution_attempts=tuple(
            ArchiveProbe.model_validate(probe) for probe in (m["archive_resolution_attempts"] or [])
        ),
        archive_candidates=_plan_from_json(m["archive_candidates"]),
        sec_filing_index_url=m["sec_filing_index_url"],
        sec_primary_document_url=m["sec_primary_document_url"],
        sec_filing_directory_url=m["sec_filing_directory_url"],
        sec_presence=SecPresence(m["sec_presence"]),
        amends_filing_id=m["amends_filing_id"],
        amends_link_basis=AmendsLinkBasis(basis) if basis else None,
        fetch_status=StageStatus(m["fetch_status"]),
        parse_status=StageStatus(m["parse_status"]),
        validate_status=StageStatus(m["validate_status"]),
        index_status=StageStatus(m["index_status"]),
        last_successful_stage=LastSuccessfulStage(m["last_successful_stage"]),
        processing_versions=ProcessingVersions.model_validate(m["processing_versions"] or {}),
        quarantined_at=m["quarantined_at"],
        quarantine_reason=m["quarantine_reason"],
        retry_count=m["retry_count"],
        last_error_code=ErrorCode(error_code) if error_code else None,
        last_error_at=m["last_error_at"],
        first_seen_at=m["first_seen_at"],
        last_seen_at=m["last_seen_at"],
    )


def _link_params(link: FilingIssuerRow) -> dict[str, Any]:
    return {
        "filing_id": link.filing_id,
        "issuer_id": link.issuer_id,
        "cik": link.cik,
        "evidence": link.evidence.value,
        "header_filer_ordinal": link.header_filer_ordinal,
        "first_seen_at": link.first_seen_at,
    }


class _PostgresFilingUnit:
    def __init__(self, connection: Connection) -> None:
        self._c = connection

    def _one(self, statement: Any, params: Mapping[str, Any]) -> FilingRow | None:
        row = self._c.execute(statement, dict(params)).mappings().first()
        return _filing_row(row) if row is not None else None

    def get(self, filing_id: UUID, *, for_update: bool = False) -> FilingRow | None:
        statement = _SELECT_FILING_FOR_UPDATE if for_update else _SELECT_FILING
        return self._one(statement, {"filing_id": filing_id})

    def get_by_accession(self, accession: str) -> FilingRow | None:
        return self._one(_SELECT_FILING_BY_ACCESSION, {"accession": accession})

    def ids_by_accession(self, accessions: Sequence[str]) -> dict[str, UUID]:
        if not accessions:
            return {}
        rows = self._c.execute(_SELECT_IDS_BY_ACCESSION, {"accessions": list(accessions)}).all()
        return {str(row[0]): row[1] for row in rows}

    def insert(self, row: FilingRow) -> None:
        self._c.execute(_INSERT_FILING, _filing_params(row))

    def update(self, row: FilingRow) -> None:
        self._c.execute(_UPDATE_FILING, _filing_params(row))

    def links(self, filing_ids: Sequence[UUID]) -> list[FilingIssuerRow]:
        if not filing_ids:
            return []
        rows = self._c.execute(_SELECT_LINKS, {"ids": list(filing_ids)}).mappings().all()
        return [
            FilingIssuerRow(
                filing_id=r["filing_id"],
                issuer_id=r["issuer_id"],
                cik=r["cik"],
                evidence=FilingIssuerEvidence(r["evidence"]),
                header_filer_ordinal=r["header_filer_ordinal"],
                first_seen_at=r["first_seen_at"],
            )
            for r in rows
        ]

    def upsert_link(self, link: FilingIssuerRow) -> None:
        self._c.execute(_UPSERT_LINK, _link_params(link))

    def get_many(
        self, filing_ids: Sequence[UUID], *, for_update: bool = False
    ) -> dict[UUID, FilingRow]:
        if not filing_ids:
            return {}
        statement = _SELECT_FILINGS_FOR_UPDATE if for_update else _SELECT_FILINGS
        rows = self._c.execute(statement, {"ids": list(filing_ids)}).mappings().all()
        return {row["filing_id"]: _filing_row(row) for row in rows}

    # executemany: psycopg 3 sends the statements in pipeline mode, one network round trip for the batch.
    def insert_many(self, rows: Sequence[FilingRow]) -> None:
        if rows:
            self._c.execute(_INSERT_FILING, [_filing_params(row) for row in rows])

    def update_many(self, rows: Sequence[FilingRow]) -> None:
        if rows:
            self._c.execute(_UPDATE_FILING, [_filing_params(row) for row in rows])

    def upsert_links(self, links: Sequence[FilingIssuerRow]) -> None:
        if links:
            self._c.execute(_UPSERT_LINK, [_link_params(link) for link in links])

    def header_filers(self, filing_ids: Sequence[UUID]) -> list[HeaderFilerRow]:
        if not filing_ids:
            return []
        rows = self._c.execute(_SELECT_HEADER_FILERS, {"ids": list(filing_ids)}).mappings().all()
        return [
            HeaderFilerRow(
                filing_id=r["filing_id"],
                filer=HeaderFiler(
                    ordinal=r["ordinal"],
                    cik=r["cik"],
                    conformed_name=r["conformed_name"],
                    sic=r["sic"],
                    state_of_incorporation=r["state_of_incorporation"],
                    fiscal_year_end_mmdd=r["fiscal_year_end_mmdd"],
                    form_type=r["form_type"],
                    file_number=r["file_number"],
                    film_number=r["film_number"],
                ),
                issuer_id=r["issuer_id"],
                header_artifact_id=r["header_artifact_id"],
            )
            for r in rows
        ]

    def replace_header_filers(self, filing_id: UUID, rows: Sequence[HeaderFilerRow]) -> None:
        self._c.execute(_DELETE_HEADER_FILERS, {"filing_id": filing_id})
        for row in rows:
            filer = row.filer
            self._c.execute(
                _INSERT_HEADER_FILER,
                {
                    "filing_id": filing_id,
                    "ordinal": filer.ordinal,
                    "cik": filer.cik,
                    "conformed_name": filer.conformed_name,
                    "sic": filer.sic,
                    "state_of_incorporation": filer.state_of_incorporation,
                    "fiscal_year_end_mmdd": filer.fiscal_year_end_mmdd,
                    "form_type": filer.form_type,
                    "file_number": filer.file_number,
                    "film_number": filer.film_number,
                    "issuer_id": row.issuer_id,
                    "header_artifact_id": row.header_artifact_id,
                },
            )

    def issuer_ids_by_cik(self, ciks: Sequence[str]) -> dict[str, UUID]:
        if not ciks:
            return {}
        rows = self._c.execute(_SELECT_ISSUERS_BY_CIK, {"ciks": list(ciks)}).mappings().all()
        return {r["cik"]: r["issuer_id"] for r in rows}

    def issuer_filings(self, issuer_id: UUID) -> list[FilingRow]:
        rows = self._c.execute(_SELECT_ISSUER_FILINGS, {"issuer_id": issuer_id}).mappings()
        return [_filing_row(r) for r in rows.all()]

    def query(self, q: FilingQuery) -> list[FilingRow]:
        params = {**_query_params(q), "limit": q.limit}
        return [_filing_row(r) for r in self._c.execute(_QUERY_FILINGS, params).mappings().all()]

    def page(self, q: FilingQuery, s: FilingSlice, offset: int, limit: int) -> list[FilingRow]:
        params = {**_query_params(q), **_slice_params(s), "limit": limit, "offset": offset}
        return [_filing_row(r) for r in self._c.execute(_PAGE_FILINGS, params).mappings().all()]

    def count(self, q: FilingQuery, s: FilingSlice) -> int:
        params = {**_query_params(q), **_slice_params(s)}
        return int(self._c.execute(_COUNT_FILINGS, params).scalar_one())

    def rollup(self, issuer_ids: Sequence[UUID]) -> FilingRollup:
        ids = list(issuer_ids)
        if not ids:
            return FilingRollup(forms=(), parsed_ciks=frozenset())
        totals = self._c.execute(_ROLLUP_FORMS, {"issuer_ids": ids}).mappings().all()
        ciks: dict[str, set[str]] = {}
        parsed: set[str] = set()
        for r in self._c.execute(_ROLLUP_CIKS, {"issuer_ids": ids}).mappings().all():
            ciks.setdefault(r["form"], set()).add(r["cik"])
            if r["parsed"]:
                parsed.add(r["cik"])
        return FilingRollup(
            forms=tuple(
                FormRollup(r["form"], int(r["filings"]), int(r["indexed"]), frozenset(ciks.get(r["form"], ())))
                for r in sorted(totals, key=lambda r: str(r["form"]))
            ),
            parsed_ciks=frozenset(parsed),
        )


def _query_params(q: FilingQuery) -> dict[str, Any]:
    return {
        "issuer_ids": list(q.issuer_ids) or None,
        "families": [f.value for f in q.form_families] if q.form_families is not None else None,
        "date_from": q.filing_date_from,
        "date_to": q.filing_date_to,
        "period_from": q.report_period_from,
        "period_to": q.report_period_to,
        "only_indexed": q.only_indexed,
    }


def _slice_params(s: FilingSlice) -> dict[str, Any]:
    return {
        "forms": list(s.forms) if s.forms is not None else None,
        "index_requested": s.index_requested,
        "unindexed": list(s.unindexed_processing) if s.unindexed_processing is not None else None,
    }


class PostgresFilingStore:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def __repr__(self) -> str:
        return "PostgresFilingStore()"

    @contextmanager
    def _unit(self) -> Iterator[FilingUnit]:
        with self._database.transaction() as connection:
            yield _PostgresFilingUnit(connection)

    def unit(self) -> AbstractContextManager[FilingUnit]:
        return self._unit()


# --- artifacts ---------------------------------------------------------------------------------

_ARTIFACT_COLUMNS = (
    "artifact_id, artifact_class, artifact_type, filing_id, issuer_id, document_name, "
    "sec_document_type, sec_source_url, retrieved_at, http_status, http_etag, "
    "http_last_modified, http_content_type, mime_type, byte_size, sha256, revision, "
    "supersedes_artifact_id, derived_from_artifact_id, producer_name, producer_version, "
    "producer_config_hash, status"
)
_LOCATION_COLUMNS = (
    "location_id, artifact_id, provider, bucket, object_key, storage_uri, codec, "
    "stored_byte_size, is_primary, retention_class, status, checksum_verified_at"
)
_SELECT_ARTIFACT = text(
    f"SELECT {_ARTIFACT_COLUMNS} FROM cii.source_artifact WHERE artifact_id = :artifact_id"
)
_SELECT_LATEST_ORIGINAL = text(
    f"SELECT {_ARTIFACT_COLUMNS} FROM cii.source_artifact WHERE artifact_class = 'original' "
    "AND sec_source_url = :url ORDER BY revision DESC LIMIT 1"
)
_INSERT_ARTIFACT = text(
    f"INSERT INTO cii.source_artifact ({_ARTIFACT_COLUMNS}) VALUES (:artifact_id, "
    ":artifact_class, :artifact_type, :filing_id, :issuer_id, :document_name, "
    ":sec_document_type, :sec_source_url, :retrieved_at, :http_status, :http_etag, "
    ":http_last_modified, :http_content_type, :mime_type, :byte_size, :sha256, :revision, "
    ":supersedes_artifact_id, :derived_from_artifact_id, :producer_name, :producer_version, "
    ":producer_config_hash, :status) ON CONFLICT DO NOTHING"
)
_UPDATE_ARTIFACT_STATUS = text(
    "UPDATE cii.source_artifact SET status = :status WHERE artifact_id = :artifact_id"
)
_SELECT_PRIMARY_LOCATION = text(
    f"SELECT {_LOCATION_COLUMNS} FROM cii.storage_location WHERE artifact_id = :artifact_id "
    "AND is_primary AND status = 'active'"
)
_SELECT_LOCATIONS_FOR_KEY = text(
    f"SELECT {_LOCATION_COLUMNS} FROM cii.storage_location WHERE provider = :provider "
    "AND bucket = :bucket AND object_key = :object_key ORDER BY created_at, location_id"
)
_INSERT_LOCATION = text(
    "INSERT INTO cii.storage_location (location_id, artifact_id, provider, bucket, object_key, "
    "codec, stored_byte_size, is_primary, retention_class, status, checksum_verified_at) VALUES "
    "(:location_id, :artifact_id, :provider, :bucket, :object_key, :codec, :stored_byte_size, "
    ":is_primary, :retention_class, :status, :checksum_verified_at) ON CONFLICT DO NOTHING"
)
_MARK_VERIFIED = text(
    "UPDATE cii.storage_location SET checksum_verified_at = :at WHERE location_id = :location_id"
)
_UPDATE_LOCATION_STATUS = text(
    "UPDATE cii.storage_location SET status = :status WHERE location_id = :location_id"
)
_SELECT_FOR_FILING = text(
    f"SELECT {_ARTIFACT_COLUMNS} FROM cii.source_artifact WHERE filing_id = :filing_id "
    "AND (CAST(:artifact_type AS text) IS NULL OR artifact_type = CAST(:artifact_type AS text))"
)
_SELECT_DERIVED_COUNTS = text(
    "SELECT a.id AS artifact_id, "
    "(SELECT count(*) FROM cii.document_section s WHERE s.normalized_artifact_id = a.id "
    "AND s.status = 'active') AS section_count, "
    "(SELECT count(*) FROM cii.document_chunk c WHERE c.normalized_artifact_id = a.id "
    "AND c.status = 'active') AS chunk_count "
    "FROM unnest(CAST(:ids AS uuid[])) AS a(id)"
)


def _artifact_params(a: SourceArtifact) -> dict[str, Any]:
    http, producer = a.http, a.producer
    return {
        "artifact_id": a.artifact_id,
        "artifact_class": a.artifact_class.value,
        "artifact_type": a.artifact_type.value,
        "filing_id": a.filing_id,
        "issuer_id": a.issuer_id,
        "document_name": a.document_name,
        "sec_document_type": a.sec_document_type,
        "sec_source_url": http.sec_source_url if http else None,
        "retrieved_at": http.retrieved_at if http else None,
        "http_status": http.http_status if http else None,
        "http_etag": http.etag if http else None,
        "http_last_modified": http.last_modified if http else None,
        "http_content_type": http.content_type if http else None,
        "mime_type": a.mime_type,
        "byte_size": a.byte_size,
        "sha256": a.sha256,
        "revision": a.revision,
        "supersedes_artifact_id": a.supersedes_artifact_id,
        "derived_from_artifact_id": a.derived_from_artifact_id,
        "producer_name": producer.producer_name if producer else None,
        "producer_version": producer.producer_version if producer else None,
        "producer_config_hash": producer.producer_config_hash if producer else None,
        "status": a.status.value,
    }


def _artifact(m: RowMapping) -> SourceArtifact:
    original = m["artifact_class"] == ArtifactClass.original.value
    return SourceArtifact(
        artifact_id=m["artifact_id"],
        artifact_class=ArtifactClass(m["artifact_class"]),
        artifact_type=ArtifactType(m["artifact_type"]),
        filing_id=m["filing_id"],
        issuer_id=m["issuer_id"],
        document_name=m["document_name"],
        sec_document_type=m["sec_document_type"],
        http=HttpProvenance(
            sec_source_url=m["sec_source_url"],
            retrieved_at=m["retrieved_at"],
            http_status=m["http_status"],
            etag=m["http_etag"],
            last_modified=m["http_last_modified"],
            content_type=m["http_content_type"],
        )
        if original
        else None,
        producer=None
        if original
        else ProducerProvenance(
            producer_name=m["producer_name"],
            producer_version=m["producer_version"],
            producer_config_hash=m["producer_config_hash"],
        ),
        derived_from_artifact_id=m["derived_from_artifact_id"],
        mime_type=m["mime_type"],
        byte_size=m["byte_size"],
        sha256=m["sha256"],
        revision=m["revision"],
        supersedes_artifact_id=m["supersedes_artifact_id"],
        status=ArtifactStatus(m["status"]),
        primary_location=None,
    )


def _location(m: RowMapping) -> StorageLocation:
    return StorageLocation(
        location_id=m["location_id"],
        artifact_id=m["artifact_id"],
        provider=StorageProvider(m["provider"]),
        bucket=m["bucket"],
        object_key=m["object_key"],
        storage_uri=m["storage_uri"],
        codec=StorageCodec(m["codec"]),
        stored_byte_size=m["stored_byte_size"],
        is_primary=m["is_primary"],
        retention_class=RetentionClass(m["retention_class"]),
        status=m["status"],
        checksum_verified_at=m["checksum_verified_at"],
    )


class _PostgresArtifactUnit:
    def __init__(self, connection: Connection) -> None:
        self._c = connection

    def get(self, artifact_id: UUID) -> SourceArtifact | None:
        row = self._c.execute(_SELECT_ARTIFACT, {"artifact_id": artifact_id}).mappings().first()
        return _artifact(row) if row is not None else None

    def latest_original_for_url(self, sec_source_url: str) -> SourceArtifact | None:
        row = self._c.execute(_SELECT_LATEST_ORIGINAL, {"url": sec_source_url}).mappings().first()
        return _artifact(row) if row is not None else None

    def insert(self, artifact: SourceArtifact) -> bool:
        result = self._c.execute(_INSERT_ARTIFACT, _artifact_params(artifact))
        return bool(result.rowcount)

    def set_status(self, artifact_id: UUID, status: ArtifactStatus) -> None:
        self._c.execute(_UPDATE_ARTIFACT_STATUS, {"artifact_id": artifact_id,
                                                  "status": status.value})

    def primary_location(self, artifact_id: UUID) -> StorageLocation | None:
        row = self._c.execute(_SELECT_PRIMARY_LOCATION, {"artifact_id": artifact_id}).mappings()
        first = row.first()
        return _location(first) if first is not None else None

    def locations_for_key(
        self, provider: StorageProvider, bucket: str, object_key: str
    ) -> list[StorageLocation]:
        rows = self._c.execute(
            _SELECT_LOCATIONS_FOR_KEY,
            {"provider": provider.value, "bucket": bucket, "object_key": object_key},
        ).mappings()
        return [_location(r) for r in rows.all()]

    def insert_location(self, location: StorageLocation) -> bool:
        result = self._c.execute(
            _INSERT_LOCATION,
            {
                "location_id": location.location_id,
                "artifact_id": location.artifact_id,
                "provider": location.provider.value,
                "bucket": location.bucket,
                "object_key": location.object_key,
                "codec": location.codec.value,
                "stored_byte_size": location.stored_byte_size,
                "is_primary": location.is_primary,
                "retention_class": location.retention_class.value,
                "status": location.status,
                "checksum_verified_at": location.checksum_verified_at,
            },
        )
        return bool(result.rowcount)

    def mark_location_verified(self, location_id: UUID, at: datetime) -> None:
        self._c.execute(_MARK_VERIFIED, {"location_id": location_id, "at": at})

    def set_location_status(self, location_id: UUID, status: StorageLocationStatus) -> None:
        self._c.execute(_UPDATE_LOCATION_STATUS, {"location_id": location_id,
                                                  "status": status.value})

    def for_filing(
        self, filing_id: UUID, artifact_type: ArtifactType | None
    ) -> list[SourceArtifact]:
        rows = self._c.execute(
            _SELECT_FOR_FILING,
            {"filing_id": filing_id,
             "artifact_type": artifact_type.value if artifact_type else None},
        ).mappings()
        return sorted((_artifact(r) for r in rows.all()), key=artifact_sort_key)

    def derived_row_counts(self, artifact_ids: Sequence[UUID]) -> dict[UUID, tuple[int, int]]:
        if not artifact_ids:
            return {}
        rows = self._c.execute(_SELECT_DERIVED_COUNTS, {"ids": list(artifact_ids)}).mappings()
        return {
            r["artifact_id"]: (int(r["section_count"]), int(r["chunk_count"])) for r in rows.all()
        }


class PostgresArtifactStore:
    def __init__(self, database: TransactionalDatabase) -> None:
        self._database = database

    def __repr__(self) -> str:
        return "PostgresArtifactStore()"

    @contextmanager
    def _unit(self) -> Iterator[ArtifactUnit]:
        with self._database.transaction() as connection:
            yield _PostgresArtifactUnit(connection)

    def unit(self) -> AbstractContextManager[ArtifactUnit]:
        return self._unit()


__all__ = ["PostgresArtifactStore", "PostgresFilingStore"]
