# Reproducibility guide

Everything below runs from a clean checkout with no credentials. The test suite and the local demo use offline fakes:
* a scripted SEC server;
* an in-process Qdrant;
* deterministic embeddings;
* a scripted or template chat model;
* a fixed clock.

The tests block network access. Only the production deployment needs provider credentials (section 6).

## 1. Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Python | 3.12 (CI: 3.12 from `actions/setup-python`) | `requires-python >= 3.12` |
| uv | 0.11.32 (the CI pin) | `pip install uv==0.11.32` |
| git | any recent | |
| PostgreSQL | 16 or 17 (optional) | only for the database integration tests; a disposable loopback server |
| Docker | optional | `docker compose` local stack and the production image |
| Chromium + Playwright | optional | browser checks (`tools/ui_browser_check.js`) |

## 2. Install (locked)

```bash
git clone https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence.git
cd us-chemical-industries-intelligence
git checkout <commit from completion_evidence.md>
uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12
```

Dependencies are pinned in two places:
* exact versions in `pyproject.toml`;
* every transitive package, with hashes, in `uv.lock`. `--locked` fails if the lockfile is stale.

The BGE tokenizer is committed (`config/models/bge-small-en-v1.5/tokenizer.json`) and pinned by SHA-256, so nothing is downloaded at runtime.

## 3. Verify

```bash
uv run --locked ruff check cii app tests tools api_contract       # lint
uv run --locked python -m mypy cii                                # strict types (backend)
uv run --locked python tools/export_openapi.py --check            # docs/api/cii-api-v1.yaml is current
uv run --locked python -m cii.api.openapi --check                 # schemas/openapi.v1.json is current
uv run --locked python -m cii.contracts.export --check            # schemas/contracts.json is current
uv run --locked python -W error -m pytest -W error                # full suite (database tests skip)
```

**With PostgreSQL integration tests**, as in CI's `postgres-tests` job, start a disposable server on loopback. For example:

```bash
docker run --rm -d -p 54329:5432 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine
```

Then run:

```bash
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error
```

The harness refuses non-loopback hosts. It creates the CII roles, applies every migration to a template database and gives each test its own clone.

Focused suites:

| Suite | Command |
|---|---|
| Adversarial (12 attacks, writes results) | `CII_ADVERSARIAL_REPORT=out.json uv run --locked pytest tests/integration_app/test_adversarial_capstone.py` |
| Trace dashboard | `uv run --locked pytest tests/integration_app/test_trace_dashboard.py tests/e2e/test_trace_dashboard_page.py` |
| Availability-only refresh (no jobs, no fact projection) | `uv run --locked pytest tests/integration_app/test_availability_only_refresh.py tests/unit/test_availability_refresh_evidence.py` |
| Full application through the UI client | `uv run --locked pytest tests/integration_app/test_full_application.py` |
| Daily SEC monitor (offline scenarios, workflow checks; the lock on PostgreSQL) | `uv run --locked pytest tests/integration_app/test_daily_monitor.py tests/unit/deploy/test_daily_monitor_workflow.py tests/integration/test_daily_monitor_lock_pg.py` |

## 4. Run the application locally (no credentials)

**Mock mode:** synthetic fixtures, in-process, UI only.

```bash
uv run streamlit run app/main.py
```

**Real backend over synthetic offline providers:** every domain module, the LangGraph agent and the guardrails are real; the SEC, Qdrant and the model are fakes.

```bash
uv run python tools/dev_synthetic_backend.py --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

Open http://localhost:8501. Accept the advisory, ask "What risks do the companies describe?", then open **Trace dashboard**. You can also click "Open its trace" under the answer.

**Docker:**

```bash
docker compose --profile demo up --build demo-api demo-ui
```

This serves the UI on :8601. `docker compose up --build` starts the full local stack (UI, API, PostgreSQL with TLS, migrations and the worker).

## 5. Determinism and what is not reproducible

* **Deterministic:**
  * the financial engine (`Decimal`, approved metric catalogue);
  * the citation validator, guardrails and evidence packing;
  * every offline test (fixed clock, scripted SEC and model, seeded fakes).
* **Not bit-reproducible:**
  * production answers depend on Qwen3-8B, sampled through the IIT endpoint, so their wording varies between runs;
  * retrieval depends on the serving index.

  The figures in an answer never come from the model, so they are reproducible from SEC Company Facts. `docs/verification/remediation_20261202/` holds the 442-row SEC truth table.
* **Time-dependent:** availability freshness is relative to "now". After 48 hours without a refresh, every answer carries the overdue notice.

## 6. Production deployment (needs the owner's credentials)

The deployment is defined by:
* the Render blueprint `deploy/render.yaml`: Render Free, one instance, Docker `docker/Dockerfile.production`, health check `/_stcore/health`;
* `.env.example`, which documents every variable with a safe placeholder.

The deployment needs:
* Supabase Postgres (migrations through 0018) and Supabase Storage (S3);
* a Qdrant Cloud cluster;
* IIT chat and embedding API keys plus their CA bundle;
* an SEC User-Agent contact.

ADR-0019 sets the release path:
1. CI passes on the tested commit;
2. Render creates an API deploy of exactly that commit (`POST /v1/services/<id>/deploys {"commitId": "<sha>"}`);
3. auto-deploy stays off.

The availability refresh is an owner operation: `docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`.

## 7. Daily SEC monitoring (scheduled job; manual runs demonstrated)

**Status at the release closeout (4 December 2026; ADR-0021 accepted, owner approved):** implemented, tested and configured (the `production-monitor` environment's 13 secrets are present). **Demonstrated on manual runs** (`workflow_dispatch`) on `main` at `d9add90`: dry run 47292946317, 3-issuer run 47299476968 and a full run over all 107 issuers eligible at its start, 47299479987, all succeeded. A deliberate cancel (run 47300364953) released the lock within 2 s and kept the report. `main` has since gained PR #78 (faster Company Facts projection, merged later) (`b71d938`), first exercised in production by run 47328539756 (1 issuer, Company Facts reprojection), which succeeded. **Not yet observed:** a scheduled run; GitHub created none for the 4 December 00:30 UTC slot. **Not established:** recurring reliability. Every run with its inputs, lock row and write set: `docs/verification/daily_monitor_activation_20261204/REMEDIATION_AND_VALIDATION.md`.

To re-check the run history yourself (read-only): `gh api repos/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/workflows/daily-sec-monitor.yml/runs --jq '.workflow_runs[] | [.id, .event, .head_sha[0:7], .conclusion, .created_at] | @tsv'`. A scheduled run shows the event `schedule`.

*Earlier statuses, kept for history:* on 4 December 2026, 04:41 UTC the monitor was recorded as not operational (environment and secrets not configured at that check; zero scheduled runs).

*Status as recorded on 3 December, kept for history:*

**Status (2026-12-03, 22:00 UTC):** **implemented, tested, merged into `main` (PR #65, `f3b5d49`) and scheduled.** GitHub starts it at 00:30 UTC daily. It writes to production only once the owner creates the `production-monitor` environment with its 13 secrets (`uv run --locked python tools/setup_production_monitor_env.py --apply`, which copies them from the Render service without displaying them); until then each run stops at its secrets check (exit 78) and writes nothing. No run has written to production yet. The details are in `docs/operations/`:
* `daily_sec_monitoring.md`;
* `conditional_filing_processing.md`;
* `sec_refresh_failure_recovery.md`;
* `scheduler_and_security.md`.

| Aspect | How it works |
|---|---|
| Code and entry point | `cii/cli/daily_monitor.py` (`python -m cii.cli.daily_monitor`). It reuses the existing availability service, `HttpSecClient`, job queue, `Worker`, ingestion and incremental index build. It adds no new database table or migration. |
| Scheduler | GitHub Actions, `.github/workflows/daily-sec-monitor.yml`: cron `30 0 * * *` (00:30 UTC = 06:00 Asia/Kolkata) plus manual `workflow_dispatch`. It runs only on `main`, in the `production-monitor` environment, with `permissions: contents: read`, a concurrency group (a second run waits; a running one is never cancelled by it), a 300-minute time budget for the monitor and a 345-minute job timeout (raised from 150 minutes by PR #76 after run 47280044395 measured the pre-fix pace). |
| Environment variables | Non-secret settings are in the workflow file. The 13 secrets are listed in `scheduler_and_security.md`: worker database role, database CA, SEC contact, object store, Qdrant, IIT embeddings. CA bundles are passed as `*_PEM` secrets and written to `0600` files at run time. |
| Permissions | Database role `cii_worker`, never the migrator. Qdrant writes are allowed only to `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`. No pull-request trigger can read the secrets. |
| Run identity | Each run has a run id (UUID) in its report. The workflow artifact is named `daily-sec-monitor-<GitHub run id>`. Each run's lock is one never-due `ingestion_job` row (requester `daily-monitor:lock`, key `daily-sec-monitor:run:<n>`, subject `daily-sec-monitor:<UTC date>`), leased by id. The report includes its job id and run number. Downstream jobs have keys `filing_ingest:<accession>` and `index_build:<index>:<accession>` (daily retries add `:retry-<date>`), so a rerun never duplicates work. |
| Outcomes | Per issuer: CIK, HTTP status, `availability_run` id, tier, failure code, detected changes and decisions. Per run: `succeeded` (exit 0), `partial` (3), `failed` (1), `skipped` (0), `refused` (78). The report goes to the workflow step summary and a 90-day artifact (`--summary-json`, `--report-md`). |
| Recovery | `sec_refresh_failure_recovery.md`. A failed, partial or interrupted day stays open, so a rerun does it again. A failed index build, or an ingest that failed for a cause that clears by itself (such as a missing document), is retried once a day. Any other failed ingest waits for an operator, who then reruns with `retry_failed_ingests`. No restore, rollback, deletion or rebuild is ever automatic. |
| Disable / enable | Actions → **Daily SEC monitor** → ⋯ → **Disable workflow** or **Enable workflow**. Removing the environment secrets also stops real runs, visibly. |

**Safe local execution:**
* The offline tests need no credentials and no network: `uv run --locked pytest tests/integration_app/test_daily_monitor.py`. They drive the real monitor over a scripted SEC server, a local database and an in-process index.
* Against a local stack (`docker compose up`), `python -m cii.cli.daily_monitor --dry-run` selects issuers and inspects the queue. It makes no SEC request and no write.
* A real run requires `--acknowledge-write-set`. In production it also requires `--confirm-production`; without them the command refuses (exit 78). Do not point a local run at the production database.

## 8. Verified clean-checkout run (2026-12-03, deployed commit)

**Current totals (4 December 2026).** `main` at `b71d938` adds the daily monitor's two fixes (PR #76, batched filing upsert; PR #77, cancel and timeout forwarding) and PR #78 (the Company Facts projection resolves its accessions in one registry read), with their tests. CI run 47312205851 checked it out fresh on GitHub's runners and passed 5 of 5 jobs: **PostgreSQL 16 and 17: 6,821 passed each**; unit: 6,601 passed and 220 skipped (database-only tests skip without a database); security scans and the production image passed. On `d9add90` (CI run 47292114305): 6,816 each. The record below is the manual clean-clone run of 3 December on the deployed commit, kept as recorded.

Run on 2026-12-03 at 21:47–21:55 UTC against the then-final `main` commit, which is also the deployed one.

| Step | Result |
|---|---|
| `git clone` from GitHub, checkout `59e2b231c6358fa75532538f4db152863b160660` (0 modified files) | ok |
| `uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12` | ok (the machine's uv package cache was warm, so it took under a second) |
| `ruff check cii app tests tools api_contract` | All checks passed |
| `python -m mypy cii` | no issues, 253 files |
| `tools/export_openapi.py --check`, `python -m cii.api.openapi --check`, `python -m cii.contracts.export --check` | all current |
| `pytest -W error` with `CII_TEST_DATABASE_URL` (PostgreSQL 16, loopback) | **6,809 passed**, 0 failed (6 min 27 s) |

CI on the same commit (run 47210371931, a fresh checkout on GitHub's runners) passed 5 of 5 jobs:
* PostgreSQL 16 and PostgreSQL 17: 6,809 passed each;
* unit: 6,594 passed and 215 skipped (the database-only tests skip without a database);
* security scans and the production image also passed.

An earlier clean clone (2026-12-03, at `6ca0b47`, then moved to `0b89aaa`) also started `tools/dev_synthetic_backend.py` and `streamlit run app/main.py`. A browser session asked a question; the answer rendered 3 citations, and its trace rendered with no exception and no console error. External services that need credentials are listed in section 6.
