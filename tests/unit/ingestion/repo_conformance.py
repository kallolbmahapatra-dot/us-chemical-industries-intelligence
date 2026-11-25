"""One behavioural suite for every ``DocumentRepository`` / ``DenseUnitRepository`` implementation.

Subclasses implement ``make_repositories()`` and, when the backing store has foreign keys to the
registry tables (PostgreSQL), ``create_parents()`` to insert minimal ``filing`` and
``source_artifact`` rows. The in-memory implementation runs in ``test_repo_conformance.py``;
PostgreSQL runs the same tests in ``tests/integration/test_ingestion_pg.py`` as ``cii_worker``.
"""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

import pytest

from cii.contracts.documents import Chunk, DocumentSection, Locator
from cii.contracts.enums import (
    ChunkContentType,
    Confidence,
    DenseUnitReason,
    SectionExtractionMethod,
)
from cii.contracts.errors import StorageError
from cii.contracts.ids import chunk_id_for, dense_unit_id_for, section_id_for, sha256_hex
from cii.ingestion.models import DenseUnitPlanRecord, DenseUnitRecord
from cii.ingestion.repo import DenseUnitRepository, DocumentRepository
from tests.unit.ingestion.helpers import chunking_config

FILING_A = UUID("10000000-0000-4000-8000-00000000000a")
FILING_B = UUID("10000000-0000-4000-8000-00000000000b")
SOURCE_A = UUID("20000000-0000-4000-8000-00000000000a")
SOURCE_B = UUID("20000000-0000-4000-8000-00000000000b")
NORMALIZED_A = UUID("30000000-0000-4000-8000-00000000000a")
NORMALIZED_A2 = UUID("30000000-0000-4000-8000-0000000000a2")
NORMALIZED_B = UUID("30000000-0000-4000-8000-00000000000b")
CHUNK_SET_A = UUID("40000000-0000-4000-8000-00000000000a")
CHUNK_SET_B = UUID("40000000-0000-4000-8000-00000000000b")
C1 = "c1_fixed_window_v1"
C3 = "c3_section_paragraph_table_v1"


def section(
    normalized: UUID, ordinal: int, *, filing: UUID = FILING_A, source: UUID = SOURCE_A
) -> DocumentSection:
    start = ordinal * 1000
    return DocumentSection(
        section_id=section_id_for(normalized, ordinal),
        filing_id=filing,
        source_artifact_id=source,
        normalized_artifact_id=normalized,
        section_code=f"10K.ITEM_{ordinal + 1}",
        section_title=f"Item {ordinal + 1}. Titel — “quoted” ü",
        ordinal=ordinal,
        char_start=start,
        char_end=start + 900,
        anchor_id=f"item{ordinal + 1}" if ordinal else None,
        page_hint="page 3 (approximate)" if ordinal else None,
        heading_path=[f"Item {ordinal + 1}", "Note 12 — Debt"],
        text_sha256=sha256_hex(f"section {normalized} {ordinal}"),
        char_count=900,
        token_estimate=225,
        extraction_method=SectionExtractionMethod.item_heading_regex,
        extraction_confidence=Confidence.high,
        flags=["stub", "table_heavy"] if ordinal == 1 else [],
        parser_name="cii.ingestion.sectioner",
        parser_version="1.0.0",
    )


def chunk(
    owner: DocumentSection,
    ordinal: int,
    *,
    chunker_id: str = C3,
    chunk_set: UUID = CHUNK_SET_A,
    text: str | None = None,
    duplicate_of: UUID | None = None,
) -> Chunk:
    start = owner.char_start + ordinal * 100
    end = start + 90
    return Chunk(
        chunk_id=chunk_id_for(owner.normalized_artifact_id, chunker_id, start, end),
        section_id=owner.section_id,
        filing_id=owner.filing_id,
        source_artifact_id=owner.source_artifact_id,
        normalized_artifact_id=owner.normalized_artifact_id,
        chunk_set_artifact_id=chunk_set,
        chunker_id=chunker_id,
        ordinal_in_section=ordinal,
        char_start=start,
        char_end=end,
        content_type=ChunkContentType.table if ordinal % 2 else ChunkContentType.narrative,
        text_sha256=sha256_hex(text if text is not None else f"text {start}"),
        embed_text_sha256=sha256_hex(f"embed {start}"),
        token_estimate=23,
        locator=Locator(
            section_code=owner.section_code,
            section_title=owner.section_title,
            heading_path=list(owner.heading_path),
            anchor_id=owner.anchor_id,
            page_hint=owner.page_hint,
            table_index=ordinal if ordinal % 2 else None,
            char_start=start,
            char_end=end,
            crosses_section=False,
        ),
        duplicate_of_chunk_id=duplicate_of,
    )


def plan(
    chunk_id: UUID, units: int, *, version: str = "dense_unit_planner_v1"
) -> DenseUnitPlanRecord:
    return DenseUnitPlanRecord(
        chunk_id=chunk_id,
        planner_version=version,
        serializer_version="dense_serializer_v1",
        tokenizer_id="test-whitespace@v1#" + "0" * 64,
        token_budget=400,
        status="planned",
        reason=DenseUnitReason.ok,
        units=tuple(
            DenseUnitRecord(
                dense_unit_id=dense_unit_id_for(chunk_id, version, ordinal),
                ordinal=ordinal,
                span_start=ordinal * 30,
                span_end=ordinal * 30 + 30,
                input_sha256=sha256_hex(f"{chunk_id}:{ordinal}"),
                token_count=12 + ordinal,
            )
            for ordinal in range(units)
        ),
    )


def unprocessable(chunk_id: UUID, reason: DenseUnitReason) -> DenseUnitPlanRecord:
    return DenseUnitPlanRecord(
        chunk_id=chunk_id,
        planner_version="dense_unit_planner_v1",
        serializer_version="dense_serializer_v1",
        tokenizer_id=None,
        token_budget=None,
        status="unprocessable",
        reason=reason,
        units=(),
    )


def sqlstate(excinfo: pytest.ExceptionInfo[StorageError]) -> object:
    return excinfo.value.details.get("sqlstate")


class DocumentRepositoryConformance:
    """Mixin: define ``make_repositories`` (and ``create_parents`` when needed)."""

    def make_repositories(
        self,
    ) -> tuple[DocumentRepository, DenseUnitRepository]:  # pragma: no cover
        raise NotImplementedError

    def create_parents(self) -> None:
        """Insert the registry-owned parent rows the store's foreign keys need (default: none)."""

    @pytest.fixture
    def repos(self) -> tuple[DocumentRepository, DenseUnitRepository]:
        documents, dense = self.make_repositories()
        self.create_parents()
        config = chunking_config()
        documents.ensure_chunker_config(config.chunkers[C1])
        documents.ensure_chunker_config(config.chunkers[C3])
        return documents, dense

    @pytest.fixture
    def documents(
        self, repos: tuple[DocumentRepository, DenseUnitRepository]
    ) -> DocumentRepository:
        return repos[0]

    @pytest.fixture
    def dense(self, repos: tuple[DocumentRepository, DenseUnitRepository]) -> DenseUnitRepository:
        return repos[1]

    # --- sections ------------------------------------------------------------------------------

    def test_sections_round_trip_in_ordinal_order_and_inserts_are_idempotent(
        self, documents: DocumentRepository
    ) -> None:
        rows = [section(NORMALIZED_A, 2), section(NORMALIZED_A, 0), section(NORMALIZED_A, 1)]
        documents.add_sections(rows)
        documents.add_sections(rows)
        assert documents.sections_for_normalized(NORMALIZED_A) == sorted(
            rows, key=lambda s: s.ordinal
        )
        assert documents.sections_for_filing(FILING_A) == sorted(rows, key=lambda s: s.ordinal)
        assert documents.sections_for_filing(FILING_B) == []

    def test_a_different_section_at_the_same_ordinal_is_rejected(
        self, documents: DocumentRepository
    ) -> None:
        documents.add_sections([section(NORMALIZED_A, 0)])
        clash = section(NORMALIZED_A, 0).model_copy(update={"section_id": UUID(int=12345)})
        with pytest.raises(StorageError) as excinfo:
            documents.add_sections([clash])
        assert sqlstate(excinfo) == "23505"

    # --- chunks --------------------------------------------------------------------------------

    def test_chunks_round_trip_with_locator_and_query_filters(
        self, documents: DocumentRepository
    ) -> None:
        owner = section(NORMALIZED_A, 0)
        documents.add_sections([owner])
        c3 = [chunk(owner, 1), chunk(owner, 0)]
        c1 = [chunk(owner, 0, chunker_id=C1)]
        documents.add_chunks(c3 + c1)
        documents.add_chunks(c3)  # idempotent
        assert documents.chunks_for_filing(FILING_A, C3) == sorted(c3, key=lambda c: c.char_start)
        assert documents.chunks_for_filing(FILING_A, C1) == c1
        assert documents.chunks_for_normalized(NORMALIZED_A, C3) == sorted(
            c3, key=lambda c: c.char_start
        )
        unknown = UUID(int=999)
        wanted = [c3[0].chunk_id, unknown, c1[0].chunk_id]
        assert documents.get_chunks(wanted) == [c3[0], c1[0]]
        assert documents.active_chunks_by_text_sha256(C3, {c3[0].text_sha256}) == [c3[0]]
        assert documents.active_chunks_by_text_sha256(C1, {c3[0].text_sha256}) == []

    def test_chunks_need_their_section_and_chunker_config(
        self, documents: DocumentRepository
    ) -> None:
        owner = section(NORMALIZED_A, 0)
        with pytest.raises(StorageError) as excinfo:
            documents.add_chunks([chunk(owner, 0)])
        assert sqlstate(excinfo) == "23503"
        documents.add_sections([owner])
        unconfigured = chunk(owner, 0).model_copy(update={"chunker_id": "c9_unconfigured"})
        with pytest.raises(StorageError) as excinfo:
            documents.add_chunks([unconfigured])
        assert sqlstate(excinfo) == "23503"

    def test_a_different_chunk_in_the_same_slot_is_rejected(
        self, documents: DocumentRepository
    ) -> None:
        owner = section(NORMALIZED_A, 0)
        documents.add_sections([owner])
        documents.add_chunks([chunk(owner, 0)])
        clash = chunk(owner, 3).model_copy(update={"ordinal_in_section": 0})
        with pytest.raises(StorageError) as excinfo:
            documents.add_chunks([clash])
        assert sqlstate(excinfo) == "23505"

    def test_duplicate_pointers_are_set_cleared_and_must_reference_chunks(
        self, documents: DocumentRepository
    ) -> None:
        owner_a = section(NORMALIZED_A, 0)
        owner_b = section(NORMALIZED_B, 0, filing=FILING_B, source=SOURCE_B)
        documents.add_sections([owner_a, owner_b])
        first = chunk(owner_a, 0, text="same text")
        second = chunk(
            owner_b, 0, chunk_set=CHUNK_SET_B, text="same text", duplicate_of=first.chunk_id
        )
        documents.add_chunks([second, first])  # canonical resolved within the batch
        assert documents.get_chunks([second.chunk_id])[0].duplicate_of_chunk_id == first.chunk_id
        documents.set_duplicate_of({second.chunk_id: None, first.chunk_id: second.chunk_id})
        a, b = documents.get_chunks([first.chunk_id, second.chunk_id])
        assert (a.duplicate_of_chunk_id, b.duplicate_of_chunk_id) == (second.chunk_id, None)
        assert {
            c.chunk_id for c in documents.active_chunks_by_text_sha256(C3, {first.text_sha256})
        } == {first.chunk_id, second.chunk_id}
        with pytest.raises(StorageError) as excinfo:
            documents.set_duplicate_of({first.chunk_id: UUID(int=4242)})
        assert sqlstate(excinfo) == "23503"
        with pytest.raises(StorageError) as excinfo:
            documents.add_chunks([chunk(owner_a, 2, duplicate_of=UUID(int=4243))])
        assert sqlstate(excinfo) == "23503"

    def test_supersede_hides_rows_from_active_queries_but_never_deletes_them(
        self, documents: DocumentRepository
    ) -> None:
        old, new = section(NORMALIZED_A, 0), section(NORMALIZED_A2, 0)
        documents.add_sections([old, new])
        old_chunk, new_chunk = chunk(old, 0, text="old text"), chunk(new, 0, text="new text")
        documents.add_chunks([old_chunk, new_chunk])
        assert documents.supersede(FILING_A, keep_normalized_ids={NORMALIZED_A2}) == (1, 1)
        assert documents.supersede(FILING_A, keep_normalized_ids={NORMALIZED_A2}) == (0, 0)
        assert documents.sections_for_filing(FILING_A) == [new]
        assert documents.chunks_for_filing(FILING_A, C3) == [new_chunk]
        assert documents.active_chunks_by_text_sha256(C3, {old_chunk.text_sha256}) == []
        assert documents.sections_for_normalized(NORMALIZED_A) == [old]  # kept
        assert documents.get_chunks([old_chunk.chunk_id]) == [old_chunk]  # kept
        documents.add_sections([old])
        documents.add_chunks([old_chunk])  # re-inserting re-activates
        assert old in documents.sections_for_filing(FILING_A)
        assert old_chunk in documents.chunks_for_filing(FILING_A, C3)

    def test_ensure_chunker_config_is_idempotent(self, documents: DocumentRepository) -> None:
        config = chunking_config().chunkers[C1]
        documents.ensure_chunker_config(config)
        documents.ensure_chunker_config(config)

    # --- dense units ---------------------------------------------------------------------------

    def _chunk_ids(self, documents: DocumentRepository) -> tuple[UUID, UUID]:
        owner = section(NORMALIZED_A, 0)
        documents.add_sections([owner])
        first, second = chunk(owner, 0), chunk(owner, 1)
        documents.add_chunks([first, second])
        return first.chunk_id, second.chunk_id

    def test_dense_plans_round_trip_and_are_replaced_atomically(
        self, documents: DocumentRepository, dense: DenseUnitRepository
    ) -> None:
        first, second = self._chunk_ids(documents)
        stored = plan(first, 3)
        dense.save_plan(stored)
        dense.save_plan(unprocessable(second, DenseUnitReason.token_budget_not_approved))
        assert dense.plans_for([second, first], "dense_unit_planner_v1") == [
            unprocessable(second, DenseUnitReason.token_budget_not_approved),
            stored,
        ]
        assert dense.plans_for([first], "dense_unit_planner_v2") == []
        replacement = unprocessable(first, DenseUnitReason.over_limit_no_safe_split)
        dense.save_plan(replacement)
        assert dense.plans_for([first], "dense_unit_planner_v1") == [replacement]
        dense.save_plan(plan(first, 2))
        assert dense.plans_for([first], "dense_unit_planner_v1") == [plan(first, 2)]
        other_version = plan(first, 1, version="dense_unit_planner_v2")
        dense.save_plan(other_version)
        assert dense.plans_for([first], "dense_unit_planner_v2") == [other_version]

    def test_dense_plans_enforce_the_table_constraints(
        self, documents: DocumentRepository, dense: DenseUnitRepository
    ) -> None:
        first, second = self._chunk_ids(documents)
        with pytest.raises(StorageError) as excinfo:
            dense.save_plan(plan(UUID(int=31337), 1))
        assert sqlstate(excinfo) == "23503"
        with pytest.raises(StorageError) as excinfo:
            dense.save_plan(replace(plan(first, 1), units=()))  # planned without units
        assert sqlstate(excinfo) == "23514"
        with pytest.raises(StorageError) as excinfo:
            dense.save_plan(replace(plan(first, 1), token_budget=None))
        assert sqlstate(excinfo) == "23514"
        dense.save_plan(plan(first, 1))
        stolen = replace(plan(second, 1), units=plan(first, 1).units)  # unit id of another chunk
        with pytest.raises(StorageError) as excinfo:
            dense.save_plan(stolen)
        assert sqlstate(excinfo) == "23505"
