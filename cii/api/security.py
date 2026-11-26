"""Public-access controls of the HTTP layer (ADR-0017 D-01; K §3 T-01, §7).

The API is reachable without a login, so every request passes these pure-ASGI middlewares before
any route runs:

``RequestContextMiddleware``
    Gives every request a server-generated identifier (returned as ``X-Request-ID`` and used in
    logs and error bodies). A caller-supplied identifier is never trusted.

``SecurityHeadersMiddleware``
    Adds conservative response headers. The API serves JSON and event streams only, so the
    content security policy allows nothing and forbids framing.

``BodySizeLimitMiddleware``
    Refuses a request whose declared ``Content-Length`` exceeds the limit before reading it, and
    stops reading an undeclared (chunked) body once the limit is passed. In both cases the client
    gets ``413`` and the route does not run.

``ClientRateLimitMiddleware``
    A per-client fixed-window limit across all API routes (health probes excepted). The key is
    a keyed hash of the client address, so the limiter's memory never holds a raw address, and
    nothing here writes an address to a log.

``RequestTimeoutMiddleware``
    Bounds the time a non-streaming request may take; the client gets ``504``. A synchronous
    route that is already running in a worker thread is not interrupted by this (Python cannot
    cancel a thread); the services' own deadlines bound that work.

What these controls are not: they are in-process. Several API processes multiply the effective
rate limit, and a limit on addresses does not stop a distributed client. They complement, and do
not replace, limits at the hosting edge.

Client address. Behind a reverse proxy the socket peer is the proxy. ``trusted_proxy_hops`` says
how many proxies the deployment controls; the client address is then taken from that position
from the right of ``X-Forwarded-For``. With the default of zero the header is ignored entirely,
because any client can send it.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from collections.abc import Awaitable, Callable, Collection, MutableMapping
from typing import Any

import anyio

from cii.api.errors import ApiErrorCode, api_error_response
from cii.platform.ratelimit import FixedWindowLimiter

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

REQUEST_ID_HEADER = "x-request-id"
_STATE_KEY = "state"
_REQUEST_ID_KEY = "request_id"

SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("x-content-type-options", "nosniff"),
    ("x-frame-options", "DENY"),
    ("referrer-policy", "no-referrer"),
    ("content-security-policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"),
    ("permissions-policy", "geolocation=(), microphone=(), camera=(), interest-cohort=()"),
    ("cross-origin-opener-policy", "same-origin"),
    ("cross-origin-resource-policy", "same-origin"),
    ("strict-transport-security", "max-age=31536000; includeSubDomains"),
    ("cache-control", "no-store"),
)


def request_id_of(scope: Scope) -> str | None:
    state = scope.get(_STATE_KEY)
    if isinstance(state, dict):
        value = state.get(_REQUEST_ID_KEY)
        return value if isinstance(value, str) else None
    return None


def _header(scope: Scope, name: bytes) -> bytes | None:
    for key, value in scope.get("headers", ()):
        if key == name:
            return bytes(value)
    return None


class RequestContextMiddleware:
    """Assigns the request identifier and echoes it on the response."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = uuid.uuid4().hex
        state = scope.setdefault(_STATE_KEY, {})
        state[_REQUEST_ID_KEY] = request_id

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != REQUEST_ID_HEADER.encode()
                ]
                headers.append((REQUEST_ID_HEADER.encode(), request_id.encode()))
                message["headers"] = headers
            await send(message)

        await self._app(scope, receive, send_with_id)


class SecurityHeadersMiddleware:
    """Adds the headers of ``SECURITY_HEADERS`` unless the response already set one."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {key.lower() for key, _value in headers}
                for name, value in SECURITY_HEADERS:
                    if name.encode() not in present:
                        headers.append((name.encode(), value.encode()))
                message["headers"] = headers
            await send(message)

        await self._app(scope, receive, send_with_headers)


class BodySizeLimitMiddleware:
    """Refuses request bodies larger than ``max_bytes`` without running the route."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive")
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = _header(scope, b"content-length")
        if declared is not None:
            text = declared.decode("latin-1").strip()
            if not (text.isascii() and text.isdigit()):
                response = api_error_response(
                    ApiErrorCode.request_invalid, request_id=request_id_of(scope)
                )
                await response(scope, receive, send)
                return
            if int(text) > self._max_bytes:
                await self._too_large(scope, receive, send)
                return

        received = 0
        exceeded = False
        replied = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    exceeded = True
                    # The route must not run on a partial body: a disconnect makes the framework
                    # abandon the request instead of parsing what was read so far.
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal replied
            if not exceeded:
                await send(message)
                return
            if not replied:
                replied = True
                await self._too_large(scope, receive, send)

        await self._app(scope, limited_receive, guarded_send)
        if exceeded and not replied:
            await self._too_large(scope, receive, send)

    async def _too_large(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = api_error_response(
            ApiErrorCode.payload_too_large,
            request_id=request_id_of(scope),
            details={"limit": self._max_bytes},
        )
        await response(scope, receive, send)


def client_address(scope: Scope, *, trusted_proxy_hops: int = 0) -> str:
    """The address of the client as far as the deployment can know it (see module docstring)."""
    client = scope.get("client")
    peer = client[0] if isinstance(client, (tuple, list)) and client else "unknown"
    if trusted_proxy_hops <= 0:
        return str(peer)
    forwarded = _header(scope, b"x-forwarded-for")
    if forwarded is None:
        return str(peer)
    chain = [part.strip() for part in forwarded.decode("latin-1").split(",") if part.strip()]
    if len(chain) < trusted_proxy_hops:
        return str(peer)
    return chain[-trusted_proxy_hops]


class ClientKeyer:
    """Turns a client address into an opaque limiter key with a keyed hash.

    The key is stable for the life of the process (or across processes when a secret is given)
    and cannot be turned back into the address without the secret.
    """

    def __init__(self, secret: str | None = None, *, trusted_proxy_hops: int = 0) -> None:
        self._secret = (secret or secrets.token_hex(32)).encode()
        self._trusted_proxy_hops = trusted_proxy_hops

    def key(self, scope: Scope) -> str:
        address = client_address(scope, trusted_proxy_hops=self._trusted_proxy_hops)
        return hmac.new(self._secret, address.encode(), hashlib.sha256).hexdigest()


class ClientRateLimitMiddleware:
    """Per-client request limit; answers ``429`` with ``Retry-After`` when exceeded."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        limiter: FixedWindowLimiter,
        keyer: ClientKeyer,
        exempt_paths: Collection[str] = (),
    ) -> None:
        self._app = app
        self._limiter = limiter
        self._keyer = keyer
        self._exempt_paths = frozenset(exempt_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in self._exempt_paths:
            await self._app(scope, receive, send)
            return
        decision = self._limiter.check(self._keyer.key(scope))
        if not decision.allowed:
            response = api_error_response(
                ApiErrorCode.rate_limited,
                request_id=request_id_of(scope),
                details={"retry_after_s": decision.retry_after_s},
                headers={
                    "Retry-After": str(decision.retry_after_s),
                    "RateLimit-Limit": str(decision.limit),
                    "RateLimit-Remaining": "0",
                },
            )
            await response(scope, receive, send)
            return

        async def send_with_limits(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                own = any(name.lower().startswith(b"ratelimit-") for name, _ in headers)
                # A 429 produced downstream (e.g. the per-session question limit) is governed by
                # that limiter: adding this per-client budget would tell the visitor that requests
                # remain while the request was just refused.
                if message.get("status") != 429 and not own:
                    headers.append((b"ratelimit-limit", str(decision.limit).encode()))
                    headers.append((b"ratelimit-remaining", str(decision.remaining).encode()))
                    message["headers"] = headers
            await send(message)

        await self._app(scope, receive, send_with_limits)


class RequestTimeoutMiddleware:
    """Bounds non-streaming requests; streaming paths are exempt and bound themselves."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        timeout_s: float,
        is_streaming_path: Callable[[str], bool] = lambda _path: False,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be positive")
        self._app = app
        self._timeout_s = timeout_s
        self._is_streaming_path = is_streaming_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._is_streaming_path(str(scope.get("path", ""))):
            await self._app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        with anyio.move_on_after(self._timeout_s) as cancel_scope:
            await self._app(scope, receive, tracking_send)
        if cancel_scope.cancelled_caught and not started:
            response = api_error_response(
                ApiErrorCode.request_timeout, request_id=request_id_of(scope)
            )
            await response(scope, receive, send)


__all__ = [
    "REQUEST_ID_HEADER",
    "SECURITY_HEADERS",
    "BodySizeLimitMiddleware",
    "ClientKeyer",
    "ClientRateLimitMiddleware",
    "RequestContextMiddleware",
    "RequestTimeoutMiddleware",
    "SecurityHeadersMiddleware",
    "client_address",
    "request_id_of",
]
