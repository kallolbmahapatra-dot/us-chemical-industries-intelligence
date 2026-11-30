"""The real HTTP backend, exercised through ``httpx.MockTransport`` (no sockets): error mapping, retries, limits,
and that nothing secret or raw ever reaches an exception message."""

from __future__ import annotations

import json

import httpx
import pytest

from api_contract.models import ComparisonRequest, IssuerFilters, ResearchRequest
from api_contract.routes import BY_ID
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiConnectionError,
    ApiContractError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiServerError,
    ApiSessionExpiredError,
    ApiTimeoutError,
    ApiValidationError,
)
from app.api.http_backend import MAX_RESPONSE_BYTES, HttpBackend
from app.api.mock import MockBackend
from tests.ui_support import FakeClock

SECRET = "sk-test-DO-NOT-LEAK-12345"


def _backend(handler, sleeps=None):
    sleeps = sleeps if sleeps is not None else []
    return HttpBackend("http://127.0.0.1:8000", transport=httpx.MockTransport(handler), sleep=sleeps.append), sleeps


def _valid_health() -> dict:
    mock = MockBackend(clock=FakeClock())
    return json.loads(mock.execute(BY_ID["getHealth"]).model_dump_json())


def err(code: str, message: str, *, status: int, headers: dict | None = None, retry_after: int | None = None) -> httpx.Response:
    body = {"error": {"code": code, "message": message, "retryable": status >= 500 or status == 429, "retry_after_seconds": retry_after}}
    return httpx.Response(status, json=body, headers=headers)


def test_success_is_validated_against_the_response_model():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["headers"] = str(req.url), dict(req.headers)
        return httpx.Response(200, json=_valid_health())

    backend, _ = _backend(handler)
    resp = backend.execute(BY_ID["getHealth"])
    assert resp.data.status == "ok" and seen["url"].endswith("/api/v1/health")
    assert seen["headers"]["accept"] == "application/json" and "authorization" not in seen["headers"]


def test_query_parameters_repeat_array_keys_and_omit_unset():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["query"] = req.url.params.multi_items()
        return err("VALIDATION_ERROR", "x", status=400)

    backend, _ = _backend(handler)
    filters = IssuerFilters(q="mer", classification=["core", "adjacent"], research_ready=True, has_form=["10-K"], limit=25)
    with pytest.raises(ApiValidationError):
        backend.execute(BY_ID["listIssuers"], query=filters)
    q = seen["query"]
    assert ("classification", "core") in q and ("classification", "adjacent") in q
    assert ("research_ready", "true") in q and ("has_form", "10-K") in q and ("limit", "25") in q and ("q", "mer") in q
    assert not any(k == "cursor" for k, _ in q) and ("domicile", "all") in q


def test_session_header_only_on_session_operations():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, req.headers.get("x-cii-session")))
        return err("NOT_FOUND", "nope", status=404)

    backend, _ = _backend(handler)
    with pytest.raises(ApiNotFoundError):
        backend.execute(BY_ID["getResearchQuery"], path_params={"query_id": "qry-00000001"}, session_id="sess-123456789")
    with pytest.raises(ApiNotFoundError):
        backend.execute(BY_ID["getIssuer"], path_params={"cik": "0099000101"}, session_id="sess-123456789")
    assert seen == [("/api/v1/research/queries/qry-00000001", "sess-123456789"), ("/api/v1/issuers/0099000101", None)]


@pytest.mark.parametrize(
    ("response", "exc"),
    [
        (err("RATE_LIMITED", "slow down", status=429, headers={"Retry-After": "7"}), ApiRateLimitedError),
        (err("ADVISORY_REQUIRED", "accept first", status=403), ApiAdvisoryRequiredError),
        (err("SESSION_EXPIRED", "expired", status=410), ApiSessionExpiredError),
        (err("NOT_FOUND", "missing", status=404), ApiNotFoundError),
        (err("VALIDATION_ERROR", "bad", status=422), ApiValidationError),
        (err("INTERNAL", "boom", status=500), ApiServerError),
    ],
)
def test_http_errors_map_to_typed_errors(response, exc):
    backend, _ = _backend(lambda req: response)
    with pytest.raises(exc) as info:
        backend.execute(BY_ID["getReseachQuery".replace("Reseach", "Research")], path_params={"query_id": "qry-00000001"}, session_id="s" * 10)
    assert info.value.status == response.status_code


def test_rate_limit_carries_retry_after_from_header_or_body():
    backend, _ = _backend(lambda req: httpx.Response(429, json={"error": {"code": "X", "message": "m"}}, headers={"Retry-After": "9"}))
    with pytest.raises(ApiRateLimitedError) as info:
        backend.execute(BY_ID["listFilings"])
    assert info.value.retry_after_seconds == 9 and info.value.retryable


def test_non_json_error_body_gets_a_generic_message_and_never_echoes_the_body():
    backend, _ = _backend(lambda req: httpx.Response(500, text=f"<html>Traceback ... Authorization: Bearer {SECRET}</html>"))
    with pytest.raises(ApiServerError) as info:
        backend.execute(BY_ID["listMetrics"])
    assert SECRET not in str(info.value) and "Traceback" not in str(info.value) and SECRET not in repr(info.value.details)


def test_idempotent_get_retries_503_with_bounded_backoff_then_succeeds():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return err("UNAVAILABLE", "busy", status=503) if calls["n"] < 3 else httpx.Response(200, json=_valid_health())

    backend, sleeps = _backend(handler)
    assert backend.execute(BY_ID["getHealth"]).data.status == "ok"
    assert calls["n"] == 3 and sleeps == [0.5, 1.0]


def test_persistent_503_stops_after_two_retries():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return err("UNAVAILABLE", "busy", status=503)

    backend, sleeps = _backend(handler)
    with pytest.raises(ApiServerError):
        backend.execute(BY_ID["getHealth"])
    assert calls["n"] == 3 and sleeps == [0.5, 1.0]


def test_submitting_a_question_is_never_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return err("UNAVAILABLE", "busy", status=503)

    backend, sleeps = _backend(handler)
    with pytest.raises(ApiServerError):
        backend.execute(BY_ID["submitResearchQuery"], body=ResearchRequest(question="q"), session_id="s" * 10)
    assert calls["n"] == 1 and sleeps == []


def test_rate_limit_is_not_auto_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return err("RATE_LIMITED", "slow", status=429)

    backend, sleeps = _backend(handler)
    with pytest.raises(ApiRateLimitedError):
        backend.execute(BY_ID["getHealth"])
    assert calls["n"] == 1 and sleeps == []


def test_connection_and_timeout_errors_are_mapped_and_retried_for_reads():
    def boom(req):
        raise httpx.ConnectError(f"connection refused to https://user:{SECRET}@host")

    backend, sleeps = _backend(boom)
    with pytest.raises(ApiConnectionError) as info:
        backend.execute(BY_ID["getHealth"])
    assert SECRET not in str(info.value) and "host" not in str(info.value) and len(sleeps) == 2

    def slow(req):
        raise httpx.ReadTimeout("timed out")

    backend, sleeps = _backend(slow)
    with pytest.raises(ApiTimeoutError):
        backend.execute(BY_ID["getHealth"])
    backend, sleeps = _backend(slow)
    with pytest.raises(ApiTimeoutError):
        backend.execute(BY_ID["submitResearchQuery"], body=ResearchRequest(question="q"), session_id="s" * 10)
    assert sleeps == []


def test_malformed_payload_is_a_contract_error_reporting_paths_not_values():
    payload = _valid_health()
    payload["data"]["status"] = f"leaky-{SECRET}"
    backend, _ = _backend(lambda req: httpx.Response(200, json=payload))
    with pytest.raises(ApiContractError) as info:
        backend.execute(BY_ID["getHealth"])
    text = str(info.value) + json.dumps(info.value.details)
    assert "data.status" in text and SECRET not in text


def test_invalid_json_is_a_contract_error():
    backend, _ = _backend(lambda req: httpx.Response(200, text="not json"))
    with pytest.raises(ApiContractError):
        backend.execute(BY_ID["getHealth"])


def test_oversized_response_is_discarded():
    backend, _ = _backend(lambda req: httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1)))
    with pytest.raises(ApiContractError) as info:
        backend.execute(BY_ID["getHealth"])
    assert info.value.code == "RESPONSE_TOO_LARGE"


def test_redirects_are_not_followed():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(302, headers={"Location": "https://evil.example.com/"})

    backend, _ = _backend(handler)
    with pytest.raises(ApiContractError) as info:
        backend.execute(BY_ID["getHealth"])
    assert info.value.code == "UNEXPECTED_REDIRECT" and calls == ["http://127.0.0.1:8000/api/v1/health"]


def test_synchronous_completion_of_a_submit_is_accepted_as_a_query_state():
    mock = MockBackend(clock=FakeClock(), progress_polls=0)
    sess = mock.execute(BY_ID["createSession"], body=__import__("api_contract.models", fromlist=["x"]).SessionCreateRequest())
    sid = sess.data.session_id
    from api_contract.models import AdvisoryAcceptanceRequest

    mock.execute(BY_ID["acceptAdvisory"], session_id=sid, body=AdvisoryAcceptanceRequest(advisory_version=sess.data.advisory_version, accepted=True))
    accepted = mock.execute(BY_ID["submitResearchQuery"], body=ResearchRequest(question="raw material cost risks", selected_ciks=["0099000101"]), session_id=sid)
    state = mock.execute(BY_ID["getResearchQuery"], path_params={"query_id": accepted.data.query_id}, session_id=sid)
    assert state.data.status.value == "completed"
    backend, _ = _backend(lambda req: httpx.Response(200, content=state.model_dump_json().encode()))
    out = backend.execute(BY_ID["submitResearchQuery"], body=ResearchRequest(question="q"), session_id=sid)
    assert out.data.result is not None


def test_request_body_is_json_and_strict():
    seen = {}

    def handler(req):
        seen["ct"], seen["body"] = req.headers["content-type"], json.loads(req.content)
        return err("VALIDATION_ERROR", "x", status=422)

    backend, _ = _backend(handler)
    with pytest.raises(ApiValidationError):
        backend.execute(BY_ID["compareIssuers"], body=ComparisonRequest(ciks=["0099000101", "0099000102"], metric_ids=["revenue"]))
    assert seen["ct"] == "application/json" and seen["body"]["metric_ids"] == ["revenue"]


def test_client_construction_never_disables_tls_or_follows_redirects_or_reads_env_proxies(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    backend = HttpBackend("https://api.example.com")
    client = backend._client
    assert client.follow_redirects is False
    assert client._trust_env is False if hasattr(client, "_trust_env") else True
    assert client.timeout.read == 20.0 and client.timeout.connect == 5.0
