"""The HTTP API v1 end to end over fakes of the domain Protocols (no network, no database).

What is proven here: route contract and status codes, the visitor-session gate and advisory
acceptance, the single error envelope, session isolation of research runs and jobs, the research
polling and event-stream flows, request limits, and that no credential or raw token is stored.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from starlette.testclient import TestClient

from cii.api.app import SESSION_HEADER, create_app
from cii.app_services.catalogue import CatalogueAppService, FinanceAppService
from cii.app_services.container import ApiLimits, ServiceContainer
from cii.app_services.research import ResearchAppService, ResearchRunner
from cii.app_services.sessions import InMemorySessionRepository, VisitorSessionService
from cii.app_services.status import ProviderConfiguration, SystemStatusService, VisitorAdvisory
from cii.contracts.app_views import ServiceMode
from cii.contracts.ids import issuer_id_for
from cii.platform.clock import FixedClock
from cii.platform.jobs.queue import InMemoryJobQueue
from tests.fakes.app_services import (
    DOW_CIK,
    LYB_CIK,
    NOW,
    FakeAgent,
    FakeArtifactRegistry,
    FakeAvailability,
    FakeCatalogueQuery,
    FakeEngine,
    FakeFilingRegistry,
    FakeMetrics,
    FakeQueryRunQuery,
    VanishingSessionRepository,
    catalogue_entry,
)

HMAC_KEY = "session-hmac-key-DO-NOT-LEAK-0123456789abcdef"
UNAVAILABLE_CIK = "0000000042"


class Harness:
    def __init__(
        self,
        *,
        agent: FakeAgent | None = None,
        limits: ApiLimits | None = None,
        questions_per_hour: int = 20,
        session_repo: InMemorySessionRepository | None = None,
    ) -> None:
        self.clock = FixedClock(NOW)
        self.session_repo = session_repo or InMemorySessionRepository()
        self.advisory = VisitorAdvisory.load()
        self.sessions = VisitorSessionService(
            self.session_repo,
            hmac_key=HMAC_KEY,
            advisory_version=self.advisory.version,
            ttl=timedelta(hours=1),
            clock=self.clock,
        )
        catalogue = FakeCatalogueQuery(
            [
                catalogue_entry(DOW_CIK, "Dow Inc."),
                catalogue_entry(LYB_CIK, "LyondellBasell Industries N.V."),
                catalogue_entry(UNAVAILABLE_CIK, "Unavailable Chemicals", selectable=False),
            ]
        )
        self.jobs = InMemoryJobQueue(self.clock)
        self.engine = FakeEngine()
        self.agent = agent or FakeAgent()
        self.runs = FakeQueryRunQuery()
        self.runner = ResearchRunner(self.agent, self.runs, questions_per_hour=questions_per_hour)
        self.container = ServiceContainer(
            sessions=self.sessions,
            advisory=self.advisory,
            catalogue=CatalogueAppService(
                catalogue,
                FakeAvailability(),
                FakeFilingRegistry(),
                FakeArtifactRegistry(),
                self.jobs,
                clock=self.clock,
            ),
            finance=FinanceAppService(
                self.engine,
                FakeMetrics(),
                catalogue,
                summary_metric_ids=("gross_margin_fy", "operating_margin_fy"),
            ),
            research=ResearchAppService(self.sessions, catalogue, self.runner),
            status=SystemStatusService(
                ProviderConfiguration(
                    chat_configured=True,
                    embeddings_configured=True,
                    vector_store_configured=True,
                    object_store_configured=False,
                    object_store_writes_authorized=False,
                    sec_egress_authorized=False,
                    serving_index_known=False,
                ),
                mode=ServiceMode.live,
                database=None,
                clock=self.clock,
            ),
            limits=limits or ApiLimits(limiter_secret="limiter-secret-DO-NOT-LEAK-87654321"),
            on_shutdown=(self.runner.shutdown,),
        )
        self.client = TestClient(create_app(self.container))

    def open_session(self) -> dict[str, Any]:
        response = self.client.post(
            "/api/internal/v1/sessions",
            json={"advisory_version": self.advisory.version, "accept_data_handling": True},
        )
        assert response.status_code == 201, response.text
        return response.json()

    def headers(self, token: str) -> dict[str, str]:
        return {SESSION_HEADER: token}


@pytest.fixture
def harness() -> Iterator[Harness]:
    h = Harness()
    yield h
    h.runner.shutdown()


def _wait_finished(h: Harness, token: str, run_id: str) -> dict[str, Any]:
    for _ in range(200):
        body = h.client.get(f"/api/internal/v1/research/{run_id}", headers=h.headers(token)).json()
        if body["state"] == "finished":
            return body
        time.sleep(0.01)
    raise AssertionError("the research run did not finish")


def test_health_probes(harness: Harness) -> None:
    assert harness.client.get("/health/live").json() == {"status": "ok"}
    ready = harness.client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["ready"] is True


def test_the_advisory_is_public_and_marks_unverified_facts(harness: Harness) -> None:
    body = harness.client.get("/api/internal/v1/advisory").json()
    assert body["version"] == harness.advisory.version
    assert body["status"] == "draft"
    assert body["verification"]["infrastructure_logging_verified"] is False
    ids = {statement["id"] for statement in body["statements"]}
    assert {"what_is_sent_to_models", "network_metadata", "do_not_submit"} <= ids
    assert "relies_on" not in json.dumps(body)


@pytest.mark.parametrize(
    "payload",
    [
        {"advisory_version": "advisory.v1", "accept_data_handling": False},
        {"advisory_version": "advisory.v0", "accept_data_handling": True},
    ],
)
def test_a_session_needs_explicit_acceptance_of_the_current_advisory(
    harness: Harness, payload: dict[str, Any]
) -> None:
    response = harness.client.post("/api/internal/v1/sessions", json=payload)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ADVISORY_NOT_ACCEPTED"


def test_opening_a_session_stores_only_a_keyed_hash_of_the_token(harness: Harness) -> None:
    opened = harness.open_session()
    token = opened["session_token"]
    stored = harness.session_repo.by_id(  # type: ignore[arg-type]
        __import__("uuid").UUID(opened["session"]["session_id"])
    )
    assert stored is not None
    assert token not in stored.user_ref and stored.user_ref.startswith("anon:")
    assert stored.advisory_version == harness.advisory.version
    assert stored.advisory_accepted_at == NOW
    assert HMAC_KEY not in repr(harness.sessions)
    current = harness.client.get("/api/internal/v1/sessions/current", headers=harness.headers(token))
    assert current.status_code == 200
    assert current.json()["session_id"] == opened["session"]["session_id"]


@pytest.mark.parametrize("token", [None, "short", "x" * 50, "!" * 43])
def test_session_protected_routes_refuse_missing_or_unknown_tokens(
    harness: Harness, token: str | None
) -> None:
    headers = {} if token is None else harness.headers(token)
    for method, path, body in (
        ("get", "/api/internal/v1/sessions/current", None),
        ("post", "/api/internal/v1/research", {"question": "What are Dow's risk factors?"}),
        (
            "post",
            "/api/internal/v1/financial-analysis",
            {"cik": DOW_CIK, "metric_ids": ["gross_margin_fy"], "period": {"kind": "latest_fy"}},
        ),
        ("get", "/api/internal/v1/jobs", None),
    ):
        response = (
            getattr(harness.client, method)(path, headers=headers, json=body)
            if body
            else getattr(harness.client, method)(path, headers=headers)
        )
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "SESSION_INVALID"


def test_an_expired_or_closed_session_is_refused(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    harness.clock.advance(timedelta(hours=2))
    assert (
        harness.client.get("/api/internal/v1/sessions/current", headers=harness.headers(token)).status_code
        == 401
    )
    token = harness.open_session()["session_token"]
    assert (
        harness.client.delete(
            "/api/internal/v1/sessions/current", headers=harness.headers(token)
        ).status_code
        == 204
    )
    assert (
        harness.client.get("/api/internal/v1/sessions/current", headers=harness.headers(token)).status_code
        == 401
    )


def test_a_session_deleted_while_a_request_waits_for_it_is_refused_and_starts_no_research() -> None:
    """Visitor-history retention (ADR-0020) deletes a session between a request's lookup and its
    activity update. The request is refused like any invalid session; no research run starts."""
    repository = VanishingSessionRepository()
    h = Harness(session_repo=repository)
    try:
        token = h.open_session()["session_token"]
        repository.delete_after = "read"
        refused = h.client.post(
            "/api/internal/v1/research",
            json={"question": "What are Dow's risk factors?"},
            headers=h.headers(token),
        )
        assert refused.status_code == 401, refused.text
        assert refused.json()["error"]["code"] == "SESSION_INVALID"
        assert h.agent.requests == []  # the agent was never asked
        assert repository.count() == 0  # and the session was not brought back
        again = h.client.get("/api/internal/v1/sessions/current", headers=h.headers(token))
        assert again.status_code == 401

        # Deleted after the activity update: the request's own later write is refused as well.
        token = h.open_session()["session_token"]
        repository.delete_after = "write"
        selection = h.client.put(
            "/api/internal/v1/sessions/current/selection",
            json={"issuer_ciks": [DOW_CIK], "filters": {}},
            headers=h.headers(token),
        )
        assert selection.status_code == 401, selection.text
        assert selection.json()["error"]["code"] == "SESSION_INVALID"
        assert repository.count() == 0
    finally:
        h.runner.shutdown()


def test_catalogue_reads_are_public_and_paginated(harness: Harness) -> None:
    page = harness.client.get("/api/internal/v1/issuers", params={"page_size": 2}).json()
    assert page["total"] == 3 and page["page"] == 1 and len(page["items"]) == 2
    profile = harness.client.get(f"/api/internal/v1/issuers/{int(DOW_CIK)}")
    assert profile.status_code == 200
    assert profile.json()["entry"]["issuer"]["cik"] == DOW_CIK


def test_an_unknown_issuer_and_an_invalid_cik_are_reported_in_the_envelope(
    harness: Harness,
) -> None:
    unknown = harness.client.get("/api/internal/v1/issuers/1234567")
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "INPUT_INVALID_ISSUER"
    invalid = harness.client.get("/api/internal/v1/issuers/not-a-cik")
    assert invalid.status_code == 422
    assert invalid.json()["error"] == {
        "code": "REQUEST_INVALID",
        "message": "The request is not valid.",
        "retryable": False,
        "retry_after_seconds": None,
        "details": {"field": "path.cik"},
        "request_id": invalid.headers["x-request-id"],
    }


def test_availability_that_was_never_evaluated_is_not_found(harness: Harness) -> None:
    response = harness.client.get(f"/api/internal/v1/issuers/{DOW_CIK}/availability")
    assert response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND"


def test_financials_and_analysis_return_deterministic_results(harness: Harness) -> None:
    summary = harness.client.get(
        f"/api/internal/v1/issuers/{DOW_CIK}/financials",
        params={"period": "fiscal_year", "fiscal_year": 2025},
    ).json()
    assert [m["metric_id"] for m in summary["metrics"]] == [
        "gross_margin_fy",
        "operating_margin_fy",
    ]
    assert summary["metrics"][0]["value"] == "0.25"  # Decimal as a string, never a float
    assert summary["period"]["fiscal_year"] == 2025
    token = harness.open_session()["session_token"]
    analysis = harness.client.post(
        "/api/internal/v1/financial-analysis",
        headers=harness.headers(token),
        json={
            "cik": DOW_CIK,
            "metric_ids": ["gross_margin_fy"],
            "period": {"kind": "latest_fy"},
            "selection_policy": "latest_filed",
        },
    )
    assert analysis.status_code == 200
    assert harness.engine.requests[-1].selection_policy.value == "latest_filed"
    unknown = harness.client.post(
        "/api/internal/v1/financial-analysis",
        headers=harness.headers(token),
        json={"cik": DOW_CIK, "metric_ids": ["ebit_magic"], "period": {"kind": "latest_fy"}},
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "CALC_UNKNOWN_METRIC"
    assert unknown.json()["error"]["details"] == {"metric_id": "ebit_magic"}


def test_compare_validates_issuer_count_and_duplicates(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    ok = harness.client.post(
        "/api/internal/v1/compare",
        headers=harness.headers(token),
        json={
            "issuer_ciks": [DOW_CIK, LYB_CIK],
            "metric_ids": ["gross_margin_fy"],
            "period": {"kind": "latest_fy"},
        },
    )
    assert ok.status_code == 200 and len(ok.json()["cells"]) == 2
    for ciks in ([DOW_CIK], [DOW_CIK, DOW_CIK]):
        response = harness.client.post(
            "/api/internal/v1/compare",
            headers=harness.headers(token),
            json={
                "issuer_ciks": ciks,
                "metric_ids": ["gross_margin_fy"],
                "period": {"kind": "latest_fy"},
            },
        )
        assert response.status_code == 422


def test_unknown_request_fields_are_rejected(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    response = harness.client.post(
        "/api/internal/v1/research",
        headers=harness.headers(token),
        json={"question": "Risks?", "model": "gpt-other"},
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "REQUEST_INVALID"


def test_selection_is_limited_and_validated(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    ok = harness.client.put(
        "/api/internal/v1/sessions/current/selection",
        headers=harness.headers(token),
        json={"issuer_ciks": [LYB_CIK, DOW_CIK]},
    )
    assert ok.status_code == 200
    assert ok.json()["selected_issuer_ids"] == [
        str(issuer_id_for(LYB_CIK)),
        str(issuer_id_for(DOW_CIK)),
    ]
    too_many = harness.client.put(
        "/api/internal/v1/sessions/current/selection",
        headers=harness.headers(token),
        json={"issuer_ciks": [f"{n:010d}" for n in range(1, 7)]},
    )
    assert too_many.status_code == 422
    not_ready = harness.client.put(
        "/api/internal/v1/sessions/current/selection",
        headers=harness.headers(token),
        json={"issuer_ciks": [UNAVAILABLE_CIK]},
    )
    assert not_ready.status_code == 422
    assert not_ready.json()["error"]["code"] == "INPUT_INVALID_ISSUER"


def test_a_research_run_is_started_polled_and_answered(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    harness.client.put(
        "/api/internal/v1/sessions/current/selection",
        headers=harness.headers(token),
        json={"issuer_ciks": [DOW_CIK]},
    )
    started = harness.client.post(
        "/api/internal/v1/research",
        headers=harness.headers(token),
        json={"question": "  What   are Dow's\u0007 risk factors? "},
    )
    assert started.status_code == 202
    accepted = started.json()
    body = _wait_finished(harness, token, accepted["query_run_id"])
    assert body["answer"]["status"] == "completed"
    assert body["answer"]["disclaimer"] == "Factual analysis of SEC filings. Not investment advice."
    assert [event["stage"] for event in body["progress"]] == ["checking_scope", "writing"]
    request = harness.agent.requests[0]
    assert request.text == "What are Dow's risk factors?"
    assert request.issuer_ids == [issuer_id_for(DOW_CIK)]
    assert str(request.query_run_id) == accepted["query_run_id"]
    assert accepted["events_url"].endswith(f"{accepted['query_run_id']}/events")


def test_research_runs_and_jobs_are_isolated_between_sessions(harness: Harness) -> None:
    owner = harness.open_session()["session_token"]
    other = harness.open_session()["session_token"]
    run_id = harness.client.post(
        "/api/internal/v1/research", headers=harness.headers(owner), json={"question": "Industry trends?"}
    ).json()["query_run_id"]
    _wait_finished(harness, owner, run_id)
    stolen = harness.client.get(f"/api/internal/v1/research/{run_id}", headers=harness.headers(other))
    assert stolen.status_code == 404
    job = harness.client.post(
        f"/api/internal/v1/issuers/{DOW_CIK}/refresh", headers=harness.headers(owner)
    ).json()
    assert (
        harness.client.get(
            f"/api/internal/v1/jobs/{job['job_id']}", headers=harness.headers(other)
        ).status_code
        == 404
    )
    assert harness.client.get("/api/internal/v1/jobs", headers=harness.headers(other)).json() == []
    mine = harness.client.get("/api/internal/v1/jobs", headers=harness.headers(owner)).json()
    assert [view["job_id"] for view in mine] == [job["job_id"]]


def test_a_refresh_is_queued_for_the_worker_and_deduplicated(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    first = harness.client.post(
        f"/api/internal/v1/issuers/{DOW_CIK}/refresh", headers=harness.headers(token)
    )
    again = harness.client.post(
        f"/api/internal/v1/issuers/{DOW_CIK}/refresh", headers=harness.headers(token)
    )
    assert first.status_code == 202 and first.json()["deduplicated"] is False
    assert again.json()["deduplicated"] is True and again.json()["job_id"] == first.json()["job_id"]
    view = harness.jobs.get(__import__("uuid").UUID(first.json()["job_id"]))
    assert view is not None and view.job_type.value == "availability_refresh"
    assert view.priority == 10 and view.requested_by.startswith("ui:")
    harness.clock.advance(timedelta(minutes=15))
    later = harness.client.post(
        f"/api/internal/v1/issuers/{DOW_CIK}/refresh", headers=harness.headers(token)
    )
    assert later.json()["deduplicated"] is False


def test_one_active_question_per_session(harness: Harness) -> None:
    gate = threading.Event()
    h = Harness(agent=FakeAgent(gate=gate))
    try:
        token = h.open_session()["session_token"]
        first = h.client.post(
            "/api/internal/v1/research", headers=h.headers(token), json={"question": "First question?"}
        )
        assert first.status_code == 202
        second = h.client.post(
            "/api/internal/v1/research", headers=h.headers(token), json={"question": "Second question?"}
        )
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "SESSION_RATE_LIMITED"
        assert second.json()["error"]["retryable"] is True
        running = h.client.get(first.json()["status_url"], headers=h.headers(token)).json()
        assert running["state"] == "running" and running["answer"] is None
        gate.set()
        _wait_finished(h, token, first.json()["query_run_id"])
    finally:
        gate.set()
        h.runner.shutdown()


def test_the_per_session_question_limit_returns_retry_after() -> None:
    h = Harness(questions_per_hour=1)
    try:
        token = h.open_session()["session_token"]
        run = h.client.post("/api/internal/v1/research", headers=h.headers(token), json={"question": "Q1?"})
        _wait_finished(h, token, run.json()["query_run_id"])
        limited = h.client.post(
            "/api/internal/v1/research", headers=h.headers(token), json={"question": "Q2?"}
        )
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) > 0
        assert limited.json()["error"]["details"]["retry_after_s"] > 0
    finally:
        h.runner.shutdown()


def test_an_agent_crash_becomes_a_failed_answer_not_a_500() -> None:
    h = Harness(agent=FakeAgent(fail=RuntimeError("boom DO-NOT-LEAK")))
    try:
        token = h.open_session()["session_token"]
        run = h.client.post("/api/internal/v1/research", headers=h.headers(token), json={"question": "Q?"})
        body = _wait_finished(h, token, run.json()["query_run_id"])
        assert body["answer"]["status"] == "failed"
        assert "DO-NOT-LEAK" not in json.dumps(body)
    finally:
        h.runner.shutdown()


def test_the_event_stream_delivers_progress_then_the_answer(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    run = harness.client.post(
        "/api/internal/v1/research", headers=harness.headers(token), json={"question": "Risks?"}
    ).json()
    with harness.client.stream("GET", run["events_url"], headers=harness.headers(token)) as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        text = "".join(stream.iter_text())
    events = [
        line.removeprefix("event: ") for line in text.splitlines() if line.startswith("event:")
    ]
    assert events[-1] == "answer"
    assert events.count("progress") == 2
    missing = harness.client.get(
        "/api/internal/v1/research/00000000-0000-4000-8000-000000000000/events",
        headers=harness.headers(token),
    )
    assert missing.status_code == 404


def test_history_lists_only_the_sessions_persisted_runs(harness: Harness) -> None:
    import uuid

    token = harness.open_session()["session_token"]
    session_id = uuid.UUID(
        harness.client.get("/api/internal/v1/sessions/current", headers=harness.headers(token)).json()[
            "session_id"
        ]
    )
    from tests.fakes.app_services import envelope

    run_id = uuid.uuid4()
    harness.runs.stored[(session_id, run_id)] = envelope(run_id)
    harness.runs.stored[(uuid.uuid4(), uuid.uuid4())] = envelope(uuid.uuid4())
    history = harness.client.get("/api/internal/v1/research", headers=harness.headers(token)).json()
    assert [item["query_run_id"] for item in history] == [str(run_id)]
    restored = harness.client.get(f"/api/internal/v1/research/{run_id}", headers=harness.headers(token))
    assert restored.json()["state"] == "finished"


def test_status_reports_configuration_without_contacting_providers(harness: Harness) -> None:
    body = harness.client.get("/api/internal/v1/status").json()
    components = {item["component"]: item["state"] for item in body["components"]}
    assert components == {
        "database": "not_configured",
        "model_endpoint": "available",
        "vector_store": "available",
        "object_store": "not_configured",
        "sec_worker": "not_configured",
    }
    assert body["chat_available"] is False
    assert "no retrieval index is serving yet" in body["chat_unavailable_reason"]


def test_metrics_catalogue_is_listed(harness: Harness) -> None:
    assert harness.client.get("/api/internal/v1/metrics").json()[0]["metric_id"] == "gross_margin_fy"


def test_unknown_routes_and_methods_use_the_envelope(harness: Harness) -> None:
    missing = harness.client.get("/api/internal/v1/nothing-here")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"
    wrong = harness.client.delete("/api/internal/v1/issuers")
    assert wrong.status_code == 405 and wrong.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_oversized_bodies_are_refused(harness: Harness) -> None:
    token = harness.open_session()["session_token"]
    response = harness.client.post(
        "/api/internal/v1/research", headers=harness.headers(token), json={"question": "x" * 40000}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_rate_limit_applies_to_api_routes_but_not_health_probes() -> None:
    h = Harness(
        limits=ApiLimits(
            requests_per_minute=2, limiter_secret="limiter-secret-DO-NOT-LEAK-87654321"
        )
    )
    try:
        assert h.client.get("/api/internal/v1/status").status_code == 200
        assert h.client.get("/api/internal/v1/status").status_code == 200
        assert h.client.get("/api/internal/v1/status").status_code == 429
        assert h.client.get("/health/live").status_code == 200
    finally:
        h.runner.shutdown()


def test_cors_allows_only_configured_origins() -> None:
    h = Harness(
        limits=ApiLimits(
            cors_origins=("https://app.example.com",),
            limiter_secret="limiter-secret-DO-NOT-LEAK-87654321",
        )
    )
    try:
        allowed = h.client.options(
            "/api/internal/v1/status",
            headers={"Origin": "https://app.example.com", "Access-Control-Request-Method": "GET"},
        )
        assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
        refused = h.client.get("/api/internal/v1/status", headers={"Origin": "https://evil.example.net"})
        assert "access-control-allow-origin" not in refused.headers
    finally:
        h.runner.shutdown()


def test_security_headers_and_request_ids_on_every_response(harness: Harness) -> None:
    for response in (harness.client.get("/api/internal/v1/status"), harness.client.get("/missing")):
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-security-policy"].startswith("default-src 'none'")
        assert len(response.headers["x-request-id"]) == 32
