-- CII migration 0019_visitor_retention_protection. ADDITIVE; owned by the implementation (not part of the sealed
-- v0.9.3 package). Supports ADR-0020 (three-day visitor-history retention).
--
-- The retention job runs as cii_worker. Two records that must stop a deletion are invisible to that role:
--   * evaluation-linked query runs: hidden by the RESTRICTIVE policy p_no_eval_rows of migration 0014;
--   * evaluation_result rows: cii_worker has no privilege on cii.evaluation_result (0013/0014).
-- Deleting a chat_session fires ON DELETE SET NULL on every query_run that references it. Referential actions
-- bypass row-level security, so without this check the job would rewrite (or, for a terminal evaluation run, fail
-- on) evaluation records it cannot see; and a UI run referenced by evaluation_result would fail every batch.
-- A UI run referenced by cii.model_usage_ledger is protected as well: deleting it would set the ledger row's
-- query_run_id to NULL (ON DELETE SET NULL, 0010), and ADR-0020 leaves the model usage ledger unchanged.
--
-- The function answers one yes/no question for one session id and returns nothing else. It runs with its owner's
-- (cii_migrator) rights, like cii.eval_linked_query of 0014, and is executable by cii_worker only. The guard at the
-- end refuses the migration unless the function's owner also owns the tables it reads: an owner subject to their
-- row-level security would see fewer rows and answer "not protected" when the answer is "protected".
CREATE FUNCTION cii.visitor_retention_session_protected(p_session_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1
      FROM cii.query_run q
     WHERE q.session_id = p_session_id
       AND (q.origin <> 'ui'
            OR q.eval_run_id IS NOT NULL
            OR EXISTS (SELECT 1 FROM cii.evaluation_result r WHERE r.query_run_id = q.query_run_id)
            OR EXISTS (SELECT 1 FROM cii.model_usage_ledger u WHERE u.query_run_id = q.query_run_id))
  )
$$;
REVOKE ALL ON FUNCTION cii.visitor_retention_session_protected(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cii.visitor_retention_session_protected(uuid) TO cii_worker;
DO $$
DECLARE
  fn_owner oid := (SELECT proowner FROM pg_catalog.pg_proc
                    WHERE oid = 'cii.visitor_retention_session_protected(uuid)'::pg_catalog.regprocedure);
BEGIN
  IF EXISTS (SELECT 1 FROM pg_catalog.pg_class c
              WHERE c.oid IN ('cii.query_run'::pg_catalog.regclass, 'cii.evaluation_result'::pg_catalog.regclass,
                              'cii.model_usage_ledger'::pg_catalog.regclass)
                AND (c.relowner <> fn_owner OR c.relforcerowsecurity)) THEN
    RAISE EXCEPTION '0019: cii.visitor_retention_session_protected must be owned by the owner of the tables it reads';
  END IF;
END
$$;
