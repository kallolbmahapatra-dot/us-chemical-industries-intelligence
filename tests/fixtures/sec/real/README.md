# Real SEC data subsets (financial reconciliation tests)

Retrieved from SEC EDGAR on 2026-11-28 with the CII User-Agent:

* `submissions_CIK##########.json` — `https://data.sec.gov/submissions/CIK##########.json`, with
  `filings.recent` restricted to 10-K, 10-K/A and 10-Q rows filed since 2023-01-01 and `files` emptied.
* `companyfacts_CIK##########.json` — `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json`,
  restricted to the us-gaap tags named in `config/concept_groups.v1.0.yaml` and to facts whose period
  ends on or after 2022-01-01.

Values are unmodified: entries were only filtered, never edited. Companies: Dow Inc. (0001751788,
calendar fiscal year, FY2025 loss), Air Products & Chemicals (0000002969, fiscal year ending 30 September),
Albemarle (0000915913, a restated FY2024 operating cash flow). The expected values in
`tests/unit/finance/test_reconciliation_real_sec.py` were checked against the filed 10-K income statements.
