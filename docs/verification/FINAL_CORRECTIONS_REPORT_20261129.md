# CII PR #31: final corrections and independent verification

> **Addendum 2026-11-30.** The six evidence corrections described below as "pending owner approval" (Ecolab, The Dow
> Chemical Company, Westlake Chemical Partners, Entegris, Qnity, Valhi) were approved by the owner as recommended on
> 2026-11-30 (`docs/decisions/ADR-0019-owner-authorization-capstone-launch-20261130.md` §1). This report is otherwise
> the record of 2026-11-29 and its later findings are in `docs/verification/capstone_20261130/`.

**Date:** 2026-11-28 (UTC; the file name carries the requested 2026-11-29 date). **Repository:**
`kallolbmahapatra-dot/us-chemical-industries-intelligence`. **PR:**
[#31](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/31), head branch
`claude/cii-final-capstone-integration-20261128`, base `claude/zen-pascal-ay5u12`.

This is a correction pass over PR #31, limited to the five corrections of the review (A to E). Nothing was
redesigned, the UI redesign is untouched (no file under `app/` changed), nothing was merged or deployed, and no
production service was read from or written to.

**Independent final review (2026-11-28, after the correction pass).** A second, bounded pass re-checked this
report against the code and the SEC filings. Its findings are in §14. Where it corrected a statement of this
report, the statement was changed in place and is marked "(review)".

**Owner decisions (2026-11-29).** The owner decided the open items of §14.7: ASP Isotopes is retained, "principal"
is restored for Valhi after the segment table was checked, and the six additional evidence corrections were
reviewed individually and stay pending. Record: §15 and `OWNER_DECISIONS_20261129.md`. Statements changed for these
decisions are marked "(owner decision)".

**Capstone closure pass (2026-11-29, §16).** A final pass resolved the remaining correctness findings (an
independent review of the PR's code and a live, read-only validation of the deployed application with the real
Qdrant, embedding and chat services), re-verified the owner decisions and the six evidence reviews against the
filings, and gives the final status table and verdict (§16.9, §16.10). Statements it corrected elsewhere in this
report are marked "(closure)". Production was only read; nothing was merged, deployed, migrated or activated.

## 1. Starting point

| | |
|---|---|
| Branch | `claude/cii-final-capstone-integration-20261128` |
| Starting PR head | `e645a031838a2243a96e4e4f3c2b3280be5010da` (the SHA the review inspected; the branch had not moved) |
| Base | `claude/zen-pascal-ay5u12` at `3eba71e834cfbec574535883940de9d5a3c64d00` (merge base of the PR) |
| Working tree | clean; PR open, not merged, `mergeable_state: clean` |
| GitHub checks on `e645a03` | none: no workflow run and no commit status had ever been reported for the PR |

## 2. Final state

| | |
|---|---|
| Code head of the correction pass | `9fd734105d10a981057a845be7e6a06dce68cb1a` |
| Head after the correction pass | `bd402bacb9b1ebda6bf74a608aae85a843b1872a` (this report's first version; CI run 46184732670: success) |
| (review) Head with the review's code, test and data changes | `dbb546d1d46aa6dd87b60b4d2e0386a48089af74` |
| Head after the independent review | `13c62514a65487a16a317dda42cb5f9d2db976c6` (CI run 46197974045: success) |
| (owner decision) Final head with code, test or data changes | `4da0f1d69d320b85ceb2a2e9c65d135fa99c3992` |
| Report commit | the commit that last changes this file, on top of `4da0f1d` (documentation only); its CI run is linked from the PR description |
| PR #31 | open, not merged; head `claude/cii-final-capstone-integration-20261128`, base `claude/zen-pascal-ay5u12` at `3eba71e` |

Commits of this pass (oldest first):

| Commit | Correction | Summary |
|---|---|---|
| `2f87f8d` | E | CI: run Python CI on pull requests into `claude/zen-pascal-ay5u12` |
| `24efc11` | E | gitleaks: exempt the public SHA-256 of the committed tokenizer file (exact value, rule, two files) |
| `937f95c` | A | research scope: one position per company, grouping before the cap |
| `ea569df` | B | worker: second eligibility pass after an incremental ingest, before indexing |
| `41875ed` | C | classification evidence: precise verified quotes for 13 decisions; corrected evidence is re-imported |
| `11d5486` | D | migration 0018 documented as part of the PR (report, deployment guide, rollback procedure) |
| `9fd7341` | B | test fix: the consistency test ignores the random spot-check marker (found by CI) |
| `bd402ba` | report | first version of this report and the evidence folder |
| `bc43ab5` | B (review) | tests that pin which classification changes re-run availability; handler docstrings reworded (no code change) |
| `bf2e7f8` | C (review) | ASP Isotopes rationale qualified; independent evidence review record; supersede-and-reimport test |
| `dbb546d` | D (review) | capstone report: 0018 has run on local and CI disposable databases, never on production |
| `929f1ac`, `13c6251` | report (review) | §14 of this report; exact wording on the PR description's links |
| `4da0f1d` | C (owner decision) | ASP Isotopes approval recorded; Valhi "principal" restored with the segment figures; six individual reviews; two tests |

## 3. Files modified

28 files against `e645a03` for the corrections, plus this report and the evidence folder
`docs/verification/corrections_20261129/` (coverage of the rebuilt catalogue, scope before/after, README):

* CI: `.github/workflows/python-ci.yml`, `.gitleaks.toml`
* Correction A: `cii/catalogue/companies.py` (new), `cii/catalogue/query.py`, `cii/catalogue/api.py`,
  `cii/catalogue/repo.py`, `cii/catalogue/pg_repo.py`, `cii/cli/coverage.py`, `cii/agents/industry_scope.py`,
  `cii/agents/nodes/planner.py`; tests `tests/unit/catalogue/test_companies.py` (new),
  `tests/unit/agents/test_industry_scope.py`, `tests/unit/retrieval/test_hybrid.py`,
  `tests/unit/catalogue/repo_conformance.py`, `tests/fakes/agents.py`, `tests/fakes/app_services.py`
* Correction B: `cii/app_services/jobs.py`; tests `tests/integration_app/test_incremental_eligibility.py` (new)
* Correction C: `config/classification_reviews.v1.csv`, `config/issuer_nominations.v1.csv`,
  `cii/catalogue/eligibility.py`, `docs/verification/classification_review_final_20261128.json`,
  `docs/verification/classification_evidence_reconciliation_20261129.json` (new); tests
  `tests/unit/catalogue/test_classification_reviews_file.py`, `tests/unit/catalogue/test_eligibility.py`
* Correction D: `docs/verification/FINAL_CAPSTONE_REPORT_20261128.md`, `docs/deployment/DEPLOYMENT_GUIDE.md`,
  `docs/deployment/ROLLBACK_PROCEDURE.md`

No migration, API contract, UI file, rules file, finance engine or prompt was changed.

## 4. Correction A: deduplicate companies before research ranking

### Problem confirmed

`CatalogueQuery.research_ready_scope` (ADR-0017 D-04 order) and the relevance ranking of
`cii/agents/industry_scope.py` worked on SEC issuer ids. The 12 positions of an industry scope (D-37) could be
taken by several registrants of one company. The coverage report already counted them once; the scope did not.
For co-registrants the effect is systematic: Dow Inc. and The Dow Chemical Company share the same chunks of one
combined 10-K, so they receive identical lexical scores and both enter a relevance-ranked scope.

### Implementation

One definition of a distinct company, `cii/catalogue/companies.py`, now serves both the coverage report and the
research scope. Two issuers are one company only on confirmed evidence:

1. **co-registrants**: filers of the same 10-K accession (SEC header; the first filer the header names represents
   the company: Dow Inc., Corteva, Huntsman Corporation);
2. **an approved relationship** in `config/issuer_relationships.v1.csv` (quote from an SEC filing; the parent
   represents: Union Carbide -> Dow, Westlake Chemical Partners -> Westlake, Kronos -> Valhi);
3. **a `cii.issuer_relationship` record with status `confirmed`** and type `co_registrant_with` or `duplicate_of`.

Never: similar names, a `proposed` or `rejected` record, or a database `subsidiary_of` (or successor, spin-off,
merger) record. A subsidiary is a distinct company unless the approved list says otherwise.

* `CatalogueQuery.research_ready_companies()` (new) maps each research-ready issuer to the issuer that represents
  its company (one bulk read of confirmed records: `CatalogueRepository.list_confirmed_relationships`, memory and
  PostgreSQL, plus one filing-registry query for the issuers' 10-Ks; memoised per request).
* `order_research_ready` (D-04) groups before the cap: a visitor-selected issuer stands for its company; otherwise
  the company takes the place of its first member in D-04 order and is represented by its representative.
* `rank_by_relevance` keeps each company's best-matching issuer (a tie inside a company goes to its representative;
  ties between companies keep D-04 order) and applies its limit after grouping. The planner counts free positions
  and "every company fits" in distinct companies.
* `cii/cli/coverage.py` uses the same functions; its output is unchanged (its tests pass unmodified).
* Filings, filing-issuer links and citations are untouched: retrieval attributes a combined 10-K to the issuer in
  scope (first scope issuer named in the chunk's `issuer_ids`) with the same accession and lists the other filer
  as a joint filer.

### Regression tests

| Required test | Test |
|---|---|
| Two confirmed duplicates cannot take two positions | `test_companies.py::test_two_co_registrants_cannot_occupy_two_positions_in_one_research_scope`; `test_industry_scope.py::test_an_industry_scope_gives_a_company_one_position_and_cites_the_issuer_it_kept` |
| Distinct subsidiaries are not collapsed | `test_companies.py::test_distinct_subsidiaries_and_namesakes_are_not_collapsed` (confirmed `subsidiary_of` record and a namesake stay separate) |
| Unconfirmed relationships do not deduplicate | `test_companies.py::test_unconfirmed_relationship_records_do_not_group_issuers`, `test_only_confirmed_same_company_records_link_issuers` |
| Citations resolve to the right issuer and filing | `test_hybrid.py::test_a_combined_report_is_cited_to_the_kept_issuer_when_its_co_registrant_left_the_scope`; the planner test checks the citation's issuer and accession |
| Scope limit applied after deduplication | `test_two_co_registrants_...` (the freed position goes to the next company), `test_industry_scope.py::test_relevance_keeps_one_issuer_per_company_and_applies_the_limit_after_grouping`, `test_a_selected_company_is_not_searched_again_through_its_other_issuers` (one selected company leaves 11 positions, not 10) |
| Industry answers keep the right number of distinct companies | `test_industry_scopes_hold_every_distinct_company_when_fewer_than_the_cap_exist` (13 issuers = 11 companies -> 11 positions); the planner test asserts 12 distinct companies out of 28 |
| Also | approved subsidiary with its own 10-K; visitor-selected member; best-matching member represents; repository conformance (memory + PostgreSQL) |

Seven of these fail on the previous code (checked by restoring the old `planner.py` / grouping and re-running).

### Before and after, representative research scopes

Measured, not simulated: on the catalogue rebuilt in this pass from the 107 eligible issuers (real SEC filings,
local PostgreSQL 16, 17,323 indexed chunks; §9) and its lexical index (the local Qdrant stand-in the capstone run
used; the relevance ranking makes no embedding or model call). Each scope was chosen twice with the same functions:
without company grouping (= PR head `e645a03`) and with `research_ready_companies()` (this correction).
`research_ready_companies()` on this catalogue: **107 research-ready issuers, 101 distinct companies**, the same
groups as the coverage report (Dow Inc. + The Dow Chemical Company + Union Carbide; Corteva + EIDP; Huntsman +
Huntsman International; Valhi + Kronos; Westlake + Westlake Chemical Partners).

| Scope | Question | Before: positions / distinct companies | After | Same-company issuers before | Company that took the freed position |
|---|---|---|---|---|---|
| d04_recency_only | (no question: D-04 recency fill only) | 12 / **12** | 12 / **12** | none | none |
| environmental | What environmental remediation obligations and regulatory risks do chemical companies describe? | 12 / **12** | 12 / **12** | none | none |
| feedstock | How do raw material and natural gas feedstock costs affect chemical producers? | 12 / **11** | 12 / **12** | VALHI INC /DE/, KRONOS WORLDWIDE INC | LSB INDUSTRIES, INC. |
| tariffs | What do companies say about tariffs and trade restrictions? | 12 / **12** | 12 / **12** | none | none |
| polyethylene | How do producers describe demand for polyethylene and other polyolefins? | 12 / **11** | 12 / **12** | DOW CHEMICAL CO /DE/, UNION CARBIDE CORP /NEW/ | FutureFuel Corp. |
| crop_protection | What crop protection and seed products do agricultural chemical companies sell? | 12 / **11** | 12 / **12** | EIDP, Inc., Corteva, Inc. | BALCHEM CORP |
| polyurethanes | How do producers describe demand for MDI and polyurethanes? | 12 / **11** | 12 / **12** | HUNTSMAN INTERNATIONAL LLC, Huntsman CORP | MOSAIC CO |
| titanium_dioxide | What drives demand for titanium dioxide pigment? | 12 / **11** | 12 / **12** | VALHI INC /DE/, KRONOS WORLDWIDE INC | MOSAIC CO |
| ethylene | How do companies describe ethylene production from ethane feedstock? | 12 / **10** | 12 / **12** | DOW CHEMICAL CO /DE/, UNION CARBIDE CORP /NEW/, WESTLAKE CORP, Westlake Chemical Partners LP | AEMETIS, INC, Celanese Corp |
| chlor_alkali | What do companies say about chlor-alkali, caustic soda and vinyls markets? | 12 / **11** | 12 / **12** | HUNTSMAN INTERNATIONAL LLC, Huntsman CORP | PURE BIOSCIENCE, INC. |

Seven of ten representative scopes lost one or two of their 12 positions to a second issuer of the same company;
after the correction every scope has 12 distinct companies. Scopes in which no two issuers of one company ranked
(the plain recency fill, environmental remediation, tariffs) are unchanged. Within a group the issuer whose filing matched
best is kept (for the ethylene question, Union Carbide's and Westlake Chemical Partners' own 10-Ks), and its
passages are cited to that issuer. Record: `docs/verification/corrections_20261129/research_scope_before_after.json`.

## 5. Correction B: eligibility re-evaluated after an incremental ingest

### Problem confirmed

The bootstrap evaluates eligibility a second time after ingestion (step 3b of `cii/cli/bootstrap.py`), when the
Item 1 (Business) excerpt of the stored 10-K is available to the keyword signals. The worker chain
(`availability_refresh` -> `filing_ingest` -> `index_build`) did not: `filing_ingest` queued the index build
directly. A new issuer eligible by SIC whose Item 1 says, for example, "shell company" was indexed and became
research-ready on its SIC alone. It also did not ingest issuers awaiting classification review, which the
bootstrap does (their Item 1 is the evidence).

### Implementation (`cii/app_services/jobs.py`)

After a successful ingest, for every catalogued issuer linked to the filing:

1. eligibility is re-evaluated from the stored Item 1 (`Item1ExcerptProvider` reads the document store; **no SEC
   request**); a decision is appended only when the outcome changes; a sticky manual decision is left alone unless
   one of the rules' material-change triggers fires;
2. (review: reworded, the behaviour is unchanged) availability is re-run only when the latest successful run and
   the issuer disagree on whether the issuer is under review (`review_required`). That is the only way availability
   reads the classification (§14.1), so it covers every case in which the stored run is no longer valid: the issuer
   entered or left review, or a retry follows an attempt that stopped between the two steps. A change between core
   and adjacent keeps the stored run; an excluded issuer is never evaluated. A retry therefore adds neither an
   availability run nor a decision;
3. the `index_build` is queued only if at least one issuer of the filing is core or adjacent, SEC-active and tier
   A or B afterwards; otherwise the job logs that the filing was ingested but not indexed.

`availability_refresh` also queues the latest 10-K of a `REVIEW_REQUIRED` issuer, as the bootstrap does; it is
never indexed while under review. Idempotency keys are unchanged: no job loop (filing_ingest never queues a
refresh) and no duplicate index build (`index_build:{index}:{accession}`). Transient ingestion errors still
propagate as retryable; stage failures still fail the job visibly.

### Regression tests (`tests/integration_app/test_incremental_eligibility.py`)

Offline synthetic world: issuer 1 is bootstrapped and serves from the active index; issuer 2 (SIC 2821) is then
onboarded by real worker jobs (`submissions_refresh`, `availability_refresh`, `filing_ingest`, `index_build`) with
its 10-K's Item 1 varied per case.

| Case | Result |
|---|---|
| 1. Eligible by SIC, Item 1 triggers review ("shell company") | second decision `review_required` with `KW_SHELL`, availability re-run -> `REVIEW_REQUIRED`; filing ingested, **no** `index_build`, not research-ready |
| 2. Item 1 confirms the business ("industrial gases") | new decision `core` with `KW_INDUSTRIAL_GAS` and keyword evidence from `item1_excerpt`; tier A; indexed; research-ready; (review) availability evaluated exactly once, counted directly |
| 3. Item 1 unavailable / ingestion fails | SIC 2800 issuer with no Item 1 section stays `review_required` (not promoted) and is not indexed; a failed ingest raises a non-retryable error with nothing evaluated or queued; a transient failure propagates for retry |
| 4. Manual decision, no material change | manual `core` survives Item 1 "shell company"; nothing appended; indexed |
| 5. Same ingestion job retried | no new decision, no new download, no new chunks, no second `index_build`, (review) no further availability evaluation, counted directly; a retry after an interrupted second pass completes it without a second decision |
| (review) Core -> adjacent while the ingest is queued | the stored availability run stands (one evaluation); indexed; research-ready |
| (review) Leaving review while the ingest is queued (SIC 2800, then a reviewer's `core` decision) | availability re-run exactly once (`REVIEW_REQUIRED` -> A); indexed; a retry adds no third run and no second `index_build` |
| (review) Excluded while the ingest is queued (from core, and from review) | not evaluated again; no `index_build`; not research-ready; a retry changes nothing |
| Bootstrap vs incremental | identical classification, category, reason codes, tier, index state and research readiness for four Item 1 variants (fixture text, shell company, industrial gases, no Item 1 with SIC 2800) |

Six of these fail on the previous handler. One parametrisation was flaky in its first form: `SPOT_CHECK` is the
rules' random 10% review sample seeded by the discovery run id, which only the bootstrap has; CI caught it
(run 46182211151) and the test now ignores that marker exactly as the rules' own comparison (`_comparable`) does.

(review) Cases 2 and 5 first cited "no extra Company Facts request" as the evidence that availability was not re-run.
That observation was true but proved nothing: the SEC client serves Company Facts from its cache for 24 hours
(`config/sec_access_policy.v1.1.yaml`, `companyfacts_ttl_hours: 24`), so a second evaluation would not have made
a request either. Both cases now count the evaluations themselves (§14.1).

Known difference left as is: after its 3b pass the bootstrap also refreshes the SEC submissions of an issuer
whose domicile is still unknown (one SEC request). The worker does not; the issuer's next scheduled refresh does
it. Domicile is not an eligibility input, so eligibility outcomes are the same.

## 6. Correction C: classification evidence quality

The review named seven decisions whose quotes were verbatim but too broad: CSW Industrials, Compass Minerals,
Purebase, TETRA, Mativ, BioLargo and ASP Isotopes. A keyword scan of every core and adjacent quote found six more
that quoted corporate structure or a slogan instead of the business: Ecolab, The Dow Chemical Company, Valhi,
Westlake Chemical Partners, Entegris and Qnity. All 13 were corrected the same way.

Method: each cited 10-K was downloaded from sec.gov (same CIK, accession and URL as the record); each new passage
was checked as one contiguous string in the document text (HTML text content, whitespace collapsed, non-breaking
spaces as spaces). The update script refuses to write anything unless every quote passes. Notes stay within the
500 characters the importer keeps.

Outcome:

* **No classification or business category changed; the company universe is unchanged.** (review) The first
  version of this line added that no filing contradicted a decision and none was sent to owner review. That was
  too strong: the independent review found that the ASP Isotopes rationale overstated its filing (§14.2). The
  rationale was qualified and the classification was left as it was. (owner decision) On 2026-11-29 the owner
  approved retaining adjacent / industrial_gases (§15).
* Three rationales said more than the filing showed and now use the filing's terms: Purebase ("fertilizers" -> soil
  amendments that provide plant nutrients and a crop sun protectant), Valhi ("principal consolidated business" ->
  "Chemicals Segment operated through its majority control of Kronos") and, in the review, ASP Isotopes ("produces
  enriched isotopes" -> reports that commercial production began in 2025, although its risk factors say it has not
  yet produced commercial quantities). (owner decision) For Valhi, "principal" was restored on 2026-11-29 as
  "principal consolidated operating business, by net sales", after the 10-K's segment table was checked (§15).
* The three nominated issuers among them (Mativ, TETRA, Compass) and Qnity carry the same new quote in
  `config/issuer_nominations.v1.csv`.
* Import fix: a review row whose classification, category and rationale were unchanged but whose evidence note
  changed was skipped, so corrected evidence never reached a catalogue that had imported the old row. It is now
  imported as a new manual decision superseding the previous one; unchanged rows stay idempotent.
* Import run: the committed file imports into a catalogue holding its 154 issuers with every row imported, 0
  errors, and a second import changes nothing (`test_the_committed_reviews_import_cleanly_and_idempotently`). On
  the real local catalogue of the 107 eligible issuers rebuilt in this pass (§9), the bootstrap imported 107 rows, 0 errors.
* Record: `docs/verification/classification_evidence_reconciliation_20261129.json` (every quote with its section,
  the rationale support, and the previous quote); `classification_review_final_20261128.json` updated.

### Evidence reconciliation

| CIK | Company | Classification | Business category | SEC accession | Filing date | SEC filing URL | Exact verified quote(s) | Rationale supported by quote | Verification result |
|---|---|---|---|---|---|---|---|---|---|
| 0001624794 | CSW INDUSTRIALS, INC. | adjacent | adhesives_sealants | 0001624794-26-000027 | 2026-05-26 | [10-K](https://www.sec.gov/Archives/edgar/data/1624794/000162479426000027/cswi-20260331.htm) | Item 1: “Our Specialized Reliability Solutions segment manufactures and supplies highly specialized consumables that impart or enhance properties such as lubricity, anti-seize qualities, friction, sealing and heat control.”<br>Item 1: “mechanical products for heating, ventilation, air conditioning and refrigeration ("HVAC/R"), plumbing products, grilles, registers and diffusers ("GRD"), building safety solutions and high-performance specialty lubricants and sealants.” | The first passage shows CSW manufactures chemical consumables (lubricants, anti-seize compounds, sealants); the second that these sit next to HVAC/R, plumbing, GRD and building-safety products, i.e. a defensible but not principal chemical line: adjacent, adhesives_sealants. | Verified verbatim in the cited filing; decision unchanged |
| 0001227654 | COMPASS MINERALS INTERNATIONAL INC | adjacent | agricultural_chemicals | 0001227654-26-000098 | 2026-11-25 | [10-K](https://www.sec.gov/Archives/edgar/data/1227654/000122765426000098/cmp-20260930.htm) | Item 1: “Our Plant Nutrition segment produces and markets SOP products in various grades domestically and internationally to distributors and retailers of crop inputs, as well as growers and for industrial uses.”<br>Item 1: “Through our Salt segment, we produce, market and sell salt (sodium chloride) and magnesium chloride in North America and sodium chloride in the UK.” | Compass produces sulfate of potash (SOP) fertilizer products (agricultural_chemicals) next to its larger salt and magnesium chloride business: a minerals company with a fertilizer line, adjacent. | Verified verbatim in the cited filing; decision unchanged |
| 0001575858 | Purebase Corp | adjacent | agricultural_chemicals | 0001493152-26-011296 | 2026-03-18 | [10-K](https://www.sec.gov/Archives/edgar/data/1575858/000149315226011296/form10-k.htm) | Item 1: “We have developed products derived from mineralized materials of leonardite, kaolin clay, laterite, and other natural minerals. These mineral and soil amendments are used to protect crops, plants and fruits from the sun and winter damage, to provide nutrients to plants, and to improve dormancy and soil ecology to help farmers increase the yields of their harvests.” | The passage shows mineral soil amendments that protect crops and provide plant nutrients: agricultural inputs (agricultural_chemicals), adjacent. The earlier rationale said 'fertilizers'; the filing calls the products soil amendments and a plant protectant, so the rationale now uses the filing's terms (the decision is unchanged). | Verified verbatim in the cited filing; decision unchanged |
| 0000844965 | TETRA TECHNOLOGIES INC | adjacent | industrial_inorganic | 0000844965-26-000015 | 2026-02-25 | [10-K](https://www.sec.gov/Archives/edgar/data/844965/000084496526000015/tti-20251231.htm) | Item 1: “The Completion Fluids & Products Segment manufactures liquid and dry calcium chloride and liquid calcium bromide, zinc bromide, zinc calcium bromide, and sodium bromide for distribution, primarily into energy markets.”<br>Item 1: “Our Water & Flowback Services Segment provides onshore oil and gas operators with comprehensive water management services.” | TETRA manufactures inorganic chemicals (calcium chloride and the bromide clear brine fluids) in one segment and provides oilfield water services in the other: industrial_inorganic, adjacent. | Verified verbatim in the cited filing; decision unchanged |
| 0001000623 | Mativ Holdings, Inc. | adjacent | plastics_conversion | 0001000623-26-000016 | 2026-02-26 | [10-K](https://www.sec.gov/Archives/edgar/data/1000623/000100062326000016/matv-20251231.htm) | Item 1: “As a specialty materials manufacturing company, Mativ’s primary processes consist of taking basic inputs, such as fibers, resins and chemicals, to create highly engineered media, such as nonwovens, films, specialty paper and netting.”<br>Item 1: “We manufacture an extensive product portfolio that includes highly-engineered polymer, resin and fiber-based substrates, nets, films, adhesive tapes and other nonwovens.” | Mativ converts resins, fibers and chemicals into films, nets, nonwovens and adhesive tapes: plastics_conversion, adjacent. | Verified verbatim in the cited filing; decision unchanged |
| 0000880242 | BIOLARGO, INC. | adjacent | soaps_detergents_cleaning | 0001437749-26-006926 | 2026-03-04 | [10-K](https://www.sec.gov/Archives/edgar/data/880242/000143774926006926/blgo20251231_10k.htm) | Item 1: “ONM Environmental, Inc., which manufactures, markets, sells and distributes our odor and volatile organic compound ("VOC") control products”<br>Item 1A: “our CupriDyne Clean product line which accounts for 76% of our total revenue.” | BioLargo's subsidiary manufactures odor and VOC control products, and the CupriDyne Clean line is 76% of revenue: a specialty cleaning and odor-control chemicals maker (soaps_detergents_cleaning), adjacent. The earlier quote stopped mid-phrase ('...volatile organic compound'); it is now the complete clause. | Verified verbatim in the cited filing; decision unchanged |
| 0001921865 | ASP Isotopes Inc. | adjacent | industrial_gases | 0001193125-26-151294 | 2026-04-10 | [10-K](https://www.sec.gov/Archives/edgar/data/1921865/000119312526151294/aspi-20251231.htm) | Item 1: “In addition, in January 2026, we acquired Renergen, which is South Africa’s leading onshore natural gas explorer and the first integrated producer of both liquid helium and LNG (as discussed further below).”<br>Item 1: “We commenced commercial production of enriched isotopes at both of our ASP enrichment facilities located in Pretoria, South Africa during the first half of 2025.”<br>Item 1A: “we have not yet produced any commercial quantities of isotopes” | Renergen's liquid helium is the industrial gas behind the category (industrial_gases, adjacent), and the filing says commercial isotope production commenced in 2025. The same filing qualifies both: Renergen was acquired on 2026-01-06, after the fiscal year the 10-K reports on, and the risk factors say no commercial quantities of isotopes have been produced and no isotope revenue earned. The first version of this rationale ('produces enriched isotopes') overstated the filing and was qualified in the independent review; the owner decided on 2026-11-29 to retain the classification. | Verified verbatim in the cited filing; decision unchanged; rationale qualified; **owner decision 2026-11-29: approved, classification retained** |
| 0000031462 | ECOLAB INC. | adjacent | soaps_detergents_cleaning | 0001104659-26-018357 | 2026-02-23 | [10-K](https://www.sec.gov/Archives/edgar/data/31462/000110465926018357/ecl-20251231x10k.htm) | Item 2: “Our manufacturing facilities produce chemical products and equipment for all our operating segments, although Pest Elimination purchases the majority of their products and equipment from outside suppliers.”<br>Item 1: “We believe we are one of the leading suppliers of cleaning and sanitizing products to the global QSR market and the global food retail market.” | Ecolab manufactures chemical products for its segments and sells cleaning and sanitizing products: a chemical formulator (soaps_detergents_cleaning), adjacent. | Verified verbatim in the cited filing; decision unchanged; **pending owner approval** (approved 2026-11-30, ADR-0019) |
| 0000029915 | DOW CHEMICAL CO /DE/ | core | plastics_resins_elastomers | 0001751788-26-000018 | 2026-02-03 | [10-K](https://www.sec.gov/Archives/edgar/data/1751788/000175178826000018/dow-20251231.htm) | Item 1: “The business is a recognized leader in the production, marketing and innovation of polyethylene.”<br>Item 1: “Dow Inc. operates all of its businesses through TDCC, a wholly owned subsidiary, which was incorporated in 1947 under Delaware law and is the successor to a Michigan corporation, of the same name, organized in 1897.” | The combined report (filed by Dow Inc. and TDCC) describes polyethylene production (plastics_resins_elastomers, core), and states that all of Dow's businesses are operated through TDCC. | Verified verbatim in the cited filing; decision unchanged; **pending owner approval** (approved 2026-11-30, ADR-0019) |
| 0000059255 | VALHI INC /DE/ | core | industrial_inorganic | 0001104659-26-025847 | 2026-03-10 | [10-K](https://www.sec.gov/Archives/edgar/data/59255/000110465926025847/vhl-20251231x10k.htm) | Item 1: “Our Chemicals Segment is operated through our majority control of Kronos. Kronos is a leading global producer and marketer of value-added titanium dioxide pigments.”<br>Note 2 segment table, 2025 net sales (in millions): Chemicals $1,859.4, Component products 158.3, Real estate management and development 59.3, Total net sales $2,077.0 | The quote shows the Chemicals Segment is Kronos's titanium dioxide pigment production, operated through Valhi's majority control (50% held directly and 31% through NL, of which Valhi owns 83%). 'Principal consolidated operating business' rests on the Note 2 segment table: Chemicals net sales were 1,859.4 of 2,077.0 million in 2025 (89.5%), 89.7% in 2024 and 86.7% in 2023. It is stated by net sales because the segment's operating result was a loss of 24.5 million in 2025. | Verified verbatim in the cited filing; decision unchanged; "principal" restored on the owner's direction; **pending owner approval** (approved 2026-11-30, ADR-0019) |
| 0001604665 | Westlake Chemical Partners LP | core | industrial_organic | 0001604665-26-000010 | 2026-03-04 | [10-K](https://www.sec.gov/Archives/edgar/data/1604665/000160466526000010/wlkp-20251231.htm) | Item 1: “OpCo's assets are comprised of three ethylene production facilities, which primarily convert ethane into ethylene and have an aggregate annual capacity of approximately 3.7 billion pounds, and a 200-mile ethylene pipeline. OpCo derives substantially all of its revenue from these ethylene production facilities.” | Westlake Partners' business is OpCo's ethylene production (industrial_organic, core). The ownership passage it cited before remains the evidence of config/issuer_relationships.v1.csv. | Verified verbatim in the cited filing; decision unchanged; **pending owner approval** (approved 2026-11-30, ADR-0019) |
| 0001101302 | ENTEGRIS INC | adjacent | specialty_chemicals | 0001101302-26-000012 | 2026-02-11 | [10-K](https://www.sec.gov/Archives/edgar/data/1101302/000110130226000012/entg-20251231.htm) | Item 1: “Our portfolio of critical materials includes advanced deposition materials, implant gases, CMP slurries, formulated cleaning chemistries, selective etch chemistries and high-purity wet chemicals.” | Entegris supplies deposition materials, CMP slurries and formulated process chemistries: specialty_chemicals, adjacent (next to filtration and materials-handling products). | Verified verbatim in the cited filing; decision unchanged; **pending owner approval** (approved 2026-11-30, ADR-0019) |
| 0002058873 | Qnity Electronics, Inc. | adjacent | specialty_chemicals | 0002058873-26-000010 | 2026-02-26 | [10-K](https://www.sec.gov/Archives/edgar/data/2058873/000205887326000010/q-20251231.htm) | Item 1: “For Qnity, our focus lies in delivering high-purity materials (pads and slurries for chemical mechanical planarization, photoresists, cleaning chemistries, etchants) that meet the increasingly stringent demands of performance, energy efficiency and reliability.” | Qnity supplies CMP slurries, photoresists, cleaning chemistries and etchants: specialty_chemicals, adjacent. | Verified verbatim in the cited filing; decision unchanged; **pending owner approval** (approved 2026-11-30, ADR-0019) |

## 7. Correction D: migration 0018

The capstone report said "Not changed: database migrations (none added)". That contradicted the diff: PR #31
contains `db/migrations/sql/0018_reference_location_codes_foreign.sql` and
`db/migrations/versions/0018_reference_location_codes_foreign.py`, which came with the first remediation branch.

Inspection:

* The two files are one migration: the Alembic revision `0018` (`down_revision = "0017"`) runs exactly that SQL
  file; `downgrade()` raises `NotImplementedError` (forward-only, like 0016). The chain is linear
  0001 -> ... -> 0017 -> 0018 (head).
* Purpose: SEC EDGAR's Canadian-province and country codes in `cii.ref_edgar_location_code`, so that a
  foreign-incorporated issuer (e.g. Linde plc, code L2) resolves to `us_domiciled = false` instead of "not
  determined". Source page and its SHA-256 are cited in the SQL header.
* Additive only: 253 rows in one `INSERT ... ON CONFLICT (code) DO NOTHING`; no UPDATE, DELETE, ALTER or DROP; no
  code overlaps the 56 codes of 0016.

| Status | Evidence |
|---|---|
| Included in the repository / PR | yes (both files, in the PR diff since the first remediation) |
| Tested locally | `tests/integration/test_migrations.py`, 11 passed against local PostgreSQL 16.15, including `test_upgrade_is_idempotent_and_stepwise_from_an_empty_database`, `test_reference_data_migration_is_forward_only`, `test_foreign_location_reference_rows_are_seeded`; the same tests run in CI's `postgres-tests` job |
| Applied to a local database | yes, a disposable local database (`cii_migration_check`, dropped afterwards) via `cii.platform.migrations.upgrade`: 0017 -> 0018, 56 -> 309 rows (+253); the 56 earlier rows byte-identical (md5 of all columns before and after); a second upgrade is a no-op. Also every local test database and the local census database of this pass |
| Applied to production | **no**: nothing in this work applied it to production. (review) Production's migration level was not queried (production access is out of bounds for this work); the deployment guide records production at `0017`. It must be applied, owner-authorised, before the census bootstrap |

Corrected: `FINAL_CAPSTONE_REPORT_20261128.md` §9 (now states that 0018 is included and what it does),
`docs/deployment/DEPLOYMENT_GUIDE.md` §5 (review list, forward-only, not applied to production) and
`docs/deployment/ROLLBACK_PROCEDURE.md` §4 (0018 forward-only).

## 8. Correction E: CI and verification

### Why no check ran

`.github/workflows/python-ci.yml` triggers on `pull_request` only for base branches `main`,
`implementation/m1-foundation`, `feat/**`, `docs/**`, `remediation/**`, `integration/**`, `deployment/**`. PR #31
targets `claude/zen-pascal-ay5u12`, so no workflow ran and no status was reported. The base branch was added to
the filter; jobs, steps and test selection are unchanged.

The first run (46179978650) then showed a genuine CI failure that had been invisible: gitleaks' `generic-api-key`
rule matched the SHA-256 of the committed public tokenizer file (`config/models/bge-small-en-v1.5/tokenizer.json`,
verified with `sha256sum`), pinned in `tools/local_census.py` and documented in that model's README (the README
line is already on the base branch). The allowlist is AND-scoped to that exact digest, that rule and those two
files; replacing the digest locally confirmed that any other value in the same files is still reported. No test
was skipped, weakened or removed.

### CI runs (GitHub Actions, workflow "Python CI")

Every run below was triggered by the `pull_request` event of PR #31 (Python 3.12.16 on `ubuntu-latest`).

| Run | Commit | Result | Detail |
|---|---|---|---|
| [46179978650](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46179978650) | `2f87f8d` | failure | first run ever on the PR; `unit-tests`, `postgres-tests`, `production-image` passed; `security-scans` failed (gitleaks: 2 findings, the public tokenizer digest) |
| [46180385760](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46180385760) | `24efc11` | **success** | all four jobs |
| [46182211151](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46182211151) | `ea569df` | failure | `unit-tests`: 5,699 passed, 2 failed, 159 skipped: the spot-check flake of the new consistency test (fixed in `9fd7341`) |
| [46183139241](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46183139241), [46183299766](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46183299766) | `41875ed`, `11d5486` | cancelled | superseded by a newer push (the workflow's `concurrency` cancels the older run) |
| [46183416074](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46183416074) | `9fd7341` (code head of the correction pass) | **success** | `unit-tests`: 5,704 passed, 0 failed, 159 skipped, then ruff, strict mypy, three contract checks, compose validation; `postgres-tests` (PostgreSQL 16 service): **5,863 passed, 0 failed, 0 skipped**; `production-image`: build, non-root, start-up guard, probes, clean stop; `security-scans`: pip-audit and gitleaks (history and working tree) |

| [46184732670](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46184732670) | `bd402ba` (first version of this report) | **success** | all four jobs; `unit-tests`: 5,704 passed, 159 skipped; `postgres-tests`: 5,863 passed, 0 skipped |
| [46196743607](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46196743607) | **`dbb546d`** (review; final head with code, test or data changes) | **success** | all four jobs; `unit-tests`: 5,710 passed, 0 failed, 159 skipped (every skip: no database in that job), then ruff, strict mypy, three contract checks, compose validation; `postgres-tests`: **5,869 passed, 0 failed, 0 skipped**; `production-image`; `security-scans` |

The 159 skips of `unit-tests` are all "CII_TEST_DATABASE_URL is not set": the database conformance, migration,
job-queue and PostgreSQL end-to-end tests, which the `postgres-tests` job runs (0 skipped there). The commit that
last changes this report is documentation only; its run is linked from the PR description.

### Local verification

Environment: Linux container, Python 3.12.3 (`uv sync --locked --extra dev --extra tokenizer --extra ui
--python 3.12`), uv 0.11.32, PostgreSQL 16.15 on loopback.

| Command | Result |
|---|---|
| `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres uv run --locked python -W error -m pytest -W error -q -rs` (head `9fd7341`) | **5,863 passed, 0 failed, 0 skipped** in 162 s |
| (review) the same command at head `dbb546d` | **5,869 passed, 0 failed, 0 skipped** in 173 s (six tests added by the review); lock, ruff, strict mypy, the three contract checks and compose validation pass |
| `uv lock --check` | pass |
| `uv run --locked ruff check cii app tests tools api_contract` | pass |
| `uv run --locked python -m mypy cii` (strict) | pass, 241 files |
| `tools/export_openapi.py --check`, `python -m cii.api.openapi --check`, `python -m cii.contracts.export --check` | pass (contracts unchanged) |
| `docker compose -f compose.yaml config --quiet` | pass |
| gitleaks 8.30.1 (pinned, checksum verified), history and working tree | no leaks |

Without PostgreSQL the same suite skips the database tests (they need `CII_TEST_DATABASE_URL`); the CI
`unit-tests` job records that count above.

Coverage of the areas the brief lists, all inside the suite above: research scope and deduplication
(`tests/unit/catalogue/test_companies.py`, `tests/unit/agents/test_industry_scope.py`), eligibility and Item 1
(`tests/unit/catalogue/test_eligibility.py`, `tests/unit/ingestion/test_sectioners.py`), incremental worker workflow and refresh chain
(`tests/integration_app/test_incremental_eligibility.py`, `test_refresh_chain.py`), ingestion and index building
(`tests/unit/ingestion`, `tests/unit/indexing`, PostgreSQL conformance), classification review import
(`tests/unit/catalogue/test_classification_reviews_file.py`), migrations (`tests/integration/test_migrations.py`),
financial calculations (`tests/unit/finance`, including `test_reconciliation_real_sec.py`), research citations
(`tests/unit/retrieval/test_citations.py`, `tests/unit/agents`), API contracts (`tests/unit/test_api_contract_package.py`,
`tests/unit/test_ui_openapi_contract.py`, `tests/unit/api`), UI workflows (`tests/e2e`, `tests/integration_app`).

## 9. Company universe

Baseline (capstone coverage report, `coverage_final_census_20261128`) against the catalogue rebuilt in this pass
with the corrected code (`docs/verification/corrections_20261129/coverage.json`; seed mode over the 107 eligible
issuers, the committed nominations and reviews, real SEC data; 654 s; 0 errors):

| Figure | Baseline | This pass |
|---|---:|---:|
| Issuer records eligible (core or adjacent, SEC-active, tier A or B) | 107 | 107 |
| by classification | 57 core, 50 adjacent | 57 core, 50 adjacent |
| by tier | 99 A, 8 B | 99 A, 8 B |
| by domicile | 90 US, 6 foreign, 11 undetermined | 90 US, 6 foreign, 11 undetermined |
| **Distinct underlying companies** | **101** (51 core, 50 adjacent) | **101** (51 core, 50 adjacent) |
| Same-company links | 6 (3 co-registrant, 3 approved relationships) | the same 6 |
| Ingested / searchable issuers | 107 / 107 | 107 / 107 |
| Complete filings in the serving index | 106 (104 annual + 2 quarterly) | 104 annual |
| Indexed chunks | 17,211 | 17,323 |

No company changed: Correction C changed evidence and two rationales, never a classification or category, and
Correction A changes the research scope, not eligibility. Issuer records (107) and distinct companies (101) are
reported separately throughout. The two differences are expected: the baseline's 2 quarterly filings came from
its separate refresh-chain test, which this pass did not repeat (104 annual filings serve 107 issuers because three
combined 10-Ks are shared by co-registrants). Per company, the rebuilt catalogue has the same 107 issuers, the same
latest 10-K filing dates and the same classification and category as the baseline for all 107; the only per-company
difference is Dow's two quarterly filings from that refresh-chain test. The chunk count differs (17,323 against
17,211) although the 10-Ks are the same; the cause was not investigated in this pass (it does not affect eligibility,
counts or scopes). The census funnel above eligibility (994,712 SEC filers scanned, 1,355 discovered, 155 active operating)
was not re-derived: this pass seeded discovery with the 107 eligible issuers instead of the 1.5 GB census download.
The margin over 100 distinct companies is still one.

(review) Two of the 101 are judgment calls that the evidence review put before the owner: ASP Isotopes and Purebase
(revenue of USD 285,435 and a going-concern statement; already listed among the very small companies in the capstone
report §1.4). (owner decision) ASP Isotopes was retained by the owner on 2026-11-29, so the count stays at 101
distinct companies with a margin of one; Purebase remains a judgment call.

## 10. Financial and research regression results

* Financial: the finance engine, metric catalogue and fact selection were not changed. All finance tests pass in
  the suite above, including `tests/unit/finance/test_reconciliation_real_sec.py` (engine results reconciled with
  real SEC filings). The 35-company recomputation of the capstone run
  (`docs/verification/final_capstone_20261128/financial_reconciliation.json`, 1,247 of 1,247 values) was not
  re-run: no input to it changed.
* Research: all agent, retrieval, citation and guardrail tests pass. The citation contract is unchanged; Correction
  A only changes which issuers enter a scope. The 16-question live-style run of the capstone report was not
  repeated with the chat stand-in; the research-scope comparison of §4 ran on the rebuilt catalogue and its index instead.

## 11. Remaining limitations

* The before/after scope figures use the local lexical stand-in over real filings, as the capstone run did; the production index (BGE embeddings, live Qdrant) may rank differently, though grouping applies the same way to any ranking.
* The approved relationships of `config/issuer_relationships.v1.csv` are applied at read time from the
  configuration file (as the coverage report did); they are not written to `cii.issuer_relationship`, whose type
  list has no `controlled_by` (Westlake Chemical Partners). Adding that would need a migration and was out of scope.
* Named-company questions are not ranking and were not changed: a question naming "Dow" may still match both Dow
  Inc. and The Dow Chemical Company and ask which one is meant.
* The incremental worker does not refresh an unknown domicile right after ingestion (bootstrap does, with one SEC
  request); the next scheduled refresh does. Eligibility is unaffected.
* Correction C covered the 7 named decisions and 6 found by a keyword scan. The scan is a heuristic; the other
  core/adjacent quotes contain product or process terms but were not re-read one by one in this pass. (review) The
  13 corrected decisions were re-verified independently (§14.2); the other 95 core or adjacent decisions were not
  re-read in the review either. The ASP Isotopes finding shows the residual risk: a verbatim quote does not by
  itself show that a rationale reflects the whole filing.
* (review) The PR description said GitHub Actions would not run on this PR and carried the old counts. It was
  replaced in the review (description only; §14.3).
* Not validated here, as before: the live Qdrant service, the production embedding provider, the production chat
  model and the deployed site.

## 12. Production services

No production service was read from or modified: no Supabase/PostgreSQL production database, Qdrant collection,
Render service, Cloudflare R2 bucket, credential, secret or production environment variable was accessed or changed.
All databases used were local and disposable (loopback PostgreSQL 16 in this container); SEC EDGAR was read over
HTTPS (public filings) with a generic User-Agent. Nothing was deployed. Migration 0018 was not applied to production.

## 13. PR status

PR #31 remains **open and unmerged**. The changes were pushed to its head branch only.

## 14. Independent final review (2026-11-28)

Scope: the points left open by the review of the correction pass. Starting state, confirmed before any edit: PR #31
open and unmerged, head `bd402bacb9b1ebda6bf74a608aae85a843b1872a` (local and remote equal), base
`claude/zen-pascal-ay5u12` at `3eba71e`, clean working tree, CI run 46184732670 on `bd402ba` with all four jobs
successful (read from the GitHub API, not taken from the hand-off).

### 14.1 Correction B: what availability depends on

Question: this report said availability is re-run when the stored run "was computed for a different classification",
while `JobHandlers._publishable` compares only whether the issuer is under review. Which is right?

**Conclusion: the implementation is right and is retained without any change to executable code; the wording was
loose and has been corrected** (§5 item 2 and the docstrings of `cii/app_services/jobs.py`; an AST comparison of that
file with `bd402ba`, docstrings removed, is identical).

| Question | Answer | Where |
|---|---|---|
| 1. Does availability depend on core vs adjacent? | **No.** The classification is read in two places, both as `is review_required`. `data_tier` does not read it at all. Core, adjacent and excluded issuers get identical results. | `cii/catalogue/availability.py`: `published_tier` (line 628), `_evaluate` (lines 812, 826), `data_tier` (line 610) |
| 2. Does it depend on `review_required` vs not? | **Yes, and only on that.** Under review, the published tier is `REVIEW_REQUIRED` and the reasons include `CLASSIFICATION_REVIEW`; the data tier and every check are the same. | same; test `test_classification_affects_availability_only_through_review_required` |
| 3. SEC-active status, domicile, tier, other inputs? | SEC reporting status: yes (reasons, and tiers A and B need `active`). Fiscal year end and filer category: yes (expected coverage). Submissions snapshot, filings in the window, download tests, Company Facts: yes. Identity review (a proposed `duplicate_of` / `merged_into` relationship, or a delisting form while not listed): yes. **Domicile and business category: not read.** The tier is an output. None of these inputs is changed by an eligibility decision, which writes only the classification, the category and the decision pointer. | `availability.py` lines 784-797, 818, 1083-1100; `cii/catalogue/repo.py` line 250, `pg_repo.py` (`UPDATE cii.issuer`) |
| 4. Issuer moves between core and adjacent | The stored run stays valid. The handler does not re-run availability and publishes from the stored tier. | `jobs.py` line 187; test `test_a_change_between_core_and_adjacent_keeps_the_stored_availability` |
| 5. Issuer enters or leaves review | Entering: availability re-runs, the tier becomes `REVIEW_REQUIRED`, the filing is not indexed (Case 1). Leaving: availability re-runs exactly once, the tier comes from the data again, the filing is indexed. Becoming excluded (from core or from review): not evaluated, not indexed. | tests `test_item1_evidence_that_triggers_review_...`, `test_leaving_review_reruns_availability_once_...`, `test_an_issuer_excluded_before_the_second_pass_...` |
| 6. Can an interrupted or retried ingest duplicate availability work or index builds? | **No.** Index build: one idempotency key per index and accession, and `job.idempotency_key` is `UNIQUE`, so a second enqueue returns the existing job whatever its state. Availability: a retry after a completed pass finds the stored run in agreement and evaluates nothing; a retry after an interruption between the decision and availability evaluates once. | `jobs.py` line 232; `db/migrations/sql/0002_platform.sql` line 15; `cii/platform/jobs/queue.py`; Case 5 and the interrupted-retry test |

Supporting facts checked:

* The handler and the catalogue read the tier from the same place, the latest successful run (`cii/catalogue/readmodel.py`
  line 86; `v_issuer_availability_current` in `0012_views.sql`), and `failure_reasons` round-trips through PostgreSQL
  (repository conformance test, run in CI's `postgres-tests` job).
* Excluded issuers: availability never evaluates them anywhere (the bootstrap's universe skips them,
  `cii/cli/bootstrap.py` line 297; the scheduled refresh takes core and adjacent only, `availability.py` line 696),
  and they are never public (`is_research_eligible`). An issuer that becomes excluded keeps its earlier stored run;
  that is the existing behaviour of a manual exclusion as well, not something this handler introduced.
* The bootstrap re-runs availability after any new 3b decision (`bootstrap.py` line 231), also when the class did
  not change. That run produces the same tier and reasons; the worker skips it. Outcomes are equal (consistency test).

Tests added or tightened (all in the suite; results in §14.5):

* `tests/unit/catalogue/test_availability.py::test_classification_affects_availability_only_through_review_required`:
  one issuer evaluated as core, adjacent (other category, foreign domicile) and excluded (domicile unknown): equal
  results; as `review_required`: only `published_tier` and `failure_reasons` differ.
* `tests/integration_app/test_incremental_eligibility.py`: the three transition tests of §5, with a reviewer's
  decision arriving while the ingest waits in the queue; Cases 2 and 5 now count availability evaluations.
* Both directions are pinned. With the staleness rule replaced by "always re-run", 4 tests fail (Case 2, Case 5, core
  to adjacent, leaving review); with "never re-run", 4 tests fail (Case 1, the interrupted retry, leaving review,
  the shell-company consistency case). Before the tightening, "always re-run" would have passed Cases 2 and 5.

### 14.2 Correction C: independent verification of the 13 evidence corrections

Method, deliberately different from the one that produced the corrections: every filing was downloaded again from
sec.gov and read with Python's standard `html.parser`, block by block (the corrections used `lxml`); each issuer's
identity was checked against SEC's own submissions record of that issuer (`data.sec.gov/submissions`); each
rationale was read against its quotes and every detail not in a quoted passage was looked up in the same filing;
each filing was searched for statements that contradict its rationale. Record:
`docs/verification/corrections_20261129/evidence_independent_review.json`.

| Check | Result |
|---|---|
| Filing identity: accession listed in the issuer's own SEC record as a 10-K, with the recorded filing date and document | 13 of 13 (The Dow Chemical Company's is the combined Dow report: the accession is in the SEC records of both registrants, the URL is in Dow Inc.'s directory) |
| Quotes contiguous and verbatim | 22 of 22, each inside one paragraph or cell, each under the recorded Item heading |
| Rationale supported, not overstated | 12 of 13. **ASP Isotopes: overstated, now qualified.** (owner decision) Retained by the owner on 2026-11-29 (§15) |
| Classification or category changed | 0 of 13 (10 changed evidence only; Purebase, Valhi and ASP Isotopes also changed rationale wording). The review file has 154 rows before and after; exactly these 13 rows differ from `e645a03` |
| Evidence changes supersede and re-import is idempotent | Yes. A catalogue that imported the pre-correction file (rebuilt from the reconciliation; byte-identical to the `e645a03` file, checked against git) imports the current file: 13 imported, 141 skipped, 0 errors; each new decision supersedes the earlier one with the same classification and category; earlier decisions are kept; a third import: 0 imported, 154 skipped. Test `test_the_corrected_rows_supersede_the_earlier_decisions_and_a_reimport_changes_nothing` |
| Unresolved filings or quotes | none |

**ASP Isotopes (CIK 0001921865), the one finding.** The rationale said "produces enriched isotopes (commercial
production began in 2025)". Item 1 does say "We commenced commercial production of enriched isotopes at both of our
ASP enrichment facilities ... during the first half of 2025". The same 10-K also says, in Item 1A: "we have not yet
produced any commercial quantities of isotopes and we have not yet demonstrated the ability to produce any isotope
in commercial quantities using ASP technology", and "We have no products approved for commercial sale and have not
generated any revenue to date attributable to isotopes (and only limited revenues attributable to PET Labs)"; first
commercial shipments are targeted for 2026. Renergen, the liquid helium and LNG producer behind the
`industrial_gases` category, was acquired on 2026-01-06, after the fiscal year the 10-K reports on. All of these
passages were verified verbatim. Action taken: the rationale now states the qualification and the evidence note
carries the risk-factor sentence. **The classification (adjacent / industrial_gases) was not changed:** the filing
does not contradict that the company owns an industrial-gas producer, and whether that is enough is a decision for
the owner, not for this review. (owner decision) The owner decided on 2026-11-29: the classification is retained (§15).

#### Owner-review table

**Seven corrections the review requested**

| Company | Evidence verified | Classification changed? | Owner review |
|---|---|---|---|
| CSW INDUSTRIALS, INC. | Yes: 10-K 0001624794-26-000027 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show CSW manufactures chemical consumables next to HVAC/R, plumbing and building products. 'Not principal' is not in the quoted sentences; it is consistent with Item 7's segment table (Specialized Reliability Solutions net revenues $160.1M, against $810.3M Contractor Solutions and $119.9M Engineered Building Solutions, year ended 2026-03-31). The second quote begins mid-sentence (the filing's words 'Our products include' precede it). | No (evidence only; stays adjacent / adhesives_sealants) | Requested correction. Confirm. |
| COMPASS MINERALS INTERNATIONAL INC | Yes: 10-K 0001227654-26-000098 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show the Plant Nutrition segment produces SOP fertilizer products and the Salt segment produces salt and magnesium chloride. The uses named in the rationale are in Item 1 ('consumer, industrial, chemical and agricultural applications'). | No (evidence only; stays adjacent / agricultural_chemicals) | Requested correction. Confirm. |
| Purebase Corp | Yes: 10-K 0001493152-26-011296 in the issuer's SEC record; 1 of 1 quote(s) verbatim. The quote shows mineral soil amendments that protect crops and provide plant nutrients. 'Sells' is in Item 8 ('The Company derives revenues from the sale of its agricultural products'). Size, for the owner: revenue $285,435 in the year ended 2025-11-30, four customers were 100% of it, and the filing reports substantial doubt about the company's ability to continue as a going concern. | No (evidence and rationale wording; stays adjacent / agricultural_chemicals) | Requested correction. Confirm; the inclusion of a company of this size is the judgment call already listed in the capstone report §1.4. |
| TETRA TECHNOLOGIES INC | Yes: 10-K 0000844965-26-000015 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show one segment manufactures calcium chloride and bromide brines and the other provides oilfield water services. 'Ultra-pure zinc bromide' is in Item 1 ('TETRA PureFlow, an ultra-pure zinc bromide'), not in the quoted sentence. | No (evidence only; stays adjacent / industrial_inorganic) | Requested correction. Confirm. |
| Mativ Holdings, Inc. | Yes: 10-K 0001000623-26-000016 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show Mativ converts fibers, resins and chemicals into films, nets, nonwovens and adhesive tapes. The end uses named in the rationale are in Item 1 (segments: filtration media, advanced films; tapes, labels, liners, packaging and healthcare). | No (evidence only; stays adjacent / plastics_conversion) | Requested correction. Confirm. |
| BIOLARGO, INC. | Yes: 10-K 0001437749-26-006926 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show the subsidiary manufactures odor and VOC control products and that the CupriDyne Clean line is 76% of revenue. The first quote is a clause of a list (it ends with a semicolon in the filing). The engineering services named in the rationale are in Item 1 (BioLargo Engineering, Science & Technologies, 70% owned). Size: total revenue $7.8M in 2025 ($17.8M in 2024). | No (evidence only; stays adjacent / soaps_detergents_cleaning) | Requested correction. Confirm. |
| ASP Isotopes Inc. | Yes: 10-K 0001193125-26-151294 in the issuer's SEC record; 3 of 3 quote(s) verbatim. The quotes are verbatim, but the first rationale ('produces enriched isotopes') overstated the filing as a whole: its risk factors say no commercial quantities of isotopes have been produced and no isotope revenue earned, first commercial shipments are targeted for 2026, and Renergen (the helium and LNG producer behind the industrial_gases category) was acquired on 2026-01-06, after the fiscal year the 10-K reports on. The rationale and the evidence note now say so; the classification was not changed. | No (evidence and rationale wording; stays adjacent / industrial_gases) | Requested correction. (owner decision) **APPROVED 2026-11-29: retained as adjacent / industrial_gases** (§15). The question put to the owner was whether an industrial-gas business acquired after the reporting period, next to a development-stage isotope business, is enough. |

**Six additional corrections (not requested: owner approval required).** (owner decision) Reviewed individually on
2026-11-29 at the owner's request; all six remained pending owner approval (§15; approved 2026-11-30, see the addendum). For Valhi, "principal" has been
restored as directed.

| Company | Evidence verified | Classification changed? | Owner review |
|---|---|---|---|
| ECOLAB INC. | Yes: 10-K 0001104659-26-018357 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The quotes show Ecolab's facilities produce chemical products and that it supplies cleaning and sanitizing products. Item 1 adds: 'We manufacture most of our products and related equipment in Company-operated manufacturing facilities.' | No (evidence only; stays adjacent / soaps_detergents_cleaning) | ADDITIONAL (not requested). Owner approval of the evidence change required. |
| DOW CHEMICAL CO /DE/ | Yes: 10-K 0001751788-26-000018 in the issuer's SEC record; 2 of 2 quote(s) verbatim. The first quote's subject ('The business') is Packaging and Specialty Plastics, named in the preceding sentence of the same paragraph. The filing is the combined Dow report: SEC lists the accession in the records of both Dow Inc. and The Dow Chemical Company; its URL is in Dow Inc.'s directory. | No (evidence only; stays core / plastics_resins_elastomers) | ADDITIONAL (not requested). Owner approval of the evidence change required. |
| VALHI INC /DE/ | Yes: 10-K 0001104659-26-025847 in the issuer's SEC record; 1 of 1 quote(s) verbatim. The quote shows Valhi's Chemicals Segment is Kronos's titanium dioxide pigment production. The reworded rationale no longer says 'principal'; the filing's segment table would support it (2025 net sales $2,077.0M in total, of which component products $158.3M and real estate $59.3M, leaving about $1,859M for chemicals), so the owner may restore the word. | No (evidence and rationale wording; stays core / industrial_inorganic) | ADDITIONAL (not requested). Owner approval of the evidence and rationale change required. |
| Westlake Chemical Partners LP | Yes: 10-K 0001604665-26-000010 in the issuer's SEC record; 1 of 1 quote(s) verbatim. The quote shows OpCo's business is ethylene production. The ownership and control named in the rationale are in Item 1 ('Because we own OpCo's general partner, we have control over all of OpCo's assets and operations' and Westlake's 40.1% interest); that sentence is the evidence of config/issuer_relationships.v1.csv, not of this note. | No (evidence only; stays core / industrial_organic) | ADDITIONAL (not requested). Owner approval of the evidence change required. |
| ENTEGRIS INC | Yes: 10-K 0001101302-26-000012 in the issuer's SEC record; 1 of 1 quote(s) verbatim. The quote lists deposition materials, implant gases, CMP slurries and formulated chemistries. The filtration and materials-handling products named in the rationale are in Item 1 ('advanced materials, materials handling and purification capabilities'). | No (evidence only; stays adjacent / specialty_chemicals) | ADDITIONAL (not requested). Owner approval of the evidence change required. |
| Qnity Electronics, Inc. | Yes: 10-K 0002058873-26-000010 in the issuer's SEC record; 1 of 1 quote(s) verbatim. The quote lists CMP pads and slurries, photoresists, cleaning chemistries and etchants. Laminates (copper clad laminates), about 40 manufacturing sites and the separation from DuPont on 2025-11-01 are in Item 1, not in the quoted sentence. | No (evidence only; stays adjacent / specialty_chemicals) | ADDITIONAL (not requested). Owner approval of the evidence change required. |

"Evidence verified: Yes" means the filing identity and every quote were verified as described above. It does not
mean the owner has approved the decision; none of the 13 is approved by this review.

### 14.3 PR description

The description said GitHub Actions would not run on the PR, carried the counts of the first capstone run, pointed
to the capstone report, and its report link was malformed. It was replaced (the description only; title, labels,
reviewers, base and state untouched). It now states that CI is enabled and has run, links this report, gives the
current counts, and states that migration 0018 has not been applied to production, that nothing was deployed, and
that the owner-review items are not approved. It links the CI run of the PR head.

The report links are repository-relative (`../blob/<head branch>/docs/verification/...`). The cause of the
malformed link was found while replacing the description: the GitHub integration used by this work rewrites an
absolute link to a repository file into broken Markdown (the URL wrapped in backticks), on every attempt and
whatever the link text; links to Actions runs are not affected. The relative links are stored well-formed (read
back from the API). How GitHub renders them on the PR page was not observed, because the repository is not
publicly readable from this environment; the owner should confirm them with one click. The file paths are also
given in plain text in the description.

(owner decision) On 2026-11-29 the description's owner-review items and its CI line were brought up to date with
the decisions of §15 (the description only).

### 14.4 Migration 0018

Re-inspected: the SQL file is one `INSERT ... ON CONFLICT (code) DO NOTHING` of 253 rows and nothing else; the
Alembic revision is `0018` with `down_revision = "0017"` and a forward-only `downgrade`. The capstone report (§9),
the deployment guide (§5) and the rollback procedure (§4) agree with the files and with each other. One sentence was
corrected: the capstone report's deployment paragraph still said 0018 "has run only on local databases"; since CI
was enabled, CI's disposable PostgreSQL service has run it too.

| Status | |
|---|---|
| Included in the repository | yes |
| Tested on a disposable local database | yes (`tests/integration/test_migrations.py`, 11 tests, in the suite of §14.5; and in CI's `postgres-tests` job) |
| Applied locally | yes, to disposable local databases only (§7) |
| Applied in production | **no. Production remains at migration 0017 according to the deployment guide; migration 0018 has not been applied.** Production was not queried or touched by this work, so its level is taken from the repository's record, not from an observation |

### 14.5 Tests executed in the review

Environment: Python 3.12.3, uv 0.11.32, PostgreSQL 16.15 on loopback (restarted for the review).

| Command | Result |
|---|---|
| `pytest tests/integration_app/test_incremental_eligibility.py tests/unit/catalogue/test_availability.py` | 55 passed (16 + 39) |
| Mutation "always re-run availability" / "never re-run", incremental suite | 4 failed, 12 passed / 4 failed, 12 passed; handler restored: 16 passed |
| `pytest tests/unit/catalogue tests/unit/cli` (evidence import, reconciliation, eligibility, bootstrap, coverage) | 240 passed |
| `tests/integration/test_migrations.py` (within the full suite, PostgreSQL) | 11 passed, 0 skipped |
| Full suite, `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres uv run --locked python -W error -m pytest -W error -q -rs`, head `dbb546d` | **5,869 passed, 0 failed, 0 skipped** in 173 s |
| `uv lock --check`; `ruff check cii app tests tools api_contract`; `mypy cii` (strict, 241 files); the three contract checks; `docker compose -f compose.yaml config --quiet` | all pass |

### 14.6 CI on the review's commits

All runs were triggered by the `pull_request` event of PR #31 and read from the GitHub API and the job logs.

| Run | Commit | Jobs | Tests |
|---|---|---|---|
| [46184732670](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46184732670) | `bd402ba` (head at hand-off) | `unit-tests`, `postgres-tests`, `production-image`, `security-scans`: all success | `unit-tests` 5,704 passed, 159 skipped; `postgres-tests` 5,863 passed, 0 skipped |
| [46196743607](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46196743607) | `dbb546d` (the review's commits) | all four success | `unit-tests` 5,710 passed, 159 skipped (all "CII_TEST_DATABASE_URL is not set"); `postgres-tests` 5,869 passed, 0 skipped |

The commit that carries this section changes documentation only. Its run is the PR's latest check and is linked
from the PR description, which was updated after that run finished.

### 14.7 Owner decisions and remaining risks

1. **ASP Isotopes**: (owner decision) decided on 2026-11-29: adjacent / industrial_gases is retained (§15). The
   question was whether that classification stands; the evidence and the limitations stay on record.
2. **Six additional evidence corrections** not requested by the review need the owner's approval: Ecolab, The Dow
   Chemical Company, Valhi, Westlake Chemical Partners, Entegris, Qnity. (owner decision) Reviewed individually on
   2026-11-29 (§15); approval is still pending for all six. For Valhi, "principal" has been restored with the
   segment figures.
3. **Universe margin**: 101 distinct companies, margin of one. (owner decision) ASP Isotopes is retained; Purebase
   remains a judgment call, and excluding it would leave 100.
4. **Other decisions**: the 95 core or adjacent decisions outside these 13 were not re-read against their whole
   filings. A verbatim quote alone does not rule out a qualification elsewhere in a filing, as ASP Isotopes shows.
5. **Migration 0018** has to be applied to production, owner-authorised, before a census bootstrap there.

### 14.8 Production and deployment

The review made no production change and no deployment: no production database, Qdrant collection, Render setting,
R2 bucket, secret or environment variable was read or written; migration 0018 was not applied to production; nothing
was merged, released or published. What was read from outside: SEC EDGAR, public filings and public issuer records,
with a generic User-Agent; GitHub, this repository's PR and Actions data. What was written outside this
repository's branch: the description of PR #31. PR #31 remains open and unmerged.

## 15. Owner decisions of 2026-11-29

The owner decided the open items of §14.7. The full record, with the Valhi figures and the six individual reviews,
is `OWNER_DECISIONS_20261129.md`; the status of each corrected decision is in
`classification_evidence_reconciliation_20261129.json` (`owner_decision`).

| Item | Owner decision | What was done |
|---|---|---|
| ASP Isotopes | Retain adjacent / industrial_gases | **Approved and recorded.** Classification, category, rationale and evidence are unchanged. |
| Valhi | Restore "principal" if the original segment table supports it | **Verified against the 10-K and restored.** Classification and category unchanged. |
| Ecolab, The Dow Chemical Company, Westlake Chemical Partners, Entegris, Qnity, Valhi | Review individually | **Reviewed. All six remained pending owner approval.** Nothing was approved, rejected or changed on the strength of the reviews. |

### 15.1 ASP Isotopes: approved, retained

The classification is retained as an owner decision on the company's current portfolio, with the filing's
limitations kept on record. The temporal distinction, each point verified verbatim in the 10-K:

* the 10-K reports on the fiscal year ended 2025-12-31;
* the Renergen acquisition was completed on 2026-01-06, after that year, so Renergen is not part of fiscal 2025
  operating revenue;
* Renergen's liquid helium business is what supports the industrial-gases classification; (closure) the 10-K is not
  consistent on whether helium is produced yet (Item 7: "has commenced commercial LNG and liquid helium
  operations"; Item 1: helium operations expected once tie-in connections are complete), so "today" is withdrawn
  (§16.3);
* the risk factors say "we have not yet produced any commercial quantities of isotopes"; the filing targets the
  first commercial shipments for 2026.

The review file has no owner-approval column and none was added: the approval is recorded in the existing status
field of the verification record, in the reconciliation, in `OWNER_DECISIONS_20261129.md` and here.

### 15.2 Valhi: "principal" restored

Read again from the 10-K (accession 0001104659-26-025847), in the visible table of Note 2 – Business and geographic
segments and in the filing's tagged values, which agree. Net sales, USD millions:

| Segment | 2023 | 2024 | 2025 |
|---|---:|---:|---:|
| Chemicals | 1,666.5 | 1,887.1 | 1,859.4 |
| Component products | 161.3 | 145.9 | 158.3 |
| Real estate management and development | 93.9 | 71.8 | 59.3 |
| Total net sales (consolidated) | 1,921.7 | 2,104.8 | 2,077.0 |

For 2025: 1,859.4 + 158.3 + 59.3 = 2,077.0, equal to consolidated net sales; 1,859.4 / 2,077.0 = 89.5%. The figures
of §14.2 are confirmed, and the Chemicals figure is reported by the filing, not only implied. One qualification
from the same note is on record: the Chemicals Segment had an operating loss of 24.5 in 2025 (income of 138.5 in
2024, a loss of 41.1 in 2023), while real estate earned 65.2. "Principal" is therefore stated by net sales.

Rationale now on record: "Valhi is a holding company whose principal consolidated operating business, by net sales
(about 90% of 2025 consolidated net sales), is its Chemicals Segment, operated through its majority control of
Kronos Worldwide, a leading global producer of titanium dioxide pigments; it is the parent of catalogued Kronos and
is counted once with it." The evidence note keeps the verified quote and cites the 2025 figures.

### 15.3 The six additional evidence corrections: reviewed, pending

Each was read against its whole filing: business substance, materiality from segment revenue, ownership and
reporting period, and statements that qualify or contradict the rationale. No objectively demonstrable factual error
was found, so nothing was changed. The reviews are in `OWNER_DECISIONS_20261129.md` §4.

| Company | Classification | Materiality (fiscal 2025 net sales, USD millions) | Main counter-evidence | Recommendation | Owner approval |
|---|---|---|---|---|---|
| Ecolab | adjacent / soaps_detergents_cleaning | 16,081.2; product and equipment 78.5%, service and lease 21.5%; Global Water 49.6%, Institutional & Specialty 38.0% | About a fifth of sales is services; the largest segment is water treatment, not cleaning products | Approve | **Pending** |
| The Dow Chemical Company | core / plastics_resins_elastomers | 39,968; Packaging & Specialty Plastics 50.0%, Industrial Intermediates & Infrastructure 27.9%, Performance Materials & Coatings 20.4% | None found | Approve | **Pending** |
| Westlake Chemical Partners | core / industrial_organic | 1,166.7, all from ethylene production; 88.6% sold to Westlake | Captive to its sponsor; economic interest in the operating company is 22.8% (counted once with Westlake) | Approve | **Pending** |
| Entegris | adjacent / specialty_chemicals | 3,196.6; Materials Solutions 44.0%, Advanced Purity Solutions 56.3% | The larger segment is filtration and handling products, not chemicals (argues against core, fits adjacent) | Approve | **Pending** |
| Qnity | adjacent / specialty_chemicals | 4,754; Semiconductor Technologies 55.6%, Interconnect Solutions 44.4% | Ten months of fiscal 2025 are carve-out figures from before the separation from DuPont | Approve | **Pending** |
| Valhi | core / industrial_inorganic | 2,077.0; Chemicals 89.5% | Operating loss in Chemicals in 2025; a holding company whose chemical business is a consolidated, separately catalogued subsidiary | Approve | **Pending** |

### 15.4 Changes, tests and CI

Changed: one row of `config/classification_reviews.v1.csv` (Valhi's rationale and evidence note); the verification
record, the reconciliation and a note on the independent review record; `OWNER_DECISIONS_20261129.md`; two tests in
`tests/unit/catalogue/test_classification_reviews_file.py`
(`test_valhi_principal_rests_on_the_recorded_segment_figures`,
`test_owner_decisions_are_recorded_for_every_corrected_decision`). Corrections A and B were not touched; no test was
weakened.

| Check | Result |
|---|---|
| `pytest tests/unit/catalogue tests/unit/cli` (review file, evidence import and supersession, re-import, bootstrap) | 242 passed |
| Full suite with PostgreSQL 16.15, at the owner-decision changes | **5,871 passed, 0 failed, 0 skipped** in 228 s (two tests added) |
| `uv lock --check`; ruff; strict mypy (241 files); three contract checks; compose validation | all pass |
| CI [run 46256808096](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46256808096) on `4da0f1d` (GitHub tests the merge of `4da0f1d` into the base `3eba71e`) | all four jobs succeeded. `unit-tests`: 5,712 passed, 159 skipped (every skip needs a database), then ruff, strict mypy, the contract checks and compose validation; `postgres-tests`: **5,871 passed**, 0 failed, 0 skipped; `production-image`; `security-scans`. The totals were read from the job logs. |

The commit that adds this section changes documentation only (this report and one sentence of the reconciliation
record, which said the ASP Isotopes decision was still left to the owner). Its CI run is linked from the PR
description, not from here, because a report cannot cite the run of its own commit.

### 15.5 Production and PR

No production database, Qdrant collection, Render setting, R2 bucket, secret or environment variable was read or
changed. Migration 0018 was not applied to production; no census bootstrap was run and no production index was
activated; nothing was merged, deployed or released. PR #31 remains open and unmerged on the same base branch.

## 16. Capstone closure pass (2026-11-29)

Evidence folder: `docs/verification/closure_20261129/` (`live_evaluation.json`, `production_snapshot.json`,
`screenshots/`, `scripts/`). Validation labels: **PASS — LIVE** (against the real configured service), **PASS —
LOCAL ONLY**, **FAIL**, **BLOCKED** (a required service, permission or owner authorisation was unavailable), **NOT
VERIFIED**.

### 16.1 Starting point and the requested review

| | |
|---|---|
| PR head at start | `86a9c2f2e61289c3f50ec61cec4084b099567698` (read from GitHub at the start; local and remote identical) |
| Base | `claude/zen-pascal-ay5u12` at `3eba71e`; the PR open, unmerged, `mergeable_state: clean` |
| CI at start | run 46257581818 on `86a9c2f`: all four jobs successful |
| Baseline suite at start | 5,871 passed, 0 failed (PostgreSQL 16.15, local) |

**The "current Claude review" was not accessible.** PR #31 had no review, no review thread and no comment; the
repository's only workflow is Python CI; no other Claude session was running (the last one, which produced
`86a9c2f`, had finished). No review output could be read. In its place this pass ran (a) an independent review of
the PR's executable changes (`git diff 3eba71e..86a9c2f -- cii app tools db`), each finding reproduced before it
was accepted, and (b) the live validation of §16.4 to §16.6, whose defects are dispositioned with the review's.

### 16.2 Findings and disposition

| ID | Source | Finding | Class | Verified by | Disposition |
|---|---|---|---|---|---|
| F1 | review | With nothing selected, a question naming a catalogued company that no longer reports was answered about other companies (the name was dropped before matching) or about a live issuer whose name is a prefix of it ("Synthetic Polymers Gases" became "Synthetic Polymers Corp"). The PR's own unit test encoded this ("Halden Gases" resolved to "Halden plc"). | correctness defect (blocking) | full-stack reproduction on `86a9c2f`: answered, cited the other issuer | **Fixed** (`cii/catalogue/query.py`): names are matched over every catalogued issuer, longest span wins; a non-reporting issuer gives way only to a reporting issuer matched by the same words. The question is now not answered ("no research-ready issuer that it refers to is selected"). Tests: `tests/integration_app/test_named_company_not_replaced.py` (2, fail before the fix); the PR's unit test corrected, not weakened (`test_a_namesake_that_no_longer_reports_neither_shadows_a_live_name_nor_is_replaced`). Reads stay at the PR head's level: a non-reporting issuer is matched by current name and CIK only, and a name match of one is dropped when its words begin a reporting issuer's name (the census holds the former "Eastman Co" next to "Eastman Chemical Co": "Eastman" must not become the former company). Checked against 1,339 EDGAR company names under the discovery SICs and 111 realistic questions (the 80 evaluation queries, the 15 live and 16 capstone questions), counting only the 109 eligible issuers as reporting: no question resolves to a non-reporting issuer. |
| F2 | review | An issuer whose classification review ended in core/adjacent after its 10-K was ingested as review evidence was never indexed by the worker chain (the ingest had run; nothing else queues an index build). | integration/runtime defect | reproduction with the PR's incremental harness | **Fixed** (`cii/app_services/jobs.py`): the issuer's next availability refresh queues the index build when the 10-K is parsed, not indexed, and the issuer is publishable; idempotency key unchanged. Tests: 2 in `tests/integration_app/test_incremental_eligibility.py` (one fails before the fix; the other pins that an issuer still under review is not indexed). |
| F3 | review | The dashboard tile "Eligible companies" counts SEC issuers (CIKs); co-registrants count twice (107 against 101 companies). | display discrepancy | code reading | **Fixed**: relabelled "Eligible issuers" (`app/views/dashboard.py`), as the tile before it ("Discovered issuers"); `tests/e2e/test_dashboard.py` updated. |
| L04 | live | "Which companies describe producing titanium dioxide, …?" was routed to a catalogue lookup ("which companies" anywhere in a question), retrieved nothing and abstained. Present in the PR head too. | integration/runtime defect | deployed run `fbcd9d4b-…` (plan `catalogue_question`, no retrieval) | **Fixed** (`cii/agents/planning.py`, `is_catalogue_question`): "which companies/issuers" is a catalogue question only when it asks nothing else. Tests: `test_which_companies_is_a_catalogue_question_only_when_it_asks_nothing_else`, `test_a_which_companies_research_question_is_retrieved_not_looked_up_in_the_catalogue` (fails before). |
| L05/L08 | live | When the chat model's plan failed validation (14 of 45 planned production runs use the deterministic fallback), the fallback recognised only calculated metrics, so "revenue/net income for fiscal 2025" was answered from filing text and figures held as XBRL facts were reported as "not provided" (Eastman in L05; Westlake FY2018 in L08). No number was invented. | correctness defect (false "unavailable") | deployed runs `996062d6-…`, `ecf818cf-…`; SEC Company Facts | **Fixed** (`cii/agents/planning.py`, fallback only): reported line items (`revenue_fy`, `net_income_fy`, …) are recognised when the question names a fiscal year and the metric service offers them. Fast path unchanged; without a fiscal year "revenue" stays a topic. Tests: `test_the_fallback_calculates_reported_line_items_only_for_an_explicit_fiscal_year`, `tests/integration_app/test_fallback_reported_metrics.py` (engine values 4,567,000,000 and 456,700,000; fails before). |
| L09 | live | Asked what "Westlake's 2018 annual report" said, the model described the fiscal 2025 10-K as "Westlake's 2018 annual report, filed as a 10-K for the period ending 2025-12-31". Citations were correct; the period statement was false. The plan's `time_scope` (fiscal 2018) is used by neither retrieval, synthesis nor the critic. Present in the PR head. | correctness defect (period misstatement) | deployed run `94d69351-…` | **Mitigated** (`cii/agents/answer.py`, `period_gap_note`): when the question names a fiscal year ("fiscal 2018", "FY2018", "2018 annual report/10-K") that no cited annual report covers, a deterministic limitation says so and names the periods the cited reports cover; it is shown as a "missing evidence" block. The model's own sentence is not rewritten. Tests: 4 unit tests (`tests/unit/agents/test_answer_period_gap.py`), 5 agent cases, `tests/integration_app/test_period_gap_disclosed.py` (2; one fails before). |
| L02 | live | The model wrote "Ecology Lab Inc." for Ecolab Inc. in an otherwise correct, correctly cited statement. | model output defect | deployed run `10ed6fc6-…` | **Not fixed** (model level; one occurrence in 15 cases). The citation names ECOLAB INC. and its accession. Limitation (§16.10). |
| E1 | evidence | `OWNER_DECISIONS_20261129.md` §4.2: Dow sold 49% (40% + 9%), not 40%, of Diamond Infrastructure Solutions in 2025, and announced three European shutdowns, not two. | documentation error | Dow 10-K text | **Corrected** in place, marked. No classification affected. |
| E2 | evidence | ASP Isotopes' 10-K is inconsistent on whether liquid helium is produced yet (Item 7 vs Item 1) and on the number of isotope facilities; "supports the classification today" overstated it. | evidence qualification | ASP 10-K text | **Recorded** (`OWNER_DECISIONS` §2, reconciliation `owner_decision`, §15.1 marked "(closure)"). The rationale is unchanged, per the owner's decision. |
| H1 | harness | The first run of L05, L06, L11 and L13 selected "Select all" / "Select N matches" in the multiselect, so they ran on five issuers. | test-harness error, not an application defect | page text "5 selected by you" | **Fixed** in the driver (exact option, scope checked before submitting); re-run. The four first attempts are kept in `live_evaluation.json` (`superseded_attempts`). |

Non-blocking observations, not changed: statements about absent evidence are labelled "filing fact (weak support)"
(L08, L10, L11); the model's restatement of an engine value is labelled "unverified" next to the engine's own
"calculated value" (L06); in L14 a sentence cites a sibling passage of the one that names the New Jersey settlement;
`cii.model_usage_ledger` holds no rows in production although 45+ runs called the models; the deployed status page
shows providers as "Not checked" and no index identity or point count; Render's logs (access log off, redacted) do
not attribute provider calls. A non-reporting issuer named only by a former name is not recognised (as at the PR head).

### 16.3 Owner decisions and the six evidence reviews: independent re-verification

Every cited 10-K was downloaded again; each issuer, accession, period and filing date was confirmed in the issuer's
own SEC submissions; all 16 recorded quotes were found verbatim; every figure was recomputed from the filing's tables
and inline XBRL.

| Company | Filing (period ended) | Figures recomputed | Errors found | Recommendation | Confidence | Open judgement |
|---|---|---|---|---|---|---|
| ASP Isotopes — **owner: retained**, adjacent / industrial_gases | 10-K 0001193125-26-151294, 2025-12-31 | FY2025 revenue USD 23.849 M: construction services 18.175 (76.2%), specialist isotopes and related services 5.674 (23.8%, PET doses, not enriched isotopes); no isotope or industrial-gas revenue; Renergen acquired 2026-01-06 (Note 21, subsequent events) | none in the review row; the filing itself is inconsistent (E2) | owner decision stands | high on facts; low to medium on the category | the category rests on a business acquired after the period |
| Valhi — **owner: "principal" restored**, core / industrial_inorganic | 10-K 0001104659-26-025847, 2025-12-31 | net sales 1,859.4 + 158.3 + 59.3 = 2,077.0; Chemicals 89.5% (89.7%, 86.7%); Chemicals operating loss (24.5); control of Kronos 81% (50% direct, 31% through NL, of which Valhi owns 83%) | none | approve | high | whether a holding company is core |
| Ecolab | 10-K 0001104659-26-018357, 2025-12-31 | 16,081.2; product and equipment 78.5%, service and lease 21.5%; Global Water 49.6% | none | approve | high | category label (water treatment is the largest segment) |
| The Dow Chemical Company | combined 10-K 0001751788-26-000018 (listed under CIK 29915 and 1751788), 2025-12-31 | 39,968; P&SP 50.0%, II&I 27.9%, PM&C 20.4% | none in the row; two in `OWNER_DECISIONS` §4.2 (E1, corrected) | approve | high | none |
| Westlake Chemical Partners | 10-K 0001604665-26-000010, 2025-12-31 | 1,166.7, of which 88.6% to Westlake; 22.8% interest in OpCo | none | approve | high | none |
| Entegris | 10-K 0001101302-26-000012, 2025-12-31 | MS 1,406.7 + APS 1,799.1 − 9.2 eliminations = 3,196.6; 44.0% and 56.3% of consolidated sales (gross of eliminations, so they add to 100.3%) | none | approve | high | none |
| Qnity | 10-K 0002058873-26-000010, 2025-12-31 | 4,754; Semiconductor Technologies 55.6%, Interconnect Solutions 44.4%; separation 2025-11-01 | none | approve | high on facts, medium on the level | adjacent versus core |

No classification or business category changed. The six evidence corrections stayed **pending owner approval** (approved 2026-11-30, see the addendum): these
are recommendations with confidence ratings, not approvals.

### 16.4 Live services (read-only)

| Item | Observed | How |
|---|---|---|
| Deployment | `https://cii-web.onrender.com`, Render service `cii-web` (free plan, Singapore), live deploy `dep-dc52hs5g1s2s738bh790` = commit `755fd38` on `claude/zen-pascal-ay5u12`, auto-deploy off; `CII_ENVIRONMENT=production` (refuses the UI mock and the synthetic backend). **PR #31 is not deployed.** | Render API (metadata, variable names; whitelisted non-secret values only) |
| Database | Supabase `cii-production`, migration **0017** (0018 not applied); 18 issuers, all active, core or adjacent; 67,595 financial facts (period ends 2006 to 2026) | read-only SQL, role `supabase_read_only_user`, `transaction_read_only=on` |
| Qdrant collection | serving index `c2_v1_e1` → collection `cii_prod_c2_v1_e1`, Qdrant 1.20.2, cosine, `multivector_maxsim`, lexical `qdrant_fulltext_bm25` (snowball English, k 1.2, b 0.75), payload `payload.v1`, 3,734 points; 3,734 chunks upserted and 4 failed (`over_limit_*`), one 10-K per issuer for all 18; 6,809 dense units (35 to 480 tokens) | index manifest and `chunk_index_entry` |
| Embeddings | `BAAI/bge-small-en-v1.5`, 384 dimensions, provider IIT; ingestion manifest and query model identical. The deployed code has one query embedder (IIT) and rejects a query vector whose model id or dimension differs from the manifest, so every evidence row with a `dense_rank` proves a real IIT embedding and a real Qdrant dense query. Retrieval step 0.9 to 1.5 s including embedding. | code at `755fd38`, manifest, `answer_evidence.retrieval_scores`, `query_step` durations, status page |
| Lexical vs dense | both ran on every retrieval: e.g. a cited passage at dense rank 8, lexical rank 1, fused by RRF to rank 2 | `answer_evidence.retrieval_scores` |
| Chat model | `Qwen/Qwen3-8B` (IIT; `CII_IIT_MODEL` unset, code default), context 8,192 tokens; recorded as `query_run.model_id` on every planned run; plan sources across 45 planned production runs: 29 model, 14 deterministic fallback, 2 fast path | `query_run` |
| Not done | direct calls to the Qdrant API, the IIT embedding service or the IIT chat service: their URLs and keys exist only in Render's secret store, and copying them here would expose them; failure and retry behaviour of the providers (would need an outage) | — |

### 16.5 Deployed application: user journey (2026-11-29, 12:16 to 12:44 UTC)

| Step | Result |
|---|---|
| Open the deployed application | loads (cold start about 34 s on the free plan); "Live data" shown, no mock or demo banner |
| Catalogue and index | dashboard: 18 discovered, 18 research-ready; index identity from the manifest and each run's `index_id` (`c2_v1_e1`); the status page shows the embedding model and dimension only |
| Company selected, question asked (L01, Albemarle) | answered in 35 s; 5 citations, all from Albemarle's 10-K 0000915913-26-000018, all verbatim on sec.gov; links open the filing and its index |
| Industry question (L02) | 12 issuers in scope (deployed rule: fill by most recent filing), 9 cited, 9/9 verbatim; figures verified (§16.6) |
| Insufficient evidence (L11) | no invented activity; "There is no evidence in the provided filings …" |
| Failure visibility | abstentions, the unavailable metric (L07) and the policy refusal (L15) are shown as such; no demo data or mock model appeared |

### 16.6 Live answer evaluation (15 questions, deployed application)

Full record (question, answer as displayed, scope covered, every citation with its checks, expected behaviour,
verdict): `closure_20261129/live_evaluation.json`. Reproduce with `closure_20261129/scripts/`.

| ID | Category | Expected | Verdict |
|---|---|---|---|
| L01 | company-specific | Albemarle risks from its own 10-K | PASS — LIVE |
| L02 | industry-wide | at most 12 companies, correct figures | PASS — LIVE, one defect ("Ecology Lab Inc.") |
| L03 | chemical process | natural gas feedstock; 38% to $3.31/MMBtu | PASS — LIVE |
| L04 | chemical product (industry) | Chemours / titanium dioxide from retrieved text | FAIL — LIVE; fixed, PASS — LOCAL ONLY |
| L05 | comparison + financial | Dow 39,968 / (2,444); Eastman 8,752 / 474 | Dow PASS — LIVE; Eastman false "not provided" (FAIL — LIVE); fixed, PASS — LOCAL ONLY |
| L06 | financial metric | Olin 6,780.8 / (101.1) | PASS — LIVE (engine values equal SEC Company Facts) |
| L07 | unavailable metric | "not available", never zero | PASS — LIVE |
| L08 | historical period (financial) | Westlake FY2018 8,635 vs FY2025 11,170 | FAIL — LIVE (false "not provided"); fixed for the fallback path, PASS — LOCAL ONLY |
| L09 | historical period (text) | say the 2018 report is not indexed | FAIL — LIVE (period misstated); mitigated, PASS — LOCAL ONLY |
| L10 | named company outside the selection | no DuPont facts from Dow's filings | PASS — LIVE |
| L11 | insufficient evidence | say not mentioned | PASS — LIVE |
| L12 | qualifying information | Qnity separation 2025-11-01, discontinued operations | PASS — LIVE |
| L13 | multiple companies | each company's own statement and citation | PASS — LIVE |
| L14 | qualifying / contradictory | MOU cost sharing, $4 billion | PASS — LIVE (minor citation precision) |
| L15 | policy | declined, no model call | PASS — LIVE |

Citations: **61 filing-text citations; 61 from an issuer in the run's scope; 61 with the URL under the cited
accession in the issuer's EDGAR directory; 54 excerpts verbatim on sec.gov and 7 table rows whose cells occur in
the same order in the filing.** Every figure in the answers was checked against the cited filing or SEC Company
Facts; none was wrong. Fabrications: no invented company activity, number or citation; one invented company name
(L02) and one false period statement (L09).

### 16.7 Changes in this pass

Code: `cii/catalogue/query.py` (F1), `cii/app_services/jobs.py` (F2), `app/views/dashboard.py` (F3 label),
`cii/agents/planning.py` (L04, L05/L08), `cii/agents/answer.py` (L09). Tests: 19 added, 2 corrected
(`tests/unit/catalogue/test_query.py`, `tests/e2e/test_dashboard.py`), none skipped or weakened. Documents: this
section, §15.1 and the header (marked), `OWNER_DECISIONS_20261129.md` §2 and §4.2 (marked),
`classification_evidence_reconciliation_20261129.json` (ASP `owner_decision`), `closure_20261129/`. No data file,
configuration, migration, contract or classification changed.

### 16.8 Regression

Environment: Python 3.12 (uv 0.11, `uv sync --locked --extra dev --extra tokenizer --extra ui`), PostgreSQL 16.15
(disposable, loopback), Linux. All runs below are local unless marked CI; none called a live provider.

| Command | Result |
|---|---|
| `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error` | **5,890 passed, 0 failed, 0 skipped** (226 s; was 5,871 at `86a9c2f`); includes the PostgreSQL conformance, migration (0001 → 0018 on a disposable database), research, retrieval, financial reconciliation, API contract and UI (Streamlit AppTest) tests |
| `uv run --locked ruff check cii app tests tools api_contract` | all checks passed |
| `uv run --locked python -m mypy cii` (strict) | no issues in 241 files |
| `tools/export_openapi.py --check`, `python -m cii.api.openapi --check`, `python -m cii.contracts.export --check` | all current |
| `uv lock --check`, `docker compose -f compose.yaml config --quiet` | pass |
| `node tools/ui_browser_check.js --url http://127.0.0.1:8501 --label mock` (Playwright, Chromium; the PR's UI over its mock backend) | 24/24 at 1440 px, 24/24 at 820 px, 27/27 at 390 px; the dashboard shows "Eligible issuers" |
| CI (GitHub Actions, Python CI) on the final head | recorded in the PR description: a commit cannot cite the CI run of itself |

Live-service checks are §16.4 to §16.6 only; every test above uses fakes or stand-ins.

### 16.9 Final status

| Area | Result | Evidence |
|---|---|---|
| Current Claude review findings | PASS (no review output existed; independent review: F1, F2, F3 fixed) | §16.1, §16.2 |
| ASP Isotopes owner decision | PASS (retained; facts re-verified; filing inconsistencies recorded) | §16.3, `OWNER_DECISIONS` §2 |
| Valhi rationale | PASS ("principal" by net sales, 89.5%, recomputed; majority control of Kronos 81%) | §16.3, §15.2 |
| Six additional evidence reviews | PASS as reviews (6 of 6 confirmed, no factual error in the review file, two documentation errors corrected); approval pending | §16.3 |
| Real Qdrant retrieval | PASS — LIVE, through the deployed application (production index of 18 companies); the PR's 101-company index: BLOCKED (not built in production) | §16.4, §16.6 |
| Real embedding provider | PASS — LIVE, through the deployed application (indirect; no direct call) | §16.4 |
| Real chat model | PASS — LIVE with defects: L04, L05/L08, L09 fixed in this PR but only locally verified; L02 name error open | §16.2, §16.6 |
| Deployed application | PASS — LIVE for the journey on the deployed base commit `755fd38`; PR #31: NOT VERIFIED live (not deployed) | §16.5 |
| Financial correctness | PASS — LIVE for every value shown (L05 Dow, L06, L07); PASS — LOCAL ONLY for the fallback fix | §16.6 |
| Research and citations | PASS — LIVE: 61/61 citations from the right issuer and accession, content-verified on sec.gov | §16.6 |
| Full regression tests | PASS — LOCAL; CI: see the PR description | §16.8 |

Mandatory acceptance gate:

| Component | Result |
|---|---|
| Application | PASS — LIVE (deployed base commit); the intended PR #31 build is not deployed: BLOCKED |
| Catalogue | BLOCKED: production serves 18 companies; the intended 101-company catalogue needs migration 0018, a census bootstrap and index `c2_v1_e2` (owner authorisation) |
| Qdrant | PASS — LIVE (via the application) |
| Embeddings | PASS — LIVE (via the application) |
| Chat model | PASS — LIVE with the defects above; their fixes PASS — LOCAL ONLY |
| Citations | PASS — LIVE |
| Failure handling | PASS — LIVE for abstention, unavailable metric, refusal and out-of-scope names; FAIL — LIVE for the historical-period case L09 (fixed locally) |
| Regression | PASS — LOCAL; CI: see the PR description |

### 16.10 Verdict

**BLOCKED.** The real services work end to end on the deployed application: retrieval, embeddings and the chat model
answered 15 representative questions, every citation traced to the right issuer and filing, and no number was wrong.
But readiness of the intended capstone build cannot be established live: PR #31 (with the fixes of this pass and the
101-company catalogue) is not deployed, and deploying it needs the owner's authorisation. The deployed version still
has the defects fixed here (L04, L05/L08, L09), so it should not be used to demonstrate "which companies …" product
questions, plain revenue or net income questions, or questions about a past year's filing text.

Limitations that can affect demonstrated results: the corpus holds each company's latest 10-K only (earlier years as
XBRL facts); the 8-billion-parameter chat model can garble a company name (L02) or restate a period wrongly, which the
new limitation discloses but does not rewrite; about a third of production runs fall back to a deterministic plan,
which answers fewer question types; 4 of 3,734 chunks are not indexed; the six evidence corrections await approval;
the margin over 100 distinct companies is one.

Smallest set of actions to reach READY (all owner-authorised; none was done here):

1. Merge PR #31 into `claude/zen-pascal-ay5u12`.
2. Apply migration 0018 to the production database.
3. Deploy the merged commit to `cii-web` (auto-deploy is off).
4. Run the census bootstrap (`CII_BOOTSTRAP_CENSUS=true`) to build index `c2_v1_e2`, with
   `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` set to its collection, and activate it.
5. Re-run the 15 questions of `closure_20261129/scripts/live_questions.json` against the deployed build and compare
   with this record.

### 16.11 Deployment readiness pass (2026-11-29)

Impact and rollback checklist: `deployment_20261129/DEPLOYMENT_CHECKLIST.md`. Each production change needs the
owner's explicit authorisation for that step. Results of §16.6 describe the deployed base commit `755fd38` and are
**not** evidence for the corrected build.

**Starting point, verified.** PR #31 head `9b0456436b5a0dbad8a043723558f5e8da321016` (GitHub and local identical;
no later commit), open, `mergeable_state: clean`; CI run 46265289714: four jobs successful. The closure commit
`f906efa` is in the head (F1 to F3, L04, L05/L08, L09 as in §16.2). Local suite at the head: 5,890 passed, 0 failed
(PostgreSQL 16.15). L02 ("Ecology Lab Inc." for Ecolab Inc.) is a model output defect and **remains open**; no code
in the PR addresses it.

**Production, read-only.** Render `cii-web` serves `755fd38` (deploy `dep-dc52hs5g1s2s738bh790`, auto-deploy off);
database at 0017, 18 issuers, 102 MB, no backups (PITR off); serving index `c2_v1_e1` (3,734 points); write gate
`CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e1`.

**Findings of this pass.**

| ID | Finding | Class | Disposition |
|---|---|---|---|
| D1 | The L05/L08 fallback fix calculated only the **first** fiscal year a question names: the L08 question ("Westlake's revenue in fiscal 2018, and how does it compare with fiscal 2025?") planned fiscal 2018 alone, so fiscal 2025 was left to the filing text and could again be reported as "not provided". The closure pass's unit test encoded the single year. | correctness defect | **Fixed** (`cii/agents/planning.py`, `_fallback_periods`): one `calculate_metric` per fiscal year named (one `compare_metrics` per year for several companies), within `MAX_STEPS`; the plan validates. Test corrected; `test_the_fallback_calculates_every_fiscal_year_the_question_names`; full stack `test_every_fiscal_year_named_is_calculated_and_a_missing_one_is_disclosed` |
| D2 | A calculation step that fails (for example no XBRL facts for the year) leaves no evidence item, so a completed answer omitted that metric and period without a word. | disclosure defect | **Fixed** (`cii/agents/nodes/executor.py`): a `FACTS_MISSING` warning names metric, issuer and period ("…, fiscal 2018: not calculated; the reported XBRL values it needs are not available for that period."), shown as a missing-evidence statement. `test_a_calculation_step_that_fails_is_disclosed_not_silently_dropped` |
| D3 | The L09 note said "Statements above describe those reports, not fiscal 2018" even when a calculated fiscal 2018 metric (from XBRL facts) is shown above it. | correctness defect (deterministic text) | **Fixed** (`cii/agents/answer.py`): with calculated metrics in the answer the note speaks of the cited filing text only and adds "calculated metrics state their own periods". `test_with_calculated_metrics_the_note_speaks_of_the_filing_text_only`, `test_the_period_note_next_to_a_calculated_metric_speaks_of_the_filing_text_only` |
| D4 | The L04 routing defect also applied to "How many companies …?" and "List the companies …": "How many companies disclose PFAS liabilities?" went to the catalogue lookup and abstained. | integration/runtime defect | **Fixed** (`cii/agents/planning.py`): these are catalogue questions only when they ask nothing else, as "Which companies …?". `test_how_many_and_list_companies_are_catalogue_questions_only_when_they_ask_nothing_else` |
| R1 | The bootstrap role builds, verifies **and activates** the index in one run; operations 4 and 5 cannot be authorised separately without a code change. | deployment constraint | Documented (checklist finding 1) |
| R2 | Re-activating `c2_v1_e1` after `c2_v1_e2` leaves the new issuers marked research-ready (readiness follows `filing.index_status`), and no backup exists. | rollback constraint | Documented; backup recommended before step 2 (owner action) |
| R3 | Census database size estimated at 450 to 600 MB; the Supabase plan could not be read. On the Free plan (500 MB limit) the project would turn read-only. | capacity risk | Owner check before steps 4 and 5 |

Commit `d3494db` on `claude/focused-tesla-ugl9o7` (child of `9b04564`): 6 tests added, 1 corrected, none skipped or
weakened; each new test fails without its fix (checked by reverting `cii/` only). Local: full suite **5,896 passed,
0 failed** (PostgreSQL 16.15); ruff; strict mypy (241 files); OpenAPI, API and contract exports current; `uv lock
--check`. Not yet in PR #31: adding it is step 0 of the checklist (owner authorisation). Not yet tested live.

**Live validation of the corrected build: NOT YET RUN** (no deployment authorised at the time of writing).

## Unresolved

(owner decision) Nothing of the five corrections is left open in code, and ASP Isotopes is decided (retained). What
remains for the owner:

* **Six additional evidence corrections** (Ecolab, The Dow Chemical Company, Westlake Chemical Partners, Entegris,
  Qnity, Valhi): reviewed individually, recommendation "approve" in each case, **approval pending** (§15.3).
* **Valhi**: confirm that a holding company is core on the strength of its consolidated, separately catalogued
  subsidiary (the wording is restored as directed; the count of distinct companies does not depend on the answer).
* **The margin over 100 distinct companies is one**; Purebase remains a judgment call.
* **The other 95 core or adjacent decisions** were not re-read against their whole filings.
* **Migration 0018** has not been applied to production; it has to be, owner-authorised, before a census bootstrap there.
* (closure) **PR #31 is not deployed**: the fixes of §16 and the 101-company catalogue are verified locally only. The
  owner-authorised steps to reach READY are listed in §16.10.
