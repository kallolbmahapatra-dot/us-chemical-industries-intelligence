# Phase 3 — Full application integration report

| | |
|---|---|
| **Branch** | `integration/full-application-20261125` (mirrored on the session branch `claude/tender-noether-skvxjr`) |
| **Base** | `remediation/consolidated-audit-20261125` @ `4f9056368b1e64d5bb06c6293ced95beb2a943ce` |
| **Merged** | backend `feat/backend-full-application-20261125` @ `8c02e3e` (PR [#22](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/22)) and UI `feat/ui-full-application-20261125` @ `116bdd9` (PR [#21](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/21)); both phase branches and PRs are untouched |
| **Draft PR** | [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23) into the base above. **Do not merge without owner approval.** |
| **Code commit verified** | `f692e86` (later commits are documentation only) |
| **Date** | 2026-11-25 |
| **Status** | UI and backend run as one application over the canonical public API v1. Verified offline (fakes and synthetic data) and in a real browser. **No live provider was contacted. Not deployed. Not production-ready.** |
| **Companion documents** | [Test evidence](FULL_APPLICATION_TEST_EVIDENCE.md) · [File change register](FULL_APPLICATION_FILE_CHANGE_REGISTER.md) · [Open issues and owner decisions](FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [Local development](../runbooks/LOCAL_DEVELOPMENT.md) · [Provider configuration and environment matrix](../runbooks/PROVIDER_CONFIGURATION.md) · [Troubleshooting](../runbooks/TROUBLESHOOTING.md) · [API contract](../api/README.md) · [Completion report](CII_FULL_APPLICATION_COMPLETION_REPORT.md) |

## 1. Summary

The Streamlit UI (`app/`) and the backend (`cii`) now form one application. The UI's real `HttpBackend` and
`CiiApiClient` call the backend over HTTP/JSON; the backend serves every operation of the canonical public contract
(`docs/api/cii-api-v1.yaml`, accepted by ADR-0018) from a new router over the existing application services. Both sides
import the same wire models from a new neutral package, `api_contract/`, so client, server and OpenAPI document cannot
drift apart. One command starts the whole stack locally (`docker compose up --build`), and a `demo` profile runs the
real backend over synthetic offline providers so every workflow can be exercised with no credential.

What was verified, all offline: 5,500+ automated tests (including PostgreSQL), a new 25-test full-application suite
that drives the UI client against the composed backend through Workflows 1–7 and validates every backend response
against the canonical schemas, the three CI jobs on GitHub, and a 12-check Chromium journey of the integrated
application. Integration found and fixed real defects (below), including one UI crash that only real backend data
could trigger.

What was **not** done: no SEC, IIT, Qdrant or Supabase request; no live database migration; no deployment.

## 2. What the inspection found (before changing code)

Read: both implementation reports, file-change registers, test evidence and open-issue registers; ADR-0017, ADR-0018,
the A1–A7 register, the contradiction register; the backend's `API_CONTRACT_ALIGNMENT_UI_V1.md`; both OpenAPI
documents; the session DDL (migrations 0010, 0015); the owner's comments on PR #21.

| Area | Finding | Resolution |
|---|---|---|
| **Contract direction** | After both phase reports, the owner accepted ADR-0018: the UI's contract is canonical, amended so the session token never appears in a path (`POST /sessions/current/advisory-acceptance`), and the backend must add a compatibility router. The amended YAML was on the backend branch; the UI still generated the old path. | UI route table amended; the generator now reproduces the owner's canonical YAML exactly, plus additive 1.1.0 items (§4, D1). |
| **API mismatch** | 18 canonical operations vs 23 backend operations with different paths, envelope, session flow and answer shape. Five paths **collide** (`/api/v1/advisory`, `/sessions`, `/issuers`, `/issuers/{cik}`, `/metrics`). | Canonical router at `/api/v1`; original routes moved to `/api/internal/v1` (D2). |
| **Duplicate models** | Both phases describe the same wire concepts; a backend copy of the UI's 113 schemas would have been a second source of truth. | Shared `api_contract` package (D1). |
| **Session flow** | Canonical: create a session, then accept. Backend: accept at creation only. | Two-step flow; migration 0015's nullable advisory pair already allows a pending row, so no migration (D3). |
| **Selection cap** | UI and brief: 12 issuers. Backend (sealed D-35): 5 explicit issuers per question and comparison; 12 for the D-04 research context. | Kept the sealed 5, reported to the UI as `max_selected_issuers`; raised as OD-INT-1 (D4). |
| **Artifact hash** | Canonical `ArtifactView.sha256` is a required full digest; backend views send a 12-character prefix (J §8). | Full digest of original artifacts (the later ADR-0018 schema); raised as OD-INT-2 (D5). |
| **Answer shape** | Canonical typed blocks vs backend Markdown envelope. | Evidence classes taken from the agent's own labelled sections (D6, D7). |
| **Limits** | Comparison: UI 12 issuers × 30 metrics; engine 5 × 6. Series: no backend endpoint. | Metrics batched by 6 (identical results); series assembled from per-period calculations (D8, D9). |
| **Dependencies** | `pyproject.toml`/`uv.lock` conflicts (UI extra vs tokenizer extra and dev tools); duplicate `pyyaml` pin. | Combined; regenerated lock keeps every version either phase locked (verified programmatically). |
| **CI** | Backend checks (mypy, contract snapshots) and its 155 PostgreSQL tests were not in CI. | Added to CI; new `postgres-tests` job. |
| **Environment** | UI and backend variables are disjoint (good); `.env.example` conflicted. | Merged; matrix in [PROVIDER_CONFIGURATION.md](../runbooks/PROVIDER_CONFIGURATION.md). |
| **Workflows** | Each phase had tested its half only: the UI against its mock, the backend against its own routes. | New full-application suite and browser journey (§6). |

## 3. Merge sequence

1. `integration/full-application-20261125` created from the base (`4f90563`).
2. `--no-ff` merge of the backend branch (`f7c56e1`): no conflicts (the backend already contained the base).
3. `--no-ff` merge of the UI branch (`e4b68c5`): conflicts in `pyproject.toml`, `uv.lock`, the CI workflow,
   `.env.example`, `README.md`, `docs/api/README.md` and `docs/api/cii-api-v1.yaml`, resolved as recorded in the merge
   commit message. The merged tree passed 5,463 tests with PostgreSQL; the only 2 failures were the expected contract
   drift fixed in the next commit.
4. Integration commits on top: contract package and ADR-0018 UI changes; backend router; full-application tests;
   local stack, demo backend and a UI fix; CI; documentation.

## 4. Architecture as integrated

```text
Browser ──► Streamlit UI (app/)  ── CiiApiClient ── HttpBackend (httpx, verified TLS, no redirects)
                 │                                         │  HTTP/JSON  /api/v1   (docs/api/cii-api-v1.yaml)
                 │ imports                                 ▼
          api_contract/  ◄─── imports ───  cii/api/public_v1  (router + pure mapping)      cii/api/app.py
          (wire models,                         │                                          middleware: request id,
           route table,                         ▼                                          security headers, CORS,
           OpenAPI generator)          cii/app_services  (sessions, catalogue, finance,     rate limit, timeout,
                                       research runner, status, public read views)         body size
                                                │
              catalogue · registry · ingestion · xbrl · finance · retrieval · agents · guardrails
                                                │
              PostgreSQL (verify-full TLS) · Supabase Storage / local store · Qdrant · IIT chat · IIT embeddings · SEC (worker only)
```

* `/api/v1/*` — the canonical public API (18 operations; inventory in [docs/api/README.md](../api/README.md)).
* `/api/internal/v1/*` — the backend's original routes, an internal surface during the transition; off in production.
* `/health/live`, `/health/ready` — process probes, always mounted.

## 5. Design decisions (problem → options → decision → guard)

| # | Problem | Options considered | Decision | Regression guard |
|---|---|---|---|---|
| D1 | One contract, two implementations would drift. | (a) backend copies the UI models; (b) backend imports `app.api.models` (a backend → front-end dependency); (c) a neutral package both import. | **(c)** `api_contract/` (models, route table, generator), moved from `app/api` with `git mv`. `app` still imports nothing from `cii`; `api_contract` imports only pydantic and the standard library; inside `cii` only the HTTP layer imports it. | `tests/unit/test_api_contract_package.py`, `tests/unit/test_ui_architecture.py`, YAML drift check in CI. |
| D2 | Canonical and backend paths collide under `/api/v1`. | (a) canonical elsewhere (breaks the contract's server URL); (b) mix the two route sets; (c) canonical at `/api/v1`, original routes under another prefix. | **(c)** `/api/internal/v1`, same middleware; `CII_API_INTERNAL_ROUTES_ENABLED` defaults to off in production. | `test_internal_routes_can_be_switched_off_…`, `test_settings_turn_internal_routes_off_in_production`. |
| D3 | Two-step anonymous session. | (a) stateless signed pending token; (b) new table/migration; (c) pending row with NULL advisory pair (allowed by 0015's `ck_session_advisory_pair`). | **(c)** `create_pending`, `accept`, `resolve_accepted`. Also hardened: the internal routes now require an accepted session, so a pending public session cannot reach them. | `test_session_errors_use_the_canonical_codes`, `test_a_pending_public_session_cannot_use_the_internal_routes`, PostgreSQL session conformance. |
| D4 | 5 vs 12 issuers. | change the sealed cap; keep it and tell the UI; refuse late. | Keep 5 (sealed D-35, an owner decision to change) and report `Capabilities.max_selected_issuers` (additive 1.1.0); the UI separates the selection cap from the D-04 context cap (12). Not-research-ready or unknown selections are left out and reported in the answer's `context`, not refused. | `test_more_than_five_research_ready_selected_issuers_are_refused`, `test_research_context_reports_excluded_selection`. |
| D5 | Full SHA-256 vs J §8 prefix. | prefix (violates the accepted schema); full digest. | Full digest of original artifacts; OD-INT-2. | Workflow 4 test re-hashes the stored bytes. |
| D6 | Mapping a Markdown answer to typed evidence blocks without re-judging the model. | sentence heuristics; the agent's structure. | The part a statement sits in (Source facts / Calculated metrics / Interpretation / Limitations) **is** its class; policy notes become info warnings; the disclaimer has its own field. | `test_answer_parts_follow_the_agents_labelled_sections`. |
| D7 | Abstentions were first mapped as "interpretation" — but their text is a fixed system template, not model output. Found by the IIT failure tests. | — | Template lead → `abstention.message`; "What is missing" → `missing_evidence`; "What is available" and advice → suggestions. | `test_abstention_template_is_not_shown_as_model_interpretation`. |
| D8 | Comparison of up to 30 metrics on an engine capped at 6. | refuse; chunk issuers (breaks alignment); chunk metrics. | Batches of 6 metrics over the same issuer set (alignment depends on issuers and period only, so results are identical). | Workflow 6 test (7 metrics, two batches). |
| D9 | Multi-period series without a backend endpoint. | new domain service; adapter over per-period calculations. | Anchor on the latest FY/quarter the engine resolves, then one calculation per period; periods that cannot be resolved are reported in `notes`, never invented. | Workflow 5 test. |
| D10 | Local PostgreSQL needs TLS: the backend always uses `sslmode=verify-full`. | weaken TLS (not allowed); in-memory only; local CA. | Throwaway local CA and server certificate generated at start-up; trust authentication inside the compose network only; guarded bootstrap of roles and migrations. | Verified live: `/health/ready` reports "reachable over verified TLS". |
| D11 | A usable local application without credentials. | UI mock only; seed data into PostgreSQL; real backend over synthetic providers. | `tools/dev_synthetic_backend.py` (compose `demo` profile): real backend code, synthetic SEC/Qdrant/embeddings, deterministic stand-in chat with no model. | Browser journey 12/12. |
| D12 | The financial page crashed on real backend data (`KeyError: 'Value'`) for a metric with no computable period; it also listed only the first series' periods. Found by the browser journey. | — | Explicit DataFrame columns; the period matrix is the union of all series' periods. | `test_a_metric_without_points_and_uneven_periods_do_not_break_the_page` (fails on the old code). |

Further defects found and fixed during integration: excluded issuers were hidden only by the catalogue search filter
(now filtered explicitly too); alignment notes exposed internal issuer UUIDs (now CIKs); calculation reasons were raw
codes (now words plus the code); the demo catalogue lacked the US location codes PostgreSQL seeds (domicile unknown, so
the explorer's default US filter showed nothing).

## 6. Required workflows

| Workflow | Verified by | Result |
|---|---|---|
| 1 Open application (advisory, acceptance, dashboard, no login, health) | `test_workflow_1_open_application_without_login`; browser checks 1–2, 5 | Pass |
| 2 Issuer selection (catalogue, search, filters, ordering, cap, availability) | `test_workflow_2_catalogue_search_filters_detail_and_caps`, `test_more_than_five_…`, `test_context_reports_selection_recency_and_exclusions`; browser checks 3–4 | Pass (cap 5 explicit / 12 context, OD-INT-1) |
| 3 Research query (validated request → job → planner → retrieval → critic → cited answer) | `test_workflow_3_research_question_end_to_end`, `test_research_context_reports_excluded_selection`; browser checks 6–7 | Pass |
| 4 Filing evidence (citation → filing, SEC URL, excerpt, locator → canonical chunk, artifact provenance) | `test_workflow_4_citation_resolves_to_filing_section_and_original_artifact` (re-hashes the stored original bytes); browser check 8 | Pass |
| 5 Financial analysis (facts, units, periods, determinism, tables/charts, missing values, provenance) | `test_workflow_5_deterministic_financial_series_with_provenance`; browser checks 9–10 | Pass |
| 6 Company comparison (periods, alignment, flags, provenance) | `test_workflow_6_comparison_of_two_issuers` (two real issuers through the whole pipeline); browser check 11 | Pass |
| 7 Failure handling (IIT 401/429/503, certificate, Qdrant, database, SEC timeout, missing filing, no retrieval results, invalid facts, job timeout, rate limits) | `tests/integration_app/test_failure_handling.py` (15 tests; the IIT cases run the real adapter and queue) | Pass |

Each failure surfaces as a terminal query state or a typed UI error with a safe message; tests assert that no key,
upstream body, provider detail, internal URL path or traceback reaches the client.

## 7. Security controls checked in this phase

* No secret in source or logs: gitleaks 8.30.1 (CI's pinned version) over the full history and the tracked tree — no
  finding; CI `security-scans` passed. Test keys are labelled `DO-NOT-LEAK` and asserted absent from every response.
* The session token appears in exactly one response (the one that issues it) and in no URL
  (`test_every_canonical_operation_conforms_and_no_secret_leaves`).
* Validation errors return the field name only, never the value (`test_validation_errors_name_the_field_never_the_value`).
* Excluded issuers are invisible; another visitor's research run is 404.
* TLS: unchanged rules; the local stack uses real `verify-full` TLS to PostgreSQL; nothing disables verification.
* Production guards: the UI refuses mock mode, the synthetic backend refuses to start, internal routes default off.
* `pip-audit` (2.10.1) over the merged hash-locked set: no known vulnerabilities.

## 8. External services contacted and changes made

* **CII providers: none.** No request reached SEC EDGAR, IIT chat or embeddings, Qdrant or Supabase.
* **Tooling:** PyPI (uv, pip-audit), Docker Hub (two digest-pinned base images; one further pull was refused with 429),
  GitHub (git push, the draft PR, CI, the gitleaks release download).
* **Local only:** a disposable PostgreSQL 16 container (tests) and the local compose stack in the build container.
* **Live data or infrastructure changed: none.** No migration on a shared database, no bucket, no collection.

## 9. Acceptance criteria (brief §G)

| # | Criterion | Status |
|---|---|---|
| 1 | UI and backend run together | **Met** — compose stack and demo profile; browser journey 12/12. |
| 2 | All required end-to-end workflows work | **Met offline** (§6). Live-provider behaviour is untested. |
| 3 | API schemas match | **Met** — generated YAML = owner's canonical document + 1.1.0 additions; backend responses validated against it; served route set = route table. |
| 4 | All critical tests pass | **Met** — see test evidence. |
| 5 | CI passes | **Met** for `f692e86`: `unit-tests`, `postgres-tests`, `security-scans` all succeeded. |
| 6 | No secrets in source or logs | **Met** (§7). |
| 7 | Local start-up documented | **Met** — [LOCAL_DEVELOPMENT.md](../runbooks/LOCAL_DEVELOPMENT.md). |
| 8 | Known limitations documented | **Met** — [open issues register](FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md) §E. |
| 9 | Draft integration PR | **Met** — [#23](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/23). |

This is not a declaration of production readiness.

## 10. Follow-up dependencies (for final system testing)

1. Owner decisions OD-INT-1…6 and the carried A3/A4/A5/A6, D06 and context-window values.
2. Owner-run read-only live checks (one Qwen request, one embedding request, Qdrant health and collection inspection,
   SEC metadata) per `pr5-live-verification-procedure.md`, then authorized live operations in order: SEC egress →
   discovery and availability → ingestion → index build on the named collection → research.
3. A staging deployment with https in front of the API and UI (`CII_UI_CA_BUNDLE_PATH` or a public CA), the internal
   routes off, `CII_API_TRUSTED_PROXY_HOPS` set to the real proxy depth, and the visitor advisory approved.
4. Recorded real-filing ingestion goldens and an evaluation run before any quality claim.
