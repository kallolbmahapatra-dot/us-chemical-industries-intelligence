-- CII migration 0017_read_model_view_privileges. ADDITIVE; owned by the implementation (not part of the sealed v0.9.3
-- package). Closes a gap in migration 0013: its privilege loop iterates pg_tables only, so no service role can read
-- the read-model views of migration 0012 (cii_app received "permission denied" on cii.v_catalogue).
--
-- 1. Every view runs with the privileges and row-level security of the CALLER (security_invoker, PostgreSQL 15+),
--    not of its owner cii_migrator. A view therefore never widens what a role may see: each role reads through a
--    view exactly the rows its table privileges and 0013 policies already allow.
-- 2. SELECT is granted per view to the roles that need it, and to no one else (PUBLIC, anon and authenticated
--    receive nothing):
--      catalogue, availability and filing lineage  -> cii_app, cii_worker, cii_eval   (UI read model, F 2.10)
--      review queue and model usage                -> cii_worker, cii_eval            (operator CLI only)
--      corpus counts and retrieval readiness       -> cii_worker, cii_eval            (indexing and evaluation)
ALTER VIEW cii.v_issuer_availability_current SET (security_invoker = true);
ALTER VIEW cii.v_catalogue SET (security_invoker = true);
ALTER VIEW cii.v_review_queue SET (security_invoker = true);
ALTER VIEW cii.v_filing_lineage SET (security_invoker = true);
ALTER VIEW cii.v_model_usage_daily SET (security_invoker = true);
ALTER VIEW cii.v_corpus_counts SET (security_invoker = true);
ALTER VIEW cii.v_corpus_retrieval_readiness SET (security_invoker = true);

REVOKE ALL ON cii.v_issuer_availability_current, cii.v_catalogue, cii.v_review_queue, cii.v_filing_lineage,
              cii.v_model_usage_daily, cii.v_corpus_counts, cii.v_corpus_retrieval_readiness FROM PUBLIC;

GRANT SELECT ON cii.v_issuer_availability_current, cii.v_catalogue, cii.v_filing_lineage
  TO cii_app, cii_worker, cii_eval;
GRANT SELECT ON cii.v_review_queue, cii.v_model_usage_daily, cii.v_corpus_counts, cii.v_corpus_retrieval_readiness
  TO cii_worker, cii_eval;
