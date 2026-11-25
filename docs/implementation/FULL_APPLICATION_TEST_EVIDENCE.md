# Phase 3 — Test evidence

Branch `integration/full-application-20261125`; code commit verified **`f692e86`**. The local suites in §1 ran on that
commit plus the documentation commit's `.env.example` additions (three documented setting names, validated by
`tests/unit/test_settings_backend.py` and `tests/security/test_secret_handling.py`); the later commits change
documentation only. Environment: Linux container, Python 3.12.3 via `uv 0.11.32`, the hash-locked `uv.lock` with the `dev`,
`tokenizer` and `ui` extras; PostgreSQL 16.16 (disposable container on `127.0.0.1:54329`); Docker 29.9.3 with Compose
v5.7.1; Chromium through Playwright (node 22). Every result below was produced by a command that was actually run; the
outputs are quoted, not paraphrased.

## 1. Automated suites (local)

| Command | Result |
|---|---|
| `.venv/bin/python -W error -m pytest -W error` | **5,362 passed, 155 skipped, 0 failed** in 90 s (the 155 are the database tests, skipped without `CII_TEST_DATABASE_URL`) |
| `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres .venv/bin/python -W error -m pytest -W error` | **5,517 passed, 0 skipped, 0 failed** in 106 s |
| `.venv/bin/python -W error -m pytest -W error tests/integration_app` | **25 passed** (10 workflow/contract tests + 15 failure-handling tests) |
| `.venv/bin/python -W error -m pytest -W error tests/unit/api/test_public_v1.py` | **21 passed** |
| `.venv/bin/python -W error -m pytest -W error tests/unit/agents/test_provider_limits.py` (added after the IIT guide was supplied) | **2 passed** |
| `.venv/bin/ruff check cii app tests tools api_contract` | All checks passed |
| `.venv/bin/python -m mypy cii` | Success: no issues found in 222 source files |
| `.venv/bin/python tools/export_openapi.py --check` | `docs/api/cii-api-v1.yaml is up to date` |
| `.venv/bin/python -m cii.api.openapi --check` | `schemas/openapi.v1.json matches the API` |
| `.venv/bin/python -m cii.contracts.export --check` | `schemas/contracts.json matches the contracts` |
| `uv lock --check` | `Resolved 95 packages` (lock current) |
| `docker compose -f compose.yaml config --quiet` | exit 0 |

Growth across the phase: the merged tree before integration code passed 5,463 tests with PostgreSQL (2 expected
contract-drift failures); the integration added 25 full-application tests, 21 router/mapping tests, 3 contract-package
tests, 1 UI contract test (no session token in any path or query parameter), 1 error-envelope test and 1 UI regression
test (financial page with sparse series).

### New tests and what each proves

| Test | Proves |
|---|---|
| `test_workflow_1_open_application_without_login` | Health, capabilities (caps 5/12), draft advisory, anonymous session without login, explicit acceptance via the header (never in a URL), status components, dashboard measures (`unavailable` never 0). |
| `test_workflow_2_catalogue_search_filters_detail_and_caps` | Two real issuers through discovery→availability→ingestion→index; search by name, ticker and CIK; classification/tier/form/SIC/readiness filters; cursor paging; facets; issuer detail; 404 and 422 paths. |
| `test_workflow_3_research_question_end_to_end` | Advisory gate first; 202 + polling; planner and synthesis calls; one verified citation to the 10-K; D-04 context; the UI's own answer audit finds nothing unverified; another visitor gets 404 for the run. |
| `test_research_context_reports_excluded_selection` | An unknown selected CIK is left out and reported as `not_found`, not refused. |
| `test_workflow_4_citation_resolves_to_filing_section_and_original_artifact` | Citation → filing → SEC index URL → original artifact whose SHA-256 equals the registry's and the stored bytes' hash → stored section containing the cited chunk and the quoted excerpt; fabricated section id is 404. |
| `test_workflow_5_deterministic_financial_series_with_provenance` | Gross margin FY2025 = 25 (percentage points), net margin 10, total assets 9,000,000,000, each citing the 10-K; growth without prior-year facts is explained, not computed; a second client gets identical series; `capex_to_revenue_fy` refused (A3). |
| `test_workflow_6_comparison_of_two_issuers` | Seven metrics (two engine batches) for two issuers; aligned periods; per-cell sources; missing inputs explained in words with the code; no internal ids in notes; fiscal-year basis aligned; unknown issuer 404. |
| `test_the_backend_serves_exactly_the_canonical_route_table` | The FastAPI routes under `/api/v1` equal `api_contract.routes.OPERATIONS`. |
| `test_every_canonical_operation_conforms_and_no_secret_leaves` | All 18 operations exercised; every raw backend response validates against `docs/api/cii-api-v1.yaml`; HMAC key and `DO-NOT-LEAK` markers absent; the session token appears in exactly one response and no URL. |
| `test_expired_session_is_renewed_and_wrong_advisory_version_refused` | 400 `ADVISORY_VERSION_MISMATCH`; unknown token 410; the client renews and re-accepts once. |
| `test_iit_failures_end_the_run_with_a_safe_state[IIT 401 / 429 / 503 / certificate failure]` | Real `IITChatModel` + `QueuedChatModel` over a mock transport: 401 and TLS failure not retried; 429/503 backoff 2, 4, 8 s (recorded); the key goes only to the IIT host in the Authorization header; the run ends in a safe terminal state; nothing leaks. |
| `test_qdrant_unavailable_ends_the_run_safely` | Qdrant query 503 → abstain/fail closed, no upstream text. |
| `test_database_unavailable_is_a_retryable_safe_error` | `STORE_READ_FAILED` 503 retryable with a request id; SQLSTATE and host absent; health still answers. |
| `test_sec_timeout_in_the_worker_is_reported_on_the_status_page` | Stale cache → real SEC client retries 2–5 times → job requeued with `SEC_TIMEOUT`; status page shows code and safe message, not the internal path. |
| `test_missing_filing_is_not_found`, `test_no_retrieval_results_abstain_instead_of_inventing`, `test_invalid_financial_facts_are_explained_not_computed` | 404; abstention with no fact block or citation; zero revenue → "the denominator is zero (CALC_DIVISION_BY_ZERO)". |
| `test_a_run_that_times_out_is_a_failed_state_with_a_safe_error`, `test_the_ui_stops_polling_at_the_server_deadline` | `GRAPH_DEADLINE_EXCEEDED` failed state; the UI raises `QUERY_DEADLINE` at the server's deadline. |
| `test_session_question_limit_is_a_429_with_retry_after`, `test_per_client_request_limit_is_a_429_but_health_is_exempt` | `SESSION_RATE_LIMITED` / `RATE_LIMITED` with `retry_after_seconds`; health exempt. |
| `test_research_unavailable_is_explained_before_a_question_is_accepted` | No chat configured → mode unavailable with reason; submit 503 `SERVICE_UNAVAILABLE`. |
| `tests/unit/api/test_public_v1.py` (21) | Caps; >5 explicit refused; not-ready/excluded left out; D-04 context reasons; comparison cap; excluded issuers invisible; validation never echoes values; canonical session codes; pending session blocked from internal routes; internal routes switchable and off in production; 503 without read views; decimal and percent rules; answer sections; abstention template mapping. |
| `test_a_metric_without_points_and_uneven_periods_do_not_break_the_page` | Regression for the crash found in the browser; verified to fail on the old code with `KeyError: 'Value'`. |

## 2. CI on GitHub (PR #23, commit `f692e86`)

| Job | Conclusion | Contains |
|---|---|---|
| `unit-tests` | **success** | lock check, sync, full suite under `-W error`, ruff, **mypy (new)**, three contract checks (two new), compose validation (new) |
| `postgres-tests` (new) | **success** | full suite with a PostgreSQL 16 service (the database tests included) |
| `security-scans` | **success** | `pip-audit --require-hashes` over the locked set; gitleaks 8.30.1 over full history and the working tree |

Run: https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45701447663

## 3. Security scans (local)

| Command | Result |
|---|---|
| gitleaks 8.30.1 (sha256 `551f6fc8…2470eb` verified) `detect --source . --config .gitleaks.toml` (history) | `no leaks found` |
| gitleaks `detect --no-git` on `git archive HEAD` (tracked tree) | `no leaks found` (a scan of the raw working directory flags only untracked `.venv`/`__pycache__` files, which CI does not have) |
| `uv tool run --from pip-audit==2.10.1 pip-audit --require-hashes --disable-pip -r <uv export --extra dev --extra tokenizer --extra ui>` | `No known vulnerabilities found` |

## 4. Local stack (Docker Compose)

| Step | Result |
|---|---|
| `docker build --network host --build-arg HTTPS_PROXY=… --secret id=build_ca,… -f docker/Dockerfile -t cii-local-app:dev .` | exit 0 (the build sandbox needs its proxy CA; nothing is kept in the image) |
| `docker compose up -d --no-build --wait` | exit 0: `certs` exited 0, `postgres` healthy, `migrate` exited 0 (`local database 'cii': revision none -> 0017 (head 0017)`), `api` healthy, `worker` running, `ui` healthy |
| `GET /health/ready` | `ready: true`; database `available` — "The database is reachable over verified TLS."; model, index and SEC `not_configured` |
| `GET /api/v1/capabilities` | `service_mode: live`, `max_selected_issuers: 5`, research mode unavailable with the reason |
| `GET /api/v1/issuers` | `total: 0` (nothing discovered: SEC access is off) |
| `GET http://127.0.0.1:8501/` | 200 |
| `docker compose --profile demo up -d --no-build --wait demo-api demo-ui` | exit 0; `GET :8100/api/v1/issuers` lists SYNTHETIC COATINGS INC and SYNTHETIC POLYMERS CORP, both research-ready |

Defects the stack exposed and fixed before the results above: the settings require `CII_SEC_USER_AGENT_*` even with
SEC off (compose sets placeholders on `example.invalid`); the public API requires a session HMAC key (generated per run
by `docker/local-api.sh`).

## 5. Browser journey (Chromium, 1440 × 900, demo profile)

`NODE_PATH=$(npm root -g) node docs/implementation/evidence/integration/journey.js docs/implementation/evidence/integration http://127.0.0.1:8601 1440 900`
→ `journey-1440.json`: **12 / 12 checks passed, console errors: none, external hosts contacted by the browser: none.**

Checks: live provenance on the dashboard; no login; both issuers listed from the backend; selection cap 2/5 from the
backend; draft advisory gate before the first question; a verified citation label; the cited 10-K and accession; SHA-256
lineage on the filings page; a metric with no computable period shows the gap (no crash); gross margin FY2025 shown as
25 %; comparison with both issuers; status page. Screenshots `01-dashboard` … `09-issuer` are in the same folder.

Earlier runs of the same journey found three things, all handled before the final run: the explorer showed 0 issuers in
the demo (in-memory catalogue lacked the US location codes; the demo now seeds the same codes as migration 0016); the
financial page crashed on real data (fixed, D12); a suggested question abstained because the synthetic filings do not
mention liabilities (correct behaviour; the journey asks a question the synthetic filing answers).

## 6. Not executed, and why

| Not executed | Why |
|---|---|
| Any live SEC, IIT chat, IIT embedding, Qdrant or Supabase request | The cloud session cannot reach them. After the owner supplied the IIT access material (embedding key and CAs; no chat key), a TLS handshake verified against `vm02-ca.crt` / `vm04-ca.crt` was attempted to `103.42.50.41:1035` and `:1034`: `ConnectionRefusedError` in 0.00 s on both, no request or key sent. `python -m cii.live_checks iit-embeddings --allow-iit-embedding-quota` with the supplied key: exit 1, `{"code": "EMBED_FAILED", "failure": "connection", "message": "The IIT embedding service is unreachable."}`; the key was checked absent from the output. Owner-run commands: `docs/runbooks/PROVIDER_CONFIGURATION.md`. |
| Migrations on a shared or production database | Owner authorization required; only the local container database was migrated. |
| Browser journey at tablet width, other browsers, screen reader, keyboard-only | Not repeated in this phase (the UI phase covered 820 px Chromium and axe-core); listed as a limitation. |
| A deployment or load test | Out of scope for this phase; not production-ready. |
