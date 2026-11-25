-- GENERATED from E_DATA_MODEL.md §3.4 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.filing (
  filing_id                uuid PRIMARY KEY,            -- uuid5(NS_CII,'filing:'||accession_number)
  accession_number         char(20) NOT NULL UNIQUE CHECK (accession_number ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'),
  form                     text NOT NULL,               -- as reported, e.g. '10-K/A'
  form_family              text NOT NULL CHECK (form_family IN ('10-K','10-Q','8-K','NT','20-F','40-F','6-K','DEF14A','DEREG','DELIST','OTHER')),
  is_amendment             boolean NOT NULL,
  filing_date              date NOT NULL,               -- SEC filingDate
  report_date              date,                        -- SEC reportDate (period of report); NULL when empty
  acceptance_datetime_raw  text,                        -- as reported; time-zone semantics unverified (A-10)
  act                      text,
  file_number              text,
  film_number              text,
  items                    text[] NOT NULL DEFAULT '{}', -- 8-K items as reported, e.g. {'2.02','9.01'}
  sec_reported_size        bigint,
  is_xbrl                  boolean,
  is_inline_xbrl           boolean,
  primary_document         text CHECK (primary_document IS NULL OR primary_document ~ '^(xsl[A-Za-z0-9]+/)?[A-Za-z0-9][A-Za-z0-9._-]{0,199}$'),
  primary_doc_description  text,
  submitter_cik            char(10) GENERATED ALWAYS AS (left(accession_number, 10)) STORED,
                                                        -- accession prefix = submitting entity, possibly a filing agent [C] (E-09);
                                                        -- informational; never used to build a URL unless it is the verified archive_cik
  submitter_is_filer       boolean,                     -- NULL until the header is parsed; false => third-party filing agent
  archive_cik              char(10) CHECK (archive_cik IS NULL OR archive_cik ~ '^[0-9]{10}$'),
                                                        -- CIK whose /Archives/edgar/data/{cik_int}/ directory was verified to serve
                                                        -- this accession (G §2.1); the only CIK used in CII-built Archive URLs
  archive_cik_status       text NOT NULL DEFAULT 'unresolved' CHECK (archive_cik_status IN ('unresolved','verified','failed')),
  archive_cik_verified_at  timestamptz,
  archive_header_artifact_id uuid,                      -- FK below: the filing_header artifact fetched under archive_cik
  archive_resolution_attempts jsonb NOT NULL DEFAULT '[]'::jsonb,  -- [{ordinal, cik, http_status, outcome, at}] (audit; G §2.1);
                                                                    -- outcome = ArchiveProbeOutcome; a 'transient' outcome ends the attempt
  archive_candidates       jsonb NOT NULL DEFAULT '{}'::jsonb,  -- C-07 (0.9.3) provenance: {rule_version, candidates [{ordinal, cik,
                                                                -- source}], excluded [{value, reason, role}], selected {cik, ordinal,
                                                                -- source, basis}}; order computed in the application by integer CIK,
                                                                -- never by database row order (G §2.1)
  sec_filing_index_url     text CHECK (sec_filing_index_url IS NULL OR sec_filing_index_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_primary_document_url text CHECK (sec_primary_document_url IS NULL OR sec_primary_document_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_filing_directory_url text CHECK (sec_filing_directory_url IS NULL OR sec_filing_directory_url ~ '^https://www\.sec\.gov/Archives/edgar/data/'),
  sec_presence             text NOT NULL DEFAULT 'listed'
                             CHECK (sec_presence IN ('listed','not_listed_in_latest_submissions','removed_confirmed')),
  amends_filing_id         uuid REFERENCES cii.filing(filing_id),
  amends_link_basis        text CHECK (amends_link_basis IN ('heuristic_same_period','manual')),
  fetch_status             text NOT NULL DEFAULT 'not_requested' CHECK (fetch_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  parse_status             text NOT NULL DEFAULT 'not_requested' CHECK (parse_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  validate_status          text NOT NULL DEFAULT 'not_requested' CHECK (validate_status IN ('not_requested','pending','running','succeeded','failed','skipped')),
  index_status             text NOT NULL DEFAULT 'not_requested' CHECK (index_status    IN ('not_requested','pending','running','succeeded','failed','skipped')),
  last_successful_stage    text NOT NULL DEFAULT 'none' CHECK (last_successful_stage IN ('none','fetch','parse','validate','index')),
  processing_versions      jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {parser, sectioner, chunkers[], serving_index}
  quarantined_at           timestamptz,                 -- set after the same stage failed twice with the same code (G §7.4)
  quarantine_reason        text,                        -- ErrorCode of the repeated failure
  retry_count              smallint NOT NULL DEFAULT 0,
  last_error_code          text,
  last_error_at            timestamptz,
  first_seen_at            timestamptz NOT NULL,
  last_seen_at             timestamptz NOT NULL,
  created_at               timestamptz NOT NULL DEFAULT now(),
  updated_at               timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_archive_verified CHECK ((archive_cik IS NOT NULL) = (archive_cik_status = 'verified')
      AND (archive_cik_status <> 'verified' OR (archive_cik_verified_at IS NOT NULL AND archive_header_artifact_id IS NOT NULL
           AND sec_filing_index_url IS NOT NULL AND sec_filing_directory_url IS NOT NULL))),
  CONSTRAINT ck_archive_url_cik CHECK (archive_cik IS NULL OR (
           sec_filing_directory_url = 'https://www.sec.gov/Archives/edgar/data/' || ltrim(archive_cik, '0') || '/'
                                      || replace(accession_number, '-', '') || '/'
       AND starts_with(sec_filing_index_url, sec_filing_directory_url)
       AND (sec_primary_document_url IS NULL OR starts_with(sec_primary_document_url, sec_filing_directory_url)))),
  CONSTRAINT ck_urls_need_archive CHECK (archive_cik IS NOT NULL
      OR (sec_filing_index_url IS NULL AND sec_primary_document_url IS NULL AND sec_filing_directory_url IS NULL))
);
CREATE INDEX ix_filing_form_date ON cii.filing (form_family, filing_date DESC);
CREATE INDEX ix_filing_report    ON cii.filing (report_date);
CREATE INDEX ix_filing_archive   ON cii.filing (archive_cik_status) WHERE archive_cik_status <> 'verified';

CREATE TABLE cii.filing_issuer (
  filing_id      uuid NOT NULL REFERENCES cii.filing(filing_id),
  issuer_id      uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  cik            char(10) NOT NULL,
  evidence       text NOT NULL DEFAULT 'submissions'
                   CHECK (evidence IN ('submissions','header','submissions_and_header')),
                   -- submissions: the issuer's submissions JSON lists the accession; header: the issuer's CIK is a FILER
                   -- in the verified header; both after the header is parsed (normal case)
  header_filer_ordinal smallint,                 -- position of the issuer's FILER section in the header; NULL until parsed
  first_seen_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (filing_id, issuer_id)
);
CREATE INDEX ix_filing_issuer_issuer ON cii.filing_issuer (issuer_id, filing_id);

CREATE TABLE cii.source_artifact (
  artifact_id               uuid PRIMARY KEY,           -- deterministic, conventions §2.2
  artifact_class            text NOT NULL CHECK (artifact_class IN ('original','derived')),
  artifact_type             text NOT NULL CHECK (artifact_type IN ('primary_document','exhibit','filing_index_json',
                               'filing_header','xbrl_instance','submissions_json','submissions_page_json','companyfacts_json',
                               'bulk_candidate_extract','normalized_document','section_manifest','chunk_set',
                               'xbrl_fact_extract','candidate_manifest','corpus_manifest','evidence_pack','eval_results',
                               'preflight_report')),
  filing_id                 uuid REFERENCES cii.filing(filing_id),
  issuer_id                 uuid REFERENCES cii.issuer(issuer_id),
  document_name             text,        -- file name inside the accession directory or ZIP entry name (originals)
  sec_document_type         text,        -- e.g. '10-K', 'EX-99.1' when known from the index
  sec_source_url            text CHECK (sec_source_url IS NULL OR sec_source_url ~ '^https://(www|data)\.sec\.gov/'),
  retrieved_at              timestamptz,
  http_status               smallint,
  http_etag                 text,
  http_last_modified        text,
  http_content_type         text,
  mime_type                 text NOT NULL,              -- normalized/sniffed, e.g. 'text/html', 'application/json'
  byte_size                 bigint NOT NULL CHECK (byte_size >= 0),             -- of the original (uncompressed) bytes
  sha256                    char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'), -- of the original (uncompressed) bytes
  revision                  integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
  supersedes_artifact_id    uuid REFERENCES cii.source_artifact(artifact_id),
  derived_from_artifact_id  uuid REFERENCES cii.source_artifact(artifact_id),
  producer_name             text,        -- derived: e.g. 'cii.ingestion.html_normalizer'
  producer_version          text,        -- derived: semantic version of the producer
  producer_config_hash      char(64),    -- derived: sha256 of canonical producer config
  status                    text NOT NULL CHECK (status IN ('registered','stored','verified','failed','quarantined','superseded','deleted')),
  created_at                timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_original_provenance CHECK (artifact_class <> 'original'
      OR (sec_source_url IS NOT NULL AND retrieved_at IS NOT NULL AND http_status IS NOT NULL)),
  CONSTRAINT ck_derived_provenance CHECK (artifact_class <> 'derived'
      OR (producer_name IS NOT NULL AND producer_version IS NOT NULL AND producer_config_hash IS NOT NULL)),
  CONSTRAINT ck_derived_parent CHECK (artifact_type NOT IN ('normalized_document','section_manifest','chunk_set','xbrl_fact_extract')
      OR derived_from_artifact_id IS NOT NULL)
);
CREATE UNIQUE INDEX ux_artifact_original ON cii.source_artifact (sec_source_url, sha256) WHERE artifact_class = 'original';
CREATE UNIQUE INDEX ux_artifact_derived  ON cii.source_artifact (derived_from_artifact_id, artifact_type, producer_name, producer_version, producer_config_hash)
  WHERE artifact_class = 'derived' AND derived_from_artifact_id IS NOT NULL;
CREATE INDEX ix_artifact_filing ON cii.source_artifact (filing_id, artifact_type);
CREATE INDEX ix_artifact_sha    ON cii.source_artifact (sha256);

CREATE TABLE cii.storage_location (
  location_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  artifact_id           uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  provider              text NOT NULL CHECK (provider IN ('local','s3')),
  bucket                text NOT NULL,     -- S3 bucket or local volume name
  object_key            text NOT NULL CHECK (object_key ~ '^blobs/sha256/[0-9a-f]{2}/[0-9a-f]{64}(\.gz)?$'),
  storage_uri           text GENERATED ALWAYS AS (provider || '://' || bucket || '/' || object_key) STORED,
  codec                 text NOT NULL CHECK (codec IN ('identity','gzip')),
  stored_byte_size      bigint,
  is_primary            boolean NOT NULL DEFAULT true,
  retention_class       text NOT NULL CHECK (retention_class IN ('permanent_source','rebuildable_derived','ephemeral_cache',
                           'evaluation_frozen','operational_log')),
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active','missing','deleted')),
  checksum_verified_at  timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_storage_primary ON cii.storage_location (artifact_id) WHERE is_primary AND status = 'active';
CREATE INDEX ix_storage_key ON cii.storage_location (provider, bucket, object_key);   -- not unique: identical bytes are shared

CREATE TABLE cii.filing_header_filer (                         -- one row per FILER section of the verified header (G §2.1)
  filing_id              uuid NOT NULL REFERENCES cii.filing(filing_id),
  ordinal                smallint NOT NULL CHECK (ordinal >= 1),          -- order of FILER sections in the header
  cik                    char(10) NOT NULL CHECK (cik ~ '^[0-9]{10}$'),   -- CENTRAL INDEX KEY
  conformed_name         text NOT NULL,                                   -- COMPANY CONFORMED NAME
  sic                    char(4) CHECK (sic IS NULL OR sic ~ '^[0-9]{4}$'),   -- STANDARD INDUSTRIAL CLASSIFICATION code
  state_of_incorporation text,
  fiscal_year_end_mmdd   char(4) CHECK (fiscal_year_end_mmdd IS NULL OR fiscal_year_end_mmdd ~ '^[0-9]{4}$'),
  form_type              text,                                            -- FILING VALUES: FORM TYPE
  file_number            text,                                            -- FILING VALUES: SEC FILE NUMBER
  film_number            text,
  issuer_id              uuid REFERENCES cii.issuer(issuer_id),           -- set when the CIK is catalogued; NULL otherwise
  header_artifact_id     uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),
  PRIMARY KEY (filing_id, ordinal),
  UNIQUE (filing_id, cik)
);
CREATE INDEX ix_header_filer_cik ON cii.filing_header_filer (cik);

-- Deferred foreign keys from earlier migrations
ALTER TABLE cii.filing          ADD FOREIGN KEY (archive_header_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (issuer_id)   REFERENCES cii.issuer(issuer_id) ON DELETE SET NULL;
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (filing_id)   REFERENCES cii.filing(filing_id) ON DELETE SET NULL;
ALTER TABLE cii.ingestion_event ADD FOREIGN KEY (artifact_id) REFERENCES cii.source_artifact(artifact_id) ON DELETE SET NULL;
ALTER TABLE cii.discovery_run   ADD FOREIGN KEY (candidate_manifest_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.issuer          ADD FOREIGN KEY (latest_submissions_artifact_id) REFERENCES cii.source_artifact(artifact_id);
ALTER TABLE cii.integration_preflight_run ADD FOREIGN KEY (report_artifact_id) REFERENCES cii.source_artifact(artifact_id);
