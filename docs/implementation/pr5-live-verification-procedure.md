# PR #5 — Evidence Levels and Owner-Run Live Verification

**Purpose:** state precisely what is proven about the IIT chat and PostgreSQL adapters, at which
level, and how the owner verifies the rest on their own machine. **No live request was made while
preparing PR #5.** Nothing here asks the owner to share credentials, keys, connection strings or CA
files with anyone; the commands read them from the owner's local environment only.

Evidence levels used below:

| Level | Meaning |
|---|---|
| **U** — unit test | Proven against `httpx.MockTransport`, a patched driver or a stub engine, in CI. Shows CII's own logic; says nothing about the real endpoint |
| **R** — recorded from the real driver | The exception class, `sqlstate` and message were captured from the pinned libpq/psycopg/SQLAlchemy stack against a loopback stand-in (`tests/fixtures/postgres/`, `tests/tools/`) and are replayed in CI. Shows what the *driver* raises; says nothing about what the provider's server or pooler sends |
| **M** — measured on loopback | Observed with real sockets on the machine that ran the hand-run tool (`tests/tools/`), against a stand-in peer on `127.0.0.1`. One observation per run, not a guarantee; the values quoted are from the verification report |
| **G** — genuine server on loopback | Observed against a genuine PostgreSQL 16 server started on `127.0.0.1` by `tests/tools/check_db_health_local_postgres.py`, with a throwaway CA and a server certificate for `localhost` only, through CII's real adapter and the pinned driver (round 4, 2026-11-24; report §11.4). Shows behaviour against real PostgreSQL; says nothing about Supabase's server version, pooler, CA chain or messages |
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
| Reasoning sanitation | `<think>` blocks (complete, dangling close, unterminated open) removed; `reasoning_content` / `reasoning` fields never returned; `raw_reasoning_present` flag. Cut positions are taken from matches on the string being cut, so a length-changing character such as U+0130 cannot shift them | U (including U+0130 before each of the three shapes, an offset-free oracle over 5,000 random mixtures, and an ASCII differential against the previous implementation). **L:** whether Qwen3 emits reasoning here (P-CHAT-10) |
| JSON handling | Non-JSON, undecodable or excessively nested bodies → `LLM_MALFORMED_JSON`; wrong shapes → `LLM_SCHEMA_INVALID` | U |
| Logging | The adapter logs code, retryable flag and failure category only. At INFO no prompt or completion text appears in any record (adapter, `openai`, `httpx`), as K §7 requires. At DEBUG the OpenAI SDK's own logger records the request options, including message content (AMB-21) | U (INFO test; DEBUG behaviour observed with the same test doubles and in SDK source, **S**). K §7's `prod` validation of DEBUG prompt logging is **not implemented** (no CII logging configuration exists yet) |
| Response limits | `Accept-Encoding: identity`; any other `Content-Encoding` refused before decoding; body ≤ 2 MiB (declared length checked first, undeclared bodies counted); refusal → `LLM_SCHEMA_INVALID`, not retryable | U (compression bomb refused with no decoder call). **L:** that the IIT server answers uncompressed; a server that compresses regardless would fail as `content_encoding_refused` |
| Route | `trust_env=False`: `HTTP(S)_PROXY`, `ALL_PROXY` and `NO_PROXY` are ignored (AMB-20). Base URL: plain absolute HTTPS, no user information, query or fragment | U. **L:** the IIT endpoint is reachable directly from the owner's network; behind a mandatory proxy it fails as `connection` |
| TLS | System roots + IIT CA bundle, `CERT_REQUIRED`, hostname check, TLS ≥ 1.2; the SDK uses that client | U + S. **L:** the real certificate chains to the bundle and its SAN matches the configured host (an IP address needs an IP SAN) |
| Timeouts | connect ≤ `CII_IIT_CONNECT_TIMEOUT_SECONDS`; per-operation ≤ `timeout_s` (≤ 120 s); a deadline of `timeout_s` is **checked** after the headers and between body chunks. **Not a strict total deadline:** header trickling is not bounded (AMB-19). Observed on loopback, budget 1.0 s: silent peer 1.08×, stalled TLS handshake 1.04×, body trickle up to 1.86×, header trickle ≥ 12× (ended by the experiment) | U for the body-phase check with a fake clock; **M** (`tests/tools/measure_http_deadlines.py`, real sockets, loopback) for the observed bounds. **L:** none; real-network latency is not measured here |
| Authentication / errors | 401/403 → `LLM_HTTP_4XX` `authentication`; 429 → `LLM_RATE_LIMITED`; context overflow → `LLM_CONTEXT_OVERFLOW`; 5xx / connection → retryable; TLS → `LLM_TLS_ERROR`; no chained library exception; key never in errors or logs | U. **L:** the real status codes the IIT server returns (P-CHAT-02) |

## 2. PostgreSQL adapter (`cii/platform/db.py`)

| Item | What the code does | Evidence |
|---|---|---|
| URL validation | Allowlist: `postgresql://user[:password]@host[:port]/db`, no query parameters, plain host name or IP, transaction pooler `*.pooler.supabase.com:6543` rejected | U (including every bypass found in review) |
| Effective libpq parameters | Only host, port, user, password, dbname come from the URL; CII adds `sslmode=verify-full`, `sslrootcert`, `connect_timeout`, `application_name=cii`, `options=-c statement_timeout=<ms>` | U (driver patched to capture the exact keyword arguments SQLAlchemy passes to `psycopg.connect`) |
| TLS `verify-full` | Always; no setting weakens it; `CII_DATABASE_SSL_ROOT_CERT` = `system` or a CA file path | U. **G:** connects with the right CA; an unrelated CA and a host-name mismatch (`127.0.0.1` against a `localhost`-only certificate) both fail as `tls`, not retryable. **L:** the Supabase certificate verifies against that root and the host name (AMB-14) |
| Client-side TLS inspection | `Connection.connection.dbapi_connection.pgconn.ssl_in_use` (TLS of CII's own link, also behind a pooler) | S (attribute path confirmed in SQLAlchemy 2.0.58 / psycopg 3.3.9 binary); U with a stub; **G:** `tls_in_use: true` over a real TLS connection. **L:** reports `true` on the Supabase connection |
| Read-only ordering | `SET TRANSACTION READ ONLY` is the first statement of the transaction SQLAlchemy begins for the health check | S: psycopg's `do_ping` runs in autocommit and restores it, so the pre-ping leaves no open transaction; first-connect initialisation is rolled back. U (stub records statement order). **G:** the server's statement log shows the first-connect initialisation in its own transaction ending in `ROLLBACK`, then `BEGIN`, `SET TRANSACTION READ ONLY`, the health query, `ROLLBACK`; no write or DDL statement. **L:** `read_only_transaction = true` through the Supabase connection path |
| `statement_timeout` applied | Read from `pg_settings` in milliseconds and compared with the configured value | U. **G:** a configured 4,321 ms is reported back by the server and `statement_timeout_applied: true`. **L:** the same through the Supabase connection path; `false` means a pooler dropped `options` |
| Rollback | Explicit `rollback()`, then the connection is returned | U (stub); **G** (server statement log). The check issues no writes |
| Pooler compatibility | Session pooler (5432) and direct connections accepted; transaction pooler rejected; a pooler that refuses the `options` startup parameter is reported as `configuration` (not retryable) | U. **L:** run against the exact URL the application will use |
| Error classification and redaction | Failures while *connecting* reach CII as `OperationalError` with `sqlstate=None` (or `ConnectionTimeout`); the server's words are in the message, so recognised rejections are matched by their fixed PostgreSQL text with quoted identifiers blanked. Missing database, bad credentials, configuration and TLS failures are not retryable; refused, dropped, timed-out, starting-up and too-many-connections are. Only an SQLSTATE the driver reported is kept (`None` while connecting); URL, password, host and SQL parameters never appear | **G** for nonexistent database, wrong password and TLS trust/host-name failures against a real server. **R** for nonexistent database, bad credentials, connection refused, connect timeout, transient drop (two shapes), server starting up, too many connections, pooler refusing `options`, unusable root certificate, server without TLS; U for failures after the connection exists. **L:** what Supabase's server and pooler actually send (messages are English; an unrecognised one is a retryable `unavailable`) |
| Connect timeout | libpq `connect_timeout`, minimum 2 s | **M** (`record_libpq_connect_errors.py --measure-timeouts`): configured 1 s waits 2.00 s, 2 s waits 2.00 s, 3 s waits 3.00 s |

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
| `iit-models` | `status: pass`, `configured_model_listed: true` | `LLM_TLS_ERROR` → CA bundle or certificate SAN; `authentication` → key; `connection` → network path or VPN (A-03), or a proxy that CII deliberately ignores (AMB-20); `response_too_large` / `content_encoding_refused` → the endpoint compressed or returned an oversized body; `configured_model_listed: false` → model ID |
| `qdrant` | `status: pass`, `server_version_supported: true`, `failures: []` | `INDEX_NOT_READY` / `collection_missing` → the collection has not been created (expected until the separately approved setup step; **do not create it to make this pass**, see AMB-08); schema failures listed by name |
| `postgres` | `status: pass` with `tls_in_use: true`, `read_only_transaction: true`, `statement_timeout_applied: true`, `server_version_supported: true` | `tls` → set `CII_DATABASE_SSL_ROOT_CERT` to the provider CA file; `configuration` or `statement_timeout_applied: false` → the pooler does not pass `options`; `authentication` → role or password; `database_missing` → the database name in `CII_DATABASE_URL` does not exist (not retryable); `unavailable` → host, port or network (retryable, so check the host and port too, because a wrong one looks like an outage) |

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
