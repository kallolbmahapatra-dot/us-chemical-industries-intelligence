# Independent release review of PR #31 (2026-11-30)

Scope: the actual diff of PR #31 (`claude/zen-pascal-ay5u12` `3eba71e` → `bb89e72`, 48 commits, 192 files) and the
corrections added on top of it (branch `claude/pensive-clarke-tmzzua`). Two passes: (1) the release owner's review
against the owner brief (contract, known live defects, deployment configuration, bootstrap, capacity); (2) an
un-anchored code review by a separate reviewer given only the code and the repository, asked for substantiated
correctness bugs with reproductions. Every finding below was reproduced or traced in code before it was fixed;
each fix has a regression test. Severity: blocker / high / medium / low.

## Findings and dispositions

| # | Severity | Area | Finding | Fix (commit) | Test |
|---|---|---|---|---|---|
| R1 | high | bootstrap / index | Activation accepted a partial, empty or failed index: `verify()` passed with 0 points and promoted `building`→`ready`; the docstring's "none pending" gate was not implemented. On Render Free a cut-short `index` stage followed by `activate` would have switched serving to an empty e2 | `verify()` promotes only complete builds (no pending/embedded entries, ≥1 point); `activate_verified_index` refuses incomplete builds, empty indexes, failures other than unembeddable text and selected filings without points (`2abf1dd`) | `test_activation_refuses_an_index_whose_build_was_cut_short` |
| R2 | high | indexing | Filings indexed only for the previous serving index stayed `indexed` after activation of another index (and after a rollback to e1): issuers research-ready with nothing to retrieve | activation sets such filings back to `pending` (`2abf1dd`) | `test_switching_the_serving_index_clears_indexed_status_it_does_not_cover` |
| R3 | high | finance planning | A fiscal year named in the question was dropped for balance-sheet (INSTANT) metrics, so the latest balance sheet answered "total assets in fiscal 2018"; comparisons used the first metric's basis for all metrics; a test encoded the wrong behaviour | the year is kept (the resolver maps it to the fiscal-year-end balance sheet); comparisons group metrics by period; test corrected (`2abf1dd`) | `test_a_named_fiscal_year_is_kept_for_balance_sheet_metrics`, `test_a_comparison_without_a_year_gives_each_basis_its_own_period` |
| R4 | high | API contract | Rate limit enforced as 20 questions/hour but the UI showed "1 question per minute"; `selected_ciks` schema 50 vs backend 5; comparison `ciks` 12 vs 5; `conversation_id`/`follow_up_of` accepted and silently ignored | contract 1.2.0 (caps 5, `queries_per_hour`, `conversation_context: false`), mock backend aligned, UI shows the real limits and the independent-question limitation, OpenAPI regenerated (`30013ee`) | contract, UI and e2e tests |
| R5 | high | answers (L02) | The model wrote "Ecology Lab Inc." for ECOLAB INC. | deterministic issuer-name guard (`78a76f0`), tightened by R9 | `test_issuer_names.py`, agent test |
| R6 | high | answers (L09) | A sentence called the cited fiscal-2025 10-K "the 2018 annual report" | report-year correction toward the cited report (`78a76f0`), tightened by R10; period-gap limitation unchanged | `test_answer_report_year.py`, agent test |
| R7 | high | capacity | With default settings the census grows the database to ~544 MB on Supabase (quota 500 MB) | `CII_INGEST_CHUNKERS`, `CII_DISCOVERY_TRACK_INACTIVE_FILINGS` (`56ee176`); measured 370 MB locally (~442 MB projected) | config and discovery tests; `FREE_TIER_CAPACITY_REPORT.md` |
| R8 | high | bootstrap | Build, verification and activation ran as one operation (no gate between them) | `CII_BOOTSTRAP_STAGE` (required), explicit `CII_BOOTSTRAP_ACTIVATE_INDEX`, generation check (`8d31cad`) | `test_the_stages_are_separate_...`, `test_the_bootstrap_role_does_nothing_without_...` |
| R9 | medium | answers | Name guard swallowed leading words ("Most Mosaic Company" → "Mosaic Co") and could rename other companies (Chemtura→Chemours, The Stephan Co.→Stepan) | only trailing words are replaced; a mention with an in-scope trailing name is left alone; rewrites only toward an issuer the sentence cites (`2abf1dd`) | `test_legitimate_text_and_uncited_issuers_are_never_rewritten` |
| R10 | low | answers | Report-year correction could falsify "the 2025 10-K says … first disclosed in the 2024 annual report" | rewrite only with a single report-year phrase (`2abf1dd`) | `test_unchanged_when_not_a_clear_misattribution` |
| R11 | medium | planning | The multi-year fix did not reach the fast path; "fiscal 2024 and 2025" / "fiscal years 2024 and 2025" computed one year; a qualitative question about revenue got a calculation and no retrieval | fast path uses every named year; year lists parsed; a retrieval step is added (`2abf1dd`) | `test_the_fast_path_calculates_every_named_fiscal_year`, `test_year_lists_...`, `test_a_qualitative_question_...` |
| R12 | medium | planner | 14 of 45 planned runs used the fallback and nothing recorded why | planner step error code + structured `planner_fallback` log with structural validation messages (`78a76f0`) | `test_a_fallback_plan_records_why_...` |
| R13 | medium | index identity | The manifest did not record the token budget; new indexes recorded generation 1 under the `e2` name | `dense_config.token_budget`, generation 2, build refuses a plan with another budget, bootstrap refuses an index id whose suffix disagrees (`8d31cad`) | staged-flow test |
| R14 | medium | census | No free-disk check before staging the 1.58 GB archive; a failed census continued with a partial universe | 2 GB free-space check; a failed census stops the corpus stage (`8d31cad`) | bootstrap tests |
| R15 | medium | backup tool | The export was not a consistent snapshot across tables; `verify-restore` emptied any target | accepted only if no table changed during the whole export; `--disposable-target` required (`2abf1dd`) | `test_supabase_logical_backup.py` |
| R16 | medium | deploy config | `deploy/render.yaml` claimed to be applied and to match the live configuration; it did not (live write gate e1 vs file e2; live UI timeout missing) | header corrected; values reconciled; free-tier settings added (`4248e5c`) | deployment artifact tests |
| R17 | low | tokenizer | The tokenizer revision was recorded as `unrecorded` | derived from the verified hash: revision `5c38ec7c…` (`c48edb3`) | `test_the_committed_tokenizer_is_identified_by_its_hugging_face_revision` |

## Findings from live acceptance on the deployed release (2026-11-30)

Found by driving the deployed application (Render `cii-web`, deploy `dep-dc6e1695efls738i63f0`, commit `6f7ccf8`,
serving `c2_v1_e2`) and joining every answer to its production run record. Each was traced to its cause in the run
record or the provider log, fixed with a regression test, merged through a CI-green PR and redeployed
(`dep-dc6emop7lnhs73eu04g0` / `dcca8fc`, `dep-dc6fi9uc6qcc73c3kog0` / `827e974`, `dep-dc6ftj56e07s73drobtg` / `43322c9`).
Record: `live_acceptance/` and `LIVE_ACCEPTANCE_REPORT.md`.

| # | Severity | Area | Finding | Fix (PR) | Test |
|---|---|---|---|---|---|
| R18 | high | planner (L02, L04, A04) | Industry-wide questions with nothing selected ended `GRAPH_DEADLINE_EXCEEDED`: the model's 12-issuer plan was cut off by the 400-token planner budget on both attempts (`planner_fallback`: output not valid JSON), and the fallback came too late to synthesize | with nothing selected and no company named, the one industry template (a single `hybrid_retrieve` over the industry scope) is applied directly, recorded as `plan_source = deterministic_fast_path`; budget unchanged ([#35](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/35)) | agent tests assert the fast path and no planner model call |
| R19 | medium | planner (fallback frequency) | 3 of 8 single-company plans (L03, L09, L12; later A07) were rejected only because the model wrote a CIK without leading zeros; each lost a repair call | `parse_plan` restores the 10-digit form of digit-only CIKs before validation; scope check unchanged ([#36](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/36)) | `test_ciks_written_without_leading_zeros_are_restored_and_still_scope_checked` |
| R20 | high | prompt budget (A01) | Ecolab question abstained with `LLM_CONTEXT_OVERFLOW`: `ceil(chars / 4)` undercounts digit-heavy tables for the served tokenizer (8 chunks: 5,122 estimated vs 6,412 real tokens; request 8,279 > 8,192) | prompt-packing estimate counts each digit and symbol as a token (max real/estimate 0.96 over 460 windows of three 10-Ks, was 2.21); the chunker's H §2 estimate unchanged ([#36](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/36)) | `test_the_prompt_token_estimate_counts_each_digit_and_symbol`; offline re-pack of the exact A01 chunks fits (6,099 tokens) |
| R21 | low | policy text (L14) | Chemours selected, Corteva named (catalogued by this release's census): the designed clarification said "no research-ready issuer that it refers to is selected", which is false | with a selection, the outside-selection rule uses `clarify_named_not_selected` ([#36](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/36)) | `test_a_selected_company_named_with_an_unselected_one_still_needs_clarification` |
| R23 | blocker | memory (UI journeys, pass 2) | Render killed the instance for memory twice (`oomKilled`, 512Mi, 03:14:38 and 03:54:21) and failed a health check once, each time when the Coverage dashboard opened: the dashboard and `/filings` loaded all 27,981 registered filings as models per request (+176 MB, 7.5 s, reproduced on a production-scale local copy) | filing store pages, counts and aggregates in SQL; dashboard 1.1 s / +14 MB locally, 17 s live with memory steady at ~446 MiB ([#37](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/37)) | registry conformance (in-memory and PostgreSQL), endpoint equivalence |
| R24 | medium | Filings & evidence (pass 3) | The processing-status filter took 86 s live (UI timeout 90 s): every public filing was hydrated to compute its state | filings without an index stage (27,877 of 27,981) are filtered by their stage columns in SQL; only the 104 with an index stage are checked against the serving index ([#38](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/38)) | rule equals `mapping.processing` for every stage combination; identical results before/after on production-scale data |
| R25 | high | planner fallback (L05, pass 3) | Dow and Eastman selected: the fallback planned Dow alone because "Eastman" is held by a deregistered namesake; the model then wrote "Eastman's … not provided", shown as a calculated value with Dow's figure | a selected issuer named by its distinctive first word stays a target; a figure-less sentence is not linked to a calculation ([#38](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/38)) | `test_a_selected_company_named_by_its_short_name_stays_a_target`, `test_a_calculated_sentence_without_a_figure_is_not_shown_as_a_calculated_value` |
| R22 | harness | acceptance tooling | The acceptance driver's second company pick was not filtered (L05, L13, A05), and the UI journey did not wait for a live answer labelled "Researching…" (dashboard step timed out under load) | driver re-opens the menu and types each name; journey waits out "Researching" (`846dd47`, `e622cb5`) | re-run in pass 2 |

## Known limitations accepted for this release (not fixed)

- **52/53-week fiscal years** (low): `answer.py` treats a period ending in the first week of January as the previous
  fiscal year, while the finance engine's label may use the calendar year of the period end. Only the period-gap note
  uses the answer convention; no chemical issuer in the corpus is known to have such a year end.
- **Stored plans are not re-planned** (low): a stored planner-v2 plan with another tokenizer id or budget fails with
  the reason code `dense_plan_generation_mismatch` instead of being re-planned. Production holds only planner-v1 plans
  (3,738, read-only SQL 2026-11-30), so this cannot occur for the e2 build; activation refuses such failures (R1).
- **`/filings` latency** (low): index completeness is computed per listed filing before pagination; a latency risk on
  the Free instance, measured in live acceptance.
- **Name guard residual risk**: a company whose name closely resembles the issuer a sentence cites could still be
  rewritten (e.g. a sentence citing Stepan that names The Stephan Co.).

## Areas reviewed with no substantive finding

Retrieval (dense hits rolled up to canonical chunks before fusion and de-duplication; citations take issuer,
accession and URLs from the filing registry), industry scope ordering, named-issuer adoption at ingress, broadening
(visitor filters kept), the request-scoped finance cache, dense-unit planner v2 (contiguous spans, no truncation),
migration 0018 (insert-only, `ON CONFLICT DO NOTHING`, idempotent, no duplicate codes), `Dockerfile.production`
(ships `config/`, including the pinned tokenizer).
