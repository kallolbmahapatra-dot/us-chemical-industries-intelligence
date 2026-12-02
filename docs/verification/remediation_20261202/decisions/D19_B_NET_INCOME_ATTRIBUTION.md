# Owner decision paper D-19/B — which net income: consolidated, attributable to the parent, or available to common

**Status:** decision required (part of open decision D-19). No change has been made to the concept groups or the engine.
**Evidence:** `d19_evidence_fy_latest_10k.json` (SEC Company Facts, latest original 10-K, retrieved 2026-12-02);
`tests/fixtures/sec/truth/truth_table.v1.json` rows `net_income_fy`, `net_profit_margin_fy`, `cash_conversion_fy`,
`return_on_assets_avg_fy`.

## Three different figures

| Concept (us-gaap) | Meaning | Includes |
|---|---|---|
| `ProfitLoss` | **Consolidated net income** | the whole group's result, including the share that belongs to non-controlling interests (minority holders of subsidiaries) |
| `NetIncomeLoss` | **Net income attributable to the parent** | `ProfitLoss` minus `NetIncomeLossAttributableToNoncontrollingInterest`; the figure on the face of the income statement labelled "net income attributable to [Company]" |
| `NetIncomeLossAvailableToCommonStockholdersBasic` | **Net income available to common stockholders** | parent-attributable income after preferred dividends and other adjustments (e.g. redeemable NCI accretion); the EPS numerator |

## Current definition and its effect

`net_income` concept group (sealed `config/concept_groups.v1.0.yaml`): precedence `[NetIncomeLoss]`, variant
`[ProfitLoss]` ("includes non-controlling interests"). A variant is used only when the precedence tag is absent, with the
warning `CONCEPT_VARIANT_USED`; the answer then names the metric "Net income including noncontrolling interests (reported),
fiscal year", and ratios built on it carry "[uses net income including noncontrolling interests]" (`cii/contracts/calc_labels.py`).

| Issuer (latest FY) | NetIncomeLoss | ProfitLoss | NCI share | Available to common | v1 `net_income_fy` |
|---|---|---|---|---|---|
| Dow | — (not tagged) | −2,444.0 | 179.0 | −2,623.0 | **−2,444.0** (variant, consolidated) |
| LyondellBasell | — | −738.0 | — | — | −738.0 (variant) |
| IFF | — | −359.0 | 2.0 | −361.0 | −359.0 (variant) |
| CF Industries | — | 1,798.0 | 343.0 | 1,455.0 | **1,798.0** (variant; 24% above parent-attributable) |
| Ashland | — | 4.0 | — | — | 4.0 (variant) |
| DuPont | −779.0 | −738.0 | 41.0 | −779.0 | −779.0 (parent) |
| Albemarle | −510.6 | −465.2 | 45.4 | −677.4 | −510.6 (parent) |
| Westlake | −1,508.0 | −1,471.0 | 37.0 | — | −1,508.0 (parent) |
| Celanese | −1,165.0 | −1,151.0 | 14.0 | — | −1,165.0 (parent) |
| Linde | 6,898.0 | 7,058.0 | 160.0 | — | 6,898.0 (parent) |

So the same metric is parent-attributable for 12 issuers and consolidated for 5 (Dow, LyondellBasell, IFF, CF Industries,
Ashland). The difference is material where non-controlling interests are large: Dow −2,444.0 vs −2,623.0 available to common
(the figure in Dow's EPS); CF Industries 1,798.0 vs 1,455.0. Dow does not tag a parent-attributable `NetIncomeLoss` at all; the
nearest parent-level figure it tags is "available to common stockholders", which is a different concept (after preferred
dividends and similar adjustments). For fiscal 2025 the two coincide arithmetically: −2,444.0 − 179.0 = −2,623.0.

## Alternatives

| | A. Keep v1 (parent, else consolidated with a warning) | B. Parent-attributable only | C. Parent, else `ProfitLoss − NCI` | D. Consolidated only (`ProfitLoss`) |
|---|---|---|---|---|
| Dow | −2,444.0 (named "net income including noncontrolling interests") | not available | −2,623.0 (derived: −2,444.0 − 179.0) | −2,444.0 |
| CF Industries | 1,798.0 (labelled) | not available | 1,455.0 | 1,798.0 |
| DuPont | −779.0 | −779.0 | −779.0 | −738.0 |
| Comparability | mixed basis, disclosed per answer | consistent; 5/17 lose the metric | consistent (parent basis) for all 17 where NCI is tagged | consistent (group basis); differs from the headline "attributable to" figure most issuers report |
| Margins, ROA, cash conversion | follow the same mixed basis | lose 5 issuers | consistent | consistent; matches OCF, which is also consolidated |
| Implementation | none | remove variant (concept-group change) | new derived rule `net_income_v2` (like `debt_v1_rule`) + truth rows; still `not_computable` when NCI is untagged and the parent figure absent | swap precedence (concept-group change) |

Accounting note for C: `ProfitLoss − NetIncomeLossAttributableToNoncontrollingInterest` equals `NetIncomeLoss` by
definition (ASC 810 attributes consolidated net income to the parent and to non-controlling interests), so C reproduces the figure the issuer would have tagged; it is not an estimate. For LyondellBasell
and Ashland no NCI fact is tagged (their NCI is immaterial or nil), so C falls back to `ProfitLoss` with the v1 warning.

## Recommendation

**C as a new metric version (`net_income_fy` formula_version 2), v1 retained for history**, and keep the current
`CONCEPT_VARIANT_USED` disclosure until then. It gives the figure analysts and the income statement call "net income
attributable to [Company]", for all issuers that tag either input, on one basis. Ratios that use net income in the
numerator (net margin, ROA) should follow. Cash conversion (OCF / net income) is a judgement call: OCF is consolidated, so
D is arguably the matching denominator; the paper asks the owner to choose explicitly for that ratio.

"Available to common stockholders" should not replace net income: it is the EPS numerator and is reported by only 8 of 17.

## Current behaviour (until a decision)

Dow's net income is shown as −2,444.0 million under the name "Net income including noncontrolling interests (reported),
fiscal year" (truth table row and `calc_labels.result_label`). Nothing has been silently substituted.
