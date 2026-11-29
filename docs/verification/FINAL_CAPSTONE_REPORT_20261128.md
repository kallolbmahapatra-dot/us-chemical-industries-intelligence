# CII capstone: final company universe and UI integration — report (2026-11-28)

Branch `claude/cii-final-capstone-integration-20261128`, based on `claude/cii-remediation-20261128`, with the
chat-first UI of PR #30 merged in. Nothing was deployed. The deployed branch `claude/zen-pascal-ay5u12`, PR #29 and
PR #30 were not changed, merged or closed. No production data, Render setting or Qdrant collection was touched.
The remediation branch has no pull request of its own: its commits reach the deployed branch through this work.

**Result in one paragraph.** A full run of the application pipeline on real SEC data produced **107 eligible issuers,
all 107 ingested and searchable, which are 101 distinct companies (51 core, 50 adjacent)**. The run was local: real
SEC EDGAR and a real PostgreSQL database, but stand-ins for Qdrant, the embedding provider and the chat model. The
threshold of 100 distinct companies is met with a margin of one, and it depends on judgment calls that are listed in
§1.4. The deployed site still shows its old catalogue until the owner runs the steps in §13.

Evidence files (all in `docs/verification/`):

| File | Content |
|---|---|
| `coverage_final_census_20261128/coverage.{md,json}` | Every company: CIK, name, ticker, SIC, domicile, tier, classification, discovery source, filings, index state |
| `classification_review_final_20261128.json` | Every classification decision with its filing quote, URL and accession (164 entries) |
| `final_capstone_20261128/pipeline_run.json` | Workflow C: the stages of the pipeline run and every filing ingested |
| `final_capstone_20261128/refresh_chain.jsonl` | Refresh → ingest → index through the job queue, including a simulated SEC outage and its retry |
| `final_capstone_20261128/financial_reconciliation.json` | Workflow B: 35 companies × 2 fiscal years × 20 metrics against SEC Company Facts |
| `final_capstone_20261128/research_citations.json` | Workflow A: 16 questions, every citation checked against the SEC document |
| `final_capstone_20261128/ui/` | Workflow D: screenshots and measurements at 1440, 820 and 390 px, against the live local backend |
| `final_capstone_20261128/test_results.txt` | Full test suite output |

## 1. Company universe

### 1.1 Funnel (final local census run, rules v1.2)

| Step | Count | Meaning |
|---|---:|---|
| SEC filers scanned | 994,712 | every entry of SEC's bulk `submissions.zip` |
| Discovered | 1,355 | SIC 2800–2899, the six supplemental SICs, and 16 nominations |
| Active operating | 155 | files periodic reports now, entity type "operating" |
| Core or adjacent | 108 | classified from the company's own 10-K |
| **Eligible** | **107** | core or adjacent, SEC-active, availability tier A or B |
| **Ingested** | **107** | at least one filing fetched and parsed |
| **Searchable** | **107** | at least one filing complete in the serving index |
| **Distinct companies** | **101** | co-registrants and subsidiaries counted once (51 core, 50 adjacent) |

The one core company that is not eligible is Enlightify Inc. (availability tier C). One active issuer is undecided
(CS Diagnostics Corp., §3). 46 active operating issuers are excluded by review (§3).

Counted once (6 issuers): Huntsman International LLC (co-registrant of Huntsman Corp), EIDP, Inc. (Corteva), The Dow
Chemical Company (Dow Inc.), Union Carbide (wholly owned by Dow), Westlake Chemical Partners LP (controlled by
Westlake Corp), Kronos Worldwide (majority-owned by Valhi). The basis and the filing evidence of each link are in
`config/issuer_relationships.v1.csv` and in the coverage report.

### 1.2 Where the 101 distinct companies come from

| Discovery source | Core | Adjacent | Total |
|---|---:|---:|---:|
| SIC 2800–2899 | 46 | 34 | 80 |
| Supplemental SICs (2990, 3080, 3081, 3086, 3089, 5160) | 2 | 3 | 5 |
| Nominated (other SIC, evidence in the company's 10-K) | 3 | 13 | 16 |
| **Total** | **51** | **50** | **101** |

Domicile of the 101: 85 incorporated in a US state, 6 incorporated abroad but filing 10-Ks as US-listed domestic
filers (Axalta, Linde, Luxfer, LyondellBasell, Trinseo, Tronox), 10 undetermined (§13). Availability tier: 97 A, 4 B.

### 1.3 Discovery beyond SIC 2800–2899

The supplemental SICs were investigated on SEC's own data, not assumed:

| SIC | Description | Discovered | Active operating 10-K filers | Core or adjacent after review |
|---|---|---:|---:|---|
| 2990 | Miscellaneous petroleum and coal products | 11 | 2 | Quaker Houghton (core). Valvoline excluded (service centres) |
| 3080 | Miscellaneous plastics products | 49 | 1 | none (Lightwave Logic: pre-commercial) |
| 3081 | Unsupported plastics film and sheet | 26 | 1 | none (NewHydrogen: pre-commercial) |
| 3086 | Plastics foam products | 19 | 1 | none (Advanced Drainage Systems: finished pipe) |
| 3089 | Plastics products, not elsewhere classified | 136 | 9 | Entegris, Core Molding (adjacent). 7 excluded (finished products) |
| 5160 | Wholesale, chemicals and allied products | 42 | 2 | Ashland (core), Hawkins (adjacent) |

These SICs add only five companies because most of their registrants no longer file, and most that do make finished
plastic articles. So the SIC is not treated as evidence: every company in them was read and classified, and 11 of 16
were excluded.

Companies whose SEC SIC lies outside all of these ranges cannot be found by a SIC scan. They are listed in
`config/issuer_nominations.v1.csv` (16 rows), each with a quote from its own 10-K. A nomination only adds the company
to the catalogue; it then passes the same eligibility rules and review as every other issuer. Candidates were found
with EDGAR full-text search and by reading filings. Examples: Sherwin-Williams (SEC SIC 5200, retail), Corteva (0100,
agriculture), Intrepid Potash (1400), Koppers (2400), Qnity Electronics (3674).

### 1.4 How firm the count is

The margin over 100 distinct companies is one. These inclusions are defensible but could reasonably be decided the
other way; each is recorded as *adjacent*, never core, with its quote:

* A chemical line that is not the whole business: CSW Industrials, Luxfer, Compass Minerals, TETRA Technologies,
  Calumet.
* Polymer and specialty-materials makers rather than chemical producers: Mativ, Magnera, Unifi, Core Molding, Park
  Aerospace, Aspen Aerogels.
* Very small companies with a real product: Purebase, BioLargo, Longevity Health, ASP Isotopes.

Considered and **not** included, although including them would have widened the margin: United States Lime &
Minerals, Oil-Dri, Avery Dennison, Materion, United States Antimony, 5E Advanced Materials, Tredegar, MP Materials,
Universal Display (reasons in the review file, status `not_nominated`), and the 46 excluded issuers in §3.

If a reader rejects two of the borderline inclusions, the count is below 100. The rules were not relaxed to avoid
that: the count is what the evidence supports.

## 2. Core and adjacent breakdown

Eligible issuers by business category (107 issuers; the 6 duplicates are all core):

| Core | Issuers | Adjacent | Issuers |
|---|---:|---|---:|
| Specialty chemicals | 20 | Personal care and consumer products | 8 |
| Industrial organic | 10 | Soaps, detergents, cleaning | 6 |
| Agricultural chemicals | 9 | Specialty chemicals | 6 |
| Industrial inorganic | 9 | Plastics, resins, elastomers | 5 |
| Plastics, resins, elastomers | 8 | Specialty ingredients | 5 |
| Adhesives and sealants | 1 | Paints and coatings | 4 |
| | | Agricultural chemicals | 3 |
| | | Industrial gases | 3 |
| | | Industrial inorganic | 3 |
| | | Plastics conversion | 3 |
| | | Chemical distribution | 2 |
| | | Adhesives and sealants, surface-active agents | 2 |
| **Core total** | **57** | **Adjacent total** | **50** |

The three categories are applied as the brief defines them. *Core*: the company itself manufactures chemicals as its
principal business. *Adjacent*: a defensible chemical-related business (industrial gases, coatings, specialty
materials, chemical-based consumer products, distribution with own processing). *Excluded*: everything else.

The category list is fixed by the database schema, so no category was added. Rules v1.2 instead records which
outcomes a reviewer may choose per category (`manual_review_outcomes` in `config/eligibility_rules.v1.2.yaml`), and
the import rejects any other combination. The sealed rules file v1.1 is unchanged and still test-enforced.

## 3. Classification evidence

`config/classification_reviews.v1.csv` holds 154 decisions: 58 core, 50 adjacent, 46 excluded. Each row has the
accession number, the SEC URL and a quote from the company's own 10-K. Every quote was fetched again from sec.gov and
matched verbatim (`quote_verified_verbatim: true` for all 154 in the review file).

* 77 decisions of the first remediation are preserved unchanged.
* The 38 decisions that the first remediation had deferred (`review_required`) are now decided: 20 adjacent, 1 core
  (Valhi), 17 excluded. The former decision of each is kept in the review file (`previous_decision`).
* 39 decisions are new: 16 nominations, 16 issuers of the supplemental SICs, 7 issuers new in this census.
* One issuer stays undecided: CS Diagnostics Corp. Its 10-K has no business description (Item 1 is incorporated by
  reference). It is `review_required` by rule and not eligible.

Why issuers are excluded (46): no commercial operations, or a shell (17); business not chemical, or only marginally
(8); biotech or supplements (6); finished plastic products (6); services or technology licensing (5); reselling (2);
retail (2).

SEC identity is validated by the pipeline for every issuer: CIK, current name, tickers, SIC, entity type, reporting
status and latest filing come from SEC's submissions data, and an issuer is only eligible while it files periodic
reports.

## 4. Filing coverage and reporting periods

| Form | Ingested filings | Period ends | Notes |
|---|---:|---|---|
| 10-K | 104 | 2025-10-31 to 2026-09-30 (82 in 2025, 22 in 2026) | the latest annual report of every eligible issuer; 3 combined reports cover two issuers each |
| 10-Q | 2 | 2026-06-30, 2026-09-30 | Dow, ingested through the refresh chain (§12) |

Tracked filings of the eligible issuers: 20,613 (1,426 10-K, 4,109 10-Q, 14,805 8-K and others). The capstone corpus
holds the latest 10-K per company; older annual reports, 10-Qs and 8-Ks are tracked but not ingested (§13).
Financial facts are not limited to the ingested filing: SEC Company Facts are loaded for every eligible issuer
(between 183 and several thousand facts each), so multi-year metrics are available.

## 5. Financial reconciliation (Workflow B)

35 companies beyond the original six: 14 core and 21 adjacent, including 10 nominated and 4 from supplemental SICs.
Fiscal years 2025 and 2024, 20 metrics each. Engine results were compared with values fetched independently from SEC
Company Facts.

| Measure | Result |
|---|---:|
| Metric rows | 1,400 |
| Computed values | 1,247 |
| Computed values equal to an independent recomputation from SEC values | 1,247 of 1,247 |
| Inputs with a filed fact, equal to the SEC value | 2,255 of 2,255 |
| Not computable, input not reported by the company | 98 |
| Not meaningful (for example growth from a negative base) | 35 |
| Refused: no periodic report covers the period | 20 |

Missing values are shown as unavailable, never as zero. The 20 refusals are Qnity Electronics for fiscal 2024: it
was spun off in 2025 and has no report for that year. Each row records period, unit, source filing and accession.

Two behaviours a reader should know (both kept from the first remediation, both flagged in the UI as
`RECAST_VALUES`): a prior-year value shown on its own comes from that year's 10-K as first reported, while
year-over-year growth uses the comparative figure in the current 10-K. For LyondellBasell and DuPont these differ
after divestitures.

## 6. Research and citation verification (Workflow A)

16 questions were asked through the public API (the same client the UI uses) against the 107-issuer local corpus.

| Check | Result |
|---|---:|
| Questions that behaved as expected | 16 of 16 |
| Citations checked against the SEC document | 37 |
| Quoted excerpt found verbatim in the cited SEC document | 37 of 37 |
| Citation under the cited accession, in the cited issuer's EDGAR directory, issuer in scope | 37 of 37 |
| Answer statements with a citation | 37 of 37 |
| Statement is one verbatim run of the cited SEC document | 33 of 37 (3 more ≥ 97 %, 1 spans a table) |

* Industry-wide questions with no company selected were answered from companies chosen by relevance, not from the
  original six: Ecovyst, Sensient, Rayonier Advanced Materials, Westlake, CF Industries, Air Products.
* Company questions were answered for core, adjacent, nominated and supplemental-SIC companies: Dow,
  Sherwin-Williams, Corteva, Quaker Houghton, Entegris, Colgate-Palmolive, Procter & Gamble, Linde, Air Products,
  Mosaic, CF Industries, Ecolab, Albemarle, Chemours.
* Honest refusals: a question with no evidence in the filings abstained (`insufficient_evidence`); a company that is
  not research-ready was not replaced by other companies (`no_research_ready_issuer`); investment advice was refused.

**What this does and does not show.** The chat model in this run is a deterministic stand-in that quotes sentences
from the retrieved passages. It verifies scope selection, retrieval, citation mapping, the guardrails and
abstention. It does not verify the prose of the production language model.

Defects found by this workflow and fixed on this branch:

1. A question with no company selected was refused unless it contained a word such as "industry". The chat-first UI
   promises the opposite. Such a question is now answered from the research-ready catalogue.
2. With more research-ready companies than the 12-company scope, an industry question was answered from the 12 most
   recently filed companies, whatever the topic. The scope is now filled with the companies whose filings match the
   question (one lexical search per 12 companies, no model call); the cap of 12 is unchanged.
3. Names collided with deregistered namesakes in the census catalogue ("Linde Inc" next to "Linde plc"; "CF
   Industries, Inc."). Mentions now match only issuers that still report, and a selected company settles its own name.
4. A question that names research-ready companies ("What does Ecolab sell?") now works without picking them first.

## 7. Indexing completeness

| Measure | Result |
|---|---:|
| Chunks queued for the serving index `c2_v1_e2` in the bootstrap | 17,211 |
| Upserted, failed | 17,211, 0 |
| Index verification (points, payload, text hashes) | 17,211 of 17,211, 0 mismatches |
| After the refresh chain (Core Molding 10-K, two Dow 10-Qs) | 17,499 points for 17,499 expected chunks |
| Ingested filings of eligible issuers by index state | 106 complete, 0 partial, 0 failed |
| Filings with an error, quarantined filings | 0, 0 |

33 chunks are not in the index by design: they belong to the one filing of the undecided issuer (CS Diagnostics),
which is parsed but not published. The dense-unit planner v2 and the filing completeness states of the first
remediation are unchanged and were exercised by this run.

These numbers describe the pipeline and its bookkeeping against a local stand-in with the Qdrant HTTP API. They are
not a measurement of the live Qdrant service or of the production embedding provider.

## 8. UI at three widths (Workflow D)

The PR #30 redesign is merged, not re-implemented. A Playwright journey ran against Streamlit connected to the live
local backend (107 companies), with real iPad and iPhone user agents:

| Viewport | Checks passed |
|---|---:|
| Desktop 1440 × 900 | 25 of 25 |
| Tablet 820 × 1180 | 25 of 25 |
| Phone 390 px wide (iPhone 13) | 28 of 28 |

The journey: the assistant is the landing page; the composer is locked until the full visitor advisory is accepted;
it then stays pinned to the bottom; an industry-wide question is answered with no company selected, sources under
the answer; Scope & filters stays reachable, a company is picked and asked about; New chat empties the conversation;
sidebar navigation opens the dashboard. On the phone the sidebar starts collapsed and closes after navigation.
Layout checks at every width: no horizontal overflow, no message wider than the viewport, composer usable, and on the
phone touch targets of at least 44 px. The same journey also passes against the mock backend.

Screenshots: `final_capstone_20261128/ui/{desktop,tablet,mobile}/`, measurements in `ui/results.json`.

Integration notes:

* One merge conflict (`app/views/dashboard.py`): both sides are kept. The dashboard shows the redesign's layout and
  the remediation's separate counters: discovered, eligible, ingested, searchable.
* Fixed after measuring in a browser: phone touch targets were 41 px (2.75 rem at a 15 px base), now 44 px.
* Dashboard counters corrected: "Discovered" showed the 109 listed issuers, now the 1,355 discovered; "Latest
  catalogue refresh" always showed "never", now the latest successful availability check.
* Streamlit architecture, the advisory text and its acceptance semantics are unchanged.

## 9. Changed files

Compared with the deployed branch (this includes the first remediation): 154 files, about 67,800 lines added.
Of these about 30,300 are evidence under `docs/verification`, about 32,400 are tests and test fixtures, and about
5,200 are code, configuration and documentation. Compared with the remediation branch: 98 files.

Backend:

* `config/eligibility_rules.v1.2.yaml` (new), `cii/catalogue/rules.py`, `cii/catalogue/eligibility.py`: rules v1.2,
  supplemental SICs, nominations, permitted review outcomes per category.
* `config/issuer_nominations.v1.csv` (new), `config/classification_reviews.v1.csv`: 16 nominations, 154 decisions.
* `cii/cli/bootstrap.py`, `cii/deploy/bootstrap_role.py`: nominations step, review import.
* `cii/agents/industry_scope.py` (new), `cii/agents/nodes/planner.py`, `cii/agents/nodes/ingress.py`,
  `cii/guardrails/scope_policy.py`, `cii/guardrails/patterns.py`, `cii/catalogue/query.py`, `cii/catalogue/api.py`:
  the four research fixes of §6.
* `cii/api/public_v1/router.py`, `cii/app_services/public_views.py`, `api_contract/models/{research,system}.py`,
  `docs/api/cii-api-v1.yaml`: dashboard counters, contract descriptions.
* `cii/cli/coverage.py`: distinct ingested and searchable companies, category and discovery-source breakdown.
* `cii/api/openapi.py`: the exported contract no longer depends on the Python version.

UI: everything of PR #30 (`app/`), plus `app/views/dashboard.py` (both counter rows), `app/theme/components.css` (touch targets) and wording in `app/views/{research,explorer}.py` and `app/components/answer.py` for the relevance-based scope.

Tools: `tools/local_census.py` (local pipeline, refresh chain, API server), `tools/verify_research.py`,
`tools/ui_browser_check.js`, `tools/reconcile_financials.py`, `tools/dev_synthetic_backend.py`.

Tests: new or extended in `tests/unit/{catalogue,cli,agents,guardrails}`, `tests/integration_app`, `tests/e2e`.

Database migrations: **migration 0018 is included in this PR** (correction of 2026-11-28: an earlier version of this
line said no migration was added, which contradicted the diff). `db/migrations/sql/0018_reference_location_codes_foreign.sql`
and its Alembic revision `db/migrations/versions/0018_reference_location_codes_foreign.py` (revision `0018`, down revision
`0017`, forward-only) came with the first remediation branch. It only inserts 253 SEC EDGAR Canadian-province and country
codes into `cii.ref_edgar_location_code` (`ON CONFLICT (code) DO NOTHING`; no existing row is changed), so that a
foreign-incorporated issuer resolves to `us_domiciled = false` instead of "not determined". It has been applied to local
and CI disposable databases only, never to production. Details and execution evidence:
`docs/verification/FINAL_CORRECTIONS_REPORT_20261129.md`, Correction D.

Not changed: the sealed rules v1.1, the planner v2, the finance engine.

## 10. Commits and branches

| Branch | Role | Head |
|---|---|---|
| `claude/zen-pascal-ay5u12` | deployed, PR base, untouched | `3eba71e` |
| `claude/cii-remediation-20261128` | first remediation (no pull request of its own), untouched, fully contained | `6fe01b9` |
| `claude/laughing-mendel-d06y9i` | PR #30 (chat-first UI), untouched, fully contained | `a8574b3` |
| `fix/0014-supabase-role-membership-20261127` | PR #29 (hosting, migration 0014), untouched; already part of the deployed branch | `d4dbab9` |
| `claude/cii-final-capstone-integration-20261128` | this work | see the PR |

Commits of this work, oldest first: `d5ddef8` rules v1.2, supplemental SICs, nominations, reviews · `cfa9015` merge
of PR #30 · `ebc2242` touch targets, browser journey · `067dc44` verification tools, stable OpenAPI export ·
`a4fb8f2` relevance-based industry scope · `40141b1` chat-first scope fixes, honest counters · `a17c50e` final
evidence, report, dashboard refresh time. No commit was rewritten and nothing was force-pushed.

## 11. Test results

Full record: `final_capstone_20261128/test_results.txt`. Python 3.12.3, warnings as errors.

**Passed**

| What | Result |
|---|---|
| Full suite with a local PostgreSQL 16 (conformance, migrations, job queue, end-to-end PostgreSQL) | 5,829 passed, 0 failed, 0 skipped |
| Same suite without PostgreSQL (the CI `unit-tests` mode) | 5,671 passed, 158 skipped |
| Lint (ruff), strict mypy (240 files), three contract checks, `uv lock --check`, compose validation | all pass |
| OpenAPI contract test on Python 3.13 | 7 passed |
| Browser journey, live local backend | 25/25, 25/25, 28/28 checks (desktop, tablet, phone) |
| Browser journey, mock backend | 24/24, 24/24, 27/27 checks |
| Research verification, financial reconciliation, pipeline run, refresh chain | see §5–§7 and §12 |

Tests added or extended for this work cover: rules v1.2 and supplemental SICs, nominations, permitted review
outcomes, the committed review file, bootstrap with nominations, the coverage report, relevance-based industry scope,
the scope policy, mention resolution with deregistered namesakes, named-company questions, dashboard counters, the
merged dashboard layout, and the local harness.

**Failed.** None in the final run. Failures met during the work: one baseline test on Python 3.13 only (fixed); the
phone browser journey twice, caused by the script's own full-page screenshot under phone emulation and not
reproducible with real scrolling or a viewport resize (script fixed); three unexpected refusals in the first research
run, which were the real defects of §6 (fixed, with tests).

**Skipped.** None with PostgreSQL. Without it, 158 tests that need a database.

**Not run.** GitHub Actions: its triggers do not include pull requests into `claude/zen-pascal-ay5u12`, so the same
commands were run locally. The CI security-scans job (no dependency was added or changed). Safari/WebKit and physical
devices (phone and tablet were emulated in Chromium with device user agents). Load tests.

**Requires an external service, not validated.** The live Qdrant service, the production embedding provider, the
production chat model, Cloudflare R2, the production PostgreSQL and the Render deployment. Local stand-ins do not
validate them.

## 12. Workflow results

| Workflow | Result | Evidence |
|---|---|---|
| A. Industry research | Passed locally, with the limits stated in §6 | `research_citations.json` |
| B. Financial analysis | Passed: 1,247 of 1,247 computed values reconcile | `financial_reconciliation.json` |
| C. Data pipeline | Passed locally: discovery → eligibility → classification → retrieval → extraction → facts → chunking → embeddings → indexing → searchable, 0 errors, 31.5 minutes | `pipeline_run.json` |
| C. Refresh chain | Passed: refresh enqueues ingest, ingest enqueues indexing; a simulated SEC outage is recorded as `retry` with `SEC_HTTP_5XX` and succeeds on attempt 2 | `refresh_chain.jsonl` |
| D. User interface | Passed at 1440, 820 and 390 px against the live local backend | `ui/` |

## 13. Remaining limitations and owner actions

Not validated here (requires the external services):

* The live Qdrant service and the production embedding provider. Locally an in-process stand-in and an ONNX
  MiniLM model were used. The pipeline logic is the same; capacity, latency and scoring of the real services are not
  shown by this run.
* The production chat model. Prose quality and the model's use of evidence across 100+ companies are not shown.
* The deployed site. It keeps its current catalogue until the steps below are run.

To bring the deployed site to this universe, the owner would: merge the PR; apply migration 0018 (it came with the first remediation
and has run only on local and CI disposable databases, never on production); run the bootstrap in census mode (`CII_BOOTSTRAP_CENSUS=true`), which also
imports the nominations and reviews; and let it build and activate index generation `c2_v1_e2`. Locally the run took
31.5 minutes, 20 of them embedding 17,211 chunks on CPU; the embedding provider's rate limits decide the duration in
production. See `docs/deployment/DEPLOYMENT_GUIDE.md`.

Known limitations of the data and behaviour:

* **Margin of one.** 101 distinct companies, with the judgment calls of §1.4.
* **Domicile.** 10 of the 101 have an undetermined domicile because SEC's record has no state of incorporation and
  the filing-header fallback found none: Arq, Avient, Calumet, Coty, Element Solutions, Highwater Ethanol, Mosaic,
  Orion S.A., Perimeter, PureCycle. They are eligible as SEC-reporting 10-K filers. Confirmed US-incorporated: 85.
* **One filing per company.** The corpus holds the latest 10-K (plus two 10-Qs). Questions about earlier years or
  quarters can only be answered from financial facts, not from filing text.
* **Co-registrants in the research scope.** Dow Inc. and The Dow Chemical Company are separate issuers with the same
  10-K, so both can occupy places among the 12 companies of an industry answer.
* **Scope setting.** With "All research-ready companies" chosen and some companies also picked, a question without
  an industry cue is answered from the picked companies only. The answer's context lists what was used.
* **Page furniture.** Some indexed passages carry a page header ("Table of Contents", "BUSINESS, continued") from the
  filing's HTML. Citations stay verbatim; quoted text can include these words.
* **Financial edge cases.** Albemarle fiscal 2024 uses the latest filed value because that year's latest annual
  filing is a 10-K/A without facts (behaviour kept from the first remediation).
* **Dashboard.** Research activity counts and index size are still reported as "not reported by this deployment".
