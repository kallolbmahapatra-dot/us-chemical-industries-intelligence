-- CII migration 0019_visitor_retention_protection. ADDITIVE; owned by the implementation (not part of the sealed
-- v0.9.3 package). Supports ADR-0020 (three-day visitor-history retention).
--
-- The retention job runs as cii_worker. Two records that must stop a deletion are invisible to that role:
--   * evaluation-linked query runs: hidden by the RESTRICTIVE policy p_no_eval_rows of migration 0014;
--   * evaluation_result rows: cii_worker has no privilege on cii.evaluation_result (0013/0014).
-- Deleting a chat_session fires ON DELETE SET NULL on every query_run that references it. Referential actions
-- bypass row-level security, so without this check the job would rewrite (or, for a terminal evaluation run, fail
-- on) evaluation records it cannot see; and a UI run referenced by evaluation_result would fail every batch.
--
-- The function answers one yes/no question for one session id and returns nothing else. It runs with its owner's
-- (cii_migrator) rights, like cii.eval_linked_query of 0014, and is executable by cii_worker only.
CREATE FUNCTION cii.visitor_retention_session_protected(p_session_id uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1
      FROM cii.query_run q
     WHERE q.session_id = p_session_id
       AND (q.origin <> 'ui'
            OR q.eval_run_id IS NOT NULL
            OR EXISTS (SELECT 1 FROM cii.evaluation_result r WHERE r.query_run_id = q.query_run_id))
  )
$$;
REVOKE ALL ON FUNCTION cii.visitor_retention_session_protected(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cii.visitor_retention_session_protected(uuid) TO cii_worker;
