# Test evidence and file-change register

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv`.

**Environment:** Linux cloud container; Python 3.12.13 (uv-managed, the CI interpreter) and 3.13.18; disposable PostgreSQL 16 on `127.0.0.1:54329` with trust auth, created for these runs; Docker 29.9.3 with a locally started daemon. Dependencies: `uv sync --locked --extra dev --extra ui --extra tokenizer`. No test contacted SEC, IIT, Qdrant or Supabase: `tests/conftest.py` blocks sockets, and the PostgreSQL tests reach loopback only.

## 1. Results

| Check | Command | Result |
|---|---|---|
| Baseline before any change (`5711e3f`) | `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error -q -p no:cacheprovider` | **5,893 passed**, 0 failed, 0 skipped (reproduces the closeout) |
| Full suite on the merged branch, PostgreSQL, warnings as errors | same command, at `68ed705` | **5,981 passed**, 0 failed, 0 skipped (+88 tests) |
| Full suite, Python 3.13, no database (before the M6 merge) | `UV_PROJECT_ENVIRONMENT=/var/tmp/venv313 uv run --locked --python 3.13 python -W error -m pytest -W error -q` | 5,759 passed, 159 skipped (PostgreSQL-only) |
| Full suite, Python 3.13, merged branch (`68ed705`) | same | **5,804 passed**, 177 skipped (PostgreSQL-only), 0 failed |
| Contract snapshots (3.12 and 3.13) | `tools/export_openapi.py --check`; `python -m cii.api.openapi --check`; `python -m cii.contracts.export --check` | up to date on both |
| Lock file | `uv lock --check` | Resolved 95 packages |
| Lint | `uv run --locked ruff check cii app tests tools api_contract` | All checks passed |
| Strict type check | `uv run --locked python -m mypy cii` | no issues in 253 source files |
| Dependency audit | `pip-audit 2.10.1 --require-hashes --disable-pip -r <uv export --locked --extra dev --extra tokenizer --extra ui>` | No known vulnerabilities found |
| Secret scan, history | `gitleaks 8.30.1 detect --source . --config .gitleaks.toml --redact` (binary SHA-256 verified) | no leaks |
| Secret scan, clean export | `git archive HEAD` export, `gitleaks detect --source . --no-git` from its root | no leaks |
| Production image | `docker build -f docker/Dockerfile.production --secret id=build_ca,…` | built (before `5fb94f4`); after `5fb94f4` the local build stops by design because this environment blocks `deb.debian.org` (fail-closed check proven); CI builds it |
| Image: non-root, no secrets/tests | `docker run --entrypoint id cii:production -u`; `find /srv/cii …` | uid 10001; none found |
| Image: guard refuses unsafe production config | `docker run … -e CII_API_INTERNAL_ROUTES_ENABLED=true cii:production check` | exit 78 |
| Image: web smoke | staging container → `cii.deploy.healthcheck web` → `cii.deploy.validate public` → `docker stop` | healthy on 3rd probe; all checks pass except `https_certificate` (no TLS locally); exit 0 |
| CI | `.github/workflows/python-ci.yml` on push | runs 45888804598 and 45889515852 all green; Trivy 0 HIGH / 0 CRITICAL after the fix (`CI_CD_AND_DEPLOYMENT.md` §1.3) |
| Browser journey | Playwright + Chromium over the real backend with synthetic providers | `e2e/README.md` |

### 1.1 Final runs

Final local run after the UI fixes (Python 3.12, PostgreSQL 16, warnings as errors): **5,984 passed**, 0 failed, 0 skipped (baseline 5,893; +91 tests). Ruff clean; strict mypy clean (253 files). The final CI run of the branch head is linked in the PR description.

## 2. New tests by file

| File | Covers |
|---|---|
| `tests/integration/test_retention_pg.py` | Retention on PostgreSQL as `cii_worker`: exact deletion per rule, cascades, FK SET NULL, discovery-run jobs kept, dry run, idempotency, `gc` events; D-24 unset keeps visitor records; heartbeat written by `cii_worker`, read by `cii_app` |
| `tests/unit/platform/test_maintenance.py` | Retention periods and events, dry run, bounds; schedule once per ET day from 07:00, race-safe; liveness alive/stale/never; heartbeat publish only while healthy, publish failure tolerated |
| `tests/unit/registry/test_integrity.py` | Clean store verified; tampered and missing blobs fail the job and are quarantined; scope resolution; unknown corpus refused; transient read failures retryable; bounded audit trail; no keys or URIs in events |
| `tests/unit/platform/test_worker_cli.py` | One-shot run without DB; no publisher without DB; schedule failure logged, worker continues |
| `tests/unit/app_services/test_composition.py` (+2) | Maintenance handlers registered only with their stores; SEC worker state from the DB heartbeat |
| `tests/unit/deploy/test_guard.py` (+1), `test_entrypoint.py` (+1) | `visitor_retention_unset` warning (non-blocking); worker role passes only `--once` / `--no-schedule` |
| `tests/integration/test_evaluation_services_pg.py` | Freeze service, runner, case loader, packs, baseline, CLI on migrations 0001–0017 as `cii_eval`, incl. direct-insert guard checks |
| `tests/integration/test_lineage_index_readiness_pg.py` | LIN-01 on PostgreSQL, LIN-03, IDX-I-06 |
| `tests/unit/evaluation/test_golds.py`, `test_baseline.py`, `test_adapters.py`; `tests/unit/retrieval/test_lin01_citation_lineage.py` | Gold/binding rules, baseline pipeline, ranked-retriever adapter, LIN-01 tamper cases |

No existing test was deleted, skipped or weakened.

## 3. File-change register (excluding this report folder)

| File | Change |
|---|---|
| `cii/platform/retention.py` | **new** — retention rules, PostgreSQL store, service |
| `cii/platform/jobs/scheduler.py` | **new** — daily maintenance schedule |
| `cii/platform/jobs/heartbeat_store.py` | **new** — database worker heartbeat and liveness |
| `cii/registry/integrity.py` | **new** — integrity check service and scopes |
| `cii/platform/jobs/heartbeat.py` | optional path; optional publish callback |
| `cii/registry/repo.py` | `InMemoryArtifactStore.original_artifact_ids()` |
| `cii/app_services/jobs.py` | `retention_gc`, `integrity_check` handlers |
| `cii/app_services/composition.py` | heartbeat store and integrity scope on `Application`; status reads the DB heartbeat |
| `cii/app_services/status.py` | SEC worker verified from the DB heartbeat |
| `cii/cli/worker.py` | schedule hook, DB heartbeat, `--no-schedule` |
| `cii/config.py` | `CII_RETENTION_VISITOR_DAYS` (no default) |
| `cii/deploy/guard.py` | `visitor_retention_unset` warning |
| `cii/deploy/entrypoint.py` | worker role passes `--once` / `--no-schedule` |
| `docker/Dockerfile.production` | fail-closed `libzstd1` security upgrade |
| `deploy/render.yaml` | commented, approval-gated retention cron |
| `.github/workflows/python-ci.yml` | triggers, Python 3.13 job, Trivy scan |
| `.env.example`, `docs/deployment/ENVIRONMENT_VARIABLES.md`, `DATA_RETENTION_AND_LOGGING.md`, `DEPLOYMENT_GUIDE.md` | retention variable and current state |
| `cii/evaluation/{store,golds,packs,baseline,adapters,lineage}.py`, `cii/evaluation/api.py`, `cii/cli/eval.py` | **new/changed** — M6 tooling |
| `cii/agents/api.py` | re-exports synthesis building blocks for the baseline |
| `app/components/sec_links.py`, `app/main.py`, `app/components/charts.py`, `app/views/comparison.py`, `app/views/research.py`, `app/views/status.py` | browser-journey fixes D1, D4, D5, D8 (grammar) |
| `tests/conftest.py` | resets the UI's outbound-link switch around every test |
| `tests/unit/test_ui_demo_links_and_captions.py` (**new**), `tests/e2e/test_hostile_content.py` (+1 test, live-data fixture for the existing link test) | D1, D4 |
| `docs/evaluation/M6_EVALUATION_TOOLING.md` | **new** — M6 implementation note |
| tests listed in §2 | **new/extended** |

Historical reports (`docs/closeout/…`, `docs/implementation/PHASE_*`) were not edited.
