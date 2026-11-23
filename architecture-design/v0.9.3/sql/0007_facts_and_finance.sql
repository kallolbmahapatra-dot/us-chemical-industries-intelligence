-- GENERATED from E_DATA_MODEL.md §3.7 by tools/extract_sql.py — do not edit; edit E instead.
CREATE TABLE cii.financial_fact (
  fact_id                   uuid PRIMARY KEY,            -- deterministic, conventions §2.2
  issuer_id                 uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  cik                       char(10) NOT NULL,
  taxonomy                  text NOT NULL,               -- 'us-gaap','dei','srt','ifrs-full' (+ custom prefixes for filing_xbrl)
  tag                       text NOT NULL,
  is_custom_taxonomy        boolean NOT NULL DEFAULT false,
  unit                      text NOT NULL,               -- 'USD','shares','USD-per-shares','pure'
  value_numeric             numeric NOT NULL,
  decimals                  text,                        -- filing_xbrl only ('INF' or integer); NULL for companyfacts
  period_type               text NOT NULL CHECK (period_type IN ('instant','duration')),
  period_start              date,
  period_end                date NOT NULL,
  duration_days             integer GENERATED ALWAYS AS (CASE WHEN period_start IS NULL THEN NULL
                                                         ELSE (period_end - period_start + 1) END) STORED,
  reported_fiscal_year      smallint,                    -- companyfacts 'fy' = fiscal year of the REPORTING filing
  reported_fiscal_period    text,                        -- companyfacts 'fp' = 'FY','Q1','Q2','Q3', ...
  form                      text NOT NULL,
  filed_date                date NOT NULL,
  accession_number          char(20) NOT NULL CHECK (accession_number ~ '^[0-9]{10}-[0-9]{2}-[0-9]{6}$'),
  filing_id                 uuid REFERENCES cii.filing(filing_id),    -- resolved when the accession is registered
  frame                     text,                        -- SEC frame label if assigned (CY2025, CY2025Q4I ...)
  dimensions                jsonb NOT NULL DEFAULT '{}'::jsonb,       -- {axis_qname: member_qname}; empty for companyfacts
  dims_hash                 char(64) NOT NULL,           -- sha256(canonical dimensions JSON)
  source_kind               text NOT NULL CHECK (source_kind IN ('companyfacts','filing_xbrl')),
  source_artifact_id        uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- latest snapshot that delivered it
  first_source_artifact_id  uuid NOT NULL REFERENCES cii.source_artifact(artifact_id),  -- first snapshot that delivered it
  extraction_version        text NOT NULL,
  status                    text NOT NULL DEFAULT 'active' CHECK (status IN ('active','conflicted','withdrawn')),
  first_seen_at             timestamptz NOT NULL,
  last_seen_at              timestamptz NOT NULL,
  CONSTRAINT ck_period_shape CHECK ((period_type = 'instant' AND period_start IS NULL)
                                 OR (period_type = 'duration' AND period_start IS NOT NULL AND period_end >= period_start))
);
CREATE UNIQUE INDEX ux_fact_natural ON cii.financial_fact
  (issuer_id, taxonomy, tag, unit, period_start, period_end, accession_number, dims_hash) NULLS NOT DISTINCT;
CREATE INDEX ix_fact_lookup ON cii.financial_fact (issuer_id, taxonomy, tag, unit, period_end) WHERE status = 'active';
CREATE INDEX ix_fact_accn   ON cii.financial_fact (issuer_id, accession_number);

CREATE TABLE cii.calculation_result (
  calc_id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  calc_key          char(64) NOT NULL UNIQUE,     -- conventions §2.2
  metric_id         text NOT NULL,
  formula_version   text NOT NULL,
  definition_hash   char(64) NOT NULL,            -- sha256 of the canonical metric definition
  engine_version    text NOT NULL,
  issuer_id         uuid NOT NULL REFERENCES cii.issuer(issuer_id),
  period_basis      text NOT NULL CHECK (period_basis IN ('FY','Q','YTD','INSTANT')),
  period_label      text NOT NULL,                -- 'FY2025', 'Q2 FY2026', 'as of 2026-06-30'
  period_start      date,
  period_end        date NOT NULL,
  selection_policy  text NOT NULL CHECK (selection_policy IN ('latest_annual_report_basis','latest_quarterly_report_basis',
                       'latest_filed','as_originally_reported')),
  value             numeric,                      -- NULL unless status in ('ok','ok_with_warnings')
  unit              text,
  status            text NOT NULL CHECK (status IN ('ok','ok_with_warnings','not_computable','not_meaningful','conflict')),
  warnings          jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{code, message, details}]
  trace             jsonb NOT NULL,               -- CalculationTrace (H §11.6)
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK ((status IN ('ok','ok_with_warnings')) = (value IS NOT NULL))
);
CREATE INDEX ix_calc_issuer_metric ON cii.calculation_result (issuer_id, metric_id, period_end DESC);

CREATE TABLE cii.calculation_input (
  calc_id        uuid NOT NULL REFERENCES cii.calculation_result(calc_id) ON DELETE CASCADE,
  role           text NOT NULL,                   -- input role from the metric definition, e.g. 'rev_t'
  fact_id        uuid REFERENCES cii.financial_fact(fact_id),          -- input bound to a concept group
  input_calc_id  uuid REFERENCES cii.calculation_result(calc_id),      -- input bound to another metric (e.g. total_debt_v1)
  PRIMARY KEY (calc_id, role),
  CONSTRAINT ck_one_input CHECK ((fact_id IS NULL) <> (input_calc_id IS NULL))
);
