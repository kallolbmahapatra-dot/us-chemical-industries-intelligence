# PR #5 — Integration and Persistence Foundation

**Status:** implementation ready for review (draft PR). Not merged. No live service was contacted.
**Review round 4 (2026-11-24):** independent re-review; dispositions in §7.2, owner decisions of
2026-11-24 in §6.1, evidence in the verification report §11.
**Branch:** `feat/pr5-integration-persistence-foundation`, based on PR #4 head
`47e765825ac221908fbcca6b86c3d37f1fa25f18` (`feat/d39-qdrant-cloud-retrieval-decision`).
PR #4 itself was not modified, retargeted, merged or closed. `main` was not changed.
**Applies to:** M1 integration foundation (O §2 "M1 main work": contracts, settings, ports and
fakes, model gateway, Qdrant/PostgreSQL/object-store adapters). It is not the complete M1
milestone and does not claim any M1 gate (N §7).

This document separates three kinds of basis for every element:

* **Approved** — an owner decision recorded in the decision register or an accepted ADR
  (D-14, D-15, D-29, D-30, D-32, Qdrant superseded collection specification design; ADR-0004 (Qdrant) is "accepted for
  implementation on the feature branch", PR #4, merge still subject to review). Owner selections
  recorded on 2026-11-24 are listed in §6.1; none of them changes PR #5 code.
* **Specified (proposed)** — normative text of the owner-adopted *proposed* baseline v0.9.3
  (D-01), e.g. F, E, K, ADR-0005, ADR-0013. Followed as written unless a conflict is listed.
* **Implementation choice** — not settled by any document. Each one is listed in §6 for review.
  No implementation choice in this PR is presented as an approval.

---

## 1. Scope

| Included | Excluded (and why) |
|---|---|
| Shared contracts needed by the integration layer (F §3, §4.1, §6) | Domain models F §4.2–§4.9 (premature; owned by later milestones) |
| `ChatModel` port and IIT `Qwen/Qwen3-8B` adapter | LangGraph orchestration, agent tools (M8 gate, O §2) |
| Read-only Qdrant inspection adapter and collection-schema validator | Collection/index creation, upserts, deletes, queries, embeddings (prohibited; M6) |
| PostgreSQL connection configuration, engine, read-only health check, error translation | Migrations, tables, repositories, session persistence (no live DDL; D-28 open) |
| `ObjectStore` port, content-address key rules, in-memory fake | S3 or local adapters (D-34 open) |
| Pinned dependencies, `uv.lock` with hashes, CI using the lock | Deployment, Docker, live preflight runs |

---

## 2. Module map

| Path | Responsibility |
|---|---|
| `cii/contracts/__init__.py` | `CONTRACT_VERSION = "2.0.0"` (F §4.1) |
| `cii/contracts/base.py` | `ContractModel` (frozen, `extra="forbid"`, whitespace stripping), `JsonScalar` |
| `cii/contracts/ids.py` | F §4.1 identifier types with the verbatim regexes |
| `cii/contracts/enums.py` | `ErrorCode` (complete §3.7 set), `ModelCallPurpose`, `StorageCodec`, `LexicalMode`, `VectorDistance` |
| `cii/contracts/errors.py` | `ErrorPayload`, `CIIError` and the nine F §6 subclasses |
| `cii/contracts/model_gateway.py` | `ChatMessage`, `ChatRequest`, `ChatResponse`, `TokenUsage` |
| `cii/contracts/storage.py` | `ObjectKey`, `PutResult`, `ObjectMeta` |
| `cii/platform/tls.py` | Verified TLS contexts (system roots; system roots + private CA); TLS-cause detection |
| `cii/platform/httpx_guards.py` | Deadline check after the headers and between body chunks (not a strict total deadline, AMB-19); uncompressed-only and size-limited responses; header-safe credential check |
| `cii/platform/models/gateway.py` | `ChatModel` protocol |
| `cii/platform/models/sanitize.py` | `<think>` removal, `raw_reasoning_present` detection |
| `cii/platform/models/iit_chat.py` | `IITChatConfig`, `ChatCapabilities`, `IITChatModel` |
| `cii/platform/vectorstore/base.py` | `VectorStoreInspector` protocol (read-only subset of F §3 `VectorStore`) |
| `cii/platform/vectorstore/qdrant_schema.py` | Pure validator for Qdrant superseded collection specification §2/§5; server-version check |
| `cii/platform/vectorstore/qdrant.py` | `QdrantConfig`, `QdrantReadOnlyClient` (GET only), `inspect_collection`, `require_ready` |
| `cii/platform/db.py` | `DatabaseConfig`, `Database` protocol, `SqlAlchemyDatabase`, `DatabaseHealth`, `translate_database_error` |
| `cii/platform/objectstore/base.py` | `ObjectStore` protocol with the G §8 immutability contract |
| `cii/platform/objectstore/keys.py` | `content_address_key`, `validate_object_key`, `digest_of_key` |
| `cii/config.py` | Existing PR #4 settings, extended with bounded timeouts and database settings; provider base-URL and collection-name validators shared by `Settings` and the adapters |
| `cii/contracts/export.py`, `schemas/contracts.json` | JSON Schema export of every contract model and enum, and its committed snapshot (CT-01) |
| `.gitleaks.toml` | Secret-scan configuration: default rules plus one narrow allowlist for the sealed manifests |
| `cii/preflight.py` | Existing PR #4 preflight; Qdrant schema rules now delegate to the shared validator |
| `cii/live_checks.py` | Owner-run, read-only live checks of the PR #5 adapters (`python -m cii.live_checks`); never run by CI |
| `tests/fakes/` | `FakeChatModel`, `InMemoryObjectStore`, `FakeDatabase`, `FakeVectorStoreInspector`, SQLAlchemy stub, Qdrant HTTP double |
| `tests/fixtures/qdrant/` | Synthetic Qdrant 1.20.x REST payloads (labelled synthetic, see its README) |
| `tests/fixtures/postgres/` | Connect-time driver errors **recorded** from the real libpq/psycopg/SQLAlchemy stack (see its README) |
| `tests/tools/` | Hand-run, loopback-only tools: the recorder for the fixture above, the HTTP deadline measurement, and the health-check verification against a throwaway local PostgreSQL server (round 4). Never run by pytest or CI |
| `tests/conftest.py` | Blocks sockets, DNS and psycopg connections in every test |

Layering follows M §3: `cii.contracts` imports only pydantic and the standard library (asserted by
`tests/unit/contracts/test_contracts_purity.py`); `cii.platform` depends on contracts and settings
only and contains no domain logic.

---

## 3. Architecture-to-code traceability

| Requirement | Source and basis | Code | Verified by |
|---|---|---|---|
| Contract base model and identifiers | F §4.1; conventions §2 (specified) | `contracts/base.py`, `contracts/ids.py` | `test_identifiers.py` (CT-02 tables) |
| Enumerations with exact value sets | conventions §3, E DDL CHECKs (specified; E approved under D-29) | `contracts/enums.py` | `test_enums.py` parses conventions §3/§3.7 and `sql/0002`, `sql/0004` read-only |
| Error model and propagation rule 1 | F §6 (specified) | `contracts/errors.py`; every adapter | `test_errors.py`; adapter failure tables assert `__cause__`/`__context__` are `None` |
| Contracts import nothing from CII | M §3 `contracts-pure` (specified) | `cii/contracts/` | `test_contracts_purity.py` |
| Chat port and request/response shapes | F §3 (specified) | `contracts/model_gateway.py`, `platform/models/gateway.py` | `test_model_gateway_and_storage.py`, `tests/contract/test_chat_model_conformance.py` |
| IIT chat via OpenAI-compatible endpoint | ADR-0004 decision 1 (accepted); ADR-0013 decision 1 (specified); A-01 (assumption) | `platform/models/iit_chat.py` | `test_iit_chat.py` (mocked transport) |
| SDK over explicit httpx client, no SDK retries | ADR-0013 decision 1 (specified); see AMB-01 | `build_http_client`, `IITChatModel.__init__` | `test_http_client_verifies_tls…`, `test_failures_are_translated…` (one request per call) |
| Capability-gated optional parameters | F §3 comments; ADR-0013 decision 3 (specified) | `ChatCapabilities`, `_request_body` | `test_optional_parameters_are_sent_only_when_capabilities_allow` |
| Reasoning removal | ADR-0013 decision 4, ADR-0011 decision 8, K §6, RES-07 (specified) | `platform/models/sanitize.py` (every cut position comes from a match on the string being cut) | `test_sanitize.py` (U+0130 cases, an offset-free oracle, an ASCII differential against the previous implementation), `test_reasoning_content_field_is_flagged_but_never_returned` |
| Token usage reported or estimated | ADR-0013 decision 6; E `model_usage_ledger` (specified); AMB-04 | `IITChatModel._usage` | `test_missing_or_invalid_usage_is_estimated_and_flagged` |
| TLS verification always on; private CA only for IIT | K §4, T-15, SEC-T-14 (specified) | `platform/tls.py` | `test_tls.py`, `test_no_setting_can_disable_tls_verification` |
| Bounded timeouts | ADR-0013; K §4; assignment (specified) | `iit_chat._timeout`, `QdrantConfig.timeout_s`, `DatabaseConfig`, `httpx_guards` | per-request timeout assertions; settings bound tests; fake-clock tests of the body-phase check. **The observed bounds are in §4.5; this is not a strict total deadline (AMB-19)** |
| Bounded, uncompressed provider responses | Review round 3 (implementation choice) | `httpx_guards.response_guard`, `request_identity_encoding` | `test_httpx_guards.py` (size at/over the limit, declared and undeclared length, compression bomb refused with no decoder call, identity accepted) |
| Provider URL and collection-name allowlists | Conventions §6 for names (specified); review round 3 | `config.validate_https_base_url`, `validate_collection_name` | `test_config_validation.py` (userinfo, query, fragment, port, whitespace, dot segments; messages never echo the value) |
| No ambient proxy for provider traffic | Review round 3 (implementation choice); AMB-20 | `trust_env=False` on both httpx clients | `test_httpx_guards.py` (premise: a default client would use the proxy; neither adapter does) |
| Contract JSON Schema snapshot (CT-01) | F §7; N §3 (specified) | `contracts/export.py`, `schemas/contracts.json` | `test_schema_snapshot.py`; `python -m cii.contracts.export --check` |
| Qdrant collection contract | Qdrant superseded collection specification §2, §5 (owner-approved design); ADR-0004 decisions 2–3 | `vectorstore/qdrant_schema.py` | `test_qdrant_schema.py` (synthetic 1.20.x payloads); unchanged `tests/test_preflight.py` |
| Qdrant ≥ 1.20.0 | superseded collection specification §2 (owner-approved design) | `server_version_supported` | `test_server_version_parsing`, `test_old_server_version_fails_the_inspection` |
| Read-only Qdrant access, no collection changes | superseded collection specification §1, §9; assignment prohibition | `vectorstore/qdrant.py` | `test_non_get_requests_are_refused…`, GET-only assertions |
| Supabase PostgreSQL ≥ 15, session/direct mode | ADR-0005 decisions 1–2 (specified); A-04; D-14 (approved) | `platform/db.py` | `test_db.py` (pooler port 6543 rejected, version check) |
| SQLAlchemy 2 Core + psycopg 3 | ADR-0005 decision 3 (specified) | `SqlAlchemyDatabase` | `test_real_engine_passes_verify_full_and_timeouts_to_libpq` (driver patched) |
| Database error classification | AMB-03 (implementation choice) | `db._classify` | `test_db.py` (post-connect errors, which carry an SQLSTATE) and `test_db_driver_errors.py` (**connect-time errors recorded from the real driver**, which carry none) |
| TLS `verify-full`, bounded connect/statement timeouts | K §4 (specified); assignment | `DatabaseConfig.connect_args` | `test_connect_args_always_verify_full…`, URL rejection table |
| Read-only health check | P-PG-01/02 subset (specified, preflight not run) | `SqlAlchemyDatabase.health_check` | `test_health_check_runs_read_only_and_rolls_back` |
| Object store port, content addressing, no overwrite | F §3; ADR-0005 decisions 4–5; G §8; E §3.4 CHECK (specified) | `platform/objectstore/` | `tests/contract/test_object_store_conformance.py`, `test_objectstore_keys.py` |
| No live calls in unit tests | N §1 (specified) | `tests/conftest.py` | `tests/security/test_no_network.py` |
| Secrets never in repr, errors, logs | K §4, §7; T-12, T-17; SEC-T-03/11/13 (specified) | all adapters | `tests/security/test_secret_handling.py`, log capture in `test_iit_chat.py` |
| Python 3.12 and locked dependencies | D-30 (approved) | `pyproject.toml`, `uv.lock`, CI | `uv lock --check`, hash-locked wheel install (verification report) |
| Dependency vulnerability check | K §9, T-13 (specified) | CI job `security-scans` | `pip-audit==2.10.1 --require-hashes` over the exported lock; also run locally (verification report) |
| Secret scanning | N §2 (specified) | CI job `security-scans`, `.gitleaks.toml` | `gitleaks` 8.30.1 over history and working tree; the verification report records the negative control |
| Fakes for parallel work | F §8; M §1 `tests/fakes/`; N §1 (specified) | `tests/fakes/` | conformance suites run fakes and real adapters through the same assertions |

---

## 4. Behaviour of the adapters

### 4.1 IIT chat (`IITChatModel`)

* Constructed from `IITChatConfig.from_settings(settings)`; requires `CII_IIT_API_KEY` and
  `CII_IIT_CA_BUNDLE_PATH`. Construction loads the CA bundle and builds the clients but sends no
  request.
* `complete(ChatRequest)` posts `{model, messages, max_tokens}` to `{base_url}/chat/completions`.
  `temperature` and `response_format` are added only when the capability flags say they are
  supported; until preflight measures them both flags default to `False`.
* Timeouts: `connect = min(CII_IIT_CONNECT_TIMEOUT_SECONDS, timeout_s)`, read/write/pool =
  `ChatRequest.timeout_s` (≤ 120 s by contract). httpx timeouts bound each operation, not the
  request. On top of them a deadline of `timeout_s` is **checked** once the response headers have
  arrived and after every body chunk. That is not a strict total deadline: see §4.5 for what was
  measured and what remains open (AMB-19).
* Responses: requested and accepted uncompressed only (`Accept-Encoding: identity`; any other
  `Content-Encoding` is refused before decoding), at most 2 MiB (a declared `Content-Length` over
  the limit is refused before reading; an undeclared body is counted as it streams). A refused
  response is `LLM_SCHEMA_INVALID`, not retryable, `details.failure` = `response_too_large` or
  `content_encoding_refused`.
* Route: the explicit httpx client has `trust_env=False`, so `HTTP(S)_PROXY`, `ALL_PROXY` and
  `NO_PROXY` are ignored (AMB-20). The base URL must be a plain absolute HTTPS URL: no user
  information, query or fragment.
* The API key must be printable ASCII without whitespace (rejected at configuration, never
  echoed), so it can never trigger an encoding error that would carry the header value.
* Outgoing headers: `Authorization: Bearer …`, standard HTTP headers, `User-Agent: cii/0.1.0`.
  SDK telemetry (`x-stainless-*`) and `OpenAI-Organization`/`OpenAI-Project` headers are removed,
  except `x-stainless-raw-response: true`, which the SDK reads back to return the raw response.
* The response body is parsed and validated by CII: non-JSON → `LLM_MALFORMED_JSON`; missing
  `model`, empty `choices`, a non-object `message`, `content` that is neither a string nor null,
  or a non-string `finish_reason` → `LLM_SCHEMA_INVALID`. `content: null` (allowed by the
  chat-completions schema, e.g. when a reasoning model exhausts `max_tokens`) is an empty answer
  with its `finish_reason`. The first choice is used.
* `available_models()` / `configured_model_listed()` read `GET {base_url}/models` (P-CHAT-03).

| Condition | `ErrorCode` | retryable | `details.failure` |
|---|---|---|---|
| HTTP 401 / 403 | `LLM_HTTP_4XX` | no | `authentication` |
| HTTP 429 | `LLM_RATE_LIMITED` | yes | `rate_limited` |
| HTTP 400/413/422 naming the context length | `LLM_CONTEXT_OVERFLOW` | no | `context_overflow` |
| Other HTTP < 500 (including an unfollowed redirect) | `LLM_HTTP_4XX` | no | `http_client_error` |
| HTTP ≥ 500 | `LLM_HTTP_5XX` | yes | `unavailable` |
| Connect or read timeout, or the post-header deadline | `LLM_TIMEOUT` | yes | `timeout` |
| Body over 2 MiB, or compressed | `LLM_SCHEMA_INVALID` | no | `response_too_large` / `content_encoding_refused` |
| Certificate or handshake failure | `LLM_TLS_ERROR` | no | `tls` |
| Connection refused / DNS / reset | `LLM_HTTP_5XX` (AMB-02) | yes | `connection` |
| Any other client-side exception (catch-all, F §6 rule 1) | `LLM_HTTP_5XX` | no | `client_error` |
| CA bundle cannot be loaded (construction) | `LLM_TLS_ERROR` | no | `ca_bundle_unreadable` |

### 4.2 Qdrant (`QdrantReadOnlyClient`)

* `QdrantConfig.from_settings` refuses settings that deviate from superseded collection specification (dense vector name,
  384 dimensions, `BAAI/bge-small-en-v1.5`, `qdrant_fulltext_bm25`). This is settings
  conformance with superseded collection specification only: the adapter generates no embeddings, and the dense-model value
  does not select the embedding provider, which remains an unresolved conflict (AMB-05, §6.1).
* Only `GET /` and `GET /collections/{name}` are issued; an httpx request hook raises
  `ReadOnlyViolation` for any other method before the transport is reached.
* `inspect()` returns server version support, schema failures and warnings; `require_ready()`
  raises `INDEX_NOT_READY` with the failure list. Missing required indexes or wrong required
  parameters are failures; a missing optional `report_period_end` index is a warning (spec §5).
  **`require_ready()` checks conformance to Qdrant dev collection superseded collection specification only.** That spec
  conflicts with the architecture's index and payload contracts (AMB-08, unresolved), so passing
  it is a temporary check and must not be used as the M6 gate; the error message says so.
* The collection name must follow conventions §6: lower-case slug starting `cii_` (letters,
  digits, single underscores, ≤ 64 characters). It is validated in `QdrantConfig`, in `Settings`
  and again in `collection_info()` before any request, because the name becomes a path segment
  and `..` survives percent-encoding. The URL rules and the response limits are the same as for
  IIT (§4.1); `trust_env=False` applies here too.
* Errors: 401/403 → `QDRANT_UNAVAILABLE` (not retryable, `authentication`); 404 on the collection
  → `INDEX_NOT_READY` (`collection_missing`); 429 and ≥ 500, timeouts (including the deadline
  check after the headers and between body chunks, which is not a strict total deadline, §4.5)
  and connection failures → `QDRANT_UNAVAILABLE` (retryable); TLS, malformed or
  undecodable responses (including excessively nested JSON) → `QDRANT_UNAVAILABLE` (not
  retryable); a body over 2 MiB or a compressed one → `QDRANT_UNAVAILABLE` (not retryable,
  `response_too_large` / `content_encoding_refused`); any other client-side exception →
  `client_error` (not retryable).

### 4.3 PostgreSQL (`SqlAlchemyDatabase`)

* `DatabaseConfig` validates by allowlist and rejects: non-PostgreSQL schemes; URLs without
  user, host or database; **any** query parameter (each could override host, port, TLS or
  options — e.g. `host=`, `port=`, `sslkeylogfile=`, `ssl_min_protocol_version=`); hosts that
  are not plain DNS names or IP literals (trailing dot, Unix-socket path, multiple hosts, an
  unescaped `@` from the password); the Supabase transaction pooler (`*.pooler.supabase.com:6543`).
  As defence in depth, the parameters SQLAlchemy will pass to libpq must equal the validated
  host and port. Error messages never contain the URL.
* libpq parameters always passed: `sslmode=verify-full`, `sslrootcert` (`system` or a CA file),
  `connect_timeout`, `application_name=cii`, `options=-c statement_timeout=<ms>`.
* Engine: `pool_pre_ping=True`, `pool_timeout = connect timeout`, `hide_parameters=True`.
  Constructing the adapter never connects.
* `health_check()` runs `SET TRANSACTION READ ONLY`, reads `server_version_num`,
  `server_version`, `statement_timeout` (from `pg_settings`, in milliseconds) and
  `transaction_read_only`, then rolls back. TLS is read from psycopg's client-side
  `pgconn.ssl_in_use`, because through a pooler `pg_stat_ssl` would describe the
  pooler-to-server link rather than CII's connection. `DatabaseHealth.ok` requires PostgreSQL
  ≥ 15, TLS on CII's connection, a read-only transaction and the configured statement timeout
  actually applied by the server (a pooler that drops the `options` parameter fails the check).
* `translate_database_error` maps driver errors to `StorageError` (AMB-03). **How the real driver
  reports failures decides how they must be classified:**
  * A failure *while connecting* (wrong database, wrong password, refused, dropped, timed out) is
    raised by psycopg as a plain `OperationalError` whose `sqlstate` is `None`, or as
    `psycopg.errors.ConnectionTimeout` for a timeout. The server's SQLSTATE appears only inside
    the message (`FATAL:  database "x" does not exist`). This was recorded from the real
    libpq 18 / psycopg 3.3.9 / SQLAlchemy 2.0.58 stack (`tests/fixtures/postgres/`).
  * A failure *after* the connection exists is raised as the psycopg class for its SQLSTATE and
    `sqlstate` is set.
  The classifier therefore blanks every double-quoted identifier (host, database, role,
  relation) before matching text, so a database *named* `timeout expired` or `certificate`
  cannot steer it; recognises the few connect-time server rejections it acts on by their fixed
  PostgreSQL text behind the `FATAL:` label (`password authentication failed`, `role … does not
  exist`, `no pg_hba.conf entry`, `database … does not exist`) and treats them as the SQLSTATE
  they carry; and lets a definite server rejection outrank a transport failure in a combined
  message. Order: authentication (28P01 / 28000) → missing database (3D000, **not retryable**)
  → configuration (a pooler or server refusing a startup parameter such as `options`, not
  retryable) → statement timeout (57014) → connect timeout → transient `SSL SYSCALL` /
  closed-connection drops → TLS trust failures (specific certificate/handshake phrases only) →
  unavailable (08xxx, 53300, 57P01–57P03, any other operational/interface error, connection
  refused) → pool timeout → other database errors. Classification follows the underlying driver
  error, not the SQLAlchemy wrapper type.
  * Retryable: connect timeout, pool timeout, statement timeout, unavailable (including
    *connection refused*, because a restarting server refuses connections). Not retryable:
    authentication, missing database, configuration, TLS, other database errors.
  * Known limits: messages are matched in English only; a connect-time message the classifier
    does not recognise stays a retryable availability failure and is never promoted to a
    permanent one, so the caller's retry budget ends the retrying of a permanent fault it could
    not recognise. A wrong host or port is indistinguishable from an outage and is retryable.
  * Only the SQLSTATE *the driver reported* is kept in `details.sqlstate`, so it is `None` for
    every connect-time failure even when the classification is certain; the server message is
    inspected and discarded.
* Timeouts: `connect_timeout` is libpq's and is **at least 2 s** (a configured 1 is interpreted
  as 2; observed 2.00 s). PostgreSQL documents it as applying to each host name or IP address
  separately, so a name that resolves to several addresses can wait up to that many times the
  value (documented behaviour; not exercised here because multi-host URLs are rejected and the
  container resolves `localhost` to one address). `statement_timeout` is applied by the server
  and verified by `health_check()`.

### 4.4 Object storage (`ObjectStore` port)

The port contract (in `objectstore/base.py`) and the conformance suite fix the semantics every
future adapter must meet: content-addressed keys only, suffix matching the codec, idempotent put,
`STORE_HASH_MISMATCH` instead of overwrite, `STORE_NOT_FOUND` on a missing get. Only the
in-memory fake implements it in this PR.

### 4.5 What the HTTP timeout and deadline guards guarantee (measured)

The unit tests prove CII's logic with a fake clock and an in-memory transport. They cannot show
what real sockets do, so `tests/tools/measure_http_deadlines.py` puts the adapters' hooks on an
httpx client and points it at loopback peers that stall in each phase. Read timeout = deadline
budget = 1.0 s; two samples on the verification machine:

| Peer behaviour | Observed (sample 1 / 2) | Ended by |
|---|---|---|
| Accepts the connection, never answers | 1.09× / 1.08× | read timeout |
| TCP accepted, TLS handshake never answered | 1.04× / 1.04× | connect timeout |
| Body trickling, 1 byte every 0.5 s | 1.05× / 1.05× | the deadline check |
| Body trickling, 1 byte every 0.9 s | 1.84× / 1.86× | the deadline check, one blocked read late |
| **Headers trickling, 1 byte every 0.5 s** | **≥ 12.05× / ≥ 12.05×** | **the experiment's 12 s cap, not the client** |
| **Headers trickling, 1 byte every 0.9 s** | **≥ 12.65× / ≥ 12.66×** | **the experiment's 12 s cap, not the client** |

Consequences, stated without softening:

* The guarantee is: a silent peer or a stalled handshake is bounded by about one timeout, and a
  body that keeps arriving is cut off at the deadline plus at most one blocked read (≈ 2× the
  budget, 1.86× observed).
* **It is not a strict total deadline.** Nothing is checked while response *headers* are still
  arriving (httpx offers no hook there), and every header read restarts the per-read timeout, so
  a peer that sends header bytes slightly faster than the read timeout is not stopped by the
  guard. The earlier wording ("a slowly trickling response cannot run unbounded", "total
  deadline") overstated this and has been corrected.
* TCP connect and the TLS handshake each have the connect timeout in httpcore, so the connect
  phase can in principle take twice the connect timeout (documented behaviour; not measured).
* A strict bound needs a read timeout that shrinks to the remaining budget: a custom httpcore
  network layer, an async client with `asyncio.timeout`, or a watchdog that closes the
  connection. That is a transport architecture decision, deliberately not made here (AMB-19).

---

## 5. Security and secret handling

* **Sources of secrets:** process environment only (`CII_IIT_API_KEY`, `CII_QDRANT_API_KEY`,
  `CII_DATABASE_URL`). No `.env` loading, no secrets in code, fixtures or `.env.example`.
* **Rendering:** secret fields are excluded from every `repr`; `DatabaseConfig.__repr__` shows
  host, port and database only; SQLAlchemy URLs render the password as `***`.
* **Errors:** messages are fixed strings; details carry codes, statuses, failure categories and
  SQLSTATEs only. Errors are raised outside the `except` block, so no library exception (which
  may contain request objects, headers, bodies, host names or SQL parameters) is chained.
* **Logs:** the adapters log only code, retryable flag and failure category. A test captures all
  log records at DEBUG (including SDK and httpx loggers) and asserts the key and upstream body
  are absent. A second test asserts that at INFO no prompt or completion text appears in any
  record (K §7: "model prompts and completions are not logged at INFO"). **Known limit (AMB-21):**
  at DEBUG the OpenAI SDK's own logger (`openai._base_client`, "Request options") records the
  request body, including message content, if the process enables DEBUG for it. K §7 also
  requires DEBUG prompt logging to be disabled in `prod` by configuration validation; CII has no
  logging configuration yet (`CII_LOG_LEVEL` is validated but applied nowhere), so that control
  is not implemented by PR #5.
* **TLS:** `CERT_REQUIRED`, hostname checking, TLS ≥ 1.2; the IIT CA bundle is added to a
  dedicated context only; there is no configuration switch that disables verification.
* **Network in tests:** sockets, DNS and psycopg connections are blocked for every test.
* **Repository hygiene:** a test fails if any `.env`, key or certificate file is present in the
  working tree. CI runs `uv lock --check`, and a separate `security-scans` job runs
  `pip-audit --require-hashes` over the exported lock and `gitleaks` over the full history and
  the working tree (`.gitleaks.toml`: default rules; one allowlist entry for the sealed
  `MANIFEST.sha256.json` files, whose file names containing "access" next to a SHA-256 digest
  look like an API key). Both tools are pinned; gitleaks is checksum-verified.
* **Provider routes:** both httpx clients ignore proxy environment variables (`trust_env=False`);
  base URLs reject user information, queries and fragments, so credentials cannot ride in a URL.

---

## 6. Ambiguities, conflicts and open decisions

None of these blocked implementation. Each records the conflict, where it is, what this PR did,
and a proposed resolution for the owner. Nothing here is presented as approved.

| ID | Conflict | Affected files | What PR #5 does | Proposed resolution |
|---|---|---|---|---|
| AMB-01 | ADR-0013 decision 1 requires the OpenAI SDK over an explicit `httpx` client. The current SDK major (3.x) replaced `httpx` with `httpx2`. | `pyproject.toml`, `cii/platform/models/iit_chat.py` | Pins `openai==2.54.0` (final 2.x, uses `httpx` 0.28.1). | Keep 2.x for M1; any move to 3.x (or to a plain httpx client) requires an ADR-0013 amendment. |
| AMB-02 | Conventions §3.7 has no LLM connection-failure code (SEC has `SEC_CONNECTION`). `LLM_MALFORMED_JSON`/`LLM_SCHEMA_INVALID` are also used here for malformed transport responses. | `iit_chat.py`, `00_CONVENTIONS_AND_GLOSSARY.md` §3.7 | Connection failures → `LLM_HTTP_5XX`, retryable, `details.failure="connection"`. | Add `LLM_CONNECTION` in a conventions amendment (major `CONTRACT_VERSION` bump per F §7), or confirm the interim mapping. |
| AMB-03 | Conventions §3.7 and F §6 define no database error codes or error class. | `cii/platform/db.py` | Database failures → `StorageError` `STORE_READ_FAILED` / `STORE_WRITE_FAILED`, `details.component="postgres"`. | Confirm, or add `DB_*` codes (and optionally a `DatabaseError` subclass) by conventions/F amendment. |
| AMB-04 | F §3 references `TokenUsage`, `PutResult`, `ObjectMeta` without fields. | `contracts/model_gateway.py`, `contracts/storage.py` | Minimal fields derived from E (`model_usage_ledger`, `storage_location`) and ADR-0013 §6 / G §8; `ObjectKey` type mirrors the E §3.4 CHECK. | Record the field lists in F §3 (additive). |
| AMB-05 | **IIT dense-embedding adapter implemented in follow-on branch.** The owner selected IIT BAAI bge-small-en-v1.5 through the port-1035 embedding service. Qdrant stores and retrieves the numeric vectors supplied by the application. | contracts/model_gateway.py, platform/models/iit_embeddings.py, config.py | Offline adapter and MockTransport tests are added in the follow-on IIT adapter branch; live endpoint compatibility and CI execution remain unverified. The adapter deliberately does not implement D06 tokenization, splitting or layout. | Review and merge the follow-on adapter only after CI and independent review; keep D06 and collection readiness gates separate. |
| AMB-06 | F §3 `VectorStore` includes create/upsert/delete/drop; this PR is prohibited from them. | `vectorstore/base.py` | Read-only `VectorStoreInspector` (F's `server_version` + raw collection read-back). | Implement the full port at M6 behind separately reviewed setup steps. |
| AMB-07 | F §3 names `qdrant-client` for the Qdrant adapter. | `vectorstore/qdrant.py` | Plain REST over `httpx` for the read-only adapter (validator needs the raw REST read-back; PR #4 preflight already uses REST; avoids grpc/numpy dependencies and client/server model skew). | Confirm for read-only inspection; decide the M6 write-path client separately. |
| AMB-08 (analysed in `qdrant-schema-reconciliation-proposal.md`; **unresolved**) | Qdrant superseded collection specification payload/point rules differ from H §4.2 `payload.v1` and conventions §2.2: `accession_number` vs `accession`; `section` vs `section_code`; `document_status` (`staged/indexable/superseded/quarantined`) vs `doc_status` (`active/withdrawn/superseded`); `filing_date` datetime vs `filing_date_int`; `issuer_id` vs `issuer_ids`; point ID = UUIDv5(namespace, chunk_id) vs point ID = `chunk_id`. H §4.1 also lists `scoring: true`, English stemmer and stopwords, which superseded collection specification does not. | superseded collection specification, H §4.1–4.2, conventions §2.2 | Validator follows superseded collection specification as instructed (ADR-0004); `PayloadV1` and point-ID mapping are **not** implemented; stemmer/stopwords not validated. | Owner decision package: PR #7, `AMB08-D01 … D12` (D06 and D07 have owner-selected directions, §6.1; the rest are open; the vehicle, e.g. a spec v2.0.0 draft, is `AMB08-D08`). Reconcile before any collection creation or indexing (M6). |
| AMB-09 | Collection name `cii_dev_v1` (superseded collection specification) vs conventions §6 `cii_{env}_{index_id}` with a three-segment `index_id`. | superseded collection specification, conventions §6 | Collection name stays configurable, default `cii_dev_v1`; it must satisfy the conventions §6 slug rule (`cii_` + lower-case slug, ≤ 64), which `cii_dev_v1` and `cii_prod_c2_v1_e1` both do. | Align naming when the index manifest is implemented. |
| AMB-10 | Implemented settings (PR #4) use `CII_`-prefixed credential names (`CII_IIT_API_KEY`), `CII_ENVIRONMENT` with `local/test/staging/production`, and `CII_SEC_USER_AGENT_*`; conventions §6 / K §4 / preflight spec name `IIT_LLM_API_KEY`, `DATABASE_URL`, `QDRANT_API_KEY`, `CII_ENV` with `dev/ci/prod`, and `CII_SEC_UA_*`. | `cii/config.py`, `.env.example` | Follows the existing implemented convention (`CII_DATABASE_URL`, etc.); renames nothing. | Owner chooses one convention; apply it in one dedicated rename PR. |
| AMB-11 | M §1 places settings in `cii/platform/config.py` on pydantic-settings with `SecretStr` (K §4); PR #4 implemented `cii/config.py` as a frozen dataclass with `repr=False`. | `cii/config.py` | Extends the existing dataclass; does not move it. | Migrate with AMB-10 if the owner wants the specified mechanism. |
| AMB-12 | Identifier collisions: "D-39" in the sealed register is the NT single Part II box decision, while `docs/decisions/ADR-0004…` is titled "ADR-0004 (D-39)" (Qdrant); `ADR-0004` also exists as the sealed "modular monolith" ADR. | `docs/decisions/ADR-0004-…`, sealed register | Not modified (PR #4 content). | Renumber the Qdrant decision in a docs-only change. |
| AMB-13 | `README.md` already differs from its `SHA256SUMS.json` seal on the PR #4 head (changed in `94954c3`/`bde8571`). | `README.md`, `SHA256SUMS.json` | Neither file touched; PR #5 documentation lives in new files. | Owner decides whether to reseal (as with D-38) or revert. |
| AMB-14 | K §4 says no custom CA for Supabase; Supabase `verify-full` may require the provider CA. | `cii/platform/db.py` | `CII_DATABASE_SSL_ROOT_CERT` = `system` (default) or a CA file path; `verify-full` either way. | Determine at P-PG-02 on the real project; amend K §4 if a provider CA is needed. |
| AMB-15 | M places storage-key derivation in `cii.registry.storage_keys`. | `cii/platform/objectstore/keys.py` | Rule lives next to the port until the registry module exists. | Move or re-export when `cii.registry` is created (REG-U-01). |
| AMB-16 | D-34 (object storage provider) is open. | `cii/platform/objectstore/` | Port, rules and fake only; no S3 or local adapter; no storage settings. | Resolve D-34, then add adapters behind the conformance suite. |
| AMB-17 | The exact Qdrant 1.20.2 REST serialization of text-index `scoring` was not captured from the live cluster (superseded collection specification §5 requires it). | `tests/fixtures/qdrant/` | Fixtures are synthetic and labelled; validator accepts `true`, `"bm25"`, `{"type": "bm25"}`. | Owner captures one read-only `GET /collections/cii_dev_v1` locally and adds it as a fixture. |
| AMB-18 | Preflight spec P-QD-02 creates and deletes a temporary collection; this PR must not change any collection. | `specs/integration_preflight.v1.1.yaml` | Not implemented. | Run P-QD-02 only in the separately authorized setup step. |
| AMB-19 | No strict total request deadline: nothing bounds the response-header phase (measured, §4.5). Earlier PR #5 text (the PR description, the round-1 report row, code docstrings) described a "total deadline". | `httpx_guards.py`, both adapters | Per-operation timeouts plus a deadline checked after the headers and between body chunks; the observed bounds are documented and no stronger claim is made. | Choose: accept the documented bound; a custom httpcore network layer with remaining-budget reads (about 60 lines, couples to httpcore internals); or an async client with `asyncio.timeout`. Needs an ADR-0013 note either way. |
| AMB-21 | K §7: prompts and completions must not be logged at INFO, and DEBUG prompt logging must be disabled in `prod` by configuration validation. The OpenAI SDK logs its request options (including message content) at DEBUG on the `openai` logger. CII has no logging configuration yet. | `iit_chat.py` (third-party logger), `cii/config.py` (`CII_LOG_LEVEL` unused) | INFO behaviour tested (no prompt or completion text at INFO); DEBUG behaviour documented, not prevented. | When logging is configured (`cii.observability`): cap the `openai` and `httpx` loggers below DEBUG in `prod`, or drop SDK "Request options" records in the redaction filter, and reject a `prod` configuration that enables DEBUG prompt logging (K §7). |
| AMB-20 | Provider calls carry an API key; the default `httpx` behaviour (`trust_env=True`) silently routes them through `HTTP(S)_PROXY`/`ALL_PROXY` and honours `NO_PROXY`. | both httpx clients | `trust_env=False`: no ambient proxy. **Behind a mandatory proxy the live checks now fail as `connection` until an explicit proxy setting exists.** The change is one line per client to revert. | Confirm no ambient proxy; if the owner's network needs one, add an explicit, validated `CII_*_PROXY` setting (and a test) rather than relying on the environment. |

### 6.1 Owner decisions of 2026-11-24 and their effect on PR #5

Source: `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` (PR #8, documentation record;
it amends no sealed artifact and approves no live operation). Recorded here so that PR #5's
documents do not misstate them. No recommendation is turned into a decision by this table.

| Owner-selected outcome | Identifier | Effect on PR #5 |
|---|---|---|
| Dense embedding units derived from canonical chunks; canonical chunks stay the citation and evaluation unit; dense-unit hits roll up to the chunk before chunk-level fusion and deduplication | `AMB08-D06` | None in code (PR #5 has no indexing, chunking or embedding). The reconciliation proposal's per-chunk `embed_text` assumption is marked superseded |
| Qdrant physical layout conditional; no carrier-point or multivector preference; select only after capability, retrieval-equivalence, completeness, capacity and determinism tests | AMB-08 layout follow-up | None. PR #5 creates no collection and implements no layout |
| No BM25 phrase matching, as an amendment direction | `AMB08-D07` (option B) | **The replacement v2.0.0 proposal is pending approval**; the current validator still enforces the superseded phrase-matching contract and is not an acceptance gate. The proposal's "phrase matching if compatible" recommendation is marked superseded |
| Bounded conversational context behind a feature flag, default OFF | `QU-D-02` | None (M8; no agent code in PR #5) |
| Industry research capped at 12 research-ready issuers with per-issuer quotas | `D-37` (sealed register) | None (M8) |
| 220-case robustness suite (proposed 28 dev-seeded / 60 seedless development / 132 seedless final), partition isolation preserved, 80-case core M8 evaluation unchanged | `QU-D-11` | None (M8 evaluation) |

The owner has selected IIT BAAI bge-small-en-v1.5 as the dense embedding provider. PR #5 itself contains no embedding adapter; a follow-on branch now supplies the adapter candidate, offline tests and opt-in synthetic live-check command. No live embedding call has been run. No D-42 identifiers are used.

### 6.2 Current implementation versus selected target (reconciled 2026-11-24)

This describes the implementation at current PR #5 head
`e07c529c6b99460f0675a0800379c1649118be6e`; it does not imply that owner-selected target
directions are already implemented.

| Area | Current PR #5 implementation | Owner-selected target / remaining gap |
|---|---|---|
| Qdrant access | Read-only REST inspection; GET-only enforcement; legacy schema validator (not an acceptance gate) | No collection creation, point writes, embeddings, dense-unit generation, retrieval, fusion or physical layout |
| D04 point identity | No point mapper or index writer | Owner selected `point_id = chunk_id`; preserve unless a concrete D06/layout incompatibility is returned to the owner |
| D05 collection naming | Settings still include local/test/staging/production and default to `cii_dev_v1` | Target is `cii_prod_{index_id}` for manifest-tracked indexes and `cii_prod_canary_{purpose}_{generation}` for isolated canary/smoke collections, after spec approval |
| D06 dense units | No chunking, unit planning, embedding or indexing implementation | Dense units derive from canonical chunks; canonical chunks remain citation/evaluation units; hits roll up before chunk-level fusion/dedup. Detailed unit contract/layout remain open |
| D07 lexical configuration | Validator remains stale and is not an acceptance gate | No-phrase is the owner-selected amendment direction; the proposed v2.0.0 contract must be approved before validator replacement |
| Embedding provider | Follow-on IIT BGE adapter candidate; not part of PR #5 | IIT BAAI bge-small-en-v1.5 is selected; D06 planning and Qdrant layout remain separate gates |

**Disposition.** The read-only adapter and conformance validator are useful bounded foundation and
remain. These differences are later implementation/approval gates, not reasons to discard the
foundation. No code, schema, SQL, validator, live service or sealed artifact changed in this
documentation reconciliation.

---

## 7. Independent review and resulting fixes

After the first implementation commit, a separate reviewer (fresh context, read-only, no network)
examined the diff. Every finding was reproduced locally before it was fixed, and each fix has a
regression test; a mutation check confirmed those tests fail against the pre-fix code.

| Finding | Severity | Disposition |
|---|---|---|
| Database URL query parameters could override host, port and TLS (`?port=6543`, `?host=/socket`, `?sslkeylogfile=`, `ssl_min_protocol_version`, `channel_binding`); trailing-dot host bypassed the pooler rule | High | Fixed: no query parameters; strict host syntax; effective libpq target verified |
| Some exceptions escaped untranslated and carried the key (`httpx.DecodingError`; `UnicodeEncodeError` from a non-ASCII key; `RecursionError` on nested JSON) | Medium | Fixed: header-safe key validation, adapter catch-alls, `RecursionError` handled |
| httpx timeouts are per operation, not total | Medium | Mitigated, **not** fixed as first stated: deadline hooks check after the headers and between body chunks; header-phase trickling is unbounded (§4.5, round 3, AMB-19) |
| Health check read TLS of the pooler link and did not verify the statement timeout | Medium-low | Fixed: client-side `ssl_in_use`; timeout read in ms and compared |
| Transient `SSL SYSCALL` drops and 57P0x classified non-retryable; host names containing "ssl" misclassified | Low | Fixed: specific marker lists; 57P class retryable |
| Unescaped `@` in the password exposed part of it in `repr` | Low | Fixed by host-syntax validation |
| `CIIError` not picklable | Low | Fixed: `__reduce__` |
| Test gaps (relative imports, `gethostbyname`, async psycopg, own-client TLS, host/port override) | — | Fixed: tests extended |
| Stub-engine health test cannot prove ordering inside a real PostgreSQL transaction | — | Accepted limitation; covered by owner-run P-PG-02 (§8). Round 4: verified against a genuine loopback PostgreSQL 16 server (§7.2, R4-05); Supabase itself still live-only |
| Blank new settings made the unrelated preflight exit 2 | — | Fixed: blank means default for the PR #5 settings; invalid values still fail fast |

### 7.1 Independent review, round 3: dispositions

Each blocking finding was reproduced on the unmodified code first, and each fix has tests that fail
against the pre-fix code (mutation checks are in the verification report). The report's own
numbering for F-04…F-14 was not available in the repository, so those items are listed by topic.

| Finding | Severity | Disposition |
|---|---|---|
| **F-01** `strip_reasoning` took positions from `text.lower()` and sliced the original. U+0130 (İ) lowercases to two code points, shifting every later index: the answer was truncated (`İİİSECRET</think>ok` → empty) or tag fragments and reasoning were kept (`İ×7 + <think>…` kept the whole tag) | Blocking | **Fixed.** All positions come from regex matches on the string being cut; one flag set for all three patterns. 45 of the new tests fail on the old code. ASCII behaviour is identical (5,000-case differential against the previous implementation) |
| **F-02** Connect-time libpq failures arrive as `psycopg.OperationalError` with `sqlstate=None`; a missing database was classified retryable `unavailable`. Also: a database named `certificate` was classified `tls`, and a relation named `timeout expired` as a connect timeout | Blocking | **Fixed** (§4.3). Cases are **recorded from the real driver**, not constructed. The earlier statement "SQLSTATE-first classification" was true only for errors after the connection exists |
| **F-03 / F-05** "total deadline" claims | Blocking (claim) | **Corrected, not engineered away.** Measured (§4.5): header trickling is not bounded by the guard. Claims in code, docs and tests now state the observed bounds; the decision on a strict deadline is AMB-19 |
| Response size and decompression limits | High | **Fixed**: identity encoding only, 2 MiB cap, refused before decoding; compression bomb refused with no decoder call |
| URL user information, query and fragment | High | **Fixed**: rejected in `Settings`, `IITChatConfig` and `QdrantConfig`; messages never echo the value |
| Collection-name validation | Medium | **Fixed**: conventions §6 allowlist; `..` previously survived percent-encoding and would have read `/` |
| `trust_env` / proxy behaviour | Medium | **Decided and documented**: `trust_env=False` (AMB-20). Behaviour change, flagged for the owner |
| `require_ready` wording | Low | **Fixed**: states it is a legacy collection-contract conformance check, not the M6 gate (AMB-08) |
| Missing `pip-audit` / `gitleaks` CI gates | Medium | **Fixed**: `security-scans` job; the CI test step now also runs with warnings as errors, matching the command the verification report used locally |
| CT-01 JSON Schema snapshot deferred | Low | **Done** rather than deferred: `schemas/contracts.json`, `python -m cii.contracts.export`, `test_schema_snapshot.py`. The `cii contracts export` sub-command of F §7 is not added (no `cii` CLI exists yet) |
| libpq `connect_timeout` floor | Info | Documented: a configured 1 s waits 2 s (observed) |

### 7.2 Independent review, round 4 (2026-11-24): dispositions

Full re-review of the code at `660f08f` against F §3/§4.1/§6/§7, conventions §2–§3.7, E §3.4,
G §8, K §4/§7, ADR-0005, ADR-0013, superseded collection specification and the owner record of 2026-11-24. Evidence is in
the verification report §11.

| Finding | Severity | Disposition |
|---|---|---|
| R4-01 PR #5 documents misstated owner-selected outcomes of 2026-11-24: the reconciliation proposal recommended phrase matching (owner direction `AMB08-D07` B: none), assumed one embedding per chunk (`AMB08-D06`: dense units) and treated ADR-0004's Cloud Inference provider as superseding the sealed IIT-embeddings references (owner: unresolved, no provider selected) | Medium (governance accuracy) | **Fixed** in documents only: status block and inline `[superseded 2026-11-24]` / `[corrected 2026-11-24]` notes in the proposal; AMB-05 and AMB-08 rewritten; §6.1 added. No sealed artifact, spec or validator changed |
| R4-02 Residual "total deadline" wording: §4.2 ("timeouts (including the total deadline)"), the internal request-extension key `cii.total_deadline`, a comment in the measurement tool and the PR description | Low (claim accuracy) | **Fixed**: wording; key renamed `cii.deadline_check` (private; no behaviour change); the PR description is rewritten after the final head is known |
| R4-03 Logging: no test covered K §7's "prompts and completions are not logged at INFO"; at DEBUG the OpenAI SDK logs request bodies, including prompt text, which the documents did not say | Medium (K §7, T-17) | **Test added** (`test_prompts_and_completions_are_not_logged_at_info`; a mutation that logs the request body at INFO makes it fail). DEBUG behaviour **documented** as AMB-21; the `prod` configuration control needs the logging setup, which is not in PR #5 |
| R4-04 `APPROVED_DENSE_MODEL` was annotated "ADR-0004 decision 2", which reads as a provider decision | Low | **Fixed**: the comment and §4.2 state it is legacy collection-contract settings conformance and selects no provider |
| R4-05 Read-only ordering, rollback, client-side TLS detection, applied statement timeout and `verify-full` host-name checking were evidenced only by a stub engine and source reading | Evidence gap | **Closed at loopback level**: `tests/tools/check_db_health_local_postgres.py` runs the real adapter against a genuine PostgreSQL 16 server on 127.0.0.1 with a throwaway CA; all ten expectations held (report §11.4). Supabase behaviour remains live-only (L) |
| R4-06 Verification metadata stale: PR description head `84b9cc7`, run #20 and 355 tests; report §10.7 said the `security-scans` job had never run (run #22 ran it successfully on `660f08f`) | Low (metadata) | **Fixed** in report §11 and the PR description |
| Validator optional-index warnings cover `report_period_end` only, not `issuer_id`/`artifact_id` | Info | **Not changed**: inherited byte-for-byte from PR #4's owner-reviewed preflight, warning-only, and already explained in the proposal §6 |
| GitHub Actions referenced by tag (`@v4`, `@v5`), not by commit SHA; `uv`/`pip-audit` installed by version without hashes | Info (supply chain) | **Deferred** (hardening, not a defect): pinning actions by SHA and hash-pinning the CI tool installs is recommended before M9 |

## 8. Verifying against the live services (owner, local, read-only)

Not run in this PR. The evidence level of every IIT and PostgreSQL behaviour (unit test, library
source inspection, or live-only) and the exact owner-run commands with expected outcomes are in
`docs/implementation/pr5-live-verification-procedure.md`. In short:

```bash
uv run python -m cii.live_checks all
```

runs the read-only `iit-models`, `qdrant` and `postgres` checks against the real services using
the owner's local environment, and prints a JSON report without secrets.
`uv run python -m cii.live_checks iit-chat --allow-iit-quota` sends one short completion.

## 9. Deferred work

* Live preflight execution and capability-flag generation (M1 gate, ADR-0013).
* A `cii contracts export` sub-command (F §7); the exporter and snapshot test exist (`python -m cii.contracts.export`).
* A strict total request deadline (AMB-19) and an explicit proxy setting if the owner's network needs one (AMB-20).
* K §7 logging controls: redaction filter, `openai`/`httpx` logger levels and the `prod` validation that disables DEBUG prompt logging (AMB-21; `cii.observability`).
* Deterministic UUIDv5 helpers (conventions §2.2, CT-03) and point-ID mapping (blocked by AMB-08).
* Model usage ledger and quota guard (needs migrations; ADR-0013 decision 5).
* Alembic migrations 0001–0004 against a scratch database (P-PG-05), never against a live project
  without approval.
* S3/local object-store adapters (D-34), full `VectorStore` (M6), embeddings port (AMB-05).
