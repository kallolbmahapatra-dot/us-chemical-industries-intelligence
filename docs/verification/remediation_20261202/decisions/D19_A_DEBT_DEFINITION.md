# Owner decision paper D-19/A — total debt when issuers tag finance-lease-inclusive debt

**Status:** decision required (D-19 is open in `architecture-design/v0.9.4/registers/UNRESOLVED_DECISIONS_REGISTER.md`;
recommended default there: approve `metric_catalogue.v1.0.yaml` and `concept_groups.v1.0.yaml`, then confirm precedence
after the coverage report). Nothing below has been implemented beyond an explanatory limitation (see "Current behaviour").
**Evidence:** `d19_evidence_fy_latest_10k.json` (SEC Company Facts, latest original 10-K of each issuer, retrieved
2026-12-02) and `tests/fixtures/sec/truth/truth_table.v1.json`.

## The approved definition

`total_debt_v1` (`config/metric_catalogue.v1.0.yaml`, H §11.2): `LTD_total + ShortTermBorrowings + CommercialPaper`
(CommercialPaper only without ShortTermBorrowings), `LTD_total = LongTermDebt`, else `LongTermDebtNoncurrent +
LongTermDebtCurrent`. **Excludes operating and finance lease liabilities. Debt is not total liabilities.** A missing
component yields a partial total with `DEBT_COMPONENTS_PARTIAL`. `debt_to_equity_v1 = total_debt_v1 / StockholdersEquity`.
The concept groups (sealed copy in `config/concept_groups.v1.0.yaml`) read only `LongTermDebt`, `LongTermDebtNoncurrent`,
`LongTermDebtCurrent`, `ShortTermBorrowings` and `CommercialPaper`.

## What issuers actually tag (USD million, latest 10-K balance sheet)

| Issuer | LongTermDebt | LTD noncurrent / current | ShortTermBorrowings | LongTermDebtAndCapitalLeaseObligations (noncurrent / current / incl. current) | Finance lease liability | v1 result |
|---|---|---|---|---|---|---|
| Dow | — | — / — | — | 17,849.0 / 222.0 / — | 1,126.0 | not available |
| LyondellBasell | — | — / — | 226.0 | 12,124.0 / 588.0 / 12,712.0 | — | not available |
| DuPont | — | — / 0.0 | 60.0 | 3,134.0 / 0.0 / — | 9.0 (noncurrent) | **60.0 (understated)** |
| Tronox | — | — / 39.0 | 51.0 | 3,132.0 / 39.0 / 3,204.0 | 39.0 | **90.0 (understated)** |
| RPM | — | — / 407.8 | — | 2,125.7 / 407.8 / 2,533.5 | — | **407.8 (understated)** |
| Air Products | — | — / — | 77.0 | — / 921.7 / 17,701.8 | — | not available |
| Celanese | 12,614.0 | — / — | — | 11,394.0 / 1,114.0 / 12,614.0 | 129.0 | 12,614.0 |
| Westlake | 5,584.0 | 5,087.0 / 497.0 | — | — | — | 5,584.0 |
| Eastman | — | 4,201.0 / — | 586.0 | — | — | 4,787.0 (partial flag) |
| Linde | 22,479.0 | 20,683.0 / 1,796.0 | 4,510.0 | 20,683.0 / 1,796.0 / — | 214.0 | 26,989.0 |
| Chemours | — | 4,099.0 / — | — | 4,099.0 / — / 4,182.0 | 39.0 | 4,099.0 (partial flag; current portion 83.0 not tagged in a v1 concept) |

Two findings beyond the original Dow/LyondellBasell gap:

1. **Partial totals can be grossly understated.** DuPont, Tronox and RPM get a v1 "total" made only of the current portion
   and short-term borrowings (USD 60.0 / 90.0 / 407.8 million against 3,134 / 3,204 / 2,533.5 million of long-term debt).
2. **Tagging is not consistent across issuers.** Celanese reports the same amount, 12,614.0, as both `LongTermDebt` and
   `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`, and Linde reports 20,683.0 as both
   `LongTermDebtNoncurrent` and `LongTermDebtAndCapitalLeaseObligations`, while both also disclose finance lease
   liabilities (129.0 and 214.0). Under v1 their "debt" therefore already carries whatever finance-lease obligations their
   long-term debt line includes, while Dow's and LyondellBasell's is not computed at all. v1 results across issuers are not
   strictly like for like even where they are computed. (Whether each issuer's long-term debt line includes its finance
   leases is stated in the debt note of its 10-K, not in the XBRL facts; this paper does not assert it issuer by issuer.)

## Alternatives

| | A. Keep v1, report unavailable / understated | B. v2 includes finance-lease obligations | C. Operating debt and finance leases separately | D. Show a filing-reported total, labelled, outside the engine's debt |
|---|---|---|---|---|
| Accounting meaning | Borrowings excluding finance leases, where tagged that way | Interest-bearing obligations incl. finance leases (closest to what most issuers report as "total debt") | Borrowings and lease liabilities as two lines | Whatever the issuer states as total debt in MD&A ("total debt, including current maturities, of $12,938 million", LyondellBasell) |
| SEC tags | as today | add `LongTermDebtAndCapitalLeaseObligations`, `…Current`, `…IncludingCurrentMaturities` (+ keep v1 tags) | v1 tags + `FinanceLeaseLiability`, `…Noncurrent`, `…Current` | none (filing text) |
| Dow | n/a | 17,849 + 222 = 18,071 | borrowings n/a; leases 1,126 | text only |
| LyondellBasell | n/a | 12,712 + 226 = 12,938 (= the 10-K's stated total) | borrowings n/a | 12,938 (quoted) |
| DuPont / Tronox / RPM | 60 / 90 / 407.8, flagged understated | 3,134 + 60 = 3,194 / 3,204 + 51 = 3,255 / 2,533.5 | borrowings still partial | text only |
| Debt-to-equity (Dow, LYB) | n/a | 18,071 / 16,008 = 1.13×; 12,938 / 10,082 = 1.28× | n/a | not computed |
| Comparability | inconsistent (some issuers' v1 tags already carry lease obligations; others are not computed) | consistent for issuers using the inclusive tags; leases included for all | best, if lease tags are reported (they often are not) | none (text) |
| Implementation | none (done: explanatory limitation) | new concept groups + `total_debt_v2` + `debt_to_equity_v2` in an approved catalogue amendment; new `formula_version`; v1 kept for history | new groups + two metrics; partial when lease tags absent | already available through filing-text retrieval (6.3 quotes) |
| Tests | existing | truth-table rows for the 17 issuers (v2 values above), engine tests per branch | same | existing |
| Effect on history | none | new metric id: v1 results stay as computed; answers show v2 | new ids | none |

## Recommendation

**B, as a new metric (`total_debt_v2`, `debt_to_equity_v2`), with v1 retained**, and in the meantime **A** (done). B matches
what these issuers file and what their 10-Ks call total debt (LyondellBasell: 12,938, exactly the B value), makes total debt
computable for Dow, LyondellBasell and Air Products (17,701.8 + 77.0 = 17,778.8), and removes the understatement for DuPont,
Tronox and RPM and the 83.0 gap for Chemours (4,182.0). The label must say "including finance-lease obligations".
Rule details to approve with it: (1) precedence `LongTermDebt` → `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`
→ noncurrent + current, each pair taken from the same family (v1 tags or lease-inclusive tags, never mixed) so nothing is
counted twice; (2) when only a current component is reported, the result is `not_computable`, not a partial total;
(3) `ShortTermBorrowings`/`CommercialPaper` as in v1.

Alternatives C and D are not recommended as the primary measure: C depends on separately tagged lease liabilities, which
8 of the 17 issuers do not report, and D is not a computed figure (it is already available as quoted filing evidence).

## Current behaviour (until a decision)

* v1 values unchanged; Dow, LyondellBasell, Air Products: "not available" with the missing concept named.
* DuPont, Tronox, RPM: the v1 value is shown **with a deterministic limitation**: "understated: the issuer does not report its
  long-term debt beyond the current portion in a concept the approved debt definition reads, so that debt is not included"
  (PR #55, `cii/agents/answer.py partial_debt_text`).
* Filing-text fallback quotes the issuer's own stated total where retrieved (LyondellBasell, live 2026-12-02).

## Files and contracts affected by approval of B

`config/concept_groups.v1.0.yaml` (sealed copy: a v1.1 file next to it, not an edit), `config/metric_catalogue.v1.0.yaml`
(or an approved addition file like `cii/finance/supplementary_metrics.v1.yaml`), `cii/finance/rules.py` (`debt_v2_rule`),
`cii/agents/planning.py` (keyword map), `tools/sec_truth_table.py` and the truth fixtures. No API contract change.
