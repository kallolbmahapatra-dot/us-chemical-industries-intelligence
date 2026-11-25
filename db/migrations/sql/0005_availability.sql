-- GENERATED from E_DATA_MODEL.md §3.5 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.availability_run (
  run_id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id                     uuid,                    -- groups the runs of one scheduled refresh
  issuer_id                    uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  rules_version                text NOT NULL,           -- availability_rules version
  check_time                   timestamptz NOT NULL,
  window_tz                    text NOT NULL DEFAULT 'America/New_York',
  window_start_date            date NOT NULL,
  window_end_date              date NOT NULL,
  submissions_artifact_id      uuid REFERENCES cii.source_artifact(artifact_id),
  companyfacts_artifact_id     uuid REFERENCES cii.source_artifact(artifact_id),
  tenk_count                   integer NOT NULL DEFAULT 0,   -- 10-K family originals in window
  tenk_amendment_count         integer NOT NULL DEFAULT 0,
  tenq_count                   integer NOT NULL DEFAULT 0,   -- 10-Q family originals in window
  tenq_amendment_count         integer NOT NULL DEFAULT 0,
  eightk_selected_count        integer NOT NULL DEFAULT 0,   -- 8-K whose items intersect the selected item set
  tenk_filing_dates            date[] NOT NULL DEFAULT '{}',
  tenq_filing_dates            date[] NOT NULL DEFAULT '{}',
  eightk_filing_dates          date[] NOT NULL DEFAULT '{}',
  latest_tracked_form          text,
  latest_tracked_filing_date   date,
  latest_periodic_form         text,
  latest_periodic_filing_date  date,
  latest_periodic_report_date  date,
  expected_coverage_status     text NOT NULL CHECK (expected_coverage_status IN ('current','overdue','insufficient_history',
                                  'not_periodic_filer','unsupported_form_family')),
  expected_coverage_detail     jsonb NOT NULL DEFAULT '{}'::jsonb,  -- next expected report, period end, due date, deadline class
  primary_download_status      text NOT NULL CHECK (primary_download_status IN ('ok','partial','failed','not_tested')),
  download_tests               jsonb NOT NULL DEFAULT '[]'::jsonb,  -- list[DownloadTest]: [{accession_number, url, outcome, http_status, artifact_id, smoke_sections_found, error_code}]
  companyfacts_status          text NOT NULL CHECK (companyfacts_status IN ('ok','not_found','error','not_tested')),
  core_concept_coverage        jsonb NOT NULL DEFAULT '[]'::jsonb,  -- list[ConceptCoverage]: [{group, present, tag, unit, period_start, period_end, accession_number, note}]
  xbrl_coverage_ratio          numeric(5,4) CHECK (xbrl_coverage_ratio IS NULL OR xbrl_coverage_ratio BETWEEN 0 AND 1),
  period_consistency_status    text NOT NULL CHECK (period_consistency_status IN ('pass','warn','fail','not_tested')),
  unit_consistency_status      text NOT NULL CHECK (unit_consistency_status IN ('pass','warn','fail','not_tested')),
  data_tier                    char(1) CHECK (data_tier IN ('A','B','C')),
  published_tier               text NOT NULL CHECK (published_tier IN ('A','B','C','REVIEW_REQUIRED')),
  failure_reasons              text[] NOT NULL DEFAULT '{}'         -- AvailabilityReason codes
                                 CHECK (failure_reasons <@ ARRAY['NO_PERIODIC_IN_WINDOW','ANNUAL_OVERDUE','QUARTERLY_OVERDUE',
                                   'NT_FILED_PENDING','NT_EXTENSION_NOT_APPLIED','NT_PARTIAL_REPRESENTATION','SUBMISSIONS_FETCH_FAILED','PRIMARY_DOWNLOAD_FAILED','PARSE_SMOKE_FAILED',
                                   'COMPANYFACTS_NOT_FOUND','COMPANYFACTS_ERROR','CORE_CONCEPT_MISSING','PERIOD_INCONSISTENT',
                                   'UNIT_INCONSISTENT','UNSUPPORTED_FORM_FAMILY','REPORTING_INACTIVE','DEREGISTERED',
                                   'CLASSIFICATION_REVIEW','IDENTITY_REVIEW']::text[]),
  run_status                   text NOT NULL CHECK (run_status IN ('succeeded','failed')),
  error                        jsonb,
  created_at                   timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_window_365_dates CHECK (window_end_date - window_start_date = 364),   -- [start, end] inclusive = 365 calendar dates
  CONSTRAINT ck_tier_on_success CHECK (run_status <> 'succeeded' OR data_tier IS NOT NULL)
);
CREATE INDEX ix_avail_issuer_time ON cii.availability_run (issuer_id, check_time DESC);

CREATE TABLE cii.late_filing_notice (                      -- one row per NT 10-K / NT 10-Q filing that availability assessed (G §5.3)
  filing_id                uuid PRIMARY KEY REFERENCES cii.filing(filing_id),   -- the NT filing (form_family = 'NT')
  target_form_family       text NOT NULL CHECK (target_form_family IN ('10-K','10-Q')),
  period_of_report         date,
  period_basis             text NOT NULL CHECK (period_basis IN ('header','submissions_report_date','document_text','unknown')),
  representation_status    text NOT NULL DEFAULT 'not_assessed'  -- NtRepresentationStatus v3 (C-05/C-06, package 0.9.3)
                             CHECK (representation_status IN ('not_assessed','both_marked','group_marked','partial','neither',
                                    'undetermined','contradictory','manual_both_made','manual_not_both_made')),
  part2_layout             text CHECK (part2_layout IN ('per_statement','single_box','unrecognized','scope_not_found')),
  representation_detail    jsonb NOT NULL DEFAULT '[]'::jsonb,  -- [{rep_id (REP_EFFORT|REP_FILING_WITHIN), statement (a|b), status
                                                                -- (RepresentationEvidenceStatus), layout, label_offset, marker_offset,
                                                                -- marker_glyph, marker_count}] — parser output, kept after a review
  representation_evidence  jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {artifact_id, normalized_artifact_id, char_start, char_end, excerpt <= 300}
  parser_version           text,                                 -- 'nt_part2@3.0.0'
  assessed_at              timestamptz,
  reviewed_by              text,                                 -- 'reviewer:<id>' for manual_* values
  review_rationale         text,
  CONSTRAINT ck_nt_manual_review CHECK (representation_status NOT IN ('manual_both_made','manual_not_both_made')
      OR (reviewed_by IS NOT NULL AND review_rationale IS NOT NULL AND length(review_rationale) >= 20)),
  CONSTRAINT ck_nt_parsed CHECK (representation_status IN ('not_assessed','manual_both_made','manual_not_both_made')
      OR (parser_version IS NOT NULL AND assessed_at IS NOT NULL AND part2_layout IS NOT NULL))
);
-- Expected-report due dates, the notice deadline, the report filing outcome and the LateNoticeOutcome are computed per availability
-- run and stored in availability_run.expected_coverage_detail (ExpectedCoverage.late_notice, F §4.4); this table only holds
-- per-notice evidence. Nothing in this table is a compliance determination (G §5.3.1).
