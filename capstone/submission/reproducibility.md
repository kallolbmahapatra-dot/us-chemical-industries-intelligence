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

## 7. Verified clean-checkout run (2026-12-03)

| Step | Result |
|---|---|
| `git clone` from GitHub, checkout `6ca0b47` (no local modifications) | ok |
| `uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12` | ok (the machine's uv package cache was warm, so it took about 1 s) |
| `ruff check …` / `mypy cii` / three contract checks | all passed; 252 files type-checked |
| `pytest -W error` with `CII_TEST_DATABASE_URL` (PostgreSQL 16, loopback) | **6,712 passed**, 0 failed |
| Same clone at the final commit `0b89aaa`: `tools/dev_synthetic_backend.py` plus `streamlit run app/main.py` (live mode) | both healthy; a browser session accepted the advisory and asked "What risks do the companies describe?"; the answer rendered **3 citations**; "Open its trace" showed the spans, tool calls, evidence and critic with no exception and no console error |

The final commit's full suite (6,725 tests) passed locally and in CI (run 47163483767). External services that need credentials are listed in section 6.
