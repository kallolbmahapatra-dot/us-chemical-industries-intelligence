"""Deterministic fakes for the SEC connector (no network; ``httpx.MockTransport``).

* ``FakeSecServer`` — routes requests by URL path to scripted responses (consumed in order, the
  last one repeating), records every request, and can raise transport errors.
* ``CountingBucket`` — a ``TokenBucket`` on a fake clock that counts ``acquire`` calls.
* ``SecHarness`` / ``make_sec_client`` — an ``HttpSecClient`` wired to the fake server, an
  in-memory cache and request log, a fixed clock, a recording ``sleep`` and a seeded ``random``.
* ``fixture_bytes`` / ``fixture_text`` — the synthetic files of ``tests/fixtures/sec``.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from cii.platform.clock import FixedClock
from cii.platform.ratelimit import TokenBucket
from cii.sec.breaker import CircuitBreaker
from cii.sec.cache import InMemorySecCache, SecCache
from cii.sec.client import HttpSecClient, SecClientPolicy
from cii.sec.log import InMemorySecRequestLog

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sec"
SEC_TEST_USER_AGENT = "CII Test Suite cii-test@example.com"
START = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
JSON_TYPE = "application/json"
HTML_TYPE = "text/html"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str) -> dict[str, Any]:
    data = json.loads(fixture_text(name))
    assert isinstance(data, dict)
    return data


@dataclass(frozen=True)
class FakeResponse:
    status: int = 200
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    error: Callable[[httpx.Request], Exception] | None = None


def ok_json(payload: Any, *, gzip_body: bool = False, **headers: str) -> FakeResponse:
    body = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload
    return ok(body, content_type=JSON_TYPE, gzip_body=gzip_body, **headers)


def ok(
    body: bytes, *, content_type: str | None = HTML_TYPE, gzip_body: bool = False, **headers: str
) -> FakeResponse:
    out = {key.replace("_", "-"): value for key, value in headers.items()}
    if content_type is not None:
        out["content-type"] = content_type
    if gzip_body:
        body = gzip.compress(body, mtime=0)
        out["content-encoding"] = "gzip"
    return FakeResponse(200, body, out)


def status(code: int, **headers: str) -> FakeResponse:
    return FakeResponse(code, b"", {key.replace("_", "-"): v for key, v in headers.items()})


def raises(factory: Callable[[httpx.Request], Exception]) -> FakeResponse:
    return FakeResponse(error=factory)


def timeout_error(request: httpx.Request) -> Exception:
    return httpx.ReadTimeout("synthetic timeout", request=request)


def connect_error(request: httpx.Request) -> Exception:
    return httpx.ConnectError("synthetic connection refused", request=request)


class FakeSecServer:
    """A scripted SEC: ``server.add(path, response, ...)``; unknown paths answer 404."""

    def __init__(self) -> None:
        self._routes: dict[str, list[FakeResponse]] = {}
        self.requests: list[httpx.Request] = []

    def add(self, path: str, *responses: FakeResponse) -> FakeSecServer:
        self._routes.setdefault(path, []).extend(responses)
        return self

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queue = self._routes.get(request.url.path)
        if not queue:
            return httpx.Response(404, request=request)
        response = queue.pop(0) if len(queue) > 1 else queue[0]
        if response.error is not None:
            raise response.error(request)
        return httpx.Response(
            response.status, headers=response.headers, content=response.body, request=request
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]


class CountingBucket(TokenBucket):
    """A real ``TokenBucket`` on a fake clock and sleep that counts ``acquire`` calls."""

    def __init__(self, rate: float = 5, burst: int = 5) -> None:
        self.now = 0.0
        self.slept: list[float] = []
        super().__init__(
            rate, burst, hard_ceiling_per_second=9, clock=lambda: self.now, sleep=self._sleep
        )
        self.acquired = 0

    def _sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def acquire(self, timeout_s: float | None = None) -> bool:
        self.acquired += 1
        return super().acquire(timeout_s)


class SeededRandom:
    """A deterministic ``random()``: replays ``values`` cyclically."""

    def __init__(self, *values: float) -> None:
        self._values = list(values) or [0.5]
        self._index = 0

    def __call__(self) -> float:
        value = self._values[self._index % len(self._values)]
        self._index += 1
        return value


@dataclass
class SecHarness:
    client: HttpSecClient
    server: FakeSecServer
    log: InMemorySecRequestLog
    cache: SecCache
    clock: FixedClock
    breaker: CircuitBreaker
    limiter: CountingBucket
    sleeps: list[float]
    staging: Path

    def staged_files(self) -> list[Path]:
        return sorted(self.staging.iterdir())


def make_sec_client(
    tmp_path: Path,
    server: FakeSecServer | None = None,
    *,
    egress_authorized: bool = True,
    cache: SecCache | None = None,
    random_values: tuple[float, ...] = (0.5,),
    policy: SecClientPolicy | None = None,
    monotonic: Callable[[], float] | None = None,
    **kwargs: Any,
) -> SecHarness:
    server = server or FakeSecServer()
    clock = FixedClock(START)
    log = InMemorySecRequestLog()
    sleeps: list[float] = []
    breaker = CircuitBreaker(clock)
    limiter = CountingBucket()
    staging = tmp_path / "staging"
    resolved_cache = cache if cache is not None else InMemorySecCache()

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock.advance(timedelta(seconds=seconds))

    client = HttpSecClient(
        user_agent=SEC_TEST_USER_AGENT,
        egress_authorized=egress_authorized,
        staging_dir=staging,
        cache=resolved_cache,
        request_log=log,
        clock=clock,
        rate_limiter=limiter,
        breaker=breaker,
        policy=policy,
        transport=server.transport(),
        sleep=sleep,
        random=SeededRandom(*random_values),
        monotonic=monotonic or (lambda: 0.0),
        **kwargs,
    )
    return SecHarness(
        client=client,
        server=server,
        log=log,
        cache=resolved_cache,
        clock=clock,
        breaker=breaker,
        limiter=limiter,
        sleeps=sleeps,
        staging=staging,
    )


__all__ = [
    "FIXTURES",
    "JSON_TYPE",
    "SEC_TEST_USER_AGENT",
    "START",
    "CountingBucket",
    "FakeResponse",
    "FakeSecServer",
    "SecHarness",
    "SeededRandom",
    "connect_error",
    "fixture_bytes",
    "fixture_json",
    "fixture_text",
    "make_sec_client",
    "ok",
    "ok_json",
    "raises",
    "status",
    "timeout_error",
]
