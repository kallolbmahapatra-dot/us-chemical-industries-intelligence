# 01 — Root causes and fixes

All four defects are visible in the live answer captured before the change. That answer is production run
`6c659a08-2475-472a-b805-5042d7d45511`, captured on 2026-12-02 at 23:44 UTC on deployed `05524f6`. The question was
"Compare Dow and LyondellBasell on revenue, net income, operating margin and debt". The evidence is in
`../remediation_20261203/before_live_dow_lyb_text.txt` and `screenshots/before_live_dow_lyb_desktop.png`. The answer
showed:

* two "Availability check overdue" banners that differed only in "00:12" / "00:07" and the latest 10-Q date;
* both net income figures and both pre-tax margins stated twice: first in the model's cited sentence, then in the
  engine's line ("… FY2025: USD -2,444.0 million (with warnings) (calculated by the CII engine; …)");
* no mention of debt;
* eight near-identical "Calculated value" cards, each followed by a raw formula identifier
  (`net_income`, `pretax_income / revenue`).

## 1. One availability notice per answer

**Root cause.** The executor warned once per issuer whose last successful SEC availability check is older than
48 hours (`STALE_AVAILABILITY`). Each text named that issuer's own check minute and latest loaded filing. The UI
merged warnings only when severity, code *and message* were all equal, so these texts never merged, and every answer
showed one near-identical paragraph per company.

**Fix (shared answer boundary, not the frontend).** `cii/agents/availability_notice.py`:

* The executor still records one warning per issuer, now with the record it was written from in `details`:
  issuer name, `last_success_at`, latest form and filing date.
* `build_envelope` calls `group_availability_warnings`. It replaces every per-issuer `STALE_AVAILABILITY` with
  **one** answer-level warning (no issuer) at the position of the first. Every other warning keeps its issuer and its
  order.
* The text of the grouped warning:
  * names every overdue issuer once;
  * states the check time once when it is the same to the minute ("for A and B was last checked on 2026-11-30
    00:12 UTC, …");
  * otherwise gives each issuer's own time in the same sentence ("last checked on 2026-11-30, for A (00:12 UTC)
    and B (00:07 UTC), …");
  * for issuers on different days, gives the full timestamp per issuer;
  * for a long scope, falls back to a count and a time range within the 300-character message limit;
  * keeps the distinction between an overdue check and stale data: it says what an overdue check can miss and
    that the figures come from the filings already loaded.
* The grouped warning's `details` keep each issuer's check time and latest filing (`last_success_at:<issuer_id>`, …).
* Grouping is idempotent.
* The grouping runs before the run is stored, so the stored run, the public API and the UI all carry one notice.
* A run stored before this change (per-issuer warnings, no details) is grouped when served (`ResearchRunner.view`),
  with the check times taken from that run's own freshness records.
* The UI (`app/domain/answer_view.availability_notice`) shows one notice for any number of availability warnings. An
  older service's per-issuer texts are rewritten from the structured `IssuerFreshness.availability_checked_at`
  records, never by editing strings.
* No notice is shown when no issuer is overdue.
* The notice reads `CatalogueEntry.last_success_at`, the time of the last *successful* run. A failed or partial
  refresh therefore never clears it (see `03_AVAILABILITY_REFRESH.md` for the refresh path that used to record false
  successes).

| Brief test | Test |
|---|---|
| 1 two or more issuers, one warning | `test_availability_notice.py::test_issuers_checked_at_the_same_minute_share_one_notice_with_one_time`, `::test_an_answer_about_two_overdue_issuers_carries_one_grouped_notice`; `test_answer_layout.py::test_a_grouped_availability_warning_is_one_notice_with_each_issuers_time` |
| 2 different timestamps | `::test_issuers_checked_at_different_times_are_listed_with_their_own_times_in_one_notice` |
| 3 one issuer | `::test_a_single_overdue_issuer_has_one_notice`, `::test_only_the_overdue_issuer_of_a_comparison_is_named` |
| 4 no overdue issuer | `::test_without_an_overdue_issuer_nothing_is_added`; `test_answer_layout.py::test_no_notice_when_no_availability_check_is_overdue` |
| 5 a fresh check removes it | `::test_issuers_checked_within_the_window_get_no_notice` |
| 6 a failed or incomplete refresh does not clear it | `test_refresh_chain.py::test_a_scheduled_refresh_whose_sec_request_fails_does_not_clear_the_overdue_check` |
| 7 missing and contradiction warnings stay separate | `::test_missing_evidence_and_conflicts_stay_with_their_issuer`; `test_answer_layout.py::test_other_warnings_stay_separate_from_the_availability_notice` |
| 8 no duplication in HTML, Markdown or API | `::test_an_answer_about_two_overdue_issuers_carries_one_grouped_notice` (Markdown has no availability text; the stored run has the same single notice), `::test_a_stored_run_with_per_issuer_warnings_is_served_with_one_notice`, `test_answer_layout.py` (exactly one notice in the HTML), `test_research_workspace.py::test_an_answer_shows_one_availability_notice_however_many_issuers_are_overdue` |

## 2. Duplicate calculation evidence

**Root cause.** `compose_completed` left out an engine line when a kept sentence already stated that result. It made
two exceptions: a pre-tax substitute, and a net income including noncontrolling interests (`us-gaap:ProfitLoss`).
For those two it always kept the line, "because only that line names what the figure is". But the public API
already attaches each calculation's canonical label, value, period, formula and inputs to the model sentence that
cites it. The line only added a second statement of the same figure.

**Fix — the rules** (`cii/agents/answer.py`, "one statement per calculation"):

1. A cited model sentence in the calculated part that states a result's value represents that result. No engine
   line is added for it, and its calculation trace stays attached.
2. A sentence that calls a pre-tax substitute "operating" (margin, income, profit, EBIT) without saying pre-tax
   misnames the figure. So does a sentence that calls NCI net income "attributable to" the parent. Such a sentence
   is removed, and the engine line, which names the figure correctly, stays.
3. When an NCI net income line is left out, the basis is named once in the limitations, for every issuer it applies
   to.
4. A later sentence is removed as a restatement only if it adds nothing: it cites no calculation that the earlier
   sentence does not, states no figure that the earlier one does not, and has no comparison or trend word. A
   sentence that adds a figure, an issuer, a period or a comparison is kept.
5. Results are identified by `calc_id`, the engine's key over issuer, metric definition, period and inputs. Results
   of different issuers, periods or definitions are never taken for one another. A result reached by two plan steps
   is listed once (`_packed_calculations`).
6. In the UI, an exact repeat of a block (same kind, words, citations and calculations) is shown and counted once
   (`app/domain/answer_audit.py`). The evidence-class counts are therefore distinct displayed statements.

| Brief test | Test (`tests/unit/agents/test_calculation_statements.py` unless named) |
|---|---|
| 1 NCI net income once | `test_the_production_comparison_states_each_figure_once`; `test_research_agent.py::test_net_income_from_the_profit_loss_variant_is_not_called_attributable_to_parent` |
| 2 pre-tax substitute once, labelled pre-tax | `test_the_production_comparison_states_each_figure_once`, `test_a_pre_tax_margin_called_operating_margin_is_removed_and_the_engine_line_names_it`; `test_research_agent.py::test_an_operating_margin_the_issuer_cannot_have_is_followed_by_the_pre_tax_margin` |
| 3 the engine line remains when the model did not state the value | `test_a_result_the_model_did_not_state_keeps_its_engine_line_and_issuers_stay_separate` |
| 4 two issuers stay separate | same test |
| 5 periods stay separate | `test_the_same_metric_for_two_periods_keeps_both_results` |
| 6 definitions stay separate | `test_operating_and_pre_tax_margin_of_one_issuer_stay_separate` |
| 7 a repeated reference does not erase distinct meaning | `test_a_repeat_is_removed_but_a_sentence_that_adds_meaning_is_kept`, `test_the_repeat_rule_needs_the_same_calculations_and_figures` |
| 8 formula, inputs, calc id and citation provenance kept | `test_every_calculation_keeps_its_identity_inputs_and_citation`, `test_a_result_reached_by_two_steps_is_listed_once` |
| 9 evidence counts reflect distinct statements | `test_ui_answer_audit.py::test_an_exact_repeat_of_a_statement_is_shown_and_counted_once`; `test_answer_layout.py::test_a_repeated_statement_is_shown_and_counted_once` |

## 3. "Debt" silently dropped

**Root cause.** The deterministic planner's reported-metric keywords for total debt are "total debt", "debt level",
"debt load", "borrowings" and "indebtedness"; a bare "debt" is not one of them. The broader debt analysis (bare
"debt", "leverage", …) is used only when a question names no metric at all. "… revenue, net income, operating margin
and debt" names three metrics, so it was planned with those three, and debt was dropped without any notice.

**Fix.** `cii/agents/planning.py` `_NAMED_DEBT`: a question that names debt next to other metrics plans
`total_debt_v1`, when the catalogue offers it. The rule excludes:

* "net debt", a different measure that is not in the catalogue;
* risk and maturity phrases ("debt maturities", "debt covenants", "debt financing"), which stay on the risk route;
* `debt_to_equity`, which already brings total debt.

For Dow and LyondellBasell, total debt is "not available" (see the truth table). That is now said, not omitted.
Test: `test_planning.py::test_debt_named_with_other_metrics_is_planned_not_dropped`.

## 4. Answer layout

**Before.**
* One full-width card per statement.
* Each calculation card followed by bold lines repeating the metric's long label, the issuer, a compact value
  ("$40.0B" next to "39,968.0 million") and a raw formula identifier.
* One banner per overdue issuer.
* An ungrouped list of sources.
* An expander per calculation with a data grid.

**After** (`app/components/answer.py`, decided in `app/domain/answer_view.py`, styled in `app/theme/components.css`
with the existing tokens; no new dependency). In order:

1. Outcome chip and headline.
2. **Summary.** The answer's statements, with their unchanged evidence-class labels (filing fact, calculated value,
   model interpretation, contradiction, unverified). There are no per-calculation lines under the statements.
3. **One filing-availability notice.**
4. **Key metrics.** One table:
   * one row per metric definition, so "net income" and "net income including noncontrolling interests" never
     share a row;
   * one column per issuer and period, with name and period in the header;
   * one unit and scale per row (USD millions, %, ratio, ×, days), with values right-aligned in tabular figures;
   * negatives with a true minus sign;
   * a *Reported* (value as filed) or *Calculated* (engine formula) tag per row;
   * "Not available" cells, and "—" where a metric is not part of the answer for that column;
   * evidence labels under each value, and ▲ for a value that carries a data warning;
   * a key below the table.

   On a phone (≤ 640 px) each row becomes a card in which every value is introduced by its column, so nothing
   scrolls sideways.
5. **Missing evidence and caveats.** Missing-evidence statements, then every other warning once, with the issuers it
   applies to.
6. **Sources.** Grouped by company (name, CIK, count), then by filing (form, fiscal period end, filing date). Each
   source is an expander: excerpt first, then validation, locator, accession, SEC links and a section preview.
7. **Calculation details.** Once per calculation: value (display and unrounded), basis, formula, evidence labels, and
   a compact table of the filed inputs. On a phone this table becomes cards. It replaces the data grid.
8. Scope and data freshness, follow-ups, footer (unchanged).

A Markdown pipe table inside a statement is drawn as a table (`split_tables`), never as raw pipes. All service text
is still HTML-escaped (`test_markup_in_metric_labels_and_values_is_inert`, `test_hostile_content.py`).

**Accessibility.**
* Real `<table>` markup with `<caption>`, `scope="col"` / `scope="row"`.
* The key-metrics region is keyboard-focusable with a visible focus ring.
* Labels use words and glyphs, not colour alone.
* Visually hidden text for "▲" and "—".
* `role="status"` notices.
* Native Streamlit expanders.
* Colours come from the WCAG-AA tokens already tested in `tests/unit/test_ui_theme.py`.

**Rendering tests** (`tests/e2e/test_answer_layout.py`, 16 tests):
* the multi-company table (units, periods, negatives, basis tags);
* each calculation once, with its formula and inputs;
* section order;
* sources grouped by company and filing;
* grouped, legacy and absent availability notices;
* other warnings kept separate;
* a long (1,500-character) excerpt shown whole and wrapping;
* a Markdown table drawn as a table;
* repeated statements;
* two periods;
* two net income definitions;
* a single company;
* inert markup.

**Browser check.** A local harness renders the Dow/LyondellBasell-shaped answer in Chromium at 1366 px and on an
iPhone 13 profile (390 px). Horizontal overflow measured 0 px on both
(`screenshots/after_harness_dow_lyb_desktop.png`, `screenshots/after_harness_dow_lyb_phone.png`). The live captures
after deployment are in `05_DEPLOYMENT_AND_LIVE.md`.
