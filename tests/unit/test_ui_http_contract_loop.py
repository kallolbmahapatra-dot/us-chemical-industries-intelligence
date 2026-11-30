"""The real HttpBackend + CiiApiClient against the reference HTTP adapter, with no socket: proves URL building,
query/body encoding, headers, status mapping and validation agree with the documented contract end to end."""

from __future__ import annotations

import httpx
import pytest

from api_contract.models import (
    ComparisonRequest,
    FilingFilters,
    IssuerFilters,
    ResearchRequest,
    SeriesRequest,
)
from app.api.client import CiiApiClient, VisitorSession
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiValidationError,
)
from app.api.http_backend import HttpBackend
from app.api.mock import MockBackend
from app.api.mock.http_adapter import handle_request
from tests.ui_support import FakeClock, make_settings

C1, C2 = "0099000101", "0099000102"


@pytest.fixture
def pair():
    clock = FakeClock()
    mock = MockBackend(clock=clock, progress_polls=2, queries_per_minute=3)
    seen: list[httpx.Request] = []

    def transport(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        status, headers, body = handle_request(mock, request.method, request.url.raw_path.decode(), dict(request.headers), request.content)
        return httpx.Response(status, headers=headers, content=body)

    http = HttpBackend("http://127.0.0.1:8000", transport=httpx.MockTransport(transport), sleep=lambda s: None)
    return CiiApiClient(http, make_settings(api_mode="live"), clock=clock, sleep=lambda s: None), mock, seen


def test_catalogue_round_trip_matches_the_in_process_mock(pair):
    client, mock, seen = pair
    direct = CiiApiClient(mock, make_settings(), clock=FakeClock())
    flt = IssuerFilters(classification=["core"], domicile="us", research_ready=True, has_form=["10-K"], limit=7)
    assert client.list_issuers(flt).data == direct.list_issuers(flt).data
    assert client.get_issuer(C1).data == direct.get_issuer(C1).data
    assert client.get_facets().data == direct.get_facets().data
    assert any(r.url.path == "/api/v1/issuers/facets" for r in seen) and not any(r.url.path.endswith("/issuers/facets") and "cik" in str(r.url) for r in seen)


def test_filings_and_sections_round_trip(pair):
    client, _, _ = pair
    page = client.list_filings(FilingFilters(cik=[C1], form=["10-K"]))
    detail = client.get_filing(C1, page.data.items[0].accession)
    assert detail.data.artifacts and detail.data.sections
    assert client.get_section(C1, page.data.items[0].accession, detail.data.sections[0].section_id).data.text


def test_analysis_round_trip(pair):
    client, _, _ = pair
    cmp_ = client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["revenue", "gross_margin_fy"]))
    assert len(cmp_.data.cells) == 4 and cmp_.meta.provenance.value == "demo_fixture"
    series = client.get_series(SeriesRequest(cik=C1, metric_ids=["revenue"], periods=4))
    assert len(series.data.series[0].points) == 4


def test_session_advisory_and_research_run_over_http(pair):
    client, _, seen = pair
    visitor = VisitorSession()
    with pytest.raises(ApiAdvisoryRequiredError):
        client.run_research(visitor, ResearchRequest(question="raw material risks", selected_ciks=[C1]))
    client.accept_advisory(visitor, client.get_advisory().data.version)
    run = client.run_research(visitor, ResearchRequest(question="raw material cost risks", selected_ciks=[C1]))
    assert run.state.result is not None and run.state.result.citations
    posts = [r for r in seen if r.method == "POST" and r.url.path == "/api/v1/research/queries"]
    assert posts[-1].headers["x-cii-session"] == visitor.session_id
    polls = [r for r in seen if r.url.path.startswith("/api/v1/research/queries/")]
    assert polls and all(r.headers["x-cii-session"] == visitor.session_id for r in polls)


def test_rate_limit_and_not_found_and_validation_over_http(pair):
    client, _, _ = pair
    visitor = VisitorSession()
    client.accept_advisory(visitor, client.get_advisory().data.version)
    req = ResearchRequest(question="raw material cost risks", selected_ciks=[C1])
    for _ in range(3):
        client.run_research(visitor, req)
    with pytest.raises(ApiRateLimitedError) as info:
        client.run_research(visitor, req)
    assert info.value.status == 429 and info.value.retry_after_seconds and info.value.code == "SESSION_RATE_LIMITED"
    with pytest.raises(ApiNotFoundError):
        client.get_issuer("0000000001")
    with pytest.raises(ApiValidationError):
        client.compare(ComparisonRequest(ciks=[C1, C2], metric_ids=["nope"]))


def test_unknown_route_method_and_bad_query_are_clean_errors():
    mock = MockBackend(clock=FakeClock())
    assert handle_request(mock, "GET", "/api/v1/nothing", {}, b"")[0] == 404
    assert handle_request(mock, "POST", "/api/v1/issuers", {}, b"")[0] == 405
    status, _, body = handle_request(mock, "GET", "/api/v1/issuers?limit=9999", {}, b"")
    assert status == 422 and b"VALIDATION_ERROR" in body
    status, _, body = handle_request(mock, "GET", "/api/v1/issuers?surprise=1", {}, b"")
    assert status == 422
    assert b"Traceback" not in body
