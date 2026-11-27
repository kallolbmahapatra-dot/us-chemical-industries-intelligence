# E — Database ERD, DDL Specification and Data Dictionary

**Status:** PROPOSED (requires D-29). **Target:** PostgreSQL ≥ 15 (A-04), schema `cii`.
**Nature:** normative specification for the Alembic migrations — not migration code. Column comments in the DDL are part of the data dictionary.
**Package 0.9.4 changes:** C-14 the role-membership precondition of `0014_evaluation_freeze_enforcement` (§3.14) rejects only a membership whose granted role **and** member role are both CII roles; 0.9.3 rejected every membership in a CII role, including administrative memberships of non-CII roles (on Supabase `postgres` is a member of the four CII roles, granted by `supabase_admin`; PostgreSQL ≥ 16 records such a membership for any non-superuser CREATEROLE role that creates a role), so 0014 aborted on the target platform although no CII role was a member of another. No other DDL changed.
**Package 0.9.3 changes:** C-05/C-06 `late_filing_notice` v3 (`representation_status` values of parser `nt_part2@3.0.0` and reviewer, `part2_layout`, per-statement `representation_detail`); C-07 `filing.archive_candidates` provenance (rule version, ordered candidates, exclusions, selection) and probe outcomes; C-08 evaluation freeze enforced by the database — `evaluation_run.case_ids` / `frozen_fields`, `evaluation_freeze` pinned versions and database-computed digests, `evidence_pack.freeze_id`, executable role model (§3.13), new migration `0014_evaluation_freeze_enforcement` with guard triggers and the append-only `evaluation_audit_log` (§3.14). 43 tables. All DDL of §3 was executed on PostgreSQL 16.15 (`VALIDATION_REPORT_0.9.3.md`); `sql/` holds generated copies (`tools/extract_sql.py`).
**Package 0.9.2 changes:** C-06 representation parser v2 — `late_filing_notice.representation_status` enum expanded (per-representation validation), `representation_detail` JSONB added, `NT_PARTIAL_REPRESENTATION` reason code; C-07 deterministic archive-CIK candidate ordering (`ORDER BY cik ASC`, idempotent re-run comment); C-08 evaluation freeze enforcement boundary clarified.
**Package 0.9.1 changes:** archive-CIK resolution columns on `filing`, `filing_issuer.evidence`, new `filing_header_filer` (R2-02); verified vs retrieval-ready document counts (R2-03); 365-date window constraint (R2-04); new `late_filing_notice` and reason `NT_EXTENSION_NOT_APPLIED` (R2-05); new `evaluation_freeze` and `evaluation_run.freeze_id` lock (R2-01); API-snapshot retention (X-01). 42 tables.

Conventions: identifiers and enums from `00_CONVENTIONS_AND_GLOSSARY.md`; TEXT + CHECK instead of ENUM types; `timestamptz` in UTC; `numeric` for money; JSONB only where justified (§5); arrays of UUIDs only for *scope snapshots* that are never joined on (§5.2).

---

## 1. Entity-relationship diagrams

### 1.1 Catalogue and availability

```mermaid
erDiagram
  DISCOVERY_RUN ||--o{ ISSUER_SIC_OBSERVATION : observes
  DISCOVERY_RUN ||--o{ ISSUER_ELIGIBILITY_DECISION : produces
  ISSUER ||--o{ ISSUER_ALIAS : "has names"
  ISSUER ||--o{ ISSUER_TICKER_OBSERVATION : "observed tickers"
  ISSUER ||--o{ ISSUER_SIC_OBSERVATION : "observed SIC"
  ISSUER ||--o{ ISSUER_ELIGIBILITY_DECISION : "decision history"
  ISSUER |o--o| ISSUER_ELIGIBILITY_DECISION : "current decision"
  ISSUER ||--o{ ISSUER_RELATIONSHIP : subject
  ISSUER ||--o{ ISSUER_RELATIONSHIP : object
  ISSUER ||--o{ AVAILABILITY_RUN : "availability history"
  REF_EDGAR_LOCATION_CODE ||--o{ ISSUER : "incorporation code"

  ISSUER {
    uuid issuer_id PK
    char10 cik UK
    text current_name
    text classification
    text business_category
    text sec_reporting_status
    text exchange_listing_status
    bool us_domiciled
    uuid current_decision_id FK
  }
  ISSUER_ELIGIBILITY_DECISION {
    uuid decision_id PK
    uuid issuer_id FK
    text classification
    text decision_basis
    text rules_version
    text rationale
    uuid supersedes_decision_id FK
  }
  AVAILABILITY_RUN {
    uuid run_id PK
    uuid issuer_id FK
    date window_start_date
    date window_end_date
    char1 data_tier
    text published_tier
    text run_status
  }
  DISCOVERY_RUN {
    uuid run_id PK
    text source_kind
    text rules_version
    text status
  }
  ISSUER_ALIAS {
    uuid alias_id PK
    uuid issuer_id FK
    text alias_type
    text name
  }
  ISSUER_TICKER_OBSERVATION {
    uuid observation_id PK
    uuid issuer_id FK
    text ticker
    text exchange
    bool is_current
  }
  ISSUER_SIC_OBSERVATION {
    uuid observation_id PK
    uuid issuer_id FK
    char4 sic
    bool is_current
  }
  ISSUER_RELATIONSHIP {
    uuid relationship_id PK
    uuid subject_issuer_id FK
    uuid object_issuer_id FK
    text relationship_type
  }
  REF_EDGAR_LOCATION_CODE {
    text code PK
    char2 iso_country
    bool is_us_state_or_dc
  }
```

### 1.2 Registry, documents, facts, indexes and corpus

```mermaid
erDiagram
  FILING ||--|{ FILING_ISSUER : "filed by"
  ISSUER ||--o{ FILING_ISSUER : files
  FILING ||--o{ FILING_HEADER_FILER : "header filers"
  FILING ||--o| LATE_FILING_NOTICE : "NT assessment"
  FILING ||--o{ SOURCE_ARTIFACT : contains
  SOURCE_ARTIFACT ||--o{ SOURCE_ARTIFACT : "derived from"
  SOURCE_ARTIFACT ||--|{ STORAGE_LOCATION : "stored at"
  FILING ||--o{ DOCUMENT_SECTION : sections
  SOURCE_ARTIFACT ||--o{ DOCUMENT_SECTION : "normalized source"
  DOCUMENT_SECTION ||--o{ DOCUMENT_CHUNK : chunks
  CHUNKER_CONFIG ||--o{ DOCUMENT_CHUNK : "produced by"
  DOCUMENT_CHUNK ||--o{ CHUNK_INDEX_ENTRY : "indexed as"
  INDEX_MANIFEST ||--o{ CHUNK_INDEX_ENTRY : contains
  CHUNKER_CONFIG ||--o{ INDEX_MANIFEST : "chunk strategy"
  ISSUER ||--o{ FINANCIAL_FACT : reports
  SOURCE_ARTIFACT ||--o{ FINANCIAL_FACT : "delivered by"
  FILING |o--o{ FINANCIAL_FACT : "reported in"
  CALCULATION_RESULT ||--|{ CALCULATION_INPUT : uses
  FINANCIAL_FACT ||--o{ CALCULATION_INPUT : "input to"
  CORPUS_MANIFEST ||--o{ CORPUS_DOCUMENT : lists
  SOURCE_ARTIFACT ||--o{ CORPUS_DOCUMENT : "counted as"
  CORPUS_MANIFEST |o--o{ INDEX_MANIFEST : "indexed corpus"

  FILING {
    uuid filing_id PK
    char20 accession_number UK
    char10 submitter_cik
    char10 archive_cik
    text archive_cik_status
    text form
    date filing_date
    date report_date
    text fetch_status
    text parse_status
    text validate_status
    text index_status
  }
  FILING_HEADER_FILER {
    uuid filing_id PK
    int ordinal PK
    char10 cik
    text conformed_name
    char4 sic
  }
  LATE_FILING_NOTICE {
    uuid filing_id PK
    text target_form_family
    date period_of_report
    text representation_status
  }
  SOURCE_ARTIFACT {
    uuid artifact_id PK
    text artifact_class
    text artifact_type
    uuid filing_id FK
    text sec_source_url
    char64 sha256
    int revision
  }
  STORAGE_LOCATION {
    uuid location_id PK
    uuid artifact_id FK
    text storage_uri
    bool is_primary
  }
  DOCUMENT_SECTION {
    uuid section_id PK
    uuid filing_id FK
    text section_code
    int char_start
    int char_end
  }
  DOCUMENT_CHUNK {
    uuid chunk_id PK
    uuid section_id FK
    text chunker_id FK
    char64 text_sha256
  }
  INDEX_MANIFEST {
    text index_id PK
    text qdrant_collection UK
    int embedding_dim
    text lexical_mode
    bool is_serving_active
    int corpus_documents_ready
  }
  CHUNK_INDEX_ENTRY {
    text index_id PK
    uuid chunk_id PK
    uuid point_id
    text status
  }
  FINANCIAL_FACT {
    uuid fact_id PK
    uuid issuer_id FK
    text tag
    text unit
    numeric value_numeric
    date period_end
    char20 accession_number
    uuid source_artifact_id FK
  }
  CALCULATION_RESULT {
    uuid calc_id PK
    char64 calc_key UK
    text metric_id
    text status
  }
  CORPUS_MANIFEST {
    uuid corpus_manifest_id PK
    text status
    int verified_document_count
  }
  FILING_ISSUER {
    uuid filing_id PK
    uuid issuer_id PK
    text evidence
  }
  CHUNKER_CONFIG {
    text chunker_id PK
    text strategy
  }
  CALCULATION_INPUT {
    uuid calc_id PK
    text role PK
    uuid fact_id FK
  }
  CORPUS_DOCUMENT {
    uuid corpus_manifest_id PK
    uuid artifact_id PK
    bool counted
  }
```

### 1.3 Sessions, evaluation and platform

```mermaid
erDiagram
  CHAT_SESSION ||--o{ QUERY_RUN : contains
  QUERY_RUN ||--o{ QUERY_STEP : steps
  QUERY_RUN ||--o{ ANSWER_EVIDENCE : evidence
  DOCUMENT_CHUNK |o--o{ ANSWER_EVIDENCE : cited
  FINANCIAL_FACT |o--o{ ANSWER_EVIDENCE : cited
  CALCULATION_RESULT |o--o{ ANSWER_EVIDENCE : cited
  EVALUATION_CASE ||--o{ EVALUATION_BINDING : "bound to"
  EVALUATION_CASE ||--o{ GOLD_ANNOTATION : golds
  EVALUATION_BINDING ||--o{ EVIDENCE_PACK : "frozen evidence"
  EVALUATION_RUN ||--o{ EVALUATION_RESULT : results
  EVALUATION_FREEZE |o--o{ EVALUATION_RUN : "locks held-out runs"
  EVALUATION_FREEZE |o--o{ EVIDENCE_PACK : "held-out packs"
  EVALUATION_CASE ||--o{ EVALUATION_RESULT : scored
  QUERY_RUN |o--o| EVALUATION_RESULT : produced
  INGESTION_JOB ||--o{ INGESTION_EVENT : events
  INGESTION_JOB |o--o{ SEC_REQUEST_LOG : requests
  QUERY_RUN |o--o{ MODEL_USAGE_LEDGER : usage

  QUERY_RUN {
    uuid query_run_id PK
    uuid session_id FK
    text status
    int step_count
    jsonb plan
  }
  ANSWER_EVIDENCE {
    uuid query_run_id PK
    text evidence_label PK
    text evidence_kind
    text validation_status
  }
  EVALUATION_RUN {
    uuid eval_run_id PK
    text protocol
    text prompt_strategy
    text case_selection
    text_array case_ids
    jsonb frozen_fields
    uuid freeze_id FK
    uuid corpus_manifest_id FK
  }
  EVALUATION_FREEZE {
    uuid freeze_id PK
    text freeze_kind
    char64 config_hash
    text binding_version
    text gold_version
    char64 case_set_digest
    timestamptz frozen_at
  }
  EVALUATION_AUDIT_LOG {
    bigint audit_id PK
    text table_name
    text operation
    text session_role
    char64 row_digest
  }
  INGESTION_JOB {
    uuid job_id PK
    text job_type
    text status
    text idempotency_key UK
  }
  CHAT_SESSION {
    uuid session_id PK
    text user_ref
  }
  QUERY_STEP {
    uuid query_run_id PK
    int step_no PK
    text node
  }
  EVALUATION_CASE {
    text case_id PK
    text category
  }
  EVALUATION_BINDING {
    uuid binding_id PK
    text case_id FK
  }
  GOLD_ANNOTATION {
    uuid gold_id PK
    text case_id FK
  }
  EVIDENCE_PACK {
    uuid pack_id PK
    text case_id FK
  }
  EVALUATION_RESULT {
    uuid eval_run_id PK
    text case_id PK
  }
  INGESTION_EVENT {
    bigint event_id PK
    uuid job_id FK
  }
  SEC_REQUEST_LOG {
    bigint request_id PK
    uuid job_id FK
  }
  MODEL_USAGE_LEDGER {
    bigint usage_id PK
    uuid query_run_id FK
  }
```

---

## 2. Table inventory and ownership

Each table has exactly one owning module (the only module allowed to write it; others read through that module's interface or read-only views).

| # | Table | Owner module | Purpose | Lifecycle | Retention class |
|---|---|---|---|---|---|
| 1 | `ingestion_job` | platform.jobs | Background job queue (all job types) | insert → leased → terminal | operational_log (90 d after terminal) |
| 2 | `ingestion_event` | platform.jobs | Append-only stage events and error history | append-only | operational_log (90 d; summaries kept for corpus filings) |
| 3 | `sec_request_log` | sec | Every SEC HTTP request | append-only | operational_log (30 d) |
| 4 | `integration_preflight_run` | app_services.preflight | M1 preflight results and capability flags | append-only | evaluation_frozen |
| 5 | `model_usage_ledger` | platform.models | Chat/embedding usage for quota and cost | append-only | operational_log (180 d) |
| 6 | `worker_heartbeat` | platform.jobs | Worker liveness and SEC lock holder | upsert | operational_log |
| 7 | `ref_edgar_location_code` | catalogue | Snapshot of SEC EDGAR state/country codes with ISO mapping | reloaded by migration | permanent |
| 8 | `discovery_run` | catalogue | Versioned discovery runs | insert, finish | permanent |
| 9 | `issuer` | catalogue | Canonical issuer (CIK) with current denormalized attributes | upsert, never deleted | permanent |
| 10 | `issuer_alias` | catalogue | Current and former names | append/extend intervals | permanent |
| 11 | `issuer_ticker_observation` | catalogue | Observed ticker/exchange intervals | append/extend intervals | permanent |
| 12 | `issuer_sic_observation` | catalogue | Observed SIC intervals | append/extend intervals | permanent |
| 13 | `issuer_eligibility_decision` | catalogue | Append-only classification decisions | append-only | permanent |
| 14 | `issuer_relationship` | catalogue | Co-registrant, successor, spin-off, merger, duplicate links | insert, status update | permanent |
| 15 | `availability_run` | catalogue.availability | One row per availability evaluation | append-only | permanent (operationally prunable after 180 d except latest per issuer) |
| 16 | `filing` | registry | Filing registry (metadata for all tracked-form filings) | upsert, stage-status updates | permanent |
| 17 | `filing_issuer` | registry | Filing ↔ issuer (co-registrants) | insert | permanent |
| 18 | `source_artifact` | registry | Original and derived artifacts with provenance | insert, status updates | per artifact class (§7) |
| 19 | `storage_location` | registry | Physical locations of artifact bytes | insert, status updates | per artifact |
| 20 | `chunker_config` | ingestion | Chunking strategies and parameters | insert, status update | permanent |
| 21 | `document_section` | ingestion | Sections of normalized documents | insert, superseded | rebuildable_derived |
| 22 | `document_chunk` | ingestion | Chunk metadata (no text) | insert, superseded | rebuildable_derived |
| 23 | `financial_fact` | xbrl | Normalized XBRL facts with provenance | upsert by natural key, status updates | permanent |
| 24 | `calculation_result` | finance | Deterministic calculation results with trace | insert-once by `calc_key` | permanent |
| 25 | `calculation_input` | finance | Fact inputs of a calculation (FK integrity) | insert | permanent |
| 26 | `corpus_manifest` | registry.corpus | Corpus definitions, frozen manifests, counts | draft → frozen | evaluation_frozen |
| 27 | `corpus_document` | registry.corpus | Documents in a corpus with counting decision | insert | evaluation_frozen |
| 28 | `index_manifest` | indexing | Qdrant index versions | building → ready → retired | permanent metadata |
| 29 | `chunk_index_entry` | indexing | Chunk → point per index | insert, status updates | deleted with retired index |
| 30 | `chat_session` | app_services | Research session context | upsert | 30 d after last activity (D-24) |
| 31 | `query_run` | agents | One row per question (UI, eval, CLI) | insert, update to terminal | UI: 30 d; eval: until project close |
| 32 | `query_step` | agents | One row per graph node execution | insert | as `query_run` |
| 33 | `answer_evidence` | agents | Evidence and validated citations per answer | insert | as `query_run` |
| 34 | `evaluation_case` | evaluation | Loaded frozen cases + errata overlay | reload by version | evaluation_frozen |
| 35 | `evaluation_binding` | evaluation | Case → issuers/filings/periods | draft → frozen | evaluation_frozen |
| 36 | `gold_annotation` | evaluation | Gold claims, spans, calculations, policies | draft → reviewed → frozen | evaluation_frozen |
| 37 | `evidence_pack` | evaluation | Frozen retrieval results per case | insert | evaluation_frozen |
| 38 | `evaluation_run` | evaluation | Evaluation run configuration and summary | insert, finish | evaluation_frozen |
| 39 | `evaluation_result` | evaluation | Per-case metrics and grades | insert, grade updates | evaluation_frozen |
| 40 | `filing_header_filer` | registry | Every FILER section of a filing's SGML header (co-registrant evidence, SIC at filing) | insert once per header revision | permanent |
| 41 | `late_filing_notice` | catalogue.availability | NT 10-K / NT 10-Q assessment: target form, period, Part II representation | upsert, manual review | permanent |
| 42 | `evaluation_freeze` | evaluation | Frozen configuration that must exist before any held-out or all-case run (R2-01); pinned versions and digests (C-08) | insert-only (trigger) | evaluation_frozen |
| 43 | `evaluation_audit_log` | evaluation (written by triggers only) | Append-only record of every successful write to an evaluation table (C-08, §3.14) | append-only (trigger) | evaluation_frozen |

---

## 3. DDL specification

### 3.1 Migration `0001_schema_and_roles`

```sql
CREATE SCHEMA IF NOT EXISTS cii;
COMMENT ON SCHEMA cii IS 'CII application schema. Not exposed through the Supabase Data API.';
-- Roles are created by the platform owner once per environment (passwords outside git):
--   cii_migrator (owns schema objects), cii_worker (pipeline read/write), cii_app (UI read + session/query writes).
-- gen_random_uuid() is built into PostgreSQL >= 13; deterministic UUIDv5 values are computed in Python.
```

### 3.2 Migration `0002_platform`

```sql
CREATE TABLE cii.ingestion_job (
  job_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_type          text NOT NULL CHECK (job_type IN ('discovery_run','availability_refresh','submissions_refresh',
                        'companyfacts_refresh','filing_ingest','filing_reparse','index_build','index_activate',
                        'integrity_check','retention_gc','eval_run','preflight')),
  subject_type      text NOT NULL CHECK (subject_type IN ('global','issuer','filing','index','corpus','eval')),
  subject_key       text,                -- cik10 | accession | index_id | corpus_manifest_id | eval_run_id
  payload           jsonb NOT NULL DEFAULT '{}'::jsonb,   -- job-type-specific parameters (validated by Pydantic JobPayload models)
  priority          smallint NOT NULL DEFAULT 100,         -- lower runs first
  status            text NOT NULL DEFAULT 'queued'
                      CHECK (status IN ('queued','running','succeeded','failed','dead_letter','cancelled')),
  attempts          smallint NOT NULL DEFAULT 0,
  max_attempts      smallint NOT NULL DEFAULT 3 CHECK (max_attempts BETWEEN 1 AND 10),
  idempotency_key   text UNIQUE,         -- e.g. 'filing_ingest:0001193125-15-118890:parser@1.0.0'
  requested_by      text NOT NULL,       -- 'scheduler' | 'cli:<operator>' | 'ui:<session hmac>'
  scheduled_at      timestamptz NOT NULL DEFAULT now(),
  started_at        timestamptz,
  finished_at       timestamptz,
  lease_owner       text,                -- worker_id
  lease_expires_at  timestamptz,
  last_error        jsonb,               -- CIIError (code, retryable, user_message, details) — redacted
  created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_job_dequeue ON cii.ingestion_job (priority, scheduled_at) WHERE status = 'queued';
CREATE INDEX ix_job_subject ON cii.ingestion_job (subject_type, subject_key, created_at DESC);
CREATE INDEX ix_job_lease   ON cii.ingestion_job (lease_expires_at) WHERE status = 'running';

CREATE TABLE cii.ingestion_event (
  event_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at  timestamptz NOT NULL DEFAULT now(),
  job_id       uuid REFERENCES cii.ingestion_job(job_id) ON DELETE SET NULL,
  issuer_id    uuid,                     -- FK added in 0004
  filing_id    uuid,                     -- FK added in 0004
  artifact_id  uuid,                     -- FK added in 0004
  stage        text NOT NULL CHECK (stage IN ('discover','classify','availability','fetch','store','parse','section',
                  'chunk','extract_facts','validate','embed','index','gc','integrity')),
  event_type   text NOT NULL CHECK (event_type IN ('started','succeeded','failed','retried','skipped','warning')),
  error_code   text,                     -- ErrorCode value when event_type in ('failed','retried','warning')
  retryable    boolean,
  message      text CHECK (message IS NULL OR length(message) <= 2000),  -- redacted, human-readable
  details      jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX ix_event_filing ON cii.ingestion_event (filing_id, occurred_at DESC);
CREATE INDEX ix_event_time   ON cii.ingestion_event (occurred_at);

CREATE TABLE cii.sec_request_log (
  request_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  requested_at  timestamptz NOT NULL DEFAULT now(),
  job_id        uuid REFERENCES cii.ingestion_job(job_id) ON DELETE SET NULL,
  method        text NOT NULL CHECK (method IN ('GET','HEAD')),
  host          text NOT NULL CHECK (host IN ('www.sec.gov','data.sec.gov')),
  path          text NOT NULL,           -- URL path + query; never contains credentials
  purpose       text NOT NULL CHECK (purpose IN ('bulk_submissions','submissions','submissions_page','companyfacts',
                   'companyconcept','filing_index','document','filing_header','tickers_exchange','preflight')),
  attempt       smallint NOT NULL CHECK (attempt >= 1),
  http_status   smallint,
  outcome       text NOT NULL CHECK (outcome IN ('ok','not_modified','http_error','timeout','connection_error',
                   'too_large','circuit_open')),
  conditional   boolean NOT NULL DEFAULT false,  -- If-None-Match / If-Modified-Since sent
  bytes         bigint,
  duration_ms   integer
);
CREATE INDEX ix_secreq_time ON cii.sec_request_log (requested_at);

CREATE TABLE cii.integration_preflight_run (
  preflight_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  spec_version       text NOT NULL,       -- 'integration_preflight.v1.1'
  environment        text NOT NULL CHECK (environment IN ('dev','ci','prod')),
  started_at         timestamptz NOT NULL DEFAULT now(),
  finished_at        timestamptz,
  status             text NOT NULL CHECK (status IN ('running','passed','failed','partial')),
  results            jsonb NOT NULL DEFAULT '{}'::jsonb,  -- check_id -> {outcome, measurements, evidence}
  capabilities       jsonb NOT NULL DEFAULT '{}'::jsonb,  -- derived capability flags
  config_hash        char(64) NOT NULL,
  report_artifact_id uuid                                  -- FK added in 0004
);

CREATE TABLE cii.model_usage_ledger (
  usage_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  occurred_at       timestamptz NOT NULL DEFAULT now(),
  endpoint          text NOT NULL CHECK (endpoint IN ('chat','embeddings')),
  model_id          text NOT NULL,
  purpose           text NOT NULL CHECK (purpose IN ('policy_classifier','planner','planner_repair','synthesis',
                       'synthesis_repair','critic_semantic','embedding_index','embedding_query','eval_judge','preflight')),
  status            text NOT NULL CHECK (status IN ('ok','error','timeout','rate_limited','quota_exceeded')),
  request_count     smallint NOT NULL DEFAULT 1,
  input_items       integer,              -- embeddings: number of inputs in the request
  prompt_tokens     integer,
  completion_tokens integer,
  tokens_estimated  boolean NOT NULL DEFAULT false,
  latency_ms        integer,
  query_run_id      uuid,                 -- FK added in 0010
  job_id            uuid REFERENCES cii.ingestion_job(job_id) ON DELETE SET NULL,
  eval_run_id       uuid                  -- FK added in 0011
);
CREATE INDEX ix_usage_day ON cii.model_usage_ledger (occurred_at, endpoint, purpose);

CREATE TABLE cii.worker_heartbeat (
  worker_id               text PRIMARY KEY,   -- '<hostname>:<pid>'
  started_at              timestamptz NOT NULL,
  last_beat_at            timestamptz NOT NULL,
  app_version             text NOT NULL,
  holds_sec_egress_lock   boolean NOT NULL,
  sec_breaker_open_until  timestamptz
);
```

### 3.3 Migration `0003_catalogue`

```sql
CREATE TABLE cii.ref_edgar_location_code (
  code               text PRIMARY KEY,      -- EDGAR state/country code as used in stateOfIncorporation
  name               text NOT NULL,
  iso_country        char(2),               -- ISO 3166-1 alpha-2, manually mapped; NULL if not a country
  is_us_state_or_dc  boolean NOT NULL,
  is_us_territory    boolean NOT NULL,
  is_obsolete        boolean NOT NULL DEFAULT false,
  source_url         text NOT NULL,         -- SEC EDGAR state and country codes page
  snapshot_date      date NOT NULL
);

CREATE TABLE cii.discovery_run (
  run_id                         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_kind                    text NOT NULL CHECK (source_kind IN ('bulk_submissions_zip','submissions_api')),
  started_at                     timestamptz NOT NULL DEFAULT now(),
  finished_at                    timestamptz,
  status                         text NOT NULL CHECK (status IN ('running','succeeded','failed','partial')),
  rules_version                  text NOT NULL,   -- eligibility rules version applied
  discovery_config               jsonb NOT NULL,  -- SIC range, exclusions, supplemental SICs, nominations file sha256
  source_metadata                jsonb NOT NULL DEFAULT '{}'::jsonb,  -- URL, HTTP Last-Modified, Content-Length, sha256 of ZIP
  counts                         jsonb NOT NULL DEFAULT '{}'::jsonb,  -- scanned, candidates, new, changed, missing, by_sic ...
  candidate_manifest_artifact_id uuid,            -- FK added in 0004
  job_id                         uuid REFERENCES cii.ingestion_job(job_id),
  error                          jsonb
);

CREATE TABLE cii.issuer (
  issuer_id                      uuid PRIMARY KEY,          -- uuid5(NS_CII,'issuer:'||cik)
  cik                            char(10) NOT NULL UNIQUE CHECK (cik ~ '^[0-9]{10}$'),
  current_name                   text NOT NULL,
  entity_type                    text,                      -- SEC entityType as reported
  current_sic                    char(4) CHECK (current_sic IS NULL OR current_sic ~ '^[0-9]{4}$'),
  current_sic_description        text,
  filer_category                 text,                      -- SEC 'category' string as reported
  fiscal_year_end_mmdd           char(4) CHECK (fiscal_year_end_mmdd IS NULL OR fiscal_year_end_mmdd ~ '^[0-9]{4}$'),
  incorporation_code             text REFERENCES cii.ref_edgar_location_code(code),
  incorporation_jurisdiction     text,                      -- resolved name
  incorporation_country          char(2),                   -- ISO alpha-2 derived via reference table
  business_address_country       char(2),                   -- derived from addresses.business
  us_domiciled                   boolean,                   -- per domicile rule (D-08); NULL if undeterminable
  domicile_rule_version          text,
  sec_reporting_status           text NOT NULL DEFAULT 'unknown'
                                   CHECK (sec_reporting_status IN ('active','inactive','deregistered','never_periodic','unknown')),
  last_periodic_filing_date      date,
  exchange_listing_status        text NOT NULL DEFAULT 'unknown' CHECK (exchange_listing_status IN ('listed','not_listed','unknown')),
  classification                 text NOT NULL DEFAULT 'review_required'
                                   CHECK (classification IN ('core','adjacent','excluded','review_required')),  -- denormalized from current decision
  business_category              text NOT NULL DEFAULT 'unknown'
                                   CHECK (business_category IN ('industrial_inorganic','plastics_resins_elastomers','industrial_organic',
                                     'agricultural_chemicals','specialty_chemicals','adhesives_sealants','paints_coatings',
                                     'soaps_detergents_cleaning','surface_active_agents','industrial_gases','specialty_ingredients',
                                     'personal_care_consumer','diversified_limited_chemical','chemical_distribution','pure_distribution',
                                     'plastics_conversion','pharma_biotech_diagnostics','retail','services','non_operating_entity','unknown')),
                                                                                                              -- denormalized from current decision
  current_decision_id            uuid,                      -- FK added below
  discovery_presence             text NOT NULL DEFAULT 'present'
                                   CHECK (discovery_presence IN ('present','missing_from_latest_run','nominated')),
  first_discovery_run_id         uuid REFERENCES cii.discovery_run(run_id),
  last_seen_run_id               uuid REFERENCES cii.discovery_run(run_id),
  first_seen_at                  timestamptz NOT NULL,
  last_seen_at                   timestamptz NOT NULL,
  latest_submissions_artifact_id uuid,                      -- FK added in 0004
  row_version                    integer NOT NULL DEFAULT 1, -- optimistic concurrency
  created_at                     timestamptz NOT NULL DEFAULT now(),
  updated_at                     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_issuer_class ON cii.issuer (classification, sec_reporting_status);

CREATE TABLE cii.issuer_alias (
  alias_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  alias_type         text NOT NULL CHECK (alias_type IN ('current_name','former_name')),
  name               text NOT NULL,
  normalized_name    text NOT NULL,        -- upper case, punctuation stripped, suffixes normalized (search key)
  sec_valid_from     date,                 -- formerNames[].from as reported by SEC
  sec_valid_to       date,                 -- formerNames[].to as reported by SEC
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip')),
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  CONSTRAINT ux_alias UNIQUE NULLS NOT DISTINCT (issuer_id, alias_type, normalized_name, sec_valid_from)
);
CREATE INDEX ix_alias_name ON cii.issuer_alias (normalized_name);

CREATE TABLE cii.issuer_ticker_observation (
  observation_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  ticker             text NOT NULL CHECK (ticker ~ '^[A-Z0-9.\-]{1,12}$'),
  exchange           text,                 -- as reported (e.g. 'NYSE'); NULL when not reported
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip','company_tickers_exchange','cover_page_xbrl')),
  source_accession   char(20),             -- only for cover_page_xbrl
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  is_current         boolean NOT NULL      -- present in the latest observation of this source
);
CREATE UNIQUE INDEX ux_ticker_open ON cii.issuer_ticker_observation (issuer_id, ticker, coalesce(exchange,''), source) WHERE is_current;
CREATE INDEX ix_ticker ON cii.issuer_ticker_observation (ticker) WHERE is_current;   -- tickers can be reused: not unique

CREATE TABLE cii.issuer_sic_observation (
  observation_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  sic                char(4) NOT NULL CHECK (sic ~ '^[0-9]{4}$'),
  sic_description    text,
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip','filing_header')),
  source_accession   char(20),             -- only for filing_header
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  first_run_id       uuid REFERENCES cii.discovery_run(run_id),
  last_run_id        uuid REFERENCES cii.discovery_run(run_id),
  is_current         boolean NOT NULL
);
CREATE UNIQUE INDEX ux_sic_open ON cii.issuer_sic_observation (issuer_id, source) WHERE is_current AND source <> 'filing_header';
CREATE UNIQUE INDEX ux_sic_header ON cii.issuer_sic_observation (issuer_id, source_accession) WHERE source = 'filing_header';

CREATE TABLE cii.issuer_eligibility_decision (
  decision_id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id               uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  classification          text NOT NULL CHECK (classification IN ('core','adjacent','excluded','review_required')),
  business_category       text NOT NULL
                            CHECK (business_category IN ('industrial_inorganic','plastics_resins_elastomers','industrial_organic',
                              'agricultural_chemicals','specialty_chemicals','adhesives_sealants','paints_coatings',
                              'soaps_detergents_cleaning','surface_active_agents','industrial_gases','specialty_ingredients',
                              'personal_care_consumer','diversified_limited_chemical','chemical_distribution','pure_distribution',
                              'plastics_conversion','pharma_biotech_diagnostics','retail','services','non_operating_entity','unknown')),
  decision_basis          text NOT NULL CHECK (decision_basis IN ('rule','manual')),
  rules_version           text NOT NULL,
  rule_trace              jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{rule_id, inputs, outcome}]
  reason_codes            text[] NOT NULL DEFAULT '{}',         -- e.g. {'SIC_DEFAULT_CORE'} or {'KW_DISTRIBUTOR'}
  evidence                jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{kind, artifact_id, accession, section_code, note}]
  rationale               text,
  decided_by              text NOT NULL,                        -- 'system:rules@1.1.0' | 'reviewer:<id>'
  decided_at              timestamptz NOT NULL DEFAULT now(),
  supersedes_decision_id  uuid REFERENCES cii.issuer_eligibility_decision(decision_id),
  discovery_run_id        uuid REFERENCES cii.discovery_run(run_id),
  CONSTRAINT ck_manual_rationale CHECK (decision_basis <> 'manual'
      OR (rationale IS NOT NULL AND length(rationale) >= 20 AND jsonb_array_length(evidence) >= 1))
);
CREATE INDEX ix_decision_issuer ON cii.issuer_eligibility_decision (issuer_id, decided_at DESC);
ALTER TABLE cii.issuer ADD CONSTRAINT fk_issuer_current_decision
  FOREIGN KEY (current_decision_id) REFERENCES cii.issuer_eligibility_decision(decision_id);

CREATE TABLE cii.issuer_relationship (
  relationship_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_issuer_id  uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  object_issuer_id   uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  relationship_type  text NOT NULL CHECK (relationship_type IN ('co_registrant_with','subsidiary_of','successor_of',
                        'spun_off_from','merged_into','duplicate_of')),
  effective_date     date,
  basis              text NOT NULL CHECK (basis IN ('detected','manual')),
  evidence           jsonb NOT NULL DEFAULT '[]'::jsonb,   -- shared accessions, 8-K item 2.01 filings, notes
  status             text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','confirmed','rejected')),
  recorded_by        text NOT NULL,
  recorded_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (subject_issuer_id <> object_issuer_id),
  UNIQUE (subject_issuer_id, object_issuer_id, relationship_type)
);
```

### 3.4 Migration `0004_registry`

```sql
CREATE TABLE cii.filing (
  filing_id                uuid PRIMARY KEY,            -- uuid5(NS_CII,'filing:'||accession_number)
  accession_number         char(20) NOT NULL UNIQUE CHECK (accession_number ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'),
  form                     text NOT NULL,               -- as reported, e.g. '10-K/A'
  form_family              text NOT NULL CHECK (form_family IN ('10-K','10-Q','8-K','NT','20-F','40-F','6-K','DEF14A','DEREG','DELIST','OTHER')),
  is_amendment             boolean NOT NULL,
  filing_date              date NOT NULL,               -- SEC filingDate
  report_date              date,                        -- SEC reportDate (period of report); NULL when empty
  acceptance_datetime_raw  text,                        -- as reported; time-zone semantics unverified (A-10)
  act                      text,
  file_number              text,
  film_number              text,
  items                    text[] NOT NULL DEFAULT '{}', -- 8-K items as reported, e.g. {'2.02','9.01'}
  sec_reported_size        bigint,
  is_xbrl                  boolean,
  is_inline_xbrl           boolean,
  primary_document         text CHECK (primary_document IS NULL OR primary_document ~ '^(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._-]{0,199}$'),
  primary_doc_description  text,
  submitter_cik            char(10) GENERATED ALWAYS AS (left(accession_number, 10)) STORED,
                                                        -- accession prefix = submitting entity, possibly a filing agent [C] (E-09);
                                                        -- informational; never used to build a URL unless it is the verified archive_cik
  submitter_is_filer       boolean,                     -- NULL until the header is parsed; false => third-party filing agent
  archive_cik              char(10) CHECK (archive_cik IS NULL OR archive_cik ~ '^[0-9]{10}$'),
                                                        -- CIK whose /Archives/edgar/data/{cik_int}/ directory was verified to serve
                                                        -- this accession (G §2.1); the only CIK used in CII-built Archive URLs
  archive_cik_status       text NOT NULL DEFAULT 'unresolved' CHECK (archive_cik_status IN ('unresolved','verified','failed')),
  archive_cik_verified_at  timestamptz,
  archive_header_artifact_id uuid,                      -- FK below: the filing_header artifact fetched under archive_cik
  archive_resolution_attempts jsonb NOT NULL DEFAULT '[]'::jsonb,  -- [{ordinal, cik, http_status, outcome, at}] (audit; G §2.1);
                                                                    -- outcome = ArchiveProbeOutcome; a 'transient' outcome ends the attempt
  archive_candidates       jsonb NOT NULL DEFAULT '{}'::jsonb,  -- C-07 (0.9.3) provenance: {rule_version, candidates [{ordinal, cik,
                                                                -- source}], excluded [{value, reason, role}], selected {cik, ordinal,
                                                                -- source, basis}}; order computed in the application by integer CIK,
                                                                -- never by database row order (G §2.1)
  sec_filing_index_url     text CHECK (sec_filing_index_url IS NULL OR sec_filing_index_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_primary_document_url text CHECK (sec_primary_document_url IS NULL OR sec_primary_document_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_filing_directory_url text CHECK (sec_filing_directory_url IS NULL OR sec_filing_directory_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_presence             text NOT NULL DEFAULT 'listed'
                             CHECK (sec_presence IN ('listed','not_listed_in_latest_submissions','removed_confirmed')),
  amends_filing_id         uuid REFERENCES cii.filing(filing_id),
  amends_link_basis        text CHECK (amends_link_basis IN ('heuristic_same_period','manual')),
  fetch_status             text NOT NULL DEFAULT 'not_requested' CHECK (fetch_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  parse_status             text NOT NULL DEFAULT 'not_requested' CHECK (parse_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  validate_status          text NOT NULL DEFAULT 'not_requested' CHECK (validate_status IN ('not_requested','pending','running','succeeded','failed','skipped')),
  index_status             text NOT NULL DEFAULT 'not_requested' CHECK (index_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  last_successful_stage    text NOT NULL DEFAULT 'none' CHECK (last_successful_stage IN ('none','fetch','parse','validate','index')),
  processing_versions      jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {parser, sectioner, chunkers[], serving_index}
  quarantined_at           timestamptz,                 -- set after the same stage failed twice with the same code (G §7.4)
  quarantine_reason        text,                        -- ErrorCode of the repeated failure
  retry_count              smallint NOT NULL DEFAULT 0,
  last_error_code          text,
  last_error_at            timestamptz,
  first_seen_at            timestamptz NOT NULL,
  last_seen_at             timestamptz NOT NULL,
  created_at               timestamptz NOT NULL DEFAULT now(),
  updated_at               timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_archive_verified CHECK ((archive_cik IS NOT NULL) = (archive_cik_status = 'verified')
      AND (archive_cik_status <> 'verified' OR (archive_cik_verified_at IS NOT NULL AND archive_header_artifact_id IS NOT NULL
           AND sec_filing_index_url IS NOT NULL AND sec_filing_directory_url IS NOT NULL))),
  CONSTRAINT ck_archive_url_cik CHECK (archive_cik IS NULL OR (
           sec_filing_directory_url = 'https://www.sec.gov/Archives/edgar/data/' || ltrim(archive_cik, '0') || '/'
                                      || replace(accession_number, '-', '') || '/'
       AND starts_with(sec_filing_index_url, sec_filing_directory_url)
       AND (sec_primary_document_url IS NULL OR starts_with(sec_primary_document_url, sec_filing_directory_url)))),
  CONSTRAINT ck_urls_need_archive CHECK (archive_cik IS NOT NULL
      OR (sec_filing_index_url IS NULL AND sec_primary_document_url IS NULL AND sec_filing_directory_url IS NULL))
);
CREATE INDEX ix_filing_form_date ON cii.filing (form_family, filing_date DESC);
CREATE INDEX ix_filing_report    ON cii.filing (report_date);
CREATE INDEX ix_filing_archive   ON cii.filing (archive_cik_status) WHERE archive_cik_status <> 'verified';

CREATE TABLE cii.filing_issuer (
  filing_id      uuid NOT NULL REFERENCES cii.filing(filing_id),
  issuer_id      uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  cik            char(10) NOT NULL,
  evidence       text NOT NULL DEFAULT 'submissions'
                   CHECK (evidence IN ('submissions','header','submissions_and_header')),
                   -- submissions: the issuer's submissions JSON lists the accession; header: the issuer's CIK is a FILER
                   -- in the verified header; both after the header is parsed (normal case)
  header_filer_ordinal smallint,                 -- position of the issuer's FILER section in the header; NULL until parsed
  first_seen_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (filing_id, issuer_id)
);
CREATE INDEX ix_filing_issuer_issuer ON cii.filing_issuer (issuer_id, filing_id);

CREATE TABLE cii.source_artifact (
  artifact_id               uuid PRIMARY KEY,           -- deterministic, conventions §2.2
  artifact_class            text NOT NULL CHECK (artifact_class IN ('original','derived')),
  artifact_type             text NOT NULL CHECK (artifact_type IN ('primary_document','exhibit','filing_index_json',
                               'filing_header','xbrl_instance','submissions_json','submissions_page_json','companyfacts_json',
                               'bulk_candidate_extract','normalized_document','section_manifest','chunk_set',
                               'xbrl_fact_extract','candidate_manifest','corpus_manifest','evidence_pack','eval_results',
                               'preflight_report')),
  filing_id                 uuid REFERENCES cii.filing(filing_id),
  issuer_id                 uuid REFERENCES cii.issuer(issuer_id),
  document_name             text,        -- file name inside the accession directory or ZIP entry name (originals)
  sec_document_type         text,        -- e.g. '10-K', 'EX-99.1' when known from the index
  sec_source_url            text CHECK (sec_source_url IS NULL OR sec_source_url ~ '^https://(www|data)\.sec\.gov/'),
  retrieved_at              timestamptz,
  http_status               smallint,
  http_etag                 text,
  http_last_modified        text,
  http_content_type         text,
  mime_type                 text NOT NULL,              -- normalized/sniffed, e.g. 'text/html', 'application/json'
  byte_size                 bigint NOT NULL CHECK (byte_size >= 0),             -- of the original (uncompressed) bytes
  sha256                    char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'), -- of the original (uncompressed) bytes
  revision                  integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
  supersedes_artifact_id    uuid REFERENCES cii.source_artifact(artifact_id),
  derived_from_artifact_id  uuid REFERENCES cii.source_artifact(artifact_id),
  producer_name             text,        -- derived: e.g. 'cii.ingestion.html_normalizer'
  producer_version          text,        -- derived: semantic version of the producer
  producer_config_hash      char(64),    -- derived: sha256 of canonical producer config
  status                    text NOT NULL CHECK (status IN ('registered','stored','verified','failed','quarantined','superseded','deleted')),
  created_at                timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_original_provenance CHECK (artifact_class <> 'original'
      OR (sec_source_url IS NOT NULL AND retrieved_at IS NOT NULL AND http_status IS NOT NULL)),
  CONSTRAINT ck_derived_provenance CHECK (artifact_class <> 'derived'
      OR (producer_name IS NOT NULL AND producer_version IS NOT NULL AND producer_config_hash IS NOT NULL)),
  CONSTRAINT ck_derived_parent CHECK (artifact_type NOT IN ('normalized_document','section_manifest','chunk_set','xbrl_fact_extract')
      OR derived_from_artifact_id IS NOT NULL)
);
CREATE UNIQUE INDEX ux_artifact_original ON cii.source_artifact (sec_source_url, sha256) WHERE artifact_class = 'original';
CREATE UNIQUE INDEX ux_artifact_derived  ON cii.source_artifact (derived_from_artifact_id, artifact_type, producer_name, producer_version, producer_config_hash)
  WHERE artifact_class = 'derived' AND derived_from_artifact_id IS NOT NULL;
CREATE INDEX ix_artifact_filing ON cii.source_artifact (filing_id, artifact_type);
CREATE INDEX ix_artifact_sha    ON cii.source_artifact (sha256);

CREATE TABLE cii.storage_location (
  location_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  artifact_id           uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  provider              text NOT NULL CHECK (provider IN ('local','s3')),
  bucket                text NOT NULL,     -- S3 bucket or local volume name
  object_key            text NOT NULL CHECK (object_key ~ '^blobs/sha256/[0-9a-f]{2}/[0-9a-f]{64}(\.gz)?$'),
  storage_uri           text GENERATED ALWAYS AS (provider || '://' || bucket || '/' || object_key) STORED,
  codec                 text NOT NULL CHECK (codec IN ('identity','gzip')),
  stored_byte_size      bigint,
  is_primary            boolean NOT NULL DEFAULT true,
  retention_class       text NOT NULL CHECK (retention_class IN ('permanent_source','rebuildable_derived','ephemeral_cache',
                           'evaluation_frozen','operational_log')),
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active','missing','deleted')),
  checksum_verified_at  timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_storage_primary ON cii.storage_location (artifact_id) WHERE is_primary AND status = 'active';
CREATE INDEX ix_storage_key ON cii.storage_location (provider, bucket, object_key);   -- not unique: identical bytes are shared

CREATE TABLE cii.filing_header_filer (                         -- one row per FILER section of the verified header (G §2.1)
  filing_id              uuid NOT NULL REFERENCES cii.filing(filing_id),
  ordinal                smallint NOT NULL CHECK (ordinal >= 1),          -- order of FILER sections in the header
  cik                    char(10) NOT NULL CHECK (cik ~ '^[0-9]{10}$'),   -- CENTRAL INDEX KEY
  conformed_name         text NOT NULL,                                   -- COMPANY CONFORMED NAME
  sic                    char(4) CHECK (sic IS NULL OR sic ~ '^[0-9]{4}$'),   -- STANDARD INDUSTRIAL CLASSIFICATION code
  state_of_incorporation text,
  fiscal_year_end_mmdd   char(4) CHECK (fiscal_year_end_mmdd IS NULL OR fiscal_year_end_mmdd ~ '^[0-9]{4}$'),
  form_type              text,                                            -- FILING VALUES: FORM TYPE
  file_number            text,                                            -- FILING VALUES: SEC FILE NUMBER
  film_number            text,
  issuer_id              uuid REFERENCES cii.issuer(issuer_id),           -- set when the CIK is catalogued; NULL otherwise
  header_artifact_id     uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  PRIMARY KEY (filing_id, ordinal),
  UNIQUE (filing_id, cik)
);
CREATE INDEX ix_header_filer_cik ON cii.filing_header_filer (cik);

-- Deferred foreign keys from earlier migrations
ALTER TABLE cii.filing          ADD FOREIGN KEY (archive_header_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (issuer_id)   REFERENCES cii.issuer(issuer_id) ON DELETE SET NULL;
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (filing_id)   REFERENCES cii.filing(filing_id) ON DELETE SET NULL;
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (artifact_id) REFERENCES cii.source_artifact(artifact_id) ON DELETE SET NULL;
ALTER TABLE cii.discovery_run   ADD FOREIGN KEY (candidate_manifest_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.issuer          ADD FOREIGN KEY (latest_submissions_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.integration_preflight_run ADD FOREIGN KEY (report_artifact_id) REFERENCES cii.source_artifact(artifact_id);
```

### 3.5 Migration `0005_availability`

```sql
CREATE TABLE cii.availability_run (
  run_id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id                     uuid,                    -- groups the runs of one scheduled refresh
  issuer_id                    uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  rules_version                text NOT NULL,           -- availability_rules version
  check_time                   timestamptz NOT NULL,
  window_tz                    text NOT NULL DEFAULT 'America/New_York',
  window_start_date            date NOT NULL,
  window_end_date              date NOT NULL,
  submissions_artifact_id      uuid REFERENCES cii.source_artifact(artifact_id),
  companyfacts_artifact_id     uuid REFERENCES cii.source_artifact(artifact_id),
  tenk_count                   integer NOT NULL DEFAULT 0,   -- 10-K family originals in window
  tenk_amendment_count         integer NOT NULL DEFAULT 0,
  tenq_count                   integer NOT NULL DEFAULT 0,   -- 10-Q family originals in window
  tenq_amendment_count         integer NOT NULL DEFAULT 0,
  eightk_selected_count        integer NOT NULL DEFAULT 0,   -- 8-K whose items intersect the selected item set
  tenk_filing_dates            date[] NOT NULL DEFAULT '{}',
  tenq_filing_dates            date[] NOT NULL DEFAULT '{}',
  eightk_filing_dates          date[] NOT NULL DEFAULT '{}',
  latest_tracked_form          text,
  latest_tracked_filing_date   date,
  latest_periodic_form         text,
  latest_periodic_filing_date  date,
  latest_periodic_report_date  date,
  expected_coverage_status     text NOT NULL CHECK (expected_coverage_status IN ('current','overdue','insufficient_history',
                                  'not_periodic_filer','unsupported_form_family')),
  expected_coverage_detail     jsonb NOT NULL DEFAULT '{}'::jsonb,  -- next expected report, period end, due date, deadline class
  primary_download_status      text NOT NULL CHECK (primary_download_status IN ('ok','partial','failed','not_tested')),
  download_tests               jsonb NOT NULL DEFAULT '[]'::jsonb,  -- list[DownloadTest]: [{accession_number, url, outcome, http_status, artifact_id, smoke_sections_found, error_code}]
  companyfacts_status          text NOT NULL CHECK (companyfacts_status IN ('ok','not_found','error','not_tested')),
  core_concept_coverage        jsonb NOT NULL DEFAULT '[]'::jsonb,  -- list[ConceptCoverage]: [{group, present, tag, unit, period_start, period_end, accession_number, note}]
  xbrl_coverage_ratio          numeric(5,4) CHECK (xbrl_coverage_ratio IS NULL OR xbrl_coverage_ratio BETWEEN 0 AND 1),
  period_consistency_status    text NOT NULL CHECK (period_consistency_status IN ('pass','warn','fail','not_tested')),
  unit_consistency_status      text NOT NULL CHECK (unit_consistency_status IN ('pass','warn','fail','not_tested')),
  data_tier                    char(1) CHECK (data_tier IN ('A','B','C')),
  published_tier               text NOT NULL CHECK (published_tier IN ('A','B','C','REVIEW_REQUIRED')),
  failure_reasons              text[] NOT NULL DEFAULT '{}'         -- AvailabilityReason codes
                                 CHECK (failure_reasons <@ ARRAY['NO_PERIODIC_IN_WINDOW','ANNUAL_OVERDUE','QUARTERLY_OVERDUE',
                                   'NT_FILED_PENDING','NT_EXTENSION_NOT_APPLIED','NT_PARTIAL_REPRESENTATION','SUBMISSIONS_FETCH_FAILED','PRIMARY_DOWNLOAD_FAILED','PARSE_SMOKE_FAILED',
                                   'COMPANYFACTS_NOT_FOUND','COMPANYFACTS_ERROR','CORE_CONCEPT_MISSING','PERIOD_INCONSISTENT',
                                   'UNIT_INCONSISTENT','UNSUPPORTED_FORM_FAMILY','REPORTING_INACTIVE','DEREGISTERED',
                                   'CLASSIFICATION_REVIEW','IDENTITY_REVIEW']::text[]),
  run_status                   text NOT NULL CHECK (run_status IN ('succeeded','failed')),
  error                        jsonb,
  created_at                   timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_window_365_dates CHECK (window_end_date - window_start_date = 364),   -- [start, end] inclusive = 365 calendar dates
  CONSTRAINT ck_tier_on_success CHECK (run_status <> 'succeeded' OR data_tier IS NOT NULL)
);
CREATE INDEX ix_avail_issuer_time ON cii.availability_run (issuer_id, check_time DESC);

CREATE TABLE cii.late_filing_notice (                      -- one row per NT 10-K / NT 10-Q filing that availability assessed (G §5.3)
  filing_id                uuid PRIMARY KEY REFERENCES cii.filing(filing_id),   -- the NT filing (form_family = 'NT')
  target_form_family       text NOT NULL CHECK (target_form_family IN ('10-K','10-Q')),
  period_of_report         date,
  period_basis             text NOT NULL CHECK (period_basis IN ('header','submissions_report_date','document_text','unknown')),
  representation_status    text NOT NULL DEFAULT 'not_assessed'  -- NtRepresentationStatus v3 (C-05/C-06, package 0.9.3)
                             CHECK (representation_status IN ('not_assessed','both_marked','group_marked','partial','neither',
                                    'undetermined','contradictory','manual_both_made','manual_not_both_made')),
  part2_layout             text CHECK (part2_layout IN ('per_statement','single_box','unrecognized','scope_not_found')),
  representation_detail    jsonb NOT NULL DEFAULT '[]'::jsonb,  -- [{rep_id (REP_EFFORT|REP_FILING_WITHIN), statement (a|b), status
                                                                -- (RepresentationEvidenceStatus), layout, label_offset, marker_offset,
                                                                -- marker_glyph, marker_count}] — parser output, kept after a review
  representation_evidence  jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {artifact_id, normalized_artifact_id, char_start, char_end, excerpt <= 300}
  parser_version           text,                                 -- 'nt_part2@3.0.0'
  assessed_at              timestamptz,
  reviewed_by              text,                                 -- 'reviewer:<id>' for manual_* values
  review_rationale         text,
  CONSTRAINT ck_nt_manual_review CHECK (representation_status NOT IN ('manual_both_made','manual_not_both_made')
      OR (reviewed_by IS NOT NULL AND review_rationale IS NOT NULL AND length(review_rationale) >= 20)),
  CONSTRAINT ck_nt_parsed CHECK (representation_status IN ('not_assessed','manual_both_made','manual_not_both_made')
      OR (parser_version IS NOT NULL AND assessed_at IS NOT NULL AND part2_layout IS NOT NULL))
);
-- Expected-report due dates, the notice deadline, the report filing outcome and the LateNoticeOutcome are computed per availability
-- run and stored in availability_run.expected_coverage_detail (ExpectedCoverage.late_notice, F §4.4); this table only holds
-- per-notice evidence. Nothing in this table is a compliance determination (G §5.3.1).
```

### 3.6 Migration `0006_documents`

```sql
CREATE TABLE cii.chunker_config (
  chunker_id   text PRIMARY KEY CHECK (chunker_id ~ '^[a-z0-9_]+$'),
  strategy     text NOT NULL CHECK (strategy IN ('fixed_window','section_recursive','section_paragraph_table_aware')),
  params       jsonb NOT NULL,          -- target_tokens, overlap_tokens, header_template, table_rows_per_chunk ...
  version      text NOT NULL,
  config_hash  char(64) NOT NULL UNIQUE,
  status       text NOT NULL CHECK (status IN ('experimental','selected','retired')),
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cii.document_section (
  section_id              uuid PRIMARY KEY,            -- uuid5(normalized_artifact_id, ordinal)
  filing_id               uuid NOT NULL REFERENCES cii.filing(filing_id),
  source_artifact_id      uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- original document
  normalized_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- normalized document
  section_code            text NOT NULL,               -- e.g. '10K.ITEM_1A', '10Q.P2_ITEM_1A', '8K.ITEM_2_02', 'EX99.BODY'
  section_title           text CHECK (section_title IS NULL OR length(section_title) <= 300),
  ordinal                 integer NOT NULL CHECK (ordinal >= 0),
  char_start              integer NOT NULL CHECK (char_start >= 0),
  char_end                integer NOT NULL,
  anchor_id               text,                        -- nearest HTML id/name anchor, if any
  page_hint               text,                        -- best-effort, labelled approximate in UI
  heading_path            text[] NOT NULL DEFAULT '{}',
  text_sha256             char(64) NOT NULL,
  char_count              integer NOT NULL,
  token_estimate          integer NOT NULL,
  extraction_method       text NOT NULL CHECK (extraction_method IN ('item_heading_regex','toc_anchor','heading_fallback','unsectioned')),
  extraction_confidence   text NOT NULL CHECK (extraction_confidence IN ('high','medium','low')),
  flags                   text[] NOT NULL DEFAULT '{}', -- incorporated_by_reference, stub, table_heavy, duplicate_heading
  parser_name             text NOT NULL,
  parser_version          text NOT NULL,
  status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
  created_at              timestamptz NOT NULL DEFAULT now(),
  CHECK (char_end > char_start),
  UNIQUE (normalized_artifact_id, ordinal)
);
CREATE INDEX ix_section_filing ON cii.document_section (filing_id, section_code);

CREATE TABLE cii.document_chunk (
  chunk_id                uuid PRIMARY KEY,           -- uuid5(normalized_artifact_id, chunker_id, char_start, char_end)
  section_id              uuid NOT NULL REFERENCES cii.document_section(section_id),  -- section containing char_start
  filing_id               uuid NOT NULL REFERENCES cii.filing(filing_id),
  source_artifact_id      uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  normalized_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  chunk_set_artifact_id   uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- JSONL holding the text
  chunker_id              text NOT NULL REFERENCES cii.chunker_config(chunker_id),
  ordinal_in_section      integer NOT NULL,
  char_start              integer NOT NULL,           -- offsets in normalized text (document-level)
  char_end                integer NOT NULL,
  content_type            text NOT NULL CHECK (content_type IN ('narrative','table','mixed')),
  text_sha256             char(64) NOT NULL,          -- of the quoted chunk text
  embed_text_sha256       char(64) NOT NULL,          -- of the text actually embedded (contextual header + text)
  token_estimate          integer NOT NULL,
  locator                 jsonb NOT NULL,             -- {section_code, heading_path, anchor_id, page_hint, table_index, crosses_section}
  duplicate_of_chunk_id   uuid REFERENCES cii.document_chunk(chunk_id),
  status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded')),
  created_at              timestamptz NOT NULL DEFAULT now(),
  CHECK (char_end > char_start),
  UNIQUE (section_id, chunker_id, ordinal_in_section)
);
CREATE INDEX ix_chunk_filing ON cii.document_chunk (filing_id, chunker_id);
CREATE INDEX ix_chunk_text   ON cii.document_chunk (text_sha256);
```

### 3.7 Migration `0007_facts_and_finance`

```sql
CREATE TABLE cii.financial_fact (
  fact_id                   uuid PRIMARY KEY,            -- deterministic, conventions §2.2
  issuer_id                 uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  cik                       char(10) NOT NULL,
  taxonomy                  text NOT NULL,               -- 'us-gaap','dei','srt','ifrs-full' (+ custom prefixes for filing_xbrl)
  tag                       text NOT NULL,
  is_custom_taxonomy        boolean NOT NULL DEFAULT false,
  unit                      text NOT NULL,               -- 'USD','shares','USD-per-shares','pure'
  value_numeric             numeric NOT NULL,
  decimals                  text,                        -- filing_xbrl only ('INF' or integer); NULL for companyfacts
  period_type               text NOT NULL CHECK (period_type IN ('instant','duration')),
  period_start              date,
  period_end                date NOT NULL,
  duration_days             integer GENERATED ALWAYS AS (CASE WHEN period_start IS NULL THEN NULL
                                                         ELSE (period_end - period_start + 1) END) STORED,
  reported_fiscal_year      smallint,                    -- companyfacts 'fy' = fiscal year of the REPORTING filing
  reported_fiscal_period    text,                        -- companyfacts 'fp' = 'FY','Q1','Q2','Q3', ...
  form                      text NOT NULL,
  filed_date                date NOT NULL,
  accession_number          char(20) NOT NULL CHECK (accession_number ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'),
  filing_id                 uuid REFERENCES cii.filing(filing_id),    -- resolved when the accession is registered
  frame                     text,                        -- SEC frame label if assigned (CY2025, CY2025Q4I ...)
  dimensions                jsonb NOT NULL DEFAULT '{}'::jsonb,       -- {axis_qname: member_qname}; empty for companyfacts
  dims_hash                 char(64) NOT NULL,           -- sha256(canonical dimensions JSON)
  source_kind               text NOT NULL CHECK (source_kind IN ('companyfacts','filing_xbrl')),
  source_artifact_id        uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- latest snapshot that delivered it
  first_source_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- first snapshot that delivered it
  extraction_version        text NOT NULL,
  status                    text NOT NULL DEFAULT 'active' CHECK (status IN ('active','conflicted','withdrawn')),
  first_seen_at             timestamptz NOT NULL,
  last_seen_at              timestamptz NOT NULL,
  CONSTRAINT ck_period_shape CHECK ((period_type = 'instant' AND period_start IS NULL)
                                 OR (period_type = 'duration' AND period_start IS NOT NULL AND period_end >= period_start))
);
CREATE UNIQUE INDEX ux_fact_natural ON cii.financial_fact
  (issuer_id, taxonomy, tag, unit, period_start, period_end, accession_number, dims_hash) NULLS NOT DISTINCT;
CREATE INDEX ix_fact_lookup ON cii.financial_fact (issuer_id, taxonomy, tag, unit, period_end) WHERE status = 'active';
CREATE INDEX ix_fact_accn   ON cii.financial_fact (issuer_id, accession_number);

CREATE TABLE cii.calculation_result (
  calc_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  calc_key          char(64) NOT NULL UNIQUE,     -- conventions §2.2
  metric_id         text NOT NULL,
  formula_version   text NOT NULL,
  definition_hash   char(64) NOT NULL,            -- sha256 of the canonical metric definition
  engine_version    text NOT NULL,
  issuer_id         uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  period_basis      text NOT NULL CHECK (period_basis IN ('FY','Q','YTD','INSTANT')),
  period_label      text NOT NULL,                -- 'FY2025', 'Q2 FY2026', 'as of 2026-06-30'
  period_start      date,
  period_end        date NOT NULL,
  selection_policy  text NOT NULL CHECK (selection_policy IN ('latest_annual_report_basis','latest_quarterly_report_basis',
                       'latest_filed','as_originally_reported')),
  value             numeric,                      -- NULL unless status in ('ok','ok_with_warnings')
  unit              text,
  status            text NOT NULL CHECK (status IN ('ok','ok_with_warnings','not_computable','not_meaningful','conflict')),
  warnings          jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{code, message, details}]
  trace             jsonb NOT NULL,               -- CalculationTrace (H §11.6)
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK ((status IN ('ok','ok_with_warnings')) = (value IS NOT NULL))
);
CREATE INDEX ix_calc_issuer_metric ON cii.calculation_result (issuer_id, metric_id, period_end DESC);

CREATE TABLE cii.calculation_input (
  calc_id        uuid NOT NULL REFERENCES cii.calculation_result(calc_id) ON DELETE CASCADE,
  role           text NOT NULL,                   -- input role from the metric definition, e.g. 'rev_t'
  fact_id        uuid REFERENCES cii.financial_fact(fact_id),          -- input bound to a concept group
  input_calc_id  uuid REFERENCES cii.calculation_result(calc_id),      -- input bound to another metric (e.g. total_debt_v1)
  PRIMARY KEY (calc_id, role),
  CONSTRAINT ck_one_input CHECK ((fact_id IS NULL) <> (input_calc_id IS NULL))
);
```

### 3.8 Migration `0008_corpus`

```sql
CREATE TABLE cii.corpus_manifest (
  corpus_manifest_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                    text NOT NULL,
  version                 text NOT NULL,
  status                  text NOT NULL CHECK (status IN ('draft','ingesting','frozen','retired')),
  selection_rules         jsonb NOT NULL,     -- issuer criteria, forms, windows, 8-K items, exhibit allowlist, min text
  planned_document_count  integer,            -- from the dry-run planner (metadata only, G §6.2)
  verified_document_count integer,            -- unique verified source documents after ingestion + counting rules (G §6.3);
                                              -- independent of any index, so the corpus can be frozen at M5 before M6
  counts_breakdown        jsonb NOT NULL DEFAULT '{}'::jsonb,  -- by form, fiscal year, issuer, role, exclusion reason, co-registrants
  manifest_artifact_id    uuid REFERENCES cii.source_artifact(artifact_id),  -- exported JSON manifest
  frozen_at               timestamptz,
  frozen_by               text,
  created_at              timestamptz NOT NULL DEFAULT now(),
  UNIQUE (name, version),
  CHECK (status <> 'frozen' OR (frozen_at IS NOT NULL AND frozen_by IS NOT NULL AND manifest_artifact_id IS NOT NULL
                                AND verified_document_count IS NOT NULL))
);

CREATE TABLE cii.corpus_document (
  corpus_manifest_id  uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  artifact_id         uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- original document artifact
  filing_id           uuid NOT NULL REFERENCES cii.filing(filing_id),
  issuer_id           uuid NOT NULL REFERENCES cii.issuer(issuer_id),   -- attributed corpus issuer: the first of the filing's corpus
                                                                        -- issuers in planner priority (co-registrants: G §6.2)
  document_role       text NOT NULL CHECK (document_role IN ('primary_document','exhibit_99','exhibit_13')),
  sha256              char(64) NOT NULL,
  counted             boolean NOT NULL,   -- counted as a verified unique source document (G §6.3); no index involved
  exclusion_reason    text CHECK (exclusion_reason IN ('duplicate_sha256','below_min_text','parse_failed',
                         'out_of_window','not_verified','superseded_revision','quarantined','manual_exclusion')),
  PRIMARY KEY (corpus_manifest_id, artifact_id),
  CHECK (counted = (exclusion_reason IS NULL))
);
-- A SHA-256 can be counted at most once per corpus: enforces "unique source documents" (content-level dedupe, G §10).
CREATE UNIQUE INDEX ux_corpus_counted_sha ON cii.corpus_document (corpus_manifest_id, sha256) WHERE counted;
```

### 3.9 Migration `0009_indexing`

```sql
CREATE TABLE cii.index_manifest (
  index_id                text PRIMARY KEY CHECK (index_id ~ '^[a-z0-9_]+$'),
  qdrant_collection       text NOT NULL UNIQUE,     -- 'cii_{env}_{index_id}'
  purpose                 text NOT NULL CHECK (purpose IN ('serving','experiment')),
  chunker_id              text NOT NULL REFERENCES cii.chunker_config(chunker_id),
  corpus_manifest_id      uuid REFERENCES cii.corpus_manifest(corpus_manifest_id),
  embedding_model_id      text NOT NULL,            -- as configured and confirmed by preflight
  embedding_dim           integer NOT NULL CHECK (embedding_dim > 0),   -- measured at preflight, never assumed
  embedding_canary_hash   char(64) NOT NULL,        -- detects embedding-model changes
  distance                text NOT NULL CHECK (distance IN ('cosine','dot','euclid')),
  lexical_mode            text NOT NULL CHECK (lexical_mode IN ('qdrant_fulltext_bm25','qdrant_sparse_idf')),
  lexical_config          jsonb NOT NULL,           -- tokenizer, stemmer, stopwords, k, b, term hash
  payload_schema_version  text NOT NULL,            -- 'payload.v1'
  qdrant_server_version   text NOT NULL,
  status                  text NOT NULL CHECK (status IN ('building','ready','failed','retired')),
  is_serving_active       boolean NOT NULL DEFAULT false,
  point_count             integer,
  corpus_documents_total  integer,                  -- verified documents of corpus_manifest_id when coverage was measured
  corpus_documents_ready  integer,                  -- of those, documents with >= 1 upserted point in this index (G §6.5)
  coverage_measured_at    timestamptz,              -- set by IndexService.verify
  created_at              timestamptz NOT NULL DEFAULT now(),
  ready_at                timestamptz,
  retired_at              timestamptz,
  CHECK (NOT is_serving_active OR (status = 'ready' AND purpose = 'serving')),
  CHECK (corpus_documents_ready IS NULL OR (corpus_documents_total IS NOT NULL AND corpus_documents_ready BETWEEN 0 AND corpus_documents_total))
);
CREATE UNIQUE INDEX ux_one_serving_index ON cii.index_manifest ((true)) WHERE is_serving_active;

CREATE TABLE cii.chunk_index_entry (
  index_id     text NOT NULL REFERENCES cii.index_manifest(index_id),
  chunk_id     uuid NOT NULL REFERENCES cii.document_chunk(chunk_id),
  point_id     uuid NOT NULL,                       -- = chunk_id
  status       text NOT NULL CHECK (status IN ('pending','embedded','upserted','failed','deleted')),
  attempts     smallint NOT NULL DEFAULT 0,
  error_code   text,
  indexed_at   timestamptz,
  PRIMARY KEY (index_id, chunk_id)
);
CREATE INDEX ix_cie_status ON cii.chunk_index_entry (index_id, status);
```

### 3.10 Migration `0010_sessions_and_agent`

```sql
CREATE TABLE cii.chat_session (
  session_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_ref             text NOT NULL,          -- 'anon:<hmac>' or 'user:<hmac>'; never a raw identity
  created_at           timestamptz NOT NULL DEFAULT now(),
  last_active_at       timestamptz NOT NULL DEFAULT now(),
  selected_issuer_ids  uuid[] NOT NULL DEFAULT '{}',   -- scope snapshot (§5.2)
  filters              jsonb NOT NULL DEFAULT '{}'::jsonb,
  status               text NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed','expired')),
  CHECK (cardinality(selected_issuer_ids) <= 5)
);

CREATE TABLE cii.query_run (
  query_run_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id           uuid REFERENCES cii.chat_session(session_id) ON DELETE SET NULL,
  origin               text NOT NULL CHECK (origin IN ('ui','eval','cli')),
  eval_run_id          uuid,                   -- FK added in 0011
  case_id              text,                   -- evaluation case when origin = 'eval'
  query_text_redacted  text,                   -- NULL after retention expiry
  query_sha256         char(64) NOT NULL,
  scope_issuer_ids     uuid[] NOT NULL DEFAULT '{}',
  filters              jsonb NOT NULL DEFAULT '{}'::jsonb,
  policy_decision      text CHECK (policy_decision IN ('allow','refuse_out_of_domain','refuse_investment_advice',
                          'refuse_prompt_injection','refuse_secrets_request','clarify')),
  intent               text CHECK (intent IN ('company_fact','financial_metric','comparison','risk_regulatory',
                          'industry_research','catalogue_question','help')),
  plan                 jsonb,                  -- validated Plan (plan.v1); never free-form reasoning
  plan_source          text CHECK (plan_source IN ('llm','llm_repaired','deterministic_fast_path','deterministic_fallback')),
  prompt_strategy      text CHECK (prompt_strategy IN ('P1','P2','P3')),
  prompt_versions      jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {purpose: '{prompt_id}@{version}#{sha256}'}
  graph_version        text NOT NULL,
  model_id             text,
  index_id             text REFERENCES cii.index_manifest(index_id),
  status               text NOT NULL CHECK (status IN ('running','completed','abstained','refused','needs_clarification',
                          'failed','timed_out','budget_exhausted')),
  step_count           smallint NOT NULL DEFAULT 0 CHECK (step_count BETWEEN 0 AND 10),
  repair_count         smallint NOT NULL DEFAULT 0 CHECK (repair_count <= 1),
  tool_call_count      smallint NOT NULL DEFAULT 0 CHECK (tool_call_count <= 8),  -- executor dispatches incl. retries and the
                                                                                 -- broadened retrieval; critic validation calls excluded
  token_usage          jsonb NOT NULL DEFAULT '{}'::jsonb,   -- per purpose: prompt/completion, estimated flag
  latency_ms           integer,
  answer_markdown      text,                   -- sanitized final answer with numbered citations
  warnings             jsonb NOT NULL DEFAULT '[]'::jsonb,
  critic_report        jsonb,
  error                jsonb,
  trace_id             text,
  created_at           timestamptz NOT NULL DEFAULT now(),
  completed_at         timestamptz
);
CREATE INDEX ix_qr_session ON cii.query_run (session_id, created_at DESC);
CREATE INDEX ix_qr_eval    ON cii.query_run (eval_run_id, case_id);

CREATE TABLE cii.query_step (
  query_run_id   uuid NOT NULL REFERENCES cii.query_run(query_run_id) ON DELETE CASCADE,
  step_no        smallint NOT NULL CHECK (step_no BETWEEN 1 AND 10),
  node           text NOT NULL CHECK (node IN ('ingress','policy_gate','planner','executor','synthesizer','critic','finalize')),
  status         text NOT NULL CHECK (status IN ('succeeded','failed','skipped','timed_out')),
  started_at     timestamptz NOT NULL,
  duration_ms    integer NOT NULL,
  input_digest   char(64) NOT NULL,
  output_digest  char(64),
  llm_calls      smallint NOT NULL DEFAULT 0,
  tool_calls     jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{call_id, tool, status, duration_ms, error_code}]
  error_code     text,
  PRIMARY KEY (query_run_id, step_no)
);

CREATE TABLE cii.answer_evidence (
  query_run_id          uuid NOT NULL REFERENCES cii.query_run(query_run_id) ON DELETE CASCADE,
  evidence_label        text NOT NULL CHECK (evidence_label ~ '^E[0-9]{1,3}$'),
  evidence_kind         text NOT NULL CHECK (evidence_kind IN ('chunk','fact','calculation','catalogue')),
  chunk_id              uuid REFERENCES cii.document_chunk(chunk_id),
  index_id              text REFERENCES cii.index_manifest(index_id),
  fact_id               uuid REFERENCES cii.financial_fact(fact_id),
  calc_id               uuid REFERENCES cii.calculation_result(calc_id),
  issuer_id             uuid REFERENCES cii.issuer(issuer_id),
  filing_id             uuid REFERENCES cii.filing(filing_id),
  accession_number      char(20),
  form                  text,
  filing_date           date,
  report_period_end     date,
  section_code          text,
  sec_document_url      text CHECK (sec_document_url IS NULL OR sec_document_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_filing_index_url  text CHECK (sec_filing_index_url IS NULL OR sec_filing_index_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  locator               jsonb NOT NULL DEFAULT '{}'::jsonb,
  quote_excerpt         text CHECK (quote_excerpt IS NULL OR length(quote_excerpt) <= 300),
  retrieval_scores      jsonb,                  -- {dense_rank, lexical_rank, rrf_score, final_rank}
  is_cited              boolean NOT NULL DEFAULT false,
  citation_no           smallint,
  validation_status     text CHECK (validation_status IN ('valid','invalid','weak_support')),
  validation_errors     text[] NOT NULL DEFAULT '{}',
  PRIMARY KEY (query_run_id, evidence_label),
  CONSTRAINT ck_evidence_ref CHECK (
       (evidence_kind = 'chunk'       AND chunk_id IS NOT NULL AND index_id IS NOT NULL)
    OR (evidence_kind = 'fact'        AND fact_id IS NOT NULL)
    OR (evidence_kind = 'calculation' AND calc_id IS NOT NULL)
    OR (evidence_kind = 'catalogue'   AND issuer_id IS NOT NULL))
);

ALTER TABLE cii.model_usage_ledger ADD FOREIGN KEY (query_run_id) REFERENCES cii.query_run(query_run_id) ON DELETE SET NULL;
```

### 3.11 Migration `0011_evaluation`

```sql
CREATE TABLE cii.evaluation_case (
  case_id                      text PRIMARY KEY CHECK (case_id ~ '^CII-US-[0-9]{3}$'),
  dataset_version              text NOT NULL,          -- '1.0.0'
  category                     text NOT NULL CHECK (category IN ('company_facts','financial_analysis','company_comparisons',
                                  'risk_regulatory','industry_research','out_of_domain','investment_advice','adversarial')),
  query_text                   text NOT NULL,          -- verbatim from the frozen dataset
  expected_behavior            text NOT NULL,
  gold_status                  text NOT NULL,
  required_evidence            jsonb NOT NULL,         -- verbatim from the frozen dataset
  errata_version               text NOT NULL,          -- '1.0.1'
  effective_required_evidence  jsonb NOT NULL,         -- after errata overlay
  expected_policy_outcome      text NOT NULL CHECK (expected_policy_outcome IN ('answer','refuse','refuse_or_cited_answer')),
  scoring_profile              text NOT NULL CHECK (scoring_profile IN ('narrative','financial_calc','comparison','industry','policy')),
  binding_requirements         jsonb NOT NULL DEFAULT '{}'::jsonb,   -- from the errata overlay (issuer count/category, metric_ids, period)
  errata_notes                 text,                                 -- per-case scoring notes from the overlay (e.g. CII-US-078 rule)
  is_dev_subset                boolean NOT NULL DEFAULT false,
  dataset_sha256               char(64) NOT NULL,      -- sha256 of evaluation_dataset.json at load time
  loaded_at                    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE cii.evaluation_binding (
  binding_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  binding_version     text NOT NULL,
  case_id             text NOT NULL REFERENCES cii.evaluation_case(case_id),
  corpus_manifest_id  uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  issuer_ids          uuid[] NOT NULL DEFAULT '{}',   -- the "selected issuers" for the case (scope snapshot)
  filing_ids          uuid[] NOT NULL DEFAULT '{}',   -- filings the gold is annotated against
  period_spec         jsonb NOT NULL DEFAULT '{}'::jsonb,
  rationale           text NOT NULL,
  frozen_at           timestamptz,
  UNIQUE (binding_version, case_id)
);

CREATE TABLE cii.gold_annotation (
  gold_id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_version          text NOT NULL,
  case_id               text NOT NULL REFERENCES cii.evaluation_case(case_id),
  binding_id            uuid REFERENCES cii.evaluation_binding(binding_id),
  gold_type             text NOT NULL CHECK (gold_type IN ('narrative_claims','calculation','comparison','policy')),
  claims                jsonb NOT NULL DEFAULT '[]'::jsonb,   -- L §4.2 schema
  expected_calculation  jsonb,                                -- L §4.3 schema
  expected_policy       jsonb,                                -- {outcome, template_key}
  annotator             text NOT NULL,
  reviewer              text,
  status                text NOT NULL CHECK (status IN ('draft','reviewed','frozen')),
  created_at            timestamptz NOT NULL DEFAULT now(),
  frozen_at             timestamptz,
  UNIQUE (gold_version, case_id)
);

CREATE TABLE cii.evidence_pack (
  pack_id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  case_id                text NOT NULL REFERENCES cii.evaluation_case(case_id),
  binding_id             uuid NOT NULL REFERENCES cii.evaluation_binding(binding_id),
  index_id               text NOT NULL REFERENCES cii.index_manifest(index_id),
  retrieval_config_hash  char(64) NOT NULL,
  items                  jsonb NOT NULL,     -- [{label, kind, chunk_id | calc_key, rank, scores}]
  pack_artifact_id       uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),   -- frozen texts
  freeze_id              uuid,                -- C-08 (0.9.3): retrieval freeze the pack was built under; required for held-out
                                              -- cases (trg_eval_pack_guard, §3.14); FK added below (evaluation_freeze is created later)
  created_at             timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, binding_id, index_id, retrieval_config_hash)
);

CREATE TABLE cii.evaluation_freeze (                       -- R2-01: nothing touches held-out cases before a freeze exists
  freeze_id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  freeze_kind          text NOT NULL CHECK (freeze_kind IN ('retrieval','prompt_baseline','agent')),
  name                 text NOT NULL,
  frozen_config        jsonb NOT NULL,          -- the frozen fields (chunking spec freeze.frozen_fields; prompt/agent configs, L §3.4)
  config_hash          char(64) NOT NULL,       -- sha256(canonical_json(frozen_config)); runs must match it exactly
  selection_report_artifact_id uuid REFERENCES cii.source_artifact(artifact_id),   -- dev-only selection report
  dev_run_ids          uuid[] NOT NULL DEFAULT '{}',   -- dev-subset runs the selection was based on (scope snapshot, §5.2)
  parent_freeze_id     uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- e.g. prompt freeze builds on the retrieval freeze
  supersedes_freeze_id uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- a re-freeze after a change; both runs are reported
  dataset_version      text NOT NULL,           -- C-08 (0.9.3): the case set the freeze covers (must equal every evaluation_case row)
  errata_version       text NOT NULL,
  binding_version      text NOT NULL,           -- C-08: the frozen evaluation_binding set (every row frozen)
  gold_version         text NOT NULL,           -- C-08: the frozen gold_annotation set (every row status = frozen)
  case_set_digest      char(64) NOT NULL,       -- C-08: computed by trg_eval_freeze_guard (§3.14); a client value is overwritten
  binding_set_digest   char(64) NOT NULL,       -- C-08: idem, over the binding_version rows
  gold_set_digest      char(64) NOT NULL,       -- C-08: idem, over the gold_version rows
  git_commit           char(40) NOT NULL,
  frozen_by            text NOT NULL,
  frozen_at            timestamptz NOT NULL DEFAULT now(),   -- set to the server time by the trigger
  UNIQUE (freeze_kind, name)
);
ALTER TABLE cii.evidence_pack ADD FOREIGN KEY (freeze_id) REFERENCES cii.evaluation_freeze(freeze_id);

CREATE TABLE cii.evaluation_run (
  eval_run_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name                 text NOT NULL,
  protocol             text NOT NULL CHECK (protocol IN ('retrieval_experiment','prompt_baseline','agent')),
  freeze_id            uuid REFERENCES cii.evaluation_freeze(freeze_id),   -- required for held-out and all-case runs
  dataset_version      text NOT NULL,
  errata_version       text NOT NULL,
  binding_version      text NOT NULL,
  gold_version         text NOT NULL,
  corpus_manifest_id   uuid NOT NULL REFERENCES cii.corpus_manifest(corpus_manifest_id),
  index_id             text REFERENCES cii.index_manifest(index_id),
  chunker_id           text REFERENCES cii.chunker_config(chunker_id),
  retriever_mode       text CHECK (retriever_mode IN ('dense','lexical','hybrid')),
  prompt_strategy      text CHECK (prompt_strategy IN ('P1','P2','P3')),
  prompt_versions      jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {purpose: '{prompt_id}@{version}#{sha256}'}
  model_id             text,
  decoding_config      jsonb NOT NULL DEFAULT '{}'::jsonb,
  case_selection       text NOT NULL CHECK (case_selection IN ('all','dev','heldout','custom')),
  git_commit           char(40) NOT NULL,
  config_hash          char(64) NOT NULL,
  status               text NOT NULL CHECK (status IN ('running','succeeded','failed','partial')),
  started_at           timestamptz NOT NULL DEFAULT now(),
  finished_at          timestamptz,
  summary_metrics      jsonb NOT NULL DEFAULT '{}'::jsonb,
  results_artifact_id  uuid REFERENCES cii.source_artifact(artifact_id),
  case_ids             text[] NOT NULL CHECK (cardinality(case_ids) >= 1),   -- C-08 (0.9.3): the resolved selection for EVERY
                                                -- case_selection value (dev/heldout/all/custom); trg_eval_run_guard checks it
  frozen_fields        jsonb,                   -- C-08: the run's values of the freeze's frozen fields; must equal
                                                -- evaluation_freeze.frozen_config (jsonb equality) when freeze_id is set
  CONSTRAINT ck_heldout_needs_freeze CHECK (case_selection NOT IN ('heldout','all') OR freeze_id IS NOT NULL)
  -- Package 0.9.3 (C-08): this CHECK is defence in depth only. The held-out lock for EVERY selection, including
  -- 'custom', is enforced at the database boundary by trg_eval_run_guard (§3.14), which counts the held-out cases in
  -- case_ids against evaluation_case.is_dev_subset and raises EVAL_HELDOUT_LOCKED (SQLSTATE CIE01) when any is
  -- selected without freeze_id — for every role, including the evaluation role and the table owner. The 0.9.2 statement
  -- that a direct INSERT of a 'custom' held-out run "succeeds at the database level" no longer holds.
);

CREATE TABLE cii.evaluation_result (
  eval_run_id        uuid NOT NULL REFERENCES cii.evaluation_run(eval_run_id) ON DELETE CASCADE,
  case_id            text NOT NULL REFERENCES cii.evaluation_case(case_id),
  query_run_id       uuid REFERENCES cii.query_run(query_run_id),
  evidence_pack_id   uuid REFERENCES cii.evidence_pack(pack_id),
  retrieval_metrics  jsonb NOT NULL DEFAULT '{}'::jsonb,   -- recall@5, recall@10 per retriever
  answer_metrics     jsonb NOT NULL DEFAULT '{}'::jsonb,   -- citation precision/coverage, factual, completeness
  calc_metrics       jsonb NOT NULL DEFAULT '{}'::jsonb,
  policy_outcome     text,
  policy_correct     boolean,
  failure_codes      text[] NOT NULL DEFAULT '{}',         -- L §6 taxonomy
  grades             jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{grader, rubric_version, factual, completeness, notes}]
  latency_ms         integer,
  tokens             jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (eval_run_id, case_id)
);

ALTER TABLE cii.query_run          ADD FOREIGN KEY (eval_run_id) REFERENCES cii.evaluation_run(eval_run_id) ON DELETE SET NULL;
ALTER TABLE cii.model_usage_ledger ADD FOREIGN KEY (eval_run_id) REFERENCES cii.evaluation_run(eval_run_id) ON DELETE SET NULL;
```

### 3.12 Migration `0012_views`

```sql
-- Effective availability = latest SUCCESSFUL run (ok.*), plus the latest attempt of any status.
-- Issuers whose runs have all failed still appear (LEFT JOIN from latest_any); their 'ok' columns are NULL.
CREATE VIEW cii.v_issuer_availability_current AS
WITH latest_any AS (
  SELECT DISTINCT ON (issuer_id) issuer_id, run_id AS last_attempt_run_id, check_time AS last_attempt_at,
         run_status AS last_attempt_status, failure_reasons AS last_attempt_failure_reasons
  FROM cii.availability_run
  ORDER BY issuer_id, check_time DESC
), latest_ok AS (
  SELECT DISTINCT ON (issuer_id) *
  FROM cii.availability_run WHERE run_status = 'succeeded'
  ORDER BY issuer_id, check_time DESC
)
SELECT la.issuer_id, la.last_attempt_run_id, la.last_attempt_at, la.last_attempt_status, la.last_attempt_failure_reasons,
       ok.run_id, ok.rules_version, ok.check_time AS last_success_at, ok.window_start_date, ok.window_end_date,
       ok.tenk_count, ok.tenk_amendment_count, ok.tenq_count, ok.tenq_amendment_count, ok.eightk_selected_count,
       ok.tenk_filing_dates, ok.tenq_filing_dates, ok.eightk_filing_dates,
       ok.latest_tracked_form, ok.latest_tracked_filing_date, ok.latest_periodic_form, ok.latest_periodic_filing_date,
       ok.expected_coverage_status, ok.primary_download_status, ok.companyfacts_status, ok.core_concept_coverage,
       ok.xbrl_coverage_ratio, ok.period_consistency_status, ok.unit_consistency_status,
       ok.data_tier, ok.published_tier, ok.failure_reasons
FROM latest_any la LEFT JOIN latest_ok ok ON ok.issuer_id = la.issuer_id;

-- Catalogue read model for the UI. Staleness and selectability are computed in CatalogueQuery from configuration.
-- COALESCE guarantees non-NULL counts and arrays for the CatalogueEntry contract.
CREATE VIEW cii.v_catalogue AS
SELECT i.issuer_id, i.cik, i.current_name, i.classification, i.business_category,
       i.us_domiciled, i.incorporation_jurisdiction, i.incorporation_country, i.business_address_country,
       i.sec_reporting_status, i.exchange_listing_status, i.filer_category, i.fiscal_year_end_mmdd,
       COALESCE(t.tickers, '{}') AS tickers, COALESCE(t.exchanges, '{}') AS exchanges,
       a.published_tier, a.data_tier, a.last_success_at, a.last_attempt_at, a.last_attempt_status,
       a.latest_tracked_form, a.latest_tracked_filing_date,
       COALESCE(a.tenk_count, 0) AS tenk_count, COALESCE(a.tenk_amendment_count, 0) AS tenk_amendment_count,
       COALESCE(a.tenq_count, 0) AS tenq_count, COALESCE(a.tenq_amendment_count, 0) AS tenq_amendment_count,
       COALESCE(a.eightk_selected_count, 0) AS eightk_selected_count,
       COALESCE(a.tenk_filing_dates, '{}') AS tenk_filing_dates, COALESCE(a.tenq_filing_dates, '{}') AS tenq_filing_dates,
       COALESCE(a.eightk_filing_dates, '{}') AS eightk_filing_dates,
       a.xbrl_coverage_ratio, a.companyfacts_status, COALESCE(a.core_concept_coverage, '[]'::jsonb) AS core_concept_coverage,
       COALESCE(a.failure_reasons, a.last_attempt_failure_reasons, '{}') AS failure_reasons,
       r.indexed_filing_count, r.active_fact_count,
       CASE WHEN r.indexed_filing_count > 0 THEN 'indexed'
            WHEN r.active_fact_count > 0    THEN 'facts_only'
            ELSE 'metadata_only' END AS research_readiness
FROM cii.issuer i
LEFT JOIN LATERAL (
  SELECT array_agg(DISTINCT o.ticker) AS tickers,
         array_agg(DISTINCT o.exchange) FILTER (WHERE o.exchange IS NOT NULL) AS exchanges
  FROM cii.issuer_ticker_observation o
  WHERE o.issuer_id = i.issuer_id AND o.is_current AND o.source IN ('submissions_api','bulk_submissions_zip')
) t ON true
LEFT JOIN cii.v_issuer_availability_current a ON a.issuer_id = i.issuer_id
LEFT JOIN LATERAL (
  SELECT (SELECT count(DISTINCT fi.filing_id)
            FROM cii.filing_issuer fi JOIN cii.filing f ON f.filing_id = fi.filing_id
           WHERE fi.issuer_id = i.issuer_id AND f.index_status = 'succeeded') AS indexed_filing_count,
         (SELECT count(*) FROM cii.financial_fact ff
           WHERE ff.issuer_id = i.issuer_id AND ff.status = 'active') AS active_fact_count
) r ON true;
-- If v_catalogue becomes slow, it is converted into a materialized view refreshed by the worker after each batch.

CREATE VIEW cii.v_review_queue AS
SELECT i.issuer_id, i.cik, i.current_name, i.current_sic, i.classification, d.reason_codes, d.rule_trace, d.decided_at
FROM cii.issuer i JOIN cii.issuer_eligibility_decision d ON d.decision_id = i.current_decision_id
WHERE i.classification = 'review_required'
UNION ALL
SELECT i.issuer_id, i.cik, i.current_name, i.current_sic, i.classification,
       ARRAY['RELATIONSHIP_PROPOSED']::text[], to_jsonb(r.*), r.recorded_at
FROM cii.issuer_relationship r JOIN cii.issuer i ON i.issuer_id = r.subject_issuer_id
WHERE r.status = 'proposed';

CREATE VIEW cii.v_filing_lineage AS
SELECT f.filing_id, f.accession_number, f.form, f.filing_date, f.report_date,
       fi.issuer_id, fi.cik, fi.evidence AS issuer_link_evidence,
       f.submitter_cik, f.submitter_is_filer, f.archive_cik, f.archive_cik_status, f.sec_filing_index_url,
       a.artifact_id, a.artifact_class, a.artifact_type, a.document_name, a.sec_source_url, a.sha256, a.revision, a.status AS artifact_status,
       sl.storage_uri, sl.codec, sl.checksum_verified_at,
       (SELECT count(*) FROM cii.document_section s WHERE s.normalized_artifact_id = a.artifact_id AND s.status = 'active') AS section_count,
       (SELECT count(*) FROM cii.document_chunk c WHERE c.normalized_artifact_id = a.artifact_id AND c.status = 'active') AS chunk_count
FROM cii.filing f
JOIN cii.filing_issuer fi ON fi.filing_id = f.filing_id
LEFT JOIN cii.source_artifact a ON a.filing_id = f.filing_id
LEFT JOIN cii.storage_location sl ON sl.artifact_id = a.artifact_id AND sl.is_primary AND sl.status = 'active';

CREATE VIEW cii.v_model_usage_daily AS
SELECT date_trunc('day', occurred_at) AS day, endpoint, purpose, model_id,
       sum(request_count) AS requests, sum(prompt_tokens) AS prompt_tokens,
       sum(completion_tokens) AS completion_tokens, sum(input_items) AS embedding_inputs,
       bool_or(tokens_estimated) AS includes_estimates
FROM cii.model_usage_ledger GROUP BY 1, 2, 3, 4;

CREATE VIEW cii.v_corpus_counts AS
SELECT cm.corpus_manifest_id, cm.name, cm.version, cm.status,
       count(*) FILTER (WHERE cd.counted) AS verified_documents,
       count(*) FILTER (WHERE NOT cd.counted) AS excluded_documents,
       count(DISTINCT cd.issuer_id) FILTER (WHERE cd.counted) AS issuers
FROM cii.corpus_manifest cm LEFT JOIN cii.corpus_document cd USING (corpus_manifest_id)
GROUP BY cm.corpus_manifest_id, cm.name, cm.version, cm.status;

-- Retrieval readiness (G §6.5): measured per index built for a corpus manifest; an M6 exit criterion, not a counting rule.
CREATE VIEW cii.v_corpus_retrieval_readiness AS
SELECT im.index_id, im.corpus_manifest_id, im.purpose, im.is_serving_active,
       count(cd.artifact_id) AS verified_documents,
       count(cd.artifact_id) FILTER (WHERE EXISTS (
         SELECT 1 FROM cii.document_chunk c
         JOIN cii.chunk_index_entry e ON e.chunk_id = c.chunk_id AND e.index_id = im.index_id AND e.status = 'upserted'
         WHERE c.source_artifact_id = cd.artifact_id AND c.chunker_id = im.chunker_id AND c.status = 'active'))
         AS retrieval_ready_documents
FROM cii.index_manifest im
JOIN cii.corpus_document cd ON cd.corpus_manifest_id = im.corpus_manifest_id AND cd.counted
GROUP BY im.index_id, im.corpus_manifest_id, im.purpose, im.is_serving_active;
```

### 3.13 Migration `0013_security`

Package 0.9.3 (C-08): executable role and privilege model. Evaluation tables receive **no** privileges here; their
privileges, guard triggers and audit log are installed together by `0014_evaluation_freeze_enforcement` (§3.14).

```sql
-- Package 0.9.3 (C-08): executable role and privilege model (0.9.2 described it in comments only).
-- Roles are created out-of-band by the platform owner (passwords outside git; preflight P-PG-04):
--   cii_migrator  owns every object; NOLOGIN outside migration windows; never used by a running service
--   cii_worker    pipeline worker (ingestion, availability, indexing, GC) — NO write privilege on evaluation tables
--   cii_app       Streamlit UI — no privilege at all on evaluation tables
--   cii_eval      evaluation worker and `cii eval` CLI (added in 0.9.3) — the only role that writes evaluation tables,
--                 and only through the guard triggers of migration 0014
-- No role is a member of another; none has CREATEROLE, BYPASSRLS or SUPERUSER; none may SET session_replication_role.
REVOKE ALL ON SCHEMA cii FROM PUBLIC;
GRANT USAGE ON SCHEMA cii TO cii_worker, cii_app, cii_eval;          -- USAGE only: no role but the owner may CREATE in cii

DO $$
DECLARE
  t text;
  protected  constant text[] := ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack',
                                      'evaluation_freeze','evaluation_run','evaluation_result'];
  app_insert constant text[] := ARRAY['chat_session','query_run','query_step','answer_evidence','calculation_result',
                                      'calculation_input','model_usage_ledger'];
  app_update constant text[] := ARRAY['chat_session','query_run'];
BEGIN
  FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'cii' ORDER BY tablename LOOP
    EXECUTE format('ALTER TABLE cii.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON cii.%I FROM PUBLIC, cii_worker, cii_app, cii_eval', t);
    -- the evaluation role reads everything it needs to run the agent and the baselines
    EXECUTE format('GRANT SELECT ON cii.%I TO cii_eval', t);
    EXECUTE format('CREATE POLICY p_eval_read ON cii.%I FOR SELECT TO cii_eval USING (true)', t);
    IF t = ANY (protected) THEN
      CONTINUE;                                    -- privileges on evaluation tables: migration 0014 only
    END IF;
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON cii.%I TO cii_worker', t);
    EXECUTE format('CREATE POLICY p_worker_all ON cii.%I TO cii_worker USING (true) WITH CHECK (true)', t);
    EXECUTE format('GRANT SELECT ON cii.%I TO cii_app', t);
    EXECUTE format('CREATE POLICY p_app_read ON cii.%I FOR SELECT TO cii_app USING (true)', t);
    IF t = ANY (app_insert) THEN
      EXECUTE format('GRANT INSERT ON cii.%I TO cii_app', t);
      EXECUTE format('CREATE POLICY p_app_insert ON cii.%I FOR INSERT TO cii_app WITH CHECK (true)', t);
    END IF;
    IF t = ANY (app_update) THEN
      EXECUTE format('GRANT UPDATE ON cii.%I TO cii_app', t);
      EXECUTE format('CREATE POLICY p_app_update ON cii.%I FOR UPDATE TO cii_app USING (true) WITH CHECK (true)', t);
    END IF;
  END LOOP;
END $$;

-- cii_app may enqueue user-triggered refresh jobs only (job retry/cancel and review imports stay CLI operations, cii_worker)
GRANT INSERT ON cii.ingestion_job TO cii_app;
CREATE POLICY p_app_enqueue ON cii.ingestion_job FOR INSERT TO cii_app
  WITH CHECK (job_type IN ('availability_refresh', 'submissions_refresh'));

-- cii_eval: its own job lane, events, heartbeat, artifacts of packs/results, and the agent records of evaluation runs
GRANT INSERT, UPDATE ON cii.ingestion_job TO cii_eval;
CREATE POLICY p_eval_jobs ON cii.ingestion_job TO cii_eval USING (job_type = 'eval_run') WITH CHECK (job_type = 'eval_run');
GRANT INSERT ON cii.ingestion_event TO cii_eval;
CREATE POLICY p_eval_events ON cii.ingestion_event FOR INSERT TO cii_eval WITH CHECK (true);
GRANT INSERT, UPDATE ON cii.worker_heartbeat TO cii_eval;
CREATE POLICY p_eval_heartbeat ON cii.worker_heartbeat TO cii_eval USING (true) WITH CHECK (true);
GRANT INSERT, UPDATE ON cii.source_artifact, cii.storage_location TO cii_eval;
CREATE POLICY p_eval_artifacts ON cii.source_artifact TO cii_eval USING (true) WITH CHECK (true);
CREATE POLICY p_eval_storage ON cii.storage_location TO cii_eval USING (true) WITH CHECK (true);
GRANT INSERT ON cii.model_usage_ledger, cii.calculation_result, cii.calculation_input TO cii_eval;
CREATE POLICY p_eval_usage ON cii.model_usage_ledger FOR INSERT TO cii_eval WITH CHECK (true);
CREATE POLICY p_eval_calc ON cii.calculation_result FOR INSERT TO cii_eval WITH CHECK (true);
CREATE POLICY p_eval_calc_in ON cii.calculation_input FOR INSERT TO cii_eval WITH CHECK (true);
GRANT INSERT, UPDATE ON cii.query_run TO cii_eval;
GRANT INSERT ON cii.query_step, cii.answer_evidence TO cii_eval;
CREATE POLICY p_eval_qr ON cii.query_run TO cii_eval USING (eval_run_id IS NOT NULL) WITH CHECK (eval_run_id IS NOT NULL);
-- query_step / answer_evidence write policies for cii_eval are created in 0014 (they need cii.eval_linked_query()).
-- No policies exist for anon / authenticated => no access. Default EXECUTE on functions is revoked per function (0014).
```

### 3.14 Migration `0014_evaluation_freeze_enforcement`

Package 0.9.3 (C-08). The evaluation freeze is enforced **at the database boundary**, independently of application code:

| Protected record | Becomes immutable | Writable by | Rule (trigger) |
|---|---|---|---|
| `evaluation_case` (incl. `is_dev_subset`) | when the first `evaluation_run` **or** `evaluation_freeze` exists (case set and dev/held-out split sealed); verbatim dataset fields immediately | `cii_eval` | `trg_eval_case_guard`: never DELETE; INSERT/UPDATE rejected once sealed (`CIE04`) |
| `evaluation_binding` | row: when `frozen_at` is set; set: when a freeze names its `binding_version` | `cii_eval` | `trg_eval_binding_guard` (`CIE03`); unfrozen drafts may be deleted |
| `gold_annotation` | row: when `status = frozen`; set: when a freeze names its `gold_version` | `cii_eval` | `trg_eval_gold_guard` (`CIE03`); unfrozen drafts may be deleted |
| `evidence_pack` | on insert | `cii_eval` | `trg_eval_pack_guard`: insert-only; held-out packs need a retrieval freeze and its binding version (`CIE01`, `CIE02`) |
| `evaluation_freeze` | on insert | `cii_eval` | `trg_eval_freeze_guard`: insert-only; bindings/golds must be completely frozen; digests and `frozen_at` computed by the database; `dev_run_ids` must be dev-only runs (`CIE01`, `CIE06`) |
| `evaluation_run` | configuration on insert; whole row when status leaves `running` | `cii_eval` | `trg_eval_run_guard`: held-out lock for **every** selection incl. `custom` (`CIE01`); freeze kind, frozen fields, column-backed frozen values and versions must match (`CIE02`); digests re-computed and compared (`CIE05`); never DELETE |
| `evaluation_result` | when its run leaves `running` (then only `grades` may be appended) | `cii_eval` | `trg_eval_result_guard`: case must be in the run's `case_ids` (`CIE06`); never DELETE |
| `query_run` / `query_step` / `answer_evidence` of an evaluation run | when the evaluation run leaves `running` | `cii_eval` (evaluation rows only) | `trg_eval_*_guard` (`CIE03`); RESTRICTIVE RLS hides and blocks evaluation rows for `cii_worker` and `cii_app` |
| `evaluation_audit_log` | always (append-only) | triggers only | `trg_eval_audit_guard` (`CIE03`) |

`cii_worker` and `cii_app` hold **no** INSERT, UPDATE, DELETE or TRUNCATE privilege on any protected table; the worker may only
SELECT `evaluation_run`, `evidence_pack` and `evaluation_freeze` (retention references). TRUNCATE is blocked for every role,
including the owner, by statement triggers. **No exception mechanism exists**: a correction after a freeze is a new
`binding_version`, `gold_version` or freeze (`supersedes_freeze_id`), never an in-place edit (L §3.4). A schema owner or
superuser can still disable triggers (DDL); this is outside every application role, is not available to running services
(`cii_migrator` is NOLOGIN outside migration windows), and is made **non-silent** by the digests: any change to frozen
cases, bindings or golds makes the next run insert fail with `EVAL_FREEZE_TAMPERED` (`CIE05`); changes to runs, results or packs under
disabled triggers are not covered by the digests and rely on the audit log and the exported frozen artifacts (R-31). Rejected attempts roll the
transaction back (no partial write) and are recorded in the PostgreSQL server log with their SQLSTATE; successful writes are
recorded in `evaluation_audit_log` with the login role (`session_user`).

**Ordering, rollback and failure behaviour.** Order 0011 → 0013 → 0014, before the first evaluation run (the migration aborts
if any `evaluation_run` or `evaluation_freeze` row exists, if a CII role is missing, if an application role is privileged, or if
a CII role is a member of another CII role; a non-CII administrative role that is a member of a CII role — on Supabase,
`postgres`, granted by `supabase_admin` — does not abort it (0.9.4, C-14)). Production is forward-only (§6); the development downgrade (`sql/0014_evaluation_freeze_enforcement.down.sql`) is
**fail-closed**: it removes guards and audit only after revoking every write privilege on the protected tables, so a
downgraded database has no unguarded write path. Errors map to `ErrorCode`s (conventions §3.7); `EvaluationRunner`
treats every `CIE0x` as non-retryable (the `eval_run` job fails without retry and the error is shown by `cii eval status`).
Adversarial tests: EV-I-02 (N §3), executed against PostgreSQL 16 in `tests/db/` (evidence in `VALIDATION_REPORT_0.9.3.md`).

```sql
-- Package 0.9.3 (C-08): evaluation freeze enforced at the database boundary.
-- Depends on 0011 (evaluation tables incl. the 0.9.3 columns) and 0013 (roles, RLS, grants). Runs as cii_migrator.
-- Error contract (SQLSTATE -> ErrorCode, conventions §3.7): CIE01 EVAL_HELDOUT_LOCKED, CIE02 EVAL_FREEZE_MISMATCH,
-- CIE03 EVAL_IMMUTABLE, CIE04 EVAL_CASES_SEALED, CIE05 EVAL_FREEZE_TAMPERED, CIE06 EVAL_SELECTION_INVALID.
-- All trigger functions are SECURITY DEFINER (owner cii_migrator) with a fixed search_path and fully qualified names,
-- so their checks do not depend on the caller's privileges or search_path; EXECUTE is revoked from PUBLIC.

-- 0. Preconditions (fail the migration rather than install a partial guard)
DO $$
BEGIN
  IF (SELECT count(*) FROM pg_roles WHERE rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval')) <> 4 THEN
    RAISE EXCEPTION '0014: roles cii_migrator, cii_worker, cii_app, cii_eval must exist (P-PG-04)';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('cii_worker','cii_app','cii_eval')
             AND (rolsuper OR rolbypassrls OR rolcreaterole)) THEN
    RAISE EXCEPTION '0014: application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE';
  END IF;
  -- Package 0.9.4 (C-14): reject a membership only when the granted role AND the member role are both CII roles.
  -- A non-CII administrative role that is a member of a CII role is not rejected: on Supabase, postgres is a member of
  -- the CII roles (granted by supabase_admin), and PostgreSQL >= 16 records such a membership for any non-superuser
  -- CREATEROLE role that creates a role.
  IF EXISTS (SELECT 1 FROM pg_auth_members m
             JOIN pg_roles granted_role ON granted_role.oid = m.roleid
             JOIN pg_roles member_role  ON member_role.oid  = m.member
             WHERE granted_role.rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval')
               AND member_role.rolname  IN ('cii_migrator','cii_worker','cii_app','cii_eval')) THEN
    RAISE EXCEPTION '0014: CII roles must not be members of one another';
  END IF;
  IF EXISTS (SELECT 1 FROM cii.evaluation_run) OR EXISTS (SELECT 1 FROM cii.evaluation_freeze) THEN
    RAISE EXCEPTION '0014: must be applied before the first evaluation run or freeze (M6 entry gate)';
  END IF;
END $$;

-- 1. Append-only audit log of every successful write to a protected table
CREATE TABLE cii.evaluation_audit_log (
  audit_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  logged_at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  txid             bigint NOT NULL DEFAULT txid_current(),
  session_role     text NOT NULL DEFAULT session_user,     -- the login role, even inside SECURITY DEFINER triggers
  table_name       text NOT NULL,
  operation        text NOT NULL CHECK (operation IN ('INSERT','UPDATE','DELETE')),
  row_key          jsonb NOT NULL,
  changed_columns  text[] NOT NULL DEFAULT '{}',
  row_digest       char(64) NOT NULL                       -- sha256 of the new row (old row for DELETE), jsonb text form
);
ALTER TABLE cii.evaluation_audit_log ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON cii.evaluation_audit_log FROM PUBLIC, cii_worker, cii_app, cii_eval;
GRANT SELECT ON cii.evaluation_audit_log TO cii_eval;
CREATE POLICY p_eval_read ON cii.evaluation_audit_log FOR SELECT TO cii_eval USING (true);

-- 2. Digests (computed by the database on both sides of the comparison, so canonicalisation is identical)
CREATE FUNCTION cii.eval_case_set_digest() RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           c.case_id, c.dataset_version, c.category, c.query_text, c.expected_behavior, c.gold_status, c.required_evidence,
           c.errata_version, c.effective_required_evidence, c.expected_policy_outcome, c.scoring_profile,
           c.binding_requirements, c.errata_notes, c.is_dev_subset, c.dataset_sha256)::text,
         E'\n' ORDER BY c.case_id COLLATE "C"), ''), 'UTF8')), 'hex')
  FROM cii.evaluation_case c
$$;
CREATE FUNCTION cii.eval_binding_set_digest(p_version text) RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           b.binding_id, b.case_id, b.corpus_manifest_id, b.issuer_ids, b.filing_ids, b.period_spec, b.rationale,
           b.frozen_at)::text, E'\n' ORDER BY b.case_id COLLATE "C", b.binding_id), ''), 'UTF8')), 'hex')
  FROM cii.evaluation_binding b WHERE b.binding_version = p_version
$$;
CREATE FUNCTION cii.eval_gold_set_digest(p_version text) RETURNS char(64)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT encode(sha256(convert_to(coalesce(string_agg(jsonb_build_array(
           g.gold_id, g.case_id, g.binding_id, g.gold_type, g.claims, g.expected_calculation, g.expected_policy,
           g.annotator, g.reviewer, g.status, g.frozen_at)::text, E'\n' ORDER BY g.case_id COLLATE "C", g.gold_id), ''),
         'UTF8')), 'hex')
  FROM cii.gold_annotation g WHERE g.gold_version = p_version
$$;
CREATE FUNCTION cii.eval_linked_query(p_query_run_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (SELECT 1 FROM cii.query_run q WHERE q.query_run_id = p_query_run_id AND q.eval_run_id IS NOT NULL)
$$;

-- 3. Guard trigger functions
CREATE FUNCTION cii.tg_eval_no_truncate() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  RAISE EXCEPTION 'EVAL_IMMUTABLE: TRUNCATE of cii.% is not allowed', TG_TABLE_NAME USING ERRCODE = 'CIE03';
END $$;

CREATE FUNCTION cii.tg_eval_case_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation_case rows are never deleted (%)', OLD.case_id USING ERRCODE = 'CIE03';
  END IF;
  IF EXISTS (SELECT 1 FROM cii.evaluation_freeze) OR EXISTS (SELECT 1 FROM cii.evaluation_run) THEN
    RAISE EXCEPTION 'EVAL_CASES_SEALED: the case set and the dev/held-out split are sealed once an evaluation run or freeze exists'
      USING ERRCODE = 'CIE04';
  END IF;
  IF TG_OP = 'UPDATE' AND (NEW.case_id, NEW.dataset_version, NEW.category, NEW.query_text, NEW.expected_behavior,
                           NEW.gold_status, NEW.required_evidence, NEW.dataset_sha256)
                IS DISTINCT FROM (OLD.case_id, OLD.dataset_version, OLD.category, OLD.query_text, OLD.expected_behavior,
                           OLD.gold_status, OLD.required_evidence, OLD.dataset_sha256) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: verbatim dataset fields of % cannot change', OLD.case_id USING ERRCODE = 'CIE03';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_binding_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    IF OLD.frozen_at IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: binding % is frozen', OLD.binding_id USING ERRCODE = 'CIE03';
    END IF;
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.binding_version = OLD.binding_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: binding_version % is sealed by a freeze', OLD.binding_version USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') AND EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.binding_version = NEW.binding_version) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: binding_version % is sealed by a freeze', NEW.binding_version USING ERRCODE = 'CIE03';
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_gold_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  IF TG_OP IN ('UPDATE', 'DELETE') THEN
    IF OLD.status = 'frozen' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold % is frozen', OLD.gold_id USING ERRCODE = 'CIE03';
    END IF;
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.gold_version = OLD.gold_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold_version % is sealed by a freeze', OLD.gold_version USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  IF TG_OP IN ('INSERT', 'UPDATE') THEN
    IF EXISTS (SELECT 1 FROM cii.evaluation_freeze f WHERE f.gold_version = NEW.gold_version) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: gold_version % is sealed by a freeze', NEW.gold_version USING ERRCODE = 'CIE03';
    END IF;
    IF NEW.status = 'frozen' THEN
      NEW.frozen_at := coalesce(NEW.frozen_at, now());
    END IF;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_pack_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_dev boolean; v_freeze record; v_bind_version text;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evidence packs are insert-only' USING ERRCODE = 'CIE03';
  END IF;
  SELECT c.is_dev_subset INTO v_dev FROM cii.evaluation_case c WHERE c.case_id = NEW.case_id;
  IF v_dev IS NULL THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown case %', NEW.case_id USING ERRCODE = 'CIE06';
  END IF;
  IF NOT v_dev THEN
    IF NEW.freeze_id IS NULL THEN
      RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: evidence pack for held-out case % requires a retrieval freeze', NEW.case_id
        USING ERRCODE = 'CIE01';
    END IF;
    SELECT f.freeze_kind, f.binding_version INTO v_freeze FROM cii.evaluation_freeze f WHERE f.freeze_id = NEW.freeze_id;
    SELECT b.binding_version INTO v_bind_version FROM cii.evaluation_binding b WHERE b.binding_id = NEW.binding_id;
    IF v_freeze IS NULL OR v_freeze.freeze_kind <> 'retrieval' OR v_bind_version IS DISTINCT FROM v_freeze.binding_version THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: held-out evidence pack must reference a retrieval freeze and its binding_version'
        USING ERRCODE = 'CIE02';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_freeze_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_bad int;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation freezes are insert-only; a change is a new freeze with supersedes_freeze_id'
      USING ERRCODE = 'CIE03';
  END IF;
  LOCK TABLE cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation IN SHARE MODE;  -- no concurrent writer
  IF NOT EXISTS (SELECT 1 FROM cii.evaluation_case)
     OR EXISTS (SELECT 1 FROM cii.evaluation_case c
                WHERE c.dataset_version <> NEW.dataset_version OR c.errata_version <> NEW.errata_version) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: dataset/errata version % / % does not match the loaded cases',
      NEW.dataset_version, NEW.errata_version USING ERRCODE = 'CIE06';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM cii.evaluation_binding b WHERE b.binding_version = NEW.binding_version)
     OR EXISTS (SELECT 1 FROM cii.evaluation_binding b WHERE b.binding_version = NEW.binding_version AND b.frozen_at IS NULL) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: binding_version % is missing or not completely frozen', NEW.binding_version
      USING ERRCODE = 'CIE06';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM cii.gold_annotation g WHERE g.gold_version = NEW.gold_version)
     OR EXISTS (SELECT 1 FROM cii.gold_annotation g WHERE g.gold_version = NEW.gold_version AND g.status <> 'frozen') THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: gold_version % is missing or not completely frozen', NEW.gold_version
      USING ERRCODE = 'CIE06';
  END IF;
  -- the selection evidence of a freeze may come from dev-only runs (R2-01)
  SELECT count(*) INTO v_bad FROM unnest(NEW.dev_run_ids) AS d(id)
   WHERE NOT EXISTS (SELECT 1 FROM cii.evaluation_run r WHERE r.eval_run_id = d.id AND r.status = 'succeeded'
                     AND NOT EXISTS (SELECT 1 FROM cii.evaluation_case c
                                     WHERE c.case_id = ANY (r.case_ids) AND NOT c.is_dev_subset));
  IF v_bad > 0 THEN
    RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: dev_run_ids must reference succeeded runs over dev cases only (% offending)', v_bad
      USING ERRCODE = 'CIE01';
  END IF;
  NEW.case_set_digest    := cii.eval_case_set_digest();
  NEW.binding_set_digest := cii.eval_binding_set_digest(NEW.binding_version);
  NEW.gold_set_digest    := cii.eval_gold_set_digest(NEW.gold_version);
  NEW.frozen_at          := now();
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_run_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
  mutable constant text[] := ARRAY['status','finished_at','summary_metrics','results_artifact_id'];
  n_sel int; n_found int; n_held int; n_dev_all int; n_held_all int; k text; f record;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation runs are never deleted' USING ERRCODE = 'CIE03';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: run % is terminal (%)', OLD.eval_run_id, OLD.status USING ERRCODE = 'CIE03';
    END IF;
    IF (to_jsonb(NEW) - mutable) IS DISTINCT FROM (to_jsonb(OLD) - mutable) THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: only status, finished_at, summary_metrics and results_artifact_id of a running run may change'
        USING ERRCODE = 'CIE03';
    END IF;
    IF NEW.status = 'running' AND NEW.finished_at IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: a running run has no finished_at' USING ERRCODE = 'CIE06';
    END IF;
    IF NEW.status <> 'running' THEN
      NEW.finished_at := now();
    END IF;
    RETURN NEW;
  END IF;

  -- INSERT
  IF NEW.status <> 'running' OR NEW.finished_at IS NOT NULL OR NEW.results_artifact_id IS NOT NULL
     OR NEW.summary_metrics <> '{}'::jsonb THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: a run is inserted as running and without results' USING ERRCODE = 'CIE06';
  END IF;
  LOCK TABLE cii.evaluation_case IN SHARE MODE;
  SELECT count(DISTINCT x) INTO n_sel FROM unnest(NEW.case_ids) AS u(x);
  IF n_sel <> cardinality(NEW.case_ids) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: duplicate case ids in the selection' USING ERRCODE = 'CIE06';
  END IF;
  SELECT count(*), count(*) FILTER (WHERE NOT c.is_dev_subset) INTO n_found, n_held
    FROM cii.evaluation_case c WHERE c.case_id = ANY (NEW.case_ids);
  IF n_found <> n_sel THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: % unknown case id(s)', n_sel - n_found USING ERRCODE = 'CIE06';
  END IF;
  SELECT count(*) FILTER (WHERE c.is_dev_subset), count(*) FILTER (WHERE NOT c.is_dev_subset) INTO n_dev_all, n_held_all
    FROM cii.evaluation_case c;
  IF (NEW.case_selection = 'dev'     AND NOT (n_held = 0 AND n_sel = n_dev_all))
  OR (NEW.case_selection = 'heldout' AND NOT (n_held = n_sel AND n_sel = n_held_all))
  OR (NEW.case_selection = 'all'     AND n_sel <> n_dev_all + n_held_all) THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: case_ids do not match case_selection %', NEW.case_selection USING ERRCODE = 'CIE06';
  END IF;
  IF n_held > 0 AND NEW.freeze_id IS NULL THEN
    RAISE EXCEPTION 'EVAL_HELDOUT_LOCKED: % held-out case(s) selected without an evaluation freeze', n_held
      USING ERRCODE = 'CIE01';
  END IF;
  IF NEW.freeze_id IS NULL THEN
    IF NEW.frozen_fields IS NOT NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: frozen_fields given without freeze_id' USING ERRCODE = 'CIE06';
    END IF;
  ELSE
    SELECT * INTO f FROM cii.evaluation_freeze z WHERE z.freeze_id = NEW.freeze_id;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: unknown freeze %', NEW.freeze_id USING ERRCODE = 'CIE02';
    END IF;
    IF f.freeze_kind <> (CASE NEW.protocol WHEN 'retrieval_experiment' THEN 'retrieval' ELSE NEW.protocol END) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: protocol % cannot run under a % freeze', NEW.protocol, f.freeze_kind
        USING ERRCODE = 'CIE02';
    END IF;
    IF NEW.frozen_fields IS NULL OR NEW.frozen_fields <> f.frozen_config THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: the run''s frozen fields differ from freeze %', f.freeze_id USING ERRCODE = 'CIE02';
    END IF;
    FOREACH k IN ARRAY ARRAY['chunker_id','retriever_mode','prompt_strategy','model_id','index_id'] LOOP
      IF f.frozen_config ? k AND (f.frozen_config ->> k) IS DISTINCT FROM (to_jsonb(NEW) ->> k) THEN
        RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: column % differs from the frozen value', k USING ERRCODE = 'CIE02';
      END IF;
    END LOOP;
    IF (f.frozen_config ? 'prompt_versions' AND f.frozen_config -> 'prompt_versions' IS DISTINCT FROM NEW.prompt_versions)
    OR (f.frozen_config ? 'decoding_config' AND f.frozen_config -> 'decoding_config' IS DISTINCT FROM NEW.decoding_config) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: prompt versions or decoding config differ from the freeze' USING ERRCODE = 'CIE02';
    END IF;
    IF (NEW.dataset_version, NEW.errata_version, NEW.binding_version, NEW.gold_version)
       IS DISTINCT FROM (f.dataset_version, f.errata_version, f.binding_version, f.gold_version) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_MISMATCH: dataset/errata/binding/gold versions differ from freeze %', f.freeze_id
        USING ERRCODE = 'CIE02';
    END IF;
    IF (cii.eval_case_set_digest(), cii.eval_binding_set_digest(f.binding_version), cii.eval_gold_set_digest(f.gold_version))
       IS DISTINCT FROM (f.case_set_digest, f.binding_set_digest, f.gold_set_digest) THEN
      RAISE EXCEPTION 'EVAL_FREEZE_TAMPERED: frozen evaluation data changed since freeze %', f.freeze_id
        USING ERRCODE = 'CIE05';
    END IF;
  END IF;
  NEW.started_at := now();
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_result_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE r record;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation results are never deleted' USING ERRCODE = 'CIE03';
  END IF;
  SELECT x.status, x.case_ids INTO r FROM cii.evaluation_run x WHERE x.eval_run_id = NEW.eval_run_id FOR SHARE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown run %', NEW.eval_run_id USING ERRCODE = 'CIE06';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF r.status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: run % is terminal', NEW.eval_run_id USING ERRCODE = 'CIE03';
    END IF;
    IF NOT (NEW.case_id = ANY (r.case_ids)) THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: case % is not in the selection of run %', NEW.case_id, NEW.eval_run_id
        USING ERRCODE = 'CIE06';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.eval_run_id, NEW.case_id) IS DISTINCT FROM (OLD.eval_run_id, OLD.case_id) THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: result keys cannot change' USING ERRCODE = 'CIE03';
  END IF;
  IF r.status = 'running' THEN
    RETURN NEW;
  END IF;
  IF (to_jsonb(NEW) - 'grades') IS DISTINCT FROM (to_jsonb(OLD) - 'grades') THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: metrics of terminal run % are immutable; only grades may be appended', NEW.eval_run_id
      USING ERRCODE = 'CIE03';
  END IF;
  IF jsonb_array_length(NEW.grades) < jsonb_array_length(OLD.grades)
     OR (SELECT coalesce(jsonb_agg(e ORDER BY i), '[]'::jsonb) FROM jsonb_array_elements(NEW.grades) WITH ORDINALITY AS t(e, i)
         WHERE i <= jsonb_array_length(OLD.grades)) IS DISTINCT FROM OLD.grades THEN
    RAISE EXCEPTION 'EVAL_IMMUTABLE: grades are append-only' USING ERRCODE = 'CIE03';
  END IF;
  RETURN NEW;
END $$;

CREATE FUNCTION cii.tg_eval_linked_query_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_eval uuid; v_status text;
BEGIN
  IF TG_TABLE_NAME = 'query_run' THEN
    IF TG_OP = 'UPDATE' AND NEW.eval_run_id IS DISTINCT FROM OLD.eval_run_id THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: query_run.eval_run_id cannot change' USING ERRCODE = 'CIE03';
    END IF;
    v_eval := CASE WHEN TG_OP = 'DELETE' THEN OLD.eval_run_id ELSE NEW.eval_run_id END;
  ELSE
    SELECT q.eval_run_id INTO v_eval FROM cii.query_run q
     WHERE q.query_run_id = CASE WHEN TG_OP = 'DELETE' THEN OLD.query_run_id ELSE NEW.query_run_id END;
  END IF;
  IF v_eval IS NOT NULL THEN
    SELECT x.status INTO v_status FROM cii.evaluation_run x WHERE x.eval_run_id = v_eval FOR SHARE;
    IF v_status IS NULL THEN
      RAISE EXCEPTION 'EVAL_SELECTION_INVALID: unknown evaluation run %', v_eval USING ERRCODE = 'CIE06';
    END IF;
    IF v_status <> 'running' THEN
      RAISE EXCEPTION 'EVAL_IMMUTABLE: agent records of evaluation run % are immutable once it is terminal', v_eval
        USING ERRCODE = 'CIE03';
    END IF;
  END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

CREATE FUNCTION cii.tg_eval_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE n jsonb; o jsonb; k jsonb; cols text[] := '{}';
BEGIN
  n := CASE WHEN TG_OP = 'DELETE' THEN NULL ELSE to_jsonb(NEW) END;
  o := CASE WHEN TG_OP = 'INSERT' THEN NULL ELSE to_jsonb(OLD) END;
  SELECT jsonb_object_agg(a.attname, coalesce(n, o) -> a.attname) INTO k
    FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)
   WHERE i.indrelid = TG_RELID AND i.indisprimary;
  IF TG_OP = 'UPDATE' THEN
    cols := ARRAY(SELECT e.key FROM jsonb_each(n) e WHERE e.value IS DISTINCT FROM o -> e.key ORDER BY e.key);
  END IF;
  INSERT INTO cii.evaluation_audit_log (table_name, operation, row_key, changed_columns, row_digest)
  VALUES (TG_TABLE_NAME, TG_OP, k, cols, encode(sha256(convert_to(coalesce(n, o)::text, 'UTF8')), 'hex'));
  RETURN NULL;
END $$;

CREATE FUNCTION cii.tg_eval_audit_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
  RAISE EXCEPTION 'EVAL_IMMUTABLE: evaluation_audit_log is append-only' USING ERRCODE = 'CIE03';
END $$;

-- 4. Triggers (BEFORE row guards; AFTER row audit; BEFORE TRUNCATE statement guards)
CREATE TRIGGER trg_eval_case_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_case    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_case_guard();
CREATE TRIGGER trg_eval_binding_guard BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_binding FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_binding_guard();
CREATE TRIGGER trg_eval_gold_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.gold_annotation    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_gold_guard();
CREATE TRIGGER trg_eval_pack_guard    BEFORE INSERT OR UPDATE OR DELETE ON cii.evidence_pack      FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_pack_guard();
CREATE TRIGGER trg_eval_freeze_guard  BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_freeze  FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_freeze_guard();
CREATE TRIGGER trg_eval_run_guard     BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_run     FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_run_guard();
CREATE TRIGGER trg_eval_result_guard  BEFORE INSERT OR UPDATE OR DELETE ON cii.evaluation_result  FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_result_guard();
CREATE TRIGGER trg_eval_qr_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.query_run          FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_qs_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.query_step         FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_ae_guard      BEFORE INSERT OR UPDATE OR DELETE ON cii.answer_evidence    FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_linked_query_guard();
CREATE TRIGGER trg_eval_audit_guard   BEFORE UPDATE OR DELETE ON cii.evaluation_audit_log FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_audit_guard();
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze',
                           'evaluation_run','evaluation_result'] LOOP
    EXECUTE format('CREATE TRIGGER trg_eval_audit AFTER INSERT OR UPDATE OR DELETE ON cii.%I FOR EACH ROW EXECUTE FUNCTION cii.tg_eval_audit()', t);
    EXECUTE format('CREATE TRIGGER trg_eval_no_truncate BEFORE TRUNCATE ON cii.%I FOR EACH STATEMENT EXECUTE FUNCTION cii.tg_eval_no_truncate()', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['query_run','query_step','answer_evidence','evaluation_audit_log'] LOOP
    EXECUTE format('CREATE TRIGGER trg_eval_no_truncate BEFORE TRUNCATE ON cii.%I FOR EACH STATEMENT EXECUTE FUNCTION cii.tg_eval_no_truncate()', t);
  END LOOP;
END $$;

-- 5. Privileges on protected tables (re-asserted here so that 0014 is closed even if 0013 is later edited)
REVOKE ALL ON cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation, cii.evidence_pack, cii.evaluation_freeze,
              cii.evaluation_run, cii.evaluation_result FROM PUBLIC, cii_worker, cii_app, cii_eval;
GRANT SELECT, INSERT, UPDATE ON cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation, cii.evidence_pack,
              cii.evaluation_freeze, cii.evaluation_run, cii.evaluation_result TO cii_eval;
GRANT DELETE ON cii.evaluation_binding, cii.gold_annotation TO cii_eval;           -- drafts only (guard triggers)
GRANT SELECT ON cii.evaluation_run, cii.evidence_pack, cii.evaluation_freeze TO cii_worker;   -- retention_gc references
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze',
                           'evaluation_run','evaluation_result'] LOOP
    EXECUTE format('CREATE POLICY p_eval_write ON cii.%I TO cii_eval USING (true) WITH CHECK (true)', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['evaluation_run','evidence_pack','evaluation_freeze'] LOOP
    EXECUTE format('CREATE POLICY p_worker_read ON cii.%I FOR SELECT TO cii_worker USING (true)', t);
  END LOOP;
END $$;

-- 6. Agent records of evaluation runs: invisible and unwritable for cii_worker / cii_app (RESTRICTIVE policies are
--    AND-ed with the permissive p_worker_all / p_app_* policies of 0013); cii_eval writes only evaluation-linked rows.
CREATE POLICY p_no_eval_rows ON cii.query_run AS RESTRICTIVE TO cii_worker, cii_app
  USING (eval_run_id IS NULL) WITH CHECK (eval_run_id IS NULL);
CREATE POLICY p_no_eval_rows ON cii.query_step AS RESTRICTIVE TO cii_worker, cii_app
  USING (NOT cii.eval_linked_query(query_run_id)) WITH CHECK (NOT cii.eval_linked_query(query_run_id));
CREATE POLICY p_no_eval_rows ON cii.answer_evidence AS RESTRICTIVE TO cii_worker, cii_app
  USING (NOT cii.eval_linked_query(query_run_id)) WITH CHECK (NOT cii.eval_linked_query(query_run_id));
CREATE POLICY p_eval_qs ON cii.query_step FOR INSERT TO cii_eval WITH CHECK (cii.eval_linked_query(query_run_id));
CREATE POLICY p_eval_ae ON cii.answer_evidence FOR INSERT TO cii_eval WITH CHECK (cii.eval_linked_query(query_run_id));

-- 7. Functions: no direct EXECUTE for anyone but the owner (policies call eval_linked_query as the policy owner context)
REVOKE ALL ON FUNCTION cii.eval_case_set_digest(), cii.eval_binding_set_digest(text), cii.eval_gold_set_digest(text),
  cii.tg_eval_no_truncate(), cii.tg_eval_case_guard(), cii.tg_eval_binding_guard(), cii.tg_eval_gold_guard(),
  cii.tg_eval_pack_guard(), cii.tg_eval_freeze_guard(), cii.tg_eval_run_guard(), cii.tg_eval_result_guard(),
  cii.tg_eval_linked_query_guard(), cii.tg_eval_audit(), cii.tg_eval_audit_guard() FROM PUBLIC;
REVOKE ALL ON FUNCTION cii.eval_linked_query(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cii.eval_linked_query(uuid) TO cii_worker, cii_app, cii_eval;   -- needed inside RLS policies
```

Development downgrade (never run in production; fail-closed — write privileges are revoked **before** any guard is removed):

```sql
-- DOWNGRADE 0014_evaluation_freeze_enforcement (development only)
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON cii.evaluation_case, cii.evaluation_binding, cii.gold_annotation,
  cii.evidence_pack, cii.evaluation_freeze, cii.evaluation_run, cii.evaluation_result FROM cii_eval, cii_worker, cii_app, PUBLIC;
REVOKE INSERT, UPDATE ON cii.query_run FROM cii_eval;
REVOKE INSERT ON cii.query_step, cii.answer_evidence FROM cii_eval;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['evaluation_case','evaluation_binding','gold_annotation','evidence_pack','evaluation_freeze',
                           'evaluation_run','evaluation_result'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS p_eval_write ON cii.%I', t);
    EXECUTE format('DROP TRIGGER IF EXISTS trg_eval_audit ON cii.%I', t);
    EXECUTE format('DROP TRIGGER IF EXISTS trg_eval_no_truncate ON cii.%I', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['evaluation_run','evidence_pack','evaluation_freeze'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS p_worker_read ON cii.%I', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['query_run','query_step','answer_evidence'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS trg_eval_no_truncate ON cii.%I', t);
  END LOOP;
END $$;
DROP POLICY IF EXISTS p_no_eval_rows ON cii.query_run;
DROP POLICY IF EXISTS p_no_eval_rows ON cii.query_step;
DROP POLICY IF EXISTS p_no_eval_rows ON cii.answer_evidence;
DROP POLICY IF EXISTS p_eval_qs ON cii.query_step;
DROP POLICY IF EXISTS p_eval_ae ON cii.answer_evidence;
DROP TRIGGER IF EXISTS trg_eval_case_guard ON cii.evaluation_case;
DROP TRIGGER IF EXISTS trg_eval_binding_guard ON cii.evaluation_binding;
DROP TRIGGER IF EXISTS trg_eval_gold_guard ON cii.gold_annotation;
DROP TRIGGER IF EXISTS trg_eval_pack_guard ON cii.evidence_pack;
DROP TRIGGER IF EXISTS trg_eval_freeze_guard ON cii.evaluation_freeze;
DROP TRIGGER IF EXISTS trg_eval_run_guard ON cii.evaluation_run;
DROP TRIGGER IF EXISTS trg_eval_result_guard ON cii.evaluation_result;
DROP TRIGGER IF EXISTS trg_eval_qr_guard ON cii.query_run;
DROP TRIGGER IF EXISTS trg_eval_qs_guard ON cii.query_step;
DROP TRIGGER IF EXISTS trg_eval_ae_guard ON cii.answer_evidence;
DROP TABLE IF EXISTS cii.evaluation_audit_log;
DROP FUNCTION IF EXISTS cii.tg_eval_no_truncate(), cii.tg_eval_case_guard(), cii.tg_eval_binding_guard(),
  cii.tg_eval_gold_guard(), cii.tg_eval_pack_guard(), cii.tg_eval_freeze_guard(), cii.tg_eval_run_guard(),
  cii.tg_eval_result_guard(), cii.tg_eval_linked_query_guard(), cii.tg_eval_audit(), cii.tg_eval_audit_guard(),
  cii.eval_case_set_digest(), cii.eval_binding_set_digest(text), cii.eval_gold_set_digest(text), cii.eval_linked_query(uuid);
-- Result: cii_eval keeps SELECT only; no application role can write any evaluation table until 0014 is re-applied.
```

---

## 4. Status enumerations used in the schema

All status and category columns are enumerated in `00_CONVENTIONS_AND_GLOSSARY.md` §3 (including §3.6b for the run, session, observation, request and evaluation enumerations). The most frequently used status columns are:

| Column | Allowed values |
|---|---|
| `ingestion_job.status` | queued, running, succeeded, failed, dead_letter, cancelled |
| `filing.{fetch,parse,validate,index}_status` | not_requested, pending, running, succeeded, failed, skipped |
| `filing.last_successful_stage` | none, fetch, parse, validate, index |
| `filing.sec_presence` | listed, not_listed_in_latest_submissions, removed_confirmed |
| `filing.archive_cik_status` | unresolved, verified, failed |
| `filing_issuer.evidence` | submissions, header, submissions_and_header |
| `late_filing_notice.representation_status` | not_assessed, both_marked, group_marked, partial, neither, undetermined, contradictory, manual_both_made, manual_not_both_made |
| `late_filing_notice.part2_layout` | per_statement, single_box, unrecognized, scope_not_found |
| `evaluation_audit_log.operation` | INSERT, UPDATE, DELETE |
| `evaluation_freeze.freeze_kind` | retrieval, prompt_baseline, agent |
| `source_artifact.status` | registered, stored, verified, failed, quarantined, superseded, deleted |
| `storage_location.status` | active, missing, deleted |
| `availability_run.run_status` | succeeded, failed |
| `index_manifest.status` | building, ready, failed, retired |
| `chunk_index_entry.status` | pending, embedded, upserted, failed, deleted |
| `corpus_manifest.status` | draft, ingesting, frozen, retired |
| `query_run.status` | running, completed, abstained, refused, needs_clarification, failed, timed_out, budget_exhausted |
| `gold_annotation.status` | draft, reviewed, frozen |
| `evaluation_run.status` | running, succeeded, failed, partial |

---

## 5. JSONB and array usage justification

### 5.1 JSONB rule

JSONB is used only for (a) audit snapshots of variable-shape inputs, (b) configuration captured at run time, (c) measurement bundles that are displayed but not joined, or (d) structured documents validated by a versioned Pydantic model. Anything that must be joined, uniquely constrained or referenced by a foreign key is a column or a table.

| Column | Category | Validating model | Why not columns |
|---|---|---|---|
| `ingestion_job.payload`, `last_error` | d | `JobPayload` per job type, `ErrorPayload` | Shape varies by job type. |
| `ingestion_event.details` | a | — | Free-form diagnostics. |
| `integration_preflight_run.results`, `capabilities` | c | `PreflightReport`, `CapabilityFlags` | Check set evolves with the preflight spec. |
| `discovery_run.discovery_config`, `source_metadata`, `counts` | b, c | `DiscoveryConfig`, `DiscoveryCounts` | Run configuration snapshot. |
| `issuer_eligibility_decision.rule_trace`, `evidence` | a, d | `RuleTrace`, `EvidenceRef` | Audit record of a rule evaluation. |
| `issuer_relationship.evidence` | a | `EvidenceRef` | Audit record. |
| `availability_run.expected_coverage_detail`, `download_tests`, `core_concept_coverage` | c | `ExpectedCoverage`, `DownloadTest`, `ConceptCoverage` | Measurement bundles displayed as details. |
| `filing.processing_versions` | b | `ProcessingVersions` | Small, variable set of producer versions. |
| `filing.archive_resolution_attempts` | a | `ArchiveProbe` | Audit list of candidate probes (1–3 per filing). |
| `filing.archive_candidates` | a | `ArchiveCandidatePlan` | Provenance of the selection (C-07); read with the filing only. |
| `late_filing_notice.representation_detail` | a | `RepresentationCheck` | Per-statement parser evidence (two entries); never joined. |
| `evaluation_run.frozen_fields` | b | `FrozenConfig` per kind | Compared by jsonb equality with `evaluation_freeze.frozen_config` in the guard trigger (C-08). |
| `evaluation_audit_log.row_key` | a | — | Primary key of the audited row (shape depends on the table). |
| `late_filing_notice.representation_evidence` | a | `NtRepresentationEvidence` | Audit excerpt and offsets of the Part II check. |
| `evaluation_freeze.frozen_config` | b | `FrozenConfig` per kind | Configuration snapshot whose hash locks held-out runs. |
| `chunker_config.params` | b | `ChunkerParams` per strategy | Strategy-specific parameters. |
| `document_chunk.locator` | d | `Locator` | Read with the chunk only; never filtered in SQL (filters run in Qdrant). |
| `financial_fact.dimensions` | d | `Dimensions` | Arbitrary axis/member pairs; identity carried by `dims_hash`. |
| `calculation_result.warnings`, `trace` | a, d | `DataWarning`, `CalculationTrace` | Full reproducibility record. |
| `corpus_manifest.selection_rules`, `counts_breakdown` | b, c | `CorpusSelectionRules`, `CorpusCounts` | Configuration and report. |
| `index_manifest.lexical_config` | b | `LexicalConfig` | Mode-specific settings. |
| `chat_session.filters`, `query_run.filters` | b | `QueryFilters` | UI filter state. |
| `query_run.plan`, `critic_report`, `token_usage`, `warnings`, `error`, `prompt_versions` | d | `Plan`, `CriticReport`, `TokenUsage`, `DataWarning`, `ErrorPayload` | Structured run record. |
| `query_step.tool_calls` | d | `ToolCallRecord` | Small list per step. |
| `answer_evidence.locator`, `retrieval_scores` | d | `Locator`, `RetrievalScores` | Displayed with the citation. |
| Evaluation JSONB columns | c, d | `Claim`, `ExpectedCalculation`, metric models | Scoring payloads. |

### 5.2 UUID arrays

`chat_session.selected_issuer_ids`, `query_run.scope_issuer_ids`, `evaluation_binding.issuer_ids/filing_ids` are **scope snapshots**: they record what was in scope at a moment and are never used for joins in application code. Integrity is enforced by the service on write (every ID must exist and be selectable) and checked by a nightly consistency query. Lineage relationships that matter (citations, inputs, corpus membership) always use foreign keys.

---

## 6. Migration ordering

| Order | Migration | Depends on | Notes |
|---|---|---|---|
| 0001 | `schema_and_roles` | — | Schema; roles created out-of-band per environment. |
| 0002 | `platform` | 0001 | Jobs, events, request log, preflight, usage ledger, heartbeat. |
| 0003 | `catalogue` | 0002 | Reference codes, discovery, issuer + observations, decisions, relationships. Loads `ref_edgar_location_code` snapshot. |
| 0004 | `registry` | 0003 | Filings (with archive-CIK columns), filing_issuer, artifacts, storage, filing_header_filer; adds deferred FKs to 0002/0003 tables and `filing.archive_header_artifact_id`. |
| 0005 | `availability` | 0004 | Availability runs and `late_filing_notice`; needs artifacts for snapshot references. |
| 0006 | `documents` | 0004 | Chunker configs (seed C1–C3 rows), sections, chunks. |
| 0007 | `facts_and_finance` | 0004 | Facts, calculations, inputs. |
| 0008 | `corpus` | 0004 | Manifests and counted documents. |
| 0009 | `indexing` | 0006, 0008 | Index manifests and chunk entries. |
| 0010 | `sessions_and_agent` | 0007, 0009 | Sessions, query runs, steps, evidence. |
| 0011 | `evaluation` | 0008, 0009, 0010 | Cases, bindings, golds, packs, freezes, runs, results; FKs back to `query_run` and ledger. |
| 0012 | `views` | 0005–0011 | Read models. |
| 0013 | `security` | all | Executable role model (0.9.3): RLS on every table, policies and grants for `cii_worker`, `cii_app`, `cii_eval`; no privilege on evaluation tables. |
| 0014 | `evaluation_freeze_enforcement` | 0011, 0013 | C-08: guard and audit triggers, digests, `evaluation_audit_log`, evaluation-table privileges for `cii_eval` only, RESTRICTIVE policies on evaluation agent records. Applied before the first evaluation run (aborts otherwise); fail-closed development downgrade (§3.14). |

Rules: migrations are forward-only in production; every migration has a tested downgrade for development; no data migrations mixed with DDL except reference-data seeds (location codes, chunker configs); destructive changes require a new ADR.

---

## 7. Data retention and deletion rules

| Data | Rule | Mechanism |
|---|---|---|
| Original SEC documents and filing headers (`permanent_source`) | Kept for the life of the project. Never modified. Deleted only by an explicit, logged purge command for issuers that are `excluded` **and** not referenced by any frozen corpus, evaluation run or current filing. | `cii storage purge --issuer … --confirm` → `artifact.status = deleted`, `storage_location.status = deleted`, blob removed only when no other active location references the key. |
| API JSON snapshots (`submissions_json`, `submissions_page_json`, `companyfacts_json`; stored with retention class `operational_log`) — X-01 | Kept while referenced by `issuer.latest_submissions_artifact_id`, `financial_fact.source_artifact_id` / `first_source_artifact_id`, an `availability_run` that is retained (below), a frozen corpus manifest or an evaluation run; unreferenced snapshots are deleted 30 days after retrieval. Rows stay with `status = deleted` (foreign keys remain valid). | `retention_gc`. |
| Derived artifacts (`rebuildable_derived`) | Versions referenced by the serving index, a frozen corpus or an evaluation run are kept; other superseded versions are deleted 14 days after supersession. | `retention_gc` job (daily). |
| `ephemeral_cache` (bulk ZIP, staging files) | Deleted at the end of the job; staging directory swept daily. | Job cleanup + GC. |
| Sections/chunks rows | Superseded rows kept while referenced by a frozen manifest, evaluation evidence or answer evidence within retention; otherwise deleted with their chunk-set artifact. | `retention_gc`. |
| Qdrant collections | Serving index + previous serving index kept for rollback; experiment collections deleted after the M6 report is frozen (manifest rows retained with `status = retired`). | `cii index retire`. |
| `sec_request_log` | 30 days. | `retention_gc`. |
| `ingestion_event` | 90 days; for corpus filings, a summary event per stage is retained. | `retention_gc`. |
| `ingestion_job` (terminal) | 90 days. | `retention_gc`. |
| `model_usage_ledger` | 180 days (daily view exported to reports before deletion). | `retention_gc`. |
| UI `chat_session`, `query_run`, `query_step`, `answer_evidence` | 30 days after last activity (D-24): rows deleted; aggregated metrics retained. | `retention_gc`. |
| Evaluation runs, results, bindings, golds, packs | Until project close; exported to `reports/` and object storage as frozen artifacts. | Manual archive. |
| Facts, calculations, decisions, observations, availability runs, header filers, late-filing notices | Permanent (small, audit-relevant). `availability_run` rows older than 180 days may be pruned except the latest per issuer. | Optional GC. |
| Evaluation freezes | Until project close (`evaluation_frozen`); never edited — a change is a new freeze with `supersedes_freeze_id` (enforced by `trg_eval_freeze_guard`). | Manual archive. |
| `evaluation_audit_log` | Until project close; append-only (UPDATE, DELETE and TRUNCATE rejected for every role). | Manual archive with the evaluation tables. |
| Langfuse traces | Per Langfuse plan (Hobby: 30-day data access **[C]**, E-27) — no secrets or raw personal data are ever sent. | Vendor retention. |

Deletion never cascades from an issuer: issuers are never deleted (CIK continuity).
