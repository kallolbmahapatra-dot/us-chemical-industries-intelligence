# Provider configuration and the environment-variable matrix

Every setting is a process environment variable. Locally they come from an **untracked** `.env` (copied from
`.env.example`, which holds names and placeholders only); in a deployment, from the platform's secret store. The UI
reads only the five `CII_UI_*`/`CII_API_BASE_URL`/`CII_ENVIRONMENT` variables and never a provider credential
(enforced by `tests/unit/test_ui_architecture.py`).

## Rules that apply to every provider

* Never print, log or commit a key; never put one in a URL, a test fixture, documentation or an issue. Secrets are
  `repr=False` in `Settings` and registered with the log redactor.
* TLS verification is always on. There is no setting to disable it; fix the CA file instead.
* The IIT chat and embedding services are **separate**: separate URL, key and CA file. Neither falls back to the other.
* Live operations are off until an explicit gate names them (table below). Each gate refuses before any request.
* The anonymous visitor's session token is a bearer credential sent only in `X-CII-Session` (ADR-0018).

## Live-operation gates (all off by default)

| Gate | Enables | Owner authorization needed |
|---|---|---|
| `CII_SEC_EGRESS_AUTHORIZED=true` | Worker requests to SEC EDGAR (discovery, submissions, Company Facts, filing documents). Requests never come from the API request path. | Yes (ADR-0017). Also set the real `CII_SEC_USER_AGENT_ORG`/`_EMAIL` (SEC fair-access policy). |
| `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=<bucket>` | Uploads to that exact Supabase Storage bucket (must equal `CII_OBJECT_STORE_BUCKET`). CII never creates buckets or public URLs. | Yes. |
| `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=<name>` | Create/index/upsert/delete on that exact Qdrant collection. Reads and health checks need no gate. | Yes. |
| `CII_MIGRATION_CONFIRM_DATABASE=<db name>` + `CII_MIGRATION_DATABASE_URL` | `alembic upgrade head` against that database. | Yes, for any shared or production database. (The local compose stack uses `tools/local_db_bootstrap.py`, which accepts only the local container.) |

Research chat additionally stays unavailable until the owner supplies the D06 values (`CII_DENSE_UNIT_TOKEN_BUDGET`,
`CII_BGE_TOKENIZER_PATH` + `_SHA256`, `CII_DENSE_LAYOUT`) and the measured `CII_IIT_CHAT_MAX_CONTEXT_TOKENS`.
`GET /api/v1/capabilities` and `/api/v1/system/status` say which piece is missing.

## Environment-variable matrix

Columns: **Who** reads it (API, worker, UI, tools); **Secret** (never commit); **Default** (blank = none).

### Process and logging

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_ENVIRONMENT` | all | | `local` | `local`, `test`, `staging` or `production`. Production refuses the UI's mock mode and the synthetic backend, and turns the internal routes off by default. |
| `CII_LOG_LEVEL` | API, worker | | `INFO` | Redacted JSON logs on stderr. |
| `CII_WORK_DIR` | API, worker | | private temp dir | SEC staging files and response cache. |

### Public API (ADR-0017 D-01, ADR-0018)

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_SESSION_HMAC_KEY` | API | **yes** | — (required) | ≥ 32 characters. Keys the hash of anonymous session tokens and client addresses. Local compose generates one per run when unset. |
| `CII_API_ADVISORY_VERSION` | API | | `advisory.v1` | Must equal `config/visitor_advisory.v1.yaml` `version`. |
| `CII_API_CORS_ORIGINS` | API | | empty | Exact browser origins; no wildcard. The Streamlit UI calls the API server-side and needs none. |
| `CII_API_MAX_REQUEST_BYTES` | API | | `32768` | Body size limit (413). |
| `CII_API_REQUESTS_PER_MINUTE` | API | | `60` | Per-client limit, keyed hash of the address (429 `RATE_LIMITED`). Health probes are exempt. **A6: value pending owner approval.** |
| `CII_API_SESSION_QUESTIONS_PER_HOUR` | API | | `20` | Per-session question limit (429 `SESSION_RATE_LIMITED`). **A6.** |
| `CII_API_SESSION_TTL_HOURS` | API | | `24` | Session expiry after last activity (410 `SESSION_EXPIRED`). **A6.** |
| `CII_API_TRUSTED_PROXY_HOPS` | API | | `0` | Reverse proxies whose `X-Forwarded-For` entry is trusted. |
| `CII_API_INTERNAL_ROUTES_ENABLED` | API | | on, except production | Mounts the backend's original routes under `/api/internal/v1`. |
| `CII_API_HOST`, `CII_API_PORT` | API | | `127.0.0.1`, `8000` | Bind address of `python -m cii.api.main`. |

### SEC EDGAR

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_SEC_USER_AGENT_ORG`, `CII_SEC_USER_AGENT_EMAIL` | API, worker | | — (required) | SEC fair-access User-Agent. Use the owner-approved monitored contact before enabling egress. |
| `CII_SEC_REQUESTS_PER_SECOND` | worker | | `5` | Shared limiter; hard ceiling 9/s. |
| `CII_SEC_EGRESS_AUTHORIZED` | worker | | `false` | Gate (above). |

### IIT chat — Qwen/Qwen3-8B (port 1034)

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_IIT_BASE_URL` | API | | `https://103.42.50.41:1034/v1` | HTTPS only; redirects refused. |
| `CII_IIT_MODEL` | API | | `Qwen/Qwen3-8B` | |
| `CII_IIT_API_KEY` | API | **yes** | — | Chat key only. |
| `CII_IIT_CA_BUNDLE_PATH` | API | | — | Local path to the chat CA (`vm04-ca.crt`), outside Git. |
| `CII_IIT_CONNECT_TIMEOUT_SECONDS` | API | | `10` | |
| `CII_IIT_CHAT_MAX_RETRIES` | API | | `3` | Retries of temporary 429/503 after 2, 4 and 8 s. |
| `CII_IIT_CHAT_QUEUE_WAIT_SECONDS` | API | | `120` | How long a call may wait for the single active slot of the shared key. |
| `CII_IIT_CHAT_REQUESTS_PER_MINUTE` | API | | `60` | Pacing (1–60). |
| `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` | API | | — | Measured context window. Research stays off until set. |

### IIT embeddings — BAAI/bge-small-en-v1.5 (port 1035)

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_IIT_EMBEDDING_BASE_URL` | API, worker | | `https://103.42.50.41:1035/v1` | Separate service. |
| `CII_IIT_EMBEDDING_API_KEY` | API, worker | **yes** | — | The embedding service's own key; never the chat key. |
| `CII_IIT_EMBEDDING_CA_BUNDLE_PATH` | API, worker | | — | `vm02-ca.crt` (from the embedding access bundle), outside Git. |
| `CII_IIT_EMBEDDING_MODEL` | API, worker | | `BAAI/bge-small-en-v1.5` | Identity recorded in index manifests. |
| `CII_IIT_EMBEDDING_WIRE_MODEL` | API, worker | | `bge-small-en-v1.5` | Model name sent in the request. |
| `CII_IIT_EMBEDDING_DIMENSIONS` | API, worker | | `384` | Validated on every vector. |
| `CII_IIT_EMBEDDING_TIMEOUT_SECONDS` | API, worker | | `30` | Batches of at most 16 inputs, each ≤ 512 model tokens. |

### D06 dense units and tokenizer (owner gates)

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_DENSE_UNIT_TOKEN_BUDGET` | worker | | — | Approved application budget below 512 (suggested 480; not approved). |
| `CII_BGE_TOKENIZER_PATH`, `CII_BGE_TOKENIZER_SHA256` | worker | | — | Pinned `tokenizer.json` and its hash; never downloaded at run time. |
| `CII_DENSE_LAYOUT` | API, worker | | — | `multivector_maxsim` (recommended) or `single_vector`. |

### Qdrant (rebuildable retrieval index)

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_QDRANT_URL` | API, worker | | — | Cluster URL (supplied locally, not committed). |
| `CII_QDRANT_API_KEY` | API, worker | **yes** | — | |
| `CII_QDRANT_COLLECTION` | API, worker | | `cii_dev_v1` | |
| `CII_QDRANT_DENSE_VECTOR_NAME`, `_DENSE_MODEL`, `_DENSE_DIMENSIONS`, `_LEXICAL_MODE` | API, worker | | `dense`, `BAAI/bge-small-en-v1.5`, `384`, `qdrant_fulltext_bm25` | Payload/schema identity (AMB-08). |
| `CII_QDRANT_TIMEOUT_SECONDS` | API, worker | | `10` | |
| `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` | worker | | — | Gate (above). |
| `CII_PREFLIGHT_TIMEOUT_SECONDS` | tools | | `10` | `python -m cii.preflight`. |

### PostgreSQL / Supabase

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_DATABASE_URL` | API (`cii_app`), worker (`cii_worker`) | **yes** (password) | — (in-memory storage) | No query parameters; session pooler (5432) or direct, never the transaction pooler (6543). |
| `CII_DATABASE_SSL_ROOT_CERT` | API, worker, tools | | `system` | `system` or a CA file path; always `sslmode=verify-full`. |
| `CII_DATABASE_CONNECT_TIMEOUT_SECONDS`, `CII_DATABASE_STATEMENT_TIMEOUT_MS` | API, worker | | `10`, `30000` | |
| `CII_MIGRATION_DATABASE_URL`, `CII_MIGRATION_CONFIRM_DATABASE` | `alembic` | **yes** / | — | Gate (above). |
| `CII_LOCAL_DB_ADMIN_URL` | `tools/local_db_bootstrap.py` | | `postgresql://postgres@postgres:5432/postgres` | Local compose only. |

### Object storage — Supabase Storage (S3-compatible) or local

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_OBJECT_STORE_PROVIDER` | API, worker | | `s3` | `s3` (Supabase Storage) or `local` (filesystem; compose uses it). |
| `CII_OBJECT_STORE_ENDPOINT_URL`, `_REGION`, `_BUCKET` | API, worker | | — | `https://<project-ref>.supabase.co/storage/v1/s3`. |
| `CII_OBJECT_STORE_ACCESS_KEY_ID`, `CII_OBJECT_STORE_SECRET_ACCESS_KEY` | API, worker | **yes** | — | |
| `CII_OBJECT_STORE_TIMEOUT_SECONDS` | API, worker | | `60` | |
| `CII_OBJECT_STORE_LOCAL_ROOT` | API, worker | | — | Directory of the local provider. |
| `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET` | worker | | — | Gate (above). |

### Streamlit UI

| Variable | Who | Secret | Default | Purpose |
|---|---|---|---|---|
| `CII_UI_API_MODE` | UI | | `mock` | `mock` (synthetic in-process data) or `live` (the API). Production refuses `mock`. |
| `CII_API_BASE_URL` | UI | | `http://127.0.0.1:8000` | Backend origin; `/api/v1` is appended. Plain http only for a loopback host. |
| `CII_UI_API_TIMEOUT_S` | UI | | `20` | Read timeout per call. |
| `CII_UI_CA_BUNDLE_PATH` | UI | | — | Private CA for an https backend. |

## Provider-documented IIT limits

Sources supplied by the owner: *Track B inference API guide* (IIT KGP Capstone, 5 November 2026) and the embedding
access bundle's *Capstone embedding API* quickstart. CII's configuration was checked against them.

| Limit | Chat — Qwen/Qwen3-8B | Embeddings — bge-small-en-v1.5 | CII |
|---|---|---|---|
| Endpoint | `https://103.42.50.41:1034/v1` for groups 046–065 (`vm04-ca.crt`); other groups use ports 1031–1033 with their own CA. A group key works only on its assigned URL. | `https://103.42.50.41:1035/v1` (`vm02-ca.crt`), `POST /v1/embeddings` | Defaults match the 1034/1035 rows. Separate keys and CAs. |
| Concurrency | 1 active request per group key (a second concurrent request gets 429); shared VM04 capacity 20 active requests | "capacity error → wait briefly and retry the batch" | FIFO queue, one active request per service and key. |
| Rate | 60 requests per minute per key | — | `CII_IIT_CHAT_REQUESTS_PER_MINUTE=60`. |
| Retries | Temporary 429/503: 2, 4 and 8 s, then stop and report | retry the batch | Bounded 2/4/8 s, `CII_IIT_CHAT_MAX_RETRIES=3`; 401 and TLS failures are not retried. |
| Context | 8,192 combined input and output tokens per call | ≤ 512 model tokens per input | `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` has no default; **8192 is the provider-documented value** (owner to set; the preflight can confirm it). |
| Output | 512 tokens by default; 1,024 maximum per call (400 above it) | 384 numbers per input | The agent asks for at most 700 (planner 400, synthesis 700); `tests/unit/agents/test_provider_limits.py` keeps every budget ≤ 1,024. |
| Batch | — | ≤ 16 texts per request; same model for indexing and search | Batches of ≤ 16, order preserved, 384-d validated. |

## Live checks the owner may run (read-only, one at a time)

These must run on a machine that can reach `103.42.50.41` directly. A Claude Code cloud session cannot: its direct
egress is refused, and its proxy neither carries non-443 HTTPS nor preserves the IIT certificate chain (it re-terminates
TLS, so the private CA could not be verified — and CII never disables verification). Each check uses the application's
own adapters and prints a JSON report with statuses and error codes only, never a key, prompt or response body.

Keep the key files outside the repository and read them into the variable, so no key appears in the shell history:

```bash
# from the repository root, after: uv sync --locked --extra dev --extra tokenizer --extra ui
export CII_SEC_USER_AGENT_ORG="Chemical Industries Intelligence (CII)" CII_SEC_USER_AGENT_EMAIL="<approved contact>"
export CII_IIT_EMBEDDING_CA_BUNDLE_PATH="$HOME/Downloads/vm02-ca.crt"
export CII_IIT_EMBEDDING_API_KEY="$(cat "$HOME/Downloads/shared-embedding-key.txt")"
uv run python -m cii.live_checks iit-embeddings --allow-iit-embedding-quota   # ONE synthetic embedding
export CII_IIT_CA_BUNDLE_PATH="$HOME/Downloads/vm04-ca.crt"
export CII_IIT_API_KEY="$(cat "$HOME/Downloads/<group-key-file>")"             # the chat (group) key
uv run python -m cii.live_checks iit-models                                      # read-only GET /models
uv run python -m cii.live_checks iit-chat --allow-iit-quota                      # ONE short completion (16 tokens)
unset CII_IIT_API_KEY CII_IIT_EMBEDDING_API_KEY
```

PowerShell: `$env:CII_IIT_EMBEDDING_API_KEY = Get-Content "$env:USERPROFILE\Downloads\shared-embedding-key.txt" -Raw`
(trim the trailing newline with `.Trim()`), and the same variable names as above.

Qdrant (`qdrant`, read-only `GET /` and the collection), PostgreSQL (`postgres`, a rolled-back health transaction) and
read-only SEC metadata follow `docs/implementation/pr5-live-verification-procedure.md`. Run one check at a time: the chat
key serves one request at a time for everyone in the group.
