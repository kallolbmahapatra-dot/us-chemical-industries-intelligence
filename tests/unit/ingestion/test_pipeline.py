"""G §7 / G §2.1 pipeline with fakes: stages, events, resolution, resumability, gates, reparse."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from cii.contracts.documents import IngestOptions
from cii.contracts.enums import (
    ArchiveCikStatus,
    ArtifactType,
    DownloadTestStatus,
    ErrorCode,
    EventType,
    LastSuccessfulStage,
    PipelineStage,
    StageStatus,
)
from cii.contracts.errors import ParseError, SecError, StorageError, ToolInputError
from cii.contracts.ids import sha256_hex
from cii.ingestion.api import ChunkingService, ChunkQuery, ChunkTextReader, IngestionPipeline
from cii.ingestion.reader import ArtifactChunkTextReader
from tests.fakes.ingestion import document_list, make_filing, sec_error
from tests.unit.ingestion.helpers import (
    ACCESSION_8K,
    ACCESSION_10K,
    AGENT_CIK,
    CO_REGISTRANT_CIK,
    ISSUER_CIK,
    World,
    fixture_bytes,
    make_world,
    script_8k,
    script_10k,
    script_10q,
)

ALL_STAGES_DONE = {"fetch": "succeeded", "parse": "succeeded", "validate": "succeeded"}


def stages(world: World, filing_id: Any) -> dict[str, str]:
    status = world.filings.get_filing(filing_id).stage_status
    return {
        "fetch": status.fetch.value,
        "parse": status.parse.value,
        "validate": status.validate.value,
    }


@pytest.fixture
def world(tmp_path: Path) -> World:
    return make_world(tmp_path)


def test_the_service_implements_the_ingestion_protocols(world: World) -> None:
    assert isinstance(world.pipeline, IngestionPipeline)
    assert isinstance(world.pipeline, ChunkingService)
    assert isinstance(world.documents, ChunkQuery)
    assert isinstance(ArtifactChunkTextReader(world.documents, world.artifacts), ChunkTextReader)


def test_happy_path_10k_produces_every_artifact_row_status_and_event(world: World) -> None:
    filing = script_10k(world)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None
    assert stages(world, filing.filing_id) == ALL_STAGES_DONE
    assert outcome.last_successful_stage is LastSuccessfulStage.validate
    stored = world.filings.get_filing(filing.filing_id)
    assert (
        stored.archive_cik == ISSUER_CIK and stored.archive_cik_status is ArchiveCikStatus.verified
    )
    assert stored.processing_versions.parser == "cii.ingestion.html_normalizer@1.0.0"
    assert stored.processing_versions.chunkers == IngestOptions().chunker_ids
    # Artifacts: header + primary originals, one normalized doc, one manifest, three chunk sets.
    assert len(world.artifacts.of_type(ArtifactType.filing_header)) == 1
    assert len(world.artifacts.of_type(ArtifactType.primary_document)) == 1
    assert len(world.artifacts.of_type(ArtifactType.normalized_document)) == 1
    assert len(world.artifacts.of_type(ArtifactType.section_manifest)) == 1
    assert len(world.artifacts.of_type(ArtifactType.chunk_set)) == 3
    assert len(outcome.original_artifact_ids) == 2 and len(outcome.normalized_artifact_ids) == 1
    assert {s.chunker_id for s in outcome.chunk_sets} == set(IngestOptions().chunker_ids)
    # Every SEC request used the verified archive CIK; no EX-13 without incorporation by reference.
    assert all(call[1] == ISSUER_CIK for call in world.sec.calls)
    assert world.sec.calls_of("document") == [
        ("document", ISSUER_CIK, ACCESSION_10K, "spc-10k.htm")
    ]
    sections = world.documents.sections_for_filing(filing.filing_id)
    assert sections[0].section_code == "10K.COVER" and sections[-1].section_code == "10K.SIGNATURES"
    for summary in outcome.chunk_sets:
        chunks = world.documents.chunks_for_filing(filing.filing_id, summary.chunker_id)
        assert len(chunks) == summary.chunk_count > 0
    # Events: every stage started and succeeded, messages are fixed text without document content.
    types = world.event_types()
    for stage in ("fetch", "parse", "validate"):
        assert (stage, "started") in types and (stage, "succeeded") in types
    assert ("chunk", "succeeded") in types and ("store", "succeeded") in types
    assert all("Synthetic Polymers" not in (e.message or "") for e in world.events.events)


def test_chunk_texts_are_read_back_from_the_chunk_set_artifacts_and_verified(world: World) -> None:
    filing = script_10k(world)
    world.pipeline.ingest_filing(filing.filing_id)
    chunks = world.documents.chunks_for_filing(filing.filing_id, "c3_section_paragraph_table_v1")
    reader = ArtifactChunkTextReader(world.documents, world.artifacts)
    wanted = [chunks[3].chunk_id, chunks[0].chunk_id]
    texts = reader.read([*wanted, chunks[0].chunk_id.__class__(int=7)])
    assert [t.chunk_id for t in texts] == wanted  # request order, unknown id omitted
    for text in texts:
        row = next(c for c in chunks if c.chunk_id == text.chunk_id)
        assert sha256_hex(text.text) == row.text_sha256
        assert sha256_hex(text.embed_text) == row.embed_text_sha256
    blob = world.artifacts.blobs[chunks[0].chunk_set_artifact_id]
    world.artifacts.blobs[chunks[0].chunk_set_artifact_id] = blob.replace(
        b"Synthetic", b"Syntheticx", 1
    )
    with pytest.raises(StorageError) as excinfo:
        ArtifactChunkTextReader(world.documents, world.artifacts).read([chunks[0].chunk_id])
    assert excinfo.value.code in (ErrorCode.STORE_HASH_MISMATCH, ErrorCode.STORE_NOT_FOUND)


def test_agent_filed_8k_fetches_ex99_for_selected_items_only(world: World) -> None:
    filing = script_8k(world)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None and stages(world, filing.filing_id) == ALL_STAGES_DONE
    stored = world.filings.get_filing(filing.filing_id)
    assert stored.archive_cik == ISSUER_CIK and stored.submitter_is_filer is False
    assert [c[3] for c in world.sec.calls_of("document")] == ["spc-8k.htm", "spc-ex" + "991.htm"]
    assert AGENT_CIK not in {call[1] for call in world.sec.calls}  # the agent path is never probed
    codes = {s.section_code for s in world.documents.sections_for_filing(filing.filing_id)}
    assert {"8K.ITEM_2_02", "8K.ITEM_9_01", "EX99.BODY"} <= codes
    assert len(outcome.normalized_artifact_ids) == 2


def test_8k_without_a_selected_exhibit_item_fetches_no_exhibit(world: World) -> None:
    filing = script_8k(world)
    world.filings.add(filing.model_copy(update={"items": ["5.02", "9.01"]}))
    world.pipeline.ingest_filing(filing.filing_id)
    assert [c[3] for c in world.sec.calls_of("document")] == ["spc-8k.htm"]


def test_10q_happy_path(world: World) -> None:
    filing = script_10q(world)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None and stages(world, filing.filing_id) == ALL_STAGES_DONE


def _two_candidate_filing(world: World) -> Any:
    accession = "0001999999-26-000040"
    filing = world.filings.add(
        make_filing(
            accession,
            form="10-K",
            linked=[CO_REGISTRANT_CIK, ISSUER_CIK],
            primary_document="spc-10k.htm",
            filing_date=date(2026, 1, 5),
        )
    )
    header = document_list(
        accession,
        form="10-K",
        filers=[(ISSUER_CIK, "A"), (CO_REGISTRANT_CIK, "B")],
        documents=[("10-K", "spc-10k.htm")],
    )
    for cik in (ISSUER_CIK, CO_REGISTRANT_CIK):
        world.sec.documents[(cik, accession, "spc-10k.htm")] = fixture_bytes("synthetic_10k.htm")
    return filing, header, accession


def test_a_transient_probe_aborts_without_trying_later_candidates_and_the_retry_selects_the_same(
    world: World,
) -> None:
    filing, header, accession = _two_candidate_filing(world)
    # Candidates in canonical integer order: 0000777001 then 0000777002 (agent probed last).
    world.sec.headers[(ISSUER_CIK, accession)] = [
        sec_error(ErrorCode.SEC_HTTP_5XX, retryable=True, http_status=503),
        header,
    ]
    world.sec.headers[(CO_REGISTRANT_CIK, accession)] = header
    with pytest.raises(SecError) as excinfo:
        world.pipeline.ingest_filing(filing.filing_id)
    assert excinfo.value.code is ErrorCode.SEC_HTTP_5XX and excinfo.value.retryable
    assert world.sec.calls_of("header") == [("header", ISSUER_CIK, accession)]
    assert world.sec.calls_of("document") == []
    resolution = world.filings.resolutions[filing.filing_id][-1]
    assert resolution.status is ArchiveCikStatus.unresolved
    assert [p.outcome for p in resolution.probes] == ["transient"]
    assert stages(world, filing.filing_id)["fetch"] == "pending"
    assert ("fetch", "failed") in world.event_types()
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None
    assert world.filings.get_filing(filing.filing_id).archive_cik == ISSUER_CIK


def test_definitive_rejections_move_on_to_the_next_candidate(world: World) -> None:
    filing, header, accession = _two_candidate_filing(world)
    mismatched = header.model_copy(update={"filers": header.filers[1:]})  # 0000777001 not a filer
    world.sec.headers[(ISSUER_CIK, accession)] = mismatched
    world.sec.headers[(CO_REGISTRANT_CIK, accession)] = header
    resolution = world.pipeline.resolve_archive_cik(filing.filing_id)
    assert resolution.status is ArchiveCikStatus.verified
    assert resolution.archive_cik == CO_REGISTRANT_CIK
    assert [p.outcome for p in resolution.probes] == ["header_mismatch", "accepted"]
    assert (
        resolution.plan.selected is not None and resolution.plan.selected.cik == CO_REGISTRANT_CIK
    )
    warnings = [e.error_code for e in world.events.events if e.event_type is EventType.warning]
    assert ErrorCode.SEC_ARCHIVE_HEADER_MISMATCH in warnings
    # A 404 is a definitive rejection too.
    other, header2, accession2 = _two_candidate_filing(world)
    world.filings.add(other.model_copy(update={"accession_number": accession2}))
    world.sec.headers.pop((ISSUER_CIK, accession2), None)
    world.sec.headers[(CO_REGISTRANT_CIK, accession2)] = header2
    assert world.pipeline.resolve_archive_cik(other.filing_id).archive_cik == CO_REGISTRANT_CIK


def test_verified_resolution_is_never_re_probed_or_changed(world: World) -> None:
    filing = script_10k(world)
    first = world.pipeline.resolve_archive_cik(filing.filing_id)
    probes = len(world.sec.calls_of("header"))
    second = world.pipeline.resolve_archive_cik(filing.filing_id)
    assert len(world.sec.calls_of("header")) == probes == 1
    assert second == first  # the stored resolution (reader wired via the registry fake)
    world.rebuild(quarantine=False)  # no stored-resolution reader: rebuilt from evidence
    world.pipeline._resolver._stored = None
    rebuilt = world.pipeline.resolve_archive_cik(filing.filing_id)
    assert rebuilt.archive_cik == first.archive_cik
    assert rebuilt.header_artifact_id == first.header_artifact_id
    assert [p.outcome for p in rebuilt.probes] == ["accepted"]
    assert len(world.sec.calls_of("header")) == 1


def test_all_candidates_rejected_fails_for_old_filings_and_retries_for_recent_ones(
    world: World,
) -> None:
    old = world.filings.add(
        make_filing("0001999999-25-000050", linked=[], filing_date=date(2025, 1, 6))
    )
    outcome = world.pipeline.ingest_filing(old.filing_id)
    assert outcome.error_code is ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED
    assert world.filings.get_filing(old.filing_id).archive_cik_status is ArchiveCikStatus.failed
    assert stages(world, old.filing_id)["fetch"] == "failed"
    assert world.sec.calls_of("document") == []
    recent = world.filings.add(
        make_filing("0001999999-26-000060", linked=[], filing_date=date(2026, 11, 24))
    )
    with pytest.raises(SecError) as excinfo:
        world.pipeline.ingest_filing(recent.filing_id)
    assert excinfo.value.code is ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED and excinfo.value.retryable
    assert (
        world.filings.get_filing(recent.filing_id).archive_cik_status is ArchiveCikStatus.unresolved
    )


def test_idempotent_re_run_repeats_no_request_and_no_registration(world: World) -> None:
    filing = script_10k(world)
    first = world.pipeline.ingest_filing(filing.filing_id)
    calls, registrations = len(world.sec.calls), len(world.artifacts.registrations)
    world.rebuild()
    second = world.pipeline.ingest_filing(filing.filing_id)
    assert (len(world.sec.calls), len(world.artifacts.registrations)) == (calls, registrations)
    assert second.model_dump() == first.model_dump()
    assert ("fetch", "skipped") in world.event_types() and (
        "validate",
        "skipped",
    ) in world.event_types()


class _CrashingDocuments:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.crash_add_chunks = False

    def add_chunks(self, chunks: Any) -> None:
        if self.crash_add_chunks:
            self.crash_add_chunks = False
            raise RuntimeError("injected crash")
        self.inner.add_chunks(chunks)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def _crash_points() -> dict[str, Callable[[World], None]]:
    def artifact(operation: str, artifact_type: ArtifactType) -> Callable[[World], None]:
        def arm(world: World) -> None:
            world.artifacts.crash_on = lambda op, kind: op == operation and kind is artifact_type

        return arm

    def stage(stage_: PipelineStage, status: StageStatus) -> Callable[[World], None]:
        def arm(world: World) -> None:
            world.filings.crash_on_stage = (stage_, status)

        return arm

    def rows(world: World) -> None:
        world.documents.crash_add_chunks = True  # type: ignore[attr-defined]

    return {
        "store_primary": artifact("original", ArtifactType.primary_document),
        "fetch_succeeded": stage(PipelineStage.fetch, StageStatus.succeeded),
        "normalized": artifact("derived", ArtifactType.normalized_document),
        "section_manifest": artifact("derived", ArtifactType.section_manifest),
        "chunk_set": artifact("derived", ArtifactType.chunk_set),
        "chunk_rows": rows,
        "parse_succeeded": stage(PipelineStage.parse, StageStatus.succeeded),
        "validate_succeeded": stage(PipelineStage.validate, StageStatus.succeeded),
    }


@pytest.mark.parametrize("point", sorted(_crash_points()))
def test_resume_after_a_crash_at_each_stage_repeats_nothing_that_succeeded(
    tmp_path: Path, point: str
) -> None:
    reference = make_world(tmp_path / "reference")
    reference_filing = script_10k(reference)
    expected = reference.pipeline.ingest_filing(reference_filing.filing_id)

    world = make_world(tmp_path / "crash")
    world.documents = _CrashingDocuments(world.documents)  # type: ignore[assignment]
    world.rebuild()
    filing = script_10k(world)
    _crash_points()[point](world)
    with pytest.raises(RuntimeError, match="injected crash"):
        world.pipeline.ingest_filing(filing.filing_id)
    stored_before = set(world.artifacts.artifacts)
    world.rebuild()
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.model_dump() == expected.model_dump()
    assert set(world.artifacts.artifacts) == set(reference.artifacts.artifacts)
    for artifact_id in stored_before:  # nothing stored before the crash was registered again
        assert world.artifacts.registration_count(artifact_id) == 1
    assert len(world.sec.calls_of("header")) == 1
    # Only the step that crashed is repeated: a download whose registration crashed was never
    # stored, so it is downloaded again; every other crash point re-downloads nothing.
    assert len(world.sec.calls_of("document")) == (2 if point == "store_primary" else 1)
    for chunker_id in IngestOptions().chunker_ids:
        assert [
            c.chunk_id for c in world.documents.chunks_for_filing(filing.filing_id, chunker_id)
        ] == [
            c.chunk_id
            for c in reference.documents.chunks_for_filing(reference_filing.filing_id, chunker_id)
        ]


def test_an_exhibit_404_is_a_warning_and_the_fetch_stage_succeeds(world: World) -> None:
    filing = script_8k(world)
    del world.sec.documents[(ISSUER_CIK, ACCESSION_8K, "spc-ex" + "991.htm")]
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None and stages(world, filing.filing_id) == ALL_STAGES_DONE
    assert len(outcome.original_artifact_ids) == 2  # header + primary; the exhibit is not counted
    assert any(
        e.error_code is ErrorCode.SEC_HTTP_404 and e.event_type is EventType.warning
        for e in world.events.events
    )


def test_a_primary_404_fails_the_fetch_stage(world: World) -> None:
    filing = script_10k(world)
    del world.sec.documents[(ISSUER_CIK, ACCESSION_10K, "spc-10k.htm")]
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is ErrorCode.SEC_HTTP_404
    assert stages(world, filing.filing_id)["fetch"] == "failed"


def test_short_primary_fails_validate_and_a_repeat_failure_quarantines(world: World) -> None:
    short = b"<html><body><p><b>Item 1. Business</b></p><p>Tiny cover-only text.</p></body></html>"
    filing = script_10k(world, html=short)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is ErrorCode.PARSE_EMPTY_DOCUMENT
    assert stages(world, filing.filing_id) == {
        "fetch": "succeeded",
        "parse": "succeeded",
        "validate": "failed",
    }
    assert filing.filing_id not in world.filings.quarantined
    world.pipeline.ingest_filing(filing.filing_id)
    assert world.filings.quarantined[filing.filing_id] is ErrorCode.PARSE_EMPTY_DOCUMENT
    calls = len(world.sec.calls)
    third = world.pipeline.ingest_filing(filing.filing_id)
    assert third.error_code is ErrorCode.PARSE_EMPTY_DOCUMENT and len(world.sec.calls) == calls
    assert ("fetch", "skipped") in world.event_types()


def test_low_coverage_warns_and_the_validate_stage_still_succeeds(world: World) -> None:
    filler = "<p>" + "Unsectioned narrative about synthetic resins and coatings. " * 60 + "</p>"
    html = f"<html><body>{filler * 3}<p><b>Item 1. Business</b></p>{filler}</body></html>".encode()
    filing = script_10k(world, html=html)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None and stages(world, filing.filing_id)["validate"] == "succeeded"
    gates = {e.details.get("gate") for e in world.events.events if e.stage.value == "validate"}
    assert {"section_coverage", "required_sections"} <= gates


def test_chunk_sanity_violation_is_a_hard_validate_failure(tmp_path: Path) -> None:
    world = make_world(tmp_path)
    filing = script_10k(world)
    from dataclasses import replace

    world.pipeline._config = replace(world.pipeline._config, embedding_max_input_tokens=1)
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is ErrorCode.PARSE_UNSUPPORTED_FORMAT
    failed = [e for e in world.events.events if e.event_type is EventType.failed]
    assert failed[-1].stage.value == "validate"


def test_an_undecodable_primary_fails_the_parse_stage(world: World) -> None:
    filing = script_10k(world, html=b"<p>\x81\x8d\x8f\x90\x9d</p>")
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is ErrorCode.PARSE_DECODE_FAILED
    assert stages(world, filing.filing_id)["parse"] == "failed"


def test_ex13_is_fetched_only_when_items_7_or_8_are_incorporated_by_reference(world: World) -> None:
    filler = (
        "<p>" + "The synthetic registrant describes its business in detail here. " * 30 + "</p>"
    )
    html = (
        "<html><body>"
        f"<p><b>Item 1. Business</b></p>{filler}<p><b>Item 1A. Risk Factors</b></p>{filler}"
        "<p><b>Item 7. Management's Discussion and Analysis</b></p>"
        "<p>Incorporated by reference to Exhibit 13.</p>"
        "<p><b>Item 8. Financial Statements</b></p><p>Incorporated by reference to Exhibit 13.</p>"
        "</body></html>"
    ).encode()
    filing = script_10k(
        world, html=html, exhibits=[("EX-13", "ex13.htm", fixture_bytes("synthetic_ex13.htm"))]
    )
    outcome = world.pipeline.ingest_filing(filing.filing_id)
    assert outcome.error_code is None
    assert [c[3] for c in world.sec.calls_of("document")] == ["spc-10k.htm", "ex13.htm"]
    codes = {s.section_code for s in world.documents.sections_for_filing(filing.filing_id)}
    assert {"EX13.MDA", "EX13.FINANCIAL_STATEMENTS", "EX13.NOTES"} <= codes
    assert any(
        e.error_code is ErrorCode.PARSE_INCORPORATED_BY_REFERENCE for e in world.events.events
    )
    other = make_world(world.sec.staging.parent / "other")
    plain = script_10k(other, exhibits=[("EX-13", "ex13.htm", fixture_bytes("synthetic_ex13.htm"))])
    other.pipeline.ingest_filing(plain.filing_id)
    assert [c[3] for c in other.sec.calls_of("document")] == ["spc-10k.htm"]


def test_fetch_and_smoke_test_reports_ok_partial_and_failed(world: World) -> None:
    filing = script_10k(world)
    result = world.pipeline.fetch_and_smoke_test(filing.filing_id)
    assert result.outcome is DownloadTestStatus.ok and result.smoke_sections_found >= 3  # type: ignore[operator]
    assert result.url == world.urls.document(ISSUER_CIK, ACCESSION_10K, "spc-10k.htm")
    assert result.artifact_id in world.artifacts.artifacts and result.http_status == 200
    assert len(world.artifacts.of_type(ArtifactType.normalized_document)) == 0  # smoke only
    quarterly = script_10q(world)
    assert world.pipeline.fetch_and_smoke_test(quarterly.filing_id).outcome is DownloadTestStatus.ok
    weak = make_world(world.sec.staging.parent / "weak")
    thin = script_10k(
        weak, html=b"<html><body><p><b>Item 1. Business</b></p><p>Short.</p></body></html>"
    )
    partial = weak.pipeline.fetch_and_smoke_test(thin.filing_id)
    assert partial.outcome is DownloadTestStatus.partial
    assert partial.error_code is ErrorCode.PARSE_SECTION_LOW_CONFIDENCE
    old = world.filings.add(make_filing("0000777009-25-000070", filing_date=date(2025, 1, 6)))
    failed = world.pipeline.fetch_and_smoke_test(old.filing_id)
    assert failed.outcome is DownloadTestStatus.failed
    assert failed.url == world.urls.filing_index_headers("0000777009", "0000777009-25-000070")
    assert failed.error_code is ErrorCode.SEC_ARCHIVE_PATH_UNRESOLVED
    nothing = world.filings.add(
        make_filing("0000000000-25-000080".replace("0000000000", "0000777010"), linked=[])
    )
    world.filings.known_non_filer.add(nothing.filing_id)
    with pytest.raises(SecError):
        world.pipeline.fetch_and_smoke_test(nothing.filing_id)


def test_fetch_primary_returns_header_original_and_normalized_artifact(world: World) -> None:
    filing = script_10k(world)
    ref = world.pipeline.fetch_primary(filing.filing_id)
    assert ref.header.accession_number == ACCESSION_10K
    assert (
        world.artifacts.get(ref.original_artifact_id).artifact_type is ArtifactType.primary_document
    )
    normalized = world.artifacts.get(ref.normalized_artifact_id)
    assert normalized.artifact_type is ArtifactType.normalized_document
    assert normalized.derived_from_artifact_id == ref.original_artifact_id


def test_reparse_creates_new_artifacts_and_supersedes_old_rows_without_deleting(
    world: World,
) -> None:
    filing = script_10k(world)
    first = world.pipeline.ingest_filing(filing.filing_id)
    old_normalized = first.normalized_artifact_ids[0]
    old_sections = world.documents.sections_for_normalized(old_normalized)
    with pytest.raises(ParseError):
        world.pipeline.reparse(filing.filing_id, parser_version="9.9.9")
    world.rebuild(parser_version="1.1.0")
    second = world.pipeline.reparse(filing.filing_id, parser_version="1.1.0")
    assert second.error_code is None
    (new_normalized,) = second.normalized_artifact_ids
    assert new_normalized != old_normalized
    assert world.artifacts.get(new_normalized).producer.producer_version == "1.1.0"  # type: ignore[union-attr]
    active = world.documents.sections_for_filing(filing.filing_id)
    assert {s.normalized_artifact_id for s in active} == {new_normalized}
    assert world.documents.sections_for_normalized(old_normalized) == old_sections  # kept
    for chunker_id in IngestOptions().chunker_ids:
        chunks = world.documents.chunks_for_filing(filing.filing_id, chunker_id)
        assert chunks and {c.normalized_artifact_id for c in chunks} == {new_normalized}
    assert old_normalized in world.artifacts.artifacts
    assert world.filings.get_filing(filing.filing_id).processing_versions.parser.endswith("@1.1.0")  # type: ignore[union-attr]


def test_chunk_filing_runs_one_chunker_and_rejects_unknown_ones(world: World) -> None:
    filing = script_10k(world)
    world.pipeline.ingest_filing(
        filing.filing_id, options=IngestOptions(chunker_ids=["c1_fixed_window_v1"])
    )
    summary = world.pipeline.chunk_filing(filing.filing_id, "c3_section_paragraph_table_v1")
    assert (
        summary.chunk_count
        == len(world.documents.chunks_for_filing(filing.filing_id, "c3_section_paragraph_table_v1"))
        > 0
    )
    assert (
        "c3_section_paragraph_table_v1"
        in world.filings.get_filing(filing.filing_id).processing_versions.chunkers
    )
    with pytest.raises(ToolInputError):
        world.pipeline.chunk_filing(filing.filing_id, "c9_unknown")
    with pytest.raises(ToolInputError):
        world.pipeline.ingest_filing(filing.filing_id, options=IngestOptions(chunker_ids=["nope"]))


def test_duplicate_texts_point_at_the_earliest_filed_occurrence_in_either_ingest_order(
    tmp_path: Path,
) -> None:
    for order in (("early", "late"), ("late", "early")):
        world = make_world(tmp_path / "-".join(order))
        filings = {
            "early": script_10k(world, accession="0000777001-25-000001"),
            "late": script_10k(world, accession="0000777001-26-000002"),
        }
        world.filings.add(filings["early"].model_copy(update={"filing_date": date(2025, 2, 20)}))
        for name in order:
            world.pipeline.ingest_filing(filings[name].filing_id)
        early = world.documents.chunks_for_filing(
            filings["early"].filing_id, "c3_section_paragraph_table_v1"
        )
        late = world.documents.chunks_for_filing(
            filings["late"].filing_id, "c3_section_paragraph_table_v1"
        )
        by_hash = {c.text_sha256: c.chunk_id for c in early}
        assert all(c.duplicate_of_chunk_id is None for c in early)
        assert all(c.duplicate_of_chunk_id == by_hash[c.text_sha256] for c in late), order


def test_unsupported_form_families_are_skipped_without_sec_requests(world: World) -> None:
    proxy = world.filings.add(make_filing("0000777001-26-000090", form="DEF 14A"))
    outcome = world.pipeline.ingest_filing(proxy.filing_id)
    assert outcome.error_code is None and world.sec.calls == []
    assert world.filings.get_filing(proxy.filing_id).stage_status.fetch is StageStatus.skipped


def test_force_refetch_downloads_again_but_never_duplicates_an_artifact(world: World) -> None:
    filing = script_10k(world)
    world.pipeline.ingest_filing(filing.filing_id)
    artifacts = set(world.artifacts.artifacts)
    world.pipeline.ingest_filing(filing.filing_id, options=IngestOptions(force_refetch=True))
    assert len(world.sec.calls_of("document")) == 2
    assert set(world.artifacts.artifacts) == artifacts
