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

## BE-D-10 — Contracts kernel: where the sources disagreed

CONTRACT_VERSION 2.1.0 (additive). Choices made where the sealed F text, the DDL, the AMB-08 register and the UI
branch disagreed (full list in the contracts module docstrings and `tests/unit/contracts/spec_readers.py`):

- **Qdrant payload:** AMB-08 `payload.v1` wins over H §4.2 (`accession_number`, required `normalized_artifact_id`,
  `section_title`/`heading_path` only inside `locator`, absent keys instead of nulls, `doc_status` enum). `issuer_ids`
  must equal `issuer_id_for(cik)` of the aligned `ciks`; both SEC URLs must lie in the `archive_cik` directory.
- **Timestamps:** conventions §4 wins over F's `datetime`: every timestamp is timezone-aware.
- **Verbatim text:** `ChunkText`, `DenseUnit`, `PayloadV1`, `RetrievedChunk` and `EmbeddingRequest` do not strip
  whitespace (F §4.1 strips every string), because stripping breaks `text_sha256`, character offsets and the
  dense-unit input hash. Deliberate, limited deviation (`VerbatimContractModel`).
- **DDL CHECKs as validators:** row models reject what the database would reject (`ck_archive_*`, artifact provenance
  by class, fact period shape, calculation value ⇔ status, 365-date availability window, frozen manifests).
- **Citations** are stricter than the UI branch demo: a chunk citation needs both SEC URLs; a fact/calculation citation
  without a verified filing carries `CITATION_URL_UNVERIFIED` (H §8.2 V4a).
- **Enum member names** equal values except where the value is not an identifier (`FormFamily.form_10k`,
  `ConsistencyStatus.passed`, `CriticVerdict.passed`, `JobSubjectType.global_`, …). The UI branch uses upper-case
  member names; JSON values are identical (41 shared models and 39 enums diffed equal except the `ErrorCode` superset).
- **Availability reason texts:** ported from the UI branch; the sealed `availability_rules.v1.1.yaml` has different
  templates with placeholders — an owner/UI decision which wins (open issue).
- **`form_family_of`:** also maps `20-F/A`, `40-F/A`, `6-K/A` and `DEF 14A` (EDGAR spelling) to their families.
- **No `Environment` enum:** its mapping to the settings environment names is open owner item O-06/O-11.

## BE-D-11 — SEC connector and filing/artifact registry

Verified by the lead: 244 unit + acceptance tests (incl. the 26 ported sealed archive-CIK reference tests, R-33),
51 PostgreSQL integration tests as `cii_worker`, ruff and mypy clean.

- **Egress gate:** `HttpSecClient(egress_authorized=…)` refuses every request before it is made unless the owner set
  `CII_SEC_EGRESS_AUTHORIZED=true`; shared token bucket (default 5/s, configuration hard ceiling 9/s), circuit breaker
  (403 opens; two 429 within 60 s open for 10 min), bounded full-jitter retries, conditional GET, decoded-size cap,
  content-type and schema validation, request log without headers.
- **Choices where G §3.2 has no row:** invalid URL components raise `SEC_SCHEMA_MISMATCH` (no SEC "input invalid"
  code exists); 3xx/400/401/unrequested 304 become `SEC_CONNECTION`/`unexpected_status` (job-level retryable, not
  retried in the request); every 5xx is retried per G §3.2 although the policy YAML lists four; a `Retry-After` above
  60 s ends the request as retryable instead of sleeping.
- **Known limit:** httpx decodes gzip per chunk, so one raw chunk can expand to about 64 MB before the decoded-size
  cap applies.
- **Archive resolution:** attempts are appended; a transient result never downgrades a verified filing; a header that
  does not list the archive CIK is refused (`SEC_ARCHIVE_HEADER_MISMATCH`). The `SEC_FILER_SET_MISMATCH` warning
  event is not emitted (the condition is visible on the returned `Filing`).
- **Artifacts:** never overwrite; orphan blobs are adopted only after re-hashing; a missing object marks the
  location `missing` and the artifact `quarantined`; `register_derived` returns the existing artifact for an equal
  identity even if the new bytes differ.
- **Not implemented in this phase:** `CorpusService` (500-document corpus planning/freezing, M5); `sec_presence`
  deletion detection after two missed refreshes (no column holds the miss count); bulk submissions ZIP download.
- **Contract candidates:** `SecUrls` belongs in contracts (registry and sec share a layer, so the registry carries a
  local `ArchiveUrlBuilder` protocol); `FilingProcessingState`; `ArchiveProbeResult`/`ArchiveSelection`.

## BE-D-12 — Deterministic financial engine

Verified by the lead: 189 unit tests, 10 PostgreSQL tests (repository as the UI role `cii_app`), ruff and mypy clean.

- Metric catalogue from the normative `config/metric_catalogue.v1.0.yaml` (17 metrics) plus a separate
  `cii/finance/supplementary_metrics.v1.yaml` of reported-value metrics (`revenue_fy`, `cost_of_revenue_fy`,
  `gross_profit_fy`, `operating_income_fy`, `net_income_fy`, `operating_cash_flow_fy`, `total_assets`,
  `total_liabilities`), status `implementation_addition_pending_owner_approval` under D-19. **Cash is not offered:**
  `concept_groups.v1.0.yaml` has no cash group; adding one is an owner decision (D-19).
- `Decimal` arithmetic (precision 34), unrounded stored values, ROUND_HALF_UP display only, `calc_key` per conventions
  §2.2, full trace with every input's provenance, insert-once by `calc_key`.
- **Reasons (contract 2.2.0):** a result without a value states its exact CALC_*/FACTS_* codes; warnings are attached
  only when their `WarningCode` genuinely applies. The first implementation borrowed unrelated warning codes for
  period mismatches, conflicts and division by zero; that was rejected and replaced (BE-D-13).
- `calc_key` adds issuer and period scope entries only when no input is bound to any fact (otherwise every issuer
  would collide on one row); `definition_hash` covers H §11.1's fields (not `cross_checks`, `always_warn`,
  `warnings_on`, `sign_convention`, which H does not list — review under D-19).
- `debt_v1_rule`: no long-term debt component ⇒ not computable (never zero); one of noncurrent/current ⇒ value with
  `DEBT_COMPONENTS_PARTIAL`. Q4 is not derived (`q4_not_supported`).

## BE-D-13 — `CalculationResult.reasons` (contract 2.2.0)

`DataWarning.code` admits only `WarningCode` values, so the result had no place for the conventions §3.7 reason of a
missing value. Added `CalculationTrace.reasons` / `CalculationResult.reasons` (CALC_*/FACTS_* only), stored with the
trace, required for not_computable/not_meaningful/conflict, empty for ok. **UI impact:** the UI branch's
`CalculationResult` forbids unknown fields and must add `reasons` before it can parse API responses (open issue).

## BE-D-14 — Qdrant adapter, indexing and hybrid retrieval

Verified by the lead: 305 unit tests, 16 PostgreSQL tests, ruff and mypy clean.

- REST adapter on the hardened transport; every query carries the mandatory `issuer_ids` MatchAny scope and
  `doc_status == active`; returned points failing `PayloadV1` validation, with a non-active status or with
  `point_id != chunk_id` are dropped and counted. Writes are refused before any request unless
  `Settings.qdrant_writes_authorized_for(collection)`.
- Proposed v2.0.0 read-back validator (11 indexes, lexical parameters, phrase matching must be off), labelled
  non-normative.
- Index builds are resumable; a chunk is dense-ready only when every unit of a `planned` dense-unit plan has a
  validated vector; vectors of another model are refused; physical layout has **no default** and is recorded as an
  open owner gate (`multivector_maxsim` or `single_vector`).
- Hybrid retrieval rolls dense-unit hits up to canonical chunks (max-score, pluggable) **before** RRF (k = 60, H §5
  tie-breaks) and `text_sha256` deduplication; re-checks every chunk's text hash; abstains (no evidence) instead of
  inventing; a registry outage is raised, never reported as "no evidence". Relevance τ stays off until calibrated.
- Citation builder/validator implement H §8.1–8.2 (V1–V8); V8 compares with the best-matching chunk sentence.
- **Not done:** canary re-embedding check (procedure unspecified), sizing check (H §4.6), the LangChain retriever
  adapter (F §2.8). Fiscal-year derivation is implemented; the M3 header-semantics tests are still owed.

## BE-D-15 — Catalogue, eligibility, availability and XBRL facts; migration 0017

Verified by the lead: 212 unit/acceptance tests and 18 PostgreSQL tests, ruff and mypy clean.

- CIK is the identity everywhere; tickers are dated aliases. Eligibility applies the SIC 2800–2899 range with the
  2833–2836 exclusion and the hard rules of `eligibility_rules`; a missing `entityType` sends the issuer to
  `review_required` (`ENTITY_TYPE_UNKNOWN`) rather than excluding it. A material change to a sticky manual decision
  returns it to review (`MATERIAL_CHANGE`); hard rules still apply.
- D-04 ordering in `research_ready_scope` uses `latest_tracked_filing_date` (issuers without one last) and the
  12-issuer cap. Company facts are read as exact `Decimal`s; a conflicting fact is stored once and marked
  `conflicted` (the natural key is unique).
- **Migration 0017 (additive).** Migration 0013 granted privileges per table only, so no service role could read the
  read-model views (`cii_app` got SQLSTATE 42501 on `v_catalogue`). 0017 sets `security_invoker` on every `cii` view
  — a view then never widens what a role may see, because each role reads through it exactly the rows its own table
  privileges and 0013 policies allow — and grants SELECT per view: catalogue, availability and lineage to
  app/worker/eval; review queue, model usage and corpus views to worker/eval only. Alternative rejected: granting
  on owner-rights views (would bypass RLS for the caller). Tested: privileges per role, `security_invoker` on every
  view, read model as `cii_app`, downgrade.
- **Not implemented in this phase:** bulk submissions ZIP discovery, Rule 12b-25 (NT) assessment (a notice never
  extends a deadline; `NT_EXTENSION_NOT_APPLIED`), Item 1 keyword excerpts, automatic co-registrant detection.

## BE-D-16 — Ingestion pipeline, chunking and D06 dense units

Verified by the lead: 125 unit tests and 11 PostgreSQL tests, ruff and mypy clean.

- Stage-resumable and idempotent per filing; a retryable failure resets the stage to `pending` and re-raises for the
  job queue; a terminal failure marks the stage `failed`; the same terminal code twice quarantines the filing.
- Chunk `text` is always a verbatim slice of the normalized document (its hash re-verifies); contextual headers and
  repeated table headers live only in `embed_text`. The normalizer refuses input that reaches lxml's depth limit
  instead of silently dropping text.
- `TokenBudgetDenseUnitPlanner` (`dense_serializer_v1`): no budget or no pinned tokenizer ⇒ planning reports the gap;
  a unit that cannot fit is refused, never truncated. The database stores no input text: stored plans are rebuilt
  from the chunk-set artifact and checked against `input_sha256`.
- **Contract candidates** (optional ports, not yet in the registry API): `FilingQuarantine`,
  `StoredArchiveResolutionReader`. The composition root passes neither, so quarantine and stored-probe reuse are
  inactive until the registry exposes them (open issue).
- Synthetic fixtures only; ING-G-02 goldens on recorded real filings are owed.

## BE-D-17 — Guardrails and the bounded LangGraph research agent

Verified by the lead: 329 unit and resilience tests and 9 PostgreSQL tests (writes as `cii_app`; RLS blocks
`cii_app` from writing evaluation-linked runs), ruff and mypy clean.

- Planner → executor → critic graph with a 90 s run deadline, per-call timeouts with a 5 s margin, a total token
  budget of 3 × the measured context window (I §10), one repair at most, and loop detection (an identical repaired
  draft abstains). Tools are typed adapters over catalogue, registry, retrieval and the finance engine.
- Evidence is sanitized (instruction-like spans neutralized) before it reaches a prompt; the model never writes URLs
  (citations come from registry data and are validated, V1–V8); a metric that cannot be computed is stated as
  unavailable with its reasons, never as a value.
- The output guard blocks the canary token and every configured secret value; the composition root passes a
  per-process random canary and the configured API keys, object-store keys and session HMAC key (memory only).
- Stored answers are rebuilt from `query_run` + `answer_evidence`; calculations and freshness of a stored answer
  come back empty (no column holds them) — a known limitation for history views.
- **Not done:** tracer integration (`trace_id` is `None`), the optional semantic LLM critic (off by default in the
  spec), a LangGraph checkpointer.

## BE-D-18 — Composition root, entry points and honest unavailability

- `build_application(settings)` is the only place that turns `Settings` into objects and reads the live-operation
  gates; `cii.api.main` (uvicorn factory) and `cii.cli.worker` never pass test overrides.
- Optional capabilities are built only when complete: retrieval needs the Qdrant store, the embedding service and
  `CII_DENSE_LAYOUT` (no default; open gate B-4); research chat additionally needs the chat service and
  `CII_IIT_CHAT_MAX_CONTEXT_TOKENS` (measured by preflight; no default). Otherwise the reason is recorded, `/status`
  shows it, and `POST /research` answers `503 SERVICE_UNAVAILABLE` before accepting the question. Alternative
  rejected: accepting the question and failing the run in the background (the visitor would wait for nothing).
- An unconfigured object store is replaced by a store that refuses every byte operation; registry metadata stays
  readable.
- The worker registers a handler only for job types whose services exist (index jobs need the indexing service), so
  it never leases a job it cannot run. `availability_refresh` with named issuers refreshes the submissions snapshot
  first, then evaluates (the availability service does not fetch submissions itself).

## BE-D-19 — Defects found by the offline end-to-end test

`tests/e2e_offline/test_offline_pipeline.py` drives one synthetic issuer through the composed application (fake SEC
transport, local object store, fake Qdrant, fake embeddings and chat): discovery → availability → 10-K ingestion →
index build/verify/activate → API research answer with valid citations and deterministic calculations; a PostgreSQL
variant runs the pipeline as `cii_worker` and the API as `cii_app`. It exposed two defects that no module test
could see, both fixed with regression tests:

1. **Company Facts were never projected into `financial_fact`** (no caller of `load_companyfacts`), so every metric
   was `FACTS_MISSING`. `RuleBasedAvailabilityService` now takes an optional `fact_projection` (the composition root
   passes `default_projection`) and loads the registered snapshot during evaluation; a failed load is logged and
   changes neither the result nor the tier. A constructor argument keeps catalogue depending on `cii.xbrl.api`
   only. Placement versus a `companyfacts_refresh` handler: open issue E-15.
2. **Nothing wrote `filing.index_status`**, so no issuer became research-ready and every question was answered with
   a clarification. Builds and activation of the active serving index now set `succeeded` (with
   `processing_versions.serving_index`) when every chunk of the serving chunker is upserted and `failed` when an
   entry failed (D.7.1); builds of other indexes change nothing. Reset on a serving-index switch: open issue E-14.
