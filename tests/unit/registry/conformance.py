"""Registry conformance suite: one set of behaviours, run against every repository backend.

``tests/unit/registry/test_registry_conformance.py`` runs it over the in-memory stores and
``InMemoryObjectStore``; ``tests/integration/test_sec_registry_pg.py`` runs it over PostgreSQL (as
``cii_worker``) and ``LocalObjectStore``. A backend supplies a ``Backend`` through the ``backend``
fixture; the services under test are always the production ``FilingRegistryService`` and
``ArtifactRegistryService``.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import io
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactClass,
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    FilingIssuerEvidence,
    FormFamily,
    LastSuccessfulStage,
    PipelineStage,
    RetentionClass,
    StageStatus,
    StorageCodec,
    StorageProvider,
)
from cii.contracts.errors import CIIError, SecError, StorageError
from cii.contracts.filing import (
    Filing,
    FilingQuery,
    HttpProvenance,
    ProcessingVersions,
    ProducerProvenance,
    SourceArtifact,
    archive_directory_url,
)
from cii.contracts.ids import (
    filing_id_for,
    issuer_id_for,
    original_artifact_id,
    parentless_derived_artifact_id,
)
from cii.contracts.sec_payloads import FilingDocumentList, SecDownload, SubmissionsDoc
from cii.platform.clock import FixedClock
from cii.platform.objectstore.base import ObjectStore
from cii.platform.objectstore.keys import content_address_key
from cii.registry.archive import ArchiveProbeResult, ArchiveSelection, select_archive_cik
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.repo import ArtifactStore, FilingStore
from cii.sec.headers import parse_index_headers
from cii.sec.urls import EdgarUrls
from tests.fakes.sec import fixture_bytes, fixture_json, fixture_text

START = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
URLS = EdgarUrls()
ISSUER = "0009990001"
CO_ISSUER = "0009990002"
AGENT = "0009990099"
ACC_10K = "0009990001-26-000010"
ACC_10KA = "0009990001-26-000020"
ACC_10Q = "0009990001-26-000030"
ACC_NT = "0009990001-26-000005"
ACC_AGENT_8K = "0009990099-26-000040"
ACC_CO_8K = "0009990001-26-000050"
ACC_DEF14A = "0009990099-26-000060"
TRACKED = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A", "NT 10-K", "NT 10-Q"}
SNAPSHOT = UUID("00000000-0000-4000-8000-0000000000aa")
CONFIG_HASH = "c" * 64
PRODUCER = ProducerProvenance(
    producer_name="cii.ingestion.html_normalizer", producer_version="1.0.0",
    producer_config_hash=CONFIG_HASH,
)
PRIMARY = fixture_bytes("syn-" + "20251231.htm")


@dataclass
class Backend:
    filing_store: FilingStore
    artifact_store: ArtifactStore
    objects: ObjectStore
    provider: StorageProvider
    bucket: str
    add_issuer: Callable[[str, str], UUID]
    replace_object: Callable[[str, bytes], None]


def submissions(name: str = "submissions_CIK0009990001.json",
                edit: Callable[[dict[str, Any]], None] | None = None) -> SubmissionsDoc:
    data = copy.deepcopy(fixture_json(name))
    if edit is not None:
        edit(data)
    return SubmissionsDoc.model_validate(data)


def header(accession: str) -> FilingDocumentList:
    return parse_index_headers(fixture_text(f"{accession}-index-headers.html"))


class RegistryConformance:
    """Subclasses provide the ``backend`` fixture."""

    @pytest.fixture
    def backend(self, tmp_path: Path) -> Backend:  # pragma: no cover - always overridden
        raise NotImplementedError

    @pytest.fixture(autouse=True)
    def _services(self, backend: Backend, tmp_path: Path) -> None:
        self.backend = backend
        self.tmp = tmp_path
        self.clock = FixedClock(START)
        self.filings = FilingRegistryService(backend.filing_store, urls=URLS, clock=self.clock)
        self.artifacts = self.artifact_service(writes_authorized=True)

    def artifact_service(self, *, writes_authorized: bool) -> ArtifactRegistryService:
        return ArtifactRegistryService(
            self.backend.artifact_store,
            self.backend.objects,
            filings=self.filings,
            clock=self.clock,
            provider=self.backend.provider,
            bucket=self.backend.bucket,
            writes_authorized=writes_authorized,
        )

    # --- helpers --------------------------------------------------------------------------

    def catalogue(self, *ciks: str) -> dict[str, UUID]:
        names = {ISSUER: "SYNTHETIC POLYMERS CORP", CO_ISSUER: "SYNTHETIC POLYMERS OPERATING CO"}
        return {cik: self.backend.add_issuer(cik, names.get(cik, "SYNTHETIC")) for cik in ciks}

    def upsert(self, cik: str = ISSUER, doc: SubmissionsDoc | None = None,
               tracked: set[str] | None = None) -> Any:
        name = f"submissions_CIK{cik}.json"
        return self.filings.upsert_filings_from_submissions(
            issuer_id_for(cik), cik, doc or submissions(name), SNAPSHOT,
            tracked_forms=TRACKED if tracked is None else tracked,
        )

    def staged(self, url: str, content: bytes, content_type: str | None = "text/html",
               *, sha: str | None = None) -> SecDownload:
        path = self.tmp / f"staged-{hashlib.sha256(url.encode() + content).hexdigest()[:16]}"
        path.write_bytes(content)
        return SecDownload(
            url=url, http_status=200, retrieved_at=START, etag='"e1"', last_modified=None,
            content_type=content_type, byte_size=len(content),
            sha256=sha or hashlib.sha256(content).hexdigest(), staging_path=path,
        )

    def register_header(self, cik: str, accession: str) -> SourceArtifact:
        url = URLS.filing_index_headers(cik, accession)
        page = fixture_bytes(f"{accession}-index-headers.html")
        return self.artifacts.register_original(
            self.staged(url, page), artifact_type=ArtifactType.filing_header,
            filing_id=filing_id_for(accession), issuer_id=None, document_name=None,
            sec_document_type=None,
        )

    def register_primary(self, content: bytes = PRIMARY, accession: str = ACC_10K) -> SourceArtifact:
        url = URLS.document(ISSUER, accession, "syn-" + "20251231.htm")
        return self.artifacts.register_original(
            self.staged(url, content), artifact_type=ArtifactType.primary_document,
            filing_id=filing_id_for(accession), issuer_id=issuer_id_for(ISSUER),
            document_name="syn-20251231.htm", sec_document_type="10-K",
        )

    def select(self, accession: str, serving: dict[str, FilingDocumentList | int]
               ) -> ArchiveSelection:
        def probe(cik: str) -> ArchiveProbeResult:
            answer = serving.get(cik, 404)
            if isinstance(answer, int):
                return ArchiveProbeResult(answer, transient=answer >= 500 or answer == 429)
            return ArchiveProbeResult.from_header(answer)

        plan = self.filings.archive_candidates(filing_id_for(accession))
        return select_archive_cik(accession, plan, probe, clock=self.clock)

    def resolve(self, accession: str, archive_cik: str) -> Filing:
        parsed = header(accession)
        selection = self.select(accession, {archive_cik: parsed})
        assert selection.status == "verified"
        artifact = self.register_header(archive_cik, accession)
        resolution = selection.to_resolution(header_artifact_id=artifact.artifact_id,
                                             retry_allowed=True)
        return self.filings.record_archive_resolution(
            filing_id_for(accession), resolution, selection.header
        )

    # --- submissions upsert ---------------------------------------------------------------

    def test_submissions_upsert_registers_tracked_filings_with_their_metadata(self) -> None:
        self.catalogue(ISSUER)
        summary = self.upsert()
        assert (summary.inserted, summary.updated, summary.unchanged, summary.skipped_untracked) == (
            6, 0, 0, 1
        )
        assert summary.snapshot_artifact_id == SNAPSHOT and summary.issuer_id == issuer_id_for(ISSUER)
        ten_k = self.filings.get_filing(ACC_10K)
        assert ten_k.filing_id == filing_id_for(ACC_10K)
        assert (ten_k.form, ten_k.form_family, ten_k.is_amendment) == ("10-K", FormFamily.form_10k,
                                                                        False)
        assert (ten_k.filing_date, ten_k.report_date) == (date(2026, 2, 20), date(2025, 12, 31))
        assert ten_k.primary_document == "syn-20251231.htm" and ten_k.is_inline_xbrl is True
        assert ten_k.submitter_cik == ISSUER and ten_k.archive_cik is None
        assert ten_k.archive_cik_status is ArchiveCikStatus.unresolved
        assert ten_k.sec_filing_index_url is None and ten_k.header_filers == []
        assert [(link.cik, link.evidence, link.header_filer_ordinal)
                for link in ten_k.linked_issuers] == [(ISSUER, FilingIssuerEvidence.submissions,
                                                       None)]
        assert self.filings.get_filing(ACC_10KA).is_amendment is True
        assert self.filings.get_filing(ACC_NT).form_family is FormFamily.NT
        state = self.filings.processing_state(filing_id_for(ACC_10K))
        assert state.first_seen_at == state.last_seen_at == START

    def test_untracked_forms_are_skipped_and_never_registered(self) -> None:
        self.catalogue(ISSUER)
        summary = self.upsert(tracked={"10-K"})
        assert (summary.inserted, summary.skipped_untracked) == (1, 6)
        with pytest.raises(StorageError) as excinfo:
            self.filings.get_filing(ACC_DEF14A)
        assert excinfo.value.code is ErrorCode.STORE_NOT_FOUND

    def test_items_are_split_and_an_empty_report_date_is_null(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(tracked=TRACKED | {"DEF 14A"})
        assert self.filings.get_filing(ACC_AGENT_8K).items == ["2.02", "9.01"]
        assert self.filings.get_filing(ACC_10Q).items == []
        proxy = self.filings.get_filing(ACC_DEF14A)
        assert proxy.report_date is None and proxy.form_family is FormFamily.DEF14A

    def test_a_repeated_upsert_is_idempotent_and_only_refreshes_last_seen(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        before = self.filings.get_filing(ACC_10K)
        self.clock.advance(timedelta(hours=12))
        summary = self.upsert()
        assert (summary.inserted, summary.updated, summary.unchanged) == (0, 0, 6)
        assert self.filings.get_filing(ACC_10K) == before
        state = self.filings.processing_state(filing_id_for(ACC_10K))
        assert state.first_seen_at == START and state.last_seen_at == START + timedelta(hours=12)

    def test_a_changed_submissions_row_counts_as_updated(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()

        def edit(data: dict[str, Any]) -> None:
            data["filings"]["recent"]["primaryDocDescription"][1] = "QUARTERLY REPORT"

        summary = self.upsert(doc=submissions(edit=edit))
        assert (summary.updated, summary.unchanged) == (1, 5)
        assert self.filings.get_filing(ACC_10Q).primary_doc_description == "QUARTERLY REPORT"

    def test_one_upsert_inserts_new_filings_and_refreshes_known_ones(self) -> None:
        """The batched upsert: new filings are inserted, known ones refreshed, links kept, in one pass."""
        self.catalogue(ISSUER)
        first = self.upsert(tracked={"10-K", "10-Q"})
        assert (first.inserted, first.updated, first.unchanged) == (2, 0, 0)
        self.clock.advance(timedelta(hours=1))
        second = self.upsert()
        assert (second.inserted, second.updated, second.unchanged) == (4, 0, 2)
        known = self.filings.processing_state(filing_id_for(ACC_10K))
        new = self.filings.processing_state(filing_id_for(ACC_NT))
        assert (known.first_seen_at, known.last_seen_at) == (START, START + timedelta(hours=1))
        assert new.first_seen_at == new.last_seen_at == START + timedelta(hours=1)
        assert [link.cik for link in self.filings.get_filing(ACC_10K).linked_issuers] == [ISSUER]
        assert self.filings.get_filing(ACC_10KA).amends_filing_id == filing_id_for(ACC_10K)

    def test_the_batched_unit_methods_agree_with_the_single_row_ones(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        known = [filing_id_for(ACC_10K), filing_id_for(ACC_10Q)]
        unknown = filing_id_for("0009990001-26-999999")
        with self.backend.filing_store.unit() as unit:
            assert unit.get_many([]) == {}
            rows = unit.get_many([*known, unknown], for_update=True)
            assert set(rows) == set(known) and all(rows[fid] == unit.get(fid) for fid in known)
            assert unit.get_many(known) == rows
            unit.insert_many([])  # empty batches are no-ops
            unit.update_many([])
            unit.upsert_links([])
            unit.update_many([replace(rows[fid], retry_count=7) for fid in known])
        with self.backend.filing_store.unit() as unit:
            assert [unit.get(fid).retry_count for fid in known] == [7, 7]  # type: ignore[union-attr]

    def test_filing_ids_by_accession_answers_as_get_filing_does_in_one_read(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        unregistered = "0009990001-26-999999"
        found = self.filings.filing_ids_by_accession(
            [ACC_10Q, ACC_10K, unregistered, "not-an-accession", ACC_10K]
        )
        assert found == {acc: self.filings.get_filing(acc).filing_id for acc in (ACC_10K, ACC_10Q)}
        assert self.filings.filing_ids_by_accession([]) == {}
        assert self.filings.filing_ids_by_accession(["not-an-accession"]) == {}
        with self.backend.filing_store.unit() as unit:
            assert unit.ids_by_accession([]) == {}
            assert unit.ids_by_accession([ACC_10K, unregistered]) == {ACC_10K: filing_id_for(ACC_10K)}

    def test_an_invalid_primary_document_name_is_never_stored(self) -> None:
        self.catalogue(ISSUER)

        def edit(data: dict[str, Any]) -> None:
            data["filings"]["recent"]["primaryDocument"][6] = "../../etc/passwd"

        self.upsert(doc=submissions(edit=edit))
        assert self.filings.get_filing(ACC_10K).primary_document is None

    def test_co_registrant_submissions_link_both_issuers_to_one_filing(self) -> None:
        ids = self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(ISSUER)
        summary = self.upsert(CO_ISSUER)
        assert (summary.inserted, summary.updated) == (0, 1)  # a new link on an existing filing
        filing = self.filings.get_filing(ACC_CO_8K)
        assert sorted(link.cik for link in filing.linked_issuers) == [ISSUER, CO_ISSUER]
        links = self.filings.issuer_ids_for([filing.filing_id, filing_id_for(ACC_10K),
                                             filing_id_for("0000000001-26-000001")])
        assert sorted(links[filing.filing_id], key=str) == sorted(ids.values(), key=str)
        assert links[filing_id_for(ACC_10K)] == [ids[ISSUER]]
        assert links[filing_id_for("0000000001-26-000001")] == []

    def test_submissions_of_another_cik_or_issuer_are_refused(self) -> None:
        self.catalogue(ISSUER)
        with pytest.raises(SecError):
            self.filings.upsert_filings_from_submissions(
                issuer_id_for(CO_ISSUER), CO_ISSUER, submissions(), SNAPSHOT, tracked_forms=TRACKED
            )
        with pytest.raises(StorageError):
            self.filings.upsert_filings_from_submissions(
                issuer_id_for(CO_ISSUER), ISSUER, submissions(), SNAPSHOT, tracked_forms=TRACKED
            )

    def test_an_amendment_is_linked_to_the_single_original_of_the_same_period(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        amendment = self.filings.get_filing(ACC_10KA)
        assert amendment.amends_filing_id == filing_id_for(ACC_10K)
        assert self.filings.processing_state(amendment.filing_id).amends_link_basis is not None
        assert self.filings.get_filing(ACC_10K).amends_filing_id is None

    def test_an_ambiguous_original_leaves_the_amendment_unlinked(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()

        def edit(data: dict[str, Any]) -> None:  # a second 10-K for the same period
            recent = data["filings"]["recent"]
            for values in recent.values():
                values.append(values[6])
            recent["accessionNumber"][-1] = "0009990001-26-000011"

        self.upsert(doc=submissions(edit=edit))
        amendment = self.filings.get_filing(ACC_10KA)
        assert amendment.amends_filing_id is None
        assert self.filings.processing_state(amendment.filing_id).amends_link_basis is None

    def test_an_amendment_without_its_original_stays_unlinked(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(tracked={"10-K/A"})
        assert self.filings.get_filing(ACC_10KA).amends_filing_id is None
        self.upsert(tracked={"10-K/A", "10-K"})  # the original arrives later
        assert self.filings.get_filing(ACC_10KA).amends_filing_id == filing_id_for(ACC_10K)

    def test_list_filings_filters_and_orders_newest_first(self) -> None:
        ids = self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(ISSUER)
        self.upsert(CO_ISSUER)
        every = self.filings.list_filings(FilingQuery())
        assert [f.accession_number for f in every] == [
            ACC_CO_8K, ACC_10Q, ACC_AGENT_8K, ACC_10KA, ACC_NT, ACC_10K
        ]
        co = self.filings.list_filings(FilingQuery(issuer_ids=[ids[CO_ISSUER]]))
        assert [f.accession_number for f in co] == [ACC_CO_8K]
        annual = self.filings.list_filings(FilingQuery(form_families=[FormFamily.form_10k]))
        assert [f.accession_number for f in annual] == [ACC_10KA, ACC_10K]
        window = self.filings.list_filings(FilingQuery(filing_date_from=date(2026, 3, 1),
                                                       filing_date_to=date(2026, 4, 30), limit=2))
        assert [f.accession_number for f in window] == [ACC_AGENT_8K, ACC_10KA]
        period = self.filings.list_filings(FilingQuery(report_period_from=date(2026, 1, 1)))
        assert {f.accession_number for f in period} == {ACC_CO_8K, ACC_10Q, ACC_AGENT_8K}
        assert self.filings.list_filings(FilingQuery(only_indexed=True)) == []
        self.filings.set_stage_status(filing_id_for(ACC_10Q), PipelineStage.index,
                                      StageStatus.succeeded)
        indexed = self.filings.list_filings(FilingQuery(only_indexed=True))
        assert [f.accession_number for f in indexed] == [ACC_10Q]

    def test_page_count_and_rollup_agree_with_list_filings(self) -> None:
        """Live acceptance 2026-11-30: the dashboard and the filing list loaded every registered
        filing; they now page, count and aggregate in the store, with the same results."""
        ids = self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(ISSUER)
        self.upsert(CO_ISSUER)
        self.filings.set_stage_status(filing_id_for(ACC_10Q), PipelineStage.fetch, StageStatus.succeeded)
        self.filings.set_stage_status(filing_id_for(ACC_10Q), PipelineStage.parse, StageStatus.succeeded)
        self.filings.set_stage_status(filing_id_for(ACC_10Q), PipelineStage.index, StageStatus.succeeded)
        every = self.filings.list_filings(FilingQuery())
        assert self.filings.count_filings(FilingQuery()) == len(every)
        pages = [self.filings.page_filings(FilingQuery(), offset=at, limit=2) for at in (0, 2, 4, 6)]
        assert [f.accession_number for page in pages for f in page] == [f.accession_number for f in every]
        assert pages[-1] == []
        forms = ["8-K", "10-K"]
        exact = [f for f in every if f.form in forms]
        assert self.filings.count_filings(FilingQuery(), forms=forms) == len(exact)
        assert [f.accession_number for f in self.filings.page_filings(FilingQuery(), forms=forms, limit=10)] == [
            f.accession_number for f in exact
        ]
        co = FilingQuery(issuer_ids=[ids[CO_ISSUER]])
        assert self.filings.count_filings(co) == 1
        assert [f.accession_number for f in self.filings.page_filings(co)] == [ACC_CO_8K]
        # the rollup counts the filings linked to the requested issuers, per form
        rollup = self.filings.form_rollup([ids[ISSUER]])
        mine = self.filings.list_filings(FilingQuery(issuer_ids=[ids[ISSUER]]))
        expected: dict[str, tuple[int, int]] = {}
        for f in mine:
            n, idx = expected.get(f.form, (0, 0))
            expected[f.form] = (n + 1, idx + (f.stage_status.index is StageStatus.succeeded))
        assert {r.form: (r.filings, r.indexed) for r in rollup.forms} == expected
        assert {r.form: r.issuer_ciks for r in rollup.forms}["8-K"] == frozenset({ISSUER})
        assert rollup.parsed_ciks == frozenset({ISSUER})
        both = self.filings.form_rollup([ids[ISSUER], ids[CO_ISSUER]])
        assert {r.form: r.issuer_ciks for r in both.forms}["8-K"] == frozenset({ISSUER, CO_ISSUER})
        assert self.filings.form_rollup([]).forms == ()
        # FilingSlice: index stage requested or not, and the stage-only state of unindexed filings
        assert [f.accession_number for f in self.filings.page_filings(FilingQuery(), index_requested=True)] == [ACC_10Q]
        assert self.filings.count_filings(FilingQuery(), index_requested=False) == len(every) - 1
        self.filings.set_stage_status(filing_id_for(ACC_10K), PipelineStage.fetch, StageStatus.failed)
        failed = self.filings.page_filings(FilingQuery(), unindexed_processing=["failed"])
        assert {f.accession_number for f in failed} == {ACC_10K, ACC_10Q}  # indexed filings always pass
        assert self.filings.count_filings(FilingQuery(), index_requested=False, unindexed_processing=["failed"]) == 1
        untouched = self.filings.count_filings(FilingQuery(), index_requested=False, unindexed_processing=["not_started"])
        assert untouched == len(every) - 2

    def test_unknown_filings_are_not_found(self) -> None:
        for ref in (filing_id_for("0000000001-26-000001"), "0000000001-26-000001", "not-an-accn"):
            with pytest.raises(StorageError) as excinfo:
                self.filings.get_filing(ref)  # type: ignore[arg-type]
            assert excinfo.value.code is ErrorCode.STORE_NOT_FOUND

    # --- stages (G §7.4) ------------------------------------------------------------------

    def _error(self, code: ErrorCode) -> CIIError:
        return CIIError(code, retryable=False, user_message="Synthetic failure.")

    def test_a_successful_stage_is_recorded_as_the_last_successful_stage(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_10K)
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.running)
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.succeeded)
        filing = self.filings.get_filing(fid)
        assert filing.stage_status.fetch is StageStatus.succeeded
        assert filing.stage_status.parse is StageStatus.not_requested
        assert filing.last_successful_stage is LastSuccessfulStage.fetch

    def test_the_same_stage_failing_twice_with_the_same_code_quarantines_the_filing(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_10K)
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.failed,
                                      error=self._error(ErrorCode.SEC_HTTP_404))
        state = self.filings.processing_state(fid)
        assert (state.retry_count, state.last_error_code, state.quarantined_at) == (
            1, ErrorCode.SEC_HTTP_404, None
        )
        self.clock.advance(timedelta(hours=1))
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.running)
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.failed,
                                      error=self._error(ErrorCode.SEC_HTTP_404))
        state = self.filings.processing_state(fid)
        assert state.retry_count == 2 and state.quarantined_at == START + timedelta(hours=1)
        assert state.quarantine_reason == "SEC_HTTP_404"
        filing = self.filings.get_filing(fid)
        assert filing.stage_status.fetch is StageStatus.failed
        assert filing.last_error_code is ErrorCode.SEC_HTTP_404
        self.filings.clear_quarantine(fid)
        cleared = self.filings.processing_state(fid)
        assert cleared.quarantined_at is None and cleared.retry_count == 0

    def test_failures_with_different_codes_do_not_quarantine(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_10K)
        for code in (ErrorCode.SEC_HTTP_404, ErrorCode.STORE_WRITE_FAILED, ErrorCode.SEC_HTTP_404):
            self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.failed,
                                          error=self._error(code))
        state = self.filings.processing_state(fid)
        assert state.retry_count == 1 and state.quarantined_at is None

    def test_success_resets_the_streak_unless_a_later_stage_is_still_failed(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_10K)
        parse_error = self._error(ErrorCode.PARSE_DECODE_FAILED)
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.succeeded)
        self.filings.set_stage_status(fid, PipelineStage.parse, StageStatus.failed,
                                      error=parse_error)
        # a re-run re-fetches first: the parse failure must not be forgotten
        self.filings.set_stage_status(fid, PipelineStage.fetch, StageStatus.succeeded)
        self.filings.set_stage_status(fid, PipelineStage.parse, StageStatus.running)
        self.filings.set_stage_status(fid, PipelineStage.parse, StageStatus.failed,
                                      error=parse_error)
        assert self.filings.processing_state(fid).quarantined_at is not None
        self.filings.clear_quarantine(fid)
        self.filings.set_stage_status(fid, PipelineStage.parse, StageStatus.succeeded)
        state = self.filings.processing_state(fid)
        assert (state.retry_count, state.last_error_code) == (0, None)
        assert self.filings.get_filing(fid).last_successful_stage is LastSuccessfulStage.parse

    def test_processing_versions_are_merged_field_by_field(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_10K)
        self.filings.set_stage_status(fid, PipelineStage.parse, StageStatus.succeeded,
                                      versions=ProcessingVersions(parser="html@1.0.0",
                                                                  sectioner="items@1.0.0"))
        self.filings.set_stage_status(fid, PipelineStage.index, StageStatus.succeeded,
                                      versions=ProcessingVersions(serving_index="cii_dev_v1",
                                                                  chunkers=["c1_fixed_window_v1"]))
        assert self.filings.get_filing(fid).processing_versions == ProcessingVersions(
            parser="html@1.0.0", sectioner="items@1.0.0", chunkers=["c1_fixed_window_v1"],
            serving_index="cii_dev_v1",
        )

    # --- archive CIK (G §2.1) -------------------------------------------------------------

    def test_archive_candidates_follow_rule_2_0_0_whatever_the_link_order(self) -> None:
        self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(CO_ISSUER)  # links inserted in the "wrong" order
        self.upsert(ISSUER)
        plan = self.filings.archive_candidates(filing_id_for(ACC_CO_8K))
        assert plan.rule_version == "archive_candidates@2.0.0" and plan.submitter_cik == ISSUER
        assert [(c.ordinal, c.cik, c.source) for c in plan.candidates] == [
            (1, ISSUER, "submitter_linked"), (2, CO_ISSUER, "catalogued_link")
        ]
        agent = self.filings.archive_candidates(filing_id_for(ACC_AGENT_8K))
        assert [(c.cik, c.source) for c in agent.candidates] == [
            (ISSUER, "catalogued_link"), (AGENT, "submitter_unlinked_probe")
        ]

    def test_a_verified_co_registrant_resolution_persists_urls_filers_and_evidence(self) -> None:
        ids = self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(ISSUER)
        self.upsert(CO_ISSUER)
        filing = self.resolve(ACC_CO_8K, ISSUER)
        directory = "https://www.sec.gov/Archives/edgar/data/9990001/000999000126000050/"
        assert filing.archive_cik == ISSUER and filing.archive_cik_status is ArchiveCikStatus.verified
        assert filing.sec_filing_directory_url == directory == archive_directory_url(ISSUER,
                                                                                    ACC_CO_8K)
        assert filing.sec_filing_index_url == directory + "0009990001-26-000050-index.html"
        assert filing.sec_primary_document_url == directory + "syn-8k-20260601.htm"
        assert filing.submitter_is_filer is True
        assert [(f.ordinal, f.cik, f.sic, f.file_number) for f in filing.header_filers] == [
            (1, ISSUER, "2821", "001-99001"), (2, CO_ISSUER, "2821", "001-99002")
        ]
        assert [(link.issuer_id, link.evidence, link.header_filer_ordinal)
                for link in filing.linked_issuers] == [
            (ids[ISSUER], FilingIssuerEvidence.submissions_and_header, 1),
            (ids[CO_ISSUER], FilingIssuerEvidence.submissions_and_header, 2),
        ]
        state = self.filings.processing_state(filing.filing_id)
        assert state.archive_cik_verified_at == START
        assert state.archive_candidates is not None
        assert state.archive_candidates.selected is not None
        assert state.archive_candidates.selected.cik == ISSUER
        assert [(p.ordinal, p.cik, p.http_status, p.outcome)
                for p in state.archive_resolution_attempts] == [(1, ISSUER, 200, "accepted")]
        assert self.filings.get_filing(ACC_CO_8K) == filing

    def test_an_agent_filed_resolution_records_that_the_submitter_is_not_a_filer(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        filing = self.resolve(ACC_AGENT_8K, ISSUER)
        assert filing.archive_cik == ISSUER and filing.submitter_cik == AGENT
        assert filing.submitter_is_filer is False
        assert filing.sec_filing_directory_url == (
            "https://www.sec.gov/Archives/edgar/data/9990001/000999009926000040/"
        )
        plan = self.filings.archive_candidates(filing.filing_id)
        assert [c.cik for c in plan.candidates] == [ISSUER]
        assert {"value": AGENT, "reason": "known_non_filer_submitter", "role": "submitter"} in (
            plan.excluded
        )

    def test_a_catalogued_header_filer_without_submissions_gets_a_header_link(self) -> None:
        ids = self.catalogue(ISSUER, CO_ISSUER)
        self.upsert(ISSUER)
        filing = self.resolve(ACC_CO_8K, ISSUER)
        assert [(link.issuer_id, link.evidence, link.header_filer_ordinal)
                for link in filing.linked_issuers] == [
            (ids[ISSUER], FilingIssuerEvidence.submissions_and_header, 1),
            (ids[CO_ISSUER], FilingIssuerEvidence.header, 2),
        ]

    def test_an_uncatalogued_co_registrant_gets_a_header_row_but_no_link(self) -> None:
        self.catalogue(ISSUER)
        self.upsert(ISSUER)
        filing = self.resolve(ACC_CO_8K, ISSUER)
        assert [f.cik for f in filing.header_filers] == [ISSUER, CO_ISSUER]
        assert [link.cik for link in filing.linked_issuers] == [ISSUER]

    def test_unresolved_and_failed_resolutions_never_carry_urls(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        fid = filing_id_for(ACC_AGENT_8K)
        transient = self.select(ACC_AGENT_8K, {ISSUER: 503})
        assert transient.status == "retry"
        filing = self.filings.record_archive_resolution(
            fid, transient.to_resolution(header_artifact_id=None, retry_allowed=True), None
        )
        assert filing.archive_cik_status is ArchiveCikStatus.unresolved
        assert filing.sec_filing_index_url is None and filing.archive_cik is None
        rejected = self.select(ACC_AGENT_8K, {})
        assert rejected.status == "unresolved"
        failed = self.filings.record_archive_resolution(
            fid, rejected.to_resolution(header_artifact_id=None, retry_allowed=False), None
        )
        assert failed.archive_cik_status is ArchiveCikStatus.failed
        assert (failed.sec_filing_directory_url, failed.sec_primary_document_url) == (None, None)
        attempts = self.filings.processing_state(fid).archive_resolution_attempts
        assert [(p.cik, p.outcome) for p in attempts] == [
            (ISSUER, "transient"), (ISSUER, "not_found"), (AGENT, "not_found")
        ]

    def test_a_transient_failure_never_undoes_a_verified_selection(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        verified = self.resolve(ACC_AGENT_8K, ISSUER)
        plan = self.filings.archive_candidates(verified.filing_id)
        transient = select_archive_cik(ACC_AGENT_8K, plan,
                                       lambda _cik: ArchiveProbeResult(None, transient=True),
                                       clock=self.clock)
        after = self.filings.record_archive_resolution(
            verified.filing_id, transient.to_resolution(header_artifact_id=None,
                                                        retry_allowed=True), None
        )
        assert after == verified

    def test_a_header_that_does_not_confirm_the_archive_cik_is_refused(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        selection = self.select(ACC_AGENT_8K, {ISSUER: header(ACC_AGENT_8K)})
        artifact = self.register_header(ISSUER, ACC_AGENT_8K)
        resolution = selection.to_resolution(header_artifact_id=artifact.artifact_id,
                                             retry_allowed=True)
        for wrong in (None, header(ACC_CO_8K)):
            with pytest.raises(SecError) as excinfo:
                self.filings.record_archive_resolution(filing_id_for(ACC_AGENT_8K), resolution,
                                                       wrong)
            assert excinfo.value.code is ErrorCode.SEC_ARCHIVE_HEADER_MISMATCH
        unchanged = self.filings.get_filing(ACC_AGENT_8K)
        assert unchanged.archive_cik is None and unchanged.header_filers == []
        with pytest.raises(StorageError):  # a resolution of another filing
            self.filings.record_archive_resolution(filing_id_for(ACC_10K), resolution,
                                                   header(ACC_AGENT_8K))

    # --- artifacts (G §8-§10) ---------------------------------------------------------------

    def test_an_original_is_stored_once_and_registration_is_idempotent(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        url = URLS.document(ISSUER, ACC_10K, "syn-20251231.htm")
        download = self.staged(url, PRIMARY)
        first = self.artifacts.register_original(
            download, artifact_type=ArtifactType.primary_document,
            filing_id=filing_id_for(ACC_10K), issuer_id=issuer_id_for(ISSUER),
            document_name="syn-20251231.htm", sec_document_type="10-K",
        )
        sha = hashlib.sha256(PRIMARY).hexdigest()
        assert first.artifact_id == original_artifact_id(url, sha)
        assert not download.staging_path.exists()  # G §8 step 4
        assert (first.artifact_class, first.sha256, first.byte_size, first.revision) == (
            ArtifactClass.original, sha, len(PRIMARY), 1
        )
        assert first.status is ArtifactStatus.stored and first.mime_type == "text/html"
        assert first.http is not None and first.http.sec_source_url == url
        location = first.primary_location
        assert location is not None and location.codec is StorageCodec.gzip
        assert location.object_key == content_address_key(sha, StorageCodec.gzip)
        assert location.retention_class is RetentionClass.permanent_source
        assert location.storage_uri == (
            f"{self.backend.provider.value}://{self.backend.bucket}/{location.object_key}"
        )
        again = self.register_primary()
        assert again == first
        assert self.artifacts.find(filing_id=filing_id_for(ACC_10K)) == [first]

    def test_binary_content_is_stored_with_the_identity_codec(self) -> None:
        url = URLS.document(ISSUER, ACC_10K, "logo.jpg")
        stored = self.artifacts.register_original(
            self.staged(url, b"\xff\xd8\xff synthetic jpeg", content_type="image/jpeg"),
            artifact_type=ArtifactType.exhibit, filing_id=None, issuer_id=None,
            document_name="logo.jpg", sec_document_type="GRAPHIC",
        )
        assert stored.primary_location is not None
        assert stored.primary_location.codec is StorageCodec.identity
        assert not stored.primary_location.object_key.endswith(".gz")

    def test_open_bytes_returns_the_original_and_verify_records_the_check(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        artifact = self.register_primary()
        assert self.artifacts.open_bytes(artifact.artifact_id).read() == PRIMARY
        assert self.artifacts.open_bytes(artifact.artifact_id, verify=True).read() == PRIMARY
        self.clock.advance(timedelta(minutes=5))
        result = self.artifacts.verify(artifact.artifact_id)
        assert result.ok and result.actual_sha256 == artifact.sha256 and result.error_code is None
        verified = self.artifacts.get(artifact.artifact_id)
        assert verified.status is ArtifactStatus.verified
        assert verified.primary_location is not None
        assert verified.primary_location.checksum_verified_at == START + timedelta(minutes=5)

    def test_tampered_bytes_are_detected_and_quarantined(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        artifact = self.register_primary()
        assert artifact.primary_location is not None
        self.backend.replace_object(artifact.primary_location.object_key,
                                    gzip.compress(b"tampered content", mtime=0))
        assert self.artifacts.open_bytes(artifact.artifact_id).read() == b"tampered content"
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.open_bytes(artifact.artifact_id, verify=True)
        assert excinfo.value.code is ErrorCode.STORE_HASH_MISMATCH
        assert self.artifacts.get(artifact.artifact_id).status is ArtifactStatus.quarantined
        result = self.artifacts.verify(artifact.artifact_id)
        assert not result.ok and result.error_code is ErrorCode.STORE_HASH_MISMATCH
        assert result.actual_sha256 == hashlib.sha256(b"tampered content").hexdigest()

    def test_a_missing_object_is_reported_and_its_location_marked_missing(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        artifact = self.register_primary()
        assert artifact.primary_location is not None
        self.backend.objects.delete(artifact.primary_location.object_key)
        result = self.artifacts.verify(artifact.artifact_id)
        assert not result.ok and result.error_code is ErrorCode.STORE_NOT_FOUND
        after = self.artifacts.get(artifact.artifact_id)
        assert after.primary_location is None and after.status is ArtifactStatus.quarantined
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.open_bytes(artifact.artifact_id)
        assert excinfo.value.code is ErrorCode.STORE_NOT_FOUND

    def test_an_existing_object_is_adopted_never_overwritten(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        sha = hashlib.sha256(PRIMARY).hexdigest()
        key = content_address_key(sha, StorageCodec.gzip)
        orphan = gzip.compress(PRIMARY, 1, mtime=0)  # another valid encoding, another size
        self.backend.objects.put(key, io.BytesIO(orphan), content_type="text/html",
                                 codec=StorageCodec.gzip)
        artifact = self.register_primary()
        assert artifact.primary_location is not None
        assert artifact.primary_location.stored_byte_size == len(orphan)
        assert self.backend.objects.get(key).read() == orphan
        # same bytes under another URL share the blob and its recorded size
        other = self.artifacts.register_original(
            self.staged(URLS.document(CO_ISSUER, ACC_CO_8K, "copy.htm"), PRIMARY),
            artifact_type=ArtifactType.exhibit, filing_id=None, issuer_id=None,
            document_name="copy.htm", sec_document_type="EX-99.1",
        )
        assert other.artifact_id != artifact.artifact_id
        assert other.primary_location is not None and other.primary_location.object_key == key

    def test_a_blob_whose_size_differs_from_its_recorded_locations_is_refused(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        artifact = self.register_primary()
        assert artifact.primary_location is not None
        self.backend.replace_object(artifact.primary_location.object_key, b"short")
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.register_original(
                self.staged(URLS.document(CO_ISSUER, ACC_CO_8K, "copy.htm"), PRIMARY),
                artifact_type=ArtifactType.exhibit, filing_id=None, issuer_id=None,
                document_name="copy.htm", sec_document_type=None,
            )
        assert excinfo.value.code is ErrorCode.STORE_HASH_MISMATCH

    def test_a_staged_file_that_does_not_match_its_digest_is_refused(self) -> None:
        download = self.staged(URLS.document(ISSUER, ACC_10K, "x.htm"), b"abc", sha="0" * 64)
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.register_original(
                download, artifact_type=ArtifactType.exhibit, filing_id=None, issuer_id=None,
                document_name="x.htm", sec_document_type=None,
            )
        assert excinfo.value.code is ErrorCode.STORE_HASH_MISMATCH

    def test_new_bytes_at_the_same_archive_url_become_a_new_revision(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        first = self.register_primary()
        second = self.register_primary(PRIMARY + b"<!-- corrected -->")
        assert (second.revision, second.supersedes_artifact_id) == (2, first.artifact_id)
        assert self.artifacts.get(first.artifact_id).status is ArtifactStatus.superseded

    def test_api_snapshots_are_never_revisions(self) -> None:
        url = URLS.submissions(ISSUER)
        one = self.artifacts.register_original(
            self.staged(url, b'{"v": 1}', "application/json"),
            artifact_type=ArtifactType.submissions_json, filing_id=None, issuer_id=None,
            document_name=None, sec_document_type=None,
        )
        two = self.artifacts.register_original(
            self.staged(url, b'{"v": 2}', "application/json"),
            artifact_type=ArtifactType.submissions_json, filing_id=None, issuer_id=None,
            document_name=None, sec_document_type=None,
        )
        assert one.artifact_id != two.artifact_id and two.revision == 1
        assert self.artifacts.get(one.artifact_id).status is ArtifactStatus.stored

    def test_container_entries_are_registered_by_container_url_and_entry_hash(self) -> None:
        container = HttpProvenance(
            sec_source_url=URLS.bulk_submissions(), retrieved_at=START, http_status=200,
            etag=None, last_modified=None, content_type="application/json",
        )
        entry = fixture_bytes("submissions_CIK0009990001.json")
        artifact = self.artifacts.register_original_bytes(
            entry, provenance=container, artifact_type=ArtifactType.bulk_candidate_extract,
            issuer_id=None, document_name="CIK0009990001.json",
        )
        assert artifact.artifact_id == original_artifact_id(
            URLS.bulk_submissions(), hashlib.sha256(entry).hexdigest()
        )
        assert artifact.document_name == "CIK0009990001.json"
        assert self.artifacts.open_bytes(artifact.artifact_id, verify=True).read() == entry

    def test_derived_artifacts_are_idempotent_by_producer_identity(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        parent = self.register_primary()
        first = self.artifacts.register_derived(
            b"Item 1. Business ...", artifact_type=ArtifactType.normalized_document,
            derived_from=parent.artifact_id, producer=PRODUCER, mime_type="text/plain",
            filing_id=filing_id_for(ACC_10K),
        )
        source = self.tmp / "normalized.txt"
        source.write_bytes(b"Item 1. Business ... (re-run)")
        again = self.artifacts.register_derived(
            source, artifact_type=ArtifactType.normalized_document,
            derived_from=parent.artifact_id, producer=PRODUCER, mime_type="text/plain",
            filing_id=filing_id_for(ACC_10K),
        )
        assert again == first and source.exists()
        assert first.artifact_class is ArtifactClass.derived and first.producer == PRODUCER
        assert first.primary_location is not None
        assert first.primary_location.retention_class is RetentionClass.rebuildable_derived
        newer = self.artifacts.register_derived(
            b"Item 1. Business ...", artifact_type=ArtifactType.normalized_document,
            derived_from=parent.artifact_id,
            producer=PRODUCER.model_copy(update={"producer_version": "1.1.0"}),
            mime_type="text/plain", filing_id=filing_id_for(ACC_10K),
        )
        assert newer.artifact_id != first.artifact_id
        assert newer.primary_location is not None and first.primary_location is not None
        assert newer.primary_location.object_key == first.primary_location.object_key

    def test_derived_types_that_need_a_parent_are_refused_without_one(self) -> None:
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.register_derived(
                b"x", artifact_type=ArtifactType.chunk_set, derived_from=None,
                producer=PRODUCER, mime_type="application/jsonl",
            )
        assert excinfo.value.details["failure"] == "derived_parent_required"

    def test_parentless_derived_artifacts_are_identified_by_content(self) -> None:
        manifest = b'{"corpus": "synthetic"}'
        artifact = self.artifacts.register_derived(
            manifest, artifact_type=ArtifactType.corpus_manifest, derived_from=None,
            producer=PRODUCER, mime_type="application/json",
        )
        assert artifact.artifact_id == parentless_derived_artifact_id(
            "corpus_manifest", hashlib.sha256(manifest).hexdigest()
        )

    def test_lineage_lists_the_filing_its_artifacts_and_their_locations(self) -> None:
        self.catalogue(ISSUER)
        self.upsert()
        filing = self.resolve(ACC_AGENT_8K, ISSUER)
        primary = self.artifacts.register_original(
            self.staged(URLS.document(ISSUER, ACC_AGENT_8K, "d900040d8k.htm"), PRIMARY),
            artifact_type=ArtifactType.primary_document, filing_id=filing.filing_id,
            issuer_id=None, document_name="d900040d8k.htm", sec_document_type="8-K",
        )
        lineage = self.artifacts.lineage(filing.filing_id)
        assert lineage.filing == filing
        assert [(a.artifact.artifact_type, a.section_count, a.chunk_count)
                for a in lineage.artifacts] == [
            (ArtifactType.filing_header, 0, 0), (ArtifactType.primary_document, 0, 0)
        ]
        assert all(a.artifact.primary_location is not None for a in lineage.artifacts)
        assert lineage.artifacts[1].artifact == primary
        assert self.artifacts.find(filing_id=filing.filing_id,
                                   artifact_type=ArtifactType.filing_header) == [
            lineage.artifacts[0].artifact
        ]

    def test_writes_are_refused_without_authorization_before_storage_is_touched(self) -> None:
        gated = self.artifact_service(writes_authorized=False)
        url = URLS.document(ISSUER, ACC_10K, "syn-20251231.htm")
        download = self.staged(url, PRIMARY)
        calls: list[Callable[[], object]] = [
            lambda: gated.register_original(
                download, artifact_type=ArtifactType.primary_document, filing_id=None,
                issuer_id=None, document_name=None, sec_document_type=None),
            lambda: gated.register_original_bytes(
                PRIMARY, provenance=HttpProvenance(sec_source_url=url, retrieved_at=START,
                                                   http_status=200, etag=None,
                                                   last_modified=None, content_type=None),
                artifact_type=ArtifactType.exhibit, issuer_id=None, document_name="x"),
            lambda: gated.register_derived(
                b"x", artifact_type=ArtifactType.corpus_manifest, derived_from=None,
                producer=PRODUCER, mime_type="application/json"),
        ]
        for call in calls:
            with pytest.raises(StorageError) as excinfo:
                call()
            assert excinfo.value.code is ErrorCode.STORE_WRITE_FAILED
            assert excinfo.value.retryable is False
            assert excinfo.value.details["failure"] == "writes_not_authorized"
        assert download.staging_path.exists()
        assert list(self.backend.objects.iter_keys("blobs/sha256/")) == []
        with pytest.raises(StorageError):
            gated.get(original_artifact_id(url, hashlib.sha256(PRIMARY).hexdigest()))

    def test_unknown_artifacts_are_not_found(self) -> None:
        missing = UUID("00000000-0000-4000-8000-0000000000ff")
        with pytest.raises(StorageError) as excinfo:
            self.artifacts.get(missing)
        assert excinfo.value.code is ErrorCode.STORE_NOT_FOUND
        assert self.artifacts.find(filing_id=missing) == []
