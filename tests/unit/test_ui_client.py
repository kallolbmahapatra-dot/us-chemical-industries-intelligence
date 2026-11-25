"""CiiApiClient: caching with explicit freshness, stale-if-error, bounded research polling, session recovery."""

from __future__ import annotations

import itertools

import pytest

from api_contract.models import IssuerFilters, QueryStatus, ResearchRequest
from app.api.client import VisitorSession, error_from_state
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiConnectionError,
    ApiDeadlineError,
    ApiRateLimitedError,
    ApiServerError,
    ApiSessionExpiredError,
    ApiValidationError,
)
from tests.ui_support import ScriptedBackend, make_client

CIK = "0099000101"


def _ready(client) -> VisitorSession:
    v = VisitorSession()
    client.accept_advisory(v, client.get_advisory().data.version)
    return v


# ------------------------------------------------------------------------------------------ caching
def test_second_read_is_served_from_the_client_cache_with_its_age():
    client, mock, clock = make_client()
    first = client.get_dashboard()
    assert first.origin == "network" and first.age_seconds == 0
    clock.advance(seconds=10)
    second = client.get_dashboard()
    assert second.origin == "client_cache" and second.age_seconds == 10 and second.data == first.data
    assert mock._counter == 1  # only one backend call


def test_cache_entry_expires_after_its_ttl_and_is_refetched():
    client, mock, clock = make_client()
    client.get_dashboard()
    clock.advance(seconds=client.settings.ttl_status_seconds + 1)
    assert client.get_dashboard().origin == "network"
    assert mock._counter == 2


def test_refresh_flag_bypasses_the_cache():
    client, mock, _ = make_client()
    client.get_system_status()
    assert client.get_system_status(refresh=True).origin == "network" and mock._counter == 2


def test_cache_key_includes_filters():
    client, mock, _ = make_client()
    a = client.list_issuers(IssuerFilters(research_ready=True))
    b = client.list_issuers(IssuerFilters(research_ready=False))
    assert a.data.total != b.data.total and mock._counter == 2
    assert client.list_issuers(IssuerFilters(research_ready=True)).origin == "client_cache"


def test_stale_copy_is_served_when_a_refresh_fails_and_is_labelled():
    client, mock, clock = make_client()
    client.get_dashboard()
    clock.advance(seconds=client.settings.ttl_status_seconds + 5)
    mock._faults["getDashboard"] = lambda: ApiConnectionError("The CII service could not be reached.")
    stale = client.get_dashboard()
    assert stale.is_stale and stale.origin == "client_cache_stale" and stale.refresh_error and stale.age_seconds > 30


def test_stale_copy_is_not_served_beyond_max_stale_age():
    client, mock, clock = make_client()
    client.get_dashboard()
    clock.advance(seconds=client.settings.max_stale_seconds + 10)
    mock._faults["getDashboard"] = lambda: ApiConnectionError("down")
    with pytest.raises(ApiConnectionError):
        client.get_dashboard()


def test_non_transient_errors_never_fall_back_to_stale_data():
    client, mock, clock = make_client()
    client.get_dashboard()
    clock.advance(seconds=client.settings.ttl_status_seconds + 5)
    mock._faults["getDashboard"] = lambda: ApiValidationError("bad request")
    with pytest.raises(ApiValidationError):
        client.get_dashboard()


def test_failure_without_a_cached_copy_raises():
    client, _, _ = make_client(faults={"getDashboard": lambda: ApiServerError("boom")})
    with pytest.raises(ApiServerError):
        client.get_dashboard()


def test_research_and_session_calls_are_never_cached():
    client, mock, _ = make_client(progress_polls=0)
    v = _ready(client)
    before = mock._counter
    req = ResearchRequest(question="raw material cost risks", selected_ciks=[CIK])
    client.run_research(v, req, sleep=lambda s: None)
    client.run_research(v, req, sleep=lambda s: None)
    assert mock._counter - before >= 4  # two submits and at least two polls: nothing was served from cache


def _small_pages(mock, pages: list):
    original = mock._h_listIssuers

    def handler(p, q, b, s):
        pages.append(q.cursor)
        return original(p, q.model_copy(update={"limit": 5}), b, s)

    mock._h_listIssuers = handler


def test_list_all_issuers_follows_cursors_to_the_end():
    client, mock, _ = make_client()
    pages: list = []
    _small_pages(mock, pages)
    assert len(client.list_all_issuers()) == 28 and pages == [None, "5", "10", "15", "20", "25"]


def test_list_all_issuers_is_bounded_by_max_pages():
    client, mock, _ = make_client()
    pages: list = []
    _small_pages(mock, pages)
    assert len(client.list_all_issuers(max_pages=2)) == 10 and len(pages) == 2


# ------------------------------------------------------------------------------------------ research run
def test_run_research_polls_until_completed_and_reports_every_update():
    client, _, _ = make_client(progress_polls=3)
    seen, sleeps = [], []
    run = client.run_research(_ready(client), ResearchRequest(question="raw material cost risks", selected_ciks=[CIK]), on_update=seen.append, sleep=sleeps.append)
    assert run.state.status == QueryStatus.COMPLETED and run.state.result is not None
    assert [s.status.value for s in seen] == ["queued", "running", "running", "completed"]
    assert len(sleeps) == 4 and sleeps[0] == pytest.approx(0.2)
    assert all(b >= a for a, b in itertools.pairwise(sleeps))  # backs off, never faster than before


def test_polling_backs_off_to_a_ceiling():
    client, _, _ = make_client(progress_polls=40)
    sleeps = []
    client.run_research(_ready(client), ResearchRequest(question="raw material cost risks", selected_ciks=[CIK]), sleep=sleeps.append)
    assert max(sleeps) <= client.settings.poll_max_interval_seconds


def test_polling_stops_at_the_server_deadline():
    client, _, _ = make_client()
    ticks = iter(range(0, 10_000, 30))  # a fake monotonic clock jumping 30 s per call
    with pytest.raises(ApiDeadlineError) as info:
        client.run_research(
            _ready(client), ResearchRequest(question="[demo-slow] raw material", selected_ciks=[CIK]), sleep=lambda s: None, monotonic=lambda: float(next(ticks))
        )
    assert info.value.retryable and "query_id" in info.value.details


def test_failed_run_is_returned_with_a_structured_error():
    client, _, _ = make_client(progress_polls=1)
    run = client.run_research(_ready(client), ResearchRequest(question="[demo-error] raw material", selected_ciks=[CIK]), sleep=lambda s: None)
    assert run.state.status == QueryStatus.FAILED
    err = error_from_state(run.state)
    assert err.code == "LLM_TIMEOUT" and err.retryable and "language model" in err.message


def test_rate_limit_is_raised_with_retry_after():
    client, _, _ = make_client()
    v = _ready(client)
    with pytest.raises(ApiRateLimitedError) as info:
        client.run_research(v, ResearchRequest(question="[demo-rate-limit] x", selected_ciks=[CIK]), sleep=lambda s: None)
    assert info.value.retry_after_seconds == 20 and info.value.code == "SESSION_RATE_LIMITED"


def test_real_rate_limit_window_blocks_then_recovers_with_the_clock():
    client, _, clock = make_client(queries_per_minute=2, progress_polls=0)
    v = _ready(client)
    req = ResearchRequest(question="raw material cost risks", selected_ciks=[CIK])
    client.run_research(v, req, sleep=lambda s: None)
    client.run_research(v, req, sleep=lambda s: None)
    with pytest.raises(ApiRateLimitedError) as info:
        client.run_research(v, req, sleep=lambda s: None)
    assert 1 <= info.value.retry_after_seconds <= 60
    clock.advance(seconds=61)
    assert client.run_research(v, req, sleep=lambda s: None).state.status == QueryStatus.COMPLETED


def test_submitting_without_accepting_the_advisory_is_refused():
    client, _, _ = make_client()
    v = VisitorSession()
    with pytest.raises(ApiAdvisoryRequiredError):
        client.run_research(v, ResearchRequest(question="x", selected_ciks=[CIK]), sleep=lambda s: None)


def test_expired_session_is_renewed_and_acceptance_reapplied():
    client, _, clock = make_client(progress_polls=0)
    v = _ready(client)
    old = v.session_id
    clock.advance(hours=3)  # beyond the 2 h session TTL, but the visitor handle still holds the old id
    v.expires_at = None  # the UI has no local expiry knowledge: the server must say so
    run = client.run_research(v, ResearchRequest(question="raw material cost risks", selected_ciks=[CIK]), sleep=lambda s: None)
    assert run.state.status == QueryStatus.COMPLETED and v.session_id != old and v.accepted_version


def test_sessions_are_isolated_one_visitor_cannot_poll_anothers_query():
    client, mock, _ = make_client(progress_polls=3)
    a, b = _ready(client), _ready(client)
    assert a.session_id != b.session_id
    accepted = client._submit(a, ResearchRequest(question="raw material cost risks", selected_ciks=[CIK]))
    from api_contract.routes import BY_ID
    from app.api.errors import ApiNotFoundError

    with pytest.raises(ApiNotFoundError):
        mock.execute(BY_ID["getResearchQuery"], path_params={"query_id": accepted.data.query_id}, session_id=b.session_id)


def test_session_is_reused_while_valid():
    client, mock, _ = make_client()
    v = VisitorSession()
    client.ensure_session(v)
    sid = v.session_id
    client.ensure_session(v)
    assert v.session_id == sid and mock._counter == 1


def test_scripted_backend_error_passes_through_unchanged():
    backend = ScriptedBackend({"getHealth": ApiSessionExpiredError("expired")})
    client, _, _ = make_client(backend=backend)
    with pytest.raises(ApiSessionExpiredError):
        client.get_health()


def test_health_is_never_cached():
    client, mock, _ = make_client()
    client.get_health()
    client.get_health()
    assert mock._counter == 2
