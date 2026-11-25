# Phase 2 (Backend) — Engineering Decision Log

**Branch:** `feat/backend-full-application-20261125` (parent `remediation/consolidated-audit-20261125` @ `7b33303`)
**Purpose:** every material engineering decision taken while implementing the backend, with the alternatives
considered and the evidence. Owner-level decisions are *not* taken here; they are listed in
`PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md`.

Format: **ID — decision** · context · options considered · choice and reason · evidence · reversibility.

---

## BE-D-01 — Ship the sealed v0.9.3 DDL verbatim as migrations 0001–0014

- **Context.** The baseline had no migrations. `architecture-design/v0.9.3/E_DATA_MODEL.md` §3 holds complete SQL and
  the sealed package ships its own extraction in `architecture-design/v0.9.3/sql/`.
- **Options.** (a) Re-derive a schema from the 16 entities named in the target architecture. (b) Apply the sealed SQL
  unchanged and put anything newer in additive migrations.
- **Choice.** (b). The sealed schema is the approved data model, including roles, row-level security and the
  evaluation-freeze guards; re-deriving it would silently fork it.
- **Evidence.** All 14 sealed scripts and the two additive ones apply to PostgreSQL 16.15 through the Alembic runner
  (`tests/integration/test_migrations.py`). `tests/unit/platform/test_migrations.py` compares the shipped copies with
  the sealed files byte for byte and refuses destructive statements in additive scripts.
- **Reversibility.** The sealed revisions are forward-only (the sealed package provides a downgrade only for 0014).

## BE-D-02 — Additive migrations 0015 and 0016

- **0015** adds: visitor-advisory acceptance columns on `chat_session` (ADR-0017 D-01) and a unique active session
  per visitor reference; `dense_unit_plan` / `dense_unit` (AMB-08 D06, proposed — gates open); `index_manifest.
  dense_config` (collection spec v2.0.0 §7 generation identity); RLS and grants for the new tables following 0013.
- **0016** seeds `ref_edgar_location_code` with the 50 states, DC and five territories only. The foreign-country and
  Canadian-province codes of the SEC table are EDGAR-specific; they were **not** entered from memory. Until a verified
  snapshot is loaded, an issuer with such a code has `us_domiciled = NULL` (undeterminable), never `false`.
- **Not applied anywhere live.** Migrations ran only against a disposable local PostgreSQL.

## BE-D-03 — Alembic history table lives in `cii_meta`, not in `cii`

- **Reason.** Migration 0013 grants the worker role read/write on every table present in schema `cii` when it runs.
  A history table there would be writable by an application role. `cii_meta.alembic_version` is not.
- **Evidence.** `test_migration_history_is_not_in_the_application_schema`.

## BE-D-04 — Operator-run migrations need an explicit database-name confirmation

- `alembic upgrade` reads `CII_MIGRATION_DATABASE_URL` (validated, `sslmode=verify-full`) and refuses to run unless
  `CII_MIGRATION_CONFIRM_DATABASE` equals the database name. This implements "no live migration without separate
  owner authorization" as a control rather than a convention.

## BE-D-05 — Independent IIT chat and embedding credentials; canonical vs wire model name

- **Defect corrected.** `IITEmbeddingConfig.from_settings` used the chat key and chat CA for the embedding service.
- **Now.** `CII_IIT_EMBEDDING_API_KEY` and `CII_IIT_EMBEDDING_CA_BUNDLE_PATH` are required for embeddings; there is no
  fallback to the chat credential in either direction (tests prove neither key nor CA crosses services).
- **Model name.** The embedding quickstart documents the request model as `bge-small-en-v1.5`; the adapter previously
  sent `BAAI/bge-small-en-v1.5`. The adapter now sends the documented wire name (`CII_IIT_EMBEDDING_WIRE_MODEL`,
  default `bge-small-en-v1.5`), accepts either spelling in the response, and always reports the canonical identity
  `BAAI/bge-small-en-v1.5` in `EmbeddingResponse.model_id` so index manifests stay consistent.
- **Not verified live** (see BE-D-09): which spelling the service echoes is unknown; both documented spellings are
  accepted and anything else fails closed.

## BE-D-06 — Shared-key request queue for Qwen

- One process-wide FIFO gate per (service URL, key); pacing to 60 requests/minute; retry only adapter-classified
  temporary errors with 2, 4, 8 s delays; total time bounded by `queue wait + one request timeout`.
- **Limit.** The gate is per process. Run one API process per key, or expect the service's own `429` and the retry
  policy. A cross-process lock is not implemented.

## BE-D-07 — Embedding batching

- At most 16 inputs per request (service limit), sequential, order-preserving, all-or-nothing; capacity errors are
  retried after 1, 2, 4 s (the quickstart's "wait briefly and retry the batch"). No chat rate limit is assumed for
  the embedding service. No truncation or tokenization happens in the adapter or the batcher.

## BE-D-08 — Qdrant REST shapes taken from the official client models, not from memory

- **Context.** The lexical BM25 query shape for Qdrant 1.20 was not recorded anywhere in the repository, and the
  vendor documentation is not reachable from the build sandbox.
- **Evidence used.** The generated REST models inside the official `qdrant-client==1.20.0` wheel from PyPI
  (SHA-256 `0ab261197a497d16f3bf8a663c22e994f485c9fd7212d3c8b07c1a9de32fc152`), inspected offline; the package is **not** a project dependency.
  - Lexical: `POST /collections/{c}/points/query` with `{"query": {"text": {"query": "<text>", "scoring": {"bm25":
    {"k": 1.2, "b": 0.75}}}}, "using": "lexical_text", ...}` (`TextQuery`, `TextQueryInput`, `Bm25Scoring`).
  - Text index: `{"type": "text", "tokenizer": "word", "lowercase": true, "phrase_matching": false, "stemmer":
    {"type": "snowball", "language": "english"}, "stopwords": "english", "scoring": true | {"type": "bm25"}}`.
  - Dense: `{"query": [...], "using": "dense", ...}`; result `{"result": {"points": [{"id", "version", "score",
    "payload"}]}}`.
- **Still unverified.** The live cluster's read-back serialization and behaviour. Offline evidence is not a live
  conformance claim.

## BE-D-09 — Live smoke tests were not possible from the build sandbox

- The sandbox's egress policy refuses `www.sec.gov`, `data.sec.gov`, the Qdrant cluster host and `huggingface.co`
  (HTTP 403 on CONNECT), and its proxy cannot tunnel the IIT ports 1034/1035. In addition the provider adapters
  deliberately ignore ambient proxy settings (`trust_env=False`), and only the embedding key and the two CA
  certificates were available (no chat key, no Qdrant key).
- **Consequence.** No live IIT, Qdrant, SEC or Supabase request was made in this phase. Owner-run commands are in
  the phase report.
