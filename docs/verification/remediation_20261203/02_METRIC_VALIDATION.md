# 02 — Metric validation: Dow and LyondellBasell, FY2025

Mandate §5. Every figure the production answer showed for "Compare Dow and LyondellBasell on revenue, net income,
operating margin and debt" is checked against the independent SEC truth table. That table
(`tests/fixtures/sec/truth/truth_table.v1.json`, built by `tools/sec_truth_table.py` from SEC companyfacts retrieved
2026-12-02) does not use the CII engine. The live values come from run `cf02547e-ca3d-4841-8aba-abf743cd9592`
(2026-12-03 00:23 UTC, deployed revision `57477a8`, production model). Its page text is in
`screenshots/after_live_dow_lyb_desktop.txt`.

## Figures

USD values are in millions. The UI rounds them to one decimal and shows the unrounded value in the calculation trace.

| Issuer | Metric | SEC truth row (input concept, value) | Truth | Live answer | Match |
|---|---|---|---|---|---|
| Dow (CIK 0001751788, 10-K 0001751788-26-000018, filed 2026-02-03) | Revenue | `Revenues` 39,968,000,000 | 39,968.0 | 39,968.0 | yes |
| | Net income (incl. NCI) | `ProfitLoss` −2,444,000,000 | −2,444.0 | −2,444.0 ▲ (labelled "including noncontrolling interests") | yes |
| | Operating income | no `OperatingIncomeLoss` | not available | — | yes |
| | Operating margin | needs `operating_income` (missing) | not available | **Not available**, reason stated | yes |
| | Pre-tax margin | `IncomeLossFromContinuingOperationsBeforeIncomeTaxes…NoncontrollingInterest` −2,511,000,000 / 39,968,000,000 | −6.2825 % | −6.3 % (unrounded −6.2825 %) | yes |
| | Total debt (`total_debt_v1`) | `long_term_debt` missing | not available | **Not available**, reason stated | yes |
| LyondellBasell (CIK 0001489393, 10-K 0001489393-26-000012, filed 2026-02-20) | Revenue | `Revenues` 30,153,000,000 | 30,153.0 | 30,153.0 | yes |
| | Net income (incl. NCI) | `ProfitLoss` −738,000,000 | −738.0 | −738.0 ▲ (labelled "including noncontrolling interests") | yes |
| | Operating income | `OperatingIncomeLoss` −420,000,000 | −420.0 | (input of the margin) | yes |
| | Operating margin | −420,000,000 / 30,153,000,000 | −1.3929 % | −1.4 % | yes |
| | Pre-tax margin | −715,000,000 / 30,153,000,000 | −2.3712 % | −2.4 % | yes |
| | Total debt (`total_debt_v1`) | `long_term_debt` missing | not available | **Not available**, reason stated | yes |

The single-company live answers agree with the same rows:

* LyondellBasell, run `9ffe5cc8-…`: revenue 30,153.0, operating margin −1.4 %.
* Dow, run `eff51900-…`: operating margin not available; pre-tax margin −6.3 %. The expanded trace shows the inputs as
  filed: −2,511,000,000 and 39,968,000,000, accession 0001751788-26-000018.

## Before the change

The earlier live answer (run `6c659a08-…`, `before_live_dow_lyb_text.txt`) showed the same values, but:

* Debt was absent. The model never mentioned it and the planner did not plan `total_debt_v1`.
* Each calculated value appeared twice, as the model's sentence and as an engine line.

Both are fixed; see `01_ROOT_CAUSES_AND_FIXES.md`. No value changed, because the defects were in planning and
presentation, not in the engine.

## The GAAP operating income boundary (Dow)

Dow's FY2025 companyfacts have no `us-gaap:OperatingIncomeLoss`. The truth fixture holds Dow's `us-gaap` and `dei`
facts, and none of them is an operating income or EBIT concept. The EBIT figure Dow discusses is a non-GAAP measure
(mandate §5). The approved metric definition `operating_margin_fy` is operating-income based. So:

* Dow's operating margin is **not available**, and the answer says why: "the issuer reports no operating income
  (us-gaap:OperatingIncomeLoss) for this period, so it is not calculated".
* The pre-tax margin is shown beside it as a separate, explicitly labelled measure ("a different measure that also
  includes interest and other non-operating items"). It does not replace the operating margin and is never called one.
* EBIT is never substituted, silently or otherwise. This is pinned by
  `tests/unit/finance/test_truth_table_real_sec.py::test_a_non_gaap_operating_ebit_fact_is_never_used_as_gaap_operating_income`.
  That test injects both `dow:OperatingEBIT` and `us-gaap:OperatingEBIT` (value 422,000,000) into Dow's companyfacts,
  builds the full app against a fake SEC server, and asserts:
  * `operating_income_fy` and `operating_margin_fy` stay `not_computable`;
  * the pre-tax margin stays −6.28 %.
* `test_dow_has_no_gaap_operating_income_so_no_operating_margin` and
  `test_the_dow_and_lyondellbasell_comparison_figures_equal_the_sec_rows[0001751788|0001489393]` pin the rest of the
  table above against the truth rows, including that net income uses `ProfitLoss` for both issuers.

A non-GAAP EBIT margin is not in the approved metric catalogue. Adding one is a future owner decision; nothing in this
change adds or approximates it.

## Net income definition

Both issuers' net income is `us-gaap:ProfitLoss`, which is consolidated and includes noncontrolling interests. The
metric label says so. A data-warning marker (▲) links to the calculation trace. One caveat states that no parent-only
`us-gaap:NetIncomeLoss` was used. The key-metrics table keeps a parent-only row and an including-NCI row apart, as
pinned by `tests/e2e/test_answer_layout.py::test_net_income_definitions_never_share_a_row`.

## Observations on model output (not changed, no figure affected)

* In the comparison, the model wrote "LyondellBasell's operating margin was −1.4%, while Dow's operating margin was
  unavailable." The sentence refers to a calculation that cannot be computed, so the verifier showed it as an
  **unverified statement**. That is the intended behaviour: a sentence is never presented as verified when part of its
  claim has no value behind it. The figure itself is in the key-metrics table with its trace.
* In the LyondellBasell single-company answer, the model's interpretation said the negative margin means "operating
  expenses exceeded its operating income". The correct phrasing is "operating costs exceeded revenue". It is shown as
  a model-generated interpretation, which is "not a statement from a filing", and no figure depends on it. Interpretation quality is a
  model and prompt matter outside this mandate.
