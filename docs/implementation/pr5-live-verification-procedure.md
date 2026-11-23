# PR #5 — Evidence Levels and Owner-Run Live Verification

**Purpose:** state precisely what is proven about the IIT chat and PostgreSQL adapters, at which
level, and how the owner verifies the rest on their own machine. **No live request was made while
preparing PR #5.** Nothing here asks the owner to share credentials, keys, connection strings or CA
files with anyone; the commands read them from the owner's local environment only.

Evidence levels used below:

| Level | Meaning |
|---|---|
| **U** — unit test | Proven against `httpx.MockTransport`, a patched driver or a stub engine, in CI. Shows CII's own logic; says nothing about the real endpoint |
| **S** — source inspection | Verified by reading the pinned library source (openai 2.54.0, httpx 0.28.1, SQLAlchemy 2.0.58, psycopg 3.3.9 / libpq 18.0.6). Shows library behaviour, not server behaviour |
| **L** — live, owner-run | Only the owner's read-only run against the real service can establish it. **Not yet done** |

## 1. IIT chat adapter (`cii/platform/models/iit_chat.py`)

| Item | What the code does | Evidence |
|---|---|---|
| SDK and transport | `openai==2.54.0` over an explicit `httpx==0.28.1` client; `max_retries=0` | Pinned in `pyproject.toml` / `uv.lock`; U: one request per call, the SDK sends through CII's client |
| Endpoint paths | `POST {CII_IIT_BASE_URL}/chat/completions`; `GET {CII_IIT_BASE_URL}/models` | U (exact URLs asserted). **L:** the IIT server actually serves these paths (A-01) |
| Request shape | `{model, messages[{role, content}], max_tokens}`; `temperature` / `response_format` only if capability flags allow (both off until measured) | U. **L:** the server accepts this body (P-CHAT-04) |
| Required response fields | `model` non-empty string; `choices[0]` object; `choices[0].message` object; `content` string **or null**; `finish_reason` string or null | U (null content is a valid empty answer, as the chat-completions schema allows). **L:** the real response shape |
| Model identifier | Request uses the configured ID; the response's `model` is returned as `model_id`; `configured_model_listed()` checks `/models` | U. **L:** the configured ID is listed and echoed (P-CHAT-03) |
| Token usage | `usage.prompt_tokens` / `completion_tokens` if valid integers, else `ceil(chars / 4)` with `estimated=True`; reasoning text counts as completion | U. **L:** whether the endpoint reports usage |
| `finish_reason` | Passed through unchanged (`stop`, `length`, …); not interpreted | U |
| Reasoning sanitation | `<think>` blocks (complete, dangling close, unterminated open) removed; `reasoning_content` / `reasoning` fields never returned; `raw_reasoning_present` flag | U. **L:** whether Qwen3 emits reasoning here (P-CHAT-10) |
| JSON handling | Non-JSON, undecodable or excessively nested bodies → `LLM_MALFORMED_JSON`; wrong shapes → `LLM_SCHEMA_INVALID` | U |
| TLS | System roots + IIT CA bundle, `CERT_REQUIRED`, hostname check, TLS ≥ 1.2; the SDK uses that client | U + S. **L:** the real certificate chains to the bundle and its SAN matches the configured host (an IP address needs an IP SAN) |
| Timeouts | connect ≤ `CII_IIT_CONNECT_TIMEOUT_SECONDS`; per-operation ≤ `timeout_s` (≤ 120 s); total deadline `timeout_s` (+ at most one blocked read) | U (including a trickling body and late headers) |
| Authentication / errors | 401/403 → `LLM_HTTP_4XX` `authentication`; 429 → `LLM_RATE_LIMITED`; context overflow → `LLM_CONTEXT_OVERFLOW`; 5xx / connection → retryable; TLS → `LLM_TLS_ERROR`; no chained library exception; key never in errors or logs | U. **L:** the real status codes the IIT server returns (P-CHAT-02) |

## 2. PostgreSQL adapter (`cii/platform/db.py`)

| Item | What the code does | Evidence |
|---|---|---|
| URL validation | Allowlist: `postgresql://user[:password]@host[:port]/db`, no query parameters, plain host name or IP, transaction pooler `*.pooler.supabase.com:6543` rejected | U (including every bypass found in review) |
| Effective libpq parameters | Only host, port, user, password, dbname come from the URL; CII adds `sslmode=verify-full`, `sslrootcert`, `connect_timeout`, `application_name=cii`, `options=-c statement_timeout=<ms>` | U (driver patched to capture the exact keyword arguments SQLAlchemy passes to `psycopg.connect`) |
| TLS `verify-full` | Always; no setting weakens it; `CII_DATABASE_SSL_ROOT_CERT` = `system` or a CA file path | U. **L:** the server certificate verifies against that root and the host name (AMB-14) |
| Client-side TLS inspection | `Connection.connection.dbapi_connection.pgconn.ssl_in_use` (TLS of CII's own link, also behind a pooler) | S (attribute path confirmed in SQLAlchemy 2.0.58 / psycopg 3.3.9 binary); U with a stub. **L:** reports `true` on the real connection |
| Read-only ordering | `SET TRANSACTION READ ONLY` is the first statement of the transaction SQLAlchemy begins for the health check | S: psycopg's `do_ping` runs in autocommit and restores it, so the pre-ping leaves no open transaction; first-connect initialisation is rolled back. U (stub records statement order). **L:** `read_only_transaction = true`; a wrong order would fail with SQLSTATE 25001 |
| `statement_timeout` applied | Read from `pg_settings` in milliseconds and compared with the configured value | U. **L:** `statement_timeout_applied = true`; `false` means a pooler dropped `options` |
| Rollback | Explicit `rollback()`, then the connection is returned | U (stub). The check issues no writes |
| Pooler compatibility | Session pooler (5432) and direct connections accepted; transaction pooler rejected; a pooler that refuses the `options` startup parameter is reported as `configuration` (not retryable) | U. **L:** run against the exact URL the application will use |
| Error classification and redaction | SQLSTATE-first classification; only the SQLSTATE is kept; URL, password, host and SQL parameters never appear | U |

## 3. Owner-run procedure

Run on the owner's machine, in a shell that has the variables from `.env.example` set from the
owner's local `.env` (never committed). The IIT CA bundle stays a local file referenced by
`CII_IIT_CA_BUNDLE_PATH`.

```bash
uv sync --locked --extra dev
```

```bash
uv run python -m cii.live_checks all
```

`all` runs three read-only checks: `iit-models`, `qdrant` and `postgres`. Each can also be run
alone (`uv run python -m cii.live_checks postgres`). The JSON report contains statuses, versions,
booleans and error codes only; it contains no secrets and can be shared with the reviewer.

| Check | Expected result | If it fails |
|---|---|---|
| `iit-models` | `status: pass`, `configured_model_listed: true` | `LLM_TLS_ERROR` → CA bundle or certificate SAN; `authentication` → key; `connection` → network path or VPN (A-03); `configured_model_listed: false` → model ID |
| `qdrant` | `status: pass`, `server_version_supported: true`, `failures: []` | `INDEX_NOT_READY` / `collection_missing` → the collection has not been created (expected until the separately approved setup step; **do not create it to make this pass**, see AMB-08); schema failures listed by name |
| `postgres` | `status: pass` with `tls_in_use: true`, `read_only_transaction: true`, `statement_timeout_applied: true`, `server_version_supported: true` | `tls` → set `CII_DATABASE_SSL_ROOT_CERT` to the provider CA file; `configuration` or `statement_timeout_applied: false` → the pooler does not pass `options`; `authentication` → role or password |

Optional, uses IIT quota (one completion of at most 16 tokens):

```bash
uv run python -m cii.live_checks iit-chat --allow-iit-quota
```

Expected: `status: pass`; record `finish_reason`, `usage_reported`, `raw_reasoning_present`,
`model_id_matches_config` and `latency_ms` for the capability flags (ADR-0013).

Optional authentication-classification check (P-CHAT-02), using a deliberately wrong key in the
same shell only, without changing the stored key:

```bash
CII_IIT_API_KEY=deliberately-invalid uv run python -m cii.live_checks iit-models
```

Expected: `status: fail`, `code: LLM_HTTP_4XX`, `failure: authentication`. (PowerShell: set
`$env:CII_IIT_API_KEY = "deliberately-invalid"` in a new shell, run the check, close that shell.)

The PR #4 preflight remains a separate, complementary command (`python -m cii.preflight`): it
checks IIT `/models`, the Qdrant collection schema and SEC reachability with its own requests.

## 4. What the live run would and would not establish

* It would establish: endpoint reachability, TLS chain and host-name verification, authentication,
  the IIT response shape for one request, and the PostgreSQL server version, TLS state,
  read-only transaction and applied statement timeout through the configured connection path.
* It would **not** establish: capacity, rate limits, latency distributions, JSON adherence,
  the full preflight check set (P-CHAT-05 … 13, P-PG-03 … 06, P-QD-02 … 06), or any M1 gate.
