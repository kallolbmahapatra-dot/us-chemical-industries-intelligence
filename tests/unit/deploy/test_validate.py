"""Deployment validator: every verdict is exercised against a simulated site, offline."""

from __future__ import annotations

import ssl
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from cii.api.security import SECURITY_HEADERS
from cii.deploy import validate
from cii.deploy.validate import Check, run_internal, run_public, summarize
from tests.unit.deploy.test_guard import SAFE

NOW = datetime(2026, 11, 25, tzinfo=UTC)
UI = "https://cii.test"
API = "https://api.cii.test"
UI_HEADERS = {
    "strict-transport-security": "max-age=31536000",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
}


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def _ui_site(**broken: object) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("http://"):
            if broken.get("no_redirect"):
                return httpx.Response(200, text="plain")
            if broken.get("port80_closed"):
                raise httpx.ConnectError("refused")
            return httpx.Response(301, headers={"location": "https://cii.test/"})
        if request.url.path == "/_stcore/health":
            return httpx.Response(500 if broken.get("ui_down") else 200, text="ok")
        if request.url.path == "/cii-validation-no-such-path" and broken.get("trace"):
            return httpx.Response(500, text='Traceback (most recent call last)\n File "/srv/x.py"')
        if request.url.path.startswith(("/api", "/health")) and broken.get("api_exposed"):
            return httpx.Response(200, json={"status": "ok"})
        headers = {} if broken.get("no_headers") else UI_HEADERS
        return httpx.Response(200, text="<html></html>", headers={"content-type": "text/html", **headers})

    return handler


def _public(handler: Callable[[httpx.Request], httpx.Response], days: int = 90, **kwargs: object) -> dict[str, Check]:
    checks = run_public(
        UI, client=_client(handler), expiry=lambda _h, _p: NOW + timedelta(days=days), now=NOW, **kwargs  # type: ignore[arg-type]
    )
    return {c.name: c for c in checks}


def test_a_healthy_site_passes_everything() -> None:
    checks = _public(_ui_site())
    assert {c.status for c in checks.values()} == {"pass"}, {n: c.status for n, c in checks.items()}


@pytest.mark.parametrize(
    ("broken", "name", "status"),
    [
        ({"no_redirect": True}, "http_redirects_to_https", "fail"),
        ({"port80_closed": True}, "http_redirects_to_https", "warn"),
        ({"ui_down": True}, "ui_health", "fail"),
        ({"no_headers": True}, "ui_security_headers", "warn"),
        ({"trace": True}, "error_pages_sanitized", "fail"),
        ({"api_exposed": True}, "api_not_exposed_on_ui_host", "fail"),
    ],
)
def test_each_public_failure_mode_is_reported(broken: dict[str, bool], name: str, status: str) -> None:
    assert _public(_ui_site(**broken))[name].status == status


def test_certificate_expiry_is_graded() -> None:
    assert _public(_ui_site(), days=5)["https_certificate"].status == "warn"
    assert _public(_ui_site(), days=-1)["https_certificate"].status == "fail"


def test_certificate_errors_become_fixed_messages() -> None:
    def refuse(_host: str, _port: int) -> datetime:
        raise ssl.SSLCertVerificationError("hostname mismatch SECRET")

    check = validate.check_certificate(UI, refuse, now=NOW)
    assert check.status == "fail" and "SECRET" not in check.detail
    assert validate.check_certificate("http://cii.test", refuse, now=NOW).status == "fail"


def test_missing_ui_header_is_named() -> None:
    detail = _public(_ui_site(no_headers=True))["ui_security_headers"].detail
    assert "HSTS" in detail and "clickjacking" in detail


# ----------------------------------------------------------------------------------- separate API
def _api_site(**broken: object) -> Callable[[httpx.Request], httpx.Response]:
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        headers = {} if broken.get("no_security_headers") else {k: v for k, v in SECURITY_HEADERS}
        headers["x-request-id"] = "abc"
        if broken.get("banner"):
            headers["server"] = "uvicorn"
        if request.method == "OPTIONS":
            allow = {"access-control-allow-origin": "*"} if broken.get("cors_open") else {}
            return httpx.Response(405 if not allow else 200, headers={**headers, **allow})
        if path == "/health/live":
            return httpx.Response(200, json={"status": "ok"}, headers=headers)
        if path == "/health/ready":
            return httpx.Response(503 if broken.get("not_ready") else 200, json={}, headers=headers)
        if path in ("/api/docs", "/api/openapi.json") and broken.get("docs"):
            return httpx.Response(200, text="docs", headers=headers)
        if path == "/api/v1/capabilities":
            counter["n"] += 1
            limit = 5
            if counter["n"] > limit and not broken.get("no_limit"):
                return httpx.Response(429, json={"error": {}}, headers={**headers, "retry-after": "30"})
            return httpx.Response(200, json={}, headers={**headers, "ratelimit-limit": str(limit)})
        return httpx.Response(404, json={"error": {"code": "not_found"}}, headers=headers)

    return handler


def _api(**broken: object) -> dict[str, Check]:
    probe = bool(broken.pop("probe", False))
    checks = validate.check_api(API, _client(_api_site(**broken)), probe_rate_limit=probe)
    return {c.name: c for c in checks}


def test_a_correct_api_passes_and_skips_the_rate_limit_probe_by_default() -> None:
    checks = _api()
    assert {c.status for n, c in checks.items() if n != "api_rate_limit"} == {"pass"}
    assert checks["api_rate_limit"].status == "skip"


@pytest.mark.parametrize(
    ("broken", "name", "status"),
    [
        ({"no_security_headers": True}, "api_security_headers", "fail"),
        ({"docs": True}, "api_docs_and_internal_routes_off", "fail"),
        ({"cors_open": True}, "api_cors_refuses_unknown_origin", "fail"),
        ({"not_ready": True}, "api_ready", "warn"),
        ({"banner": True}, "api_server_banner", "warn"),
    ],
)
def test_each_api_failure_mode_is_reported(broken: dict[str, bool], name: str, status: str) -> None:
    assert _api(**broken)[name].status == status


def test_the_rate_limit_probe_needs_a_429_with_retry_after() -> None:
    assert _api(probe=True)["api_rate_limit"].status == "pass"
    assert _api(probe=True, no_limit=True)["api_rate_limit"].status == "fail"


def test_the_security_header_list_is_the_apis_own() -> None:
    assert {name for name, _ in SECURITY_HEADERS} >= {"strict-transport-security", "x-frame-options"}


# --------------------------------------------------------------------------------------- reports
def test_summary_exit_codes_and_strict_mode() -> None:
    ok = [Check("a", "pass", ""), Check("b", "skip", "")]
    warn = [*ok, Check("c", "warn", "")]
    bad = [*ok, Check("d", "fail", "")]
    assert summarize(ok)[1] == 0 and summarize(warn)[1] == 0 and summarize(bad)[1] == 1
    assert summarize(warn, strict=True)[1] == 1
    report, _ = summarize(bad)
    assert report["ok"] is False and report["counts"] == {"pass": 1, "warn": 0, "fail": 1, "skip": 1}


# ------------------------------------------------------------------------------------- internal
def test_internal_reports_a_configuration_error_by_variable_name() -> None:
    checks = run_internal({"CII_ENVIRONMENT": "production"})
    assert [c.name for c in checks] == ["configuration"] and checks[0].status == "fail"
    assert "CII_SEC_USER_AGENT_ORG" in checks[0].detail


def test_internal_runs_read_only_checks_and_skips_quota_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []

    def fake_run_check(name: str, _settings: object) -> dict[str, object]:
        called.append(name)
        return {"check": name, "status": "pass", "details": {}}

    monkeypatch.setattr(validate, "run_check", fake_run_check)
    monkeypatch.setattr(validate, "check_object_store", lambda _s: Check("object_store", "pass", "ok"))
    local = _client(lambda _r: httpx.Response(200, json={}))
    checks = {c.name: c for c in run_internal(SAFE, client=local)}
    assert called == ["postgres", "qdrant", "iit-models"]  # no chat completion, no embedding
    assert checks["iit_embeddings"].status == checks["iit_chat_completion"].status == "skip"
    assert checks["api_local_ready"].status == "pass" and checks["database"].status == "pass"
    assert checks["configuration"].status == "warn"  # unfinished features are reported, not failed
    assert checks["worker_heartbeat"].status == "skip"


def test_quota_checks_run_only_when_explicitly_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(
        validate, "run_check", lambda n, _s: called.append(n) or {"check": n, "status": "pass", "details": {}}
    )
    monkeypatch.setattr(validate, "check_object_store", lambda _s: Check("object_store", "pass", "ok"))
    local = _client(lambda _r: httpx.Response(200, json={}))
    run_internal(SAFE, client=local, allow_iit_quota=True, allow_iit_embedding_quota=True)
    assert {"iit-chat", "iit-embeddings"} <= set(called)


def test_a_failed_provider_check_is_a_failure_with_codes_not_bodies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        validate,
        "run_check",
        lambda n, _s: {"check": n, "status": "fail", "details": {"code": "MODEL_UNAVAILABLE", "retryable": True}},
    )
    check = validate._from_live("iit-models", "iit_chat_models", object())  # type: ignore[arg-type]
    assert check.status == "fail" and "MODEL_UNAVAILABLE" in check.detail


def test_main_refuses_a_rate_limit_probe_without_an_api_url(capsys: pytest.CaptureFixture[str]) -> None:
    assert validate.main(["public", "--url", UI, "--probe-rate-limit"]) == 2
    assert "needs --api-url" in capsys.readouterr().out


# ------------------------------------------------------------------------- visitor-limit probe
def _limiter_site(*, key_on_forwarded_for: bool, limit: int = 3) -> Callable[[httpx.Request], httpx.Response]:
    seen: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        key = request.headers.get("x-forwarded-for", "-") if key_on_forwarded_for else "shared"
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > limit:
            return httpx.Response(429, headers={"retry-after": "30"})
        return httpx.Response(200, json={})

    return handler


def _settings(**extra: str) -> object:
    from cii.config import Settings

    return Settings.from_env({**SAFE, "CII_API_REQUESTS_PER_MINUTE": "3", **extra})


def test_the_probe_passes_when_visitors_have_separate_buckets() -> None:
    client = _client(_limiter_site(key_on_forwarded_for=True))
    check = validate.check_visitor_limits(_settings(), SAFE, "http://api.test", client)  # type: ignore[arg-type]
    assert check.status == "pass" and "visitor B unaffected" in check.detail


def test_the_probe_fails_when_visitors_share_one_bucket() -> None:
    client = _client(_limiter_site(key_on_forwarded_for=False))
    check = validate.check_visitor_limits(_settings(), SAFE, "http://api.test", client)  # type: ignore[arg-type]
    assert check.status == "fail" and "limited with the first" in check.detail


def test_the_probe_fails_when_the_limit_never_triggers() -> None:
    client = _client(lambda _r: httpx.Response(200, json={}))
    check = validate.check_visitor_limits(_settings(), SAFE, "http://api.test", client)  # type: ignore[arg-type]
    assert check.status == "fail" and "no 429" in check.detail


def test_the_probe_needs_a_trusted_hop_and_a_bounded_limit() -> None:
    no_hops = {k: v for k, v in SAFE.items() if "PROXY_HOPS" not in k}
    unbounded = _settings(CII_API_REQUESTS_PER_MINUTE="6000")
    client = _client(lambda _r: httpx.Response(200, json={}))
    assert validate.check_visitor_limits(_settings(CII_API_TRUSTED_PROXY_HOPS="0", CII_UI_TRUSTED_PROXY_HOPS="0"), no_hops, "http://x", client).status == "fail"  # type: ignore[arg-type]
    assert validate.check_visitor_limits(unbounded, SAFE, "http://x", client).status == "skip"  # type: ignore[arg-type]


def test_the_probe_uses_only_reserved_documentation_addresses() -> None:
    import ipaddress

    for address in (validate._PROBE_VISITOR_A, validate._PROBE_VISITOR_B):
        assert ipaddress.ip_address(address) in ipaddress.ip_network("198.51.100.0/24")  # RFC 5737 TEST-NET-2


def test_the_probe_is_skipped_unless_requested(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(validate, "run_check", lambda n, _s: {"check": n, "status": "pass", "details": {}})
    monkeypatch.setattr(validate, "check_object_store", lambda _s: Check("object_store", "pass", "ok"))
    local = _client(_limiter_site(key_on_forwarded_for=True))
    skipped = {c.name: c for c in run_internal(SAFE, client=local)}
    assert skipped["visitor_limits"].status == "skip"
    ran = {c.name: c for c in run_internal(SAFE, client=local, probe_visitor_limits=True)}
    assert ran["visitor_limits"].status == "pass", ran["visitor_limits"].detail
