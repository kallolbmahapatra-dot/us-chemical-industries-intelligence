-- GENERATED from E_DATA_MODEL.md §3.13 by tools/extract_sql.py — do not edit; edit E instead.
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
