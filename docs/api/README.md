# CII API v1 — UI/backend contract

**Status: PROPOSED (v1.0.0), written by the UI phase.** The backend implementers must confirm or amend it. Nothing here is
approved architecture; it is the interface the Streamlit UI is built and tested against.

| File | Role |
|---|---|
| [`cii-api-v1.yaml`](cii-api-v1.yaml) | OpenAPI 3.1 document. **Generated** — do not edit by hand. |
| `app/api/routes.py` | The route table (operation id, method, path, request/response models). |
| `app/api/models/` | The wire models (pydantic). Source of every schema in the YAML. |
| `tools/export_openapi.py` | `python tools/export_openapi.py` writes the YAML; `--check` fails if it is stale (CI runs it). |
| `tools/mock_api_server.py` | Loopback reference server that implements every route over synthetic data. |

Change the models or the route table, regenerate, commit both. `tests/unit/test_ui_openapi_contract.py` fails if the YAML
drifts, validates every mock response against the documented JSON Schemas, and checks that nothing secret or provider-specific
appears in the document.

## Operations (18)

| Operation | Method and path | Used by | Notes |
|---|---|---|---|
| `getHealth` | `GET /health` | status | Liveness only; never cached. |
| `getCapabilities` | `GET /capabilities` | every page | Limits, research modes, forms, suggested questions, cap (12), advisory version. |
| `getSystemStatus` | `GET /system/status` | status | Component health, refresh times, jobs, failures, readiness. No secrets or hosts. |
| `getDashboard` | `GET /dashboard` | dashboard | Every count is a `Measure`; unavailable is never zero. |
| `getAdvisory` | `GET /advisory` | research, advisory | Backend-owned text (only the backend knows what is logged and retained). |
| `createSession` | `POST /sessions` | research | Anonymous; no login, no personal data. |
| `acceptAdvisory` | `POST /sessions/{session_id}/advisory-acceptance` | research | Explicit acceptance per advisory version. |
| `listIssuers` | `GET /issuers` | explorer, pickers | Filters and cursor paging; `limit` ≤ 200. |
| `getCatalogueFacets` | `GET /issuers/facets` | explorer | Literal route: match before `/issuers/{cik}`. |
| `getIssuer` | `GET /issuers/{cik}` | issuer detail | CIK is the identity; tickers are dated aliases. |
| `listFilings` | `GET /filings` | filings, issuer detail, dashboard | Filter by issuer, form, dates, processing. |
| `getFiling` | `GET /filings/{cik}/{accession}` | filings | Artifacts with SHA-256, stages, sections. |
| `getSectionExcerpt` | `GET /filings/{cik}/{accession}/sections/{section_id}` | filings, citations | Plain text, bounded, never HTML. |
| `listMetrics` | `GET /metrics` | comparison, financials | Definitions and formulas. |
| `compareIssuers` | `POST /analysis/comparison` | comparison | 2–12 issuers; read-only (POST for the body). |
| `getFinancialSeries` | `POST /analysis/series` | financials | Annual or quarterly series; read-only. |
| `submitResearchQuery` | `POST /research/queries` | research | Needs `X-CII-Session`; 202 + poll, or 200 with a completed state. |
| `getResearchQuery` | `GET /research/queries/{query_id}` | research | Poll no faster than `poll_after_ms`; stop at `deadline_seconds`. |

## Rules the UI relies on (please confirm)

1. **Envelope.** Success is `{"meta": {api_version, request_id, provenance, generated_at, as_of, notice, rate_limit}, "data": …}`;
   `provenance` is `live`, `cached` or `demo_fixture` and is shown on every page.
2. **Decimal strings, no UI arithmetic.** Money, ratios, growth and margins come from the finance engine as decimal strings.
   Percent values are percentage points (`"24.31"` = 24.31 %). A value that cannot be computed is `null` with a reason; a
   computed value cites at least one filing.
3. **`research_ready` is authoritative.** The UI never derives readiness. `latest_qualifying_filing_date` feeds the D-04
   ordering preview; the answer's `context` (effective, user-selected, added by recency, excluded, cap) is authoritative.
4. **Answers are typed blocks** (`fact`, `calculation`, `interpretation`, `missing_evidence`, `contradiction`) plus citations.
   The UI demotes a `fact` without a validated citation to *unverified*.
5. **Errors** are `{"error": {code, message, retryable, retry_after_seconds, request_id}}`; `message` ≤ 300 characters, safe to
   show. Rate limits are HTTP 429 with `Retry-After`. The UI sends no credentials; the session id is an opaque header.
6. **SEC URLs** are optional. The UI links only `https://www.sec.gov/Archives/edgar/data/<cik>/<accession>/<document>` URLs
   whose CIK and accession match the record; anything else is shown as "SEC link unavailable".
7. **Nothing sensitive** (keys, provider URLs, certificates, connection strings, administrative settings) appears in any response.

## Open questions for the backend owner

| # | Question | UI assumption |
|---|---|---|
| A1 | Poll (`202` + `GET`) or server-sent events for research progress? | Poll, bounded by `deadline_seconds`; a synchronous `200` is also handled. |
| A2 | Who enforces the 12-issuer cap and D-04 order? | The backend, reporting `context`; the UI previews with the same rule. |
| A3 | Is `capex_to_revenue_fy` an approved metric id? | Proposed here; the other ids follow `metric_catalogue.v1.0.yaml`. |
| A4 | Comparability thresholds (period spread, currency) | The mock uses 45 days (aligned) and 120 days (comparable); the backend should own and document them. |
| A5 | Advisory wording and retention (ADR-0017 D-01) | The mock ships a **draft** notice; the UI shows "Draft — retention not yet verified". |
| A6 | Session lifetime and rate-limit scope (per session, per IP, or both) | Opaque session id; limits reported in `capabilities` and `meta.rate_limit`. |
| A7 | Should `getSectionExcerpt` serve parsed text for citations without a `section_id`? | No: such citations show the excerpt only. |

## Running against the reference server

```bash
uv run python tools/mock_api_server.py --port 8000
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

The reference server binds to 127.0.0.1, serves only synthetic data and is **not** the CII backend.
