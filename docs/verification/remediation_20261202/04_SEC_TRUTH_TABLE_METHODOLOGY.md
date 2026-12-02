# 04 — SEC truth table: methodology and result

**Artefacts:** `tools/sec_truth_table.py` (generator), `tests/fixtures/sec/truth/` (reduced SEC subsets, 2.4 MB, and
`truth_table.v1.json`), `tests/unit/finance/test_truth_table_real_sec.py` (comparison). SEC data retrieved 2026-12-02 from
`data.sec.gov` (submissions and Company Facts) with a generic research User-Agent.

## Independence

The generator does **not** import `cii`. It reads only the specification files (`config/concept_groups.v1.0.yaml` for
precedence and variants) and implements the documented definitions with its own code and `Decimal` arithmetic:

* basis filing = the latest original 10-K; fiscal year t = its period of report; a fiscal-year fact is a 350–380-day
  duration ending on that date, from the basis filing (latest_annual_report_basis); year t−1 = the basis filing's comparatives;
* balance-sheet facts are instants on the period end from the latest annual report (amendments included) or, if that report
  has none (a Part III 10-K/A: Albemarle, Chemours), the latest-filed fact for the date (H §10.6 fallback);
* first precedence tag with the fact, else first variant; revenue growth keeps year t's tag for year t−1 when reported;
* `total_debt_v1` per the debt v1 rule (finance leases never an input);
* zero or negative denominator → `not_meaningful`; missing input → `not_available`.

Each row records metric, CIK, issuer, fiscal year, period end, basis accession and filing date, status, exact value
(string Decimal), formula, and every input's tag, value, unit, period and accession, plus the Company Facts URL and the
filing index URL.

## Representative set (17 issuers)

Dow, DuPont (diversified); LyondellBasell (N.V.), Westlake (petrochemicals); Eastman, Celanese, Albemarle, IFF (specialty);
Air Products (FY ends September), Linde (Irish plc) (industrial gases); Olin, Chemours, Tronox (UK plc), CF Industries
(inorganic); Ashland (September), H.B. Fuller (late November, 52/53 weeks), RPM (May). The set covers losses, minority
interests, finance-lease debt tags, issuers without `OperatingIncomeLoss`, restated comparatives and Part III amendments.

## Coverage (26 metrics × 17 issuers = 442 rows)

| Metric | value | not available | not meaningful |
|---|---|---|---|
| revenue_fy, net_income_fy, operating_cash_flow_fy, capex_fy, free_cash_flow_v1, pretax_income_fy | 17 each | 0 | 0 |
| total_assets, current_ratio, working_capital, return_on_assets_avg_fy, net_profit_margin_fy, operating_cash_flow_margin_fy, pretax_margin_fy, revenue_growth_yoy_fy | 17 each | 0 | 0 |
| cost_of_revenue_fy, gross_margin_fy | 15 | 2 | 0 |
| gross_profit_fy | 12 | 5 | 0 |
| operating_income_fy, operating_margin_fy, interest_coverage_oi_v1, ebitda_oi_plus_da_v1 | 11 | 6 | 0 |
| operating_income_growth_yoy_fy | 7 | 6 | 4 |
| total_debt_v1, debt_to_equity_v1 | 14 | 3 (Dow, LyondellBasell, Air Products) | 0 |
| total_liabilities | 9 | 8 | 0 |
| cash_conversion_fy | 7 | 0 | 10 (negative net income) |
| **Total** | **375** | **53** | **14** |

## Result

The application's own path (submissions refresh, Company Facts load, availability, fact selector, period resolver,
calculation engine — the same path as the Financial analysis page) was run over the fixtures, offline:
**442 / 442 rows equal**: same status; amounts exactly, ratios within 1e-20; the same input tags and accessions; the same
period end.

One discrepancy was found and resolved **in the table, not the engine**: for Albemarle and Chemours the engine read the
FY-end balance sheet from a later 10-Q's comparative column (identical values) because their latest annual report is a Part
III 10-K/A without a balance sheet; H §10.6 prescribes exactly that fallback, and the generator now mirrors it.

Findings for the owner (not engine defects): partial debt totals for DuPont, Tronox and RPM (now labelled understated;
D-19/A); net income on a consolidated basis for 5 of 17 issuers (D-19/B); no cash metric (D-19/C); operating income
missing for 6 of 17 (pre-tax substitutes, D-19/D); `Liabilities` not tagged by 8 of 17 (reported as not available, never
derived).

## Reproduce

```bash
python tools/sec_truth_table.py truth
```

```bash
uv run --locked python -m pytest -q tests/unit/finance/test_truth_table_real_sec.py
```

(`python tools/sec_truth_table.py fixtures RAW_DIR` re-reduces freshly downloaded SEC files; the committed fixtures are the
2026-12-02 retrieval.)
