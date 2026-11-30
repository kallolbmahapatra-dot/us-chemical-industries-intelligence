# Local development

How to run the whole CII application on one machine: the Streamlit UI, the FastAPI backend, PostgreSQL, the job
worker and local object storage. Nothing here contacts SEC, IIT, Qdrant or Supabase unless you configure those
providers yourself **and** enable their live-operation gates (see [PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md)).

| You want to… | Command | Open |
|---|---|---|
| Start the complete local application | `docker compose up --build` | UI http://127.0.0.1:8501 · API http://127.0.0.1:8000 |
| See every workflow work with data, no credentials (mock provider mode) | `docker compose --profile demo up --build demo-api demo-ui` | UI http://127.0.0.1:8601 · API http://127.0.0.1:8100 |
| Look at the UI alone over its built-in mock backend | `docker compose --profile ui-mock up --build ui-mock` | UI http://127.0.0.1:8701 |
| Stop and delete local data | `docker compose --profile demo --profile ui-mock down --volumes` | |

Requirements: Docker Engine with Compose v2.24 or later (for `env_file: required: false`). Every host port binds to
`127.0.0.1` only.

## 1. The complete local application (`docker compose up --build`)

Start-up order, enforced by health checks and `depends_on` conditions:

```
certs (one-shot)  ─►  postgres (healthy)  ─►  migrate (one-shot, must succeed)  ─►  api (healthy)  ─►  worker, ui
```

| Service | What it is | Notes |
|---|---|---|
| `certs` | Generates a throwaway local CA and a server certificate (`docker/make-local-certs.sh`) into the `certs` volume. | The backend always connects to PostgreSQL with `sslmode=verify-full`; there is no setting to weaken it, so the local database gets real TLS. |
| `postgres` | PostgreSQL 16 (digest-pinned image) with TLS on. | Trust authentication inside the compose network only; its port is **not** published to the host. Data in the `pgdata` volume. |
| `migrate` | `tools/local_db_bootstrap.py`: creates the four roles (`cii_migrator`, `cii_worker`, `cii_app`, `cii_eval`) and the `cii` database, then applies every migration (0001–0017) as `cii_migrator`. | Refuses to run unless `CII_ENVIRONMENT=local` and the target host is `postgres`/loopback. It is **not** the operator migration path for shared databases (that stays `alembic upgrade head` with `CII_MIGRATION_CONFIRM_DATABASE`, an owner-authorized action). |
| `api` | `python -m cii.api.main` as role `cii_app`. Serves the canonical public API v1 under `/api/v1`, the internal routes under `/api/internal/v1` (on outside production), and the probes `/health/live`, `/health/ready`. | Artifacts go to the local object store (`objects` volume). The session HMAC key comes from `.env` if set, otherwise a random key per container run (`docker/local-api.sh`): anonymous sessions end when the API restarts. |
| `worker` | `python -m cii.cli.worker` as role `cii_worker`. | Processes jobs (availability refresh, ingestion, index builds). With SEC egress off (the default) a job that needs SEC fails with `SEC_EGRESS_LOCK_HELD` (failure `egress_not_authorized`), visibly, without a request. |
| `ui` | `streamlit run app/main.py`, live mode against the API. | Shares the API container's network namespace so it reaches the API on loopback (the UI accepts plain http only for a loopback backend). |

What you will see without any provider configuration: the UI opens, the visitor advisory and session flow work, the
system status page shows the database as reachable over verified TLS and the model, index and SEC components as
*not configured*, research shows *unavailable* with the reason, and the catalogue is empty (no issuer has been
discovered, because SEC access is off). That is the honest state of an unconfigured deployment. Use the `demo` profile
to exercise the workflows with data.

To use real providers, copy `.env.example` to `.env` (never committed), fill in what you are authorized to use, and
restart. The `api` and `worker` services read `.env`; see [PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md).

## 2. Mock provider mode (`--profile demo`)

`tools/dev_synthetic_backend.py` runs the **real backend code** — composition root, catalogue, eligibility,
availability, registry, ingestion and chunking, dense units, indexing, hybrid retrieval, the deterministic finance
engine, the LangGraph agent with guardrails and critic, and the canonical API — over synthetic, offline providers:

* SEC is the scripted fake over the synthetic fixtures (`tests/fixtures/sec`, `tests/fixtures/ingestion`), with two
  invented issuers, *SYNTHETIC POLYMERS CORP* (CIK 0009990001) and *SYNTHETIC COATINGS INC* (CIK 0009990003);
* Qdrant is the in-process HTTP fake and embeddings are deterministic fake vectors;
* the chat model is a deterministic stand-in with **no language model**: it plans a retrieval over the issuers in
  scope and answers with the first sentence of the best evidence passage, cited. Answers show the mechanics (scope,
  retrieval, citations, critic, abstention), not model quality;
* storage is in memory; everything is lost on exit. It refuses `CII_ENVIRONMENT=production`.

Questions the synthetic filings can answer: environmental permits and emissions monitoring, recovered-solvent demand,
raw materials. Other questions abstain with "not enough evidence" — by design: retrieval drops passages that cover
less than 30 % of the question's content terms instead of inventing an answer.

The same backend runs without Docker:

```bash
uv sync --locked --extra dev --extra tokenizer --extra ui
uv run python tools/dev_synthetic_backend.py --port 8000
CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 uv run streamlit run app/main.py
```

## 3. Without Docker

```bash
uv sync --locked --extra dev --extra tokenizer --extra ui          # Python 3.12
uv run streamlit run app/main.py                                     # UI over its mock backend (CII_UI_API_MODE=mock)
CII_SESSION_HMAC_KEY=<at least 32 random characters> uv run python -m cii.api.main   # API, in-memory storage
```

Without `CII_DATABASE_URL` the backend uses in-memory repositories. With a database URL it needs a PostgreSQL that
serves TLS with a certificate your `CII_DATABASE_SSL_ROOT_CERT` verifies.

## 4. Tests and checks (what CI runs)

```bash
uv run python -W error -m pytest -W error                                   # ~5,500 tests; database tests skip
docker run -d --name cii-test-pg -p 127.0.0.1:54329:5432 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run python -W error -m pytest -W error
uv run ruff check cii app tests tools api_contract && uv run python -m mypy cii
uv run python tools/export_openapi.py --check && uv run python -m cii.api.openapi --check && uv run python -m cii.contracts.export --check
```

The full-application suite alone (UI client against the composed backend, Workflows 1–7):

```bash
uv run python -W error -m pytest -W error tests/integration_app
```

The browser journey (Chromium, against the `demo` profile): `docs/implementation/evidence/integration/journey.js`.

## 5. Images

`docker/Dockerfile` builds one local development image for every service: digest-pinned `python:3.12-slim`, the
hash-locked `uv.lock` set (runtime + UI + tokenizer extras, no dev tools), a non-root user. It is not a production
image: it contains the synthetic test fixtures the demo profile needs. Behind a TLS-intercepting proxy, see
[TROUBLESHOOTING.md](TROUBLESHOOTING.md#building-behind-a-tls-intercepting-proxy).
