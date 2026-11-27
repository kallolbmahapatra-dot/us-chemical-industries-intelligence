-- GENERATED from E_DATA_MODEL.md §3.10 by tools/extract_sql.py — do not edit; edit E instead.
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
