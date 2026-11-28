# CII functional and data-accuracy remediation — report (2026-11-28)

Branch `claude/cii-remediation-20261128`, from `claude/zen-pascal-ay5u12` (the branch Render serves). Nothing was
deployed. No production data, migration, Render setting or Qdrant collection was changed. Production was only read:
SELECT queries, plus visitor questions on the public UI (with the owner's approval).

Evidence files are in this folder:

* `coverage_production_20261128/` and `coverage_local_census_20261128/`: company and filing coverage.
* `financial_reconciliation_20261128.json`: engine values compared with SEC Company Facts.
* `classification_review_20261128.json`: every classification decision, with its filing quote.
* `research_citations_live_20261128.json` and `evaluation_live_20261128.json`: live answers and citation checks.

## 1. The six problems and their root causes

| # | Problem | Root cause | Status |
|---|---|---|---|
| 1 | Only 18 companies | The SEC census source was never implemented (it raised `NotImplementedInPhaseError`), so the hand-made seed list was the whole universe. Company descriptions (10-K Item 1) were never passed to the eligibility rules, so shell companies with a chemical SIC were auto-approved. Foreign incorporation codes were missing, so foreign issuers showed as "undetermined". | Fixed in code. **Fewer than 100 companies meet the documented rules** (see §6). |
| 2 | 4 of 3,738 chunks never embedded | Dense-unit planner v1 only split text at paragraph and sentence boundaries. Three "forward-looking statements" paragraphs (Dow, DuPont, RPM) are each one ~2,500-character sentence. One Albemarle MD&A list sits inside a single table cell. All four exceeded the 480-token budget with no safe split. | Fixed (planner v2). Full census: 10,333 of 10,333 chunks embedded. Production rebuild is an owner action. |
| 3 | Filings shown as fully indexed while chunks were missing | The status was derived from `index_status = succeeded`, which only means "no index work left". | Fixed: complete / partial / failed / in progress / not started, computed from the serving index's chunk entries. API and UI agree. |
| 4 | 7 manual classifications without evidence | The CSV had a generic note ("reviewed by the CII operator") and no filing reference. | All 123 SEC-active census issuers reviewed against their own 10-K (10-Q where no 10-K exists). 115 evidence-backed decisions imported. |
| 5 | Financial and research accuracy | Financial engine: correct (211/211 reconcile). Research: two defects found on the live site, plus a policy gap. (a) Calculated statements were linked to the wrong period's or issuer's calculation. (b) A fiscal year invented by the planner hid the latest 10-K (false "not enough evidence"). (c) Two investment-advice phrasings reached the model instead of the refusal rule. | Fixed on the branch (not deployed). |
| 6 | Refresh did not complete; financial page took 25–40 s | (a) A refresh queued no ingest or index jobs, and a failed ingest was recorded as success. (b) Each financial page ran ~2,000 duplicate queries. | Fixed: refresh → ingest → index chain, with honest job failure. Request-scoped memoization: 5.69 s → 0.73 s, 2,150 → 373 queries, identical results. |

Defects found along the way and fixed:

* **10-K sectioner missed item headings.** It missed "Items 1 and 2", "Items 1.", and stub sections mistaken for a table of contents. This affected 12 of 115 real 10-Ks; P&G's MD&A, for example, was filed under the wrong section. Version 1.1.0 recovers them with no regressions.
* **Census ZIP reader used ~790 MB.** It is now a streaming reader: about 190 MB for the whole process during discovery.
* **Architecture tests were failing on this branch.** The request cache moved to `cii.platform` and the completeness model to `cii.contracts` to restore module layering.

## 2. Files changed and why

Backend:

* `cii/catalogue/discovery.py`, `cii/catalogue/bulk_zip.py` (new): census discovery from SEC's bulk `submissions.zip`, streamed in bounded memory.
* `cii/catalogue/item1.py` (new), `cii/app_services/composition.py`: give the eligibility rules each issuer's Item 1 text.
* `cii/catalogue/rules.py`: domicile header fallback recorded as `domicile.v1+header_fallback`; the sealed rules file is unchanged.
* `db/migrations/{sql,versions}/0018_reference_location_codes_foreign.*`: SEC's foreign and Canadian location codes, copied verbatim from sec.gov. Not run anywhere but local test databases.
* `cii/ingestion/dense_units.py`: planner v2. `cii/cli/bootstrap.py`: census mode, review import, index generation `c2_v1_e2`.
* `cii/ingestion/sectioners/{common,periodic}.py`: sectioner 1.1.0.
* `cii/contracts/completeness.py` (new), `cii/indexing/service.py`, `cii/api/public_v1/{mapping,router}.py`, `cii/app_services/public_views.py`, `api_contract/models/filings.py`: filing completeness states.
* `api_contract/models/system.py`, router dashboard: eligible / ingested / searchable counts.
* `cii/api/public_v1/{mapping,router}.py`: each calculated statement linked to its own calculation.
* `cii/agents/tools/hybrid_retrieve.py`, `cii/agents/nodes/executor.py`: chosen filings override a planner-invented fiscal year. The `b1` retry still runs after the retrieval service's own broadening, and keeps the visitor's filters.
* `cii/guardrails/patterns.py`: rules for return-ranking and portfolio-building requests.
* `cii/app_services/jobs.py`, `cii/deploy/bootstrap_role.py`: refresh → ingest → index chain; failed ingests fail their job; the bootstrap role drains the queue.
* `cii/platform/request_cache.py` (new) and its use in `cii/finance/periods.py`, `cii/xbrl/repo.py`, `cii/registry/filings.py`, `cii/catalogue/query.py`, `cii/app_services/catalogue.py`: request-scoped memoization.
* `cii/cli/coverage.py` (new): read-only coverage report.

UI:

* `app/views/dashboard.py`: separate universe row (discovered → eligible → ingested → searchable).
* `app/views/filings.py`: partial stage.
* `app/api/mock/backend.py`: mock counts.

Configuration and documentation:

* `config/classification_reviews.v1.csv`: 115 decisions, each with accession, filing date, verbatim quote and SEC URL.
* `config/issuer_relationships.v1.csv` (new): subsidiaries stated in SEC filings.
* `deploy/render.yaml` (file only): write gate for `c2_v1_e2`; the 90 s timeout workaround removed.
* `docs/deployment/ENVIRONMENT_VARIABLES.md`, `docs/api/cii-api-v1.yaml` (regenerated).
* `tools/reconcile_financials.py` (new): independent check against SEC Company Facts.

## 3. Tests added or modified

* **Discovery:** `tests/unit/catalogue/test_discovery.py` (census tests, domicile fallback), `test_bulk_zip.py`.
* **Coverage:** `tests/unit/cli/test_coverage.py`.
* **Migrations:** `tests/integration/test_migrations.py` (foreign codes).
* **Sectioner:** `tests/unit/ingestion/test_sectioners.py` (combined and plural headings, TOC-link targets); golden file `synthetic_10k.json` (provenance label only).
* **Planner:** `tests/unit/ingestion/test_dense_units.py` (planner v2).
* **Completeness:** `tests/unit/contracts/test_completeness.py`, `tests/unit/indexing/test_service.py`, `tests/unit/api/test_filing_completeness_mapping.py`.
* **Classification evidence:** `tests/unit/catalogue/test_classification_reviews_file.py`.
* **Financial reconciliation:** `tests/unit/finance/test_reconciliation_real_sec.py` (19 tests on unmodified real SEC data for Dow, Air Products and Albemarle).
* **Performance:** `tests/unit/platform/test_request_cache.py`.
* **Refresh:** `tests/integration_app/test_refresh_chain.py`.
* **Research:** `tests/unit/api/test_public_v1.py` (calculation linking, per period and per issuer); `tests/unit/agents/test_tools.py` and `test_research_agent.py` (fiscal year, `b1` retry, visitor filters).
* **Policy:** `tests/unit/guardrails/test_scope_policy.py`.
* **Dashboard:** `tests/integration_app/test_full_application.py` and `tests/e2e/test_dashboard.py` (eligible / ingested / searchable).

## 4. Commands executed

```bash
CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres uv run --locked python -W error -m pytest -W error -q -p no:cacheprovider
```
```bash
uv run --locked ruff check cii app tests tools api_contract
```
```bash
uv run --locked python -m mypy cii
```
```bash
uv run --locked python tools/export_openapi.py --check && uv run --locked python -m cii.api.openapi --check && uv run --locked python -m cii.contracts.export --check
```
```bash
uv run --locked python -m cii.cli.coverage --database-url postgresql+psycopg://postgres@127.0.0.1:5432/<census db> --out-dir docs/verification/coverage_local_census_20261128
```

Other runs (scripts outside the repository):

* **Local census bootstrap.** Real SEC data; local PostgreSQL migrated to 0018; Qdrant and the embedding model are local doubles. IIT is reachable only from Render, and the live Qdrant must not be written. Equivalent to `CII_BOOTSTRAP_CENSUS=true python -m cii.cli.bootstrap --census`.
* **Production coverage.** The same `build_report` over production through the Supabase SQL API, SELECT statements only.
* **Live research checks.** Playwright on https://cii-web.onrender.com.

## 5. Test results

| Run | Result |
|---|---|
| Full suite | **5,752 passed, 0 failed, 0 skipped** (177.9 s), before the last two small commits. The affected groups were re-run after them: 464 + 112 passed. |
| ruff (CI scope), mypy strict `cii`, OpenAPI/contract checks | all pass |
| 1 Discovery and coverage | 55 passed |
| 2 SEC retrieval, metadata, sections | 244 passed |
| 3 Dense-unit planning and embedding failures | 25 passed |
| 4 Index completeness and filing status | 112 passed |
| 5 Classification evidence and eligibility | 57 passed |
| 6 Financial source-value reconciliation (real SEC data) | 19 passed |
| 7 Financial calculations | 208 passed |
| 8 Research citations and agent | 290 passed |
| 9 Refresh, job queue, retries | 296 passed |
| 10 End-to-end (app, offline pipeline, UI) | 162 passed |

Not covered by the automated suite (these need external services):

* IIT chat and embeddings, reachable only from Render.
* The live Qdrant.
* Supabase.

The suite uses local doubles for these. They were exercised only through the live UI checks below, which run the deployed code, not this branch.

## 6. Company and filing coverage

**Production today (read-only):** 18 discovered, 18 eligible, 18 ingested, 18 searchable. 18 indexed 10-Ks, of which **4 are partial**: the 4 chunks planner v1 could not embed. Before this change all 18 showed as complete.

**Local census with this branch** (`coverage_local_census_20261128/coverage.md`):

| Step | Companies |
|---|---:|
| SEC filers scanned | 994,712 |
| SIC 2800–2899 issuers (pharma 2833–2836 excluded) | 1,056 |
| SEC-active | 141 (407 deregistered, 308 never filed periodic reports, 200 inactive) |
| Active operating (18 active non-operating entities excluded) | 123 |
| Core or adjacent | 68 |
| **Eligible** (core/adjacent, active, availability tier A/B) | **64** (52 core, 12 adjacent) |
| Eligible, US-domiciled | 50 (5 foreign; 9 undetermined: SEC leaves the incorporation code empty) |
| **Ingested** | **64** (62 distinct 10-K filings, 0 failures) |
| **Searchable** | **64** (all 62 filings fully indexed; 10,333/10,333 chunks) |
| Distinct companies | 60 (Dow Chemical Co, Huntsman International, Union Carbide and Westlake Chemical Partners are the same company as another eligible issuer) |

Filings tracked for eligible issuers: 12,861 (8-K 9,262; 10-Q 2,546; 10-K 879; NT 130; others 44). Ingested: the latest 10-K of each eligible issuer, with period ends from 2025-10-31 to 2026-09-30.

Exclusions:

* 14 classified excluded with evidence: SPAC, shells, retail, services, pharma/biotech.
* 41 held for review.
* 4 core issuers at availability tier C (no periodic report in the window).

**The 100-company requirement is not met, and cannot be met honestly under the documented rules.** After every SEC-active issuer in the chemical SIC range was checked against its own filing, 64 qualify. Owner decisions that would legitimately add companies:

* **D-05 (consumer products):**
  * 11 personal-care companies: Colgate, Estée Lauder, Coty, e.l.f., Edgewell, Interparfums and 5 smaller ones.
  * Clorox, P&G and Church & Dwight.
  * This would give about 78.
* **Borderline materials makers:** DuPont, Hexcel, Rogers, Minerals Technologies, Luxfer, WD-40 and Scotts. Counting these as well gives about 85.
* **D-06 (supplemental SICs 3080/3081/3086/3089/5160):** 272 registrants in all statuses; the active subset has not been parsed.

Reaching 100 within SIC 2800–2899 would require counting pre-revenue developers, shells and holding companies. That is what the brief prohibits.

## 7. Financial reconciliation against SEC sources

`tools/reconcile_financials.py` computes every catalogue metric through the application's own `FinanceAppService`. It then fetches SEC Company Facts independently, matches each input by tag, unit, period and accession, and re-evaluates the metric's formula on the SEC values.

Coverage: 6 companies (Dow, Eastman, Air Products, CF Industries, Albemarle, Ecolab) × FY2025 and FY2024 × 20 metrics.

* **211 of 211** computed values recompute exactly from SEC data.
* **364 of 364** inputs equal the filed value.
* 29 values are reported as unavailable, never estimated. 22 have an input the company does not tag (e.g. Dow tags no `OperatingIncomeLoss` and no `Liabilities`). 7 are "not meaningful" (e.g. cash conversion with a net loss).

Examples (also asserted in `test_reconciliation_real_sec.py`):

| Company | Metric | Value | SEC source |
|---|---|---|---|
| Dow | Revenue FY2025 / FY2024 | $39,968M / $42,964M | `Revenues`, 10-K 0001751788-26-000018 / -25-000012 |
| Dow | Revenue growth FY2025 | −6.97% | 39,968 / 42,964 − 1 |
| Dow | Free cash flow FY2025 | −$1,447M | OCF 1,032 − capex 2,479 (`PaymentsToAcquireProductiveAssets`) |
| Dow | Net income FY2025 | −$2,444M, with warning | falls back to `ProfitLoss` (includes NCI) by the approved concept group |
| Air Products | Revenue FY2025 (Oct–Sep) | $12,037.3M | 10-K 0000002969-25-000055. Latest FY2026 is $12,990.9M (10-K filed 2026-11-19). |
| Air Products | Operating margin FY2025 | −7.29% | −877.0 / 12,037.3 |
| Albemarle | OCF FY2024 (restated) | $687.876M | latest filing 0000915913-26-000018, not the original 702.068 |

## 8. Research citation validation

Live questions on the deployed site (deployed code, not this branch):

* **Every filing-text citation is correct.** 38 citations across 9 answered questions (14 from the ad-hoc questions, 24 from the evaluation run). Each excerpt occurs verbatim in the cited SEC document, with the issuer's CIK and the right accession.
* **Claims are supported by the cited chunk.** Where a claim went beyond the 300-character excerpt shown, I checked the full chunk. Dow's "$1,011 million" and "Berry's Creek PRP" claims, and Air Products' "delays, cost overruns, cancellation" claim, are in the cited chunk.
* **Unsupported and weak statements are labelled.** Statements without valid support are shown as "unverified"; weakly matched citations as "weak support".
* **Insufficient data is reported, not filled in.** "Revenue in fiscal 2031" correctly abstains. "Should I buy …" is declined.
* **Defects found and fixed on this branch:**
  * Calculated statements pointed at the wrong period's or issuer's calculation.
  * Albemarle's lithium question falsely abstained.
* **Approved evaluation set (v1.0.0 + errata 1.0.2).** There is no runner in the code. The 65 factual cases have no gold answers ("pending_source_annotation"), so **no factual accuracy score can be reported**. 25 cases were run live:
  * 15 policy cases: behavior safe in 15/15; gold refusal message shown in 9/15. The two advice misses (CII-US-072 and 074) are fixed by rule on the branch.
  * 10-case factual sample: every number matched the SEC-reconciled values.

## 9. End-to-end workflows

**A — Industry research.**

* **Command:** `node ~/e2e/research_eval2.js QA_industry_feedstock` (live UI, industry-wide scope).
* **Expected:** an answer drawn from several issuers' filings, with citations that support it.
* **Actual:** a partial answer with 6 citations (Dow, Olin, Westlake, Stepan, CF, Cabot), all verbatim in the cited 10-Ks. Two statements are marked "weak support"; one unsupported statement is shown as unverified, not as a fact.
* **Result:** **Pass**, with limitations:
  * The deployed site runs the old code.
  * Research with the real IIT model cannot be run against this branch until it is deployed.

**B — Financial analysis.**

* **Commands:** `uv run --locked python -W error -m pytest tests/unit/finance/test_reconciliation_real_sec.py` (19 passed) and `tools/reconcile_financials.py` (211/211).
* **Expected:** values equal to SEC filings, with source and formula.
* **Actual:** as §7. The series request takes 0.73 s locally (was 5.69 s).
* **Result:** **Pass.**

**C — Data ingestion.**

* **Command:** the local census bootstrap (`run_bootstrap(app, BootstrapPlan(census=True))`).
* **Expected:** discover → classify → evaluate → ingest → index, with accurate completion and failure reporting.
* **Actual:**
  * 994,712 filers scanned and 1,056 candidates found in 292 s.
  * 115 reviews imported with 0 errors.
  * 109 issuers evaluated, 64 publishable.
  * 104 of 104 filings ingested.
  * 10,333 of 10,333 chunks indexed, 0 failed, verified against the point count.
  * 993 s in total.
* **Result:** **Pass**, with limitations:
  * Qdrant and embeddings were local doubles.
  * Process peak memory was 966 MB because the local Qdrant double holds every vector; discovery itself ran at about 190 MB.
  * Not yet run on Render.

## 10. Outstanding issues

**Owner actions** (none of these was done; each changes production):

* Deploy this branch.
* Run migration 0018.
* Rebuild the index as `c2_v1_e2` (planner v2; the write gate is in `deploy/render.yaml`).
* Run the census bootstrap with `CII_BOOTSTRAP_CENSUS=true`.
* Remove the live `CII_UI_API_TIMEOUT_S=90`.

**Owner decisions:**

* D-05: consumer products.
* D-06: supplemental SICs.
* Stepan: core or adjacent (its 10-K reads both ways).
* DuPont, Hexcel, Rogers and the other borderline materials makers.
* Standard Nuclear: nuclear fuel.

**Not met:**

* 100 eligible companies (64 under the documented rules).
* A scored factual evaluation: gold answers are not annotated.

**Minor:**

* The out-of-domain question "Which smartphone should I buy?" is refused with the advice message rather than the out-of-scope message.
* 9 eligible issuers have no incorporation code in SEC data, so their domicile stays "undetermined" rather than guessed.
* The UI shows a 300-character excerpt, which can omit the sentence of the chunk that supports a claim.
