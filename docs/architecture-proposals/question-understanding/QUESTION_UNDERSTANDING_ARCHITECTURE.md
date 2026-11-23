# Question Understanding and Context Resolution — Architecture Proposal

**Status:** PROPOSAL. Not approved, not implemented, not part of the sealed architecture package. Nothing here amends `architecture-design/v0.9.3/`; every change that the sealed package would need is listed as a *required amendment* in `MILESTONE_AND_IMPLEMENTATION_MAPPING.md` §5 and waits for the owner decisions in §6 of that document.
**Date:** 2026-11-23 · **Branch:** `feat/question-understanding-architecture` (from the PR #4 branch `feat/d39-qdrant-cloud-retrieval-decision` at `47e7658`)
**Reference convention:** `F §4.7` means section 4.7 of `architecture-design/v0.9.3/F_MODULES_AND_CONTRACTS.md`; the same letter convention applies to E, G, H, I, J, K, L, N, O and to `conventions §n` (`00_CONVENTIONS_AND_GLOSSARY.md`). `ADR-0011` is `architecture-design/v0.9.3/B_ADRS/ADR-0011-agent-orchestration.md`; the Qdrant decision of PR #4 is always written `docs/decisions/ADR-0004` to keep it apart from the sealed `B_ADRS/ADR-0004`.
**Labels:** **[E]** existing in the sealed package or on the PR #4 branch (verified by reading it) · **[N]** new in this proposal · **[A]** requires an amendment of a sealed document.

**Companion documents** (same directory): `INTENT_AND_ENTITY_TAXONOMY.md` (taxonomy and resolution rules), `CONVERSATION_CONTEXT_DESIGN.md`, `CLARIFICATION_POLICY.md`, `ROBUSTNESS_EVALUATION_PLAN.md`, `MILESTONE_AND_IMPLEMENTATION_MAPPING.md`, `TRACEABILITY_MATRIX.md`.

---

## 1. Problem and outcome

The 80 core cases (`docs/evaluation/evaluation_dataset.json` v1.0.0) and the 20 supplemental cases (`docs/evaluation/forward_looking_extension.v1.0.0.json`) are clean, templated benchmark questions whose issuer scope, period and metric come from frozen bindings (L §3.2, errata ERR-03). They measure retrieval, calculation and synthesis. They do not measure whether CII understands a question an analyst actually types: misspelt, abbreviated, compound, ambiguous or dependent on the previous turn.

The outcome proposed here is a deterministic **question-understanding layer** that turns free text into a validated, structured request before any plan is made, and that never trades financial precision for convenience. It adds no graph node, no tool, no model call and no budget.

## 2. What already exists and is reused

Every row was verified against the cited section. Nothing in this table is redefined by the proposal.

| Capability | Where it exists today | How this proposal uses it |
|---|---|---|
| Input canonicalisation: Unicode NFKC, control characters removed, whitespace collapsed, ≤ 2,000 characters | I §4.2, K §7, `InputGuard.check` (F §2.9) | Layer N1 of §5, unchanged |
| PII masking and injection signals | I §4.2, K §5 layer 1, K §7 | unchanged; run before any understanding step |
| Issuer mention matching | `CatalogueQuery.resolve_mentions(text, within)` — "deterministic alias matching" (F §2.1); `issuer_alias.normalized_name` and its normalisation rule (E §3.3, G §4.2) | the single entry point for issuer resolution; its unspecified result shape is completed (§7) |
| Canonical identifiers and their regexes | conventions §2.1 (CIK, accession, ticker, document name), F §4.1 | protected-span patterns of §5.2 |
| Intent and policy vocabulary | `Intent` (7 values), `PolicyDecision` (6 values), `RunStatus` incl. `needs_clarification` (conventions §3.6; DDL CHECKs in E §3.10) | level 1 of the taxonomy; **no value is added** |
| Policy gate: rules first, classifier only if inconclusive; `clarify` → `needs_clarification` | I §2, I §4.1, I §5, K §6, `ScopePolicy.decide` (F §2.9) | hosts the clarification decision (`CLARIFICATION_POLICY.md`) |
| Planner: templates per intent, enumerated tools/metrics/CIKs, deterministic fast path, one repair, deterministic fallback | I §4.3, I §8 | hosts decomposition (§8); remains the only planner |
| Plan and period contracts | `Plan`, `PlanStep`, `TimeScope` (I §3), `PeriodSpec` (F §4.5), `PeriodResolver` (F §2.6, H §10.5) | targets of period resolution |
| Metric vocabulary and non-equivalences | `specs/metric_catalogue.v1.0.yaml` (17 metrics, `not_equivalent_to`), H §11.2, `MetricCatalogue` (F §2.6) | source of the metric lexicon (taxonomy §5) |
| Retrieval interface | `RetrievalRequest`, `RetrievalFilters` (F §4.7), `HybridRetriever.retrieve` (F §2.8), algorithm H §5, filters H §4.3 | target of query formulation (§10); unchanged |
| Budgets and limits | 7 nodes, `recursion_limit = 10`, longest path 9 (I §2); ≤ 6 plan steps, `max_tool_calls = 8` (I §3, I §4.4, F §4.8); ≤ 5 selected issuers, 12 for industry research (D-35, D-37) | preserved exactly (§11.2) |
| Session persistence | `chat_session`, `query_run` (incl. the validated `plan`), `query_step`, `answer_evidence` (E §3.10); ADR-0011 decision 7 | the only store the context design reads (`CONVERSATION_CONTEXT_DESIGN.md`) |
| Evaluation governance | L §1–§3.4, E §3.14, errata overlay v1.0.2 | constraints of `ROBUSTNESS_EVALUATION_PLAN.md` |

## 3. Gaps found

| ID | Gap | Evidence |
|---|---|---|
| QU-G-01 | Six contracts are referenced by name but their fields are not specified anywhere in the package: `IssuerMention`, `InputCheck`, `PolicyContext`, `QueryFilters`, `ResearchRequest`, `RefusalInfo` | F §2.1, §2.9, §2.10, §4.8; I §3; only the names occur (verified by search) |
| QU-G-02 | Normalisation stops at NFKC / control characters / whitespace. No handling of spelling, abbreviations or domain terminology, and no notion of text that must never be altered | I §4.2, K §7 |
| QU-G-03 | The planner fast path relies on a "metric keyword table" that is not specified; `not_equivalent_to` is documentation only (excluded from `definition_hash`), so nothing prevents "EBIT margin" being routed to `operating_margin_fy` | I §4.3, H §11.1 |
| QU-G-04 | `resolve_mentions` covers name aliases only. Tickers live in `issuer_ticker_observation` ("never a key", not unique), CIK and accession mentions, misspellings, co-registrants, subsidiaries and mentions outside the session selection are unspecified | F §2.1, E §3.3, conventions §2.1, G §4.9 |
| QU-G-05 | No specification of how free text becomes a `TimeScope`; `fiscal_quarter` cannot express Q4, `TTM` is reserved, and nothing says what the user is told | I §3, F §4.5, H §10.5, conventions §3.4 |
| QU-G-06 | `Intent` has seven coarse values; feedstock exposure, environmental liabilities, filing research and forward-looking disclosures have no representation that could select section hints or a retrieval formulation | conventions §3.6, I §4.3 |
| QU-G-07 | `Plan.intent` is a single value and no rule describes how a compound question is split, ordered or trimmed to the budget | I §3, I §4.3 |
| QU-G-08 | `clarify` exists with two example triggers only; no decision criteria, no options payload, no bound on repeated clarification | I §5 |
| QU-G-09 | A request CII cannot serve (unsupported metric, Q4, issuer not research-ready) is discovered only after planning and execution, by abstention | I §4.4, H §6 |
| QU-G-10 | "MVP treats each question independently (no conversational memory is sent to the model)" | I §11 |
| QU-G-11 | `RetrievalRequest.query_text` feeds both the dense and the lexical query; how it is derived from the user text is unspecified, and the retrieval freeze does not cover it | F §4.7, H §5, `specs/chunking_experiments.v1.0.yaml` `frozen_fields` |
| QU-G-12 | Of the planner's `hybrid_retrieve` arguments only the CIKs are checked semantically ("every CIK ∈ scope"); `section_codes`, `fiscal_years`, `form_families` and the free-text `query_text` are model-written and checked for shape only | I §4.3 |
| QU-G-13 | No benchmark case contains a typo, an abbreviation variant, a named issuer, a follow-up or an ambiguity; a new suite cannot be loaded into `evaluation_case` once the case set is sealed | datasets; E §3.11, §3.14 (`EVAL_CASES_SEALED`) |
| QU-G-14 | The Qdrant development payload (`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` §3, §5) has no `fiscal_year`, `form_family` or `section_code` field and a single `cik`; H §4.2 `payload.v1` has them. Period and section filters produced by this design are executable only under the H payload. Already raised as AMB-08 on the PR #5 branch — **not resolved here** | H §4.2 vs collection spec §3 |
| QU-G-15 | Supplemental cases CII-US-097 and CII-US-099 ask for scenario arithmetic; no tool computes a scenario, and V6 (H §8.2) rejects numbers that are not in evidence or a calculation | `forward_looking_extension.v1.0.0.json`, F §5 |
| QU-G-16 | Identifier collisions: "D-39" names the single-box decision in the sealed register and the Qdrant decision in `docs/decisions/ADR-0004`; "ADR-0004" names two documents | `registers/UNRESOLVED_DECISIONS_REGISTER.md`, `docs/decisions/` |

QU-G-14, QU-G-15 and QU-G-16 are observations outside this workstream; they are recorded because the design depends on them or must avoid them.

## 4. Design principles

1. **Deterministic first, and no new model call.** I §1 already says entity linking and scope rules are deterministic. Understanding follows that rule: lexicons, regular expressions, catalogue lookups and bounded edit distance. `ModelCallPurpose` (conventions §3.5) gains no value.
2. **Annotate, never rewrite.** The canonical user text is never replaced. Every interpretation is a recorded annotation with its source and rule, so each step can be audited and reversed.
3. **Closed vocabularies.** A correction or expansion may only point to an entry of a versioned CII vocabulary (catalogue aliases, metric lexicon, domain lexicon). There is no general-language spell checker.
4. **Identity by validation.** An issuer, filing, metric, section code or period enters a tool request only as a canonical identifier that deterministic code looked up — never as text a model wrote (I §1 rule 4).
5. **No silent substitution.** A metric is never mapped to a different metric, and an issuer is never chosen among several plausible ones, without either a disclosed deterministic rule or a clarification.
6. **Ask only when the answer would differ.** Clarification is the exception (`CLARIFICATION_POLICY.md` §2).
7. **Benchmark neutrality.** For a clean benchmark question with binding-supplied scope, the layer must be an identity transformation, or the difference must be part of a freeze (§10.4).
8. **Existing limits are constraints, not parameters.**

## 5. Input normalisation

### 5.1 Layers

| Layer | Content | Producer | Stored |
|---|---|---|---|
| N0 raw | bytes as typed | UI | never logged raw (K §7); `query_sha256` only |
| N1 canonical **[E]** | NFKC, control and zero-width characters removed, whitespace collapsed, length ≤ 2,000 | `InputGuard.check` | `AgentState.user_text`; `query_text_redacted` after masking |
| N2 protected spans **[N]** | character ranges of N1 that no later step may alter (§5.2) | `InputGuard` | in the understanding record |
| N3 annotations **[N]** | candidate corrections and expansions for unprotected tokens (§5.3–§5.4) | understanding component | in the understanding record |
| N4 normalised query **[N]** | N1 with the *accepted* annotations applied; a derived view used for matching and for retrieval formulation only | understanding component | derived; reproducible from N1 + N3 |

Quotes, citations and anything shown back as "you asked" use N1. N4 is never shown as the user's words.

### 5.2 Protected spans

Detected on N1 before any other step, in this order (earlier classes win on overlap):

| Class | Detection | Why it is protected |
|---|---|---|
| `accession` | conventions §2.1 regex `[0-9]{10}-[0-9]{2}-[0-9]{6}` | unique submission identifier; the prefix is the submitter, never parsed as an issuer |
| `cik` | 10 digits, or 1–10 digits directly after the word `CIK` | canonical identity |
| `number` | digits with optional sign, separators, decimal part, `%`, currency symbol, magnitude word (thousand, million, billion, `bn`, `mm`, `k`) | a changed digit is a changed fact |
| `period` | fiscal and calendar period expressions (taxonomy §6), ISO and written dates | period precision |
| `form` | `10-K`, `10-Q`, `8-K`, `NT 10-K`, `/A` suffix, `Item 1A`-style references | filing vocabulary (H §1.2) |
| `metric_term` | longest match against the metric lexicon, including unsupported and non-equivalent terms (taxonomy §5) | prevents one metric being "corrected" into another |
| `issuer_alias` | exact match of a token n-gram, normalised as in G §4.2, against `issuer_alias.normalized_name` | company names are not dictionary words |
| `ticker` | an upper-case token in N1 that equals a current observed ticker (taxonomy §4.2) | short tokens are otherwise prime correction targets |
| `chemical_term` | CAS number pattern `[0-9]{2,7}-[0-9]{2}-[0-9]`, formula-like tokens (`TiO2`, `H2SO4`), domain-lexicon entries | chemical names differ by one character and mean different substances |
| `quoted` | text inside quotation marks | the user asked for exactly this string |

The financial metric, issuer, ticker and chemical vocabularies are injected into `InputGuard` as data at construction; its `check(text)` signature (F §2.9) does not change and `cii.guardrails` gains no dependency on `cii.catalogue` or `cii.finance`.

### 5.3 Spelling

A token receives a correction **candidate** only if all of the following hold:

1. it is outside every protected span;
2. it is not itself an entry of any CII vocabulary;
3. it has at least 5 characters;
4. exactly one vocabulary entry lies within Damerau–Levenshtein distance 1 (length 5–8) or 2 (length ≥ 9), and no entry of a *different vocabulary class* lies within the same distance.

A candidate is **accepted** automatically only for the domain lexicon (general chemical and financial vocabulary such as "enviromental" → "environmental"). Candidates that point to an issuer alias follow the issuer rules (taxonomy §4.4); candidates that point to a metric term follow the metric rules (taxonomy §5.3) — in both cases the result is disclosed or clarified, never applied silently. Tokens with no candidate are left exactly as typed: dense retrieval tolerates them, and an uncorrected word is preferable to a wrong one.

The distances and the length threshold are configurable defaults, tuned only on the robustness dev partition (`ROBUSTNESS_EVALUATION_PLAN.md` §4).

### 5.4 Abbreviations, terminology and grammar

* **Abbreviations** come from a versioned lexicon (taxonomy §7). An unambiguous entry is expanded *additively*: the long form is recorded as an annotation and may be appended to the retrieval query; the short form stays. An entry with several senses (`PE`: polyethylene, price/earnings) is expanded only when exactly one sense is supported by another signal in the same question; otherwise it is left unexpanded.
* **Synonyms** that the architecture already treats as one concept — "net sales", "sales", "turnover" for the `revenue` concept group (H §10.4) — map to that concept. Terms the architecture declares non-equivalent never do (taxonomy §5.2).
* **Grammar and word order** are not normalised. Paraphrase robustness comes from intent signals that are sets of terms rather than sentence patterns (taxonomy §3), and from dense retrieval.
* **Case** is folded only in the matching copy; upper case is significant for ticker detection.

### 5.5 What normalisation must never do

| Never | Guard |
|---|---|
| change a digit, sign, unit, percentage or date | `number` and `period` spans |
| turn one financial metric into another (EBITA → EBITDA, cash conversion cycle → cash conversion, EBIT margin → operating margin) | `metric_term` span + taxonomy §5.2 |
| alter or pad an identifier (a 9-digit number is not silently zero-padded into a CIK unless it follows the word `CIK`) | `cik`, `accession` spans |
| replace a company name with a similar company's name | `issuer_alias` span + taxonomy §4.4 |
| expand an abbreviation that has more than one live sense | §5.4 |
| remove words because they look like instructions | the policy gate handles injection (K §5); normalisation deletes nothing |

## 6. Intent classification (summary)

Two levels, detailed in `INTENT_AND_ENTITY_TAXONOMY.md` §2–§3:

* **Level 1 — existing enums, unchanged.** `PolicyDecision` decides whether a question is answered at all; `Intent` selects the plan template. Out-of-domain and investment-advice requests are policy outcomes, not intents, exactly as today.
* **Level 2 — analytical facet [N].** A finer label (company profile, financial ratio analysis, peer comparison, feedstock exposure, environmental liabilities, forward-looking disclosure, …) that maps to exactly one level-1 intent and selects section hints, the retrieval formulation and the answer style. Facets are not persisted in any enum column, so no CHECK constraint changes.

Classification is rule-based: weighted term sets per facet plus structural signals (number of issuers resolved, metric terms present, period expressions, comparison words). The result is a ranked candidate list with the rule IDs that fired. The existing planner LLM still chooses the intent from the *allowed* list (I §4.3); the candidates narrow that list and become the deterministic fast-path and fallback input. The existing policy classifier (≤ 50 output tokens, I §10) keeps its single job.

## 7. Entity resolution (summary)

Detailed rules: taxonomy §4–§8. Common shape for every entity type:

```mermaid
flowchart LR
  T["mention in N1 text"] --> C["candidate generation<br/>exact, derived, fuzzy"]
  C --> V["validation against the canonical source<br/>catalogue, registry, metric catalogue, section codes"]
  V --> D{"how many plausible candidates"}
  D -->|"one, exact"| R["resolved"]
  D -->|"one, by rule or fuzzy"| RD["resolved and disclosed<br/>interpretation note"]
  D -->|"several"| Q["ambiguity record<br/>policy gate decides clarify"]
  D -->|"none, or not servable"| U["unavailable record<br/>with reason"]
```

Canonical sources: issuers → `cii.issuer` through `CatalogueQuery` (CIK is the identity; tickers and names are observations); filings → `FilingRegistry.get_filing` (F §2.4); metrics → `MetricCatalogue`; concept groups → `specs/concept_groups.v1.0.yaml`; section codes → H §1.2; periods → `PeriodResolver` (H §10.5).

`IssuerMention` (QU-G-01) is proposed in §12 with candidates, match class and score, so that the caller — not the catalogue — decides between resolve, disclose and clarify.

## 8. Multi-intent decomposition

### 8.1 Rule

A question is split into at most **four** sub-questions [N]. A sub-question is one (facet, issuer set, metric set or topic, period) tuple. Splitting is deterministic: by coordinated topics that belong to different facets, by metric families, and by trailing explanation requests ("and explain why …"). Sub-questions carry `depends_on` references; an explanation sub-question depends on the sub-question whose result it explains.

The planner still emits one `Plan` with one `intent` (I §3). The plan intent is the **primary** intent, chosen by a fixed precedence (taxonomy §3.4); the plan may contain the tools that the I §4.3 template of that intent allows. `comparison` already allows `compare_metrics` together with `hybrid_retrieve` per issuer, which is what compound peer questions need.

### 8.2 Budget arithmetic (limits unchanged)

| Limit | Value | Source |
|---|---|---|
| plan steps | ≤ 6 | I §3 `Plan.steps`, `PlanStep.step_id` |
| executor dispatches incl. retries and the one broadened retrieval | ≤ 8 | I §4.4, F §4.8, E §3.10 CHECK |
| metrics in one `compare_metrics` | ≤ 6; issuers 2–5 | F §4.5 `ComparisonRequest` |
| metrics per `financial_metric` template | ≤ 3 | I §4.3 |

Before planning, the decomposer counts the steps its sub-questions need. If the count exceeds 6 it applies these reductions in order, and stops as soon as the plan fits:

1. merge per-issuer retrievals of the same facet into one retrieval over those issuers with `per_issuer_min = 1` (the industry-research form, H §5);
2. drop optional context retrievals (definitions, reconciliation context);
3. defer the last sub-questions in the user's order.

Deferred sub-questions are named in the answer's limitations and offered as ready-made follow-up questions. **No limit is raised.** A plan that needs all 6 steps leaves 2 dispatches for retries and broadening; that trade-off is reported per run (`tool_call_count`) and tuned on dev cases only.

### 8.3 Worked example

> "Compare Dow and LyondellBasell's revenue, profitability and environmental liabilities, and explain the significant changes."

The issuer names are illustrative mentions; this document asserts nothing about either company's catalogue status.

| Sub-question | Facet → intent | Resolution | Plan steps |
|---|---|---|---|
| SQ1 revenue and profitability | `peer_comparison` → `comparison` | "revenue" → concept group `revenue`, served by `revenue_growth_yoy_fy` whose trace carries both years' reported revenue (H §11.2); "profitability" is a metric *family* → documented default set (taxonomy §5.4), disclosed; period not stated → `latest_fy`, disclosed | `s1` `compare_metrics` (3 metric IDs, 2 issuers) |
| SQ2 environmental liabilities | `environmental_liabilities` → `risk_regulatory` | section hints Items 1, 1A, 3, 7, 8 notes; 10-Q Part II Items 1, 1A | `s2`, `s3` `hybrid_retrieve`, one per issuer (H §5) |
| SQ3 explain the significant changes | `financial_performance` → `company_fact` | depends on SQ1; MD&A hints (Item 7, 10-Q Part I Item 2) | `s4`, `s5` `hybrid_retrieve`, one per issuer, `depends_on: [s1]` |

Five steps, five dispatches, three dispatches in reserve. Primary plan intent: `comparison`. The interpretation notes state the default period, the metrics chosen for "profitability" and, for each mention, the resolved issuer and CIK. If "Dow" matches two catalogued registrants that file jointly, the co-registrant rule of taxonomy §4.5 applies before any plan exists.

## 9. Context and clarification

* Conversational context: `CONVERSATION_CONTEXT_DESIGN.md`. It inherits only validated structured slots from the same session's earlier runs, never text, and is gated behind an owner decision because I §11 excludes conversational memory from the MVP.
* Clarification: `CLARIFICATION_POLICY.md`. It reuses `PolicyDecision.clarify` and `RunStatus.needs_clarification`.

## 10. Retrieval query formulation

### 10.1 Five separated artefacts

| # | Artefact | Content | Who writes it | May a model write it |
|---|---|---|---|---|
| 1 | Original query | N1 canonical text | user | — |
| 2 | Normalised query | N4 | deterministic annotations | no |
| 3 | Structured intent | policy decision, level-1 intent, facets, sub-questions | rules; the planner LLM chooses among enumerated intents | choice among enumerated values only |
| 4 | Entity and period filters | `issuer_ids`, `fiscal_years`, date ranges, `form_families`, `section_codes`, `accessions` | resolvers, then the executor | no — see §10.3 |
| 5 | Retrieval formulation | one `RetrievalRequest` per retrieval step: `query_text` + `RetrievalFilters` + k values | pure function `qf.v1` [N] | no |

### 10.2 Mapping to the existing interface

`RetrievalRequest` and `RetrievalFilters` (F §4.7) are used as they are.

| `RetrievalFilters` field | Derived from | Validation |
|---|---|---|
| `issuer_ids` (mandatory, H §4.3) | resolved issuers of the sub-question ∩ run scope | every ID exists in the catalogue, is research-ready (H §6 readiness) and is in scope; CIK → `issuer_id` by the executor (I §4.4) |
| `fiscal_years` | resolved `TimeScope` (`fiscal_year`, `fiscal_quarter`) | integer inside the frozen corpus window; equals the resolver's output |
| `filing_date_from/to` | `TimeScope.filing_date_range`; "latest" → date of the latest filing from `filing_registry_lookup` (H §5) | dates from the registry or the parser, never from a model |
| `report_period_from/to` | `PeriodResolver` output for the scope issuer | — |
| `form_families` | form mentions; facet defaults | `FormFamily` enum |
| `section_codes` | facet section hints (taxonomy §3.3) | members of the H §1.2 code set **and** of the facet's allowed set |
| `accessions` | an accession typed by the user, after `FilingRegistry.get_filing` confirms it exists and is linked to a scope issuer; or the result of `filing_registry_lookup` | never produced by a model |
| `include_amendments`, `content_types` | session `QueryFilters`, facet default | enum |

`query_text` (`qf.v1`) for one retrieval step is built from, in order: the sub-question's own words from N4; slots made explicit when they were inherited or defaulted (a follow-up such as "what about environmental liabilities?" carries no issuer or period words of its own); and the additive expansions of unambiguous abbreviations. It is capped at the planner limit of 300 characters (I §4.3), below the contract limit of 1,000. No prefix is added for the E5 model: the collection specification states that Qdrant Cloud Inference adds `query: ` itself (`qdrant-dev-collection-spec.v1.0.1.md` §6).

The contract has a single `query_text` for both retrievers (H §5, QU-G-11). Version 1 therefore keeps expansions short. A separate optional `lexical_query_text` would be an additive contract change and is listed as an option, not assumed (mapping §5, `QU-A-07`).

### 10.3 No bypass of deterministic validation

1. The planner continues to receive enumerated choices (I §4.3). Its `hybrid_retrieve` arguments are treated as a *selection* among values the resolvers already produced: the plan validator rejects any `issuer_cik`, `fiscal_year`, `section_code` or `form_family` that is not in the understanding record's resolved sets (extends the semantic checks of I §4.3; closes QU-G-12).
2. The planner's free-text `query_text` is replaced by the `qf.v1` output at dispatch when a sub-question reference is present; otherwise it is kept, length-checked and passed through the same protected-span check so that it cannot introduce an identifier the user did not type.
3. Accession numbers, CIKs, URLs and UUIDs are never accepted from model output anywhere (already true for citations, H §8.1).
4. Issuer scoping stays mandatory: an understanding failure can produce a clarification or an abstention, never an unscoped retrieval (H §4.3).

### 10.4 Benchmark neutrality and freezes

`qf.v1` satisfies an identity invariant: with no accepted annotation, no inheritance and no expansion, `query_text` equals the N1 text. Abbreviation expansion would change benchmark queries (they contain "10-K", "EBITDA", "PFAS"), so expansion is **off** in any frozen configuration unless the freeze records it. The formulation version and the lexicon hashes are proposed as additional frozen fields of the retrieval and agent freezes (mapping §5, `QU-A-09`); until that is approved, M6 runs use the identity formulation.

## 11. LangGraph integration

### 11.1 Placement — no new node, planner or guardrail system

```mermaid
flowchart TD
  subgraph ING["ingress - existing node, deterministic, 1 s"]
    A1["N1 canonicalise, PII, injection signals<br/>InputGuard - existing"] --> A2["N2 protected spans<br/>InputGuard - extended"]
    A2 --> A3["N3 annotations, facets, periods, metrics<br/>understanding component - new, pure"]
    A3 --> A4["issuer mentions<br/>CatalogueQuery.resolve_mentions - existing"]
    A4 --> A5["context frame applied<br/>context resolver - new, flagged"]
  end
  subgraph POL["policy_gate - existing node"]
    B1["refusal rules, optional classifier - existing"] --> B2["answer, disclose, clarify or unavailable<br/>ScopePolicy rules - extended"]
  end
  subgraph PLN["planner - existing node"]
    C1["fast path, LLM plan, repair, fallback - existing"] --> C2["plan validation against resolved sets - extended"]
  end
  subgraph EXE["executor - existing node"]
    D1["request building incl. qf.v1 - extended"] --> D2["tool dispatch - existing"]
  end
  ING --> POL
  POL -->|"allow"| PLN
  POL -->|"refuse or clarify"| FIN["finalize - existing"]
  PLN --> EXE
  EXE --> SYN["synthesizer, critic - unchanged"]
  SYN --> FIN
```

| Concern | Belongs in | Module (F §1) | Reason |
|---|---|---|---|
| Canonicalisation, protected spans, domain-lexicon annotation | existing guardrails (`InputGuard`) | `cii.guardrails` | already owns "normalized text"; both `cii.retrieval` (M6) and `cii.agents` (M8) may depend on it |
| Refuse / clarify / allow decision and its templates | existing guardrails (`ScopePolicy`) | `cii.guardrails` | the decision already exists; only its rule set grows |
| Issuer candidates | existing catalogue read side | `cii.catalogue` | sole owner of issuer identity; no second alias store |
| Metric lexicon | next to the metric catalogue | `cii.finance` | a CI check keeps lexicon and catalogue consistent |
| Text → `TimeScope`, facets, decomposition, understanding record | new pure sub-package called by `ingress` and `planner` | `cii.agents` (`understanding/`) | `TimeScope` and `Plan` are agent contracts; no new module in the module map |
| Plan templates, fast path, fallback, plan validation | existing planner | `cii.agents` | one planner only |
| `qf.v1` formulation and filter mapping | existing retrieval service | `cii.retrieval` | the M6 baseline runner calls retrieval without the agent |
| Understanding record, interpretation notes | existing agent state | `AgentState` (one additive optional field) | I §3 |
| Context frame | future conversation-context component reading `query_run` | `cii.agents` (`context.py`), invoked from `ingress` | `cii.agents` is the sole writer of `query_run`; no new table |

### 11.2 Limits preserved

| Limit | Today | With this proposal |
|---|---|---|
| Graph nodes (`GraphNode`, E §3.10 CHECK) | 7 | 7 |
| Node executions: refusal / normal / with repair | 3 / 7 / 9 | 3 / 7 / 9; clarification 3; early "unavailable" 5 (ingress, policy_gate, planner fast path, executor, finalize) |
| `recursion_limit` | 10 | 10 |
| Plan steps / executor dispatches | 6 / 8 | 6 / 8 |
| LLM calls on the normal path | planner 1 (+1 repair), synthesis 1 (+1 repair), optional policy classifier | identical; none added |
| `ingress` timeout | 1 s | 1 s; if understanding cannot finish, it degrades to today's behaviour (no annotations, no inheritance) and sets `degraded = true` in the understanding record (a dedicated code would be amendment `QU-A-10`) |
| Token budgets (I §10) | planner ≤ 400 output | unchanged; the planner prompt gains a compact block of resolved entities and sub-questions, counted in the existing budget |
| Selected issuers / industry scope | 5 / 12 | 5 / 12 |
| Loop detection (I §9) | digests of node inputs | the understanding record is part of the digest input |

The time and token effects are stated as constraints to be measured at M8, not as results.

### 11.3 Failure handling

| Failure | Behaviour |
|---|---|
| lexicon file missing or invalid at start-up | process refuses to start (configuration validation), like other versioned configs |
| catalogue lookup error in `ingress` | no issuer resolution; scope falls back to the session selection (today's behaviour); `degraded = true` in the understanding record |
| understanding exceeds its time slice | degrade as in §11.2 |
| ambiguity record present | policy gate applies `CLARIFICATION_POLICY.md`; never guessed downstream |
| plan uses a value outside the resolved sets | plan validation error → the existing single repair → deterministic fallback (I §4.3) |

## 12. Proposed contracts

Normative only if approved. Names marked **[E]** exist today without specified fields (QU-G-01).

```python
class ProtectedSpan(ContractModel):
    start: int; end: int
    kind: Literal["accession", "cik", "number", "period", "form", "metric_term", "issuer_alias",
                  "ticker", "chemical_term", "quoted"]

class Annotation(ContractModel):                       # N3
    start: int; end: int; original: str; replacement: str
    kind: Literal["spelling", "abbreviation", "synonym"]
    vocabulary: str                                    # '{lexicon_id}@{version}'
    rule_id: str; accepted: bool

class InputCheck(ContractModel):                       # [E] name, proposed shape
    normalized_text: str                               # N1
    pii_findings: list[str]; injection_signals: list[str]
    protected_spans: list[ProtectedSpan] = []          # N2

class IssuerCandidate(ContractModel):
    issuer: IssuerRef
    match_class: Literal["exact_id", "exact_alias", "exact_ticker_current", "derived_short_name",
                         "ticker_former", "fuzzy"]
    score: float = Field(ge=0, le=1)
    in_session_selection: bool; research_readiness: Literal["indexed", "facts_only", "metadata_only"]
    selectable: bool; related_issuer_ids: list[UUID] = []      # confirmed co-registrant / subsidiary links

class IssuerMention(ContractModel):                    # [E] name, proposed shape
    start: int; end: int; surface: str
    candidates: list[IssuerCandidate]                  # ordered; empty when nothing matched

class MetricResolution(ContractModel):
    start: int; end: int; surface: str
    outcome: Literal["metric", "concept_group", "family", "non_equivalent", "unsupported"]
    metric_ids: list[str] = []; concept_group: str | None = None
    lexicon_entry: str; rule_id: str

class SubQuestion(ContractModel):
    sq_id: str = Field(pattern=r"^q[1-4]$")
    facet: str; intent: Intent
    issuer_ids: list[UUID]; metric_ids: list[str] = []; concept_groups: list[str] = []
    time_scope: TimeScope; topic_text: str = Field(max_length=300)
    depends_on: list[str] = []; status: Literal["planned", "deferred", "unavailable"] = "planned"

class Ambiguity(ContractModel):
    slot: Literal["issuer", "metric", "period", "reference", "facet"]
    surface: str; options: list[dict[str, JsonScalar]] = Field(max_length=4); rule_id: str

class UnavailableItem(ContractModel):
    slot: Literal["issuer", "metric", "period", "source", "capability"]
    surface: str; reason_code: str; alternative: str | None = None

class InterpretationNote(ContractModel):
    slot: Literal["issuer", "metric", "period", "scope", "context", "spelling", "decomposition"]
    text: str = Field(max_length=200); rule_id: str

class QuestionUnderstanding(ContractModel):
    schema_version: Literal["qu.v1"]
    annotations: list[Annotation]; normalized_query: str            # N3, N4
    intent_candidates: list[Intent]; facets: list[str]; signal_rule_ids: list[str]
    issuer_mentions: list[IssuerMention]; resolved_issuer_ids: list[UUID]
    metrics: list[MetricResolution]; time_scope: TimeScope | None
    subquestions: list[SubQuestion] = Field(max_length=4)
    inherited_slots: list[str] = []; context_turn_ref: UUID | None = None
    ambiguities: list[Ambiguity]; unavailable: list[UnavailableItem]; interpretation: list[InterpretationNote]
    lexicon_versions: dict[str, str]; degraded: bool = False
```

Proposed additive fields on existing contracts (each an **[A]** item: `QU-A-02`, `QU-A-03` in mapping §5): `AgentState.understanding: QuestionUnderstanding | None`; `AnswerEnvelope.interpretation: list[InterpretationNote]` and `AnswerEnvelope.clarification` (shape in `CLARIFICATION_POLICY.md` §5). All are optional, which F §7 classifies as a minor contract bump.

## 13. Security

| Threat (K §3) | Effect of this proposal |
|---|---|
| T-02 crafted query selects out-of-scope issuers or injects filter values | strengthened: every filter value is a member of a resolved, validated set (§10.3); a typed accession must exist in the registry and belong to a scope issuer |
| T-03 direct prompt injection | unchanged order: injection signals are computed on N1 before understanding; the understanding record contains identifiers, enum values and short lexicon strings, not free user text, so it cannot carry instructions into the planner prompt |
| T-06 hallucinated numbers, URLs, citations | unchanged; numbers in the question are protected spans and are never used as evidence |
| T-07 investment advice | unchanged rules; the forward-looking facet is separated from advice by explicit signals (taxonomy §3.5) |
| T-14 / T-17 personal data and secrets in traces and logs | understanding output is derived from N1 after PII masking; annotations store vocabulary entries, not raw surrounding text |
| new: lexicon poisoning | lexicons are versioned repository files, loaded with their SHA-256, reviewed like prompts; no runtime editing |
| new: cross-session context leakage | `CONVERSATION_CONTEXT_DESIGN.md` §6 |

## 14. Observability

Proposed additions to the `node.ingress`, `node.policy_gate` and `node.planner` span attributes (`specs/trace_schema.v1.0.yaml` is sealed, so this is an **[A]** item, `QU-A-08`): facet list, counts of annotations by kind, issuer mention count and match classes, ambiguity slots, unavailable reason codes, inherited slots, sub-question count and deferred count, lexicon versions, `degraded`. All are identifiers, counts and enum values; none is user text, so the `ids_only` content policy (L §7.1) is sufficient.

## 15. Not in scope of this proposal

* Any application code, LangGraph node, database table, Qdrant change, live call or credential.
* A general spell checker, a query-rewriting model, a reranker (D-18 stays open) or learned intent classifiers.
* Scenario arithmetic (QU-G-15), non-SEC sources (D-12), filing-level XBRL (D-21).
* Resolution of the Qdrant payload conflict (AMB-08) or of D-28.
