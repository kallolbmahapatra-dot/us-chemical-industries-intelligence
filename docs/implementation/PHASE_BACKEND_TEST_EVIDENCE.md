# Phase 2 (backend) — test evidence

Every result below was produced by a command run in the build sandbox on 2026-11-25. Nothing is reported that was not
run. CI (GitHub Actions) results will be attached to the pull request when they exist; they are not claimed here.

## 1. What was tested

| | |
|---|---|
| Branch | `feat/backend-full-application-20261125` |
| Code commit tested | `a321f81` (the following commit adds only this report and the file change register) |
| Parent | `remediation/consolidated-audit-20261125` @ `7b33303` |
| Python | 3.12.3, dependencies from `uv.lock` (`uv sync --locked --extra dev`) |
| Database for integration tests | PostgreSQL 16.15, local and disposable (`127.0.0.1:54329`, `fsync=off`); one template database per session is migrated with 0001–0017 as `cii_migrator`, each test gets its own clone (dropped afterwards) and connects as the service roles (`cii_app`, `cii_worker`, `cii_eval`) |
| External services | **none contacted** (section 6) |

## 2. Results

| Check | Command | Result |
|---|---|---|
| Full suite with PostgreSQL | `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres python -W error -m pytest -W error -q tests` | **5111 passed** in 61.8 s, 0 skipped, 0 failed |
| Full suite without a database (as CI runs it) | `python -W error -m pytest -W error -q tests` | **4956 passed, 155 skipped** in 31.7 s (the skips are exactly the PostgreSQL tests) |
| Lint | `ruff check cii tests` | All checks passed |
| Types | `python -m mypy cii` | Success: no issues found in 218 source files |
| Contract snapshot | `python -m cii.contracts.export --check` | `schemas/contracts.json` matches the contracts (2.2.0) |
| OpenAPI snapshot | `python -m cii.api.openapi --check` | `schemas/openapi.v1.json` matches the API |
| Lockfile | `uv lock --check` | Resolved 76 packages; lock is current |
| Dependency audit | `uv export --locked --extra dev --no-emit-project --format requirements-txt -o req.txt` then `pip-audit==2.10.1 --require-hashes --disable-pip -r req.txt` | No known vulnerabilities found |
| Secret scan | gitleaks | **Not run locally** — running the binary in the sandbox was refused by the session's safety classifier; CI runs it on full history (open issue E-2/E-3). A regex pre-commit scan for key, AWS-key, private-key and URL-credential shapes was run before every commit after `825fda9`. |
| Sealed baseline | `git diff --stat <parent> -- architecture-design/` | empty (no change) |
| Sealed SQL copies | `cmp architecture-design/v0.9.3/sql/X db/migrations/sql/X` for all 15 files | all byte-identical |
| Tracked env files | `git ls-files \| grep .env` | only `.env.example` |
| API entry point | `create_app_from_environment()` in memory, `TestClient` | `/health/live` 200, `/health/ready` 200, `/api/v1/status` reports chat unavailable with reasons |

`-W error` turns every warning into a failure, so the suites also prove that no deprecation or resource warning is
emitted.

## 3. Tests per suite (collected with the database URL set)

| Suite | Tests | Suite | Tests |
|---|---:|---|---:|
| `tests/unit/observability` | 1272 | `tests/unit/agents` | 193 |
| `tests/unit/platform` | 1136 | `tests/unit/finance` | 189 |
| `tests/unit/contracts` | 946 | `tests/unit/sec` | 164 |
| `tests/integration` (PostgreSQL) | 154 | `tests/unit/catalogue` | 156 |
| `tests/security` | 126 | `tests/unit/ingestion` | 119 |
| `tests/unit/guardrails` | 105 | `tests/unit/indexing` | 88 |
| `tests/unit/api` | 79 | `tests/unit/retrieval` | 69 |
| `tests/contract` | 68 | `tests/unit/registry` | 54 |
| `tests/unit` (top level) | 56 | `tests/unit/xbrl` | 42 |
| `tests/acceptance` | 37 | `tests/resilience` | 25 |
| `tests` (top level) | 20 | `tests/unit/app_services` | 11 |
| `tests/e2e_offline` | 2 | **Total** | **5111** |

The parent branch had 573 tests.

## 4. What the important suites prove

| Area | Evidence |
|---|---|
| End to end, offline (`tests/e2e_offline`) | One synthetic issuer through the **composed** application with all providers faked: discovery (explicit CIK → `core`, `SIC_DEFAULT_CORE`) → availability (window, coverage `current`, download tests, Company Facts, tier A) → 10-K ingestion → index create/build/verify/activate on a fake Qdrant → HTTP API: session, selection, research answer `completed` with every citation valid and URLs from the registry; `financial-analysis` gross margin 0.25 and net profit margin 0.10 with traces to the 10-K facts. All SEC traffic went through the fake transport. The PostgreSQL variant runs the pipeline as `cii_worker` and the API as `cii_app` on one migrated database. Found and fixed two defects (decision log BE-D-19). |
| Migrations | Upgrade to head, downgrade and re-upgrade, idempotence, role privileges, RLS, 0017 view privileges per role and `security_invoker` on every view. |
| Live-operation gates | SEC egress, object-store writes, Qdrant writes and migrations each refused before any request when not authorized (unit tests per adapter and composition tests). |
| Secrets | Test keys labelled `*-DO-NOT-LEAK-*` asserted absent from logs, error messages and reprs (adapter, API and redaction suites); redaction of configured secret values; output guard blocks configured secrets and the canary. |
| Shared-key queue | One active request per service-and-key, FIFO order, bounded wait, 2/4/8 s retry on temporary 429/503, no retry on permanent errors. |
| Embeddings | Batches ≤ 16, order preserved, 384 dimensions and finiteness validated, no truncation (over-limit inputs refused). |
| Qdrant | Every query carries the `issuer_ids` scope and `doc_status == active`; invalid payloads, inactive points and `point_id != chunk_id` dropped and counted; v2.0.0 read-back validator. |
| Retrieval | Dense-unit roll-up before RRF, deterministic tie-breaks, dedupe by `text_sha256`, hash re-verification, abstention, registry outage raised (never "no evidence"). |
| Finance | Every metric's arithmetic in `Decimal`, `calc_key` stability, traces with input provenance, `reasons` rules (contract 2.2.0), insert-once persistence as `cii_app`. |
| Agent | Bounded graph (deadline, budgets, one repair, loop detection), refusals for out-of-domain, investment advice and injection, citations validated, persistence and RLS as `cii_app`. |
| API | Advisory acceptance, session lifecycle and isolation (another session's run or job is a 404), rate and size limits, timeouts, CORS, security headers, error envelope with allowlisted details, SSE, OpenAPI drift. |

## 5. Not tested

* Anything against a live service (SEC, IIT chat and embeddings, Qdrant, Supabase Postgres and Storage): blocked by
  sandbox egress and missing credentials (decision log BE-D-09). Owner-run procedure:
  `pr5-live-verification-procedure.md` and `python -m cii.live_checks`.
* Retrieval quality, latency and capacity; real-filing ingestion goldens (ING-G-02).
* Gitleaks (CI only), CI itself (pending on the pull request).

## 6. Services contacted during this phase

* SEC EDGAR, IIT (ports 1034/1035), Qdrant, Supabase: **no request** from code or tests.
* PyPI: dependency resolution/installation (`uv`) and the `pip-audit` lookup (package names and versions only).
* GitHub: pushes of this branch and the draft pull request.
