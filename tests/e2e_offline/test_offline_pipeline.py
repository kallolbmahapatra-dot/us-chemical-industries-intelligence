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

import json
import os
import time
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from cii.api.app import SESSION_HEADER, create_app
from cii.app_services.composition import Application, build_application, build_container
from cii.contracts.calc import CalculationRequest
from cii.contracts.facts import PeriodSpec
from tests.e2e_offline.scenario import (
    ARCHIVE_DIR,
    CHUNKER_ID,
    CIK,
    ISSUER_ID,
    QUESTION,
    TENK,
    Providers,
    providers,
    run_pipeline,
    settings,
)
from tests.fakes.chat import FakeChatModel
from tests.fakes.qdrant_search import FakeQdrantServer
from tests.fakes.sec import FakeSecServer
from tests.integration import pg

API = "/api/internal/v1"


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
    assert_lin02(app)
    exercise_api(app, fakes.chat)
    assert_offline(fakes.sec, fakes.qdrant)


# --- LIN-02: calculations replay from stored facts and the stored snapshot ----------------------


def assert_lin02(app: Application) -> None:
    """N §4 LIN-02 through the composed stores: re-run each calculation from its stored fact IDs
    (identical value and ``calc_key``) and find every input fact in the stored Company Facts
    snapshot artifact (SHA-256 verified on read)."""
    for metric_id in ("gross_margin_fy", "net_profit_margin_fy", "operating_cash_flow_margin_fy"):
        result = app.engine.calculate(
            CalculationRequest(
                metric_id=metric_id, issuer_id=ISSUER_ID, period=PeriodSpec(kind="latest_fy")
            )
        )
        assert result.status.value in ("ok", "ok_with_warnings"), (metric_id, result.reasons)
        lineage = app.lineage.verify(result)
        assert lineage.passed, (metric_id, lineage.failures())
        assert any(check.name.startswith("snapshot:") for check in lineage.checks)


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
        assert_lin02(worker)  # LIN-02 against PostgreSQL rows and the stored snapshot
        exercise_api(api, fakes.chat)  # the API process, as cii_app, over the same database
        assert_offline(fakes.sec, fakes.qdrant)
    finally:
        worker.close()
        api.close()
        worker_db.dispose()
        api_db.dispose()
