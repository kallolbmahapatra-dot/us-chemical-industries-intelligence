"""Security headers for the Streamlit UI.

Streamlit sends none of the headers a public web page should have (no clickjacking protection, no
``nosniff``, no referrer policy, no HSTS). A reverse proxy is the usual remedy, but it would be a
third process in the container. Streamlit 1.66 serves the UI with Starlette and builds its
middleware list in one function, ``create_streamlit_middleware``; ``install()`` wraps that function
so the list starts with ``UiSecurityHeadersMiddleware``. Being outermost, it sees every HTTP
response whichever route produced it (pages, static files, health, errors). The launcher
(``cii.deploy.streamlit_launcher``) calls ``install()`` before Streamlit starts.

A header the response already carries is never overwritten. WebSocket traffic is not touched.

The policy is deliberately limited to what cannot break a Streamlit page:

* ``frame-ancestors 'none'`` (and ``X-Frame-Options``): nobody may embed the UI;
* ``object-src 'none'``, ``base-uri 'self'``, ``form-action 'self'``;
* ``nosniff``, ``Referrer-Policy: no-referrer``, a restrictive ``Permissions-Policy``, COOP;
* ``Strict-Transport-Security`` without ``includeSubDomains``: browsers honour it on https responses
  only, and an application cannot know whether the owner's other sub-domains are https-only.

A script/style ``Content-Security-Policy`` is NOT set: Streamlit relies on inline scripts and
styles, so a strict one would need a nonce mechanism it does not offer. That limitation is recorded
in docs/deployment/SECURITY_CHECKLIST.md. The hook depends on Streamlit internals, which is why the
version is pinned; a unit test fails if the function it wraps disappears.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

UI_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("x-content-type-options", "nosniff"),
    ("x-frame-options", "DENY"),
    (
        "content-security-policy",
        "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
    ),
    ("referrer-policy", "no-referrer"),
    ("permissions-policy", "geolocation=(), microphone=(), camera=(), interest-cohort=()"),
    ("cross-origin-opener-policy", "same-origin"),
    ("strict-transport-security", "max-age=31536000"),
)


class UiSecurityHeadersMiddleware:
    """Adds ``UI_SECURITY_HEADERS`` to every HTTP response that does not already set them."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                present = {bytes(key).lower() for key, _value in headers}
                for name, value in UI_SECURITY_HEADERS:
                    if name.encode() not in present:
                        headers.append((name.encode(), value.encode()))
                message["headers"] = headers
            await send(message)

        await self._app(scope, receive, send_with_headers)


_INSTALLED = False


def install() -> None:
    """Make Streamlit's middleware list start with ``UiSecurityHeadersMiddleware`` (idempotent)."""
    global _INSTALLED
    if _INSTALLED:
        return
    from starlette.middleware import Middleware
    from streamlit.web.server.starlette import starlette_app

    original = starlette_app.create_streamlit_middleware

    def create_streamlit_middleware() -> list[Middleware]:
        return [Middleware(UiSecurityHeadersMiddleware), *original()]

    starlette_app.create_streamlit_middleware = create_streamlit_middleware
    _INSTALLED = True


__all__ = ["UI_SECURITY_HEADERS", "UiSecurityHeadersMiddleware", "install"]
