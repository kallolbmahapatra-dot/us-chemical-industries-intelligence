-- DOWNGRADE 0017_read_model_view_privileges (development only).
REVOKE SELECT ON cii.v_issuer_availability_current, cii.v_catalogue, cii.v_review_queue, cii.v_filing_lineage,
                 cii.v_model_usage_daily, cii.v_corpus_counts, cii.v_corpus_retrieval_readiness
  FROM cii_app, cii_worker, cii_eval;
ALTER VIEW cii.v_issuer_availability_current RESET (security_invoker);
ALTER VIEW cii.v_catalogue RESET (security_invoker);
ALTER VIEW cii.v_review_queue RESET (security_invoker);
ALTER VIEW cii.v_filing_lineage RESET (security_invoker);
ALTER VIEW cii.v_model_usage_daily RESET (security_invoker);
ALTER VIEW cii.v_corpus_counts RESET (security_invoker);
ALTER VIEW cii.v_corpus_retrieval_readiness RESET (security_invoker);
