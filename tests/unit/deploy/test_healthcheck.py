"""Container health probes: loopback only, fixed tokens, no content echoed."""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from typing import Any, Self

import pytest

from cii.deploy import healthcheck
from cii.deploy.healthcheck import main, probe_http, run_checks


class _Response(io.BytesIO):
    def __init__(self, status: int, body: bytes) -> None:
        super().__init__(body)
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _opener(routes: dict[str, Any]):
    def opener(request: Any, timeout: float) -> _Response:
        outcome = routes[request.full_url]
        if isinstance(outcome, Exception):
            raise outcome
        return _Response(*outcome)

    return opener


def test_web_is_healthy_only_when_ui_and_api_both_answer() -> None:
    routes = {
        "http://127.0.0.1:10000/_stcore/health": (200, b"ok"),
        "http://127.0.0.1:8000/health/live": (200, b'{"status":"ok"}'),
    }
    assert run_checks("web", {"PORT": "10000"}, opener=_opener(routes)) == {"ui": "ok", "api": "ok"}
    routes["http://127.0.0.1:8000/health/live"] = urllib.error.URLError("refused")
    assert run_checks("web", {"PORT": "10000"}, opener=_opener(routes))["api"] == "unreachable"


def test_failure_tokens_are_fixed_and_never_include_the_body() -> None:
    url = "http://127.0.0.1:8501/_stcore/health"
    assert probe_http(url, expect_body=b"ok", opener=_opener({url: (200, b"SECRET-DETAIL")})) == "unexpected_body"
    assert probe_http(url, opener=_opener({url: (503, b"SECRET-DETAIL")})) == "http_status"
    error = urllib.error.HTTPError(url, 500, "SECRET-DETAIL", {}, None)  # type: ignore[arg-type]
    assert probe_http(url, opener=_opener({url: error})) == "http_error"
    assert probe_http(url, opener=_opener({url: TimeoutError("SECRET-DETAIL")})) == "unreachable"


def test_a_standalone_api_listens_on_the_platform_port_but_in_web_the_port_is_the_uis() -> None:
    routes = {"http://127.0.0.1:9000/health/live": (200, b"{}")}
    assert run_checks("api", {"PORT": "9000"}, opener=_opener(routes)) == {"api": "ok"}
    web = {"http://127.0.0.1:9000/_stcore/health": (200, b"ok"), "http://127.0.0.1:8000/health/live": (200, b"{}")}
    assert run_checks("web", {"PORT": "9000"}, opener=_opener(web)) == {"ui": "ok", "api": "ok"}


def test_worker_health_is_the_heartbeat_file(tmp_path: Path) -> None:
    heartbeat = tmp_path / "hb"
    env = {"CII_WORKER_HEARTBEAT_FILE": str(heartbeat)}
    assert run_checks("worker", env) == {"worker": "heartbeat_missing"}
    import time

    heartbeat.write_text(f"{time.time():.0f}\n", encoding="ascii")
    assert run_checks("worker", env) == {"worker": "ok"}
    heartbeat.write_text(f"{time.time() - 1000:.0f}\n", encoding="ascii")
    assert run_checks("worker", env) == {"worker": "heartbeat_stale"}


def test_main_prints_one_json_line_and_sets_the_exit_code(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("CII_WORKER_HEARTBEAT_FILE", str(tmp_path / "absent"))
    assert main(["worker"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out == {"healthy": False, "checks": {"worker": "heartbeat_missing"}}
    assert main(["nonsense"]) == 2
    assert healthcheck.DEFAULT_HEARTBEAT_FILE.startswith("/tmp/")
