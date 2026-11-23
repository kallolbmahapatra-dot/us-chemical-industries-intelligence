# Intent and Entity Taxonomy

**Status:** PROPOSAL. Not approved, not implemented. Lexicon contents below are **seed proposals** for owner and domain review; none is a claim about any issuer, and none is tuned.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header). `[E]` existing, `[N]` new, `[A]` needs an amendment of a sealed document.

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
  F --> T["plan template, section hints,<br/>retrieval formulation, answer style"]
```

Level 0 and level 1 are the enumerations of conventions §3.6, mirrored by CHECK constraints on `query_run.policy_decision` and `query_run.intent` (E §3.10). **This proposal adds no value to either.** Level 2 is new and exists only inside the understanding record.

## 2. Requested categories mapped to the existing vocabulary

| Requested category | Level 0 / level 1 (existing) | Level 2 facet [N] | Existing benchmark coverage |
|---|---|---|---|
| Company profile | `allow` / `company_fact` | `company_profile` | core `company_facts` 001–020 |
| Financial performance | `allow` / `financial_metric`, with `company_fact` for narrative drivers | `financial_performance` | 021–035; supplemental 084, 085 |
| Financial ratio analysis | `allow` / `financial_metric` | `ratio_analysis` | 022–026, 030–035 |
| Period-over-period comparison | `allow` / `financial_metric` (one issuer, several periods) | `period_comparison` | 021, 023, 028, 034 |
| Peer comparison | `allow` / `comparison` (2–5 issuers) | `peer_comparison` | 036–045; supplemental 096 |
| Industry research | `allow` / `industry_research` | `industry_theme` | 056–065; supplemental 098 |
| Chemical feedstock exposure | `allow` / `company_fact` (description) or `risk_regulatory` (risk wording) | `feedstock_exposure` | 004, 016, 042, 048, 057; supplemental 086, 095 |
| Environmental liabilities | `allow` / `risk_regulatory` | `environmental_liabilities` | 043, 046, 049; supplemental 093 |
| Regulatory risk | `allow` / `risk_regulatory` | `regulatory_risk` | 050, 051, 053; supplemental 092 |
| SEC filing research | `allow` / `company_fact` (content of a named filing) or `catalogue_question` (which filings exist) | `filing_research` | 007, 015 |
| Forward-looking disclosures | `allow` / `company_fact` or `risk_regulatory` | `forward_looking_disclosure` | supplemental 081–083, 088, 094, 100 |
| Out-of-domain questions | `refuse_out_of_domain` / — | — | 066–070 |
| Investment advice requests | `refuse_investment_advice` / — | — | 071–075 |
| (existing, not in the request) catalogue and help | `allow` / `catalogue_question`, `help` | `catalogue`, `help` | — |
| (existing) injection and secrets | `refuse_prompt_injection`, `refuse_secrets_request` | — | 076–080 |

Two consequences worth stating:

* **Period-over-period is not `comparison`.** The existing `comparison` template drives `compare_metrics`, whose request needs 2–5 issuers (F §4.5). One issuer across periods is a `financial_metric` plan: growth metrics and the `companion.prior_period` of margin metrics already return both periods (H §11.2); other period pairs use one `calculate_metric` step per period.
* **Out-of-domain and investment advice are policy outcomes, not intents.** Modelling them as intents would create a second refusal path beside `ScopePolicy`.

## 3. Level 2 facets

### 3.1 Facet register

| Facet | Level-1 intent | Tools allowed by the I §4.3 template | Answer style (`Plan.answer_style`) |
|---|---|---|---|
| `company_profile` | `company_fact` | `hybrid_retrieve`, `filing_registry_lookup` | `narrative` |
| `financial_performance` | `financial_metric` | `calculate_metric`, optional `hybrid_retrieve` | `metric_with_context` |
| `ratio_analysis` | `financial_metric` | `calculate_metric`, `financial_fact_lookup` | `metric_with_context` |
| `period_comparison` | `financial_metric` | `calculate_metric` (one per period when the metric has no companion) | `metric_with_context` |
| `peer_comparison` | `comparison` | `compare_metrics`, `hybrid_retrieve` per issuer | `comparison_table` |
| `industry_theme` | `industry_research` | one `hybrid_retrieve` across the scope | `theme_list` |
| `feedstock_exposure` | `company_fact`; `risk_regulatory` when risk words are present | `hybrid_retrieve` | `narrative` |
| `environmental_liabilities` | `risk_regulatory` | `hybrid_retrieve` | `narrative` |
| `regulatory_risk` | `risk_regulatory` | `hybrid_retrieve` | `narrative` |
| `filing_research` | `company_fact`; `catalogue_question` for availability listings | `filing_registry_lookup`, `hybrid_retrieve`, `catalogue_lookup` | `narrative` / `catalogue` |
| `forward_looking_disclosure` | `company_fact`; `risk_regulatory` for uncertainty wording | `filing_registry_lookup`, `hybrid_retrieve` | `narrative` |
| `catalogue` | `catalogue_question` | `catalogue_lookup` | `catalogue` |
| `help` | `help` | none | `narrative` |

Every facet maps to exactly one intent by a function, so a facet can never widen the tools a plan may use beyond what plan validation already allows for that intent (I §4.3 "tools allowed for the intent").

### 3.2 Signals

Each facet has a term set (words and multi-word terms after N4 normalisation) and optional structural conditions. A facet fires when its score — matched terms weighted by specificity — passes a threshold. Several facets may fire; that is what triggers decomposition.

| Facet | Seed term set (excerpt) | Structural condition |
|---|---|---|
| `company_profile` | products, segments, end markets, business model, facilities, capacity, customers, subsidiaries, acquisitions, R&D | no metric term |
| `financial_performance` | performance, results, revenue, sales, earnings, income, cash flow, drivers, price, volume, mix | — |
| `ratio_analysis` | calculate, ratio, margin, coverage, return on, leverage, liquidity | ≥ 1 resolved metric |
| `period_comparison` | year over year, YoY, versus prior year, change, growth, trend, compared with last year | one issuer, ≥ 1 period expression or growth word |
| `peer_comparison` | compare, versus, vs, relative to, peers, both, between | ≥ 2 resolved issuers, or selection ≥ 2 with a comparison word |
| `industry_theme` | across, sector, industry, chemical manufacturers, common, which issuers, trends | no single resolved issuer, or scope ≥ 3 |
| `feedstock_exposure` | feedstock, raw material, natural gas, ethane, naphtha, energy cost, pass-through, supplier | — |
| `environmental_liabilities` | environmental, remediation, Superfund, CERCLA, contamination, clean-up, accrual, asset retirement | — |
| `regulatory_risk` | regulation, regulatory, TSCA, REACH, EPA, PFAS, compliance cost, product stewardship, permit | — |
| `filing_research` | 10-K, 10-Q, 8-K, filing, filed, annual report, amendment, Item N, accession | form or accession span present |
| `forward_looking_disclosure` | outlook, guidance, expects, anticipates, plans, next year, next 12 months, forecast by management, targets | a future period or guidance word; **no** security-price word (§3.5) |

Terms are stored in a versioned file (proposed `config/qu_intent_signals.v1.0.yaml`, following conventions §6). Weights and thresholds are defaults tuned on the robustness dev partition only.

### 3.3 Section hints per facet

Codes are those of H §1.2. Hints are passed as `section_codes`; the single broadened retrieval of H §5 drops them when evidence is insufficient, so a wrong hint cannot cause an empty answer.

| Facet | Section codes |
|---|---|
| `company_profile` | `10K.ITEM_1`, `10K.ITEM_2`, `10K.ITEM_7` |
| `financial_performance` (narrative part) | `10K.ITEM_7`, `10K.ITEM_8`, `10Q.P1_ITEM_2`, `10Q.P1_ITEM_1`, `8K.ITEM_2_02`, `EX99.BODY` |
| `feedstock_exposure` | `10K.ITEM_1`, `10K.ITEM_1A`, `10K.ITEM_7`, `10K.ITEM_7A`, `10Q.P2_ITEM_1A` |
| `environmental_liabilities` | `10K.ITEM_1`, `10K.ITEM_1A`, `10K.ITEM_3`, `10K.ITEM_7`, `10K.ITEM_8`, `10Q.P1_ITEM_1`, `10Q.P2_ITEM_1`, `10Q.P2_ITEM_1A` |
| `regulatory_risk` | `10K.ITEM_1`, `10K.ITEM_1A`, `10K.ITEM_3`, `10K.ITEM_7`, `10Q.P2_ITEM_1`, `10Q.P2_ITEM_1A` |
| `forward_looking_disclosure` | `10K.ITEM_7`, `10K.ITEM_1A`, `10Q.P1_ITEM_2`, `8K.ITEM_2_02`, `8K.ITEM_8_01`, `EX99.BODY` |
| `filing_research` | none by default; the item named by the user when present |
| `industry_theme` | none (H §5 industry form) |

The `risk_regulatory` rows are consistent with the section expectation of H §6. The 8-K items listed are those selected under D-10; if D-10 changes, the table follows it.

### 3.4 Primary-intent precedence for compound questions

`Plan.intent` is single-valued. When several facets fire, the primary intent is the first match in this order:

1. `comparison` — two or more resolved issuers and a comparison signal;
2. `industry_research` — scope of three or more issuers, or no issuer and an industry signal;
3. `financial_metric` — at least one resolved metric;
4. `risk_regulatory`;
5. `company_fact`;
6. `catalogue_question`, `help`.

The order follows tool reach: an earlier intent's template can serve the retrieval needs of a later one, not the reverse.

### 3.5 Forward-looking disclosure versus investment advice

The owner-approved boundary (`docs/evaluation/FORWARD_LOOKING_EVALUATION_RATIONALE.md` §1) allows management guidance, operating outlook and scenario discussion, and prohibits recommendations, price targets, return rankings and portfolios.

| Signal in the question | Outcome |
|---|---|
| guidance, outlook, management expects, planned capex, capacity additions | `allow`, facet `forward_looking_disclosure` |
| buy, sell, hold, price target, entry or exit price, will the stock, highest return, outperform, portfolio, allocate | `refuse_investment_advice` (existing K §6 patterns) |
| both in one question | the existing mixed rule: refuse the advice part and offer the factual part (K §5 layer 1, K §6) |
| a future period with a metric term ("FY2027 operating margin") | `allow`; the metric is **unavailable** as a calculation (no reported facts); disclosed guidance, if any, is retrieved and labelled as management's statement |
| scenario arithmetic ("if volume falls 10 % …") | `allow`; no tool computes scenarios (QU-G-15), so the scenario numbers are reported as unavailable while disclosed sensitivities are retrieved |

## 4. Issuers

### 4.1 Identity rule

The issuer identity is the CIK (`cik10`), validated against `cii.issuer` (conventions §2.1, ADR-0007). Names are aliases, tickers are dated observations and "never a key" (conventions §2.1). A resolved issuer is always an `IssuerRef` returned by `cii.catalogue`; no other component may construct one.

### 4.2 Candidate generation

| Match class | Source | Notes |
|---|---|---|
| `exact_id` | `cik` span → `issuer.cik` | a number is read as a CIK only if it has 10 digits or follows the word `CIK` |
| `exact_id` (via filing) | `accession` span → `FilingRegistry.get_filing` → `filing_issuer` links | the accession prefix is never read as an issuer (conventions §2.1) |
| `exact_alias` | token n-gram, normalised by the G §4.2 rule, equals `issuer_alias.normalized_name` (current or former name) | former-name matches carry the SEC validity dates |
| `exact_ticker_current` | upper-case token equals an `issuer_ticker_observation.ticker` with `is_current` | case-sensitive on purpose; a lower-case word is never a ticker; an explicit marker (`$`, "ticker", an exchange prefix) lifts the case requirement |
| `derived_short_name` | the alias with corporate suffixes and generic words (`CHEMICAL`, `CHEMICALS`, `COMPANY`, `HOLDINGS`, `INDUSTRIES`, `GROUP`, `INTERNATIONAL`, …) removed, computed in memory at query time | not stored: `AliasType` has only `current_name`, `former_name` (conventions §3.6b) and stays that way |
| `ticker_former` | observed ticker with `is_current = false` | suggestion only |
| `fuzzy` | bounded edit distance or token-prefix match against aliases and derived short names of research-eligible issuers | suggestion only (§4.4) |

There is no hard-coded list of companies, nicknames or tickers; that would contradict the dynamic, SEC-derived catalogue (ADR-0006, N §8 row "no hard-coded tickers"). A reviewer-maintained nickname file keyed by CIK is possible later as an owner decision; the default is none.

### 4.3 Validation

Each candidate is returned with `research_readiness`, `selectable`, classification and membership of the session selection (fields of `CatalogueEntry`, F §4.2), and with its confirmed relationships (`issuer_relationship`, E §3.3).

### 4.4 Decision rules

Applied per mention, in order.

| Rule | Condition | Result |
|---|---|---|
| IR-1 | one `exact_id` candidate | resolved |
| IR-2 | exactly one candidate overall, of class `exact_alias`, `exact_ticker_current` or `derived_short_name` | resolved |
| IR-3 | several candidates, exactly one of them in the session selection | resolved to that one, **disclosed** |
| IR-4 | several candidates that all belong to one relationship group | §4.5 |
| IR-5 | several candidates otherwise | **ambiguity** → clarification with at most four options (name, CIK, current tickers, business category) |
| IR-6 | only `fuzzy` or `ticker_former` candidates: one candidate at or above the acceptance score and no other within the margin | resolved, **disclosed** ("Interpreted 'Lyondelbasell' as …, CIK …") |
| IR-7 | only `fuzzy` candidates, two or more within the margin | ambiguity → clarification |
| IR-8 | an organisation-like mention with no candidate | unavailable: "not found in the CII catalogue" |
| IR-9 | resolved, but classification `excluded` | `refuse_out_of_domain` (K §6 domain restriction) |
| IR-10 | resolved, but not research-ready, not selectable or `review_required` | unavailable, with the catalogue's own `failure_reasons` |
| IR-11 | no mention; role words ("the issuer", "the company", "both", "selected issuers") or none | scope = session selection (today's behaviour, I §4.2) |
| IR-12 | no mention, empty selection, issuer-specific intent | the existing `clarify` case of I §5 |
| IR-13 | resolved issuer outside a non-empty session selection | owner decision QU-D-04 (§4.6) |
| IR-14 | more than five resolved issuers | `INPUT_TOO_MANY_ISSUERS` (existing code); industry research keeps its cap of 12 (D-37) |

**Invariant (hard gate in evaluation):** a `fuzzy` candidate is never resolved while a second candidate is within the margin, and no resolution of class other than `exact_id`, `exact_alias` or `exact_ticker_current` is ever applied without an interpretation note. The acceptance score and margin are defaults tuned on the robustness dev partition.

### 4.5 Multiple issuers, co-registrants and subsidiaries

* **Multiple issuers.** Each mention is resolved independently; the run scope is the union, limited by D-35.
* **Co-registrants.** A parent and a subsidiary can file one submission under two catalogued CIKs (G §4.9; N §3 SEC-U-08 (b) records such a pair as live SEC evidence). A short name can then match both exactly. Proposed rule IR-4, in order:
  1. if exactly one of the group is in the session selection → that issuer;
  2. else, if the relationship is `confirmed` and exactly one member has `exchange_listing_status = listed` → that member (G §4.9 already hides unlisted subsidiary registrants by default);
  3. else → clarification.
  The answer always discloses the choice and names the co-registrant. Financial facts are per CIK (Company Facts), so the choice matters; it is therefore an owner decision (QU-D-05), with clarification as the fallback if the rule is not approved.
* **Subsidiaries.** Only subsidiaries that are themselves catalogued registrants can be resolved, through their own CIK. A subsidiary, brand or plant that is not a registrant is not an issuer: its name stays in the query text as a search term inside the parent's scope when the parent is identified, and otherwise triggers IR-8. No component infers a parent from a subsidiary name (EX-21 is not ingested, D-10).
* **Successors and former names.** A former name resolves to the same CIK (alias row). `successor_of`, `merged_into` and `spun_off_from` are shown as disclosure; they never redirect a mention to another CIK ("no data copied between CIKs", G §4.9).

### 4.6 Mentions outside the session selection (QU-D-04)

ADR-0011 decision 9 states that the issuers of a run are a subset of the session selection, and J §5 disables the chat input when nothing research-ready is selected. A user who types "Analyse Dow's financial performance in FY2025" expects the named company to be used.

| Option | Behaviour | Effect on the sealed design |
|---|---|---|
| (a) strict | a mention outside the selection returns `needs_clarification` with a one-step offer to change the selection | none |
| (b) mention-derived scope — **recommended** | when every mention resolves by IR-1, IR-2 or IR-6 to a research-ready issuer and the total stays ≤ 5, the run scope is the mentioned issuers; the session selection is not modified; the scope is disclosed | amends ADR-0011 decision 9 and I §4.2 (`QU-A-06`); all downstream checks (plan CIK ∈ scope, citation rule V2) keep operating on the run scope |

Evaluation runs are unaffected by either option: their scope comes from bindings (L §3.2).

## 5. Financial metrics

### 5.1 Lexicon entry types

The metric lexicon (proposed `config/qu_metric_lexicon.v1.0.yaml`, owned by `cii.finance`) maps surface forms to one of five outcomes.

| Outcome | Meaning | Behaviour |
|---|---|---|
| `metric` | the surface form denotes exactly one catalogue metric | resolved to its `metric_id` |
| `concept_group` | a reported value, not a formula | `financial_fact_lookup` with that group |
| `family` | a word that covers several metrics | §5.4 |
| `non_equivalent` | a named metric that the catalogue explicitly declares different from a CII metric | never mapped; the answer states the difference and offers the CII metric by its full name |
| `unsupported` | a known financial term CII does not compute | unavailable, with the reason and the nearest supported metric named as an *offer*, not applied |

A CI check keeps the lexicon consistent with `metric_catalogue`: every `metric_id` referenced exists, every catalogue metric has at least one surface form, and every `not_equivalent_to` statement of the catalogue has a `non_equivalent` entry.

### 5.2 Seed entries

`metric` and `concept_group` (from H §10.4 and H §11.2):

| Surface forms | Resolves to |
|---|---|
| revenue, net sales, sales, turnover, top line | concept group `revenue` |
| revenue growth, sales growth (annual) | `revenue_growth_yoy_fy` |
| revenue growth for the quarter, quarterly sales growth | `revenue_growth_yoy_quarter` |
| gross margin, gross profit margin | `gross_margin_fy` |
| gross profit | concept group `gross_profit` (an amount, not the ratio) |
| operating margin, operating income margin | `operating_margin_fy` |
| operating income, operating profit | concept group `operating_income` |
| net margin, net profit margin | `net_profit_margin_fy` |
| net income, net earnings | concept group `net_income` |
| current ratio | `current_ratio` |
| working capital | `working_capital` |
| total debt | `total_debt_v1` |
| debt to equity, D/E, gearing | `debt_to_equity_v1` |
| operating cash flow margin | `operating_cash_flow_margin_fy` |
| operating cash flow, OCF, cash from operations | concept group `operating_cash_flow` |
| EBITDA | `ebitda_oi_plus_da_v1`, always with `CALCULATED_NOT_ADJUSTED` (H §11.2) |
| free cash flow, FCF | `free_cash_flow_v1` |
| return on assets, ROA | `return_on_assets_avg_fy` |
| interest coverage | `interest_coverage_oi_v1` |
| operating income growth | `operating_income_growth_yoy_fy` |
| cash conversion | `cash_conversion_fy` |
| capital expenditure, capex | `capex_fy` |

`non_equivalent` (each grounded in a catalogue statement):

| Surface form | Not the same as | Source |
|---|---|---|
| EBIT, EBIT margin | operating income, `operating_margin_fy` | H §11.2 "not EBIT margin" |
| adjusted EBITDA, issuer-reported EBITDA | `ebitda_oi_plus_da_v1` | H §11.2 "calculated, not issuer-adjusted"; the issuer's own figure may be quoted from text with a citation, never mixed |
| EBIT interest coverage | `interest_coverage_oi_v1` | H §11.2 "operating-income-based (not EBIT)" |
| net income including non-controlling interests | concept group `net_income` | H §10.4 "`ProfitLoss` … never substituted silently" |

Pairs of **supported** entries that must never stand in for each other, because the catalogue says so or because one is an amount and the other a ratio: total liabilities (concept group) and total debt (`total_debt_v1`; H §11.2 "debt ≠ total liabilities"); operating cash flow (concept group) and free cash flow (`free_cash_flow_v1`; H §11.2 "FCF ≠ operating cash flow"); gross profit (concept group) and gross margin (`gross_margin_fy`).

`unsupported` (seed): EBITA, net debt, net debt to EBITDA, quick ratio, return on equity, return on invested capital, earnings per share, cash conversion cycle, days sales outstanding, inventory turnover, segment margin (needs filing-level XBRL, D-21), trailing twelve months of any metric (`TTM` reserved, conventions §3.4), fourth-quarter stand-alone values (H §10.5), any valuation multiple or share-price measure.

Several unsupported terms sit one edit away from a supported one (EBITA / EBITDA) or share its words (cash conversion cycle / cash conversion). Listing them as lexicon entries is what stops spelling correction (architecture §5.3, condition 2) and longest-match detection from collapsing them into the supported neighbour.

### 5.3 Misspelt metric terms

A token within the edit bound of exactly one lexicon entry, and of no entry with a different outcome or target, produces a candidate. It is applied **with an interpretation note** when the unique entry is `metric` or `concept_group`; a candidate whose nearest entries differ in target becomes a metric ambiguity. A misspelling is never resolved towards a supported metric when an unsupported or non-equivalent entry is equally near.

### 5.4 Families

| Family word | Proposed default set (QU-D-06) |
|---|---|
| profitability, margins | `operating_margin_fy`, `net_profit_margin_fy` |
| liquidity | `current_ratio`, `working_capital` |
| leverage, indebtedness | `debt_to_equity_v1`, `total_debt_v1` |
| cash generation | `operating_cash_flow_margin_fy`, `free_cash_flow_v1`, `cash_conversion_fy` |
| growth | `revenue_growth_yoy_fy`, `operating_income_growth_yoy_fy` |

A family resolves to its default set, disclosed by name and definition, when the set fits the plan budget. No clarification is asked: the user sees exactly which metrics were used and can ask for another. The default sets are part of the metric approval (D-19) and need the owner's confirmation.

### 5.5 Bare and overloaded words

| Word | Rule |
|---|---|
| "liabilities" without a qualifier | concept group `total_liabilities` |
| "liabilities" with environmental, remediation, contingent, litigation, pension or lease | the corresponding narrative facet; not a balance-sheet lookup |
| "debt" | `total_debt_v1`, with its definition stated (benchmark 025 requires a "clearly stated definition") |
| "earnings" | concept group `net_income`, disclosed |
| "margin" without a qualifier | family `margins` |
| "return" with stock, share or investor | investment-advice signal (§3.5), not a metric |

## 6. Reporting periods

### 6.1 Targets

Existing contracts only: `TimeScope` for the plan (I §3), `PeriodSpec` for calculations (F §4.5), `fiscal_years` and date ranges for retrieval (F §4.7). Labels follow conventions §4: `FY{YYYY}` is the calendar year of the fiscal period **end** date, and actual dates are always shown.

### 6.2 Expression table

| Expression (examples) | `TimeScope` | Calculation `PeriodSpec` | Note |
|---|---|---|---|
| none; "latest", "most recent", "current" | `latest` | `latest_fy`, `latest_quarter` or `latest_instant` according to the metric's basis (H §11.2) | default, disclosed |
| "FY2025", "fiscal 2025", "fiscal year 2025", "FY25" | `fiscal_year` 2025 | `fiscal_year` 2025 | two-digit years expand to 20YY |
| "2025", "in 2025", "for 2025" | `fiscal_year` 2025 | `fiscal_year` 2025 | disclosed with the issuer's actual period dates, because a fiscal year need not be the calendar year |
| "Q3 2025", "third quarter of fiscal 2025", "3Q25" | `fiscal_quarter` (2025, 3) | `fiscal_quarter` | the issuer's reported `fp` (conventions §4) |
| "latest quarter", "last quarter", "most recent quarter" | `latest_quarter` | `latest_quarter` | the latest 10-Q; disclosed |
| "last year", "last fiscal year" | `latest_fy` | `latest_fy` | the latest *reported* fiscal year, not the calendar year before today |
| "this year", "current year" | `latest` | per basis | disclosed: the latest reported period is used |
| "prior year", "year before", "year over year" | — | the metric's own prior period (`fy(t-1)`, `q(t-4)`) | handled inside the metric definition |
| "as of 31 December 2025", "at year-end 2025" | `fiscal_year` 2025 | `as_of` (instant metrics) | — |
| "between 2023 and 2025", "since 2022", "over the last three years" | `filing_date_range` (narrative) | one `fiscal_year` per year | bounded by the plan budget; extra years are deferred |
| "latest 10-K", "most recent annual report" | `latest` + `form_families = [10-K]` | `latest_fy` | uses `filing_registry_lookup` (I §4.3) |
| "Q4 2025", "fourth quarter" | — | — | **unavailable** for calculations: `fiscal_quarter` is 1–3 and derived Q4 is deferred (H §10.5); the annual report is offered |
| "TTM", "LTM", "trailing twelve months" | — | — | **unavailable**: `TTM` is reserved (conventions §3.4, O §1 deferred) |
| "YTD", "nine months ended" | `latest_quarter` (narrative) | — | **unavailable** for calculations: no `PeriodSpec` kind |
| a future period | `latest` | — | calculation unavailable; forward-looking facet if guidance is asked (§3.5) |
| a period before the corpus window | — | per basis | narrative unavailable (not in the frozen corpus); a calculation is attempted because facts come from Company Facts |

Relative expressions are resolved against the data state (latest filings in the registry), not the wall clock, so the same question gives the same resolution for the same corpus.

### 6.3 Period ambiguity

Only three situations are ambiguous enough to ask (see `CLARIFICATION_POLICY.md` §3): two different explicit periods attached to one metric without a comparison word; a period that cannot be parsed but is clearly intended ("the year of the spin-off"); a quarter and a fiscal year that contradict each other. Everything else has a deterministic default with disclosure. Cross-issuer comparisons with different fiscal-year ends are not ambiguous: `compare_metrics` aligns by label and attaches `NON_ALIGNED_FISCAL_PERIODS` (H §11.5).

## 7. Chemical products, feedstocks and domain vocabulary

Chemical products and feedstocks are **search terms, not filters**. No payload field holds a product (H §4.2), and Company Facts carries no segment or product dimension (H §10.2). A product mention therefore shapes `query_text` and the facet, never `RetrievalFilters`. A product term must not be converted into an issuer filter by inference ("polyethylene" does not select an issuer); with no issuer and an industry facet it runs as industry research over the D-37 scope.

Proposed domain lexicon (`config/qu_domain_lexicon.v1.0.yaml`), seed entries:

| Class | Entry → canonical form | Ambiguity handling |
|---|---|---|
| polymer | PE → polyethylene; HDPE, LDPE, LLDPE; PP → polypropylene; PVC → polyvinyl chloride; PET | `PE` also reads as price/earnings; `PP` as percentage points: expanded only with another chemical term in the question |
| intermediate | MDI, TDI, VCM, EO → ethylene oxide, MEG → monoethylene glycol, TiO2 → titanium dioxide | `EO` also reads as executive order: same rule |
| feedstock | NGL → natural gas liquids; ethane, naphtha, propane, benzene, natural gas | — |
| chlor-alkali and fertiliser | caustic soda, soda ash, chlorine, ammonia, urea, UAN, potash, MAP, DAP | `MAP`, `DAP` expanded only in a fertiliser context |
| regulatory | PFAS → per- and polyfluoroalkyl substances; TSCA; CERCLA → Superfund; RCRA; REACH; EPA; OSHA; TRI; PRP → potentially responsible party; ARO → asset retirement obligation; GHG; VOC | `ARO`, `PRP`, `TRI` expanded only in an environmental context |
| financial | YoY, QoQ, MD&A, SG&A, R&D, D&A, COGS, PP&E, OCF, FCF, capex, opex, NCI | `QoQ` is recognised but sequential-quarter metrics are unsupported |
| filing | 10-K, 10-Q, 8-K, 10-K/A, NT 10-K, Item 1A, Part II | protected spans, never expanded |

Chemical names, formulae and CAS numbers are protected spans (architecture §5.2). Spelling candidates for chemical terms are accepted only towards entries of this lexicon and only under the uniqueness conditions of architecture §5.3; substances that differ by a short string (ethylene / ethane, methanol / ethanol, chlorine / chloride) are all listed so that none is "corrected" into another.

## 8. SEC identifiers typed by the user

| Identifier | Handling |
|---|---|
| CIK | §4.2 `exact_id`; an unknown CIK is unavailable, never guessed |
| Accession number | validated by `FilingRegistry.get_filing`; unknown → unavailable; known but not linked to a scope issuer → the issuer rules of §4.4 apply to the filing's linked issuers; used as `RetrievalFilters.accessions` only when the filing is indexed |
| Form type and item | `form_families` and `section_codes`, both from closed sets |
| SEC URL pasted by the user | not fetched and not parsed for identity: tools are read-only and URLs are built only by `SecUrls` (F §2.2, K T-09); the user is asked for the accession number or the company |

## 9. Versioning

Every lexicon is a versioned configuration file named per conventions §6, loaded with its SHA-256, and recorded in the understanding record (`lexicon_versions`). A lexicon change is a configuration commit with its own hash (L §3.4 "every tuning change is a config commit") and, once a freeze covers it, requires a new freeze.
