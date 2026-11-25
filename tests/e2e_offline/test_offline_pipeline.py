"""One synthetic issuer through the composed application, fully offline.

The application is built by the production composition root (``build_application`` /
``build_container`` / ``create_app``); only the provider adapters are replaced through
``Overrides``: the SEC transport is an ``httpx.MockTransport`` over the synthetic fixtures of
``tests/fixtures/sec`` (the 10-K and 10-Q primary documents are the synthetic documents of
``tests/fixtures/ingestion``), Qdrant is the HTTP-level fake, embeddings and chat are deterministic
fakes, artifacts go to a local object store under ``tmp_path`` and time is a ``FixedClock``. Every
socket and libpq connection stays blocked by ``tests/conftest.py`` (the PostgreSQL variant allows
loopback libpq only, exactly like ``tests/integration``).

Flow, in the order a deployment runs it:

1. discovery over an explicit candidate CIK -> issuer, SIC observation and eligibility decision;
2. availability evaluation -> 365-date window, counts, download tests, Company Facts coverage and
   tier; the Company Facts snapshot is loaded into ``financial_fact`` by that evaluation;
3. ingestion of the 10-K -> fetch, normalize, sectionize, chunk, validate;
4. index create -> enqueue -> build -> verify -> activate on the fake Qdrant;
5. HTTP API: visitor session, selection, a research question answered with a citation built from
   registry data, and deterministic financial analysis with traces from the loaded facts.

Every identity, number and sentence is synthetic (see ``tests/fixtures/sec/README.md``).
"""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from cii.api.app import SESSION_HEADER, create_app
from cii.app_services.composition import (
    Application,
    ObjectStoreBinding,
    Overrides,
    build_application,
    build_container,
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
from tests.integration import pg

CIK = "0009990001"
ISSUER_ID = issuer_id_for(CIK)
TENK = "0009990001-26-000010"
TENQ = "0009990001-26-000030"
ARCHIVE_DIR = "https://www.sec.gov/Archives/edgar/data/9990001/000999000126000010/"
INDEX_ID = "c2_v1_e1"
CHUNKER_ID = "c2_section_recursive_v1"
HMAC_KEY = "e2e-offline-session-hmac-DO-NOT-LEAK-5d1e"
# 2026-06-15 12:00 in New York: the FY2025 10-K and the Q1 10-Q are filed, Q2 is not yet due.
NOW = datetime(2026, 6, 15, 16, 0, tzinfo=UTC)
INGESTION_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "ingestion"
API = "/api/v1"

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


def settings(work: Path) -> Settings:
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
    return Settings.from_env(env)


@dataclass
class Providers:
    """The fake providers shared by every application of one scenario."""

    sec: FakeSecServer
    qdrant: FakeQdrantServer
    chat: FakeChatModel
    overrides: Callable[[TransactionalDatabase | None], Overrides]


def providers(tmp_path: Path) -> Providers:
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
            candidate_ciks=(CIK,),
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


# --- step 5: the HTTP API ---------------------------------------------------------------------


def open_session(client: TestClient) -> dict[str, str]:
    advisory = client.get(f"{API}/advisory").json()
    opened = client.post(
        f"{API}/sessions",
        json={"advisory_version": advisory["version"], "accept_data_handling": True},
    )
    assert opened.status_code == 201, opened.text
    return {SESSION_HEADER: opened.json()["session_token"]}


def wait_for_answer(client: TestClient, run_id: str, headers: dict[str, str]) -> dict[str, Any]:
    """Block on the event stream (the runner's ``wait``), then read the finished run."""
    with client.stream("GET", f"{API}/research/{run_id}/events", headers=headers) as stream:
        assert stream.status_code == 200
        events = [line for line in stream.iter_lines() if line.startswith("event:")]
    assert events and events[-1] == "event: answer", events
    body: dict[str, Any] = {}
    for _ in range(50):  # bounded: the stream above ended with the answer
        body = client.get(f"{API}/research/{run_id}", headers=headers).json()
        if body["state"] == "finished":
            return body
        time.sleep(0.1)
    raise AssertionError(f"the research run did not finish: {json.dumps(body)[:500]}")


def exercise_api(app: Application, chat: FakeChatModel) -> None:
    tenk = app.filings.get_filing(TENK)
    with TestClient(create_app(build_container(app))) as client:
        status = client.get(f"{API}/status").json()
        assert status["chat_available"] is True
        # The PostgreSQL harness connects without TLS, so its health check reports the database
        # as degraded and the status page lists calculations as unavailable (tests/integration/
        # pg.py); the calculation endpoints below are exercised in both variants all the same.
        assert status["calculations_available"] is (app.database is None)

        # The in-memory catalogue has no EDGAR location codes (PostgreSQL seeds the US ones in
        # migration 0016), so there the issuer's domicile is unknown and the default list, which
        # shows US-domiciled issuers only, would hide it.
        listed = client.get(f"{API}/issuers", params={"include_foreign_domiciled": "true"}).json()
        assert [item["issuer"]["cik"] for item in listed["items"]] == [CIK]
        entry = client.get(f"{API}/issuers/{CIK}").json()["entry"]
        assert (entry["published_tier"], entry["research_readiness"]) == ("A", "indexed")
        assert entry["selectable"] and entry["chat_enabled"] and entry["calc_enabled"]
        availability = client.get(f"{API}/issuers/{CIK}/availability").json()
        assert availability["window_end_date"] == "2026-06-15"
        assert availability["published_tier"] == "A"
        filings = client.get(f"{API}/issuers/{CIK}/filings", params={"form_family": "10-K"})
        lineage = {item["filing"]["accession_number"]: item for item in filings.json()["items"]}
        assert lineage[TENK]["in_serving_index"] is True
        assert lineage[TENK]["index_status"] == "succeeded"

        headers = open_session(client)
        selection = client.put(
            f"{API}/sessions/current/selection", json={"issuer_ciks": [CIK]}, headers=headers
        )
        assert selection.status_code == 200, selection.text
        assert selection.json()["selected_issuer_ids"] == [str(ISSUER_ID)]

        # research: start, wait, read the cited answer
        started = client.post(f"{API}/research", json={"question": QUESTION}, headers=headers)
        assert started.status_code == 202, started.text
        run = wait_for_answer(client, started.json()["query_run_id"], headers)
        answer = run["answer"]
        assert answer["status"] == "completed", json.dumps(answer)[:2000]
        assert answer["refusal"] is None and "[1]" in answer["answer_markdown"]
        assert [r.purpose for r in chat.requests] == ["planner", "synthesis"]
        assert answer["citations"], "a completed answer cites at least one source"
        chunk_ids = {
            str(c.chunk_id) for c in app.documents.chunks_for_filing(tenk.filing_id, CHUNKER_ID)
        }
        for citation in answer["citations"]:
            assert citation["validation"]["status"] == "valid", citation["validation"]
            assert citation["kind"] == "chunk" and citation["chunk_id"] in chunk_ids
            assert citation["issuer"]["cik"] == CIK
            # identity and links come from the registry, never from the model
            assert (citation["accession_number"], citation["form"]) == (TENK, "10-K")
            assert citation["filing_date"] == tenk.filing_date.isoformat()
            assert citation["sec_document_url"].startswith(ARCHIVE_DIR + "syn-20251231.htm")
            assert citation["sec_filing_index_url"] == tenk.sec_filing_index_url
        history = client.get(f"{API}/research", headers=headers).json()
        assert [item["status"] for item in history] == ["completed"]

        # deterministic financial analysis from the loaded Company Facts
        analysis = client.post(
            f"{API}/financial-analysis",
            json={
                "cik": CIK,
                "metric_ids": ["gross_margin_fy", "net_profit_margin_fy"],
                "period": {"kind": "latest_fy"},
            },
            headers=headers,
        )
        assert analysis.status_code == 200, analysis.text
        results = {r["metric_id"]: r for r in analysis.json()["results"]}
        expected = {"gross_margin_fy": Decimal("0.25"), "net_profit_margin_fy": Decimal("0.1")}
        for metric_id, value in expected.items():
            result = results[metric_id]
            assert result["status"] == "ok", json.dumps(result)[:2000]
            assert Decimal(result["value"]) == value and result["period_label"] == "FY2025"
            trace = result["trace"]
            assert trace["steps"] and trace["period_end"] == "2025-12-31"
            for item in trace["inputs"]:
                assert item["fact"]["accession_number"] == TENK
                assert item["fact"]["filing_id"] == str(tenk.filing_id)
                assert item["sec_filing_url"] == tenk.sec_filing_index_url
        assert Decimal(
            results["gross_margin_fy"]["trace"]["inputs"][0]["fact"]["value_numeric"]
        ) == (Decimal(4_567_000_000))

        summary = client.get(f"{API}/issuers/{CIK}/financials", params={"period": "latest_fy"})
        assert summary.status_code == 200, summary.text
        metrics = {m["metric_id"]: m for m in summary.json()["metrics"]}
        assert metrics["gross_margin_fy"]["status"] == "ok"
        assert Decimal(metrics["gross_margin_fy"]["value"]) == Decimal("0.25")
        assert metrics["gross_margin_fy"]["trace"]["inputs"][0]["fact"]["accession_number"] == TENK


def assert_offline(sec: FakeSecServer, qdrant: FakeQdrantServer) -> None:
    """Every SEC request was answered by a fixture route; Qdrant saw only the fake's API."""
    hosts = {request.url.host for request in sec.requests}
    assert hosts <= {"www.sec.gov", "data.sec.gov"}
    assert sec.requests and all(
        request.url.path.endswith((".json", ".htm", ".html")) for request in sec.requests
    )
    assert {request.url.host for request in qdrant.requests} == {"qdrant.example.test"}


# --- the scenarios -------------------------------------------------------------------------------


@pytest.fixture
def scenario(tmp_path: Path) -> Iterator[tuple[Application, Providers]]:
    fakes = providers(tmp_path)
    app = build_application(settings(tmp_path / "work"), overrides=fakes.overrides(None))
    try:
        yield app, fakes
    finally:
        app.close()


def test_one_issuer_flows_through_the_composed_application_offline(
    scenario: tuple[Application, Providers],
) -> None:
    app, fakes = scenario
    assert app.database is None and app.unavailable == {}
    run_pipeline(app)
    exercise_api(app, fakes.chat)
    assert_offline(fakes.sec, fakes.qdrant)


# --- PostgreSQL variant (CII_TEST_DATABASE_URL; see tests/integration/pg.py) ----------------------

_PSYCOPG_CONNECT = psycopg.connect
_CONNECTION_CONNECT = psycopg.Connection.__dict__["connect"]


@pytest.fixture
def loopback_libpq(monkeypatch: pytest.MonkeyPatch, _block_network: None) -> None:
    """The ``tests/integration`` guard: sockets stay blocked, libpq may reach the loopback server
    (``pg.configured_url`` refuses any other host before a connection exists)."""
    monkeypatch.setattr(psycopg, "connect", _PSYCOPG_CONNECT)
    monkeypatch.setattr(psycopg.Connection, "connect", _CONNECTION_CONNECT)


@pytest.fixture
def migrated_database(loopback_libpq: None) -> Iterator[pg.PgDatabase]:
    """A disposable database with every migration applied, dropped afterwards."""
    url = pg.configured_url()
    assert url is not None
    name = pg.create_template(url)
    try:
        yield pg.PgDatabase(name=name, superuser_url=url)
    finally:
        pg.drop(url, name)


@pytest.mark.skipif(not os.environ.get(pg.URL_VARIABLE), reason=f"{pg.URL_VARIABLE} is not set")
def test_the_same_flow_on_postgresql_with_the_worker_and_api_roles(
    tmp_path: Path, migrated_database: pg.PgDatabase
) -> None:
    fakes = providers(tmp_path)
    worker_db = migrated_database.database("cii_worker")
    api_db = migrated_database.database("cii_app")
    worker = build_application(settings(tmp_path / "worker"), overrides=fakes.overrides(worker_db))
    api = build_application(settings(tmp_path / "api"), overrides=fakes.overrides(api_db))
    try:
        assert worker.database is worker_db and api.database is api_db
        assert worker.unavailable == {} and api.unavailable == {}
        run_pipeline(worker)  # the worker process, as cii_worker
        exercise_api(api, fakes.chat)  # the API process, as cii_app, over the same database
        assert_offline(fakes.sec, fakes.qdrant)
    finally:
        worker.close()
        api.close()
        worker_db.dispose()
        api_db.dispose()
