"""Shared helpers for UI tests: fixed clocks, a deterministic mock client, and AppTest builders.

No test here opens a network connection (the autouse guard in tests/conftest.py blocks sockets): the UI runs
against ``MockBackend`` or a purpose-built fake ``Backend``.
"""

from __future__ import annotations

import atexit
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel
from streamlit.testing.v1 import AppTest, app_test

from api_contract.routes import Operation
from app.api.client import CiiApiClient
from app.api.errors import ApiError
from app.api.mock import MockBackend
from app.config import UiSettings

# streamlit.testing creates a module-level TemporaryDirectory and never closes it, which raises a ResourceWarning at
# interpreter exit (an error under `python -W error`, as CI runs). Close it explicitly, before the finalizer runs.
atexit.register(app_test.TMP_DIR.cleanup)

REPO_ROOT = Path(__file__).resolve().parents[1]
MAIN = str(REPO_ROOT / "app" / "main.py")
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


class FakeClock:
    """A controllable clock shared by the mock backend and the client cache."""

    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


def make_settings(**overrides: object) -> UiSettings:
    return UiSettings(**{"api_mode": "mock", **overrides})  # type: ignore[arg-type]


def make_client(
    *,
    clock: FakeClock | None = None,
    faults: Mapping[str, Callable[[], ApiError]] | None = None,
    queries_per_minute: int = 10,
    progress_polls: int = 2,
    backend: object | None = None,
    monotonic: Callable[[], float] | None = None,
) -> tuple[CiiApiClient, MockBackend, FakeClock]:
    clock = clock or FakeClock()
    mock = MockBackend(clock=clock, faults=faults, queries_per_minute=queries_per_minute, progress_polls=progress_polls)
    extra = {"monotonic": monotonic} if monotonic else {}
    client = CiiApiClient(backend or mock, make_settings(), clock=clock, sleep=lambda s: None, **extra)  # type: ignore[arg-type]
    return client, mock, clock


class ScriptedBackend:
    """A fake ``Backend`` that returns or raises what a test scripts, and records every call."""

    mode = "live"

    def __init__(self, responses: Mapping[str, object]) -> None:
        self.responses = dict(responses)
        self.calls: list[tuple[str, dict[str, object]]] = []

    def execute(
        self,
        op: Operation,
        *,
        path_params: Mapping[str, str] | None = None,
        query: BaseModel | None = None,
        body: BaseModel | None = None,
        session_id: str | None = None,
    ) -> BaseModel:
        self.calls.append((op.operation_id, {"path": dict(path_params or {}), "query": query, "body": body, "session": session_id}))
        item = self.responses[op.operation_id]
        if callable(item):
            item = item()
        if isinstance(item, Exception):
            raise item
        return item  # type: ignore[return-value]

    def close(self) -> None:
        return None


def new_app(client: CiiApiClient, *, timeout: int = 90) -> AppTest:
    """An AppTest for app/main.py with ``client`` injected (the documented test hook ``cii.client``)."""
    at = AppTest.from_file(MAIN, default_timeout=timeout)
    at.session_state["cii.client"] = client
    return at


def goto(at: AppTest, page: str) -> AppTest:
    at.switch_page(f"views/{page}.py").run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def all_text(at: AppTest) -> str:
    """Visible text of every markdown, caption, html, title, header, metric, info and error element."""
    parts: list[str] = []
    for kind in ("markdown", "caption", "title", "header", "subheader", "info", "warning", "error", "success"):
        parts += [str(getattr(el, "value", "")) for el in at.get(kind)]
    parts += [h for h in html_parts(at)]
    parts += [f"{m.label} {m.value}" for m in at.metric]
    return "\n".join(parts)


def html_parts(at: AppTest) -> list[str]:
    """Every ``st.html`` body except the injected stylesheet (whose class names would match any substring test)."""
    return [str(el.value) for el in at.get("html") if not str(el.value).lstrip().startswith("<style")]


def html_text(at: AppTest) -> str:
    return " ".join(html_parts(at))


def accept_advisory(at: AppTest) -> AppTest:
    """Tick the acceptance checkbox and press 'Accept and continue' on the research page."""
    at.checkbox(key="cii-adv-res-agree").check().run()
    at.button(key="cii-adv-res-accept").click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def cik_of(ticker: str) -> str:
    """CIK of a synthetic issuer by ticker prefix, e.g. ``cik_of("MRDP")``."""
    from app.api.mock import data

    matches = [x.cik for x in data.SEEDS if x.ticker == f"{ticker}-DEMO"]
    assert len(matches) == 1, ticker
    return matches[0]


def pick_companies(at: AppTest, *tickers: str) -> list[str]:
    """Set the explorer's multiselect to these companies (in this order) and rerun; returns their CIKs."""
    ciks = [cik_of(t) for t in tickers]
    at.multiselect(key="cii-picker").set_value(ciks).run()
    assert not at.exception, [e.value for e in at.exception]
    return ciks
