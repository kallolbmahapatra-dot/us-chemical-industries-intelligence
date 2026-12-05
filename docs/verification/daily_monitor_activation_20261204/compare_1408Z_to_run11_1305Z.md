# Availability-only refresh: before/after evidence

* **Safety verdict:** FAIL (unexpected writes: financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection), ingestion_job unchanged (no job enqueued, leased or run), financial_fact: row count unchanged, ingestion_job: row count unchanged, financial_fact.last_seen_at: maximum unchanged, ingestion_job.created_at: maximum unchanged)
* **Refresh verdict:** COMPLETE -- 106 of 106 eligible issuers have a successful check newer than the pre-snapshot
* **Overdue after the refresh (last success older than 48 h):** 0
* **Window:** 2026-12-04 14:08:48.405422 -> 2026-12-05 13:02:26.20501 UTC

## Checks

| Check | Kind | Result |
|---|---|---|
| schema version unchanged (no migration) | safety | PASS |
| financial_fact unchanged (count, value digest, max last_seen_at: no Company Facts projection) | safety | FAIL |
| ingestion_job unchanged (no job enqueued, leased or run) | safety | FAIL |
| index_manifest rows identical (no index build, activation or point-count change) | safety | PASS |
| chunk_index_entry: row count unchanged | safety | PASS |
| chunker_config: row count unchanged | safety | PASS |
| corpus_document: row count unchanged | safety | PASS |
| corpus_manifest: row count unchanged | safety | PASS |
| dense_unit: row count unchanged | safety | PASS |
| dense_unit_plan: row count unchanged | safety | PASS |
| discovery_run: row count unchanged | safety | PASS |
| document_chunk: row count unchanged | safety | PASS |
| document_section: row count unchanged | safety | PASS |
| evaluation_audit_log: row count unchanged | safety | PASS |
| evaluation_binding: row count unchanged | safety | PASS |
| evaluation_case: row count unchanged | safety | PASS |
| evaluation_freeze: row count unchanged | safety | PASS |
| evaluation_result: row count unchanged | safety | PASS |
| evaluation_run: row count unchanged | safety | PASS |
| evidence_pack: row count unchanged | safety | PASS |
| financial_fact: row count unchanged | safety | FAIL |
| gold_annotation: row count unchanged | safety | PASS |
| index_manifest: row count unchanged | safety | PASS |
| ingestion_job: row count unchanged | safety | FAIL |
| integration_preflight_run: row count unchanged | safety | PASS |
| issuer_relationship: row count unchanged | safety | PASS |
| late_filing_notice: row count unchanged | safety | PASS |
| ref_edgar_location_code: row count unchanged | safety | PASS |
| worker_heartbeat: row count unchanged | safety | PASS |
| discovery_run.started_at: maximum unchanged | safety | PASS |
| document_chunk.created_at: maximum unchanged | safety | PASS |
| financial_fact.last_seen_at: maximum unchanged | safety | FAIL |
| ingestion_job.created_at: maximum unchanged | safety | FAIL |
| issuer_relationship.recorded_at: maximum unchanged | safety | PASS |
| late_filing_notice.assessed_at: maximum unchanged | safety | PASS |
| worker_heartbeat.last_beat_at: maximum unchanged | safety | PASS |
| every eligible issuer has a successful check newer than the pre-snapshot | refresh | PASS |

## Table row counts

| Table | Class | Before | After | Delta |
|---|---|---:|---:|---:|
| answer_evidence | ambient | 2120 | 2120 | +0 |
| availability_run | declared | 271 | 377 | +106 |
| calculation_input | ambient | 251 | 251 | +0 |
| calculation_result | ambient | 180 | 180 | +0 |
| chat_session | ambient | 244 | 244 | +0 |
| filing | declared | 27999 | 28004 | +5 |
| filing_header_filer | declared | 215 | 216 | +1 |
| filing_issuer | declared | 28210 | 28215 | +5 |
| financial_fact | must_not_change | 328288 | 328335 | +47 |
| ingestion_event | declared | 3152 | 3575 | +423 |
| ingestion_job | must_not_change | 6 | 7 | +1 |
| issuer | declared | 1355 | 1355 | +0 |
| issuer_alias | declared | 2043 | 2043 | +0 |
| issuer_eligibility_decision | declared | 1527 | 1527 | +0 |
| issuer_sic_observation | declared | 1355 | 1355 | +0 |
| issuer_ticker_observation | declared | 193 | 193 | +0 |
| model_usage_ledger | ambient | 0 | 0 | +0 |
| query_run | ambient | 339 | 339 | +0 |
| query_step | ambient | 2396 | 2396 | +0 |
| sec_request_log | declared | 866 | 1080 | +214 |
| source_artifact | declared | 2364 | 2391 | +27 |
| storage_location | declared | 2364 | 2391 | +27 |

Unchanged must-not-change tables (23): chunk_index_entry, chunker_config, corpus_document, corpus_manifest, dense_unit, dense_unit_plan, discovery_run, document_chunk, document_section, evaluation_audit_log, evaluation_binding, evaluation_case, evaluation_freeze, evaluation_result, evaluation_run, evidence_pack, gold_annotation, index_manifest, integration_preflight_run, issuer_relationship, late_filing_notice, ref_edgar_location_code, worker_heartbeat.
