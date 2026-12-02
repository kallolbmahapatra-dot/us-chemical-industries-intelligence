# CII public HTTP API v1

**Status: approved canonical contract.** The public UI/backend boundary is accepted by ADR-0018. The canonical OpenAPI 3.1 document is `cii-api-v1.yaml`.

## Ownership and change process

- The OpenAPI document in this backend branch is the canonical public contract for integration.
- The UI branch owns its typed route/model source and generated snapshot; it must be updated to match the accepted contract before PR #21 and PR #22 are integrated.
- The backend implements the contract through thin FastAPI transport adapters over `cii.app_services` and existing domain/application services.
- Every change must update the OpenAPI document, UI models/client/mock, backend response models/routes and contract-conformance tests in the same coordinated change.
- Do not change sealed v0.9.3 architecture files to describe the additive HTTP boundary.

## Contract rules

1. **Success envelope:** `meta` plus `data`. Metadata carries API version, request ID, provenance, timestamps, notice and rate-limit information.
2. **Evidence and values:** monetary and financial values are decimal strings; missing values remain null with explicit reasons. Research facts require validated citations. Model interpretation remains distinguishable from filing facts and deterministic calculations.
3. **Issuer scope:** backend enforces the maximum of 12 and D-04 ordering (user selection order, then most recent qualifying filing date, then CIK ascending). When more research-ready issuers exist than fit and the question covers the industry, the issuers whose indexed filings match the question best are placed after the user's selection (`ResearchAnswer.context` reports the issuers used).
4. **Research flow:** `POST /research/queries` returns 202; the UI polls `GET /research/queries/{query_id}` within the documented bounds. SSE is an optional extension, not a v1 requirement.
5. **Session security:** the opaque session token is a bearer credential. It is sent only in `X-CII-Session`; never put it in a URL, path, query string or logs. Advisory acceptance is `POST /sessions/current/advisory-acceptance`.
6. **Errors:** use the documented error envelope, safe bounded messages and HTTP 429 with `Retry-After`. Never echo credentials, submitted secret values, stack traces or upstream response bodies.
7. **No direct provider access:** the UI never receives provider credentials, provider URLs or administrative settings.

## Explicitly unresolved product values

The API direction is settled; these values are not silently inferred:

- **A3:** the `capex_to_revenue_fy` metric remains unavailable until its formula and period/unit rules are approved.
- **A4:** numeric comparison thresholds and FX policy remain pending owner decision. The backend must not invent them.
- **A6:** session TTL and rate-limit scope/values remain configurable and pending owner decision.
- **A5:** visitor advisory remains draft until provider logging, retention and processor-sharing details are verified.
- **A7:** section excerpts must use a real section identifier and be bounded; never fabricate identifiers.

## Source of truth and generation (integration phase)

The contract is now one shared package, `api_contract/`, imported by both sides (ADR-0018):

| File | Role |
|---|---|
| `api_contract/models/` | The wire models (pydantic). Source of every schema in the YAML. |
| `api_contract/routes.py` | The route table (operation id, method, path, request/response models, session need). |
| `api_contract/openapi.py` | Renders the table and models into OpenAPI 3.1. |
| `docs/api/cii-api-v1.yaml` | **Generated** by `python tools/export_openapi.py`; `--check` (CI) fails if it drifts. Do not edit by hand. |
| `app/api/` | The UI's typed client (`HttpBackend`, `CiiApiClient`) and mock backend, over the shared models. |
| `cii/api/public_v1/` | The backend router serving every operation under `/api/v1` with the same models, over `cii.app_services`. |

Conformance is tested on both sides: `tests/unit/test_ui_openapi_contract.py` validates every mock response against the
YAML; `tests/integration_app/test_full_application.py` validates every **backend** response the real UI client receives
against the YAML and checks that the backend serves exactly the route table.

## Operations (18) and backend implementation status

| Operation | Method and path | Backend source | Notes |
|---|---|---|---|
| `getHealth` | `GET /health` | process | Exempt from the rate limit. |
| `getCapabilities` | `GET /capabilities` | status, sessions, limits | `max_research_ready_issuers` 12 (D-04); `max_selected_issuers` 5 (D-35, owner decision pending). |
| `getSystemStatus` | `GET /system/status` | status service, job queue | "Configured, not probed" is `unknown`; "not configured" is `down`. |
| `getDashboard` | `GET /dashboard` | catalogue, registry, jobs | Aggregate research activity is `unavailable` (not yet reported by the backend). |
| `getAdvisory` | `GET /advisory` | `config/visitor_advisory.v1.yaml` | Draft until A5 is verified. |
| `createSession` | `POST /sessions` | `VisitorSessionService.create_pending` | Token returned once; only its keyed hash is stored. |
| `acceptAdvisory` | `POST /sessions/current/advisory-acceptance` | `VisitorSessionService.accept` | Token only in `X-CII-Session`. |
| `listIssuers` | `GET /issuers` | catalogue (whole public catalogue, filtered in memory) | Cursor `o<offset>`; excluded issuers never listed. |
| `getCatalogueFacets` | `GET /issuers/facets` | catalogue | |
| `getIssuer` | `GET /issuers/{cik}` | catalogue profile, availability, registry | Unknown or excluded CIK: 404. |
| `listFilings` | `GET /filings` | filing registry | |
| `getFiling` | `GET /filings/{cik}/{accession}` | registry, artifacts, parsed sections, Company Facts | Original artifacts with full SHA-256 (see owner decision OD-INT-2). |
| `getSectionExcerpt` | `GET /filings/{cik}/{accession}/sections/{section_id}` | stored chunk texts of a stored section | A7: real section ids only; ≤ 6,000 characters. |
| `listMetrics` | `GET /metrics` | metric catalogue | Percent metrics in percentage points; `capex_to_revenue_fy` absent (A3). |
| `compareIssuers` | `POST /analysis/comparison` | finance engine `compare` (metrics batched by 6) | 2–5 issuers; comparability flags without numeric thresholds (A4). |
| `getFinancialSeries` | `POST /analysis/series` | finance engine, one period at a time | Unknowable periods reported in `notes`, never invented. |
| `submitResearchQuery` | `POST /research/queries` | research runner (202) | Needs an accepted session. Non-research-ready selections are left out and reported. |
| `getResearchQuery` | `GET /research/queries/{query_id}` | runner + persisted run | Evidence classes from the agent's labelled answer sections. |

The backend's original routes remain under `/api/internal/v1` during the transition (off in production by default:
`CII_API_INTERNAL_ROUTES_ENABLED`). They are not part of this contract.

## Changelog

* **Backend behaviour, 2026-12-02 (no schema change):** the backend now reports `Capabilities.conversation_context:
  true`. A `follow_up_of` naming an earlier query of the same visitor session carries that query's companies,
  metrics and period into the follow-up ("What was its operating income for the same year?", "Compare that with
  Eastman Chemical"); a query of another session is ignored exactly like an unknown one. `conversation_id` is
  still accepted and not used.
* **1.2.0** (capstone, 2026-11-30): the schema states the limits the backend enforces.
  `ResearchRequest.selected_ciks` and `ComparisonRequest.ciks` allow at most 5 issuers (1.1.0 documented 50 and 12,
  but the backend always refused more than 5 with `INPUT_TOO_MANY_ISSUERS`, which an over-long list still returns).
  Additive: `ServiceLimits.queries_per_hour` (the enforced per-visitor question limit, 20 per fixed hour by default;
  `queries_per_minute` is kept and documented as a deprecated average) and `Capabilities.conversation_context`
  (`false`: every question is answered independently; `conversation_id` and `follow_up_of` are accepted and ignored).
  A 1.1.0 client keeps working unless it sends more than 5 issuers, which the backend never accepted.
* **1.1.0** (integration phase, additive): ADR-0018 session amendment (`POST /sessions/current/advisory-acceptance`,
  bearer token only in `X-CII-Session`); HTTP 422 `VALIDATION_ERROR` documented on every operation that takes input;
  optional `Capabilities.max_selected_issuers`. A 1.0.0 client keeps working except for the session-acceptance path,
  which ADR-0018 changed deliberately.
* **1.0.0**: the UI-proposed contract accepted as canonical by ADR-0018.
