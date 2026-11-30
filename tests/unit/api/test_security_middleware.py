"""Public-access middleware (ADR-0017 D-01): request ids, headers, body limit, rate limit, timeout.

Each test builds a tiny FastAPI app around the middleware under test and drives it in process
with the Starlette test client; no socket is opened.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import pytest
from fastapi import FastAPI, Request
from pydantic import BaseModel
from starlette.testclient import TestClient

from cii.api.security import (
    REQUEST_ID_HEADER,
    SECURITY_HEADERS,
    BodySizeLimitMiddleware,
    ClientKeyer,
    ClientRateLimitMiddleware,
    RequestContextMiddleware,
    RequestTimeoutMiddleware,
    SecurityHeadersMiddleware,
    client_address,
    request_id_of,
)
from cii.platform.ratelimit import FixedWindowLimiter


class Echo(BaseModel):
    text: str


def _app() -> tuple[FastAPI, list[str]]:
    app = FastAPI()
    handled: list[str] = []

    @app.post("/echo")
    def echo(body: Echo) -> dict[str, int]:
        handled.append(body.text)
        return {"length": len(body.text)}

    @app.get("/ping")
    def ping(request: Request) -> dict[str, str | None]:
        return {"request_id": request_id_of(request.scope)}

    @app.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/slow")
    async def slow() -> dict[str, str]:
        await asyncio.sleep(5)
        return {"status": "late"}

    return app, handled


def test_every_response_carries_a_server_generated_request_id() -> None:
    app, _handled = _app()
    app.add_middleware(RequestContextMiddleware)
    client = TestClient(app)
    first = client.get("/ping", headers={REQUEST_ID_HEADER: "attacker-chosen"})
    second = client.get("/ping")
    assert re.fullmatch(r"[0-9a-f]{32}", first.headers[REQUEST_ID_HEADER])
    assert first.headers[REQUEST_ID_HEADER] != "attacker-chosen"
    assert first.json()["request_id"] == first.headers[REQUEST_ID_HEADER]
    assert first.headers[REQUEST_ID_HEADER] != second.headers[REQUEST_ID_HEADER]


def test_security_headers_are_added_to_every_response_including_errors() -> None:
    app, _handled = _app()
    app.add_middleware(SecurityHeadersMiddleware)
    client = TestClient(app)
    for response in (client.get("/ping"), client.get("/missing"), client.post("/echo", json={})):
        for name, value in SECURITY_HEADERS:
            assert response.headers[name] == value
    assert "default-src 'none'" in client.get("/ping").headers["content-security-policy"]
    assert client.get("/ping").headers["x-frame-options"] == "DENY"
    assert client.get("/ping").headers["cache-control"] == "no-store"


def _limited(max_bytes: int = 64) -> tuple[TestClient, list[str]]:
    app, handled = _app()
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=max_bytes)
    app.add_middleware(RequestContextMiddleware)
    return TestClient(app), handled


def test_a_body_within_the_limit_is_processed() -> None:
    client, handled = _limited()
    response = client.post("/echo", json={"text": "ok"})
    assert response.status_code == 200 and handled == ["ok"]


def test_a_declared_oversized_body_is_refused_before_the_route_runs() -> None:
    client, handled = _limited()
    response = client.post("/echo", json={"text": "x" * 500})
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "PAYLOAD_TOO_LARGE"
    assert error["details"] == {"limit": 64}
    assert error["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert handled == []


def test_an_undeclared_chunked_oversized_body_is_refused_and_the_route_does_not_run() -> None:
    client, handled = _limited()

    def chunks() -> Any:
        yield b'{"text": "'
        for _ in range(40):
            yield b"y" * 10
        yield b'"}'

    response = client.post("/echo", content=chunks(), headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert handled == []


def test_valid_json_padded_past_the_limit_does_not_execute_the_route() -> None:
    """A valid prefix followed by padding must not run the handler while reporting 413."""
    client, handled = _limited()

    def chunks() -> Any:
        yield b'{"text": "ok"}'
        for _ in range(20):
            yield b" " * 10

    response = client.post("/echo", content=chunks(), headers={"content-type": "application/json"})
    assert response.status_code == 413
    assert handled == []


def test_a_malformed_content_length_is_rejected() -> None:
    app, handled = _app()
    wrapped = BodySizeLimitMiddleware(app, max_bytes=64)
    messages: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message: Any) -> None:
        messages.append(dict(message))

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/echo",
        "query_string": b"",
        "headers": [(b"content-length", b"12abc"), (b"content-type", b"application/json")],
    }
    asyncio.run(wrapped(scope, receive, send))
    assert messages[0]["status"] == 422
    assert handled == []
    with pytest.raises(ValueError):
        BodySizeLimitMiddleware(app, max_bytes=0)


def _rate_limited(limit: int = 2, **keyer: Any) -> TestClient:
    app, _handled = _app()
    app.add_middleware(
        ClientRateLimitMiddleware,
        limiter=FixedWindowLimiter(limit, 60, clock=lambda: 0.0),
        keyer=ClientKeyer("limiter-secret-DO-NOT-LEAK-12345678", **keyer),
        exempt_paths={"/health/live"},
    )
    app.add_middleware(RequestContextMiddleware)
    return TestClient(app)


def test_requests_over_the_limit_get_429_with_retry_after() -> None:
    client = _rate_limited()
    assert client.get("/ping").headers["ratelimit-remaining"] == "1"
    assert client.get("/ping").headers["ratelimit-remaining"] == "0"
    blocked = client.get("/ping")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"
    error = blocked.json()["error"]
    assert error["code"] == "RATE_LIMITED" and error["retryable"] is True
    assert error["details"] == {"retry_after_s": 60}


def test_health_probes_are_not_rate_limited() -> None:
    client = _rate_limited(limit=1)
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 429
    for _ in range(5):
        assert client.get("/health/live").status_code == 200


def test_a_spoofed_forwarded_header_is_ignored_without_trusted_proxies() -> None:
    client = _rate_limited(limit=1)
    assert client.get("/ping", headers={"x-forwarded-for": "203.0.113.1"}).status_code == 200
    assert client.get("/ping", headers={"x-forwarded-for": "203.0.113.2"}).status_code == 429


def test_with_one_trusted_proxy_clients_are_limited_separately() -> None:
    client = _rate_limited(limit=1, trusted_proxy_hops=1)
    assert client.get("/ping", headers={"x-forwarded-for": "203.0.113.1"}).status_code == 200
    assert client.get("/ping", headers={"x-forwarded-for": "203.0.113.2"}).status_code == 200
    assert client.get("/ping", headers={"x-forwarded-for": "203.0.113.1"}).status_code == 429
    # an attacker-prepended entry does not change the trusted position (rightmost)
    spoofed = client.get("/ping", headers={"x-forwarded-for": "198.51.100.9, 203.0.113.2"})
    assert spoofed.status_code == 429


def test_client_address_resolution() -> None:
    scope: dict[str, Any] = {
        "client": ("10.0.0.5", 1234),
        "headers": [(b"x-forwarded-for", b"198.51.100.9, 203.0.113.7, 10.0.0.1")],
    }
    assert client_address(scope) == "10.0.0.5"
    assert client_address(scope, trusted_proxy_hops=1) == "10.0.0.1"
    assert client_address(scope, trusted_proxy_hops=2) == "203.0.113.7"
    assert client_address(scope, trusted_proxy_hops=5) == "10.0.0.5"  # chain shorter than hops
    assert client_address({"client": None, "headers": []}) == "unknown"


def test_limiter_keys_are_keyed_hashes_never_addresses() -> None:
    keyer = ClientKeyer("limiter-secret-DO-NOT-LEAK-12345678")
    scope = {"client": ("203.0.113.77", 1), "headers": []}
    key = keyer.key(scope)
    assert re.fullmatch(r"[0-9a-f]{64}", key)
    assert "203.0.113.77" not in key
    assert key == keyer.key(scope)
    assert key != ClientKeyer("another-secret-DO-NOT-LEAK-abcdefgh").key(scope)
    assert ClientKeyer().key(scope) != ClientKeyer().key(scope)  # random per-process secret


def test_a_slow_request_is_answered_with_504() -> None:
    app, _handled = _app()
    app.add_middleware(RequestTimeoutMiddleware, timeout_s=0.05)
    app.add_middleware(RequestContextMiddleware)
    client = TestClient(app)
    response = client.get("/slow")
    assert response.status_code == 504
    error = response.json()["error"]
    assert error["code"] == "REQUEST_TIMEOUT" and error["retryable"] is True
    assert client.get("/ping").status_code == 200


def test_streaming_paths_are_exempt_from_the_request_timeout() -> None:
    app, _handled = _app()

    @app.get("/stream/events")
    async def events() -> dict[str, str]:
        await asyncio.sleep(0.1)
        return {"status": "done"}

    app.add_middleware(
        RequestTimeoutMiddleware, timeout_s=0.02, is_streaming_path=lambda p: p.endswith("/events")
    )
    assert TestClient(app).get("/stream/events").status_code == 200
    with pytest.raises(ValueError):
        RequestTimeoutMiddleware(app, timeout_s=0)


def test_a_downstream_429_never_carries_the_per_client_remaining_budget() -> None:
    """The question limit answers 429 itself; the per-client headers must not say 'requests remain'."""
    app = FastAPI()

    @app.get("/limited")
    def limited() -> Any:
        from fastapi.responses import JSONResponse

        return JSONResponse({"error": "questions"}, status_code=429, headers={"Retry-After": "900"})

    app.add_middleware(
        ClientRateLimitMiddleware,
        limiter=FixedWindowLimiter(60, 60, clock=lambda: 0.0),
        keyer=ClientKeyer("limiter-secret-DO-NOT-LEAK-12345678"),
    )
    app.add_middleware(RequestContextMiddleware)
    response = TestClient(app).get("/limited")
    assert response.status_code == 429 and response.headers["retry-after"] == "900"
    assert "ratelimit-remaining" not in response.headers
    assert "ratelimit-limit" not in response.headers
