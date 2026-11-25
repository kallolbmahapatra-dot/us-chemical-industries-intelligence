-- GENERATED from E_DATA_MODEL.md §3.12 by tools/extract_sql.py — do not edit; edit E instead.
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
