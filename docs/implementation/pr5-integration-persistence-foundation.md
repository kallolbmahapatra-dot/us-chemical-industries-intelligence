# PR #5 — Integration and Persistence Foundation

**Status:** implementation ready for review (draft PR). Not merged. No live service was contacted.
**Branch:** `feat/pr5-integration-persistence-foundation`, based on PR #4 head
`47e765825ac221908fbcca6b86c3d37f1fa25f18` (`feat/d39-qdrant-cloud-retrieval-decision`).
PR #4 itself was not modified, retargeted, merged or closed. `main` was not changed.
**Applies to:** M1 integration foundation (O §2 "M1 main work": contracts, settings, ports and
fakes, model gateway, Qdrant/PostgreSQL/object-store adapters). It is not the complete M1
milestone and does not claim any M1 gate (N §7).

This document separates three kinds of basis for every element:

* **Approved** — an owner decision recorded in the decision register or an accepted ADR
  (D-14, D-15, D-29, D-30, D-32, ADR-0004 / Qdrant spec v1.0.1 design).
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
| `cii/platform/httpx_guards.py` | Total request deadline hooks; header-safe credential check |
| `cii/platform/models/gateway.py` | `ChatModel` protocol |
| `cii/platform/models/sanitize.py` | `<think>` removal, `raw_reasoning_present` detection |
| `cii/platform/models/iit_chat.py` | `IITChatConfig`, `ChatCapabilities`, `IITChatModel` |
| `cii/platform/vectorstore/base.py` | `VectorStoreInspector` protocol (read-only subset of F §3 `VectorStore`) |
| `cii/platform/vectorstore/qdrant_schema.py` | Pure validator for Qdrant spec v1.0.1 §2/§5; server-version check |
| `cii/platform/vectorstore/qdrant.py` | `QdrantConfig`, `QdrantReadOnlyClient` (GET only), `inspect_collection`, `require_ready` |
| `cii/platform/db.py` | `DatabaseConfig`, `Database` protocol, `SqlAlchemyDatabase`, `DatabaseHealth`, `translate_database_error` |
| `cii/platform/objectstore/base.py` | `ObjectStore` protocol with the G §8 immutability contract |
| `cii/platform/objectstore/keys.py` | `content_address_key`, `validate_object_key`, `digest_of_key` |
| `cii/config.py` | Existing PR #4 settings, extended with bounded timeouts and database settings |
| `cii/preflight.py` | Existing PR #4 preflight; Qdrant schema rules now delegate to the shared validator |
| `tests/fakes/` | `FakeChatModel`, `InMemoryObjectStore`, `FakeDatabase`, `FakeVectorStoreInspector`, SQLAlchemy stub, Qdrant HTTP double |
| `tests/fixtures/qdrant/` | Synthetic Qdrant 1.20.x REST payloads (labelled synthetic, see its README) |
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
| Reasoning removal | ADR-0013 decision 4, ADR-0011 decision 8, K §6, RES-07 (specified) | `platform/models/sanitize.py` | `test_sanitize.py`, `test_reasoning_content_field_is_flagged_but_never_returned` |
| Token usage reported or estimated | ADR-0013 decision 6; E `model_usage_ledger` (specified); AMB-04 | `IITChatModel._usage` | `test_missing_or_invalid_usage_is_estimated_and_flagged` |
| TLS verification always on; private CA only for IIT | K §4, T-15, SEC-T-14 (specified) | `platform/tls.py` | `test_tls.py`, `test_no_setting_can_disable_tls_verification` |
| Bounded timeouts | ADR-0013; K §4; assignment (specified) | `iit_chat._timeout`, `QdrantConfig.timeout_s`, `DatabaseConfig` | per-request timeout assertions; settings bound tests |
| Qdrant collection contract | Qdrant spec v1.0.1 §2, §5 (owner-approved design); ADR-0004 decisions 2–3 | `vectorstore/qdrant_schema.py` | `test_qdrant_schema.py` (synthetic 1.20.x payloads); unchanged `tests/test_preflight.py` |
| Qdrant ≥ 1.20.0 | spec v1.0.1 §2 (owner-approved design) | `server_version_supported` | `test_server_version_parsing`, `test_old_server_version_fails_the_inspection` |
| Read-only Qdrant access, no collection changes | spec v1.0.1 §1, §9; assignment prohibition | `vectorstore/qdrant.py` | `test_non_get_requests_are_refused…`, GET-only assertions |
| Supabase PostgreSQL ≥ 15, session/direct mode | ADR-0005 decisions 1–2 (specified); A-04; D-14 (approved) | `platform/db.py` | `test_db.py` (pooler port 6543 rejected, version check) |
| SQLAlchemy 2 Core + psycopg 3 | ADR-0005 decision 3 (specified) | `SqlAlchemyDatabase` | `test_real_engine_passes_verify_full_and_timeouts_to_libpq` (driver patched) |
| TLS `verify-full`, bounded connect/statement timeouts | K §4 (specified); assignment | `DatabaseConfig.connect_args` | `test_connect_args_always_verify_full…`, URL rejection table |
| Read-only health check | P-PG-01/02 subset (specified, preflight not run) | `SqlAlchemyDatabase.health_check` | `test_health_check_runs_read_only_and_rolls_back` |
| Object store port, content addressing, no overwrite | F §3; ADR-0005 decisions 4–5; G §8; E §3.4 CHECK (specified) | `platform/objectstore/` | `tests/contract/test_object_store_conformance.py`, `test_objectstore_keys.py` |
| No live calls in unit tests | N §1 (specified) | `tests/conftest.py` | `tests/security/test_no_network.py` |
| Secrets never in repr, errors, logs | K §4, §7; T-12, T-17; SEC-T-03/11/13 (specified) | all adapters | `tests/security/test_secret_handling.py`, log capture in `test_iit_chat.py` |
| Python 3.12 and locked dependencies | D-30 (approved) | `pyproject.toml`, `uv.lock`, CI | `uv lock --check`, hash-locked wheel install (verification report) |
| Dependency vulnerability check | K §9, T-13 (specified) | — | `pip-audit` (verification report) |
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
  request, so a total deadline of `timeout_s` is also enforced after the headers and between
  body chunks; worst case ≈ `timeout_s` plus one blocked read.
* The API key must be printable ASCII without whitespace (rejected at configuration, never
  echoed), so it can never trigger an encoding error that would carry the header value.
* Outgoing headers: `Authorization: Bearer …`, standard HTTP headers, `User-Agent: cii/0.1.0`.
  SDK telemetry (`x-stainless-*`) and `OpenAI-Organization`/`OpenAI-Project` headers are removed,
  except `x-stainless-raw-response: true`, which the SDK reads back to return the raw response.
* The response body is parsed and validated by CII: non-JSON → `LLM_MALFORMED_JSON`; missing
  `model`, empty `choices`, non-string `content` or a non-string `finish_reason` →
  `LLM_SCHEMA_INVALID`. The first choice is used.
* `available_models()` / `configured_model_listed()` read `GET {base_url}/models` (P-CHAT-03).

| Condition | `ErrorCode` | retryable | `details.failure` |
|---|---|---|---|
| HTTP 401 / 403 | `LLM_HTTP_4XX` | no | `authentication` |
| HTTP 429 | `LLM_RATE_LIMITED` | yes | `rate_limited` |
| HTTP 400/413/422 naming the context length | `LLM_CONTEXT_OVERFLOW` | no | `context_overflow` |
| Other HTTP < 500 (including an unfollowed redirect) | `LLM_HTTP_4XX` | no | `http_client_error` |
| HTTP ≥ 500 | `LLM_HTTP_5XX` | yes | `unavailable` |
| Connect or read timeout | `LLM_TIMEOUT` | yes | `timeout` |
| Certificate or handshake failure | `LLM_TLS_ERROR` | no | `tls` |
| Connection refused / DNS / reset | `LLM_HTTP_5XX` (AMB-02) | yes | `connection` |
| Any other client-side exception (catch-all, F §6 rule 1) | `LLM_HTTP_5XX` | no | `client_error` |
| CA bundle cannot be loaded (construction) | `LLM_TLS_ERROR` | no | `ca_bundle_unreadable` |

### 4.2 Qdrant (`QdrantReadOnlyClient`)

* `QdrantConfig.from_settings` refuses settings that deviate from spec v1.0.1 (dense vector name,
  384 dimensions, `intfloat/multilingual-e5-small`, `qdrant_fulltext_bm25`).
* Only `GET /` and `GET /collections/{name}` are issued; an httpx request hook raises
  `ReadOnlyViolation` for any other method before the transport is reached.
* `inspect()` returns server version support, schema failures and warnings; `require_ready()`
  raises `INDEX_NOT_READY` with the failure list. Missing required indexes or wrong required
  parameters are failures; a missing optional `report_period_end` index is a warning (spec §5).
* Errors: 401/403 → `QDRANT_UNAVAILABLE` (not retryable, `authentication`); 404 on the collection
  → `INDEX_NOT_READY` (`collection_missing`); 429 and ≥ 500, timeouts (including the total
  deadline) and connection failures → `QDRANT_UNAVAILABLE` (retryable); TLS, malformed or
  undecodable responses (including excessively nested JSON) → `QDRANT_UNAVAILABLE` (not
  retryable); any other client-side exception → `client_error` (not retryable).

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
* `translate_database_error` maps driver errors to `StorageError` (AMB-03): authentication
  (28P01/28000), statement timeout (57014), connect timeout, TLS trust failures (specific
  certificate/handshake phrases only), missing database (3D000), unavailable (08xxx, 53300,
  57P01–57P03, transient `SSL SYSCALL`/closed-connection drops, operational/interface errors),
  pool timeout, other database errors. Classification follows the underlying driver error, not
  the SQLAlchemy wrapper type. Only the SQLSTATE is kept; the server message is inspected and
  discarded.

### 4.4 Object storage (`ObjectStore` port)

The port contract (in `objectstore/base.py`) and the conformance suite fix the semantics every
future adapter must meet: content-addressed keys only, suffix matching the codec, idempotent put,
`STORE_HASH_MISMATCH` instead of overwrite, `STORE_NOT_FOUND` on a missing get. Only the
in-memory fake implements it in this PR.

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
  are absent.
* **TLS:** `CERT_REQUIRED`, hostname checking, TLS ≥ 1.2; the IIT CA bundle is added to a
  dedicated context only; there is no configuration switch that disables verification.
* **Network in tests:** sockets, DNS and psycopg connections are blocked for every test.
* **Repository hygiene:** a test fails if any `.env`, key or certificate file is present in the
  working tree; the CI lock check and `pip-audit` cover the dependency supply chain.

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
| AMB-05 | ADR-0013 and F §3 assume an IIT embeddings endpoint (`EmbeddingModel`); ADR-0004 found none and moved dense embeddings to Qdrant Cloud Inference (server-side embedding at upsert/query). | `contracts/model_gateway.py` | `EmbeddingModel`/`EmbeddingRequest`/`EmbeddingResponse` not implemented. | Decide at M6 whether the port remains (e.g. for preflight canaries) or is replaced by Qdrant `Document` inference; amend F §3 and ADR-0013. |
| AMB-06 | F §3 `VectorStore` includes create/upsert/delete/drop; this PR is prohibited from them. | `vectorstore/base.py` | Read-only `VectorStoreInspector` (F's `server_version` + raw collection read-back). | Implement the full port at M6 behind separately reviewed setup steps. |
| AMB-07 | F §3 names `qdrant-client` for the Qdrant adapter. | `vectorstore/qdrant.py` | Plain REST over `httpx` for the read-only adapter (validator needs the raw REST read-back; PR #4 preflight already uses REST; avoids grpc/numpy dependencies and client/server model skew). | Confirm for read-only inspection; decide the M6 write-path client separately. |
| AMB-08 | Qdrant spec v1.0.1 payload/point rules differ from H §4.2 `payload.v1` and conventions §2.2: `accession_number` vs `accession`; `section` vs `section_code`; `document_status` (`staged/indexable/superseded/quarantined`) vs `doc_status` (`active/withdrawn/superseded`); `filing_date` datetime vs `filing_date_int`; `issuer_id` vs `issuer_ids`; point ID = UUIDv5(namespace, chunk_id) vs point ID = `chunk_id`. H §4.1 also lists `scoring: true`, English stemmer and stopwords, which spec v1.0.1 does not. | spec v1.0.1, H §4.1–4.2, conventions §2.2 | Validator follows spec v1.0.1 as instructed (ADR-0004); `PayloadV1` and point-ID mapping are **not** implemented; stemmer/stopwords not validated. | Reconcile in spec v1.0.2 or an H amendment before any indexing (M6). |
| AMB-09 | Collection name `cii_dev_v1` (spec v1.0.1) vs conventions §6 `cii_{env}_{index_id}` with a three-segment `index_id`. | spec v1.0.1, conventions §6 | Collection name stays configurable, default `cii_dev_v1`. | Align naming when the index manifest is implemented. |
| AMB-10 | Implemented settings (PR #4) use `CII_`-prefixed credential names (`CII_IIT_API_KEY`), `CII_ENVIRONMENT` with `local/test/staging/production`, and `CII_SEC_USER_AGENT_*`; conventions §6 / K §4 / preflight spec name `IIT_LLM_API_KEY`, `DATABASE_URL`, `QDRANT_API_KEY`, `CII_ENV` with `dev/ci/prod`, and `CII_SEC_UA_*`. | `cii/config.py`, `.env.example` | Follows the existing implemented convention (`CII_DATABASE_URL`, etc.); renames nothing. | Owner chooses one convention; apply it in one dedicated rename PR. |
| AMB-11 | M §1 places settings in `cii/platform/config.py` on pydantic-settings with `SecretStr` (K §4); PR #4 implemented `cii/config.py` as a frozen dataclass with `repr=False`. | `cii/config.py` | Extends the existing dataclass; does not move it. | Migrate with AMB-10 if the owner wants the specified mechanism. |
| AMB-12 | Identifier collisions: "D-39" in the sealed register is the NT single Part II box decision, while `docs/decisions/ADR-0004…` is titled "ADR-0004 (D-39)" (Qdrant); `ADR-0004` also exists as the sealed "modular monolith" ADR. | `docs/decisions/ADR-0004-…`, sealed register | Not modified (PR #4 content). | Renumber the Qdrant decision in a docs-only change. |
| AMB-13 | `README.md` already differs from its `SHA256SUMS.json` seal on the PR #4 head (changed in `94954c3`/`bde8571`). | `README.md`, `SHA256SUMS.json` | Neither file touched; PR #5 documentation lives in new files. | Owner decides whether to reseal (as with D-38) or revert. |
| AMB-14 | K §4 says no custom CA for Supabase; Supabase `verify-full` may require the provider CA. | `cii/platform/db.py` | `CII_DATABASE_SSL_ROOT_CERT` = `system` (default) or a CA file path; `verify-full` either way. | Determine at P-PG-02 on the real project; amend K §4 if a provider CA is needed. |
| AMB-15 | M places storage-key derivation in `cii.registry.storage_keys`. | `cii/platform/objectstore/keys.py` | Rule lives next to the port until the registry module exists. | Move or re-export when `cii.registry` is created (REG-U-01). |
| AMB-16 | D-34 (object storage provider) is open. | `cii/platform/objectstore/` | Port, rules and fake only; no S3 or local adapter; no storage settings. | Resolve D-34, then add adapters behind the conformance suite. |
| AMB-17 | The exact Qdrant 1.20.2 REST serialization of text-index `scoring` was not captured from the live cluster (spec v1.0.1 §5 requires it). | `tests/fixtures/qdrant/` | Fixtures are synthetic and labelled; validator accepts `true`, `"bm25"`, `{"type": "bm25"}`. | Owner captures one read-only `GET /collections/cii_dev_v1` locally and adds it as a fixture. |
| AMB-18 | Preflight spec P-QD-02 creates and deletes a temporary collection; this PR must not change any collection. | `specs/integration_preflight.v1.1.yaml` | Not implemented. | Run P-QD-02 only in the separately authorized setup step. |

---

## 7. Independent review and resulting fixes

After the first implementation commit, a separate reviewer (fresh context, read-only, no network)
examined the diff. Every finding was reproduced locally before it was fixed, and each fix has a
regression test; a mutation check confirmed those tests fail against the pre-fix code.

| Finding | Severity | Disposition |
|---|---|---|
| Database URL query parameters could override host, port and TLS (`?port=6543`, `?host=/socket`, `?sslkeylogfile=`, `ssl_min_protocol_version`, `channel_binding`); trailing-dot host bypassed the pooler rule | High | Fixed: no query parameters; strict host syntax; effective libpq target verified |
| Some exceptions escaped untranslated and carried the key (`httpx.DecodingError`; `UnicodeEncodeError` from a non-ASCII key; `RecursionError` on nested JSON) | Medium | Fixed: header-safe key validation, adapter catch-alls, `RecursionError` handled |
| httpx timeouts are per operation, not total | Medium | Fixed: total deadline hooks on both HTTP adapters |
| Health check read TLS of the pooler link and did not verify the statement timeout | Medium-low | Fixed: client-side `ssl_in_use`; timeout read in ms and compared |
| Transient `SSL SYSCALL` drops and 57P0x classified non-retryable; host names containing "ssl" misclassified | Low | Fixed: specific marker lists; 57P class retryable |
| Unescaped `@` in the password exposed part of it in `repr` | Low | Fixed by host-syntax validation |
| `CIIError` not picklable | Low | Fixed: `__reduce__` |
| Test gaps (relative imports, `gethostbyname`, async psycopg, own-client TLS, host/port override) | — | Fixed: tests extended |
| Stub-engine health test cannot prove ordering inside a real PostgreSQL transaction | — | Accepted limitation; covered by owner-run P-PG-02 (§8) |
| Blank new settings made the unrelated preflight exit 2 | — | Fixed: blank means default for the PR #5 settings; invalid values still fail fast |

## 8. Verifying against the live services (owner, local, read-only)

These steps were **not** run in this PR. They need the owner's credentials and the IIT CA bundle,
which must stay on the owner's machine (never in Git, PR comments or chat). Each step is read-only
except 7.1(b), which sends one short chat completion and therefore uses IIT quota.

1. Install locked dependencies: `uv sync --locked --extra dev` (or `python -m pip install -e ".[dev]"`).
2. Export the variables documented in `.env.example` in the local shell.
3. IIT (A-01, P-CHAT-03/04):
   (a) `IITChatModel(IITChatConfig.from_settings(Settings.from_env())).configured_model_listed()`
   must return `True`;
   (b) one `complete(...)` with a two-line synthetic prompt should return a `ChatResponse`;
   record `finish_reason`, whether `usage` was reported and whether reasoning was present.
4. Qdrant (spec §9 read-only preflight):
   `QdrantReadOnlyClient(QdrantConfig.from_settings(Settings.from_env())).inspect()`; a missing
   `cii_dev_v1` returns `INDEX_NOT_READY` (it is never created by this code).
5. PostgreSQL (P-PG-01/02 subset):
   `SqlAlchemyDatabase(DatabaseConfig.from_settings(Settings.from_env())).health_check()`;
   expect `ok=True` (PostgreSQL ≥ 15, TLS in use, read-only transaction).

---

## 9. Deferred work

* Live preflight execution and capability-flag generation (M1 gate, ADR-0013).
* JSON Schema export and snapshot test of contracts (F §7, CT-01).
* Deterministic UUIDv5 helpers (conventions §2.2, CT-03) and point-ID mapping (blocked by AMB-08).
* Model usage ledger and quota guard (needs migrations; ADR-0013 decision 5).
* Alembic migrations 0001–0004 against a scratch database (P-PG-05), never against a live project
  without approval.
* S3/local object-store adapters (D-34), full `VectorStore` (M6), embeddings port (AMB-05).
