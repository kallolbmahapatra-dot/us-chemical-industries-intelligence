"""The synthetic offline scenario shared by the end-to-end tests (moved from test_offline_pipeline).

One synthetic issuer, its SEC fixtures, the fake providers (SEC transport, Qdrant HTTP fake,
deterministic chat and embeddings, local object store, fixed clock) and the pipeline steps 1-4
(discovery, availability, ingestion, index lifecycle). ``tests/e2e_offline/test_offline_pipeline.py``
exercises the backend's internal HTTP routes over it; ``tests/integration_app`` exercises the
canonical public API v1 through the real Streamlit API client over it. Every identity, number and
sentence is synthetic (see ``tests/fixtures/sec/README.md``).
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from cii.app_services.composition import (
    Application,
    ObjectStoreBinding,
    Overrides,
)
from cii.app_services.providers import StorageTarget
from cii.config import Settings
from cii.contracts.enums import (
    BusinessCategory,
    CompanyFactsStatus,
    DataTier,
    DiscoverySourceKind,
    DownloadTestStatus,
    ExpectedCoverageStatus,
    IndexPurpose,
    IndustryClassification,
    PublishedTier,
    RunLifecycleStatus,
    SecReportingStatus,
    StageStatus,
)
from cii.contracts.facts import FactQuery
from cii.contracts.ids import issuer_id_for
from cii.contracts.indexing import IndexScope, IndexSpec
from cii.contracts.issuer import DiscoverySource
from cii.platform.clock import FixedClock
from cii.platform.db import TransactionalDatabase
from cii.platform.models.embedding_batch import BatchingEmbedder
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.agents import plan_json, retrieve_step
from tests.fakes.chat import FakeChatModel
from tests.fakes.embeddings import FakeEmbeddingModel
from tests.fakes.qdrant_search import FakeQdrantServer
from tests.fakes.sec import FakeSecServer, fixture_bytes, fixture_json, ok, ok_json
from tests.fakes.tokenizer import WhitespaceTokenCounter
from tests.helpers import BASE_ENV

CIK = "0009990001"
ISSUER_ID = issuer_id_for(CIK)
TENK = "0009990001-26-000010"
TENQ = "0009990001-26-000030"
ARCHIVE_DIR = "https://www.sec.gov/Archives/edgar/data/9990001/000999000126000010/"
INDEX_ID = "c2_v1_e2"  # dense generation 2 (planner v2), as the bootstrap now requires
CHUNKER_ID = "c2_section_recursive_v1"
HMAC_KEY = "e2e-offline-session-hmac-DO-NOT-LEAK-5d1e"
# 2026-06-15 12:00 in New York: the FY2025 10-K and the Q1 10-Q are filed, Q2 is not yet due.
NOW = datetime(2026, 6, 15, 16, 0, tzinfo=UTC)
INGESTION_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "ingestion"

QUESTION = "What environmental risks does Synthetic Polymers Corp describe?"
PLAN = plan_json(
    "risk_regulatory",
    [retrieve_step("s1", [CIK], query="environmental permits emissions")],
    ciks=[CIK],
)
SYNTHESIS = (
    "Synthetic Polymers Corp describes environmental permits that require monitoring of "
    "emissions [E1]."
)


# --- synthetic SEC -------------------------------------------------------------------------------


def _fy2025(tag: str, value: int, *, instant: bool = False) -> dict[str, Any]:
    """One FY2025 fact of the 10-K, in the Company Facts shape (synthetic)."""
    fact: dict[str, Any] = {
        "end": "2025-12-31",
        "val": value,
        "accn": TENK,
        "fy": 2025,
        "fp": "FY",
        "form": "10-K",
        "filed": "2026-02-20",
        "frame": "CY2025Q4I" if instant else "CY2025",
    }
    if not instant:
        fact = {"start": "2025-01-01", **fact}
    return {"label": tag, "description": f"Synthetic {tag}.", "units": {"USD": [fact]}}


def companyfacts() -> dict[str, Any]:
    """The fixture excerpt plus the facts the required concept groups and two metrics need."""
    doc = copy.deepcopy(fixture_json(f"companyfacts_CIK{CIK}.json"))
    gaap = doc["facts"]["us-gaap"]  # Revenues FY2025 = 4,567,000,000 comes from the fixture
    gaap["CostOfRevenue"] = _fy2025("CostOfRevenue", 3_425_250_000)
    gaap["GrossProfit"] = _fy2025("GrossProfit", 1_141_750_000)
    gaap["NetIncomeLoss"] = _fy2025("NetIncomeLoss", 456_700_000)
    gaap["NetCashProvidedByUsedInOperatingActivities"] = _fy2025(
        "NetCashProvidedByUsedInOperatingActivities", 700_000_000
    )
    gaap["Assets"] = _fy2025("Assets", 9_000_000_000, instant=True)
    gaap["StockholdersEquity"] = _fy2025("StockholdersEquity", 4_000_000_000, instant=True)
    return doc


def sec_server() -> FakeSecServer:
    server = FakeSecServer()
    server.add(f"/submissions/CIK{CIK}.json", ok_json(fixture_json(f"submissions_CIK{CIK}.json")))
    server.add(f"/api/xbrl/companyfacts/CIK{CIK}.json", ok_json(companyfacts()))
    for accession, document, source in (
        (TENK, "syn-20251231.htm", "synthetic_10k.htm"),
        (TENQ, "syn-20260331.htm", "synthetic_10q.htm"),
    ):
        directory = f"/Archives/edgar/data/9990001/{accession.replace('-', '')}"
        server.add(
            f"{directory}/{accession}-index-headers.html",
            ok(fixture_bytes(f"{accession}-index-headers.html")),
        )
        server.add(f"{directory}/{document}", ok((INGESTION_FIXTURES / source).read_bytes()))
    return server


# --- composition ---------------------------------------------------------------------------------


def settings(work: Path, *, extra: dict[str, str] | None = None) -> Settings:
    env = {
        **BASE_ENV,
        "CII_SEC_EGRESS_AUTHORIZED": "true",  # the transport is a MockTransport: nothing leaves
        "CII_SESSION_HMAC_KEY": HMAC_KEY,
        "CII_DENSE_LAYOUT": "multivector_maxsim",
        "CII_DENSE_UNIT_TOKEN_BUDGET": "256",
        "CII_IIT_CHAT_MAX_CONTEXT_TOKENS": "32768",
        "CII_WORK_DIR": str(work),
    }
    env.pop("CII_DATABASE_URL", None)
    env.update(extra or {})
    return Settings.from_env(env)


@dataclass
class Providers:
    """The fake providers shared by every application of one scenario."""

    sec: FakeSecServer
    qdrant: FakeQdrantServer
    chat: FakeChatModel
    overrides: Callable[[TransactionalDatabase | None], Overrides]


def providers(tmp_path: Path, *, candidate_ciks: tuple[str, ...] = (CIK,)) -> Providers:
    sec = sec_server()
    qdrant = FakeQdrantServer()
    chat = FakeChatModel([PLAN, SYNTHESIS])
    embedder = BatchingEmbedder(FakeEmbeddingModel(), dimension=384, request_timeout_s=5.0)
    store = qdrant.store(authorized=True)
    binding = ObjectStoreBinding(
        store=LocalObjectStore(tmp_path / "objects"),
        target=StorageTarget("local", "cii-artifacts"),
        writes_authorized=True,
    )
    clock = FixedClock(NOW)

    def overrides(database: TransactionalDatabase | None) -> Overrides:
        return Overrides(
            database=database,
            use_database=database is not None,
            sec_transport=sec.transport(),
            chat=chat,
            embedder=embedder,
            vector_store=store,
            object_store=binding,
            token_counter=WhitespaceTokenCounter(),
            clock=clock,
            candidate_ciks=candidate_ciks,
        )

    return Providers(sec=sec, qdrant=qdrant, chat=chat, overrides=overrides)


# --- steps 1-4: the pipeline, by direct service calls ---------------------------------------------


def run_pipeline(app: Application) -> None:
    # 1. discovery with an explicit candidate CIK -> eligibility decision
    summary = app.discovery.run_discovery(DiscoverySource(kind=DiscoverySourceKind.submissions_api))
    assert summary.status is RunLifecycleStatus.succeeded
    assert (summary.counts["candidates"], summary.counts["new"]) == (1, 1)
    assert summary.counts["by_sic"] == {"2821": 1}
    issuer = app.catalogue_repo.get_issuer(ISSUER_ID)
    assert issuer is not None and issuer.cik == CIK
    assert issuer.sec_reporting_status is SecReportingStatus.active
    assert issuer.current_decision_id is not None
    decision = app.catalogue_repo.get_decision(issuer.current_decision_id)
    assert decision is not None
    assert decision.classification is IndustryClassification.core
    assert decision.business_category is BusinessCategory.plastics_resins_elastomers
    assert "SIC_DEFAULT_CORE" in decision.reason_codes

    # 2. availability: window, counts, download tests, Company Facts and tier
    result = app.availability.evaluate(ISSUER_ID, download_test=True)
    assert (result.window_start_date, result.window_end_date) == (
        date(2025, 6, 16),
        date(2026, 6, 15),
    )
    assert (result.tenk_count, result.tenk_amendment_count, result.tenq_count) == (1, 1, 1)
    assert result.tenk_filing_dates == [date(2026, 2, 20)]
    assert result.expected_coverage.status is ExpectedCoverageStatus.current
    assert result.primary_download_status is DownloadTestStatus.ok
    assert [t.accession_number for t in result.download_tests] == [TENK, TENQ]
    assert result.companyfacts_status is CompanyFactsStatus.ok
    assert all(c.present for c in result.core_concept_coverage[:5])  # the required groups
    assert (result.data_tier, result.published_tier) == (DataTier.A, PublishedTier.A)
    assert result.failure_reasons == [] and result.run_status == "succeeded"
    loaded = app.facts.query(FactQuery(issuer_id=ISSUER_ID))
    assert {fact.tag for fact in loaded} >= {"Revenues", "CostOfRevenue", "NetIncomeLoss"}
    tenk = app.filings.get_filing(TENK)
    assert all(f.filing_id == tenk.filing_id for f in loaded if f.accession_number == TENK)

    # 3. ingestion of the 10-K
    outcome = app.ingestion.ingest_filing(tenk.filing_id)
    assert outcome.error_code is None
    stages = outcome.stage_status
    assert (stages.fetch, stages.parse, stages.validate) == (StageStatus.succeeded,) * 3
    chunk_sets = {s.chunker_id: s.chunk_count for s in outcome.chunk_sets}
    assert chunk_sets[CHUNKER_ID] > 0
    chunks = app.documents.chunks_for_filing(tenk.filing_id, CHUNKER_ID)
    assert len(chunks) == chunk_sets[CHUNKER_ID]

    # 4. index lifecycle on the fake Qdrant
    service = app.index_service
    assert service is not None
    service.create_index(
        IndexSpec(
            index_id=INDEX_ID,
            purpose=IndexPurpose.serving,
            chunker_id=CHUNKER_ID,
            embedding_model_id="BAAI/bge-small-en-v1.5",
            embedding_dim=384,
            embedding_canary_hash="a" * 64,
            lexical_config={
                "tokenizer": "word",
                "stemmer": "snowball_english",
                "k": 1.2,
                "b": 0.75,
            },
        )
    )
    assert service.enqueue_work_items(INDEX_ID, [tenk.filing_id]) == len(chunks)
    built = service.build(INDEX_ID, IndexScope())
    assert (built.upserted, built.failed, built.pending) == (len(chunks), 0, 0)
    verification = service.verify(INDEX_ID)
    assert verification.ok and verification.point_count == len(chunks)
    service.activate(INDEX_ID)
    assert service.serving_index().index_id == INDEX_ID
    indexed = app.filings.get_filing(TENK)
    assert indexed.stage_status.index is StageStatus.succeeded
    assert indexed.processing_versions.serving_index == INDEX_ID
