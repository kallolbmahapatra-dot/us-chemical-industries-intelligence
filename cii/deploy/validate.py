"""Non-destructive validation of a deployed CII service: ``python -m cii.deploy.validate``.

Two sub-commands, run from two places:

``public --url https://<site>``
    Run from **any** machine. Needs no credential. Checks what a visitor or an attacker can see
    from the internet: certificate, HTTP-to-HTTPS redirect, the UI, security headers, error pages,
    and that the API (and its documentation and internal routes) are not exposed through the UI's
    hostname. With ``--api-url`` it also checks a separately deployed public API: probes, headers,
    CORS refusal of an unknown origin, sanitized errors and, only with ``--probe-rate-limit``,
    that the rate limit answers 429.

``internal``
    Run **inside** the deployed container (the platform's shell, or ``docker exec``), where the
    secrets are in the environment. Checks the start-up configuration review, the database,
    object storage (one ``ListObjectsV2`` read), Qdrant (read-only), the IIT chat service
    (``GET /models``, read-only) and the loopback API. The two checks that spend IIT quota (a short
    chat completion, one synthetic embedding) run only with ``--allow-iit-quota`` /
    ``--allow-iit-embedding-quota``. Worker readiness is the heartbeat file (``--worker-heartbeat``).

Nothing here writes to a production database, bucket or collection, and nothing prints a secret,
header value or response body: results are statuses and fixed tokens. Exit code 0 means no check
failed (warnings allowed; ``--strict`` makes warnings fail), 1 a check failed, 2 a usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import ssl
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

import httpx

from cii.api.security import SECURITY_HEADERS
from cii.config import ConfigurationError, Settings
from cii.deploy.guard import blocking, review_settings
from cii.deploy.pem import materialize_pem_files
from cii.live_checks import run_check
from cii.platform.jobs.heartbeat import check_heartbeat

Status = Literal["pass", "fail", "warn", "skip"]
CERT_WARN_DAYS = 14
_UNKNOWN_ORIGIN = "https://cii-validation.invalid"
_NO_SUCH_PATH = "/cii-validation-no-such-path"
_STACK_TRACE_MARKERS = ("Traceback (most recent call last)", 'File "/', "site-packages")
_UI_EXPECTED_HEADERS = (
    ("strict-transport-security", "HSTS"),
    ("x-content-type-options", "nosniff"),
    ("referrer-policy", "Referrer-Policy"),
)
_API_PATHS_THAT_MUST_NOT_ANSWER_ON_THE_UI_HOST = (
    "/api/v1/health",
    "/health/ready",
    "/api/docs",
    "/api/openapi.json",
    "/api/internal/v1/status",
)


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"check": self.name, "status": self.status, "detail": self.detail}


CertExpiry = Callable[[str, int], datetime]


def tls_expiry(host: str, port: int, *, timeout: float = 10.0) -> datetime:
    """Complete a verified TLS handshake (system trust, hostname checked); return the expiry."""
    context = ssl.create_default_context()
    with (
        socket.create_connection((host, port), timeout=timeout) as raw,
        context.wrap_socket(raw, server_hostname=host) as tls,
    ):
        certificate = tls.getpeercert()
    if not certificate or "notAfter" not in certificate:
        raise ssl.SSLError("no certificate")
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(str(certificate["notAfter"])), UTC)


def _is_json(response: httpx.Response) -> bool:
    return "json" in response.headers.get("content-type", "").lower()


def _safe_get(client: httpx.Client, url: str) -> httpx.Response | str:
    """The response, or a fixed failure token (never an exception text)."""
    try:
        return client.get(url)
    except httpx.TimeoutException:
        return "timeout"
    except httpx.TransportError as exc:
        return f"transport_error:{type(exc).__name__}"


# --------------------------------------------------------------------------------- public checks
def check_certificate(base_url: str, expiry: CertExpiry, *, now: datetime) -> Check:
    parts = urlsplit(base_url)
    if parts.scheme != "https" or not parts.hostname:
        return Check("https_certificate", "fail", "the URL is not an https URL")
    try:
        not_after = expiry(parts.hostname, parts.port or 443)
    except ssl.SSLCertVerificationError:
        return Check("https_certificate", "fail", "certificate chain or hostname verification failed")
    except (ssl.SSLError, OSError):
        return Check("https_certificate", "fail", "TLS handshake failed")
    days = (not_after - now).days
    if days < 0:
        return Check("https_certificate", "fail", "certificate expired")
    if days < CERT_WARN_DAYS:
        return Check("https_certificate", "warn", f"certificate expires in {days} days")
    return Check("https_certificate", "pass", f"valid; expires in {days} days")


def check_http_redirect(base_url: str, client: httpx.Client) -> Check:
    parts = urlsplit(base_url)
    if parts.scheme != "https":
        return Check("http_redirects_to_https", "skip", "not an https URL")
    target = f"http://{parts.netloc}/"
    response = _safe_get(client, target)
    if isinstance(response, str):
        return Check(
            "http_redirects_to_https",
            "warn",
            f"plain-http port did not answer ({response}); a visitor typing http:// gets no redirect",
        )
    location = response.headers.get("location", "")
    if response.status_code in (301, 302, 307, 308) and location.startswith("https://"):
        return Check("http_redirects_to_https", "pass", f"{response.status_code} to https")
    return Check(
        "http_redirects_to_https",
        "fail",
        f"plain http answered {response.status_code} without redirecting to https",
    )


def check_ui(base_url: str, client: httpx.Client) -> list[Check]:
    checks: list[Check] = []
    health = _safe_get(client, f"{base_url}/_stcore/health")
    if isinstance(health, str):
        checks.append(Check("ui_health", "fail", health))
    elif health.status_code == 200 and health.text.strip().lower() == "ok":
        checks.append(Check("ui_health", "pass", "200 ok"))
    else:
        checks.append(Check("ui_health", "fail", f"status {health.status_code}"))
    page = _safe_get(client, f"{base_url}/")
    if isinstance(page, str):
        return [*checks, Check("ui_page", "fail", page)]
    ok = page.status_code == 200 and "text/html" in page.headers.get("content-type", "")
    checks.append(Check("ui_page", "pass" if ok else "fail", f"status {page.status_code}"))
    present = {name.lower() for name in page.headers}
    missing = [label for name, label in _UI_EXPECTED_HEADERS if name not in present]
    framing = "x-frame-options" in present or "frame-ancestors" in page.headers.get(
        "content-security-policy", ""
    )
    if not framing:
        missing.append("clickjacking protection (X-Frame-Options or CSP frame-ancestors)")
    checks.append(
        Check(
            "ui_security_headers",
            "warn" if missing else "pass",
            ("missing: " + ", ".join(missing)) if missing else "present",
        )
    )
    return checks


def check_error_page(base_url: str, client: httpx.Client) -> Check:
    response = _safe_get(client, f"{base_url}{_NO_SUCH_PATH}")
    if isinstance(response, str):
        return Check("error_pages_sanitized", "fail", response)
    if response.status_code >= 500:
        return Check("error_pages_sanitized", "fail", f"status {response.status_code}")
    if any(marker in response.text for marker in _STACK_TRACE_MARKERS):
        return Check("error_pages_sanitized", "fail", "the page contains stack-trace text")
    return Check("error_pages_sanitized", "pass", f"status {response.status_code}, no stack trace")


def check_api_not_exposed_on(base_url: str, client: httpx.Client) -> Check:
    exposed: list[str] = []
    for path in _API_PATHS_THAT_MUST_NOT_ANSWER_ON_THE_UI_HOST:
        response = _safe_get(client, f"{base_url}{path}")
        if not isinstance(response, str) and response.status_code == 200 and _is_json(response):
            exposed.append(path)
    if exposed:
        return Check(
            "api_not_exposed_on_ui_host", "fail", "API answers on the public UI host: " + ", ".join(exposed)
        )
    return Check("api_not_exposed_on_ui_host", "pass", "no API route answers on the UI host")


def check_api(
    api_url: str, client: httpx.Client, *, probe_rate_limit: bool = False
) -> list[Check]:
    checks: list[Check] = []
    live = _safe_get(client, f"{api_url}/health/live")
    checks.append(
        Check("api_live", "pass", "200")
        if not isinstance(live, str) and live.status_code == 200
        else Check("api_live", "fail", live if isinstance(live, str) else f"status {live.status_code}")
    )
    ready = _safe_get(client, f"{api_url}/health/ready")
    if isinstance(ready, str):
        checks.append(Check("api_ready", "fail", ready))
    elif ready.status_code == 200:
        checks.append(Check("api_ready", "pass", "200"))
    elif ready.status_code == 503:
        checks.append(Check("api_ready", "warn", "503: a dependency (the database) is not ready"))
    else:
        checks.append(Check("api_ready", "fail", f"status {ready.status_code}"))

    if not isinstance(live, str):
        present = {name.lower(): value.lower() for name, value in live.headers.items()}
        missing = [name for name, _value in SECURITY_HEADERS if name not in present]
        checks.append(
            Check(
                "api_security_headers",
                "fail" if missing else "pass",
                ("missing: " + ", ".join(missing)) if missing else "all present",
            )
        )
        checks.append(
            Check(
                "api_request_id",
                "pass" if "x-request-id" in present else "fail",
                "X-Request-ID present" if "x-request-id" in present else "X-Request-ID missing",
            )
        )
        leaked = "server" in present and "uvicorn" in present["server"]
        checks.append(
            Check("api_server_banner", "warn" if leaked else "pass", "server banner exposed" if leaked else "not exposed")
        )

    hidden: list[str] = []
    for path in ("/api/docs", "/api/openapi.json", "/api/internal/v1/status"):
        probe = _safe_get(client, f"{api_url}{path}")
        if not isinstance(probe, str) and probe.status_code == 200:
            hidden.append(path)
    checks.append(
        Check(
            "api_docs_and_internal_routes_off",
            "fail" if hidden else "pass",
            ("reachable: " + ", ".join(hidden)) if hidden else "not served",
        )
    )

    try:
        preflight = client.options(
            f"{api_url}/api/v1/capabilities",
            headers={"Origin": _UNKNOWN_ORIGIN, "Access-Control-Request-Method": "GET"},
        )
        allowed = preflight.headers.get("access-control-allow-origin", "")
        granted = allowed in ("*", _UNKNOWN_ORIGIN)
        checks.append(
            Check(
                "api_cors_refuses_unknown_origin",
                "fail" if granted else "pass",
                "an unknown origin was allowed" if granted else "no Access-Control-Allow-Origin granted",
            )
        )
    except httpx.TransportError:
        checks.append(Check("api_cors_refuses_unknown_origin", "fail", "transport error"))

    error = _safe_get(client, f"{api_url}/api/v1/cii-validation-no-such-route")
    if isinstance(error, str):
        checks.append(Check("api_errors_sanitized", "fail", error))
    else:
        clean = _is_json(error) and not any(m in error.text for m in _STACK_TRACE_MARKERS)
        checks.append(
            Check(
                "api_errors_sanitized",
                "pass" if clean and error.status_code < 500 else "fail",
                f"status {error.status_code}, JSON envelope" if clean else "non-JSON or stack-trace text",
            )
        )

    if probe_rate_limit:
        checks.append(_probe_rate_limit(api_url, client))
    else:
        checks.append(Check("api_rate_limit", "skip", "pass --probe-rate-limit to test it"))
    return checks


def _probe_rate_limit(api_url: str, client: httpx.Client, *, ceiling: int = 400) -> Check:
    """Send requests until a 429 (bounded). This briefly rate-limits the machine running the check."""
    url = f"{api_url}/api/v1/capabilities"
    limit: int | None = None
    for sent in range(1, ceiling + 1):
        response = _safe_get(client, url)
        if isinstance(response, str):
            return Check("api_rate_limit", "fail", response)
        if limit is None and response.headers.get("ratelimit-limit", "").isdigit():
            limit = int(response.headers["ratelimit-limit"])
        if response.status_code == 429:
            has_retry = "retry-after" in response.headers
            return Check(
                "api_rate_limit",
                "pass" if has_retry else "fail",
                f"429 after {sent} requests (limit {limit})"
                + ("" if has_retry else "; Retry-After missing"),
            )
        if limit is not None and sent > limit + 20:
            break
    return Check("api_rate_limit", "fail", f"no 429 after {sent} requests (advertised limit {limit})")


def run_public(
    base_url: str,
    *,
    api_url: str | None = None,
    probe_rate_limit: bool = False,
    client: httpx.Client | None = None,
    expiry: CertExpiry = tls_expiry,
    now: datetime | None = None,
) -> list[Check]:
    base = base_url.rstrip("/")
    owned = client is None
    http = client or httpx.Client(timeout=10.0, follow_redirects=False, trust_env=False)
    try:
        checks = [
            check_certificate(base, expiry, now=now or datetime.now(UTC)),
            check_http_redirect(base, http),
            *check_ui(base, http),
            check_error_page(base, http),
        ]
        if api_url is None:
            checks.append(check_api_not_exposed_on(base, http))
        else:
            checks.append(
                Check("api_not_exposed_on_ui_host", "skip", "the API is deployed separately")
            )
        if api_url is not None:
            checks.extend(check_api(api_url.rstrip("/"), http, probe_rate_limit=probe_rate_limit))
        return checks
    finally:
        if owned:
            http.close()


# -------------------------------------------------------------------------------- internal checks
def _from_live(check: str, name: str, settings: Settings) -> Check:
    result = run_check(check, settings)
    mapping: dict[str, Status] = {"pass": "pass", "fail": "fail", "skipped": "skip"}
    status = mapping.get(str(result["status"]), "fail")
    details = result.get("details", {})
    keys = ("code", "failure", "reason", "message", "retryable")
    detail = ", ".join(f"{k}={details[k]}" for k in keys if details.get(k) is not None)
    return Check(name, status, detail or "ok")


def check_object_store(settings: Settings) -> Check:
    """One read-only ``ListObjectsV2`` through the application's own adapter."""
    from cii.app_services.providers import build_object_store
    from cii.contracts.errors import CIIError

    built = build_object_store(settings)
    if built is None:
        missing = ", ".join(settings.missing_object_store_requirements())
        return Check("object_store", "skip", f"not configured; missing: {missing}")
    store, target = built
    try:
        next(iter(store.iter_keys("")), None)
    except CIIError as exc:
        return Check("object_store", "fail", f"code={exc.code.value}, failure={exc.details.get('failure')}")
    finally:
        close = getattr(store, "close", None)
        if callable(close):
            close()
    return Check("object_store", "pass", f"{target.provider} bucket answers a read-only listing")


def check_local_api(base: str, client: httpx.Client) -> Check:
    response = _safe_get(client, f"{base}/health/ready")
    if isinstance(response, str):
        return Check("api_local_ready", "fail", response)
    return Check(
        "api_local_ready",
        "pass" if response.status_code == 200 else "fail",
        f"status {response.status_code}",
    )


_PROBE_VISITOR_A = "198.51.100.201"  # TEST-NET-2 (RFC 5737): documentation addresses, never a real visitor
_PROBE_VISITOR_B = "198.51.100.202"
_PROBE_CEILING = 500


def check_visitor_limits(settings: Settings, env: Mapping[str, str], base: str, client: httpx.Client) -> Check:
    """Prove that two visitor addresses have separate rate-limit buckets (needs the API's trusted hop).

    Sends at most ``requests_per_minute + 5`` cheap GETs for one synthetic address, expects a 429 with
    ``Retry-After``, then one GET for a second synthetic address that must still succeed. Both addresses
    are reserved documentation addresses, so no real visitor's bucket is touched; the synthetic window
    expires within a minute.
    """
    ui_hops = env.get("CII_UI_TRUSTED_PROXY_HOPS", "0").strip() not in ("", "0")
    api_hops = settings.api_trusted_proxy_hops or (1 if ui_hops else 0)
    if api_hops < 1:
        return Check(
            "visitor_limits",
            "fail",
            "the API trusts no proxy hop, so all visitors share one limit (set CII_UI_TRUSTED_PROXY_HOPS)",
        )
    limit = settings.api_requests_per_minute
    if limit > _PROBE_CEILING:
        return Check("visitor_limits", "skip", f"limit {limit} is above the probe ceiling {_PROBE_CEILING}")
    url = f"{base}/api/v1/capabilities"
    for sent in range(1, limit + 6):
        response = _safe_get_with(client, url, _PROBE_VISITOR_A)
        if isinstance(response, str):
            return Check("visitor_limits", "fail", response)
        if response.status_code == 429:
            if "retry-after" not in response.headers:
                return Check("visitor_limits", "fail", "429 without Retry-After")
            other = _safe_get_with(client, url, _PROBE_VISITOR_B)
            if isinstance(other, str) or other.status_code != 200:
                return Check("visitor_limits", "fail", "a second visitor was limited with the first")
            return Check("visitor_limits", "pass", f"visitor A limited after {sent} requests; visitor B unaffected")
    return Check("visitor_limits", "fail", f"no 429 after {limit + 5} requests (limit {limit})")


def _safe_get_with(client: httpx.Client, url: str, visitor: str) -> httpx.Response | str:
    try:
        return client.get(url, headers={"X-Forwarded-For": visitor})
    except httpx.TimeoutException:
        return "timeout"
    except httpx.TransportError as exc:
        return f"transport_error:{type(exc).__name__}"


def run_internal(
    env: Mapping[str, str],
    *,
    allow_iit_quota: bool = False,
    allow_iit_embedding_quota: bool = False,
    worker_heartbeat: str | None = None,
    api_base: str = "http://127.0.0.1:8000",
    probe_visitor_limits: bool = False,
    client: httpx.Client | None = None,
) -> list[Check]:
    environment = dict(env)
    environment.update(materialize_pem_files(environment))
    try:
        settings = Settings.from_env(environment)
    except ConfigurationError as exc:
        return [Check("configuration", "fail", str(exc))]
    findings = review_settings(settings, environment, role="web")
    errors = blocking(findings) if settings.environment == "production" else []
    warnings = [f for f in findings if f.severity == "warning"]
    checks = [
        Check(
            "configuration",
            "fail" if errors else ("warn" if warnings else "pass"),
            "; ".join(f.code for f in (errors or warnings)) or "no findings",
        ),
        _from_live("postgres", "database", settings),
        check_object_store(settings),
        _from_live("qdrant", "qdrant", settings),
        _from_live("iit-models", "iit_chat_models", settings),
    ]
    if allow_iit_embedding_quota:
        checks.append(_from_live("iit-embeddings", "iit_embeddings", settings))
    else:
        checks.append(Check("iit_embeddings", "skip", "sends one synthetic embedding; pass --allow-iit-embedding-quota"))
    if allow_iit_quota:
        checks.append(_from_live("iit-chat", "iit_chat_completion", settings))
    else:
        checks.append(Check("iit_chat_completion", "skip", "uses chat quota; pass --allow-iit-quota"))
    owned = client is None
    http = client or httpx.Client(timeout=5.0, follow_redirects=False, trust_env=False)
    try:
        checks.append(check_local_api(api_base, http))
        if probe_visitor_limits:
            checks.append(check_visitor_limits(settings, environment, api_base, http))
        else:
            checks.append(
                Check("visitor_limits", "skip", "sends up to limit+5 requests; pass --probe-visitor-limits")
            )
    finally:
        if owned:
            http.close()
    if worker_heartbeat:
        from pathlib import Path

        ok, reason = check_heartbeat(Path(worker_heartbeat))
        checks.append(Check("worker_heartbeat", "pass" if ok else "fail", reason))
    else:
        checks.append(
            Check(
                "worker_heartbeat",
                "skip",
                "run inside the worker container with --worker-heartbeat <file>, or "
                "'python -m cii.deploy.healthcheck worker'",
            )
        )
    return checks


# ----------------------------------------------------------------------------------------- CLI
def summarize(checks: Sequence[Check], *, strict: bool = False) -> tuple[dict[str, object], int]:
    failed = [c for c in checks if c.status == "fail" or (strict and c.status == "warn")]
    counts = {status: sum(1 for c in checks if c.status == status) for status in ("pass", "warn", "fail", "skip")}
    report = {"ok": not failed, "counts": counts, "checks": [c.as_dict() for c in checks]}
    return report, 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m cii.deploy.validate", description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    sub = parser.add_subparsers(dest="command", required=True)
    public = sub.add_parser("public", help="checks from the internet side; needs no credential")
    public.add_argument("--url", required=True, help="the public https URL of the web service")
    public.add_argument("--api-url", help="only when the API is deployed as its own public service")
    public.add_argument("--probe-rate-limit", action="store_true", help="send requests until a 429 (needs --api-url)")
    internal = sub.add_parser("internal", help="checks from inside the container, with its environment")
    internal.add_argument("--allow-iit-quota", action="store_true")
    internal.add_argument("--allow-iit-embedding-quota", action="store_true")
    internal.add_argument("--worker-heartbeat", help="heartbeat file of the worker (worker container)")
    internal.add_argument("--api-base", default="http://127.0.0.1:8000")
    internal.add_argument(
        "--probe-visitor-limits",
        action="store_true",
        help="prove two visitor addresses have separate rate-limit buckets (synthetic addresses)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "public":
        if args.probe_rate_limit and not args.api_url:
            print(json.dumps({"error": "--probe-rate-limit needs --api-url"}))
            return 2
        checks = run_public(args.url, api_url=args.api_url, probe_rate_limit=args.probe_rate_limit)
    else:
        checks = run_internal(
            os.environ,
            allow_iit_quota=args.allow_iit_quota,
            allow_iit_embedding_quota=args.allow_iit_embedding_quota,
            worker_heartbeat=args.worker_heartbeat,
            api_base=args.api_base,
            probe_visitor_limits=args.probe_visitor_limits,
        )
    report, code = summarize(checks, strict=args.strict)
    print(json.dumps(report, indent=2))
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
