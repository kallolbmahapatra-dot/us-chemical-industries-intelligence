"""The whole application in one process: the Streamlit UI's API client against the real backend.

``FullStack`` composes the backend with the production composition root (``build_application``,
``build_container``, ``create_app``) over the synthetic offline scenario of
``tests/e2e_offline/scenario.py`` (fake SEC transport, Qdrant HTTP fake, deterministic chat and
embeddings, local object store, fixed clock), runs the pipeline (discovery, availability,
ingestion, index), and connects the UI's real ``HttpBackend`` + ``CiiApiClient`` to the FastAPI
application through an httpx transport. Every byte between the UI client and the API is real
HTTP/JSON; only the socket is replaced, so ``tests/conftest.py`` keeps every network and database
connection blocked.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.api.client import CiiApiClient, VisitorSession
from app.api.http_backend import HttpBackend
from app.config import UiSettings
from cii.api.app import create_app
from cii.app_services.composition import Application, build_application, build_container
from tests.e2e_offline.scenario import NOW, Providers, providers, run_pipeline, settings
from tests.ui_support import FakeClock, make_settings

BASE_URL = "http://127.0.0.1:8000"


def _short_sleep(seconds: float) -> None:
    """Poll pacing for tests: the client's own intervals, capped at 10 ms."""
    time.sleep(min(seconds, 0.01))


class AppTransport(httpx.BaseTransport):
    """Forwards each request of the UI's httpx client to the ASGI application (no socket)."""

    def __init__(self, client: TestClient) -> None:
        self._client = client
        self.requests: list[httpx.Request] = []
        self.responses: list[httpx.Response] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        upstream = self._client.request(
            request.method,
            request.url.raw_path.decode(),
            headers={k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")},
            content=request.read(),
        )
        response = httpx.Response(upstream.status_code, headers=upstream.headers, content=upstream.content)
        self.responses.append(response)
        return response


@dataclass
class FullStack:
    app: Application
    fakes: Providers
    http: TestClient
    transport: AppTransport
    client: CiiApiClient
    visitor: VisitorSession = field(default_factory=VisitorSession)

    def new_client(self, *, sleep: Callable[[float], None] | None = None) -> CiiApiClient:
        backend = HttpBackend(BASE_URL, transport=self.transport, sleep=sleep or (lambda _s: None))
        return CiiApiClient(backend, ui_settings(), clock=FakeClock(NOW), sleep=sleep or (lambda _s: None))


def ui_settings() -> UiSettings:
    return make_settings(api_mode="live")


@contextmanager
def full_stack(
    tmp_path: Path,
    *,
    pipeline: bool = True,
    two_issuers: bool = False,
    configure: Callable[[Providers], None] | None = None,
    env: dict[str, str] | None = None,
    container_hook: Callable[[Any], Any] | None = None,
) -> Iterator[FullStack]:
    from tests.e2e_offline.scenario import CIK
    from tests.integration_app.second_issuer import CIK2, add_second_issuer, run_two_issuer_pipeline

    fakes = providers(tmp_path, candidate_ciks=(CIK, CIK2) if two_issuers else (CIK,))
    if two_issuers:
        add_second_issuer(fakes.sec)
    if configure is not None:
        configure(fakes)
    # The UI polls with a few-millisecond sleep here, so the per-client limit is raised unless a test sets it.
    merged_env = {"CII_API_REQUESTS_PER_MINUTE": "6000", **(env or {})}
    app = build_application(settings(tmp_path / "work", extra=merged_env), overrides=fakes.overrides(None))
    try:
        if pipeline:
            run_two_issuer_pipeline(app) if two_issuers else run_pipeline(app)
        container = build_container(app)
        if container_hook is not None:
            container = container_hook(container)
        with TestClient(create_app(container)) as http:
            transport = AppTransport(http)
            backend = HttpBackend(BASE_URL, transport=transport, sleep=_short_sleep)
            # The UI client's clock is the backend's fixed clock, so session expiry agrees on both sides.
            client = CiiApiClient(backend, ui_settings(), clock=FakeClock(NOW), sleep=_short_sleep)
            yield FullStack(app=app, fakes=fakes, http=http, transport=transport, client=client)
    finally:
        app.close()
