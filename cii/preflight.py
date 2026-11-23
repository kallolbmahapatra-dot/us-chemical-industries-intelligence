"""Read-only provider and SEC preflight checks for CII M1.

The checks make bounded HTTPS requests, verify TLS, and return sanitized results.
They never print request headers, credentials, response bodies, or raw exceptions.
"""

from __future__ import annotations

import json
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

from cii.config import Settings


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: str
    detail: str


Opener = Callable[..., Any]


def _http_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: int = 10,
    ssl_context: ssl.SSLContext | None = None,
    opener: Opener = urllib.request.urlopen,
) -> tuple[int, dict[str, Any] | None]:
    """Perform one bounded JSON request; never return response text in exceptions."""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers=headers or {},
        method=method,
    )
    try:
        with opener(request, timeout=timeout, context=ssl_context) as response:
            status = int(response.status)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
        # Do not include exception text: URL errors can contain sensitive endpoint data.
        kind = type(exc).__name__
        raise RuntimeError(f"transport error ({kind})") from None

    if not raw:
        return status, None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status, None
    return status, parsed if isinstance(parsed, dict) else None


def _result(name: str, status: str, detail: str) -> CheckResult:
    return CheckResult(name=name, status=status, detail=detail)


def check_iit_chat(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> list[CheckResult]:
    results: list[CheckResult] = []
    missing = settings.missing_iit_requirements()
    if missing:
        return [_result(
            "iit_chat",
            "skipped",
            "Missing required local settings: " + ", ".join(missing),
        )]

    try:
        context = ssl.create_default_context(cafile=settings.iit_ca_bundle_path)
    except (OSError, ssl.SSLError):
        return [_result("iit_chat", "fail", "Configured IIT CA bundle could not be loaded")]

    headers = {"Authorization": f"Bearer {settings.iit_api_key}"}
    try:
        status, payload = _http_json(
            f"{settings.iit_base_url}/models",
            headers=headers,
            timeout=settings.preflight_timeout_seconds,
            ssl_context=context,
            opener=opener,
        )
    except RuntimeError as exc:
        return [_result("iit_chat", "fail", f"IIT model endpoint unavailable: {exc}")]

    if status != 200 or payload is None:
        return [_result("iit_chat", "fail", f"IIT model endpoint returned HTTP {status} or invalid JSON")]

    models = payload.get("data", [])
    model_ids = {
        item.get("id")
        for item in models
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    } if isinstance(models, list) else set()

    if settings.iit_model not in model_ids:
        results.append(_result(
            "iit_chat",
            "fail",
            "IIT endpoint reachable, but configured model ID was not listed",
        ))
    else:
        results.append(_result(
            "iit_chat",
            "pass",
            "Authenticated HTTPS model-list check passed; configured model is listed",
        ))
    results.append(_result(
        "iit_tls",
        "pass",
        "TLS certificate verification enabled with the configured CA bundle",
    ))
    return results


def _qdrant_collection_check(
    settings: Settings,
    *,
    opener: Opener,
) -> CheckResult:
    if not settings.qdrant_url or not settings.qdrant_api_key:
        return _result("qdrant_collection", "skipped", "Qdrant URL or API key is not configured")

    collection = quote(settings.qdrant_collection, safe="")
    try:
        status, payload = _http_json(
            f"{settings.qdrant_url}/collections/{collection}",
            headers={"api-key": settings.qdrant_api_key},
            timeout=settings.preflight_timeout_seconds,
            opener=opener,
        )
    except RuntimeError as exc:
        if str(exc) == "HTTP 404":
            return _result(
                "qdrant_collection",
                "warn",
                "Configured collection does not exist yet; create it through the approved migration/setup step",
            )
        return _result("qdrant_collection", "fail", f"Qdrant collection check failed: {exc}")

    if status != 200 or payload is None:
        return _result("qdrant_collection", "fail", f"Qdrant collection endpoint returned HTTP {status} or invalid JSON")

    result = payload.get("result", {})
    config = result.get("config", {}) if isinstance(result, dict) else {}
    params = config.get("params", {}) if isinstance(config, dict) else {}
    vectors = params.get("vectors", {}) if isinstance(params, dict) else {}
    vector = vectors.get(settings.qdrant_dense_vector_name) if isinstance(vectors, dict) else None

    if not isinstance(vector, dict):
        return _result(
            "qdrant_collection",
            "fail",
            "Collection exists but configured named dense vector is missing or uses an unexpected schema",
        )
    if vector.get("size") != settings.qdrant_dense_dimensions:
        return _result(
            "qdrant_collection",
            "fail",
            "Collection dense-vector dimension does not match configured model dimension",
        )

    payload_schema = result.get("payload_schema", {}) if isinstance(result, dict) else {}
    lexical_text_index = (
        payload_schema.get("lexical_text")
        if isinstance(payload_schema, dict)
        else None
    )
    if (
        settings.qdrant_lexical_mode == "qdrant_fulltext_bm25"
        and not isinstance(lexical_text_index, dict)
    ):
        return _result(
            "qdrant_collection",
            "warn",
            "Dense vector schema matches; lexical_text full-text index is not confirmed",
        )
    return _result(
        "qdrant_collection",
        "pass",
        "Authenticated collection check passed; named dense vector dimension matches",
    )


def check_qdrant(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> list[CheckResult]:
    if not settings.qdrant_url or not settings.qdrant_api_key:
        return [_result(
            "qdrant",
            "skipped",
            "Missing required local settings: " + ", ".join(settings.missing_qdrant_requirements()),
        )]

    try:
        status, payload = _http_json(
            f"{settings.qdrant_url}/collections",
            headers={"api-key": settings.qdrant_api_key},
            timeout=settings.preflight_timeout_seconds,
            opener=opener,
        )
    except RuntimeError as exc:
        return [_result("qdrant_api", "fail", f"Qdrant API unavailable: {exc}")]

    if status != 200 or payload is None or payload.get("status") != "ok":
        return [_result("qdrant_api", "fail", f"Qdrant collections endpoint returned HTTP {status} or an unexpected response")]

    results = [_result(
        "qdrant_api",
        "pass",
        "Authenticated HTTPS collections request passed",
    )]
    results.append(_qdrant_collection_check(settings, opener=opener))
    return results


def check_sec(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> list[CheckResult]:
    headers = {
        "User-Agent": settings.sec_user_agent,
        "Accept": "application/json",
    }
    targets = (
        ("sec_website", "https://www.sec.gov/"),
        (
            "sec_submissions",
            "https://data.sec.gov/submissions/CIK0000320193.json",
        ),
    )
    results: list[CheckResult] = []
    for name, url in targets:
        try:
            status, payload = _http_json(
                url,
                headers=headers,
                timeout=settings.preflight_timeout_seconds,
                opener=opener,
            )
        except RuntimeError as exc:
            results.append(_result(name, "fail", f"SEC endpoint unavailable: {exc}"))
            continue

        valid = status == 200 and (name == "sec_website" or payload is not None)
        results.append(_result(
            name,
            "pass" if valid else "fail",
            "HTTP 200 with configured SEC User-Agent" if valid else f"SEC endpoint returned HTTP {status} or invalid JSON",
        ))
    return results


def run_preflight(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> dict[str, Any]:
    """Run all checks; missing optional provider credentials are reported as skipped."""
    checks = (
        check_iit_chat(settings, opener=opener)
        + check_qdrant(settings, opener=opener)
        + check_sec(settings, opener=opener)
    )
    return {
        "schema_version": "1.0",
        "environment": settings.environment,
        "checks": [asdict(check) for check in checks],
        "summary": {
            "pass": sum(check.status == "pass" for check in checks),
            "warn": sum(check.status == "warn" for check in checks),
            "fail": sum(check.status == "fail" for check in checks),
            "skipped": sum(check.status == "skipped" for check in checks),
        },
    }


def main() -> int:
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        print(json.dumps({
            "schema_version": "1.0",
            "error": str(exc),
        }, indent=2))
        return 2

    report = run_preflight(settings)
    print(json.dumps(report, indent=2))
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
