# Owner decision paper D-19/C — a cash and cash equivalents metric

**Status:** proposal only. No sealed file was changed: `config/concept_groups.v1.0.yaml` has no cash group and
`cii/finance/supplementary_metrics.v1.yaml` records that omission ("adding one is a concept-group change for the D-19
owner, not an engine change"). Today a question about cash gets the filing text (if retrieved) and the statement that no
approved metric covers cash.
**Evidence:** `d19_evidence_fy_latest_10k.json` (latest original 10-K balance sheet, retrieved 2026-12-02).

## What issuers tag (USD million)

| Issuer | CashAndCashEquivalentsAtCarryingValue | CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents | Cash |
|---|---|---|---|
| Dow | 3,816.0 | 3,952.0 | — |
| LyondellBasell | 3,443.0 | 3,449.0 | — |
| DuPont | 715.0 | 757.0 | — |
| Westlake | 2,724.0 | 2,740.0 | — |
| Eastman | 566.0 | 566.0 | — |
| Linde | 5,056.0 | 5,056.0 | — |
| Air Products | 1,331.7 | — | — |
| **Celanese** | — | 1,263.0 | — |
| **Albemarle** | — | 1,618.0 | — |
| **CF Industries** | — | 1,982.0 | 629.0 |

13 of 17 tag `CashAndCashEquivalentsAtCarryingValue`. Celanese, Albemarle and CF Industries tag only the cash-flow-statement
total that **includes restricted cash** (for CF Industries, `Cash` 629.0 is a component, not cash and equivalents).

## Proposal

* New concept group `cash_and_equivalents` (instant, USD): precedence `[CashAndCashEquivalentsAtCarryingValue]`,
  variants `[CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents]` (with `CONCEPT_VARIANT_USED` and the label
  "includes restricted cash"). `Cash` is **not** a variant: it is a component.
* New reported-value metric `cash_and_equivalents` (identity, `instant_policy: latest_quarterly_report_basis`), and
  optionally `net_debt_v1 = total_debt_vN − cash_and_equivalents`, which inherits every limitation of the debt decision
  (D-19/A) and should wait for it.
* Tests: truth-table rows for the 17 issuers (values above), variant warning for the three restricted-cash issuers.

## Questions for the owner

1. Approve the group with the restricted-cash variant (recommended: yes, labelled), or precedence-only (3/17 not available)?
2. Approve net debt now (on v1 debt) or only after D-19/A? Recommended: after D-19/A.
3. File placement: a `concept_groups.v1.1.yaml` beside the sealed v1.0, or an addition file next to
   `supplementary_metrics.v1.yaml` with the same "pending owner approval" status? Recommended: the latter until sealed.
