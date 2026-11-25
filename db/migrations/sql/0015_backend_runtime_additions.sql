-- CII migration 0015_backend_runtime_additions. ADDITIVE to the sealed v0.9.3 schema: migrations 0001-0014 are the
-- byte-identical sealed DDL (architecture-design/v0.9.3/sql) and are not edited by this file.
-- Sources: ADR-0017 D-01 (anonymous public access with explicit data-handling acceptance); ADR-0017 D-02 and AMB-08 D06
-- (dense units derive from canonical chunks; design defaults approved, numeric and physical gates open); Qdrant collection
-- specification v2.0.0 section 7 (index-generation identity). Runs as cii_migrator after 0014.
-- Applying this migration to a live database needs separate owner authorization (ADR-0017, authority and release gates).

-- 1. Anonymous sessions (ADR-0017 D-01): which visitor advisory / data-handling notice version was accepted, and when.
--    user_ref stays 'anon:<hmac>' (E 3.10): CII stores no raw identity, token or network address in this table.
ALTER TABLE cii.chat_session
  ADD COLUMN advisory_version     text,
  ADD COLUMN advisory_accepted_at timestamptz,
  ADD COLUMN expires_at           timestamptz,
  ADD CONSTRAINT ck_session_advisory_pair CHECK ((advisory_version IS NULL) = (advisory_accepted_at IS NULL));
-- open_session(user_ref) is create-or-resume: at most one active session per visitor reference.
CREATE UNIQUE INDEX ux_chat_session_active_user ON cii.chat_session (user_ref) WHERE status = 'active';

-- 2. Dense units (AMB-08 D06, proposed): one plan per canonical chunk and planner version, and its derived units.
--    Canonical chunks stay the citation and evaluation units; a chunk is dense-ready only when every unit of a
--    'planned' plan has a validated vector (no partial readiness). An over-limit chunk is recorded with a reason
--    code instead of being truncated. The reason catalogue is a proposal until the D06 gates close.
CREATE TABLE cii.dense_unit_plan (
  chunk_id            uuid NOT NULL REFERENCES cii.document_chunk(chunk_id),
  planner_version     text NOT NULL,            -- immutable identity domain, e.g. 'dense_unit_planner_v1'
  serializer_version  text NOT NULL,
  tokenizer_id        text,                     -- '{artifact}@{revision}#{sha256}' of the pinned tokenizer; NULL if unavailable
  token_budget        integer CHECK (token_budget IS NULL OR token_budget > 0),   -- owner-approved budget; never a default
  status              text NOT NULL CHECK (status IN ('planned','unprocessable')),
  reason              text NOT NULL CHECK (reason IN ('ok','token_budget_not_approved','tokenizer_unavailable',
                        'over_limit_no_safe_split','over_limit_table_row','empty_input')),
  unit_count          integer NOT NULL CHECK (unit_count >= 0),
  planned_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, planner_version),
  CONSTRAINT ck_dense_plan_reason CHECK ((status = 'planned') = (reason = 'ok')),
  CONSTRAINT ck_dense_plan_units  CHECK ((status = 'planned') = (unit_count > 0)),
  CONSTRAINT ck_dense_plan_inputs CHECK (status <> 'planned' OR (tokenizer_id IS NOT NULL AND token_budget IS NOT NULL))
);

CREATE TABLE cii.dense_unit (
  dense_unit_id    uuid PRIMARY KEY,            -- uuid5(NS_CII,'dense_unit:'||chunk_id||':'||planner_version||':'||ordinal)
  chunk_id         uuid NOT NULL,
  planner_version  text NOT NULL,
  ordinal          integer NOT NULL CHECK (ordinal >= 0),          -- zero-based, deterministic boundary order
  span_start       integer NOT NULL CHECK (span_start >= 0),       -- half-open offsets into the canonical chunk text
  span_end         integer NOT NULL,
  input_sha256     char(64) NOT NULL CHECK (input_sha256 ~ '^[0-9a-f]{64}$'),  -- of the exact serialized model input
  token_count      integer NOT NULL CHECK (token_count > 0),       -- measured with the pinned tokenizer
  CHECK (span_end > span_start),
  UNIQUE (chunk_id, planner_version, ordinal),
  FOREIGN KEY (chunk_id, planner_version) REFERENCES cii.dense_unit_plan(chunk_id, planner_version) ON DELETE CASCADE
);
CREATE INDEX ix_dense_plan_status ON cii.dense_unit_plan (planner_version, status);

-- 3. Index-generation identity (v2.0.0 section 7): embedding provider, exact model id, preprocessing version, pinned
--    tokenizer, serializer and dense-unit planner versions, physical layout and generation. Vectors of different
--    model or preprocessing generations are never mixed; a change needs a new index generation.
ALTER TABLE cii.index_manifest
  ADD COLUMN dense_config jsonb NOT NULL DEFAULT '{}'::jsonb;

-- 4. Row-level security and privileges for the new tables: the same model as 0013 (worker read/write, UI read-only,
--    evaluation read-only). No policy exists for any other role, so there is no other access.
DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['dense_unit_plan','dense_unit'] LOOP
    EXECUTE format('ALTER TABLE cii.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON cii.%I FROM PUBLIC, cii_worker, cii_app, cii_eval', t);
    EXECUTE format('GRANT SELECT ON cii.%I TO cii_eval', t);
    EXECUTE format('CREATE POLICY p_eval_read ON cii.%I FOR SELECT TO cii_eval USING (true)', t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON cii.%I TO cii_worker', t);
    EXECUTE format('CREATE POLICY p_worker_all ON cii.%I TO cii_worker USING (true) WITH CHECK (true)', t);
    EXECUTE format('GRANT SELECT ON cii.%I TO cii_app', t);
    EXECUTE format('CREATE POLICY p_app_read ON cii.%I FOR SELECT TO cii_app USING (true)', t);
  END LOOP;
END $$;
