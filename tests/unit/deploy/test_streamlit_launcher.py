"""The launcher stops Streamlit from asking a third party for the host's public address."""

from __future__ import annotations

import pytest
import requests
from streamlit import net_util

from cii.deploy.streamlit_launcher import disable_external_ip_lookup


def test_without_the_launcher_streamlit_would_make_the_request(monkeypatch: pytest.MonkeyPatch) -> None:
    """Documents the behaviour being prevented, so an upstream change is noticed."""
    calls: list[str] = []
    monkeypatch.setattr(net_util, "_external_ip", None)
    monkeypatch.setattr(requests, "get", lambda url, **_k: calls.append(url) or (_ for _ in ()).throw(OSError()))
    net_util.get_external_ip()
    assert calls and calls[0].startswith("http://checkip.amazonaws.com")


def test_after_the_launcher_no_request_is_made_and_the_answer_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(requests, "get", lambda url, **_k: calls.append(url) or (_ for _ in ()).throw(OSError()))
    monkeypatch.setattr(net_util, "get_external_ip", net_util.get_external_ip)  # restored after the test
    disable_external_ip_lookup()
    assert net_util.get_external_ip() is None
    assert calls == []


# ------------------------------------------------------------------------------ security headers
def _app(extra_headers: dict[str, str] | None = None):
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    from cii.deploy.ui_headers import UiSecurityHeadersMiddleware

    def page(_request: object) -> PlainTextResponse:
        return PlainTextResponse("hello", headers=extra_headers)

    def boom(_request: object) -> PlainTextResponse:
        raise RuntimeError("unhandled")

    return Starlette(
        routes=[Route("/", page), Route("/boom", boom)],
        middleware=[Middleware(UiSecurityHeadersMiddleware)],
    )


def test_every_http_response_carries_the_ui_headers() -> None:
    from starlette.testclient import TestClient

    from cii.deploy.ui_headers import UI_SECURITY_HEADERS

    client = TestClient(_app(), raise_server_exceptions=False)
    for path in ("/", "/missing"):  # a page and a 404
        response = client.get(path)
        for name, value in UI_SECURITY_HEADERS:
            assert response.headers[name] == value, (path, name)


def test_an_unhandled_server_error_is_answered_outside_the_middleware_stack() -> None:
    """Documented limit: Starlette's outermost handler writes the bare 500, which has no page content."""
    from starlette.testclient import TestClient

    response = TestClient(_app(), raise_server_exceptions=False).get("/boom")
    assert response.status_code == 500 and response.text == "Internal Server Error"
    assert "x-frame-options" not in response.headers


def test_an_existing_header_is_respected() -> None:
    from starlette.testclient import TestClient

    response = TestClient(_app({"X-Frame-Options": "SAMEORIGIN"})).get("/")
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_the_policy_blocks_framing_and_does_not_restrict_scripts() -> None:
    from cii.deploy.ui_headers import UI_SECURITY_HEADERS

    policy = dict(UI_SECURITY_HEADERS)
    assert "frame-ancestors 'none'" in policy["content-security-policy"]
    assert "script-src" not in policy["content-security-policy"]  # Streamlit needs inline scripts
    assert "includeSubDomains" not in policy["strict-transport-security"]


def test_install_puts_the_middleware_first_in_streamlits_own_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fails loudly if a Streamlit upgrade moves the function the hook wraps."""
    from streamlit.web.server.starlette import starlette_app

    from cii.deploy import ui_headers

    monkeypatch.setattr(starlette_app, "create_streamlit_middleware", starlette_app.create_streamlit_middleware)
    monkeypatch.setattr(ui_headers, "_INSTALLED", False)
    ui_headers.install()
    ui_headers.install()  # idempotent: not wrapped twice
    stack = starlette_app.create_streamlit_middleware()
    assert stack[0].cls is ui_headers.UiSecurityHeadersMiddleware
    assert [m.cls for m in stack].count(ui_headers.UiSecurityHeadersMiddleware) == 1
    assert len(stack) >= 4  # Streamlit's own middleware (path security, sessions, gzip) is still there
