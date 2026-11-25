"""The committed OpenAPI contract equals the routes, and covers every required endpoint."""

from __future__ import annotations

import json

from cii.api.openapi import DEFAULT_PATH, main, render
from tests.helpers import REPO_ROOT

CONTRACT = REPO_ROOT / DEFAULT_PATH

# The endpoints the phase brief requires, plus those the backend adds (sessions, advisory,
# status, metrics, refresh, history). Removing one is a breaking change.
REQUIRED = {
    ("get", "/health/live"),
    ("get", "/health/ready"),
    ("get", "/api/internal/v1/issuers"),
    ("get", "/api/internal/v1/issuers/{cik}"),
    ("get", "/api/internal/v1/issuers/{cik}/availability"),
    ("get", "/api/internal/v1/issuers/{cik}/filings"),
    ("get", "/api/internal/v1/issuers/{cik}/financials"),
    ("post", "/api/internal/v1/research"),
    ("get", "/api/internal/v1/research/{query_run_id}"),
    ("get", "/api/internal/v1/research/{query_run_id}/events"),
    ("post", "/api/internal/v1/financial-analysis"),
    ("post", "/api/internal/v1/compare"),
    ("get", "/api/internal/v1/jobs"),
    ("get", "/api/internal/v1/jobs/{job_id}"),
}
ADDED = {
    ("get", "/api/internal/v1/advisory"),
    ("post", "/api/internal/v1/sessions"),
    ("get", "/api/internal/v1/sessions/current"),
    ("delete", "/api/internal/v1/sessions/current"),
    ("put", "/api/internal/v1/sessions/current/selection"),
    ("get", "/api/internal/v1/status"),
    ("get", "/api/internal/v1/metrics"),
    ("post", "/api/internal/v1/issuers/{cik}/refresh"),
    ("get", "/api/internal/v1/research"),
}
SESSION_PROTECTED = {
    ("post", "/api/internal/v1/research"),
    ("get", "/api/internal/v1/research"),
    ("get", "/api/internal/v1/research/{query_run_id}"),
    ("get", "/api/internal/v1/research/{query_run_id}/events"),
    ("post", "/api/internal/v1/financial-analysis"),
    ("post", "/api/internal/v1/compare"),
    ("get", "/api/internal/v1/jobs"),
    ("get", "/api/internal/v1/jobs/{job_id}"),
    ("post", "/api/internal/v1/issuers/{cik}/refresh"),
    ("get", "/api/internal/v1/sessions/current"),
    ("delete", "/api/internal/v1/sessions/current"),
    ("put", "/api/internal/v1/sessions/current/selection"),
}

HOW_TO_FIX = (
    "The HTTP API changed. Regenerate with `uv run python -m cii.api.openapi`, review the diff, "
    "and agree the change with the UI before merging."
)


def _operations() -> set[tuple[str, str]]:
    document = json.loads(CONTRACT.read_text(encoding="utf-8"))
    return {(method, path) for path, ops in document["paths"].items() for method in ops}


def test_the_committed_contract_equals_the_routes() -> None:
    assert CONTRACT.read_text(encoding="utf-8") == render(), HOW_TO_FIX


def test_every_required_and_added_endpoint_is_present_and_nothing_else() -> None:
    assert _operations() == REQUIRED | ADDED


def test_session_protected_operations_declare_the_session_header() -> None:
    document = json.loads(CONTRACT.read_text(encoding="utf-8"))
    for method, path in REQUIRED | ADDED:
        operation = document["paths"][path][method]
        declared = any("VisitorSession" in entry for entry in operation.get("security", []))
        assert declared is ((method, path) in SESSION_PROTECTED), (method, path)


def test_error_responses_document_the_single_envelope() -> None:
    document = json.loads(CONTRACT.read_text(encoding="utf-8"))
    envelope = document["components"]["schemas"]["ErrorEnvelope"]
    assert envelope["required"] == ["error"]
    research = document["paths"]["/api/internal/v1/research"]["post"]["responses"]
    assert research["429"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ErrorEnvelope"
    )


def test_no_administrative_operation_is_exposed() -> None:
    for _method, path in _operations():
        assert not any(word in path for word in ("admin", "ingest", "discovery", "migrate"))


def test_decimal_values_are_strings_in_the_contract() -> None:
    document = json.loads(CONTRACT.read_text(encoding="utf-8"))
    value = document["components"]["schemas"]["CalculationResult"]["properties"]["value"]
    types = {option.get("type") for option in value.get("anyOf", [value])}
    assert "number" not in types or "string" in types


def test_the_exporter_check_mode(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert main([]) == 0 and main(["--check"]) == 0
    (tmp_path / DEFAULT_PATH).write_text("{}\n", encoding="utf-8")
    assert main(["--check"]) == 1
