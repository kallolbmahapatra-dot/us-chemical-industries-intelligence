-- GENERATED from E_DATA_MODEL.md §3.2 by tools/extract_sql.py — do not edit; edit E instead.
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
