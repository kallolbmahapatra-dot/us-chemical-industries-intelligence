-- CII migration 0016_reference_location_codes_us. ADDITIVE reference data for cii.ref_edgar_location_code (E 3.3).
-- Scope of this seed: the 50 US states, the District of Columbia and five US territories only. EDGAR uses the USPS
-- two-letter abbreviations for these, which is why they can be entered without a network snapshot. The foreign
-- country and Canadian province codes of the SEC table are NOT seeded here: they are EDGAR-specific two-character codes
-- that must be loaded from a verified snapshot of the SEC page (owner action; see the phase report). Until then an
-- issuer whose stateOfIncorporation is not in this table has us_domiciled = NULL (undeterminable), never false (G 4.6).
-- ISO column: 'US' for states and DC; a territory carries its own ISO 3166-1 alpha-2 code.
INSERT INTO cii.ref_edgar_location_code
  (code, name, iso_country, is_us_state_or_dc, is_us_territory, is_obsolete, source_url, snapshot_date)
SELECT v.code, v.name, v.iso_country, v.is_us_state_or_dc, v.is_us_territory, false,
       'https://www.sec.gov/submit-filings/filer-support-resources/edgar-state-country-codes', DATE '2026-11-25'
FROM (VALUES
  ('AL', 'Alabama', 'US', true, false),
  ('AK', 'Alaska', 'US', true, false),
  ('AZ', 'Arizona', 'US', true, false),
  ('AR', 'Arkansas', 'US', true, false),
  ('CA', 'California', 'US', true, false),
  ('CO', 'Colorado', 'US', true, false),
  ('CT', 'Connecticut', 'US', true, false),
  ('DE', 'Delaware', 'US', true, false),
  ('DC', 'District of Columbia', 'US', true, false),
  ('FL', 'Florida', 'US', true, false),
  ('GA', 'Georgia', 'US', true, false),
  ('HI', 'Hawaii', 'US', true, false),
  ('ID', 'Idaho', 'US', true, false),
  ('IL', 'Illinois', 'US', true, false),
  ('IN', 'Indiana', 'US', true, false),
  ('IA', 'Iowa', 'US', true, false),
  ('KS', 'Kansas', 'US', true, false),
  ('KY', 'Kentucky', 'US', true, false),
  ('LA', 'Louisiana', 'US', true, false),
  ('ME', 'Maine', 'US', true, false),
  ('MD', 'Maryland', 'US', true, false),
  ('MA', 'Massachusetts', 'US', true, false),
  ('MI', 'Michigan', 'US', true, false),
  ('MN', 'Minnesota', 'US', true, false),
  ('MS', 'Mississippi', 'US', true, false),
  ('MO', 'Missouri', 'US', true, false),
  ('MT', 'Montana', 'US', true, false),
  ('NE', 'Nebraska', 'US', true, false),
  ('NV', 'Nevada', 'US', true, false),
  ('NH', 'New Hampshire', 'US', true, false),
  ('NJ', 'New Jersey', 'US', true, false),
  ('NM', 'New Mexico', 'US', true, false),
  ('NY', 'New York', 'US', true, false),
  ('NC', 'North Carolina', 'US', true, false),
  ('ND', 'North Dakota', 'US', true, false),
  ('OH', 'Ohio', 'US', true, false),
  ('OK', 'Oklahoma', 'US', true, false),
  ('OR', 'Oregon', 'US', true, false),
  ('PA', 'Pennsylvania', 'US', true, false),
  ('RI', 'Rhode Island', 'US', true, false),
  ('SC', 'South Carolina', 'US', true, false),
  ('SD', 'South Dakota', 'US', true, false),
  ('TN', 'Tennessee', 'US', true, false),
  ('TX', 'Texas', 'US', true, false),
  ('UT', 'Utah', 'US', true, false),
  ('VT', 'Vermont', 'US', true, false),
  ('VA', 'Virginia', 'US', true, false),
  ('WA', 'Washington', 'US', true, false),
  ('WV', 'West Virginia', 'US', true, false),
  ('WI', 'Wisconsin', 'US', true, false),
  ('WY', 'Wyoming', 'US', true, false),
  ('PR', 'Puerto Rico', 'PR', false, true),
  ('GU', 'Guam', 'GU', false, true),
  ('VI', 'Virgin Islands, U.S.', 'VI', false, true),
  ('AS', 'American Samoa', 'AS', false, true),
  ('MP', 'Northern Mariana Islands', 'MP', false, true)
) AS v(code, name, iso_country, is_us_state_or_dc, is_us_territory)
ON CONFLICT (code) DO NOTHING;
