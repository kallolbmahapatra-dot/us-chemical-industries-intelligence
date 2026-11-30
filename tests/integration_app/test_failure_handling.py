"""Workflow 7: failures reach the UI as useful, safe messages — never stack traces or secrets.

The IIT cases run the *real* chat adapter (``IITChatModel``, official OpenAI SDK over hardened
httpx) behind the real single-request queue (``QueuedChatModel``, bounded 2/4/8 s backoff with the
sleep recorded instead of slept) over an ``httpx.MockTransport``. Everything else is the composed
application of ``tests/integration_app/harness.py`` driven through the UI's ``CiiApiClient``.

For every failure the test asserts what the visitor sees (a terminal state or a typed ``ApiError``
with a safe message) and that no key, upstream body, provider detail or traceback leaves the API.
"""

from __future__ import annotations

import dataclasses
import ssl
import threading
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from api_contract.models import (
    FilingFilters,
    IssuerFilters,
    ResearchFilters,
    ResearchRequest,
    SeriesRequest,
)
from app.api.client import VisitorSession
from app.api.errors import (
    ApiDeadlineError,
    ApiError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiServerError,
)
from cii.app_services.jobs import job_handlers
from cii.app_services.research import ResearchAppService, ResearchRunner
from cii.contracts.agent import DISCLAIMER, AnswerEnvelope
from cii.contracts.enums import ErrorCode, JobStatus, RunStatus
from cii.contracts.errors import CIIError
from cii.platform.jobs.worker import Worker
from cii.platform.models.iit_chat import IITChatModel
from cii.platform.models.queue import QueuedChatModel, QueuePolicy
from tests.e2e_offline.scenario import CIK, QUESTION, TENK, Providers, companyfacts
from tests.fakes.sec import ok_json, raises, timeout_error
from tests.helpers import IIT_TEST_KEY, iit_config
from tests.integration_app.harness import FullStack, full_stack

UPSTREAM_DETAIL = "upstream-detail-must-not-leak"
FORBIDDEN = (IIT_TEST_KEY, UPSTREAM_DETAIL, "Traceback", "synthetic upstream detail", "qdrant.example.test")


def _accepted(stack: FullStack) -> VisitorSession:
    visitor = VisitorSession()
    stack.client.accept_advisory(visitor, stack.client.get_advisory().data.version)
    return visitor


def _assert_nothing_leaked(stack: FullStack) -> None:
    text = b"".join(r.content for r in stack.transport.responses).decode("utf-8")
    for forbidden in FORBIDDEN:
        assert forbidden not in text, forbidden


# --- IIT 401 / 429 / 503 / certificate failure ----------------------------------------------------


def _with_real_iit_chat(handler: Callable[[httpx.Request], httpx.Response], sleeps: list[float], calls: list[httpx.Request]) -> Callable[[Providers], None]:
    def recording(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    def configure(fakes: Providers) -> None:
        model = QueuedChatModel(
            IITChatModel(iit_config(), transport=httpx.MockTransport(recording)),
            identity=f"phase3-test-{id(calls)}",
            policy=QueuePolicy(max_retries=3, queue_wait_s=5.0, requests_per_minute=60),
            sleep=sleeps.append,
        )
        original = fakes.overrides
        fakes.overrides = lambda database: dataclasses.replace(original(database), chat=model)  # type: ignore[method-assign]

    return configure


def _status(code: int) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _request: httpx.Response(code, json={"error": {"message": UPSTREAM_DETAIL}}, headers={"Retry-After": "1"})


def _tls_failure(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("handshake failed") from ssl.SSLCertVerificationError("certificate verify failed")


@pytest.mark.parametrize(
    ("label", "handler", "retried"),
    [
        ("IIT 401", _status(401), False),
        ("IIT 429", _status(429), True),
        ("IIT 503", _status(503), True),
        ("certificate failure", _tls_failure, False),
    ],
)
def test_iit_failures_end_the_run_with_a_safe_state(
    tmp_path: Path, label: str, handler: Callable[[httpx.Request], httpx.Response], retried: bool
) -> None:
    sleeps: list[float] = []
    calls: list[httpx.Request] = []
    with full_stack(tmp_path, configure=_with_real_iit_chat(handler, sleeps, calls)) as stack:
        run = stack.client.run_research(_accepted(stack), ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        state = run.state
        assert state.status.value in ("completed", "failed"), label
        if state.status.value == "failed":
            assert state.error is not None and state.error.message and len(state.error.message) <= 300
        else:  # the agent ended with a template (abstention) or its deterministic fallback
            answer = state.result
            assert answer is not None and answer.outcome in ("abstained", "answered", "partial")
            if answer.outcome == "abstained":
                assert answer.abstention is not None and answer.abstention.message
                assert not any(b.kind in ("interpretation", "fact") for b in answer.blocks)
        # Retries: bounded backoff for 429/503 only; one attempt for 401 and a TLS failure.
        assert calls, label
        # Pacing waits (under 1 s at 60 requests/min) are recorded too; backoff waits are the 2/4/8 s steps.
        backoff = [s for s in sleeps if s >= 2.0]
        if retried:
            assert backoff[:3] == [2.0, 4.0, 8.0], sleeps
            assert len(backoff) % 3 == 0  # every logical call stops after three retries
        else:
            assert backoff == [], sleeps
        # The key went only to the IIT host, in the Authorization header, over the mock transport.
        assert all(r.url.host == "iit.example.test" and r.headers["authorization"] == f"Bearer {IIT_TEST_KEY}" for r in calls)
        _assert_nothing_leaked(stack)


# --- Qdrant unavailable ---------------------------------------------------------------------------


def test_qdrant_unavailable_ends_the_run_safely(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        stack.fakes.qdrant.status_for["query"] = 503
        run = stack.client.run_research(_accepted(stack), ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        state = run.state
        assert state.status.value in ("completed", "failed")
        if state.result is not None:
            assert state.result.outcome in ("abstained", "partial", "answered")
            assert all(c.validation == "verified" for c in state.result.citations if state.result.outcome == "answered")
        _assert_nothing_leaked(stack)


# --- database unavailable -------------------------------------------------------------------------


class _FailingReads:
    """A read service whose store is down: every read raises the storage error the repositories raise."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        def fail(*_args: object, **_kwargs: object) -> Any:
            raise CIIError(
                ErrorCode.STORE_READ_FAILED,
                retryable=True,
                user_message="The database is temporarily unavailable. Please retry shortly.",
                details={"sqlstate": "57P01", "host": "db.internal.example"},
            )

        return fail


def test_database_unavailable_is_a_retryable_safe_error(tmp_path: Path) -> None:
    def hook(container: Any) -> Any:
        return dataclasses.replace(container, public=_FailingReads(container.public))

    with full_stack(tmp_path, container_hook=hook) as stack:
        with pytest.raises(ApiServerError) as caught:
            stack.client.list_issuers(IssuerFilters())
        assert caught.value.code == "STORE_READ_FAILED" and caught.value.retryable
        assert "temporarily unavailable" in caught.value.message
        assert caught.value.request_id  # quotable for support
        text = b"".join(r.content for r in stack.transport.responses).decode()
        assert "57P01" not in text and "db.internal.example" not in text
        # The UI keeps serving pages that do not need the store (health) and the rest fail per panel.
        assert stack.client.get_health().data.status == "ok"


# --- SEC timeout ----------------------------------------------------------------------------------


def test_sec_timeout_in_the_worker_is_reported_on_the_status_page(tmp_path: Path) -> None:
    """A refresh never calls SEC from a request; the worker does, and a timeout is reported, not hidden."""
    with full_stack(tmp_path) as stack:
        app = stack.app
        app.sec._sleep = lambda _s: None  # keep the SEC client's real bounded retries, skip the waiting
        path = f"/submissions/CIK{CIK}.json"
        stack.fakes.sec._routes[path] = [raises(timeout_error)]  # every attempt times out
        before = len([r for r in stack.fakes.sec.requests if r.url.path == path])
        container = stack.http.app.state.container
        session = container.sessions.resolve_accepted(_accepted(stack).session_id)
        container.catalogue.request_refresh(CIK, requested_by=session.requester)
        app.clock.advance(timedelta(hours=13))  # the cached submissions (12 h TTL) are stale now
        worker = Worker(app.jobs, job_handlers(app), worker_id="phase3-test", events=app.job_events)
        assert worker.run_until_idle(max_jobs=5), "the refresh job ran"
        attempts = len([r for r in stack.fakes.sec.requests if r.url.path == path]) - before
        assert 1 < attempts <= 5  # bounded retries (SEC policy max_attempts = 5)
        refresh = next(j for j in app.jobs.list_jobs(limit=10) if j.job_type.value == "availability_refresh")
        # The worker records the timeout and schedules a bounded retry; the last good result is kept.
        assert refresh.status is JobStatus.queued and refresh.attempts == 1
        assert refresh.last_error is not None and refresh.last_error.code is ErrorCode.SEC_TIMEOUT
        status = stack.client.get_system_status(refresh=True).data
        shown = {j.job_id: j for j in status.ingestion.recent}[str(refresh.job_id)]
        assert (shown.kind, shown.status, shown.cik) == ("availability_check", "queued", CIK)
        assert shown.error_code == "SEC_TIMEOUT" and shown.message == "The SEC request timed out."
        assert status.ingestion.queued.value and status.ingestion.queued.value >= 1
        detail = stack.client.get_issuer(CIK).data
        assert detail.research_ready  # nothing was lost
        text = b"".join(r.content for r in stack.transport.responses).decode()
        assert "url_path" not in text and "sec_client" not in text  # the job's internal details stay internal
        _assert_nothing_leaked(stack)


# --- missing filing, no retrieval results, invalid facts -------------------------------------------


def test_missing_filing_is_not_found(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        with pytest.raises(ApiNotFoundError) as caught:
            stack.client.get_filing(CIK, "0009990001-26-999999")
        assert caught.value.status == 404 and caught.value.code == "NOT_FOUND"
        assert stack.client.list_filings(FilingFilters(cik=["0000000042"])).data.items == []


def test_no_retrieval_results_abstain_instead_of_inventing(tmp_path: Path) -> None:
    with full_stack(tmp_path) as stack:
        request = ResearchRequest(question=QUESTION, selected_ciks=[CIK], filters=ResearchFilters(fiscal_years=[2001]))
        state = stack.client.run_research(_accepted(stack), request).state
        assert state.status.value == "completed" and state.result is not None
        answer = state.result
        assert answer.outcome == "abstained" and answer.abstention is not None
        assert answer.abstention.reason in ("insufficient_evidence", "no_research_ready_issuer")
        assert answer.citations == [] and not any(b.kind == "fact" for b in answer.blocks)


def test_invalid_financial_facts_are_explained_not_computed(tmp_path: Path) -> None:
    def zero_revenue(fakes: Providers) -> None:
        doc = companyfacts()
        for fact in doc["facts"]["us-gaap"]["Revenues"]["units"]["USD"]:
            if fact.get("fy") == 2025 and fact.get("fp") == "FY":
                fact["val"] = 0
        fakes.sec._routes[f"/api/xbrl/companyfacts/CIK{CIK}.json"] = [ok_json(doc)]

    with full_stack(tmp_path, configure=zero_revenue) as stack:
        series = stack.client.get_series(SeriesRequest(cik=CIK, metric_ids=["gross_margin_fy"], periods=2)).data
        points = series.series[0].points
        assert points, series
        latest = points[-1]
        assert latest.value is None and latest.status in ("not_computable", "not_meaningful")
        assert latest.reason and "denominator is zero" in latest.reason and "CALC_DIVISION_BY_ZERO" in latest.reason


# --- background job timeout -----------------------------------------------------------------------


class _TimedOutAgent:
    def run(self, request: Any, *, on_progress: Any = None) -> AnswerEnvelope:
        return AnswerEnvelope(
            query_run_id=request.query_run_id,
            status=RunStatus.timed_out,
            answer_markdown=None,
            citations=[],
            calculations=[],
            warnings=[],
            freshness=[],
            refusal=None,
            disclaimer=DISCLAIMER,
            trace_id=None,
        )


class _StuckAgent:
    def __init__(self) -> None:
        self.release = threading.Event()

    def run(self, request: Any, *, on_progress: Any = None) -> AnswerEnvelope:
        self.release.wait(timeout=30)
        return _TimedOutAgent().run(request)


def _with_agent(agent: Any) -> Callable[[Any], Any]:
    def hook(container: Any) -> Any:
        app_runs = container.research._runner._runs_query
        runner = ResearchRunner(agent, app_runs)
        research = ResearchAppService(container.sessions, container.public._catalogue, runner)
        return dataclasses.replace(container, research=research, on_shutdown=(*container.on_shutdown, runner.shutdown))

    return hook


def test_a_run_that_times_out_is_a_failed_state_with_a_safe_error(tmp_path: Path) -> None:
    with full_stack(tmp_path, container_hook=_with_agent(_TimedOutAgent())) as stack:
        state = stack.client.run_research(_accepted(stack), ResearchRequest(question=QUESTION, selected_ciks=[CIK])).state
        assert state.status.value == "failed" and state.error is not None
        assert state.error.code == "GRAPH_DEADLINE_EXCEEDED" and state.error.retryable
        assert "too long" in state.error.message


def test_the_ui_stops_polling_at_the_server_deadline(tmp_path: Path) -> None:
    agent = _StuckAgent()
    try:
        with full_stack(tmp_path, container_hook=_with_agent(agent)) as stack:
            ticks = iter(range(0, 10_000, 100))
            with pytest.raises(ApiDeadlineError):
                stack.client.run_research(
                    _accepted(stack),
                    ResearchRequest(question=QUESTION, selected_ciks=[CIK]),
                    sleep=lambda _s: None,
                    monotonic=lambda: float(next(ticks)),
                )
    finally:
        agent.release.set()


# --- user rate limits -----------------------------------------------------------------------------


def test_session_question_limit_is_a_429_with_retry_after(tmp_path: Path) -> None:
    with full_stack(tmp_path, env={"CII_API_SESSION_QUESTIONS_PER_HOUR": "1"}) as stack:
        visitor = _accepted(stack)
        request = ResearchRequest(question=QUESTION, selected_ciks=[CIK])
        assert stack.client.run_research(visitor, request).state.status.value == "completed"
        with pytest.raises(ApiRateLimitedError) as caught:
            stack.client.run_research(visitor, request)
        assert caught.value.code == "SESSION_RATE_LIMITED" and caught.value.status == 429
        assert caught.value.retry_after_seconds and caught.value.retry_after_seconds > 0


def test_per_client_request_limit_is_a_429_but_health_is_exempt(tmp_path: Path) -> None:
    with full_stack(tmp_path, env={"CII_API_REQUESTS_PER_MINUTE": "3"}) as stack:
        client = stack.client
        for _ in range(3):
            client.get_capabilities(refresh=True)
        with pytest.raises(ApiRateLimitedError) as caught:
            client.get_capabilities(refresh=True)
        assert caught.value.code == "RATE_LIMITED" and (caught.value.retry_after_seconds or 0) > 0
        for _ in range(5):
            assert client.get_health().data.status == "ok"


def test_research_unavailable_is_explained_before_a_question_is_accepted(tmp_path: Path) -> None:
    def no_chat(fakes: Providers) -> None:
        original = fakes.overrides
        fakes.overrides = lambda database: dataclasses.replace(original(database), chat=None)  # type: ignore[method-assign]

    with full_stack(tmp_path, configure=no_chat, pipeline=False, env={"CII_IIT_API_KEY": ""}) as stack:
        caps = stack.client.get_capabilities().data
        mode = caps.research_modes[0]
        assert mode.available is False and mode.unavailable_reason
        with pytest.raises(ApiError) as caught:
            stack.client.run_research(_accepted(stack), ResearchRequest(question=QUESTION, selected_ciks=[CIK]))
        assert caught.value.status == 503 and caught.value.code == "SERVICE_UNAVAILABLE"
        _assert_nothing_leaked(stack)


_ = TENK
