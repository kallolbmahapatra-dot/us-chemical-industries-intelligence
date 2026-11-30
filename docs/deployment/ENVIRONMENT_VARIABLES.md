# Environment variables

Status: prepared with the deployment branch `deployment/production-hosting-20261125`. **No value of any variable
is recorded here or anywhere in Git.** Names, meanings and defaults only. A test
(`tests/unit/deploy/test_deployment_artifacts.py`) fails if the code reads a `CII_*` variable that this page does not list.

How to read the table

* **Secret?** `yes` means the value must be entered through the hosting provider's secret manager (see
  `SECURITY_CHECKLIST.md`), never into Git, an issue, a chat message, a log, or an image. `config` is
  ordinary configuration; `cert` is a public certificate that is still kept out of Git (the project rule).
* **Req.** `P` = required for the production `web` service to start safely; `W` = also required by the `worker`;
  `F` = needed for a feature (the process starts without it, and the feature stays off and says so);
  `–` = optional.
* The start-up guard (`python -m cii.deploy.entrypoint check`) reports every unsafe or missing setting by
  variable name, never by value.

## 1. Runtime selection and logging

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_ENVIRONMENT` | config | P | `production` for the live service. Also `staging`, `local`, `test`. In `production` the guard refuses unsafe settings and the UI refuses mock mode. The production image sets it to `production`. |
| `CII_LOG_LEVEL` | config | – | `INFO` (default). `DEBUG` is refused in production. |
| `CII_SEC_USER_AGENT_ORG` | config | P | Organisation name for the SEC fair-access `User-Agent`. |
| `CII_SEC_USER_AGENT_EMAIL` | config | P | Monitored contact address for the SEC `User-Agent`. A placeholder is refused once SEC egress is authorised. |

## 2. IIT chat service (Qwen) and IIT embedding service (BGE): two services, two keys, two CAs

The two services never share a key or a certificate. Neither variable group falls back to the other.

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_IIT_BASE_URL` | config | – | Chat base URL; default is the group's documented endpoint. HTTPS only. |
| `CII_IIT_MODEL` | config | – | `Qwen/Qwen3-8B` (default). |
| `CII_IIT_CHAT_DISABLE_THINKING` | config | – | Appends Qwen3's `/no_think` soft switch to the last user turn so a reasoning trace cannot spend the small output caps. Default `true` for `Qwen/Qwen3*` models, else `false`. |
| `CII_IIT_API_KEY` | **yes** | F | Chat group key. Without it, research chat is off. |
| `CII_IIT_CA_BUNDLE_PATH` | cert | F | Path to the chat CA file. In the container prefer `CII_IIT_CA_BUNDLE_PEM`. |
| `CII_IIT_CA_BUNDLE_PEM` | cert | F | PEM text (or base64 of it) of the **chat** CA. The entrypoint writes it to a private `0600` file and sets the path variable. Set this or the path, never both. |
| `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` | config | F | Measured context window of the chat model. **No default; owner decision.** Research chat stays off while unset. |
| `CII_IIT_CHAT_MAX_RETRIES` | config | – | Retries for a temporary 429/503 after 2, 4, 8 s. Default 3, maximum 5. |
| `CII_IIT_CHAT_QUEUE_WAIT_SECONDS` | config | – | How long a request may wait for its turn (one active request per key). Default 120. |
| `CII_IIT_CHAT_REQUESTS_PER_MINUTE` | config | – | Pacing below the provider's 60 per minute. Default 60. |
| `CII_IIT_CONNECT_TIMEOUT_SECONDS` | config | – | Default 10. |
| `CII_IIT_EMBEDDING_BASE_URL` | config | – | Embedding base URL (a different port from chat). HTTPS only. |
| `CII_IIT_EMBEDDING_MODEL` | config | – | Canonical identity `BAAI/bge-small-en-v1.5` recorded in index manifests. |
| `CII_IIT_EMBEDDING_WIRE_MODEL` | config | – | Name the service expects in the request, `bge-small-en-v1.5`. |
| `CII_IIT_EMBEDDING_DIMENSIONS` | config | – | `384`. |
| `CII_IIT_EMBEDDING_TIMEOUT_SECONDS` | config | – | Default 30. |
| `CII_IIT_EMBEDDING_API_KEY` | **yes** | F | Embedding key. A different credential from the chat key. |
| `CII_IIT_EMBEDDING_CA_BUNDLE_PATH` | cert | F | Path to the embedding CA file. |
| `CII_IIT_EMBEDDING_CA_BUNDLE_PEM` | cert | F | PEM text of the **embedding** CA (a different CA from chat). Set this or the path. |

TLS verification is always on; there is no setting to turn it off.

## 3. Qdrant Cloud (rebuildable retrieval index)

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_QDRANT_URL` | config | F | Cluster endpoint, HTTPS. Retrieval is off without it. |
| `CII_QDRANT_API_KEY` | **yes** | F | Qdrant API key. Held by the backend only; the UI process never receives it. |
| `CII_QDRANT_COLLECTION` | config | F | Collection name (`cii_` prefix, lower case). Default `cii_dev_v1`. The production name follows the Qdrant spec decision. |
| `CII_QDRANT_DENSE_VECTOR_NAME` | config | – | `dense`. |
| `CII_QDRANT_DENSE_MODEL` | config | – | `BAAI/bge-small-en-v1.5`. |
| `CII_QDRANT_DENSE_DIMENSIONS` | config | – | `384`. |
| `CII_QDRANT_LEXICAL_MODE` | config | – | `qdrant_fulltext_bm25`. |
| `CII_QDRANT_TIMEOUT_SECONDS` | config | – | Default 10. |
| `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` | config | – | **Live-write gate.** Writes are refused unless this names the exact collection. Leave empty until the owner authorises writes to one named collection. |
| `CII_PREFLIGHT_TIMEOUT_SECONDS` | config | – | Timeout of the owner-run preflight checks. Default 10. |

## 4. D06 dense units (owner decisions; no defaults)

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_DENSE_UNIT_TOKEN_BUDGET` | config | F | Application token budget per dense unit (16 to 511). Owner decision; the working suggestion is in the backend decision register. |
| `CII_BGE_TOKENIZER_PATH` | config | F | Path to the pinned tokenizer file. It must ship with the deployment (owner decision on how; see `DEPLOYMENT_GUIDE.md`). |
| `CII_BGE_TOKENIZER_SHA256` | config | F | SHA-256 of that file, verified before use. |
| `CII_DENSE_LAYOUT` | config | F | `multivector_maxsim` or `single_vector`. Owner decision. |

## 5. Supabase PostgreSQL

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_DATABASE_URL` | **yes** | P | Session-pooler URL (port 5432), never the transaction pooler (6543). Role `cii_app` for the web service, `cii_worker` for the worker. No query parameters: CII sets `sslmode=verify-full` and timeouts itself. |
| `CII_DATABASE_SSL_ROOT_CERT` | cert | P | `system` (default) or a path to the provider CA file. Supabase needs its CA, so use the PEM variable below in the container. |
| `CII_DATABASE_SSL_ROOT_CERT_PEM` | cert | P | PEM text of the Supabase CA. The entrypoint writes it to a private file and sets the path variable. Set this or the path. |
| `CII_DATABASE_CONNECT_TIMEOUT_SECONDS` | config | – | Default 10. |
| `CII_DATABASE_STATEMENT_TIMEOUT_MS` | config | – | Default 30000. |
| `CII_MIGRATION_DATABASE_URL` | **yes** | – | `cii_migrator` URL, set **only** for an owner-authorised migration run, never on the web or worker service. |
| `CII_MIGRATION_CONFIRM_DATABASE` | config | – | The exact database name, as a second confirmation for a migration run. |
| `CII_LOCAL_DB_ADMIN_URL` | config | – | Local compose bootstrap only; the tool refuses anything but a local database. |

## 6. Supabase Storage (S3-compatible, private bucket)

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_OBJECT_STORE_PROVIDER` | config | P | `s3` (default). `local` is refused in production. |
| `CII_OBJECT_STORE_ENDPOINT_URL` | config | P | `https://<project-ref>.supabase.co/storage/v1/s3`. |
| `CII_OBJECT_STORE_REGION` | config | P | The project's region. |
| `CII_OBJECT_STORE_BUCKET` | config | P | Name of the **private** bucket, which must already exist (CII never creates buckets). |
| `CII_OBJECT_STORE_ACCESS_KEY_ID` | **yes** | P | S3 access key id for that bucket. |
| `CII_OBJECT_STORE_SECRET_ACCESS_KEY` | **yes** | P | S3 secret access key. |
| `CII_OBJECT_STORE_TIMEOUT_SECONDS` | config | – | Default 60. |
| `CII_OBJECT_STORE_LOCAL_ROOT` | config | – | Local development only. |
| `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET` | config | – | **Live-write gate.** Uploads are refused unless this equals the bucket. Leave empty until the owner authorises uploads. |

## 7. SEC access (gated)

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_SEC_EGRESS_AUTHORIZED` | config | – | **Live gate.** `false` by default: no SEC request is made. Set to `true` only with the owner's approval. |
| `CII_SEC_REQUESTS_PER_SECOND` | config | – | Shared limiter, default 5, maximum 9 (below the SEC limit). |
| `CII_DISCOVERY_SEED_CIKS` | config | – | Comma-separated CIKs discovery scans besides known and nominated issuers (each still passes the eligibility rules). Empty by default; the bootstrap uses `config/discovery_seed_issuers.v1.yaml` when unset. |

## 8. Public API (anonymous visitors, advisory, limits)

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_SESSION_HMAC_KEY` | **yes** | P | At least 32 characters; derives opaque visitor references. No default. On Render it is generated by the platform. Changing it ends all anonymous sessions. |
| `CII_API_CORS_ORIGINS` | config | – | Exact https origins allowed by CORS. **Leave empty** in the supported topology: the browser never calls the API (only the UI server does), so no browser origin needs access. |
| `CII_API_MAX_REQUEST_BYTES` | config | – | Default 32768. |
| `CII_API_REQUESTS_PER_MINUTE` | config | – | Per-visitor limit across API routes. Default 60. |
| `CII_API_SESSION_QUESTIONS_PER_HOUR` | config | – | Questions per visitor session per hour. Default 20. |
| `CII_API_SESSION_TTL_HOURS` | config | – | Default 24. |
| `CII_API_TRUSTED_PROXY_HOPS` | config | – | Trusted proxies in front of the API (0 to 5). In the `web` role the entrypoint sets 1 when `CII_UI_TRUSTED_PROXY_HOPS` is positive. Never enable for an API reachable from the internet. |
| `CII_API_ADVISORY_VERSION` | config | – | `advisory.v1`. |
| `CII_API_INTERNAL_ROUTES_ENABLED` | config | P | Must be `false` in production (the guard refuses `true`). |
| `CII_API_HOST` | config | – | Bind address. The `web` role forces `127.0.0.1`; a standalone `api` role defaults to `0.0.0.0`. |
| `CII_API_PORT` | config | – | Default 8000 (loopback in the `web` role). A standalone `api` role takes the platform's `PORT`. |

## 9. UI (Streamlit)

The UI process never receives any variable of sections 2 to 8: the entrypoint gives it an allow-listed environment.

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_UI_API_MODE` | config | P | Forced to `live` by the entrypoint. `mock` is refused in production. |
| `CII_API_BASE_URL` | config | – | Set by the entrypoint to the loopback API in the `web` role. Set it yourself only for a separately deployed API (https required). |
| `CII_UI_API_TIMEOUT_S` | config | – | Default 20. |
| `CII_UI_CA_BUNDLE_PATH` | cert | – | Private CA for an https API; normally unused. |
| `CII_UI_TRUSTED_PROXY_HOPS` | config | – | Proxies in front of the UI whose `X-Forwarded-For` entry is trusted (0 to 5). `0` forwards no visitor address, so the API cannot tell visitors apart. Measure it once (see `DEPLOYMENT_GUIDE.md`). |
| `CII_UI_DIAGNOSE_FORWARDED_FOR` | config | – | `false` (default). Set `true` **temporarily** to measure the proxy chain: each new browser session logs one warning line with the *number* of `X-Forwarded-For` entries (never an address). Turn it off again afterwards. |
| `CII_UI_PORT` | config | – | Public port of the UI; falls back to the platform's `PORT`, then 8501. |
| `PORT` | config | – | Provided by the hosting platform; the public UI listens on it. |
| `STREAMLIT_*` | config | – | Streamlit's own settings may be passed through (the UI process receives them). |

## 10. Container runtime

| Variable | Secret? | Req. | Meaning and default |
|---|---|---|---|
| `CII_CONTAINER_ROLE` | config | – | Overrides the container's role argument (`web`, `api`, `ui`, `worker`, `check`, `bootstrap`); unset = the image command. Lets the role be switched by configuration on platforms without a per-service command. |
| `CII_RUNTIME_SECRETS_DIR` | config | – | Where the entrypoint writes certificate files (`/run/cii`, mode 0700). |
| `CII_WORK_DIR` | config | – | Process-private scratch directory for SEC staging and response cache (`/tmp/cii-work` in the image). |
| `CII_WORKER_HEARTBEAT_FILE` | config | – | The worker's liveness file (`/tmp/cii-worker.heartbeat`). |
| `CII_WORKER_DATABASE_URL` | **secret** | bootstrap | `bootstrap` role only: the `cii_worker` connection (ingestion writes tables `cii_app` may only read). Replaces `CII_DATABASE_URL` in that process. |
| `CII_BOOTSTRAP_CENSUS` | config | – | `bootstrap` role: `true` discovers the issuer universe from SEC's bulk `submissions.zip` census (ADR-0006: SIC 2800-2899 without pharmaceuticals, plus the supplemental SICs of `config/eligibility_rules.v1.2.yaml`); default `false` uses the seed CIK list. The nominated issuers of `config/issuer_nominations.v1.csv` are applied in both modes. Needed for the full 100+ company universe. |
| `CII_BOOTSTRAP_FORMS` | config | – | `bootstrap` role: form families to ingest per issuer, `10-K` (default) and/or `10-Q`. |
| `CII_BOOTSTRAP_PER_FORM` | config | – | `bootstrap` role: most recent original filings per form family (default 1). |
| `CII_BOOTSTRAP_MAX_ISSUERS` | config | – | `bootstrap` role: limit on issuers evaluated (default: every seed issuer). |
| `CII_BOOTSTRAP_SMOKE_QUESTION`, `CII_BOOTSTRAP_SMOKE_CIK` | config | – | `bootstrap` role: the research question asked once after activation, and the issuer it is scoped to (default Dow Inc.). |
| `CII_BOOTSTRAP_STAGE` | config | – | `bootstrap` role, **required** (2026-11-30): one of `preflight` (provider checks, cgroup memory/CPU limits, free temp disk, Qdrant collection inventory; writes nothing), `corpus` (discovery, reviews, availability, ingestion; no index operation), `index` (create/build/verify the index; the serving index is unchanged), `probe` (read-only retrieval check of the new and the serving index with `config/acceptance/retrieval_probe_queries.v1.json`), `activate` (explicit activation, see below), `smoke`. Unset or unknown: the role does nothing and reports the error. |
| `CII_BOOTSTRAP_INDEX_ID` | config | – | `bootstrap` role: the index the `index` and `activate` stages work on (default `c2_v1_e2`; its `e<N>` must equal the code's dense generation). |
| `CII_BOOTSTRAP_ACTIVATE_INDEX` | config | – | `bootstrap` role, `activate` stage: must name exactly the index to activate. Activation also requires a matching dense generation (planner, serializer, tokenizer id, budget, layout) and a passing re-verification; the previous serving index is kept. |
| `CII_INGEST_CHUNKERS` | config | – | Chunkers the ingestion runs when a caller passes none: comma-separated, must include `c2_section_recursive_v1` (the cited chunker). Empty (default) = C1, C2 and C3 (the chunker evaluation needs all three). Production sets `c2_section_recursive_v1` to stay inside the Supabase Free database quota; C1/C3 are rebuildable from the stored artifacts. |
| `CII_DISCOVERY_TRACK_INACTIVE_FILINGS` | config | – | `true` (default): discovery stores the filing-row history of every discovered issuer. `false` (production, free-tier capacity): an issuer that is not SEC-active is recorded with its status and submissions snapshot but without filing rows, which no research, availability or catalogue view of an inactive issuer reads. |
