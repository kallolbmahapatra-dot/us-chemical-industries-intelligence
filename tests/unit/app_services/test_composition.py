"""The composition root wires every module, honours the live-operation gates and reports gaps."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cii.api.app import SESSION_HEADER, create_app
from cii.app_services.composition import (
    Application,
    ObjectStoreBinding,
    Overrides,
    UnconfiguredObjectStore,
    build_application,
    build_container,
    secret_values,
)
from cii.app_services.jobs import job_handlers
from cii.app_services.providers import StorageTarget
from cii.config import ConfigurationError, Settings
from cii.contracts.app_views import ServiceMode
from cii.contracts.enums import ErrorCode, JobType
from cii.contracts.errors import CIIError, StorageError
from cii.platform.models.embedding_batch import BatchingEmbedder
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.embeddings import FakeEmbeddingModel
from tests.fakes.qdrant_search import FakeQdrantServer
from tests.helpers import BASE_ENV

HMAC_KEY = "composition-test-hmac-key-0123456789abcdef"


def settings(**extra: str) -> Settings:
    env = {**BASE_ENV, "CII_SESSION_HMAC_KEY": HMAC_KEY, **extra}
    env.pop("CII_DATABASE_URL", None)
    return Settings.from_env(env)


@pytest.fixture
def app(tmp_path: Path) -> Iterator[Application]:
    application = build_application(
        settings(CII_WORK_DIR=str(tmp_path / "work")), overrides=Overrides(use_database=False)
    )
    yield application
    application.close()


def test_default_configuration_builds_with_every_gate_closed(app: Application) -> None:
    assert app.database is None
    assert app.settings.sec_egress_authorized is False
    assert isinstance(app.object_store.store, UnconfiguredObjectStore)
    assert app.object_store.writes_authorized is False
    assert app.index_service is None and app.retriever is None and app.agent is None
    assert set(app.unavailable) >= {"sec", "object_store", "retrieval", "research", "dense_units"}
    assert "CII_DENSE_LAYOUT" in app.unavailable["retrieval"]


def test_sec_requests_are_refused_without_authorization(app: Application) -> None:
    with pytest.raises(CIIError) as caught:
        app.sec.get_submissions("0000000001")
    assert caught.value.retryable is False


def test_unconfigured_object_store_refuses_bytes() -> None:
    store = UnconfiguredObjectStore()
    with pytest.raises(StorageError) as caught:
        store.head("blobs/sha256/aa/" + "a" * 64)
    assert caught.value.code is ErrorCode.STORE_READ_FAILED


def test_worker_handles_only_runnable_job_types(app: Application) -> None:
    handled = set(job_handlers(app))
    assert JobType.availability_refresh in handled and JobType.filing_ingest in handled
    assert JobType.index_build not in handled  # no indexing service without its gates


def test_retrieval_needs_the_approved_layout(tmp_path: Path) -> None:
    qdrant = FakeQdrantServer()
    embedder = BatchingEmbedder(FakeEmbeddingModel(), dimension=384, request_timeout_s=5.0)
    without = build_application(
        settings(),
        overrides=Overrides(use_database=False, vector_store=qdrant.store(), embedder=embedder),
    )
    assert without.retriever is None
    with_layout = build_application(
        settings(CII_DENSE_LAYOUT="single_vector"),
        overrides=Overrides(use_database=False, vector_store=qdrant.store(), embedder=embedder),
    )
    assert with_layout.retriever is not None and with_layout.index_service is not None
    assert JobType.index_build in job_handlers(with_layout)
    # chat is still missing, so research stays unavailable and says why
    assert with_layout.agent is None
    assert "chat service" in with_layout.unavailable["research"]
    assert qdrant.requests == []  # building contacts no provider


def test_object_store_binding_override(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "objects")
    application = build_application(
        settings(),
        overrides=Overrides(
            use_database=False,
            object_store=ObjectStoreBinding(
                store=store, target=StorageTarget("local", "cii-artifacts"), writes_authorized=True
            ),
        ),
    )
    assert "object_store" not in application.unavailable


def test_the_api_refuses_to_start_without_a_session_key() -> None:
    env = {**BASE_ENV}
    env.pop("CII_DATABASE_URL", None)
    application = build_application(Settings.from_env(env), overrides=Overrides(use_database=False))
    with pytest.raises(ConfigurationError):
        build_container(application)


def test_secret_values_lists_configured_secrets_only() -> None:
    values = secret_values(settings())
    assert HMAC_KEY in values
    assert all(values)


@pytest.fixture
def client(app: Application) -> Iterator[TestClient]:
    with TestClient(create_app(build_container(app))) as test_client:
        yield test_client


def _session(client: TestClient) -> dict[str, str]:
    advisory = client.get("/api/internal/v1/advisory").json()
    opened = client.post(
        "/api/internal/v1/sessions",
        json={"advisory_version": advisory["version"], "accept_data_handling": True},
    )
    assert opened.status_code == 201
    return {SESSION_HEADER: opened.json()["session_token"]}


def test_the_composed_api_serves_status_and_an_empty_catalogue(client: TestClient) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    status = client.get("/api/internal/v1/status").json()
    assert status["mode"] == "live"
    assert status["chat_available"] is False
    assert "not configured" in status["chat_unavailable_reason"]
    page = client.get("/api/internal/v1/issuers").json()
    assert page["items"] == [] and page["total"] == 0
    metrics: list[dict[str, Any]] = client.get("/api/internal/v1/metrics").json()
    assert {"gross_margin_fy", "revenue_fy"} <= {m["metric_id"] for m in metrics}


def test_research_is_refused_up_front_when_chat_is_unavailable(client: TestClient) -> None:
    headers = _session(client)
    response = client.post(
        "/api/internal/v1/research", json={"question": "What drove margins?"}, headers=headers
    )
    assert response.status_code == 503
    body = response.json()["error"]
    assert body["code"] == "SERVICE_UNAVAILABLE"
    assert "CII_" not in body["message"]  # configuration names stay on the status page


def test_unknown_issuer_is_a_404_style_input_error(client: TestClient) -> None:
    response = client.get("/api/internal/v1/issuers/0000000001")
    assert response.status_code in (404, 422)
    assert response.json()["error"]["code"] == "INPUT_INVALID_ISSUER"


def test_public_responses_say_live_for_a_live_container(client: TestClient) -> None:
    meta = client.get("/api/v1/health").json()["meta"]
    assert meta["provenance"] == "live" and meta.get("notice") is None


def test_a_demo_container_labels_every_public_response_demo_fixture(app: Application) -> None:
    """Synthetic providers (tools/dev_synthetic_backend.py) must never be labelled live."""
    with TestClient(create_app(build_container(app, mode=ServiceMode.demo))) as demo:
        for path in ("/api/v1/health", "/api/v1/capabilities", "/api/v1/system/status"):
            meta = demo.get(path).json()["meta"]
            assert meta["provenance"] == "demo_fixture", path
            assert "not SEC filings" in meta["notice"], path
        assert demo.get("/api/v1/capabilities").json()["data"]["service_mode"] == "demo_fixture"


def test_maintenance_handlers_need_their_stores(app: Application, tmp_path: Path) -> None:
    handled = set(job_handlers(app))
    # retention runs over PostgreSQL only; integrity needs a configured object store
    assert JobType.retention_gc not in handled and JobType.integrity_check not in handled
    with_store = build_application(
        settings(),
        overrides=Overrides(
            use_database=False,
            object_store=ObjectStoreBinding(
                store=LocalObjectStore(tmp_path / "objects"),
                target=StorageTarget(provider="local", bucket="cii-artifacts"),
                writes_authorized=False,
            ),
        ),
    )
    try:
        assert JobType.integrity_check in set(job_handlers(with_store))
    finally:
        with_store.close()


def test_the_sec_worker_is_verified_from_its_database_heartbeat() -> None:
    from datetime import UTC, datetime, timedelta

    from cii.app_services.status import ProviderConfiguration, SystemStatusService
    from cii.platform.clock import FixedClock

    now = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    beats: list[datetime | None] = [None]

    def status(egress: bool) -> SystemStatusService:
        providers = ProviderConfiguration(
            chat_configured=False, embeddings_configured=False, vector_store_configured=False,
            object_store_configured=False, object_store_writes_authorized=False,
            sec_egress_authorized=egress, serving_index_known=False,
        )
        return SystemStatusService(
            providers, mode=ServiceMode.live, database=None, clock=FixedClock(now),
            cache_s=0.0, worker_beat=lambda: beats[0],
        )

    def worker(service: SystemStatusService):  # type: ignore[no-untyped-def]
        return next(c for c in service.system_status().components if c.component == "sec_worker")

    assert worker(status(egress=False)).state == "not_configured"
    never = worker(status(egress=True))
    assert never.state == "unavailable" and never.checked_at == now
    beats[0] = now - timedelta(seconds=30)
    alive = worker(status(egress=True))
    assert alive.state == "available" and alive.checked_at == now
    beats[0] = now - timedelta(minutes=10)
    assert worker(status(egress=True)).state == "unavailable"
