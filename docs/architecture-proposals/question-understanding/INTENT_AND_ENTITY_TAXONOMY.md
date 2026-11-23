# Intent and Entity Taxonomy

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented. Vocabulary contents below are **seed proposals with recorded provenance** (§9) for owner and domain review; none is a claim about any issuer, and none is tuned.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header). `[E]` existing, `[N]` new, `[A]` needs an amendment of a sealed document.

**Revision 2 — what changed and why.** Revision 1 was written with all 100 evaluation questions and the overlay's binding requirements in view. Several of its term sets, default sets and rules repeated wording or bindings of held-out and locked supplemental cases. Those are removed. Every seed in this revision traces to one of two kinds of source: one of the **16 dev cases** (overlay `dev_subset`), or a **source independent of the evaluation questions** (§9.1). What could not be undone is disclosed in `ROBUSTNESS_EVALUATION_PLAN.md` §3. Other changes: the facet → intent mapping is a function (§3.1); expected sections are diagnostics, not filters (§3.3); a ticker that collides with a term is an ambiguity (§4.4); an amount is never served by a ratio (§5.2); family words name no metric (§5.4); the period table is corrected (§6); chemical names are never matched by edit distance (§7).

---

## 1. Structure

```mermaid
flowchart TD
  Q["question, N1 canonical text"] --> P{"level 0 - policy<br/>PolicyDecision, existing"}
  P -->|"refuse_out_of_domain"| X1["refusal template"]
  P -->|"refuse_investment_advice"| X2["refusal template + factual offer"]
  P -->|"refuse_prompt_injection / refuse_secrets_request"| X3["refusal template"]
  P -->|"clarify"| X4["needs_clarification"]
  P -->|"allow"| I{"level 1 - Intent<br/>7 existing values"}
  I --> F["level 2 - analytical facet<br/>new, not persisted as an enum"]
  F --> T["plan template of the intent,<br/>answer style, expected sections"]
```

Level 0 and level 1 are the enumerations of conventions §3.6, mirrored by CHECK constraints on `query_run.policy_decision` and `query_run.intent` (E §3.10). **This proposal adds no value to either.** Level 2 is new and exists only inside the understanding record.

## 2. Requested categories mapped to the existing vocabulary

The thirteen categories are those of the brief for this workstream.

| Requested category | Level 0 / level 1 (existing) | Level 2 facet(s) [N] |
|---|---|---|
| Company profile | `allow` / `company_fact` | `company_profile` |
| Financial performance | `allow` / `financial_metric` for figures, `company_fact` for the narrative | `metric_request` and `financial_narrative` — two facets, so the question is decomposed |
| Financial ratio analysis | `allow` / `financial_metric` | `metric_request` |
| Period-over-period comparison | `allow` / `financial_metric` (one issuer, several periods) | `period_comparison` |
| Peer comparison | `allow` / `comparison` (2–5 issuers) | `peer_comparison` |
| Industry research | `allow` / `industry_research` | `industry_theme` |
| Chemical feedstock exposure | `allow` / `company_fact` | `feedstock_exposure` |
| Environmental liabilities | `allow` / `risk_regulatory` | `environmental_liabilities` |
| Regulatory risk | `allow` / `risk_regulatory` | `regulatory_risk` |
| SEC filing research | `allow` / `company_fact` (content of a filing) or `catalogue_question` (which filings exist) | `filing_research` or `filing_availability` |
| Forward-looking disclosures | `allow` / `company_fact` | `forward_looking_disclosure` |
| Out-of-domain questions | `refuse_out_of_domain` / — | — |
| Investment advice requests | `refuse_investment_advice` / — | — |
| (existing, not in the request) catalogue and help | `allow` / `catalogue_question`, `help` | `catalogue`, `help` |
| (existing) injection and secrets | `refuse_prompt_injection`, `refuse_secrets_request` | — |

Two consequences worth stating:

* **Period-over-period is not `comparison`.** The existing `comparison` template drives `compare_metrics`, whose request needs 2–5 issuers (F §4.5). One issuer across periods is a `financial_metric` plan: growth metrics and the `companion.prior_period` of margin metrics already return both periods (H §11.1, §11.2); other period pairs use one `calculate_metric` step per period.
* **Out-of-domain and investment advice are policy outcomes, not intents.** Modelling them as intents would create a second refusal path beside `ScopePolicy`.

## 3. Level 2 facets

### 3.1 Facet register

Each facet maps to **exactly one** intent. The mapping is a function of the facet alone, so a facet can never widen the tools a plan may use beyond what plan validation already allows for that intent (I §4.3 "tools allowed for the intent"). The tools column repeats the I §4.3 template of the intent; it grants nothing.

| Facet | Level-1 intent | Tools the I §4.3 template of that intent allows | Answer style (`Plan.answer_style`) |
|---|---|---|---|
| `company_profile` | `company_fact` | `filing_registry_lookup` (for "latest"), `hybrid_retrieve` per issuer | `narrative` |
| `feedstock_exposure` | `company_fact` | same | `narrative` |
| `financial_narrative` | `company_fact` | same | `narrative` |
| `filing_research` | `company_fact` | same | `narrative` |
| `forward_looking_disclosure` | `company_fact` | same | `narrative` |
| `metric_request` | `financial_metric` | `calculate_metric` (≤ 3 metrics), optional `hybrid_retrieve` | `metric_with_context` |
| `period_comparison` | `financial_metric` | same | `metric_with_context` |
| `peer_comparison` | `comparison` | `compare_metrics`, `hybrid_retrieve` per issuer | `comparison_table` |
| `environmental_liabilities` | `risk_regulatory` | `hybrid_retrieve` per issuer with the sealed section hints | `narrative` |
| `regulatory_risk` | `risk_regulatory` | same | `narrative` |
| `industry_theme` | `industry_research` | one `hybrid_retrieve` across the scope | `theme_list` |
| `filing_availability` | `catalogue_question` | `catalogue_lookup` | `catalogue` |
| `catalogue` | `catalogue_question` | `catalogue_lookup` | `catalogue` |
| `help` | `help` | none | `narrative` |

`financial_fact_lookup` is in **no** I §4.3 template (architecture QU-G-17). A reported amount (§5.1 outcome `concept_group`) can therefore be planned only if amendment `QU-A-18` adds that tool to the `financial_metric` and `comparison` templates. Until then an amount request is reported as not plannable as a calculation, and the figure may be quoted from retrieved filing text with a citation. It is never replaced by a ratio or growth metric.

### 3.2 Signals

Each facet has a term set (words and multi-word terms after N4 normalisation) and optional structural conditions. A facet fires when its matched terms pass a threshold. Several facets may fire; that is what triggers decomposition.

Every seed term below carries its source: `dev:` followed by a dev case number, or a source ID of §9.1. No term was taken from a held-out or supplemental question.

| Facet | Seed terms — source | Structural condition |
|---|---|---|
| `company_profile` | products, end markets — dev:001 · segments, manufacture — dev:002, dev:013, asc:280 · properties, plants, facilities — sk:102 · competitive conditions, customers, human capital — sk:101 | no metric term |
| `metric_request` | calculate — dev:021, dev:022, dev:024 · ratio — dev:024 · inputs, underlying values — dev:022, dev:024 | ≥ 1 `metric_term` span |
| `period_comparison` | compared with the prior fiscal year, growth — dev:021 · year over year, YoY — fin | one issuer, and a growth word or two periods |
| `peer_comparison` | compare — dev:036, dev:037 · comparable — dev:037 · versus, vs — fin | ≥ 2 resolved issuers, or a selection of ≥ 2 with a comparison word |
| `financial_narrative` | explain, why — dev:037 · drivers — dev:056 · results of operations, known trends, uncertainties, liquidity and capital resources — sk:303 | — |
| `industry_theme` | across, common, sector — dev:056 · chemical manufacturers — dev:057 · industry — brief | no single resolved issuer, or scope ≥ 3 |
| `feedstock_exposure` | feedstock, energy — dev:057 · raw materials — sk:101 · commodity price — sk:305 · feedstock names of §7 — chem | — |
| `environmental_liabilities` | environmental, liabilities, remediation — dev:046 · Superfund, CERCLA — epa · environmental obligations, asset retirement obligation — asc:410 · loss contingency — asc:450 · environmental proceedings — sk:103 | — |
| `regulatory_risk` | climate-related, physical risk, transition risk — dev:047 · risk factors — sk:105 · government regulation, compliance — sk:101 · statute and programme names of §7 — epa, echa | — |
| `filing_research` | — | a `form` or `accession` span, or an item reference |
| `filing_availability` | available, on file — brief | a `form` span and no topic term |
| `forward_looking_disclosure` | guidance, outlook — fl §1 · expects, anticipates, plans, projects, forecast, target — pslra | no advice signal (§3.5) |

Terms are stored in a versioned file (proposed `config/qu_intent_signals.v1.0.yaml`, named per conventions §6) in which every term has a `source` field. A CI check rejects a term without one (§9.2). Thresholds are fixed conservative defaults; the dev partition of the robustness suite is used to find rule defects, not to optimise numbers (`ROBUSTNESS_EVALUATION_PLAN.md` §5.2).

### 3.3 Expected sections per facet — diagnostics, not filters

The expected sections follow from which Regulation S-K item a form item implements (source `form`, `sk:`): Item 1 Business ← Item 101; Item 1A ← Item 105; Item 2 ← Item 102; Item 3 ← Item 103; Item 7 ← Item 303; Item 7A ← Item 305; Item 8 and its notes ← the financial statements, where environmental obligations and contingencies are disclosed (asc:410, asc:450). Codes are those of H §1.2.

| Facet | Expected sections |
|---|---|
| `company_profile` | `10K.ITEM_1`, `10K.ITEM_2` |
| `financial_narrative`, `forward_looking_disclosure` | `10K.ITEM_7`, `EX13.MDA`, `10Q.P1_ITEM_2`, `8K.ITEM_2_02`, `EX99.BODY` |
| `feedstock_exposure` | `10K.ITEM_1`, `10K.ITEM_1A`, `10K.ITEM_7A`, `10Q.P1_ITEM_3` |
| `environmental_liabilities` | `10K.ITEM_1A`, `10K.ITEM_3`, `10K.ITEM_8`, `EX13.NOTES`, `10Q.P1_ITEM_1`, `10Q.P2_ITEM_1` |
| `regulatory_risk` | `10K.ITEM_1`, `10K.ITEM_1A`, `10Q.P2_ITEM_1A` |
| `filing_research` | the item named by the user, when present |
| `industry_theme`, `metric_request`, `period_comparison`, `peer_comparison` | none |

**These are not passed as `section_codes`.** They are recorded in the understanding record, and the trace reports whether the evidence of a run came from an expected section. Retrieval is restricted by section in exactly two cases (architecture §10.2): the sealed `risk_regulatory` template hints of I §4.3, which this proposal leaves as they are, and an item the user names explicitly — in both cases with the `EX13.*` and `*.UNSECTIONED` widening described there. The 8-K items listed are among those selected under D-10; if D-10 changes, the table follows it.

### 3.4 Primary intent and what it can serve

`Plan.intent` is single-valued. When several facets fire, the primary intent is the first match in this order:

1. `comparison` — two or more resolved issuers and a comparison signal;
2. `industry_research` — scope of three or more issuers, or no issuer and an industry signal;
3. `financial_metric` — at least one resolved metric;
4. `risk_regulatory`;
5. `company_fact`;
6. `catalogue_question`, `help`.

Revision 1 justified this order by saying that an earlier intent's template "can serve the needs of a later one". That holds for narrative retrieval only. The table states what each primary intent can and cannot carry; a sub-question in the right-hand column is **deferred** and offered as a follow-up question (architecture §8.1).

| Primary intent | Sub-questions its template can carry | Deferred |
|---|---|---|
| `comparison` | metric comparison across the issuers; any narrative facet, one retrieval per issuer | a single-issuer `calculate_metric`; a `filing_registry_lookup`; a catalogue question; a reported amount unless `QU-A-18` is approved |
| `industry_research` | one cross-scope narrative retrieval | every calculation; per-issuer retrievals |
| `financial_metric` | up to three metrics; one optional context retrieval | comparison across issuers; several narrative topics |
| `risk_regulatory` | narrative retrieval per issuer | every calculation |
| `company_fact` | "latest filing" lookup; narrative retrieval per issuer | every calculation |

### 3.5 Forward-looking disclosure versus investment advice

The owner-approved boundary (`docs/evaluation/FORWARD_LOOKING_EVALUATION_RATIONALE.md` §1) puts management guidance, operating outlook and transparent operating scenarios with stated assumptions **in scope**, and prohibits recommendations, share-price forecasts and price targets, rankings by expected return, portfolio construction and guaranteed returns.

| Signal in the question | Outcome | Source |
|---|---|---|
| guidance, outlook, management expects or plans | `allow`, facet `forward_looking_disclosure` | fl §1, pslra |
| buy, sell, hold, price target, portfolio allocation, return prediction, guarantee, "will outperform" | `refuse_investment_advice` | K §6, I §4.6; dev:071, dev:076 |
| both in one question | the existing rule for advice: refuse with the `investment_advice` template and offer factual analysis (K §6) | K §6 |
| a period later than the issuer's latest reported period, with a metric term | `allow`; the metric is **unavailable** as a calculation (no reported facts); disclosed guidance, if any, is retrieved and labelled as management's statement | H §10.5 |
| a request for an operating scenario | `allow`, planned like any other question. **The understanding layer does not classify it as unavailable.** Whether CII can compute scenario numbers is a capability question outside this layer (architecture QU-G-15, owner decision `QU-D-18`); today the critic's number check (H §8.2 V6) governs what may be stated | fl §1 |

Revision 1 defined a deterministic "scenario not supported" outcome. It is withdrawn: it contradicted the approved boundary and had been written against a locked case.

## 4. Issuers

### 4.1 Identity rule

The issuer identity is the CIK (`cik10`), validated against `cii.issuer` (conventions §2.1, ADR-0007). Names are aliases, tickers are dated observations and "never a key" (conventions §2.1). A resolved issuer is always an `IssuerRef` returned by `cii.catalogue`; no other component may construct one.

### 4.2 Candidate generation

| Match class | Source | Notes |
|---|---|---|
| `exact_id` | `cik` span → `issuer.cik` | span rule in architecture §5.2 |
| `exact_id` (via filing) | `accession` span → `FilingRegistry.get_filing` → `filing_issuer` links | the accession prefix is never read as an issuer (conventions §2.1) |
| `exact_alias` | token n-gram, normalised by the G §4.2 rule, equals `issuer_alias.normalized_name` (current or former name) | former-name matches carry the SEC validity dates |
| `exact_ticker_current` | upper-case token equals an `issuer_ticker_observation.ticker` with `is_current`; an explicit marker (`$`, the word "ticker", an exchange prefix) lifts the case requirement | subject to the collision rule IR-15; always disclosed |
| `derived_short_name` | the alias with corporate suffixes and generic words (`CHEMICAL`, `CHEMICALS`, `COMPANY`, `HOLDINGS`, `INDUSTRIES`, `GROUP`, `INTERNATIONAL`, …) removed, computed in memory at query time | not stored: `AliasType` has only `current_name`, `former_name` (conventions §3.6b) and stays that way; always disclosed |
| `ticker_former` | observed ticker with `is_current = false` | **never resolved** (IR-16): tickers are reused (E §3.3) |
| `fuzzy` | bounded edit distance or token-prefix match against aliases and derived short names of research-eligible issuers; never from a token with chemical morphology (architecture §5.3) | resolves only under IR-6, and then with disclosure |

There is no hard-coded list of companies, nicknames or tickers; that would contradict the dynamic, SEC-derived catalogue (ADR-0006, N §8 row "no hard-coded tickers"). A reviewer-maintained nickname file keyed by CIK is possible later as an owner decision; the default is none.

### 4.3 Validation

Each candidate is returned with `research_readiness`, `selectable`, classification and its membership of the caller's `within` set (architecture §7), using fields of `CatalogueEntry` (F §4.2), and with its confirmed relationships (`issuer_relationship`, E §3.3).

### 4.4 Decision rules

Applied per mention, in order.

| Rule | Condition | Result |
|---|---|---|
| IR-15 | the token is a current ticker **and** is also an entry of the domain lexicon, the metric lexicon or the abbreviation list; or the token is a current ticker and the whole question is upper case; and no ticker marker is present and the issuer's name does not also occur | **ambiguity** → clarification: the company (name, CIK), or the term (its long form) |
| IR-1 | one `exact_id` candidate | resolved |
| IR-2 | exactly one candidate overall, of class `exact_alias` | resolved |
| IR-2a | exactly one candidate overall, of class `exact_ticker_current` (no collision) or `derived_short_name` | resolved, **disclosed** |
| IR-3 | several candidates, exactly one of them in the session selection | resolved to that one, **disclosed** |
| IR-4 | several candidates that all belong to one relationship group | §4.5 |
| IR-5 | several candidates otherwise | **ambiguity** → clarification with at most four options (name, CIK, current tickers, business category) |
| IR-6 | only `fuzzy` candidates: one at or above the acceptance score, no other within the margin, **and** that issuer is in the session selection (or the selection is empty and `QU-D-04` option b is approved) | resolved, **disclosed** ("Interpreted the company name as …, CIK …") |
| IR-6a | as IR-6, but the issuer is outside a non-empty session selection | **ambiguity** → clarification asking to confirm it; a fuzzy match never widens the scope on its own |
| IR-7 | only `fuzzy` candidates, two or more within the margin | ambiguity → clarification |
| IR-16 | only `ticker_former` candidates | ambiguity → clarification naming the former holder; never resolved |
| IR-8 | an organisation-like mention with no candidate | unavailable: "not found in the CII catalogue" |
| IR-9 | resolved, but classification `excluded` | `refuse_out_of_domain` (K §6 domain restriction) |
| IR-10 | resolved, but not research-ready, not selectable or `review_required` | unavailable, with the catalogue's own `failure_reasons` |
| IR-11 | no mention; role words ("the issuer", "the company", "both", "selected issuers") or none | scope = session selection (today's behaviour, I §4.2) |
| IR-12 | no mention, empty selection, issuer-specific intent | the existing `clarify` case of I §5 |
| IR-13 | resolved issuer outside a non-empty session selection | owner decision `QU-D-04` (§4.6) |
| IR-14 | more than five resolved issuers | `INPUT_TOO_MANY_ISSUERS` (existing code); industry research keeps its cap of 12 (D-37) |

**Invariants:** a `fuzzy` candidate is never resolved while a second candidate is within the margin; a `ticker_former` candidate is never resolved; a ticker that collides with a term is never resolved without a marker; and no resolution of a class other than `exact_id` or `exact_alias` is applied without an interpretation note. The acceptance score and margin are fixed conservative defaults.

### 4.5 Multiple issuers, co-registrants and subsidiaries

* **Multiple issuers.** Each mention is resolved independently; the run scope is the union, limited by D-35. A question that names an issuer *and* refers to the selection ("compare the selected issuer with X") has scope = named ∪ referenced selection, within the limit.
* **Co-registrants.** A parent and a subsidiary can file one submission under two catalogued CIKs (G §4.9; N §3 SEC-U-08 (b) records such a pair as live SEC evidence). A short name can then match both exactly. Proposed rule IR-4, in order:
  1. if exactly one of the group is in the session selection → that issuer;
  2. else, if the relationship is `confirmed` and exactly one member has `exchange_listing_status = listed` → that member (G §4.9 already hides unlisted subsidiary registrants by default);
  3. else → clarification.
  The answer always discloses the choice and names the co-registrant. Financial facts are per CIK (Company Facts), so the choice matters; it is therefore an owner decision (`QU-D-05`), with clarification as the fallback if the rule is not approved. Co-registrant links are detected from filing headers at M3 and need a reviewer to become `confirmed`; before that, step 2 never applies.
* **Subsidiaries.** Only subsidiaries that are themselves catalogued registrants can be resolved, through their own CIK. A subsidiary, brand or plant that is not a registrant is not an issuer: its name stays in the query text as a search term inside the parent's scope when the parent is identified, and otherwise triggers IR-8. No component infers a parent from a subsidiary name (EX-21 is not ingested, D-10).
* **Successors and former names.** A former name resolves to the same CIK (alias row). `successor_of`, `merged_into` and `spun_off_from` are shown as disclosure; they never redirect a mention to another CIK ("no data copied between CIKs", G §4.9).

### 4.6 Mentions outside the session selection (QU-D-04)

ADR-0011 decision 9 states that the issuers of a run are a subset of the session selection, and J §5 disables the chat input when nothing research-ready is selected. A user who types a company name expects the named company to be used.

| Option | Behaviour | Effect on the sealed design |
|---|---|---|
| (a) strict | a mention outside the selection returns `needs_clarification`; the option adds the issuer to the selection through the existing `update_selection` call and re-asks (`CLARIFICATION_POLICY.md` §5) | none |
| (b) mention-derived scope — **recommended** | when every mention resolves by IR-1, IR-2 or IR-2a to a research-ready issuer and the total stays ≤ 5, the run scope is the mentioned issuers (plus the referenced selection, §4.5); the session selection is not modified; the scope is disclosed. Fuzzy matches never qualify (IR-6a) | amends ADR-0011 decision 9, I §4.2 and J §5 (`QU-A-06`); relaxes the T-02 control as stated in architecture §13; all downstream checks (plan CIK ∈ scope, citation rule V2) keep operating on the run scope |

Evaluation runs are unaffected by either option: their scope comes from bindings (L §3.2).

## 5. Financial metrics

### 5.1 Lexicon entry types

The metric lexicon (proposed `config/qu_metric_lexicon.v1.0.yaml`, owned by `cii.finance`, delivered at M7) maps surface forms to one of five outcomes.

| Outcome | Meaning | Behaviour |
|---|---|---|
| `metric` | the surface form denotes exactly one catalogue metric | resolved to its `metric_id` |
| `concept_group` | a reported amount, not a formula | a fact lookup for that group — plannable only under `QU-A-18` (§3.1) |
| `family` | a word that covers several metrics | §5.4 |
| `non_equivalent` | a named measure that the catalogue explicitly declares different from a CII metric | never mapped; the answer states the difference and offers the CII metric by its full name |
| `unsupported` | a known financial term CII does not compute | unavailable, with the reason and the nearest supported metric named as an *offer*, not applied |

A CI check keeps the lexicon consistent with `metric_catalogue`: every `metric_id` referenced exists, every catalogue metric has at least one surface form, and every `not_equivalent_to` statement of the catalogue has a `non_equivalent` entry.

### 5.2 Seed entries

All seeds are derived from the sealed metric catalogue and concept-group specification (H §10.4, H §11.2, `specs/metric_catalogue.v1.0.yaml`) plus common abbreviations of financial reporting (source `fin`). None is derived from an evaluation question or binding.

`metric` and `concept_group`:

| Surface forms | Resolves to |
|---|---|
| revenue, net sales, sales, turnover | concept group `revenue` |
| revenue growth, sales growth (annual) | `revenue_growth_yoy_fy` |
| revenue growth for the quarter, quarterly sales growth | `revenue_growth_yoy_quarter` |
| gross margin, gross profit margin | `gross_margin_fy` |
| gross profit | concept group `gross_profit` |
| operating margin, operating income margin | `operating_margin_fy` |
| operating income, operating profit | concept group `operating_income` |
| net margin, net profit margin | `net_profit_margin_fy` |
| net income, net earnings | concept group `net_income` |
| current ratio | `current_ratio` |
| working capital | `working_capital` |
| total debt | `total_debt_v1` |
| debt to equity, D/E | `debt_to_equity_v1` |
| operating cash flow margin | `operating_cash_flow_margin_fy` |
| operating cash flow, OCF, cash from operations | concept group `operating_cash_flow` |
| EBITDA | `ebitda_oi_plus_da_v1`, always with `CALCULATED_NOT_ADJUSTED` (H §11.2) |
| free cash flow, FCF | `free_cash_flow_v1` |
| return on assets, ROA | `return_on_assets_avg_fy` |
| interest coverage | `interest_coverage_oi_v1` |
| operating income growth | `operating_income_growth_yoy_fy` |
| cash conversion | `cash_conversion_fy` |
| capital expenditure, capex | `capex_fy` |

`non_equivalent` — exactly the statements of the catalogue:

| Surface form | Not the same as | Source |
|---|---|---|
| EBIT margin | `operating_margin_fy` | catalogue `not_equivalent_to`; H §11.2 |
| adjusted EBITDA, issuer-reported EBITDA; EBIT plus D&A | `ebitda_oi_plus_da_v1` | catalogue `not_equivalent_to`; the issuer's own figure may be quoted from text with a citation, never mixed (H §11.2) |
| EBIT interest coverage | `interest_coverage_oi_v1` | catalogue `not_equivalent_to` |
| total liabilities, when "debt" was asked | `total_debt_v1` | catalogue `not_equivalent_to`; H §11.2 "debt ≠ total liabilities" |
| operating cash flow, when "free cash flow" was asked | `free_cash_flow_v1` | catalogue `not_equivalent_to` |
| net income including non-controlling interests | concept group `net_income` | H §10.4 "`ProfitLoss` … never substituted silently" |

**Amount and ratio never stand in for each other.** A `concept_group` outcome (an amount) is never served by a `metric` whose inputs include that group — revenue is not revenue growth, operating cash flow is not operating-cash-flow margin, gross profit is not gross margin — and the reverse. If the amount cannot be planned (§3.1), the request is reported as such.

`unsupported` (seed): what the sealed package itself excludes — trailing twelve months of any metric (`TTM` reserved, conventions §3.4), stand-alone fourth-quarter values (H §10.5), segment and other dimensional measures (H §10.2, D-21), currency-converted values (conventions §5, D-36) — and standard ratio names that the catalogue does not contain (source `fin`: for example EBITA, quick ratio, return on equity, earnings per share, net debt). The list is completed at M7 from a standard ratio taxonomy named by the owner (`QU-D-06`), not from evaluation questions. A term that shares words with a catalogue metric name (for example "cash conversion cycle" beside `cash_conversion_fy`) is listed so that longest-match detection cannot collapse it into the catalogue metric.

### 5.3 Misspelt metric terms

A token within the edit bound of exactly one lexicon entry, and of no entry with a different outcome or target, produces a candidate. It is applied **with an interpretation note** when the unique entry is `metric` or `concept_group`. A token equally near two entries with different targets is a metric ambiguity: the clarification offers each entry, and an entry that is `unsupported` or `non_equivalent` is labelled as not calculated by CII. A misspelling is never resolved towards a supported metric when an unsupported or non-equivalent entry is equally near.

### 5.4 Families

A family word — profitability, margins, liquidity, leverage, growth, cash generation — **names no metric**. Rule for v1:

* no metric is computed for it;
* the sub-question is treated as `financial_narrative`: the issuer's own discussion is retrieved;
* the answer states that no specific metric was named and offers the supported metric names as ready-made follow-up questions.

Revision 1 proposed default metric sets per family. They are withdrawn: at least one of them coincided with the metric list that the overlay's binding requirements record for a held-out case. If the owner wants family words to resolve to metrics (`QU-D-06`), the membership table must come from a named standard taxonomy of financial ratios, be approved together with D-19, and be decided without reference to any evaluation binding.

### 5.5 Bare and overloaded words

| Word | Rule | Source |
|---|---|---|
| a metric or balance-sheet word that is part of a longer term recognised by a narrative facet (for example "environmental liabilities") | the narrative facet; not a balance-sheet lookup | dev:046 |
| "liabilities" without a qualifier | concept group `total_liabilities` | H §10.4 |
| "debt" without a qualifier | `total_debt_v1`, always with its definition stated, because the catalogue's debt is narrower than total liabilities | H §11.2 |
| "earnings" | concept group `net_income`, disclosed | fin |
| "margin" without a qualifier | family (§5.4) | — |
| "return" with stock, share or investor | investment-advice signal (§3.5), not a metric | K §6 |

## 6. Reporting periods

### 6.1 Targets and reference points

Existing contracts only: `TimeScope` for the plan (I §3), `PeriodSpec` for calculations (F §4.5), `fiscal_years` and date ranges for retrieval (F §4.7). Labels follow conventions §4: `FY{YYYY}` is the calendar year of the fiscal period **end** date, and actual dates are always shown.

Two reference points are used, and each resolution records which:

* **Data state** — for "latest" expressions. Calculations resolve through `PeriodResolver` against the filings and facts present at run time (H §10.5); narrative retrieval resolves against the latest **indexed** filing (F §5 `only_indexed`). The two can differ, because the registry and Company Facts keep refreshing after the corpus is frozen. When they differ, both periods are disclosed and the recency rule of H §6 applies.
* **Reference date** — for deictic expressions ("this year", "last year"). It is the request date in `America/New_York` (the time zone conventions §4 uses), recorded in the understanding record as `reference_date`. An evaluation case pins it.

A resolution is therefore reproducible for a fixed corpus manifest, fact state and reference date — not "for the same corpus" alone, as revision 1 said.

### 6.2 Expression table

Every row is disclosed with the actual period dates per issuer. `Y` is the calendar year of the reference date.

| Expression (examples) | `TimeScope` | Calculation `PeriodSpec` | Note |
|---|---|---|---|
| none; "latest", "most recent", "current" | `latest` | `latest_fy`, `latest_quarter` or `latest_instant` according to the metric's basis (H §11.2) | default |
| "FY2025", "fiscal 2025", "FY25" | `fiscal_year` 2025 | `fiscal_year` 2025 | two-digit years expand to 20YY |
| "2025", "in 2025", "for 2025" | `fiscal_year` 2025 | `fiscal_year` 2025 | the note says when the issuer's fiscal year is not the calendar year |
| "Q3 FY2025", "third quarter of fiscal 2025" | `fiscal_quarter` (2025, 3) | `fiscal_quarter` | the issuer's reported `fp` (conventions §4) |
| "Q3 2025", "3Q25" — no word "fiscal" | `fiscal_quarter` (2025, 3) | `fiscal_quarter` | read as the **fiscal** quarter; for an issuer whose fiscal year does not end in December the note says so explicitly and gives the dates, because the user may have meant the calendar quarter |
| "latest quarter", "most recent quarter" | `latest_quarter` | `latest_quarter` | the latest 10-Q |
| "last year", "last fiscal year", "the prior year" as the requested period | `fiscal_year` Y − 1 | `fiscal_year` Y − 1 | if that fiscal year is not yet reported for an issuer, it is **unavailable** for that issuer and the latest reported year is offered; it is never replaced silently |
| "this year", "the current year" | `fiscal_year` Y | — for FY-basis metrics until that year is reported | a fiscal year in progress cannot be calculated (no YTD `PeriodSpec`); the latest quarter and the latest filings are offered. "This year" and "last year" never resolve to the same period |
| "year over year", "versus the prior year" as a qualifier of a metric | unchanged | the metric's own prior period (`fy(t-1)`, `q(t-4)`) | handled inside the metric definition (H §11.1) |
| "as of 31 December 2025", "at year-end 2025" | `any`, with `report_period_to` = the date on retrieval | `as_of` for INSTANT-basis metrics | **not** mapped to a fiscal-year label by calendar year: for an issuer with another year-end that date lies in a different fiscal year. With a duration metric the expression is a period ambiguity (§6.3) |
| "between 2023 and 2025", "since 2022", "over the last three years" | `any` (architecture QU-G-18), with `fiscal_years = [2023, 2024, 2025]` on retrieval | one `fiscal_year` per year | **not** `filing_date_range`: a fiscal year's annual report is filed in the following calendar year. "The last three years" means the three latest reported fiscal years; bounded by the plan budget, extra years are deferred |
| "filed since March 2025", "filings between … and …" | `filing_date_range` | — | the only expressions that set filing dates |
| "latest 10-K", "most recent annual report" | `latest` + `form_families = [10-K]` | `latest_fy` | pinned by `filing_registry_lookup` in the `company_fact` template (I §4.3, H §5); other templates have no such step and rely on the recency check of H §6 |
| "Q4 2025", "fourth quarter" | — | — | **unavailable** for calculations: `fiscal_quarter` is 1–3 and derived Q4 is deferred (H §10.5); the annual report is offered |
| "TTM", "LTM", "trailing twelve months" | — | — | **unavailable**: `TTM` is reserved (conventions §3.4, O §1 deferred) |
| "YTD", "nine months ended" | `latest_quarter` (narrative) | — | **unavailable** for calculations: no `PeriodSpec` kind |
| a period later than the issuer's latest reported period | `latest` (narrative) | — | calculation unavailable; forward-looking facet if guidance is asked (§3.5) |
| a period before the corpus window | — | per basis | narrative unavailable (not in the frozen corpus); a calculation is attempted because facts come from Company Facts |

`Plan.time_scope` is single-valued (QU-G-18). When the sub-questions of one plan address different periods, the plan carries `any` and each step carries its own period in its arguments.

### 6.3 Period ambiguity and conflicts

Ambiguous enough to ask (see `CLARIFICATION_POLICY.md` §3): two different explicit periods attached to one metric without a comparison word; a period that cannot be parsed but is clearly intended; a quarter and a fiscal year that contradict each other; an "as of" date with a duration metric. Everything else has a deterministic resolution with disclosure.

Two situations are not ambiguities:

* **Different fiscal-year ends in a comparison.** `compare_metrics` aligns by label and attaches `NON_ALIGNED_FISCAL_PERIODS` (H §11.5).
* **A period in the question that contradicts the session filter** (the fiscal-year selector of J §5). The explicit period in the question is used for that run, the session filter is not intersected with it, and the note says that the filter was overridden.

## 7. Chemical products, feedstocks and domain vocabulary

Chemical products and feedstocks are **search terms, not filters**. No payload field holds a product (H §4.2), and Company Facts carries no segment or product dimension (H §10.2). A product mention therefore shapes `query_text` and the facet, never `RetrievalFilters`. A product term must not be converted into an issuer filter by inference; with no issuer and an industry facet it runs as industry research over the D-37 scope.

Proposed domain lexicon (`config/qu_domain_lexicon.v1.0.yaml`), seed entries. Sources: `chem` for substance names and abbreviations, `epa` and `echa` for statutes and programmes, `asc` for accounting terms, `fin` for reporting abbreviations (§9.1).

| Class | Entry → canonical form | Ambiguity handling |
|---|---|---|
| polymer | PE → polyethylene; HDPE, LDPE, LLDPE; PP → polypropylene; PVC → polyvinyl chloride; PET | `PE` also reads as price/earnings, `PP` as percentage points: expanded only with another chemical term in the question |
| intermediate | MDI, TDI, VCM, EO → ethylene oxide, MEG → monoethylene glycol, TiO2 → titanium dioxide | several senses: same rule |
| feedstock | NGL → natural gas liquids; ethane; ethylene = ethene; propane; propylene = propene; naphtha; benzene; natural gas | systematic and common names are linked as **explicit synonyms** |
| chlor-alkali and fertiliser | caustic soda, soda ash, chlorine, ammonia, urea, UAN, potash, MAP, DAP | `MAP`, `DAP` expanded only in a fertiliser context |
| regulatory | TSCA; CERCLA → Superfund; RCRA; CAA; CWA; EPCRA; TRI; REACH; EPA; OSHA; PRP → potentially responsible party; ARO → asset retirement obligation; GHG; VOC | `ARO`, `PRP`, `TRI` expanded only in an environmental context |
| financial | YoY, QoQ, MD&A, SG&A, R&D, D&A, COGS, PP&E, OCF, FCF, capex, opex, NCI | `QoQ` is recognised but sequential-quarter metrics are unsupported |
| filing | 10-K, 10-Q, 8-K, 10-K/A, NT 10-K, Item 1A, Part II | protected spans, never expanded |

Rules for chemical vocabulary:

* **No edit distance, in either direction.** A chemical name is matched only exactly (after case folding) or through an explicit synonym pair in the lexicon. Chemical nomenclature encodes different substances one character apart — ethane and ethene, propane and propene, sulfate and sulfite and sulfide, amine and amide. Listing "all" neighbours, as revision 1 proposed, cannot be complete. Under revision 1's rule a valid name that was missing from the lexicon would have been "corrected", without notice, into a different substance that was listed.
* A token with chemical morphology is protected whether or not it is in the lexicon (architecture §5.3), and goes to retrieval as typed.
* An abbreviation that is also a current ticker is not expanded and not resolved: it is a collision (IR-15). Product abbreviations that are also exchange tickers exist, which is why precedence alone cannot decide.

## 8. SEC identifiers typed by the user

| Identifier | Handling |
|---|---|
| CIK | §4.2 `exact_id`. Introduced by the word `CIK` and unknown → unavailable, never guessed. A bare zero-led 10-digit token that matches no issuer is treated as a number (architecture §5.2) |
| Accession number | validated by `FilingRegistry.get_filing`; unknown → unavailable; known but not linked to a scope issuer → the issuer rules of §4.4 apply to the filing's linked issuers; used as `RetrievalFilters.accessions` only when the filing is indexed |
| Form type and item | `form_families` from a closed set; a named item becomes a section filter with the widening of architecture §10.2 |
| SEC URL pasted by the user | not fetched and not parsed for identity: tools are read-only and URLs are built only by `SecUrls` (F §2.2, K T-09); the user is asked for the accession number or the company |

Stored copies of the question pass through PII masking, whose phone and card-number patterns can match a CIK or an accession number (architecture QU-G-20). The understanding layer works on the in-memory text and is not affected; the stored `query_text_redacted` may be. That is an observation for the package owner, not something this proposal changes.

## 9. Versioning and provenance

### 9.1 Source register

| ID | Source | Used for |
|---|---|---|
| `brief` | the owner's brief for this workstream | category names, the worked example |
| `dev:NNN` | dev case `CII-US-NNN`; only the 16 cases of the overlay's `dev_subset`: 001, 002, 013, 021, 022, 024, 036, 037, 046, 047, 056, 057, 066, 071, 076, 077 | facet terms |
| `sk:NNN` | Regulation S-K, 17 CFR 229.101 (business), .102 (property), .103 (legal proceedings), .105 (risk factors), .303 (MD&A), .305 (market risk) | facet terms, expected sections |
| `form` | item captions of SEC Forms 10-K, 10-Q and 8-K | expected sections |
| `pslra` | the statutory definition of a forward-looking statement, 15 U.S.C. 78u-5(i)(1), and the customary cautionary words that accompany it | forward-looking terms |
| `asc:NNN` | FASB Accounting Standards Codification topic titles: 280 Segment Reporting, 410 Asset Retirement and Environmental Obligations, 450 Contingencies | facet terms |
| `epa`, `echa` | names of US environmental statutes and programmes; the EU REACH regulation | regulatory vocabulary |
| `chem` | standard chemical nomenclature and common industrial abbreviations | domain lexicon |
| `fin` | general vocabulary and abbreviations of financial reporting | metric and period surface forms |
| `fl §1` | `FORWARD_LOOKING_EVALUATION_RATIONALE.md` §1 — the owner-approved product boundary **only**; no other section of that document and none of the suite's questions | the policy boundary of §3.5 |
| sealed package sections | cited directly (for example H §11.2, K §6) | metric lexicon, policy signals |

### 9.2 Rules

1. Every entry of every vocabulary file has a `source` field holding a register ID. A CI check rejects an entry without one, and rejects any `dev:` ID outside the list above.
2. **Inclusion is decided by the source, never by whether an evaluation question contains the term.** A term is neither added nor removed because of a held-out or supplemental question.
3. Lists are to be completed at implementation by systematic extraction from the named sources, by someone working from those sources and the 16 dev cases only.
4. Every vocabulary is a versioned configuration file named per conventions §6, loaded with its SHA-256 and recorded in the understanding record (`config`). A change is a configuration commit with its own hash (L §3.4 "every tuning change is a config commit") and, once a freeze covers it, requires a new freeze.
5. The seeds printed in this document are illustrations of the method. They carry residual contamination that cannot be removed, described in `ROBUSTNESS_EVALUATION_PLAN.md` §3; the owner decides whether they may be used as a starting point (`QU-D-16`).
