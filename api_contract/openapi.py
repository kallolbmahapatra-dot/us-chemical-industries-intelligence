"""Builds the OpenAPI 3.1 document for API v1 from the route table and the pydantic models.

``tools/export_openapi.py`` writes the result to ``docs/api/cii-api-v1.yaml``. A test regenerates it and fails when
the committed file differs, so the documentation, the typed client and the mock backend cannot drift apart.
Responses are documented in *serialization* mode (a server MUST send every declared field, using null where a
value is absent); requests in *validation* mode.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from .models import ErrorEnvelope
from .models.common import RequestModel
from .routes import API_VERSION, BASE_PATH, OPERATIONS, SESSION_HEADER, Operation

DESCRIPTION = """\
HTTP/JSON contract between the CII Streamlit UI and the CII backend.

**Status: APPROVED BASELINE under ADR-0018** (v1.0.0 accepted by the owner; v1.1.0 adds only the ADR-0018 session
amendment, the documented HTTP 422 validation responses and the optional `Capabilities.max_selected_issuers`;
v1.2.0 the enforced selection and comparison caps, `ServiceLimits.queries_per_hour` and
`Capabilities.conversation_context`; v1.3.0 the optional `AnswerBlock.calculation_ids`, every calculation a statement
that compares issuers or metrics cites). The
UI-proposed route set, schemas, success and error envelopes, provenance metadata and typed research-answer shape are
canonical for public API v1. The models and route table live in the neutral `api_contract` package, which both the
UI client and the backend router (`cii.api.public_v1`) import; this file is generated from it by
`python tools/export_openapi.py`.

Rules the contract encodes:

* **Envelope.** Every success is `{"meta": ResponseMeta, "data": ...}`. `meta.provenance` is `live`, `cached`
  or `demo_fixture`; the UI shows it on every page. A value that is unknown is `unavailable`, never zero.
* **No UI arithmetic.** Money, ratios, growth and margins are computed by the backend's deterministic finance
  engine and sent as decimal *strings*. Percent values are percentage points ("24.31" = 24.31 %). Every computed
  value carries the filing it came from; a value that cannot be computed is `null` with a reason.
* **Evidence classes.** A research answer is a list of typed blocks: `fact` (supported by cited filing text),
  `calculation` (a deterministic result), `interpretation` (model-generated), `missing_evidence` and
  `contradiction`. A `fact` block without a resolvable citation is displayed as unverified.
* **Anonymous access (ADR-0017 D-01, ADR-0018).** No login. A visitor creates an anonymous session, accepts the
  current advisory version with `POST /sessions/current/advisory-acceptance`, and sends the opaque bearer token
  only in the `X-CII-Session` header: never in a URL, path or query string. Rate-limit refusals are HTTP 429 with
  `Retry-After` and `error.retry_after_seconds`.
* **Errors.** `{"error": {code, message, retryable, retry_after_seconds, request_id, details}}`. `message` is safe
  to show verbatim: it never contains credentials, hosts, stack traces, submitted values or upstream response
  bodies. Validation errors are HTTP 422 (`VALIDATION_ERROR`). `code` is an open vocabulary (baseline `ErrorCode`
  values such as `LLM_TIMEOUT`, `INDEX_NOT_READY`, `SESSION_RATE_LIMITED`, plus the API-level codes `NOT_FOUND`,
  `VALIDATION_ERROR`, `ADVISORY_REQUIRED`, `SESSION_EXPIRED`, `RATE_LIMITED`, `SERVICE_UNAVAILABLE`).
* **Research is asynchronous.** `POST /research/queries` returns 202 with a query id; the UI polls
  `GET /research/queries/{query_id}` no faster than `poll_after_ms` and stops at `deadline_seconds`. Server-sent
  events are an optional backend extension and not part of v1.
* **Unresolved product values (not inferred).** A3 (`capex_to_revenue_fy`), A4 (numeric comparison thresholds and
  FX policy) and A6 (session TTL and rate-limit values) remain owner decisions; the visitor advisory stays `draft`
  until provider logging and retention are verified (A5); section excerpts use real stored section ids (A7).
* **No secrets or provider details.** Nothing in this API exposes API keys, provider URLs, certificates,
  connection strings or administrative configuration. Route order: `/issuers/facets` is a literal and must be
  matched before `/issuers/{cik}`.
* **Identifiers.** CIK is the canonical issuer key (10 digits); tickers are dated aliases.
"""

PATH_PARAM_SCHEMAS: dict[str, dict[str, Any]] = {
    "cik": {"type": "string", "pattern": "^[0-9]{10}$"},
    "accession": {"type": "string", "pattern": "^[0-9]{10}-[0-9]{2}-[0-9]{6}$"},
    "query_id": {"type": "string", "pattern": "^[A-Za-z0-9_\\-]{8,64}$"},
    "section_id": {"type": "string", "pattern": "^[A-Za-z0-9_.\\-]{1,80}$"},
}
ERROR_DESCRIPTIONS = {
    400: "Malformed request.",
    401: "Missing or invalid anonymous session.",
    403: "Advisory not accepted for this session (`ADVISORY_REQUIRED`).",
    404: "Not found (also returned for another visitor's query: runs are isolated by session).",
    410: "Anonymous session expired (`SESSION_EXPIRED`).",
    413: "Request too large.",
    422: "Request invalid (`VALIDATION_ERROR`, or a domain code such as an unknown metric id). Submitted values are never echoed.",
    429: "Rate limited. Honour `Retry-After`.",
    500: "Internal error.",
    503: "Dependency unavailable or busy. Retry later.",
}


def _collect_models() -> tuple[list[type[BaseModel]], list[type[BaseModel]]]:
    responses: list[type[BaseModel]] = [ErrorEnvelope]
    requests: list[type[BaseModel]] = []
    for op in OPERATIONS:
        if op.response not in responses:
            responses.append(op.response)
        if op.body is not None and op.body not in requests:
            requests.append(op.body)
        if op.query is not None and op.query not in requests:
            requests.append(op.query)
    return responses, requests


def _parameters(op: Operation, query_props: dict[str, Any], query_required: set[str]) -> list[dict[str, Any]]:
    params: list[dict[str, Any]] = []
    for name in op.path_params:
        params.append({"name": name, "in": "path", "required": True, "schema": PATH_PARAM_SCHEMAS.get(name, {"type": "string"})})
    for name, schema in query_props.items():
        schema = {k: v for k, v in schema.items() if k != "title"}
        entry: dict[str, Any] = {"name": name, "in": "query", "required": name in query_required, "schema": schema}
        if schema.get("type") == "array":
            entry["style"] = "form"
            entry["explode"] = True
        if "description" in schema:
            entry["description"] = schema.pop("description")
        params.append(entry)
    if op.needs_session:
        params.append({"$ref": "#/components/parameters/SessionHeader"})
    return params


def build_document() -> dict[str, Any]:
    responses, requests = _collect_models()
    _, top = models_json_schema(
        [(m, "serialization") for m in responses] + [(m, "validation") for m in requests],
        ref_template="#/components/schemas/{model}",
    )
    schemas: dict[str, Any] = top.get("$defs", {})
    query_models = {op.query.__name__ for op in OPERATIONS if op.query is not None}
    for name in list(schemas):
        if name in query_models:
            del schemas[name]  # documented as parameters, not as a body schema

    paths: dict[str, Any] = {}
    for op in OPERATIONS:
        query_props: dict[str, Any] = {}
        query_required: set[str] = set()
        if op.query is not None:
            qs = op.query.model_json_schema(ref_template="#/components/schemas/{model}")
            query_props = qs.get("properties", {})
            query_required = set(qs.get("required", []))
            for extra in qs.get("$defs", {}):
                schemas.setdefault(extra, qs["$defs"][extra])
        responses_doc: dict[str, Any] = {
            str(op.response_status): {
                "description": "Success.",
                "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{op.response.__name__}"}}},
            }
        }
        for code in op.errors:
            entry: dict[str, Any] = {
                "description": ERROR_DESCRIPTIONS.get(code, "Error."),
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
            }
            if code in (429, 503):
                entry["headers"] = {"Retry-After": {"description": "Seconds to wait.", "schema": {"type": "integer", "minimum": 0}}}
            responses_doc[str(code)] = entry
        item: dict[str, Any] = {
            "operationId": op.operation_id,
            "tags": [op.tag],
            "summary": op.summary,
            "description": op.description,
            "parameters": _parameters(op, query_props, query_required),
            "responses": responses_doc,
            "x-idempotent": op.idempotent,
            "x-client-cacheable": op.cacheable,
        }
        if not item["parameters"]:
            del item["parameters"]
        if op.body is not None:
            item["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{op.body.__name__}"}}},
            }
        paths.setdefault(op.path, {})[op.method.lower()] = item

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "CII API",
            "version": API_VERSION,
            "summary": "Chemical Industries Intelligence — canonical public UI/backend contract",
            "description": DESCRIPTION,
        },
        "servers": [{"url": BASE_PATH, "description": "Relative to the backend origin (CII_API_BASE_URL)."}],
        "tags": [{"name": t} for t in dict.fromkeys(op.tag for op in OPERATIONS)],
        "paths": paths,
        "components": {
            "parameters": {
                "SessionHeader": {
                    "name": SESSION_HEADER,
                    "in": "header",
                    "required": True,
                    "description": "Opaque bearer token returned by POST /sessions. Send only in this header; never place it in a URL, query string or path.",
                    "schema": {"type": "string", "pattern": "^[A-Za-z0-9_\\-]{8,64}$"},
                }
            },
            "schemas": dict(sorted(schemas.items())),
        },
    }


def _unused() -> type[RequestModel]:  # keeps the import checked for the doc builder's public surface
    return RequestModel
