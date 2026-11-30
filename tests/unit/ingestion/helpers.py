"""Shared builders for the ingestion tests (synthetic fixtures, section rows, a fake world)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

from cii.contracts.documents import DocumentSection
from cii.contracts.enums import FormFamily
from cii.contracts.filing import Filing
from cii.contracts.ids import section_id_for, sha256_hex
from cii.ingestion.chunking import load_chunking_config
from cii.ingestion.chunking.splitting import estimate_tokens
from cii.ingestion.html_normalizer import HtmlNormalizer
from cii.ingestion.models import (
    ChunkContext,
    ChunkingConfig,
    DocumentRole,
    IngestionConfig,
    NormalizedDocument,
    SectioningResult,
)
from cii.ingestion.pipeline import IngestionPipelineService
from cii.ingestion.repo import InMemoryDocumentRepository
from cii.ingestion.sectioners import sectionize
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import InMemoryJobEventLog
from tests.fakes.ingestion import (
    NOW,
    FakeArtifactRegistry,
    FakeFilingRegistry,
    FakeSecClient,
    FakeSecUrls,
    document_list,
    make_filing,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "ingestion"
GOLDEN = FIXTURES / "golden"
NORMALIZED_ID = UUID("00000000-0000-4000-8000-000000000001")
FILING_ID = UUID("00000000-0000-4000-8000-000000000002")
SOURCE_ID = UUID("00000000-0000-4000-8000-000000000003")
CONTEXT = ChunkContext("SYNTHETIC POLYMERS CORP", "10-K", date(2025, 12, 31), date(2026, 2, 20))

# Synthetic identities (every CIK and accession below is invented).
ISSUER_CIK = "0000777001"
CO_REGISTRANT_CIK = "0000777002"
AGENT_CIK = "0001999999"
ACCESSION_10K = "0000777001-26-000010"
ACCESSION_10Q = "0000777001-25-000020"
ACCESSION_8K = "0001999999-25-000030"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def normalize(data: bytes | str, content_type: str | None = "text/html") -> NormalizedDocument:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return HtmlNormalizer().normalize(raw, content_type=content_type)


def section_rows(
    doc: NormalizedDocument,
    result: SectioningResult,
    *,
    normalized_id: UUID = NORMALIZED_ID,
    filing_id: UUID = FILING_ID,
    source_id: UUID = SOURCE_ID,
) -> list[DocumentSection]:
    rows: list[DocumentSection] = []
    for ordinal, draft in enumerate(result.sections):
        text = doc.text[draft.char_start : draft.char_end]
        rows.append(
            DocumentSection(
                section_id=section_id_for(normalized_id, ordinal),
                filing_id=filing_id,
                source_artifact_id=source_id,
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
                parser_name="cii.ingestion.sectioner",
                parser_version="1.0.0",
            )
        )
    return rows


def sectioned(
    name: str,
    family: FormFamily,
    role: DocumentRole = DocumentRole.primary,
    items: tuple[str, ...] = (),
) -> tuple[NormalizedDocument, SectioningResult, list[DocumentSection]]:
    doc = normalize(fixture_bytes(name))
    result = sectionize(doc, form_family=family, role=role, expected_items=items)
    return doc, result, section_rows(doc, result)


def chunking_config() -> ChunkingConfig:
    return load_chunking_config()


@dataclass
class World:
    """A pipeline wired to fakes, plus scripted SEC responses for three synthetic filings."""

    sec: FakeSecClient
    urls: FakeSecUrls
    filings: FakeFilingRegistry
    artifacts: FakeArtifactRegistry
    documents: InMemoryDocumentRepository
    events: InMemoryJobEventLog
    clock: FixedClock
    pipeline: IngestionPipelineService

    def rebuild(self, *, parser_version: str | None = None, quarantine: bool = True) -> None:
        """A new pipeline instance over the same stores (a process restart)."""
        self.pipeline = _pipeline(self, parser_version=parser_version, quarantine=quarantine)

    def event_types(self, stage: str | None = None) -> list[tuple[str, str]]:
        return [
            (e.stage.value, e.event_type.value)
            for e in self.events.events
            if stage is None or e.stage.value == stage
        ]


def _pipeline(
    world: World, *, parser_version: str | None = None, quarantine: bool = True
) -> IngestionPipelineService:
    return IngestionPipelineService(
        sec=world.sec,
        urls=world.urls,
        filings=world.filings,
        artifacts=world.artifacts,
        documents=world.documents,
        events=world.events,
        clock=world.clock,
        config=IngestionConfig(chunking=chunking_config(), parser_version=parser_version),
        quarantine=world.filings if quarantine else None,
    )


def make_world(tmp_path: Path, *, quarantine: bool = True) -> World:
    staging = tmp_path / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    urls = FakeSecUrls()
    clock = FixedClock(NOW)
    world = World(
        sec=FakeSecClient(staging=staging, urls=urls),
        urls=urls,
        filings=FakeFilingRegistry(urls=urls),
        artifacts=FakeArtifactRegistry(),
        documents=InMemoryDocumentRepository(),
        events=InMemoryJobEventLog(clock),
        clock=clock,
        pipeline=None,  # type: ignore[arg-type]
    )
    world.pipeline = _pipeline(world, quarantine=quarantine)
    return world


def script_10k(
    world: World,
    *,
    html: bytes | None = None,
    accession: str = ACCESSION_10K,
    exhibits: list[tuple[str, str, bytes]] | None = None,
) -> Filing:
    filing = world.filings.add(make_filing(accession, form="10-K", primary_document="spc-10k.htm"))
    documents = [("10-K", "spc-10k.htm")] + [(t, n) for t, n, _ in exhibits or []]
    world.sec.headers[(ISSUER_CIK, accession)] = document_list(
        accession,
        form="10-K",
        filers=[(ISSUER_CIK, "SYNTHETIC POLYMERS CORP")],
        documents=documents,
    )
    world.sec.documents[(ISSUER_CIK, accession, "spc-10k.htm")] = html or fixture_bytes(
        "synthetic_10k.htm"
    )
    for _type, name, content in exhibits or []:
        world.sec.documents[(ISSUER_CIK, accession, name)] = content
    return filing


def script_10q(world: World) -> Filing:
    filing = world.filings.add(
        make_filing(
            ACCESSION_10Q,
            form="10-Q",
            primary_document="spc-10q.htm",
            filing_date=date(2025, 11, 5),
            report_date=date(2025, 9, 30),
        )
    )
    world.sec.headers[(ISSUER_CIK, ACCESSION_10Q)] = document_list(
        ACCESSION_10Q,
        form="10-Q",
        filers=[(ISSUER_CIK, "SYNTHETIC POLYMERS CORP")],
        documents=[("10-Q", "spc-10q.htm")],
    )
    world.sec.documents[(ISSUER_CIK, ACCESSION_10Q, "spc-10q.htm")] = fixture_bytes(
        "synthetic_10q.htm"
    )
    return filing


def script_8k(world: World) -> Filing:
    """An agent-filed 8-K: the submitter is a filing agent, the issuer is linked."""
    filing = world.filings.add(
        make_filing(
            ACCESSION_8K,
            form="8-K",
            linked=[ISSUER_CIK],
            items=["2.02", "9.01"],
            primary_document="spc-8k.htm",
            filing_date=date(2025, 10, 30),
            report_date=date(2025, 10, 30),
        )
    )
    world.sec.headers[(ISSUER_CIK, ACCESSION_8K)] = document_list(
        ACCESSION_8K,
        form="8-K",
        filers=[(ISSUER_CIK, "SYNTHETIC POLYMERS CORP")],
        documents=[("8-K", "spc-8k.htm"), ("EX-99.1", "spc-ex" + "991.htm"), ("GRAPHIC", "logo.jpg")],
        items=["Results of Operations and Financial Condition"],
    )
    world.sec.documents[(ISSUER_CIK, ACCESSION_8K, "spc-8k.htm")] = fixture_bytes(
        "synthetic_8k.htm"
    )
    world.sec.documents[(ISSUER_CIK, ACCESSION_8K, "spc-ex" + "991.htm")] = fixture_bytes(
        "synthetic_ex99.htm"
    )
    return filing


__all__ = [
    "ACCESSION_8K",
    "ACCESSION_10K",
    "ACCESSION_10Q",
    "AGENT_CIK",
    "CONTEXT",
    "CO_REGISTRANT_CIK",
    "FIXTURES",
    "GOLDEN",
    "ISSUER_CIK",
    "World",
    "chunking_config",
    "fixture_bytes",
    "make_world",
    "normalize",
    "script_8k",
    "script_10k",
    "script_10q",
    "section_rows",
    "sectioned",
]
