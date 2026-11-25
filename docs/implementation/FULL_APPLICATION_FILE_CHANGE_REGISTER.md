# Phase 3 — File change register

Branch `integration/full-application-20261125`. Scope: every file this phase created, modified, moved or deleted, from
the UI merge commit `e4b68c5` to the head, plus the files whose conflicts were resolved in that merge. The phase
branches' own files are registered in `PHASE_UI_FILE_CHANGE_REGISTER.md` and `PHASE_BACKEND_FILE_CHANGE_REGISTER.md`.
No file under `architecture-design/` and no migration was changed; no file was deleted (the nine `app/api` contract
files were moved with history).

Totals for `e4b68c5..f692e86`: 95 files changed, 5,903 insertions, 595 deletions (`git diff --shortstat`), plus the
documentation commit that adds this register.

## 1. Merge-conflict resolutions (merge commit `e4b68c5`)

| File | Resolution | Why |
|---|---|---|
| `pyproject.toml` | Backend core deps, `dev` (mypy, stubs) and `tokenizer` extras kept; UI's `ui` extra and `jsonschema` added; duplicate `pyyaml` dev pin dropped (it is a core dependency). | Both phases' tools must work in one environment. |
| `uv.lock` | Regenerated with uv 0.11.32. | Every version locked by either phase is unchanged (checked programmatically). |
| `.github/workflows/python-ci.yml` | Install `dev`+`tokenizer`+`ui`; lint `app` and `tools`; keep the UI's contract check; audit all three extras. | CI must cover both halves. |
| `.env.example` | Backend storage and API blocks plus the UI block; the UI's stale storage placeholder removed. | One documented variable set. |
| `README.md` | Combined status; integration section. | |
| `docs/api/README.md`, `docs/api/cii-api-v1.yaml` | The owner's canonical versions (backend branch) kept. | ADR-0018. |

## 2. Shared contract package (`api_contract/`)

| File | Change | Why |
|---|---|---|
| `api_contract/__init__.py` | Created | Package docstring: neutral ground, imports only pydantic/stdlib. |
| `api_contract/models/{__init__,analysis,common,filings,issuers}.py` | Moved from `app/api/models/` (100 % similar) | One source of wire models for UI and backend (D1). |
| `api_contract/models/research.py` | Moved; `Capabilities.max_selected_issuers` added | OD-INT-1 interim (D4). |
| `api_contract/models/system.py` | Moved; `Session.session_id` documented as a bearer token | ADR-0018. |
| `api_contract/routes.py` | Moved; `acceptAdvisory` → `POST /sessions/current/advisory-acceptance` with the session header; 422 documented on operations with input; version 1.1.0 | ADR-0018. |
| `api_contract/openapi.py` | Moved; approved-baseline description, header text, 401/422 descriptions; `session_id` path parameter removed | Generated YAML equals the owner's canonical text plus 1.1.0. |
| `docs/api/cii-api-v1.yaml` | Regenerated | |
| `tools/export_openapi.py` | Header names `api_contract` | |

## 3. Streamlit UI (`app/`)

| File | Change | Why |
|---|---|---|
| `app/api/{backend,http_backend}.py`, `app/api/mock/{backend,data,finance,http_adapter,research}.py`, `app/components/{advisory,answer,chips,selection,tables}.py`, `app/domain/{answer_audit,ordering}.py`, `app/views/{comparison,explorer,filings,issuer,research}.py` | Imports `api_contract.models` / `api_contract.routes` | D1. |
| `app/api/client.py` | Imports; advisory acceptance sends the token only as `X-CII-Session` | ADR-0018. |
| `app/api/mock/backend.py` | Acceptance reads the session header | ADR-0018. |
| `app/state.py` | `cap()` = explicit-selection cap (`max_selected_issuers`, else the context cap); new `context_cap()` | D4. |
| `app/components/selection.py`, `app/views/explorer.py` | Use the context cap for the D-04 preview; selection banner wording | D4. |
| `app/views/financials.py` | Explicit DataFrame columns; period matrix = union of every series' periods | D12 (crash on real data). |

## 4. Backend (`cii/`)

| File | Change | Why |
|---|---|---|
| `cii/api/public_v1/__init__.py` | Created | Package. |
| `cii/api/public_v1/router.py` | Created | The 18 canonical operations under `/api/v1`, canonical errors, body/query validation (D2–D9). |
| `cii/api/public_v1/mapping.py` | Created | Pure backend-view → wire-model translations (decimals, percent points, evidence classes, abstention templates, citations, cells, context). |
| `cii/api/__init__.py` | `PUBLIC_API_PREFIX` `/api/v1`, `INTERNAL_API_PREFIX` `/api/internal/v1` | D2. |
| `cii/api/app.py` | Mounts the public router; internal routes conditional; health probes split out; path-aware session/validation errors; internal routes require an accepted session | D2, D3. |
| `cii/api/errors.py` | `retry_after_seconds` in every error body; canonical codes `VALIDATION_ERROR`, `SESSION_EXPIRED`, `ADVISORY_REQUIRED`, `ADVISORY_VERSION_MISMATCH` | Contract envelope. |
| `cii/app_services/public_views.py` | Created: `PublicReadService` (catalogue, filings, artifacts, sections, bounded excerpts, jobs; explicit exclusion filter) | Views the contract needs over existing services. |
| `cii/app_services/sessions.py` | `create_pending`, `accept`, `resolve_accepted`; optional advisory fields; PostgreSQL `save` persists the advisory pair | D3. |
| `cii/app_services/research.py` | Runs keep requested issuers and start time; `scope_of`; `selection_max_issuers` | Answer `context`, progress timestamps. |
| `cii/app_services/catalogue.py` | `FinanceAppService.definitions()` | Metric unit, display form and formula. |
| `cii/app_services/status.py` | `VisitorAdvisory.structured_view()` | Advisory sections, processors, collected data. |
| `cii/app_services/container.py` | `public`, `internal_routes_enabled`, `questions_per_hour`, `research_poll_deadline_s` | Wiring. |
| `cii/app_services/composition.py` | Builds `PublicReadService`; passes limits and the internal-routes flag | Wiring. |
| `cii/config.py` | `CII_API_INTERNAL_ROUTES_ENABLED` (default: off in production) | D2. |
| `config/visitor_advisory.v1.yaml` | Statement headings, processors, collected data (restatement; still draft) | OD-INT-6. |
| `schemas/openapi.v1.json` | Regenerated (internal routes' new prefix, error body field) | Snapshot. |

## 5. Tests

| File | Change | Why |
|---|---|---|
| `tests/integration_app/{__init__,harness,second_issuer}.py` | Created | UI client ↔ composed backend in one process; a second synthetic issuer derived at test time. |
| `tests/integration_app/test_full_application.py` | Created (10 tests) | Workflows 1–6, schema conformance of every backend response, route-set equality, no secret/token leaks. |
| `tests/integration_app/test_failure_handling.py` | Created (15 tests) | Workflow 7. |
| `tests/unit/api/test_public_v1.py` | Created (21 tests) | Caps, D-04 context, visibility, validation, session codes, production gating, mapping rules. |
| `tests/unit/test_api_contract_package.py` | Created | Contract package boundaries. |
| `tests/e2e_offline/scenario.py` | Created (moved out of `test_offline_pipeline.py`, unchanged behaviour; `settings(extra=)`, `providers(candidate_ciks=)`) | Shared scenario. |
| `tests/e2e_offline/test_offline_pipeline.py` | Imports the scenario; internal prefix | |
| `tests/unit/api/{test_http_api,test_openapi_contract,test_errors}.py`, `tests/unit/app_services/test_composition.py` | Internal prefix; exact envelopes include `retry_after_seconds`; new retry-after test | |
| `tests/unit/test_ui_*.py` (9 files), `tests/ui_support.py`, `tests/e2e/test_hostile_content.py` | Imports; acceptance via header; version 1.1.0; new no-token-in-URL test; contract rules extended to `api_contract` | |
| `tests/e2e/test_analysis_pages.py` | Imports; new regression test for D12 | |

## 6. Local stack, tooling and CI

| File | Change | Why |
|---|---|---|
| `compose.yaml` | Created | Full stack, `demo` and `ui-mock` profiles (D10, D11). |
| `docker/Dockerfile` | Created | Digest-pinned base, hash-locked deps, non-root, optional build-time CA secret. |
| `docker/make-local-certs.sh` | Created | Throwaway local CA for TLS PostgreSQL. |
| `docker/local-api.sh` | Created | Per-run session HMAC key when `.env` has none. |
| `.dockerignore` | Created | No `.env`, keys, venvs or caches in the build context. |
| `tools/local_db_bootstrap.py` | Created | Guarded local roles + migrations (local host and `CII_ENVIRONMENT=local` only). |
| `tools/dev_synthetic_backend.py` | Created | Mock provider mode (real backend, synthetic providers); refuses production. |
| `.github/workflows/python-ci.yml` | mypy, three contract checks, compose validation; new `postgres-tests` job | CI covers the backend's checks and database tests. |
| `pyproject.toml` | Packages include `api_contract`; ruff first-party list | |
| `.env.example` | `CII_API_INTERNAL_ROUTES_ENABLED`, `CII_API_HOST`, `CII_API_PORT` | Documented settings. |

## 7. Documentation and evidence

| File | Change |
|---|---|
| `docs/implementation/FULL_APPLICATION_INTEGRATION_REPORT.md` | Created |
| `docs/implementation/FULL_APPLICATION_FILE_CHANGE_REGISTER.md` | Created (this file) |
| `docs/implementation/FULL_APPLICATION_TEST_EVIDENCE.md` | Created |
| `docs/implementation/FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md` | Created |
| `docs/implementation/CII_FULL_APPLICATION_COMPLETION_REPORT.md` | Created |
| `docs/runbooks/{LOCAL_DEVELOPMENT,PROVIDER_CONFIGURATION,TROUBLESHOOTING}.md` | Created |
| `docs/api/README.md` | Source of truth, operation inventory with backend status, changelog 1.1.0 |
| `docs/implementation/evidence/integration/` | `journey.js`, `journey-1440.json`, nine screenshots |
| `README.md` | Integration status and local start-up |
