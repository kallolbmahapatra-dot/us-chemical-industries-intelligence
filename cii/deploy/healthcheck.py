"""Container health probe: ``python -m cii.deploy.healthcheck {web|api|ui|worker}``.

Standard library only, so it starts fast and works in the minimal image. It probes the loopback
interface of its own container, makes no outbound call, and prints one JSON line made of fixed
tokens (never a response body, header or URL with credentials). Exit code 0 means healthy.

* ``web``    the public UI process *and* the loopback API process both answer;
* ``api``    the API answers ``/health/live``;
* ``ui``     the Streamlit server answers ``/_stcore/health``;
* ``worker`` the worker's heartbeat file is fresh (``cii.platform.jobs.heartbeat``).

Liveness only. Whether the database and providers are usable is the readiness probe
(``/health/ready``) and ``python -m cii.deploy.validate``; a database outage must not make an
orchestrator restart a healthy process.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from cii.platform.jobs.heartbeat import HEARTBEAT_VARIABLE, check_heartbeat

DEFAULT_UI_PORT = 8501
DEFAULT_API_PORT = 8000
DEFAULT_HEARTBEAT_FILE = "/tmp/cii-worker.heartbeat"  # a container-private liveness file
TIMEOUT_SECONDS = 3.0

Opener = Callable[..., Any]


def _port(env: Mapping[str, str], names: Sequence[str], default: int) -> int:
    for name in names:
        raw = env.get(name, "").strip()
        if raw.isdigit() and 0 < int(raw) < 65536:
            return int(raw)
    return default


def _get(url: str, *, opener: Opener) -> tuple[int, bytes]:
    request = urllib.request.Request(url, method="GET")
    with opener(request, timeout=TIMEOUT_SECONDS) as response:
        return int(response.status), bytes(response.read(256))


def _default_opener(request: urllib.request.Request, *, timeout: float) -> Any:
    # No ambient proxy and no redirects: this probe only ever talks to its own container.
    handler = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return handler.open(request, timeout=timeout)


def probe_http(url: str, *, expect_body: bytes | None = None, opener: Opener) -> str:
    """``"ok"`` or a fixed failure token."""
    try:
        status, body = _get(url, opener=opener)
    except urllib.error.HTTPError:
        return "http_error"
    except (urllib.error.URLError, TimeoutError, OSError):
        return "unreachable"
    if status != 200:
        return "http_status"
    if expect_body is not None and expect_body not in body:
        return "unexpected_body"
    return "ok"


def run_checks(
    role: str, env: Mapping[str, str], *, opener: Opener = _default_opener
) -> dict[str, str]:
    ui_port = _port(env, ("CII_UI_PORT", "PORT"), DEFAULT_UI_PORT)
    # In the web container the platform's PORT belongs to the public UI; a standalone API takes it.
    api_names = ("CII_API_PORT",) if role == "web" else ("CII_API_PORT", "PORT")
    api_port = _port(env, api_names, DEFAULT_API_PORT)
    results: dict[str, str] = {}
    if role in ("web", "ui"):
        results["ui"] = probe_http(
            f"http://127.0.0.1:{ui_port}/_stcore/health", expect_body=b"ok", opener=opener
        )
    if role in ("web", "api"):
        results["api"] = probe_http(f"http://127.0.0.1:{api_port}/health/live", opener=opener)
    if role == "worker":
        path = Path(env.get(HEARTBEAT_VARIABLE, "").strip() or DEFAULT_HEARTBEAT_FILE)
        _ok, reason = check_heartbeat(path)
        results["worker"] = "ok" if _ok else reason
    return results


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1 or args[0] not in {"web", "api", "ui", "worker"}:
        print(json.dumps({"error": "usage: healthcheck {web|api|ui|worker}"}))
        return 2
    results = run_checks(args[0], os.environ)
    healthy = all(value == "ok" for value in results.values())
    print(json.dumps({"healthy": healthy, "checks": results}))
    return 0 if healthy else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
