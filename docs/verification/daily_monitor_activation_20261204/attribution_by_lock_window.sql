WITH w(run, gh_run, lo, hi) AS (VALUES
  ('run:3 (limited, owner)', '47299476968', timestamptz '2026-12-04 08:40:09.837786+00', timestamptz '2026-12-04 08:43:40.898437+00'),
  ('run:4 (full)', '47299479987', timestamptz '2026-12-04 08:44:10.796407+00', timestamptz '2026-12-04 11:18:41.151479+00'),
  ('run:5 (limited, owner, cancelled)', '47300364953', timestamptz '2026-12-04 11:19:12.695677+00', timestamptz '2026-12-04 11:20:19.130727+00'),
  ('whole interval between the two snapshots (08:39:21 -> 11:19:30)', '-', timestamptz '2026-12-04 08:39:21.18602+00', timestamptz '2026-12-04 11:19:30.546049+00'))
SELECT w.run, w.gh_run,
  (SELECT count(*) FROM cii.availability_run a WHERE a.created_at BETWEEN w.lo AND w.hi) AS availability_run,
  (SELECT count(DISTINCT a.issuer_id) FROM cii.availability_run a WHERE a.created_at BETWEEN w.lo AND w.hi) AS issuers_checked,
  (SELECT count(*) FROM cii.availability_run a WHERE a.created_at BETWEEN w.lo AND w.hi AND a.run_status = 'succeeded') AS checks_succeeded,
  (SELECT count(*) FROM cii.sec_request_log r WHERE r.requested_at BETWEEN w.lo AND w.hi) AS sec_request_log,
  (SELECT count(*) FROM cii.sec_request_log r WHERE r.requested_at BETWEEN w.lo AND w.hi AND r.http_status = 200) AS sec_http_200,
  (SELECT count(*) FROM cii.ingestion_event e WHERE e.occurred_at BETWEEN w.lo AND w.hi) AS ingestion_event,
  (SELECT count(*) FROM cii.source_artifact s WHERE s.created_at BETWEEN w.lo AND w.hi) AS source_artifact,
  (SELECT count(*) FROM cii.storage_location s WHERE s.created_at BETWEEN w.lo AND w.hi) AS storage_location,
  (SELECT count(*) FROM cii.filing f WHERE f.created_at BETWEEN w.lo AND w.hi) AS filing_inserted,
  (SELECT count(*) FROM cii.filing_issuer f WHERE f.first_seen_at BETWEEN w.lo AND w.hi) AS filing_issuer_inserted,
  (SELECT count(*) FROM cii.financial_fact f WHERE f.first_seen_at BETWEEN w.lo AND w.hi) AS financial_fact_inserted,
  (SELECT count(*) FROM cii.ingestion_job j WHERE j.created_at BETWEEN w.lo - interval '2 seconds' AND w.hi) AS ingestion_job_created,
  (SELECT count(*) FROM cii.issuer_eligibility_decision d WHERE d.decided_at BETWEEN w.lo AND w.hi) AS eligibility_decisions,
  (SELECT count(*) FROM cii.document_chunk c WHERE c.created_at BETWEEN w.lo AND w.hi) AS document_chunk_inserted
FROM w ORDER BY w.lo
