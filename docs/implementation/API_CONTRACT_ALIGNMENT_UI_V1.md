# Backend API v1 vs. the UI-proposed contract `cii-api-v1.yaml` — alignment analysis

**Status:** direction accepted by ADR-0018; implementation adapter still pending. **Date:** 2026-11-25.
**Inputs:** ADR-0018 (proposed, owner approval pending) and `docs/api/BACKEND_CONTRACT_DECISIONS_A1_A7_20261125.md`
on the parent branch; the UI contract `docs/api/cii-api-v1.yaml` v1.0.0 on `feat/ui-full-application-20261125`
(PR #21: 18 operations, 113 schemas); the backend contract `schemas/openapi.v1.json` and `API_CONTRACT_V1.md` on
this branch (23 operations).

ADR-0018 and the A1–A7 register were added to the parent while this phase was in progress. They ask the backend to
take the UI contract as the proposed baseline, implement a compatibility layer and document deviations. The backend
API was designed before them, from F §2.10 and ADR-0017 D-01. This document is the deviation record. The
compatibility layer is **not** built yet (see §5).

## 1. Where the two already agree

* **HTTP boundary (ADR-0018).** The backend's FastAPI routes are thin transport adapters over `cii.app_services`. The
  UI never needs a backend import, database access or provider credentials.
* Base path `/api/v1`, session header **`X-CII-Session`**, and JSON error body fields `code`, `message`,
  `retryable`, `details` and `request_id` (the UI also has a top-level `retry_after_seconds`; the backend sends
  `Retry-After` and `details.retry_after_s`).
* **Decimals as strings.** A missing value is `null` with reasons; the backend's contract 2.2.0 `reasons` carries
  them.
* **A2 issuer cap and order.** Implemented as specified: user selection order, then latest qualifying filing date,
  then CIK ascending, capped at 12 (`cii.catalogue.query.order_research_ready`).
* **Research start then poll (A1).** `202` with an id, then bounded GET polling. The backend also offers SSE, which
  A1 excludes from v1.0 but which a UI can simply ignore.
* **Single-request Qwen queue.** Polling never starts inference.
* **Validated SEC URLs.** The backend builds citation URLs from registry data, never from model output.
* **Advisory.** Backend-owned, status `draft`, acceptance bound to the version (A5).
* **No secrets or provider details in responses.** True of both contracts.

## 2. Operation mapping

| UI operation | Backend today | Gap |
|---|---|---|
| `GET /health` | `GET /health/live`, `GET /health/ready` | path and shape |
| `GET /capabilities` | part of `GET /api/v1/status` (`chat_available`, `calculations_available`) | new view |
| `GET /system/status` | `GET /api/v1/status` | envelope and field names |
| `GET /dashboard` | — | new aggregate view (catalogue counts, research activity) |
| `GET /advisory` | `GET /api/v1/advisory` | envelope |
| `POST /sessions` + `POST /sessions/current/advisory-acceptance` | `POST /api/v1/sessions` with `accept_data_handling: true` (one step) | two-step flow; see §3 on the token in the path |
| `GET /issuers`, `GET /issuers/{cik}` | `GET /api/v1/issuers`, `GET /api/v1/issuers/{cik}` | envelope, filter names, view fields |
| `GET /issuers/facets` | — | new (counts per classification, category, tier) |
| `GET /filings`, `GET /filings/{cik}/{accession}` | `GET /api/v1/issuers/{cik}/filings` | path; accession-addressed filing view |
| `GET /filings/{cik}/{accession}/sections/{section_id}` (A7) | — | new: bounded section excerpt from the stored chunk set |
| `GET /metrics` | `GET /api/v1/metrics` | envelope |
| `POST /analysis/comparison` | `POST /api/v1/compare` | request shape (`ciks`, `PeriodSelector`), result layout (`columns`, `cells`, `consistency`), A4 thresholds |
| `POST /analysis/series` | `GET /api/v1/issuers/{cik}/financials` (one period), `POST /api/v1/financial-analysis` | new: multi-period series |
| `POST /research/queries` | `POST /api/v1/research` | path; `poll_after_ms`, `deadline_seconds`, `queue_position` |
| `GET /research/queries/{query_id}` | `GET /api/v1/research/{id}` | `steps`, `result: ResearchAnswer` (blocks, headline, context, abstention, follow-ups) vs `AnswerEnvelope` |
| — | `GET /api/v1/research` (history), `.../events` (SSE), `PUT /sessions/current/selection`, `DELETE /sessions/current`, `POST /issuers/{cik}/refresh`, `GET /jobs` | backend-only operations; the UI contract has no equivalent |

## 3. Cross-cutting differences and what the backend proposes

| Topic | UI contract | Backend | Backend proposal |
|---|---|---|---|
| Success envelope | `{meta: {api_version, request_id, provenance, generated_at, as_of, notice, rate_limit}, data}` | bare domain model; request id in the `X-Request-ID` header | Adopt the UI envelope in the compatibility layer; `meta.provenance` from registry data. |
| Session secret | `session_id` is the header value and appears in the path `/sessions/{session_id}/advisory-acceptance` | token returned once; the server stores only an HMAC; never in a URL | **Amend:** accept the advisory with `POST /sessions/current/advisory-acceptance` plus the `X-CII-Session` header, so the bearer value never appears in a path (paths reach access logs and proxies). |
| Answer shape | `ResearchAnswer` with `blocks`, `headline`, `context` (effective selection, added by recency, exclusions), `abstention`, `follow_ups` | `AnswerEnvelope` (markdown, numbered citations, calculations, warnings, freshness, refusal) | Map in the adapter; `context` needs the agent to return the effective scope it already computes (small agent change). |
| Citation locator | `section_id`, `chunk_id`, `page_hint`, bounded `excerpt`, `artifact_sha256` | registry citation with section code, chunk id and validated URLs | Map; never synthesize a `section_id` (A7). The full artifact hash stays admin-only (J §8), so send a prefix or `null`. |
| Errors | `retry_after_seconds` top-level; 400/410/413 statuses | `422` for validation, `Retry-After` header | Add `retry_after_seconds`; keep `422` for validation (FastAPI default) or map to `400` in the adapter. |
| Streaming (A1) | none in v1.0 | SSE available | Keep SSE as an optional extra; polling stays primary. |

## 4. A1–A7 positions

| ID | Backend status |
|---|---|
| A1 | Compatible: 202 + polling implemented; SSE optional. No synchronous 200 completion (would hold a worker thread up to 90 s). |
| A2 | Implemented as specified. The effective-selection detail is not yet in the answer (§3). |
| A3 `capex_to_revenue_fy` | Not in the catalogue; requests return unknown metric. Needs the owner's definition (D-19). |
| A4 comparison thresholds and FX | Not implemented. The engine aligns by H's rules (`same_fiscal_year_label`, `latest_each`) and flags non-comparability; numeric 45/120-day thresholds and an FX policy await owner approval. |
| A5 advisory | Compatible: draft status, all verification flags false. |
| A6 session TTL and rate limits | Configurable: 24 h TTL after last activity, 60 requests/min per client, 20 questions/h and 1 active per session. The redacted question text is stored with the run for history (D-24: 30 days), so "do not persist question text in aggregate activity" holds only for aggregates. Values need owner approval. |
| A7 section excerpt | Not implemented; the chunk set supports it (bounded excerpt by `section_id`). |

## 5. Recommendation and next step

1. **Owner:** approve or amend ADR-0018 and decide whose contract shape is canonical for v1. The backend recommends
   the UI's paths and envelope as the public v1, with the §3 amendments (no session secret in paths; SSE optional;
   validation `422`).
2. **Backend (next phase, after that decision):** add a compatibility router implementing `cii-api-v1.yaml` over the
   existing facades; add the missing views (capabilities, dashboard, facets, accession-addressed filing, section
   excerpt, financial series). Validate the UI's contract tests against the real backend, and retire or version the
   current paths. Estimated scope: one focused phase. Domain logic does not change; the work is adapters and
   views.
3. **Owner decisions this depends on:** A3, A4, A6 values; ADR-0018.
