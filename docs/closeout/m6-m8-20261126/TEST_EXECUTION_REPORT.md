# Test execution report — M6 / M7 / M8 closeout

**Date:** 2026-11-26 · **Host:** Linux cloud container · **Python:** 3.12.13 (CI interpreter; uv-managed) and 3.13.18 (system) · **PostgreSQL:** 16.15, disposable, loopback (`127.0.0.1:54329`), trust auth, created for this run · **Dependencies:** `uv sync --locked --extra dev --extra ui --extra tokenizer`. No network call to SEC, IIT, Qdrant or Supabase was made by any test (sockets are blocked by `tests/conftest.py`).

## 1. Baseline before any change (`8faa52e` + restored decision record)

| Command | Exit | Result |
|---|---|---|
| `python -m pytest -q` (Python 3.13, no database) | 1 | 5,496 passed, **1 failed**, 155 skipped |
| `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres python -m pytest -q` (Python 3.12) | 0 | **5,652 passed**, 0 failed, 0 skipped |

The single 3.13 failure is `tests/unit/api/test_openapi_contract.py::test_the_committed_contract_equals_the_routes`. Classification: **environment/dependency failure**. Python 3.13 renamed HTTP 422 from "Unprocessable Entity" to "Unprocessable Content", and FastAPI copies that phrase into the generated OpenAPI. CI pins Python 3.12, where it passes. This closeout adds `.python-version` (3.12) so that `uv` picks the CI interpreter locally. The test was not changed.

## 2. Final run on `claude/pensive-fermi-ndfyta` (after all changes)

| Check | Command | Exit | Result |
|---|---|---|---|
| Full suite, PostgreSQL, warnings as errors (CI `postgres-tests` job) | `CII_TEST_DATABASE_URL=… python -W error -m pytest -W error -q` (3.12) | 0 | **5,858 passed**, 0 failed, 0 skipped |
| Full suite, no database (CI `tests` job) | `python -W error -m pytest -W error -q` (3.12) | 0 | 5,702 passed, 156 skipped (PostgreSQL-only tests) |
| Full suite, no database, Python 3.13 | `python -m pytest -q` | 1 | 5,701 passed, 1 failed (the same environment-only OpenAPI phrase), 156 skipped |
| Lint (CI scope) | `ruff check cii app tests tools api_contract` | 0 | All checks passed |
| Strict type check | `python -m mypy cii` | 0 | Success: no issues found in 242 source files |
| Public contract snapshot | `python tools/export_openapi.py --check` | 0 | `docs/api/cii-api-v1.yaml` is up to date |
| Internal OpenAPI snapshot | `python -m cii.api.openapi --check` | 0 | `schemas/openapi.v1.json` matches the API |
| Contracts snapshot | `python -m cii.contracts.export --check` | 0 | `schemas/contracts.json` matches the contracts |
| Lock file | `uv lock --check` | 0 | Resolved 95 packages |
| Dependency audit | `pip-audit -r <uv export --locked --extra dev --extra tokenizer --extra ui> --require-hashes --disable-pip` (pip-audit 2.10.1) | 0 | No known vulnerabilities found |
| Sealed EV-I-02 on migrations 0001–0017 | sealed `tests/db/test_evaluation_freeze_db.py` with `CII_TEST_PG` (also run inside the suite by `tests/integration/test_evaluation_freeze_guards_pg.py`) | 0 | 127 passed, 3 skipped (v0.9.2 reproduction needs the old package), 172/172 attempts with the expected SQLSTATE |

Net change: **+206 tests** (5,652 → 5,858 on PostgreSQL); no test was deleted, skipped, weakened or rewritten.

## 3. Not executed (and why)

| Check | Reason | Who can run it |
|---|---|---|
| Gitleaks | Not installed in this container. The `.gitleaks.toml` change (adds `condition = "AND"`) is verified by the CI `security-scans` job | CI |
| Docker image build and production smoke | No Docker daemon in this container | CI `production-image` job |
| `docker compose config` | No Docker | CI |
| Live preflight, SEC, IIT, Qdrant, Supabase checks | Not authorized; no credentials | Owner, under explicit authorization |
| Retrieval experiments, prompt baseline, agent evaluation, robustness suite | No frozen corpus, golds or provider access (see `EVALUATION_STATUS_AND_CONFIGURATION.md`) | After M5 and the external inputs |
| `ruff format --check` | Not a CI gate; 182 pre-existing files are unformatted. New files follow the formatter | — |

## 4. New tests by file

| File | Tests | Covers |
|---|---:|---|
| `tests/unit/evaluation/test_metrics.py` | 30 | EV-U-01…04 |
| `tests/unit/evaluation/test_protocol.py` | 41 | Dataset/overlay; EV-U-05/06/07; harness-level EV-I-01; QU-D-11 custody |
| `tests/integration/test_evaluation_freeze_guards_pg.py` | 1 (wraps the 127-test sealed suite) | EV-I-02 on 0001–0017 |
| `tests/unit/finance/test_lineage.py` | 29 | LIN-02 |
| `tests/unit/finance/test_no_float_static.py` | 2 | FIN-U-05 (static) |
| `tests/security/test_sec_t01_injection.py` | 98 | SEC-T-01 (40-item corpus, 14 controls, 076–080 through the agent) |
| `tests/unit/app_services/test_composition.py` (+2), `tests/unit/api/test_public_v1.py` (+2, +1 assertion block), `tests/unit/api/test_security_middleware.py` (+1) | 5 | Demo provenance, honest readiness, downstream 429 headers, internal-route defaults |
| `tests/e2e_offline/test_offline_pipeline.py` | +LIN-02 step in both existing tests | LIN-02 through the composed stores |

## 5. Failure classification summary

| Failure | Class | Action |
|---|---|---|
| OpenAPI phrase on Python 3.13 | Environment/dependency | Documented; `.python-version` pins 3.12 locally |
| 4 UI e2e tests failing after the mock cap was changed to 5 (`tests/e2e/test_explorer.py`) | Change rejected: those tests encode the intended D-04 12-issuer UI behaviour, and the cap is the open D-35 | Change reverted; recorded as an owner decision |
| `test_custody_violations_are_refused[held-out seed]` (first draft) | Invalid test expectation: the stricter H1 rule fired first | Test split into the H1 path and the "not a dev case" path |
| Lineage test using a non-existent error code (first draft) | Test defect | Corrected to `STORE_HASH_MISMATCH` |
