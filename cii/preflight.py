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

# Keep this list aligned with the minimum supported query/filter contract in
# qdrant-dev-collection-spec.v1.0.1.md. Avoid indexing fields not used in filters.
_REQUIRED_KEYWORD_INDEXES = (
    "chunk_id",
    "cik",
    "accession_number",
    "form",
    "section",
    "document_status",
)
_REQUIRED_DATETIME_INDEXES = ("filing_date",)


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
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with opener(request, timeout=timeout, context=ssl_context) as response:
            status = int(response.status)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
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


def _index_params(index: Any) -> dict[str, Any]:
    """Normalize Qdrant's payload-schema params across REST serialization forms."""
    if not isinstance(index, dict):
        return {}
    params = index.get("params", {})
    if not isinstance(params, dict):
        return {}
    # Qdrant serializes the typed TextIndexParams as a tagged 'text' object in
    # some API/client versions; tolerate the direct form as well.
    text_params = params.get("text")
    if isinstance(text_params, dict):
        return text_params
    return params


def _bm25_enabled(value: Any) -> bool:
    if value is True or value == "bm25":
        return True
    return isinstance(value, dict) and value.get("type", "").lower() == "bm25"


def _qdrant_schema_issues(
    result: dict[str, Any],
    settings: Settings,
) -> tuple[list[str], list[str]]:
    """Return (failures, warnings) for the configured collection's read-back schema."""
    failures: list[str] = []
    warnings: list[str] = []
    config = result.get("config", {})
    params = config.get("params", {}) if isinstance(config, dict) else {}
    vectors = params.get("vectors", {}) if isinstance(params, dict) else {}
    vector = (
        vectors.get(settings.qdrant_dense_vector_name)
        if isinstance(vectors, dict)
        else None
    )

    if not isinstance(vector, dict):
        failures.append("configured named dense vector is missing or has an unexpected schema")
    else:
        if vector.get("size") != settings.qdrant_dense_dimensions:
            failures.append("dense-vector dimension does not match configured model dimension")
        if str(vector.get("distance", "")).lower() != "cosine":
            failures.append("dense-vector distance must be Cosine")

    payload_schema = result.get("payload_schema", {})
    if not isinstance(payload_schema, dict):
        failures.append("collection payload schema is missing or invalid")
        return failures, warnings

    lexical_index = payload_schema.get("lexical_text")
    if not isinstance(lexical_index, dict):
        failures.append("required lexical_text full-text index is missing")
    elif lexical_index.get("data_type") != "text":
        failures.append("lexical_text index must have data_type text")
    else:
        text_params = _index_params(lexical_index)
        if text_params.get("tokenizer") != "word":
            failures.append("lexical_text tokenizer must be word")
        if text_params.get("lowercase") is not True:
            failures.append("lexical_text lowercase normalization must be enabled")
        if text_params.get("phrase_matching") is not True:
            failures.append("lexical_text phrase matching must be enabled")
        if not _bm25_enabled(text_params.get("scoring")):
            failures.append("lexical_text BM25 scoring is not enabled")

    for field in _REQUIRED_KEYWORD_INDEXES:
        entry = payload_schema.get(field)
        if not isinstance(entry, dict):
            failures.append(f"required keyword index is missing: {field}")
        elif entry.get("data_type") != "keyword":
            failures.append(f"payload index {field} must have data_type keyword")

    for field in _REQUIRED_DATETIME_INDEXES:
        entry = payload_schema.get(field)
        if not isinstance(entry, dict):
            failures.append(f"required datetime index is missing: {field}")
        elif entry.get("data_type") != "datetime":
            failures.append(f"payload index {field} must have data_type datetime")

    report_period_index = payload_schema.get("report_period_end")
    if report_period_index is not None and (
        not isinstance(report_period_index, dict)
        or report_period_index.get("data_type") != "datetime"
    ):
        warnings.append("optional report_period_end index exists with an unexpected type")
    elif report_period_index is None:
        warnings.append("optional report_period_end datetime index is not present")

    return failures, warnings


def check_iit_chat(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> list[CheckResult]:
    missing = settings.missing_iit_requirements()
    if missing:
        return [_result("iit_chat", "skipped", "Missing required local settings: " + ", ".join(missing))]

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
        return [_result("iit_chat", "fail", "IIT endpoint reachable, but configured model ID was not listed")]
    return [
        _result("iit_chat", "pass", "Authenticated HTTPS model-list check passed; configured model is listed"),
        _result("iit_tls", "pass", "TLS certificate verification enabled with the configured CA bundle"),
    ]


def _qdrant_collection_check(settings: Settings, *, opener: Opener) -> CheckResult:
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
            return _result("qdrant_collection", "warn", "Configured collection does not exist yet; create it only through the approved setup step")
        return _result("qdrant_collection", "fail", f"Qdrant collection check failed: {exc}")

    if status != 200 or payload is None:
        return _result("qdrant_collection", "fail", f"Qdrant collection endpoint returned HTTP {status} or invalid JSON")
    result = payload.get("result", {})
    if not isinstance(result, dict):
        return _result("qdrant_collection", "fail", "Qdrant collection response has an invalid result object")

    failures, warnings = _qdrant_schema_issues(result, settings)
    if failures:
        return _result("qdrant_collection", "fail", "Collection schema invalid: " + "; ".join(failures))
    if warnings:
        return _result("qdrant_collection", "warn", "Required schema matches; " + "; ".join(warnings))
    return _result(
        "qdrant_collection",
        "pass",
        "Dense vector, BM25 text index and required metadata indexes match the configured contract",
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
    return [
        _result("qdrant_api", "pass", "Authenticated HTTPS collections request passed"),
        _qdrant_collection_check(settings, opener=opener),
    ]


def check_sec(settings: Settings, *, opener: Opener = urllib.request.urlopen) -> list[CheckResult]:
    headers = {"User-Agent": settings.sec_user_agent, "Accept": "application/json"}
    targets = (
        ("sec_website", "https://www.sec.gov/"),
        ("sec_submissions", "https://data.sec.gov/submissions/CIK0000320193.json"),
    )
    results: list[CheckResult] = []
    for name, url in targets:
        try:
            status, payload = _http_json(url, headers=headers, timeout=settings.preflight_timeout_seconds, opener=opener)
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
    checks = check_iit_chat(settings, opener=opener) + check_qdrant(settings, opener=opener) + check_sec(settings, opener=opener)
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
        print(json.dumps({"schema_version": "1.0", "error": str(exc)}, indent=2))
        return 2
    report = run_preflight(settings)
    print(json.dumps(report, indent=2))
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
