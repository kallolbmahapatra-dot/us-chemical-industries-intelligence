# Test execution report — M6 / M7 / M8 closeout

**Date:** 2026-11-26 (final run after the independent review) · **Commit tested:** `b44e3603eacda4e8cfa1f867feff8fed5fc3af4b`. Code is identical to `18e743e`; only documentation follows.

**Environment:**

* Linux cloud container.
* Python 3.12.13 (the CI interpreter; uv-managed) and 3.13.18 (system).
* PostgreSQL 16.15: disposable, loopback (`127.0.0.1:54329`), trust auth, created for these runs.
* Docker 29.9.3: daemon started locally.
* Dependencies: `uv sync --locked --extra dev --extra ui --extra tokenizer`.

No test contacted SEC, IIT, Qdrant or Supabase: sockets are blocked by `tests/conftest.py`, and the PostgreSQL tests may only reach loopback.

## 1. Baseline before any change (`8faa52e` + restored decision record)

| Command | Exit | Result |
|---|---|---|
| `python -m pytest -q` (Python 3.13, no database) | 1 | 5,496 passed, **1 failed**, 155 skipped |
| `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres python -m pytest -q` (Python 3.12) | 0 | **5,652 passed**, 0 failed, 0 skipped |

The 3.13 failure was `tests/unit/api/test_openapi_contract.py::test_the_committed_contract_equals_the_routes`. Classification: **interpreter dependency in code** (pre-existing).

* FastAPI copies `http.HTTPStatus(code).phrase` into undocumented error responses, and Python 3.13 renamed 422 "Unprocessable Entity" to "Unprocessable Content" (and 413 likewise).
* Fixed in `18e743e`: `error_responses()` pins the descriptions to the phrases the committed snapshot already contains.
* The snapshot is byte-identical (no contract change), and the check now passes on 3.12 and 3.13.

## 2. Final run (all executed in this environment)

| Check | Command | Exit | Result |
|---|---|---|---|
| Full suite, PostgreSQL, warnings as errors (CI `postgres-tests` job) | `CII_TEST_DATABASE_URL=… python -W error -m pytest -W error -q` (3.12) | 0 | **5,893 passed**, 0 failed, 0 skipped |
| Full suite, no database (CI `tests` job) | `python -W error -m pytest -W error -q` (3.12) | 0 | 5,737 passed, 156 skipped (PostgreSQL-only tests) |
| Full suite, no database, Python 3.13 | `python -m pytest -q` | 0 | 5,737 passed, 0 failed, 156 skipped |
| Lint (CI scope) | `ruff check cii app tests tools api_contract` | 0 | All checks passed |
| Strict type check | `python -m mypy cii` | 0 | no issues in 242 source files |
| Contract snapshots (3.12 and 3.13) | `tools/export_openapi.py --check`; `python -m cii.api.openapi --check`; `python -m cii.contracts.export --check` | 0 | all three up to date on both interpreters |
| Lock file | `uv lock --check` | 0 | Resolved 95 packages |
| Dependency audit | `pip-audit -r <uv export --locked --extra dev --extra tokenizer --extra ui> --require-hashes --disable-pip` (pip-audit 2.10.1) | 0 | No known vulnerabilities found |
| Gitleaks, history (CI pin 8.30.1, SHA-256 verified) | `gitleaks detect --source . --config .gitleaks.toml --redact` | 0 | 345 commits scanned, no leaks |
| Gitleaks, working tree (clean `git archive HEAD` export, as a CI checkout) | `gitleaks detect --no-git --config .gitleaks.toml --redact` | 0 | no leaks. A scan of the local working directory reports 4 hits, all in gitignored `__pycache__` / `.venv` files that a checkout does not contain |
| Gitleaks allowlist condition | planted fake key in `tests/e2e/test_service_degradation.py` (scratch copy) | — | new config: detected (exit 1); old config (`8faa52e`): missed (exit 0) |
| Sealed EV-I-02 on migrations 0001–0017 | inside the suite via `tests/integration/test_evaluation_freeze_guards_pg.py` | 0 | 127 passed, 3 skipped (v0.9.2 reproduction needs the old package); 172/172 attempts with the expected SQLSTATE |
| Compose configuration | `docker compose -f compose.yaml config --quiet`; `docker compose -f compose.production.yaml config --quiet` (with a generated HMAC key) | 0, 0 | valid |
| Production image build (built after `18e743e`; later commits are docs only) | `docker build -f docker/Dockerfile.production --secret id=build_ca,src=<proxy CA> --network host --build-arg HTTPS_PROXY=… -t cii:production .` | 0 | built. The proxy CA is passed as a build-only secret, the mechanism the Dockerfile documents; without it, pip inside the build fails TLS verification behind this environment's proxy |
| Image runs as non-root, no secrets or tests | `docker run --entrypoint id cii:production -u`; `find /srv/cii` for `.env*`, `*.pem`, `*.key`, `tests` | 0 | uid 10001; none found; no `.python-version` in the image |
| Start-up guard refuses an unsafe configuration | `docker run … -e CII_API_INTERNAL_ROUTES_ENABLED=true cii:production check` | 78 | refused (expected 78) |
| Web role smoke (CI steps) | staging web container → `cii.deploy.healthcheck web` → `cii.deploy.validate public --url http://127.0.0.1:8501` → `docker stop` | 0 | healthy on the 2nd probe; 7 checks; no failure except `https_certificate` (no TLS locally; CI excludes it too); clean stop, exit code 0 |

Net change: **+241 tests** (5,652 → 5,893 on PostgreSQL). No test was deleted, skipped or weakened. The review rewrote some of the closeout's own new tests to the corrected contracts (exact count-based case scores, valid gold annotations) and added regression tests; no pre-existing test was changed apart from the additions listed in §4.

## 3. Not executed here (CI or owner only)

| Check | Reason |
|---|---|
| GitHub Actions run of this branch | A push to `claude/pensive-fermi-ndfyta` triggers no workflow (push trigger: `implementation/m1-foundation` only; PR trigger: PRs into `main`, `feat/**`, `docs/**`, `remediation/**`, `integration/**`, `implementation/m1-foundation`) |
| Live preflight, SEC, IIT, Qdrant, Supabase | Not authorized; no credentials |
| Retrieval experiments, prompt baseline, agent evaluation, robustness suite | No frozen corpus, golds or provider access (`EVALUATION_STATUS_AND_CONFIGURATION.md`) |
| `ruff format --check` | Not a CI gate; 182 pre-existing files are unformatted. The closeout's new files follow the formatter; modified pre-existing files were not reformatted |

## 4. New and changed tests by file

| File | Tests | Covers |
|---|---:|---|
| `tests/unit/evaluation/test_metrics.py` | 38 | EV-U-01…04; invalid annotations; exact, order-independent aggregation; missing observations; status vocabularies |
| `tests/unit/evaluation/test_protocol.py` | 54 | Dataset/overlay pins; EV-U-05/06/07; exact tie boundaries (retrieval and prompt); parameter grid and freeze-bound held-out run; held-out ids posing as dev; harness-level EV-I-01; QU-D-11 custody incl. verbatim wording |
| `tests/integration/test_evaluation_freeze_guards_pg.py` | 1 (wraps the 127-test sealed suite) | EV-I-02 on 0001–0017 |
| `tests/unit/finance/test_lineage.py` | 34 | LIN-02 incl. tamper, conflict, CIK and catalogue cases |
| `tests/unit/finance/test_no_float_static.py` | 2 | FIN-U-05 (static) |
| `tests/security/test_sec_t01_injection.py` | 107 | SEC-T-01: 40 corpus items, 18 plain controls, 5 note-allowed controls, 37 refusals and 076–080 through the agent |
| `tests/unit/app_services/test_composition.py` (+2), `tests/unit/api/test_public_v1.py` (+2 tests, +1 assertion block), `tests/unit/api/test_security_middleware.py` (+1) | 5 | Demo provenance, honest readiness, downstream 429 headers, internal-route defaults |
| `tests/e2e_offline/test_offline_pipeline.py` | +LIN-02 step in both existing tests | LIN-02 through the composed stores (memory and PostgreSQL) |

## 5. Failure classification summary (whole closeout)

| Failure | Class | Action |
|---|---|---|
| OpenAPI phrase on Python 3.13 | Interpreter dependency in code (pre-existing) | Fixed in `18e743e`; snapshot unchanged |
| 4 UI e2e tests failing after the mock cap was changed to 5 (`tests/e2e/test_explorer.py`) | Rejected change: the tests encode the intended D-04 12-issuer UI behaviour, and the cap is the open D-35 | Change reverted; recorded as an owner decision |
| `test_custody_violations_are_refused[held-out seed]` (first draft) | Invalid test expectation: the stricter H1 rule fired first | Test split into two paths |
| Lineage test using a non-existent error code (first draft) | Test defect | Corrected |
| Review: selection picked the worse chunker at an exact threshold (float arithmetic) | Genuine defect in the closeout's code | Fixed (`2817626`) with regression tests |
| Review: 6 legitimate research questions refused by the policy gate | Regression introduced by the closeout (`ff4287a`) | Fixed (`6d603ba`); questions pinned as controls |
| First image build failed at `pip install uv` (TLS verify) | Environment (intercepting proxy) | Rebuilt with the documented `build_ca` secret |
