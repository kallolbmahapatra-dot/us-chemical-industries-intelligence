"""Synthetic registry/ingestion data and fakes of the Protocols ``cii.indexing`` and
``cii.retrieval`` consume (``cii.ingestion.api``, ``cii.registry.api``, ``cii.sec.api``).

Everything here is synthetic (made-up CIKs, accessions and texts); no SEC data is used.
The fakes implement only the Protocol methods the code under test calls.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid5

from cii.contracts.documents import Chunk, ChunkText, DenseUnit, DenseUnitPlan, Locator
from cii.contracts.enums import (
    ArchiveCikStatus,
    ChunkContentType,
    DenseUnitReason,
    ErrorCode,
    FilingIssuerEvidence,
    FormFamily,
    IndexPurpose,
    LastSuccessfulStage,
    PipelineStage,
    SecPresence,
    StageStatus,
)
from cii.contracts.errors import CIIError, IndexingError, StorageError
from cii.contracts.filing import (
    Filing,
    FilingIssuerLink,
    FilingQuery,
    ProcessingVersions,
    StageStatusSet,
    archive_directory_url,
    form_family_of,
    is_amendment_form,
)
from cii.contracts.ids import (
    NS_CII,
    chunk_id_for,
    dense_unit_id_for,
    filing_id_for,
    issuer_id_for,
    sha256_hex,
)
from cii.contracts.indexing import IndexSpec
from cii.contracts.sec_payloads import HeaderFiler
from cii.indexing.service import IndexingConfig
from cii.platform.vectorstore.search_port import DenseLayout

START = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
PLANNER_VERSION = "dense_unit_planner_v1"
SERIALIZER_VERSION = "dense_serializer_v1"
TOKENIZER_ID = "bge-small-en-v1.5-tokenizer@synthetic#" + "0" * 64
CHUNKER_ID = "c2_section_recursive_v1"
MODEL_ID = "BAAI/bge-small-en-v1.5"
CANARY = "a" * 64

NAMES = {"0000012345": "Acme Chemical Corp", "0000067890": "Beta Polymers Inc"}


def indexing_config(layout: DenseLayout = DenseLayout.multivector_maxsim, **overrides: Any) -> IndexingConfig:
    values: dict[str, Any] = {
        "layout": layout,
        "preprocessing_version": "bge_raw_v1",
        "serializer_version": SERIALIZER_VERSION,
        "planner_version": PLANNER_VERSION,
        "tokenizer_id": TOKENIZER_ID,
        "build_batch_chunks": 4,
    }
    values.update(overrides)
    return IndexingConfig(**values)


def index_spec(index_id: str = "c2_v1_e1", **overrides: Any) -> IndexSpec:
    values: dict[str, Any] = {
        "index_id": index_id,
        "purpose": IndexPurpose.serving,
        "chunker_id": CHUNKER_ID,
        "embedding_model_id": MODEL_ID,
        "embedding_dim": 384,
        "embedding_canary_hash": CANARY,
        "lexical_config": {"tokenizer": "word", "stemmer": "snowball_english", "k": 1.2, "b": 0.75},
    }
    values.update(overrides)
    return IndexSpec(**values)


def make_filing(
    *,
    accession: str = "0000012345-25-000001",
    ciks: Sequence[str] = ("0000012345",),
    form: str = "10-K",
    filing_date: date = date(2025, 2, 20),
    report_date: date | None = date(2024, 12, 31),
    fye: Sequence[str | None] | str | None = "1231",
    verified: bool = True,
    archive_cik: str | None = None,
    primary_document: str = "main.htm",
    header: bool = True,
) -> Filing:
    archive = (archive_cik or ciks[0]) if verified else None
    fyes = list(fye) if isinstance(fye, list | tuple) else [fye] * len(ciks)
    filers = [
        HeaderFiler(
            ordinal=index + 1,
            cik=cik,
            conformed_name=NAMES.get(cik, f"Synthetic Filer {cik}"),
            sic="2800",
            state_of_incorporation="DE",
            fiscal_year_end_mmdd=fyes[index],
            form_type=form,
            file_number=None,
            film_number=None,
        )
        for index, cik in enumerate(ciks)
    ] if (verified and header) else []
    links = [
        FilingIssuerLink(
            issuer_id=issuer_id_for(cik),
            cik=cik,
            evidence=FilingIssuerEvidence.submissions_and_header,
            header_filer_ordinal=index + 1,
        )
        for index, cik in enumerate(ciks)
    ]
    directory = archive_directory_url(archive, accession) if archive else None
    return Filing(
        filing_id=filing_id_for(accession),
        accession_number=accession,
        form=form,
        form_family=form_family_of(form),
        is_amendment=is_amendment_form(form),
        filing_date=filing_date,
        report_date=report_date,
        items=[],
        primary_document=primary_document,
        primary_doc_description=None,
        is_xbrl=True,
        is_inline_xbrl=True,
        submitter_cik=accession[:10],
        submitter_is_filer=True,
        archive_cik=archive,
        archive_cik_status=ArchiveCikStatus.verified if verified else ArchiveCikStatus.unresolved,
        linked_issuers=links,
        header_filers=filers,
        sec_filing_index_url=(directory + f"{accession}-index.htm") if directory else None,
        sec_primary_document_url=(directory + primary_document) if directory else None,
        sec_filing_directory_url=directory,
        sec_presence=SecPresence.listed,
        amends_filing_id=None,
        stage_status=StageStatusSet(
            fetch=StageStatus.succeeded,
            parse=StageStatus.succeeded,
            validate=StageStatus.succeeded,
            index=StageStatus.pending,
        ),
        last_successful_stage=LastSuccessfulStage.validate,
        last_error_code=None,
        processing_versions=ProcessingVersions(),
    )


def source_artifact_id(filing: Filing, document: str) -> UUID:
    return uuid5(NS_CII, f"synthetic-original:{filing.accession_number}:{document}")


@dataclass
class ChunkFixture:
    chunk: Chunk
    text: ChunkText


def make_chunk(
    filing: Filing,
    text: str,
    *,
    char_start: int = 0,
    section_code: str = "10K.ITEM_7",
    section_title: str | None = "Management's Discussion and Analysis",
    content_type: ChunkContentType = ChunkContentType.narrative,
    document: str | None = None,
    anchor_id: str | None = "item7",
    header: str | None = None,
) -> ChunkFixture:
    document = document or filing.primary_document or "main.htm"
    source = source_artifact_id(filing, document)
    normalized = uuid5(NS_CII, f"synthetic-normalized:{source}")
    header = header if header is not None else (
        f"{' / '.join(f.conformed_name for f in filing.header_filers)} | {filing.form} | "
        f"filed {filing.filing_date.isoformat()} | {section_title or ''}"
    )
    embed_text = f"{header}\n\n{text}"
    char_end = char_start + len(text)
    chunk_id = chunk_id_for(normalized, CHUNKER_ID, char_start, char_end)
    locator = Locator(
        section_code=section_code,
        section_title=section_title,
        heading_path=[section_title] if section_title else [],
        anchor_id=anchor_id,
        page_hint=None,
        table_index=None,
        char_start=char_start,
        char_end=char_end,
    )
    chunk = Chunk(
        chunk_id=chunk_id,
        section_id=uuid5(NS_CII, f"synthetic-section:{normalized}:{section_code}"),
        filing_id=filing.filing_id,
        source_artifact_id=source,
        normalized_artifact_id=normalized,
        chunk_set_artifact_id=uuid5(NS_CII, f"synthetic-chunkset:{normalized}"),
        chunker_id=CHUNKER_ID,
        ordinal_in_section=char_start,
        char_start=char_start,
        char_end=char_end,
        content_type=content_type,
        text_sha256=sha256_hex(text),
        embed_text_sha256=sha256_hex(embed_text),
        token_estimate=max(1, len(embed_text) // 4),
        locator=locator,
        duplicate_of_chunk_id=None,
    )
    return ChunkFixture(chunk=chunk, text=ChunkText(chunk_id=chunk_id, text=text, embed_text=embed_text))


def make_plan(
    fixture: ChunkFixture,
    *,
    units: int = 1,
    planner_version: str = PLANNER_VERSION,
    serializer_version: str = SERIALIZER_VERSION,
    tokenizer_id: str | None = TOKENIZER_ID,
    unprocessable: DenseUnitReason | None = None,
) -> DenseUnitPlan:
    chunk_id = fixture.chunk.chunk_id
    if unprocessable is not None:
        return DenseUnitPlan(
            chunk_id=chunk_id,
            planner_version=planner_version,
            serializer_version=serializer_version,
            tokenizer_id=tokenizer_id,
            token_budget=None,
            status="unprocessable",
            reason=unprocessable,
            units=[],
        )
    text = fixture.text.text
    bounds = [round(i * len(text) / units) for i in range(units + 1)]
    dense_units = []
    for ordinal in range(units):
        start, end = bounds[ordinal], bounds[ordinal + 1]
        input_text = f"unit {ordinal}: {text[start:end]}"
        dense_units.append(
            DenseUnit(
                dense_unit_id=dense_unit_id_for(chunk_id, planner_version, ordinal),
                chunk_id=chunk_id,
                ordinal=ordinal,
                planner_version=planner_version,
                span_start=start,
                span_end=end,
                input_text=input_text,
                input_sha256=sha256_hex(input_text),
                token_count=max(1, len(input_text) // 4),
            )
        )
    return DenseUnitPlan(
        chunk_id=chunk_id,
        planner_version=planner_version,
        serializer_version=serializer_version,
        tokenizer_id=tokenizer_id,
        token_budget=400,
        status="planned",
        reason=DenseUnitReason.ok,
        units=dense_units,
    )


def _missing(kind: str) -> StorageError:
    return StorageError(
        ErrorCode.STORE_NOT_FOUND, retryable=False, user_message=f"{kind} not found."
    )


@dataclass
class FakeFilingRegistry:
    filings: dict[UUID, Filing] = field(default_factory=dict)
    calls: int = 0
    stage_calls: list[tuple[UUID, PipelineStage, StageStatus, ProcessingVersions | None]] = field(
        default_factory=list
    )

    def add(self, filing: Filing) -> Filing:
        self.filings[filing.filing_id] = filing
        return filing

    def get_filing(self, ref: UUID | str) -> Filing:
        self.calls += 1
        for filing in self.filings.values():
            if ref in (filing.filing_id, filing.accession_number):
                return filing
        raise _missing("filing")

    def set_stage_status(
        self,
        filing_id: UUID,
        stage: PipelineStage,
        status: StageStatus,
        *,
        error: CIIError | None = None,
        versions: ProcessingVersions | None = None,
    ) -> None:
        self.stage_calls.append((filing_id, stage, status, versions))
        filing = self.filings[filing_id]
        stages = filing.stage_status.model_copy(update={stage.value: status})
        update: dict[str, object] = {"stage_status": stages}
        if versions is not None:  # merge non-empty fields, as the registry does
            current = filing.processing_versions
            update["processing_versions"] = ProcessingVersions(
                parser=versions.parser or current.parser,
                sectioner=versions.sectioner or current.sectioner,
                chunkers=list(versions.chunkers) or list(current.chunkers),
                serving_index=versions.serving_index or current.serving_index,
            )
        self.filings[filing_id] = filing.model_copy(update=update)

    def list_filings(self, q: FilingQuery) -> list[Filing]:
        found = [
            f for f in self.filings.values()
            if (not q.only_indexed or f.stage_status.index is StageStatus.succeeded)
            and (not q.issuer_ids or {link.issuer_id for link in f.linked_issuers} & set(q.issuer_ids))
        ]
        return found[: q.limit] if q.limit else found


@dataclass
class FakeLinks:
    registry: FakeFilingRegistry
    overrides: dict[UUID, list[UUID]] = field(default_factory=dict)

    def issuer_ids_for(self, filing_ids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        found: dict[UUID, list[UUID]] = {}
        for filing_id in filing_ids:
            if filing_id in self.overrides:
                found[filing_id] = list(self.overrides[filing_id])
            elif filing_id in self.registry.filings:
                found[filing_id] = [
                    link.issuer_id for link in self.registry.filings[filing_id].linked_issuers
                ]
        return found


@dataclass
class FakeChunks:
    fixtures: dict[UUID, ChunkFixture] = field(default_factory=dict)
    broken_text: set[UUID] = field(default_factory=set)

    def add(self, fixture: ChunkFixture) -> ChunkFixture:
        self.fixtures[fixture.chunk.chunk_id] = fixture
        return fixture

    # ChunkQuery
    def get_chunks(self, chunk_ids: Sequence[UUID]) -> list[Chunk]:
        return [self.fixtures[c].chunk for c in chunk_ids if c in self.fixtures]

    def chunks_for_filing(self, filing_id: UUID, chunker_id: str) -> list[Chunk]:
        return sorted(
            (
                f.chunk
                for f in self.fixtures.values()
                if f.chunk.filing_id == filing_id and f.chunk.chunker_id == chunker_id
            ),
            key=lambda chunk: chunk.char_start,
        )

    def sections_for_filing(self, filing_id: UUID) -> list[Any]:
        return []

    # ChunkTextReader
    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]:
        texts = []
        for chunk_id in chunk_ids:
            if chunk_id not in self.fixtures:
                continue
            text = self.fixtures[chunk_id].text
            if chunk_id in self.broken_text:
                text = text.model_copy(update={"text": text.text + " tampered"})
            texts.append(text)
        return texts


@dataclass
class FakePlanner:
    chunks: FakeChunks
    plans: dict[UUID, Any] = field(default_factory=dict)  # DenseUnitPlan or CIIError
    planned_on_demand: list[UUID] = field(default_factory=list)

    def plan(self, chunk: Chunk, text: ChunkText) -> DenseUnitPlan:
        self.planned_on_demand.append(chunk.chunk_id)
        stored = self.plans.get(chunk.chunk_id)
        if isinstance(stored, CIIError):
            raise stored
        if stored is not None:
            return stored
        return make_plan(self.chunks.fixtures[chunk.chunk_id])

    def plans_for(self, chunk_ids: Sequence[UUID]) -> list[DenseUnitPlan]:
        return [
            plan for c in chunk_ids if isinstance(plan := self.plans.get(c), DenseUnitPlan)
        ]


@dataclass
class FakeArtifacts:
    chunks: FakeChunks
    names: dict[UUID, str] = field(default_factory=dict)

    def register(self, filing: Filing, document: str) -> None:
        self.names[source_artifact_id(filing, document)] = document

    def get(self, artifact_id: UUID) -> Any:
        if artifact_id not in self.names:
            raise _missing("artifact")
        return SimpleNamespace(artifact_id=artifact_id, document_name=self.names[artifact_id])


class FakeSecUrls:
    def document(self, cik: str, accession: str, document_name: str) -> str:
        return archive_directory_url(cik, accession) + document_name

    def filing_index_page(self, cik: str, accession: str) -> str:
        return archive_directory_url(cik, accession) + f"{accession}-index.htm"


def store_error(failure: str = "unavailable") -> IndexingError:
    return IndexingError(
        ErrorCode.QDRANT_UNAVAILABLE,
        retryable=True,
        user_message="Qdrant is unavailable.",
        details={"failure": failure},
    )


def form_family(form: str) -> FormFamily:
    return form_family_of(form)
