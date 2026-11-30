-- GENERATED from E_DATA_MODEL.md §3.14 by tools/extract_sql.py — do not edit; edit E instead.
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
