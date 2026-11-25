# CII — Full application completion report

| | |
|---|---|
| **Repository** | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| **Integrated branch** | `integration/full-application-20261125` — draft PR [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23) into `remediation/consolidated-audit-20261125` |
| **Date** | 2026-11-25 |
| **Overall status** | One coherent application (UI + backend) verified **offline** with fakes and synthetic data, in CI and in a real browser. **Not deployed. No live provider contacted. Not production-ready.** Hosting preparation (Phase 4) is on `deployment/production-hosting-20261125` (draft PR #24): a production image, start-up guard, validator and deployment documents, verified in local containers; **nothing is deployed and no cost was incurred.** Live operation awaits the owner decisions in §18. |

This report closes the implementation pack. The phases delivered so far are the UI (Phase 1), the backend (Phase 2), the
integration (Phase 3) and hosting preparation (Phase 4, `docs/deployment/`). Final system testing has not started; §19 lists
exactly what it needs.

## 1. Architecture as implemented

```text
Visitor browser ──► Streamlit UI (app/)            no login · visitor advisory gate · evidence-first pages
                       │ CiiApiClient + HttpBackend (verified TLS, no redirects, timeouts, bounded polling)
                       ▼ HTTP/JSON /api/v1  — canonical public API v1 (docs/api/cii-api-v1.yaml, contract 1.1.0, ADR-0018)
                 FastAPI (cii/api)  request id · security headers · CORS (exact) · rate limit · timeout · body limit
                   ├─ cii/api/public_v1 (canonical router)      └─ /api/internal/v1 (original routes; off in production)
                   ▼
                 cii.app_services  sessions (two-step anonymous) · catalogue · finance · research runner · status · read views
                   ▼
   catalogue · eligibility · availability · registry · ingestion (sectioners, canonical chunks, D06 dense units)
   xbrl · finance (Decimal, traces) · indexing · retrieval (dense + BM25, roll-up before RRF, abstention)
   agents (LangGraph planner → executor → synthesizer → critic) · guardrails
                   ▼
   PostgreSQL / Supabase (verify-full TLS)  ·  Supabase Storage (S3) or local store  ·  Qdrant (rebuildable index)
   IIT Qwen3-8B chat (one active request per key)  ·  IIT bge-small-en-v1.5 embeddings (384-d, ≤16/batch)  ·  SEC EDGAR (worker only)
```

Shared wire contract: `api_contract/` (models, route table, OpenAPI generator) imported by both the UI and the backend
router. Evidence chain kept end to end: issuer (CIK) → filing → SEC URL → original artifact → SHA-256 → parsed section →
canonical chunk → retrieval evidence → validated citation (proved by `test_workflow_4_…`).

## 2. Phase summaries

| Phase | Branch / PR | Delivered | Verified |
|---|---|---|---|
| 1 — UI | `feat/ui-full-application-20261125` / [#21](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/21) | Nine Streamlit pages; typed API client; mock backend; generated OpenAPI contract; reference server; accessibility work. | 927 tests; Chromium 1440/820 px; axe-core 0 violations (10 states). |
| 2 — Backend | `feat/backend-full-application-20261125` / [#22](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/22) | All backend modules, migrations 0001–0017, adapters, agent, API, worker, composition root. | 5,111 tests with PostgreSQL; offline end-to-end pipeline. |
| 3 — Integration | `integration/full-application-20261125` / [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23) | Canonical API router; shared contract package; two-step session; UI aligned to ADR-0018; full-application and failure suites; local stack with TLS PostgreSQL and a synthetic demo backend; CI extended; UI crash fixed. | See §13–§14. |
| 4 — Hosting | `deployment/production-hosting-20261125` / [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24) | Production image (non-root, locked, no secrets), start-up guard, supervised web container (UI public, API loopback only), worker heartbeat, per-visitor address forwarding, UI security headers, non-destructive deployment validator, local production-image stack, Render Blueprint, nine deployment documents. | 5,652 tests with PostgreSQL (133 new); real containers (guard, smoke, clean stop, child failure, migrations to 0017 under a read-only runtime); real browser; `pip-audit` and `gitleaks` clean. **Not deployed; platform prices unverified.** |
| Next — Final system testing | not started | — | — |

## 3. Repository, branch and PR references

* Phase PRs #21, #22 (drafts, untouched by this phase) and the integration PR #23 (draft); the hosting PR [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24) (draft, stacked on #23).
* Baseline remediation PR [#20](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/20) (`remediation/consolidated-audit-20261125` @ `4f90563`).
* Decisions: ADR-0017 (owner remediation decisions), ADR-0018 (HTTP boundary, accepted), A1–A7 register,
  AMB-08 current decision register.

## 4. Important files

| Area | Files |
|---|---|
| Contract | `api_contract/`, `docs/api/cii-api-v1.yaml`, `docs/api/README.md` |
| UI | `app/main.py`, `app/views/*`, `app/components/*`, `app/api/{client,http_backend}.py`, `app/api/mock/*` |
| Public API | `cii/api/public_v1/{router,mapping}.py`, `cii/api/app.py`, `cii/api/errors.py`, `cii/api/security.py` |
| App services | `cii/app_services/{composition,public_views,sessions,research,catalogue,status}.py` |
| Domain | `cii/{catalogue,registry,sec,ingestion,xbrl,finance,indexing,retrieval,agents,guardrails}/` |
| Data | `db/migrations/sql/0001–0017`, `db/migrations/versions/` |
| Local stack | `compose.yaml`, `docker/`, `tools/{local_db_bootstrap,dev_synthetic_backend}.py` |
| Tests | `tests/integration_app/`, `tests/unit/api/test_public_v1.py`, `tests/e2e_offline/`, `tests/e2e/`, `tests/unit/` |
| Reports | `docs/implementation/PHASE_{UI,BACKEND}_*`, `FULL_APPLICATION_*`, this report; runbooks in `docs/runbooks/` |

Per-file detail: the three file change registers.

## 5. Database schema and migration status

* 17 migrations: 0001–0014 byte-identical to the sealed v0.9.3 DDL; additive 0015 (session advisory columns, dense
  units, index identity), 0016 (US EDGAR location codes), 0017 (caller-rights view privileges).
* Phase 3 added **no migration**: the two-step session uses 0015's nullable advisory pair.
* Applied only to disposable test databases and the local compose container (`revision none -> 0017`).
  **No migration has run on Supabase** — an owner-authorized action (`alembic upgrade head` +
  `CII_MIGRATION_CONFIRM_DATABASE`).

## 6. API endpoint inventory

Public (`/api/v1`, canonical, 18): `GET /health`, `GET /capabilities`, `GET /system/status`, `GET /dashboard`,
`GET /advisory`, `POST /sessions`, `POST /sessions/current/advisory-acceptance`, `GET /issuers`,
`GET /issuers/facets`, `GET /issuers/{cik}`, `GET /filings`, `GET /filings/{cik}/{accession}`,
`GET /filings/{cik}/{accession}/sections/{section_id}`, `GET /metrics`, `POST /analysis/comparison`,
`POST /analysis/series`, `POST /research/queries`, `GET /research/queries/{query_id}`. Backend sources and notes:
[docs/api/README.md](../api/README.md).

Probes: `GET /health/live`, `GET /health/ready`. Internal (`/api/internal/v1`, 21 routes incl. SSE progress and jobs;
off in production). No public administrative endpoint exists.

## 7. UI page inventory

Research dashboard · Issuer explorer · Issuer detail · Research workspace · Company comparison · Financial analysis ·
Filings & evidence · System & data status · Visitor advisory (`app/views/*.py`), all verified against the real backend
in the Phase 3 browser journey except the advisory page itself (its gate was verified on the research page).

## 8. SEC ingestion capabilities

Egress gate (off by default), shared 5/s limiter with a 9/s ceiling, circuit breaker, conditional GET cache, bounded
jittered retries (≤ 5 attempts), fair-access User-Agent; issuer discovery from candidates, eligibility (SIC 2800–2899
excluding 2833–2836), availability (365-date window, tiers A/B/C, Company Facts coverage); content-addressed immutable
artifact registry with SHA-256 over the original bytes; resumable ingestion (normalizer, form sectioners, three
chunkers). Requests never come from the API path: refreshes are worker jobs. Not yet: bulk submissions discovery, NT
(12b-25) assessment. Verified offline only (fake SEC transport); a timeout in the worker is reported on the status page.

## 9. XBRL and financial-analysis capabilities

Company Facts loading with exact `Decimal` facts; deterministic selector; 17 normative + 8 supplementary metrics with
full calculation traces, `calc_key` and insert-once results; non-computable results carry CALC_*/FACTS_* reasons and
never a value. Public API: metric catalogue (percent metrics in percentage points), multi-period series, 2–5-issuer
comparison with alignment and comparability flags (no numeric thresholds: A4), per-cell source filings.
`capex_to_revenue_fy` is not exposed (A3).

## 10. Retrieval architecture and Qdrant compatibility

Hybrid dense + BM25 over Qdrant with mandatory issuer scope and `doc_status == active` (fail closed), dense-unit
roll-up before chunk-level RRF (k = 60), `text_sha256` dedupe, registry re-verification of every hit, H §6 relevance
rule (≥ 30 % lexical coverage) and abstention instead of invention. Qdrant v2.0.0 payload/index validator present;
v2.0.0 remains a **proposal** until formal approval. Writes need `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`. The D06
token budget, pinned tokenizer and physical layout (`multivector_maxsim` recommended) are open owner gates, so **no
live index exists** and research is unavailable in a real deployment until they are set.

## 11. IIT chat and embedding integration status

Separate adapters, URLs, keys and CA files (no fallback between them). Chat: official OpenAI SDK over hardened httpx,
one active request per shared key (FIFO queue), pacing, 2/4/8 s bounded retries for 429/503, no retry on 401 or TLS
failure — proved end to end through the public API in Phase 3 with a mock transport. Embeddings: ≤ 16 inputs per batch,
order-preserving, 384-dimension validation, 512-token limit, no silent truncation. Configuration matches the
owner-supplied IIT guide and embedding quickstart (60 requests/min, one active request per key, 2/4/8 s retries; the
agent's output budgets stay under the 1,024-token per-call cap, guarded by a test). The guide documents an 8,192-token
context; `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` awaits the owner's setting. **No live IIT request has been made**: the cloud
session cannot reach the IIT host (direct connection refused; one attempted embedding check failed to connect without
sending anything), and the chat group key has not been supplied.

## 12. Supabase Storage integration status

S3-compatible adapter with SigV4 (AWS test vectors), conditional create, hash verification before upload, writes only
to the bucket named by `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET`; CII never creates buckets or public URLs. Local
filesystem provider used by the compose stack and tests. **No bucket operation against Supabase has been made.**

## 13. Automated test results

| Suite | Result |
|---|---|
| Full suite, no database | 5,362 passed, 155 skipped, 0 failed |
| Full suite, PostgreSQL 16 | 5,517 passed, 0 skipped, 0 failed |
| Full-application suite (`tests/integration_app`) | 25 passed |
| Ruff, mypy (222 files), three contract checks, lock check, compose check | all clean |
| CI on PR #23 (`unit-tests`, `postgres-tests`, `security-scans`) | all success |
| gitleaks (history and tracked tree), pip-audit | no finding |

## 14. Live smoke-test results

**None succeeded.** No live request reached SEC, IIT, Qdrant or Supabase in any phase. With the owner-supplied
embedding key, one embedding live check was attempted from the cloud session and failed to connect (the session cannot
reach `103.42.50.41`; nothing was sent). The local
compose stack and a Chromium journey (12/12 checks, no console errors, no external host contacted) ran against the
real backend with synthetic providers; that is a local smoke test, not a live one.

## 15. Deployment status

**Not deployed.** Phase 4 prepared everything needed to deploy and verified it locally: `docker/Dockerfile.production`,
`compose.production.yaml` (the production image on a hardened runtime), `deploy/render.yaml`, the start-up guard, supervisor,
probes and `python -m cii.deploy.validate`, with documents in `docs/deployment/`. **No platform is selected** (Render is
recommended, prices unverified), and no hosting account, TLS termination, domain, backup, monitoring or alerting exists. Public
launch is blocked by owner decisions, above all that data retention is not enforced (`retention_gc` has no handler). See
[PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md](PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md).

## 16. Security assessment

| Control | Status |
|---|---|
| Secrets never in source, logs, URLs or responses | Enforced by settings (`repr=False`), redacting logs, tests asserting markers absent; gitleaks clean. |
| TLS verification never disabled | No setting exists; PostgreSQL `verify-full` even locally; IIT private CAs; redirects refused. |
| Anonymous access controls | Advisory gate per version, bearer session token only in a header and stored as an HMAC, per-client and per-session limits, body and time limits, exact-origin CORS, strict security headers. |
| Error safety | One envelope, allowlisted details, no input echo, no stack traces, no upstream bodies. |
| Data minimization toward providers | Input guard redacts PII; prompts carry the question, sanitized evidence and catalogue data only; model never writes URLs. |
| Live operations | All gates off by default and tested to refuse before any request. |
| Hosting (Phase 4) | Production image non-root with locked dependencies and no secrets or certificates; start-up guard refuses unsafe production configuration; the UI process receives no provider credential; API reachable only on loopback inside the container; UI security headers; per-visitor rate limits through validated address forwarding; non-destructive validator. Residual: no UI script/style CSP, no image scan, edge rate limit and provider log retention are owner actions (`docs/deployment/SECURITY_CHECKLIST.md`). |
| Open items | Advisory not verified for public release (A5); provider log retention unverified; rate limits are in-process (use edge limits in production); OD-INT-2 (full SHA-256 public) awaits confirmation. |

No external penetration test or threat review beyond the architecture's K-section controls has been performed.

## 17. Known limitations

The complete list is §E of [FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md](FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md),
plus each phase register (the hosting register is [PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md](PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md)). Headline: offline-only verification; not production-ready; research unavailable until the
D06 and context-window values are set; dashboard research activity not reported; answer `context` selection kept in
process memory; in-process rate limits; synthetic ingestion goldens; no evaluation run.

## 18. Outstanding owner decisions

1. **OD-INT-1** explicit selection cap (5 now; recommendation: 12 via an ADR amending D-35).
2. **OD-INT-2** full SHA-256 in the public API (recommendation: confirm).
3. **OD-INT-3** internal routes (recommendation: keep off in production; remove when v2 is planned).
4. **OD-INT-4** contract 1.1.0 (recommendation: approve). **OD-INT-5** local-development choices. **OD-INT-6** advisory structure (review with A5).
5. **A3** capex metric definition; **A4** comparison thresholds and FX; **A5** advisory text and provider retention verification; **A6** session TTL and rate limits.
6. **D06** token budget (480 suggested), pinned tokenizer and hash, physical layout; measured chat context window.
7. Live-operation authorizations: SEC egress (with the real fair-access contact), Supabase migrations, bucket and uploads, Qdrant collection writes.
8. Approval of the new UI dependencies and fonts; archival of the earlier UI branch.
9. **Hosting (Phase 4):** platform and cost approval (Render about US$7 per month, unverified); the IIT coordinator's answer on public cloud addresses; **retention enforcement** (blocks launch); provider logging terms; how the pinned tokenizer reaches the container; edge rate limit and abuse contact; backup objectives. Each live gate (account, Supabase, migrations, SEC egress, object writes, Qdrant writes) needs its own approval.

## 19. Exact next steps for final system testing

1. Decide OD-INT-1…6 and A3–A6; record them additively (ADR-0019 or ADR-0018 addenda).
2. Supply the D06 values and set `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` (8192 per the IIT guide; `python -m cii.preflight`
   can confirm), plus `CII_DENSE_UNIT_TOKEN_BUDGET`, `CII_BGE_TOKENIZER_PATH`/`_SHA256`, `CII_DENSE_LAYOUT`.
3. On a machine that can reach the IIT host, run the read-only live checks one at a time with the exact commands in
   `docs/runbooks/PROVIDER_CONFIGURATION.md`: one embedding request, `iit-models`, one short chat request (needs the
   chat group key, not yet supplied), then Qdrant health and collection inspection (no writes) and SEC metadata.
4. With authorization: apply migrations to the Supabase project (`alembic upgrade head` with confirmation); create and
   authorize the storage bucket; name the Qdrant collection to write; enable SEC egress with the real contact.
5. Run discovery → availability → ingestion for a small issuer set → index build and verify → activate; then the seven
   workflows of `tests/integration_app` manually in the UI against that deployment, plus the browser journey with
   `journey.js` pointed at it.
6. Record real-filing ingestion goldens and run the evaluation harness before any answer-quality claim.
7. Stand up the first deployment by following `docs/deployment/DEPLOYMENT_GUIDE.md` gates G0 to G8 (platform approval, IIT
   reachability, Supabase provisioning, migrations, secrets, first deploy, measuring `CII_UI_TRUSTED_PROXY_HOPS`, validation),
   with internal routes off, edge rate limits, retention enforced and verified, and then approve the advisory (A5) before any
   public access. Run `docs/deployment/POST_DEPLOYMENT_VALIDATION.md` after each release.
