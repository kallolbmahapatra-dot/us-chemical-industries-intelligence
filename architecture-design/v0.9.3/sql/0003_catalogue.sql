-- GENERATED from E_DATA_MODEL.md §3.3 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.ref_edgar_location_code (
  code               text PRIMARY KEY,      -- EDGAR state/country code as used in stateOfIncorporation
  name               text NOT NULL,
  iso_country        char(2),               -- ISO 3166-1 alpha-2, manually mapped; NULL if not a country
  is_us_state_or_dc  boolean NOT NULL,
  is_us_territory    boolean NOT NULL,
  is_obsolete        boolean NOT NULL DEFAULT false,
  source_url         text NOT NULL,         -- SEC EDGAR state and country codes page
  snapshot_date      date NOT NULL
);

CREATE TABLE cii.discovery_run (
  run_id                         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_kind                    text NOT NULL CHECK (source_kind IN ('bulk_submissions_zip','submissions_api')),
  started_at                     timestamptz NOT NULL DEFAULT now(),
  finished_at                    timestamptz,
  status                         text NOT NULL CHECK (status IN ('running','succeeded','failed','partial')),
  rules_version                  text NOT NULL,   -- eligibility rules version applied
  discovery_config               jsonb NOT NULL,  -- SIC range, exclusions, supplemental SICs, nominations file sha256
  source_metadata                jsonb NOT NULL DEFAULT '{}'::jsonb,  -- URL, HTTP Last-Modified, Content-Length, sha256 of ZIP
  counts                         jsonb NOT NULL DEFAULT '{}'::jsonb,  -- scanned, candidates, new, changed, missing, by_sic ...
  candidate_manifest_artifact_id uuid,            -- FK added in 0004
  job_id                         uuid REFERENCES cii.ingestion_job(job_id),
  error                          jsonb
);

CREATE TABLE cii.issuer (
  issuer_id                      uuid PRIMARY KEY,          -- uuid5(NS_CII,'issuer:'||cik)
  cik                            char(10) NOT NULL UNIQUE CHECK (cik ~ '^[0-9]{10}$'),
  current_name                   text NOT NULL,
  entity_type                    text,                      -- SEC entityType as reported
  current_sic                    char(4) CHECK (current_sic IS NULL OR current_sic ~ '^[0-9]{4}$'),
  current_sic_description        text,
  filer_category                 text,                      -- SEC 'category' string as reported
  fiscal_year_end_mmdd           char(4) CHECK (fiscal_year_end_mmdd IS NULL OR fiscal_year_end_mmdd ~ '^[0-9]{4}$'),
  incorporation_code             text REFERENCES cii.ref_edgar_location_code(code),
  incorporation_jurisdiction     text,                      -- resolved name
  incorporation_country          char(2),                   -- ISO alpha-2 derived via reference table
  business_address_country       char(2),                   -- derived from addresses.business
  us_domiciled                   boolean,                   -- per domicile rule (D-08); NULL if undeterminable
  domicile_rule_version          text,
  sec_reporting_status           text NOT NULL DEFAULT 'unknown'
                                   CHECK (sec_reporting_status IN ('active','inactive','deregistered','never_periodic','unknown')),
  last_periodic_filing_date      date,
  exchange_listing_status        text NOT NULL DEFAULT 'unknown' CHECK (exchange_listing_status IN ('listed','not_listed','unknown')),
  classification                 text NOT NULL DEFAULT 'review_required'
                                   CHECK (classification IN ('core','adjacent','excluded','review_required')),  -- denormalized from current decision
  business_category              text NOT NULL DEFAULT 'unknown'
                                   CHECK (business_category IN ('industrial_inorganic','plastics_resins_elastomers','industrial_organic',
                                     'agricultural_chemicals','specialty_chemicals','adhesives_sealants','paints_coatings',
                                     'soaps_detergents_cleaning','surface_active_agents','industrial_gases','specialty_ingredients',
                                     'personal_care_consumer','diversified_limited_chemical','chemical_distribution','pure_distribution',
                                     'plastics_conversion','pharma_biotech_diagnostics','retail','services','non_operating_entity','unknown')),
                                                                                                              -- denormalized from current decision
  current_decision_id            uuid,                      -- FK added below
  discovery_presence             text NOT NULL DEFAULT 'present'
                                   CHECK (discovery_presence IN ('present','missing_from_latest_run','nominated')),
  first_discovery_run_id         uuid REFERENCES cii.discovery_run(run_id),
  last_seen_run_id               uuid REFERENCES cii.discovery_run(run_id),
  first_seen_at                  timestamptz NOT NULL,
  last_seen_at                   timestamptz NOT NULL,
  latest_submissions_artifact_id uuid,                      -- FK added in 0004
  row_version                    integer NOT NULL DEFAULT 1, -- optimistic concurrency
  created_at                     timestamptz NOT NULL DEFAULT now(),
  updated_at                     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_issuer_class ON cii.issuer (classification, sec_reporting_status);

CREATE TABLE cii.issuer_alias (
  alias_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  alias_type         text NOT NULL CHECK (alias_type IN ('current_name','former_name')),
  name               text NOT NULL,
  normalized_name    text NOT NULL,        -- upper case, punctuation stripped, suffixes normalized (search key)
  sec_valid_from     date,                 -- formerNames[].from as reported by SEC
  sec_valid_to       date,                 -- formerNames[].to as reported by SEC
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip')),
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  CONSTRAINT ux_alias UNIQUE NULLS NOT DISTINCT (issuer_id, alias_type, normalized_name, sec_valid_from)
);
CREATE INDEX ix_alias_name ON cii.issuer_alias (normalized_name);

CREATE TABLE cii.issuer_ticker_observation (
  observation_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  ticker             text NOT NULL CHECK (ticker ~ '^[A-Z0-9.\-]{1,12}$'),
  exchange           text,                 -- as reported (e.g. 'NYSE'); NULL when not reported
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip','company_tickers_exchange','cover_page_xbrl')),
  source_accession   char(20),             -- only for cover_page_xbrl
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  is_current         boolean NOT NULL      -- present in the latest observation of this source
);
CREATE UNIQUE INDEX ux_ticker_open ON cii.issuer_ticker_observation (issuer_id, ticker, coalesce(exchange,''), source) WHERE is_current;
CREATE INDEX ix_ticker ON cii.issuer_ticker_observation (ticker) WHERE is_current;   -- tickers can be reused: not unique

CREATE TABLE cii.issuer_sic_observation (
  observation_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id          uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  sic                char(4) NOT NULL CHECK (sic ~ '^[0-9]{4}$'),
  sic_description    text,
  source             text NOT NULL CHECK (source IN ('submissions_api','bulk_submissions_zip','filing_header')),
  source_accession   char(20),             -- only for filing_header
  first_observed_at  timestamptz NOT NULL,
  last_observed_at   timestamptz NOT NULL,
  first_run_id       uuid REFERENCES cii.discovery_run(run_id),
  last_run_id        uuid REFERENCES cii.discovery_run(run_id),
  is_current         boolean NOT NULL
);
CREATE UNIQUE INDEX ux_sic_open ON cii.issuer_sic_observation (issuer_id, source) WHERE is_current AND source <> 'filing_header';
CREATE UNIQUE INDEX ux_sic_header ON cii.issuer_sic_observation (issuer_id, source_accession) WHERE source = 'filing_header';

CREATE TABLE cii.issuer_eligibility_decision (
  decision_id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer_id               uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  classification          text NOT NULL CHECK (classification IN ('core','adjacent','excluded','review_required')),
  business_category       text NOT NULL
                            CHECK (business_category IN ('industrial_inorganic','plastics_resins_elastomers','industrial_organic',
                              'agricultural_chemicals','specialty_chemicals','adhesives_sealants','paints_coatings',
                              'soaps_detergents_cleaning','surface_active_agents','industrial_gases','specialty_ingredients',
                              'personal_care_consumer','diversified_limited_chemical','chemical_distribution','pure_distribution',
                              'plastics_conversion','pharma_biotech_diagnostics','retail','services','non_operating_entity','unknown')),
  decision_basis          text NOT NULL CHECK (decision_basis IN ('rule','manual')),
  rules_version           text NOT NULL,
  rule_trace              jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{rule_id, inputs, outcome}]
  reason_codes            text[] NOT NULL DEFAULT '{}',         -- e.g. {'SIC_DEFAULT_CORE'} or {'KW_DISTRIBUTOR'}
  evidence                jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{kind, artifact_id, accession, section_code, note}]
  rationale               text,
  decided_by              text NOT NULL,                        -- 'system:rules@1.1.0' | 'reviewer:<id>'
  decided_at              timestamptz NOT NULL DEFAULT now(),
  supersedes_decision_id  uuid REFERENCES cii.issuer_eligibility_decision(decision_id),
  discovery_run_id        uuid REFERENCES cii.discovery_run(run_id),
  CONSTRAINT ck_manual_rationale CHECK (decision_basis <> 'manual'
      OR (rationale IS NOT NULL AND length(rationale) >= 20 AND jsonb_array_length(evidence) >= 1))
);
CREATE INDEX ix_decision_issuer ON cii.issuer_eligibility_decision (issuer_id, decided_at DESC);
ALTER TABLE cii.issuer ADD CONSTRAINT fk_issuer_current_decision
  FOREIGN KEY (current_decision_id) REFERENCES cii.issuer_eligibility_decision(decision_id);

CREATE TABLE cii.issuer_relationship (
  relationship_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject_issuer_id  uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  object_issuer_id   uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  relationship_type  text NOT NULL CHECK (relationship_type IN ('co_registrant_with','subsidiary_of','successor_of',
                        'spun_off_from','merged_into','duplicate_of')),
  effective_date     date,
  basis              text NOT NULL CHECK (basis IN ('detected','manual')),
  evidence           jsonb NOT NULL DEFAULT '[]'::jsonb,   -- shared accessions, 8-K item 2.01 filings, notes
  status             text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','confirmed','rejected')),
  recorded_by        text NOT NULL,
  recorded_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (subject_issuer_id <> object_issuer_id),
  UNIQUE (subject_issuer_id, object_issuer_id, relationship_type)
);
