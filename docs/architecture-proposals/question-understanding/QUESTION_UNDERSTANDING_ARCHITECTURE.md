# Question Understanding and Context Resolution — Architecture Proposal

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented, not part of the sealed architecture package. Nothing here amends `architecture-design/v0.9.3/`; every change that the sealed package would need is listed as a *required amendment* in `MILESTONE_AND_IMPLEMENTATION_MAPPING.md` §5 and waits for the owner decisions in §6 of that document.
**Date:** 2026-11-23 · **Branch:** `feat/question-understanding-architecture` (from the PR #4 branch `feat/d39-qdrant-cloud-retrieval-decision` at `47e7658`)
**Reference convention:** `F §4.7` means section 4.7 of `architecture-design/v0.9.3/F_MODULES_AND_CONTRACTS.md`; the same letter convention applies to E, G, H, I, J, K, L, N, O and to `conventions §n` (`00_CONVENTIONS_AND_GLOSSARY.md`). `ADR-0011` is `architecture-design/v0.9.3/B_ADRS/ADR-0011-agent-orchestration.md`; the Qdrant decision of PR #4 is always written `docs/decisions/ADR-0004` to keep it apart from the sealed `B_ADRS/ADR-0004`.
**Labels:** **[E]** existing in the sealed package or on the PR #4 branch (verified by reading it) · **[N]** new in this proposal · **[A]** requires an amendment of a sealed document.

**Companion documents** (same directory): `INTENT_AND_ENTITY_TAXONOMY.md` (taxonomy and resolution rules), `CONVERSATION_CONTEXT_DESIGN.md`, `CLARIFICATION_POLICY.md`, `ROBUSTNESS_EVALUATION_PLAN.md`, `MILESTONE_AND_IMPLEMENTATION_MAPPING.md`, `TRACEABILITY_MATRIX.md`.

**Revision 2** responds to the independent review of revision 1. The review findings and where each is resolved are listed in `TRACEABILITY_MATRIX.md` §5. The main changes in this document: spelling no longer uses edit distance for general or chemical vocabulary (§5.3); span precedence and CIK detection are corrected (§5.2); a ticker that collides with a term is an ambiguity, not a resolution (§5.2, §7); metric amounts are never served by a ratio or growth metric (§8); facet section expectations are no longer retrieval filters (§10.2); the identity invariant is structural in M6 (§10.4); feature flags and the evaluation mode are explicit and frozen (§11.3); no cross-turn state is read on the default path (§9).

---

## 1. Problem and outcome

The 80 core cases (`docs/evaluation/evaluation_dataset.json` v1.0.0) and the 20 supplemental cases (`docs/evaluation/forward_looking_extension.v1.0.0.json`) are clean, templated benchmark questions whose issuer scope comes from frozen bindings (L §3.2, errata ERR-03). They measure retrieval, calculation and synthesis. They do not measure whether CII understands a question an analyst actually types: misspelt, abbreviated, compound, ambiguous or dependent on the previous turn.

The outcome proposed here is a deterministic **question-understanding layer** that turns free text into a validated, structured request before any plan is made, and that never trades financial precision for convenience. It adds no graph node, no tool, no model call and no budget.

## 2. What already exists and is reused

Every row was verified against the cited section. A row marked *semantics completed* reuses the signature unchanged but needs an amendment for behaviour the sealed text leaves open.

| Capability | Where it exists today | How this proposal uses it |
|---|---|---|
| Input canonicalisation: Unicode NFKC, control characters removed, whitespace collapsed, ≤ 2,000 characters | I §4.2, K §7, `InputGuard.check` (F §2.9) | Layer N1 of §5, unchanged |
| PII masking and injection signals | I §4.2, K §5 layer 1, K §7 | unchanged; computed before any understanding step. Masking applies to the stored and traced copies (`query_text_redacted`, logs, traces), not to the in-memory `AgentState.user_text` (K §7) |
| Issuer mention matching | `CatalogueQuery.resolve_mentions(text, within)` — "deterministic alias matching" (F §2.1); `issuer_alias.normalized_name` and its normalisation rule (E §3.3, G §4.2) | the single entry point for issuer resolution; *semantics completed* — result shape and the meaning of `within` (§7, `QU-A-17`) |
| Canonical identifiers and their regexes | conventions §2.1 (CIK, accession, ticker, document name), F §4.1 | protected-span patterns of §5.2 |
| Intent and policy vocabulary | `Intent` (7 values), `PolicyDecision` (6 values), `RunStatus` incl. `needs_clarification` (conventions §3.6; DDL CHECKs in E §3.10) | level 1 of the taxonomy; **no value is added** |
| Policy gate: rules first, classifier only if inconclusive; `clarify` → `needs_clarification` | I §2, I §4.1, I §5, K §6, `ScopePolicy.decide` (F §2.9) | hosts the clarification decision (`CLARIFICATION_POLICY.md`); *semantics completed* through the unspecified `PolicyContext` (§12) |
| Planner: templates per intent, enumerated tools/metrics/CIKs, deterministic fast path, one repair, deterministic fallback | I §4.3, I §8 | hosts decomposition (§8); remains the only planner |
| Plan and period contracts | `Plan`, `PlanStep`, `TimeScope` (I §3), `PeriodSpec` (F §4.5), `PeriodResolver` (F §2.6, H §10.5) | targets of period resolution |
| Metric vocabulary and non-equivalences | `specs/metric_catalogue.v1.0.yaml` (17 metrics, `not_equivalent_to`), H §11.2, `MetricCatalogue` (F §2.6) | source of the metric lexicon (taxonomy §5) |
| Retrieval interface | `RetrievalRequest`, `RetrievalFilters` (F §4.7), `HybridRetriever.retrieve` (F §2.8), algorithm H §5, filters H §4.3 | target of query formulation (§10); unchanged |
| Budgets and limits | 7 nodes, `recursion_limit = 10`, longest path 9 (I §2); ≤ 6 plan steps, `max_tool_calls = 8`, one broadened retrieval `b1` (I §3, I §4.4, F §4.8); ≤ 5 selected issuers, 12 for industry research (D-35, D-37) | preserved exactly (§11.2) |
| Session persistence | `chat_session`, `query_run` (incl. the validated `plan`), `query_step`, `answer_evidence` (E §3.10); ADR-0011 decision 7 | the only store the context design reads (`CONVERSATION_CONTEXT_DESIGN.md`) |
| Evaluation governance | L §1–§3.4, E §3.13–§3.14, errata overlay v1.0.2 | constraints of `ROBUSTNESS_EVALUATION_PLAN.md`; **no guard, dataset, overlay or manifest is changed** |

## 3. Gaps found

| ID | Gap | Evidence |
|---|---|---|
| QU-G-01 | Six contracts are referenced by name but their fields are not specified anywhere in the package: `IssuerMention`, `InputCheck`, `PolicyContext`, `QueryFilters`, `ResearchRequest`, `RefusalInfo` | F §2.1, §2.9, §2.10, §4.8; I §3; only the names occur (verified by search) |
| QU-G-02 | Normalisation stops at NFKC / control characters / whitespace. No handling of spelling, abbreviations or domain terminology, and no notion of text that must never be altered | I §4.2, K §7 |
| QU-G-03 | The planner fast path relies on a "metric keyword table" that is not specified; `not_equivalent_to` is documentation only (excluded from `definition_hash`), so nothing prevents a non-equivalent term being routed to a catalogue metric | I §4.3, H §11.1 |
| QU-G-04 | `resolve_mentions` covers name aliases only. Tickers live in `issuer_ticker_observation` ("never a key", not unique); CIK and accession mentions, misspellings, co-registrants, subsidiaries, mentions outside the session selection and the meaning of the `within` argument are unspecified | F §2.1, E §3.3, conventions §2.1, G §4.9 |
| QU-G-05 | No specification of how free text becomes a `TimeScope`; `fiscal_quarter` cannot express Q4, `TTM` is reserved, and nothing says what the user is told | I §3, F §4.5, H §10.5, conventions §3.4 |
| QU-G-06 | `Intent` has seven coarse values; the analytical categories of the brief have no finer representation that could select an answer style or an expected section | conventions §3.6, I §4.3 |
| QU-G-07 | `Plan.intent` is a single value and no rule describes how a compound question is split, ordered or trimmed to the budget | I §3, I §4.3 |
| QU-G-08 | `clarify` exists with two example triggers only; no decision criteria, no options payload, no bound on repeated clarification | I §5 |
| QU-G-09 | A request CII cannot serve (unsupported metric, Q4, issuer not research-ready) is discovered only after planning and execution, by abstention | I §4.4, H §6 |
| QU-G-10 | "MVP treats each question independently (no conversational memory is sent to the model)" | I §11 |
| QU-G-11 | `RetrievalRequest.query_text` feeds both the dense and the lexical query; how it is derived from the user text is unspecified, and the retrieval freeze does not cover it | F §4.7, H §5, `specs/chunking_experiments.v1.0.yaml` `frozen_fields` |
| QU-G-12 | Of the planner's `hybrid_retrieve` arguments only the CIKs are checked semantically ("every CIK ∈ scope"); `section_codes`, `fiscal_years`, `form_families` and the free-text `query_text` are model-written and checked for shape only | I §4.3 |
| QU-G-13 | The benchmark suites contain no input variation of the kind listed in §1, and a new suite cannot be loaded into `evaluation_case` (ID pattern, sealed case set) | E §3.11, §3.14 (`EVAL_CASES_SEALED`) |
| QU-G-14 | The Qdrant development payload (`docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` §3, §5) has no `fiscal_year`, `form_family` or `section_code` field and a single `cik`; H §4.2 `payload.v1` has them. Period filters produced by this design are executable only under the H payload. Already raised as AMB-08 on the PR #5 branch — **not resolved here** | H §4.2 vs collection spec §3 |
| QU-G-15 | The owner-approved product boundary puts "transparent base/upside/downside operating scenarios using stated assumptions" in scope, but no tool computes a scenario and V6 rejects answer numbers that are neither in evidence nor in a calculation | `FORWARD_LOOKING_EVALUATION_RATIONALE.md` §1; F §5; H §8.2 |
| QU-G-16 | Identifier collisions: "D-39" names the single-box decision in the sealed register and the Qdrant decision in `docs/decisions/ADR-0004`; "ADR-0004" names two documents | `registers/UNRESOLVED_DECISIONS_REGISTER.md`, `docs/decisions/` |
| QU-G-17 | `financial_fact_lookup` exists as a tool, used by "what was reported revenue" style questions, but appears in **no** plan template, and `ComparisonRequest` accepts metric IDs only. A reported amount therefore cannot be planned, in particular not inside a comparison | F §5, F §4.5, I §4.3 |
| QU-G-18 | `TimeScope` cannot express a set of fiscal years or a report-period range, and `Plan.time_scope` is single-valued although steps may address different periods | I §3, F §4.7 |
| QU-G-19 | The executor has exactly one broadened retrieval per run (call ID `b1`, counted in the 8 dispatches), while the H §5 pseudo-code reads as one broadening per request | I §4.4, F §4.8, H §5 |
| QU-G-20 | The PII patterns (phone and card-like numbers) can match a 10-digit CIK or an accession number, so `query_text_redacted` may lose the identifier the user typed | K §7, `specs/trace_schema.v1.0.yaml` `redaction` |
| QU-G-21 | The supplemental suite is governed by the overlay v1.0.2 (`evaluation_track = supplemental_locked`), but the sealed L §1 and E §3.11 still name overlay 1.0.1 and have no supplemental track; the overlay v1.0.2 and the extension file are not entries of the root `SHA256SUMS.json` | L §1, E §3.11, `SHA256SUMS.json` |

QU-G-14, QU-G-15, QU-G-16, QU-G-20 and QU-G-21 are observations outside this workstream; they are recorded because the design depends on them or must avoid them. QU-G-15 was identified from the three cited sources, not from any evaluation case.

## 4. Design principles

1. **Deterministic first, and no new model call.** I §1 already says entity linking and scope rules are deterministic. Understanding follows that rule: lexicons, regular expressions and catalogue lookups. `ModelCallPurpose` (conventions §3.5) gains no value.
2. **Annotate, never rewrite.** The canonical user text is never replaced. Every interpretation is a recorded annotation with its source and rule, so each step can be audited and reversed.
3. **Closed vocabularies with recorded provenance.** A correction or expansion may only point to an entry of a versioned CII vocabulary, and every entry records where it came from (taxonomy §9). There is no general-language spell checker.
4. **Identity by validation.** An issuer, filing, metric, section code or period enters a tool request only as a canonical identifier that deterministic code looked up — never as text a model wrote (I §1 rule 4).
5. **No silent substitution.** A metric is never mapped to a different metric, an amount is never served by a ratio, a chemical name is never changed into another, and an issuer is never chosen among several plausible ones, without either a disclosed deterministic rule or a clarification.
6. **Every accepted interpretation is shown.** Anything that changed what is searched or calculated — a correction, an expansion, a default, an inherited slot, a non-name issuer match — produces an interpretation note.
7. **Ask only when the answer would differ.** Clarification is the exception (`CLARIFICATION_POLICY.md` §2).
8. **Benchmark neutrality is structural, not tested on held-out text.** The M6 baseline does not call the layer; evaluation runs use the mode the owner chooses (§11.3). No property of this design needs to be checked by inspecting a held-out or supplemental question.
9. **Existing limits are constraints, not parameters.**

## 5. Input normalisation

### 5.1 Layers

| Layer | Content | Producer | Stored |
|---|---|---|---|
| N0 raw | bytes as typed | UI | never logged raw (K §7); `query_sha256` only |
| N1 canonical **[E]** | NFKC, control characters removed, whitespace collapsed, length ≤ 2,000 | `InputGuard.check` | `AgentState.user_text` (in memory, unmasked); `query_text_redacted` after masking |
| N2 protected spans **[N]** | character ranges of N1 that no later step may alter (§5.2) | `InputGuard` for the static classes; `ingress` adds issuer and ticker spans from the `IssuerMention` offsets returned by `cii.catalogue` | in the understanding record (offsets and classes only) |
| N3 annotations **[N]** | corrections and expansions for unprotected tokens (§5.3–§5.4) | understanding component | in the understanding record |
| N4 normalised query **[N]** | N1 with the *accepted* annotations applied; a derived view used for matching and for retrieval formulation only | understanding component | derived; reproducible from N1 + N3; never persisted |

Quotes, citations and anything shown back as "you asked" use N1. N4 is never shown as the user's words.

Removal of zero-width and bidirectional control characters from user input is **[N]** (`QU-A-04`): the sealed text applies it to evidence (K §5 layer 2), not to queries. Without it a zero-width character inside a term defeats span detection.

### 5.2 Protected spans

All detectors run on N1. When spans overlap, **the longest span wins**; spans of equal extent are decided by the priority below. One case is deliberately *not* decided by priority: a token that is both an identity candidate (ticker) and a term (chemical, metric or abbreviation entry) is recorded with **both** classes and handled as a collision (taxonomy §4.4, rule IR-15).

| Priority | Class | Detection | Why it is protected |
|---|---|---|---|
| 1 | `accession` | conventions §2.1 regex `[0-9]{10}-[0-9]{2}-[0-9]{6}` | unique submission identifier; the prefix is the submitter, never parsed as an issuer |
| 2 | `form` | `10-K`, `10-Q`, `8-K`, `NT 10-K`, `/A` suffix, `Item 1A`-style references | filing vocabulary (H §1.2); must not be split into a number and a letter |
| 3 | `period` | fiscal and calendar period expressions (taxonomy §6), ISO and written dates; a bare four-digit token 1990–2099 with no currency symbol, unit, `%` or magnitude word next to it | period precision |
| 4 | `chemical_id` | CAS number pattern `[0-9]{2,7}-[0-9]{2}-[0-9]`; formula-like tokens (letters and digits such as `TiO2`, `H2SO4`) | substance identity |
| 5 | `cik` | 1–10 digits directly after the word `CIK`; or a bare 10-digit token **with a leading zero** | canonical identity. A bare 10-digit number without a leading zero is a `number`: it is far more likely an amount |
| 6 | `number` | digits with optional sign, separators, decimal part, `%`, currency symbol, magnitude word (thousand, million, billion, `bn`, `mm`, `k`) | a changed digit is a changed fact |
| 7 | `metric_term` | longest match against the protective metric list (§5.2.1), including unsupported and non-equivalent terms | prevents one metric being "corrected" into another |
| 8 | `issuer_alias`, `ticker` | offsets of the `IssuerMention`s returned by `resolve_mentions` (taxonomy §4.2) | company names are not dictionary words; **no alias or ticker data is held in `cii.guardrails`** |
| 9 | `chemical_term` | domain-lexicon entries (taxonomy §7) **and** any token with chemical morphology (§5.3) whether or not it is in the lexicon | chemical names differ by one character and mean different substances |
| 10 | `quoted` | text inside quotation marks | the user asked for exactly this string; a quoted token is never read as an issuer or ticker mention |

A bare `cik` token that matches no catalogued issuer is treated as a `number`; a `CIK`-introduced one that matches nothing is reported unavailable (taxonomy §8). Nothing is ever zero-padded into a CIK unless it follows the word `CIK`.

#### 5.2.1 Static vocabularies and module boundaries

`InputGuard` receives three static vocabularies as data at construction: the protective metric list, the domain lexicon and the curated spelling map. Its `check(text)` signature (F §2.9) does not change and `cii.guardrails` keeps its only dependency, `cii.platform` (F §1).

The **protective metric list** is generated mechanically from the sealed `specs/metric_catalogue.v1.0.yaml` (`name` and `not_equivalent_to` strings) and the group names of `specs/concept_groups.v1.0.yaml`. It only *protects* text; it resolves nothing. It can therefore exist at M6 without the metric lexicon of M7 and without decision D-19 (mapping §3). Resolution of a metric term to an outcome is the job of the metric lexicon in `cii.finance` (taxonomy §5).

Issuer names and tickers are dynamic catalogue data. They are never copied into `cii.guardrails`: `ingress` calls `resolve_mentions` and adds the returned offsets as spans.

### 5.3 Spelling

Edit distance is **not** used to correct general words, and **never** used on or toward chemical vocabulary.

| Token | Rule |
|---|---|
| Inside a protected span | never altered |
| **Chemical morphology** — ends in a suffix class that distinguishes substances (`-ane`, `-ene`, `-yne`, `-ylene`, `-ol`, `-ate`, `-ite`, `-ide`, `-ine`, `-one`, `-oxide`, `-amine`, `-amide`, `-yl`, `-ium`, `-ose`), or is formula-like, or is a domain-lexicon chemical entry | protected (class `chemical_term`). It receives no correction candidate of any kind and is never a source for issuer or metric fuzzy matching. An unknown chemical-looking token goes to retrieval exactly as typed |
| General word that is an exact key of the **curated spelling map** (`config/qu_spelling_map.v1.0.yaml`: explicit `misspelling → correct` pairs) | accepted, and disclosed in an interpretation note |
| Token near an issuer alias | candidate only; the issuer rules decide between disclose and ask (taxonomy §4.4) |
| Token near a metric term | candidate only; the metric rules decide between disclose and ask (taxonomy §5.3) |
| Anything else | left exactly as typed: dense retrieval tolerates it, and an uncorrected word is preferable to a wrong one |

The suffix list over-protects ordinary words ("rate", "line"). That is intended: the only effect of a false positive is that a token is not corrected.

A CI check on the curated map rejects any pair whose key or value is a chemical entry, has chemical morphology, or is a metric term, an issuer alias or a ticker. A chemical correction can exist only as an explicit pair approved by a domain reviewer in a separate, clearly named file; the default is **none**.

### 5.4 Abbreviations, terminology and grammar

* **Abbreviations** come from the domain lexicon (taxonomy §7). An unambiguous entry is expanded *additively*: the long form is recorded as an annotation and may be appended to the retrieval query; the short form stays. An entry with several senses is expanded only when exactly one sense is supported by another signal in the same question; otherwise it is left unexpanded. An abbreviation that is also a current ticker is a collision (rule IR-15), not an expansion.
* **Synonyms** that the architecture already treats as one concept — the surface forms of a concept group (H §10.4) — map to that concept. Terms the architecture declares non-equivalent never do (taxonomy §5.2).
* **Grammar and word order** are not normalised. Paraphrase robustness comes from intent signals that are sets of terms rather than sentence patterns (taxonomy §3), and from dense retrieval.
* **Case** is folded only in the matching copy.

### 5.5 What normalisation must never do

| Never | Guard |
|---|---|
| change a digit, sign, unit, percentage or date | `number` and `period` spans |
| turn one financial metric into another, or an amount into a ratio | `metric_term` span + taxonomy §5 |
| alter or pad an identifier | `cik`, `accession` spans |
| change a chemical name, formula or CAS number, by any mechanism | `chemical_id`, `chemical_term` spans; no edit distance (§5.3) |
| replace a company name with a similar company's name | `issuer_alias` span + taxonomy §4.4 |
| read a term as a company because it equals a ticker | collision rule IR-15 |
| expand an abbreviation that has more than one live sense | §5.4 |
| remove words because they look like instructions | the policy gate handles injection (K §5); normalisation deletes nothing |
| cut a protected span when shortening text | span-aware truncation (§10.2) |

## 6. Intent classification (summary)

Two levels, detailed in `INTENT_AND_ENTITY_TAXONOMY.md` §2–§3:

* **Level 1 — existing enums, unchanged.** `PolicyDecision` decides whether a question is answered at all; `Intent` selects the plan template. Out-of-domain and investment-advice requests are policy outcomes, not intents, exactly as today.
* **Level 2 — analytical facet [N].** A finer label that maps to exactly one level-1 intent **by a function** (taxonomy §3.1) and selects the answer style and the expected sections. Facets are not persisted in any enum column, so no CHECK constraint changes. A facet never grants a tool that the I §4.3 template of its intent does not allow.

Classification is rule-based: term sets per facet plus structural signals (number of issuers resolved, metric terms present, period expressions, comparison words). The result is a ranked candidate list with the rule IDs that fired. The existing planner LLM still chooses the intent from the *allowed* list (I §4.3); the candidates narrow that list and are the input of the deterministic fast path and fallback. The existing policy classifier (≤ 50 output tokens, I §10) keeps its single job.

## 7. Entity resolution (summary)

Detailed rules: taxonomy §4–§8. Common shape for every entity type:

```mermaid
flowchart LR
  T["mention in N1 text"] --> C["candidate generation<br/>exact, derived, fuzzy"]
  C --> V["validation against the canonical source<br/>catalogue, registry, metric catalogue, section codes"]
  V --> D{"how many plausible readings"}
  D -->|"one, exact name or identifier"| R["resolved"]
  D -->|"one, by rule, ticker or fuzzy"| RD["resolved and disclosed<br/>interpretation note"]
  D -->|"several, or a term collision"| Q["ambiguity record<br/>policy gate decides clarify"]
  D -->|"none, or not servable"| U["unavailable record<br/>with reason"]
```

Canonical sources: issuers → `cii.issuer` through `CatalogueQuery` (CIK is the identity; tickers and names are observations); filings → `FilingRegistry.get_filing` (F §2.4); metrics → `MetricCatalogue`; concept groups → `specs/concept_groups.v1.0.yaml`; section codes → H §1.2; periods → `PeriodResolver` (H §10.5).

`IssuerMention` (QU-G-01) is proposed in §12 with candidates, match class and score, so that the caller — not the catalogue — decides between resolve, disclose and clarify. `resolve_mentions(text, within)` keeps its signature. Proposed meaning of `within` (`QU-A-17`): the caller's current scope set; matching runs over the whole catalogue and each candidate reports whether it is a member (`in_within`). The catalogue stays unaware of sessions.

## 8. Multi-intent decomposition

### 8.1 Rule

A question is split into at most **four** sub-questions [N]. A sub-question is one (facet, issuer set, metric set or topic, period) tuple. Splitting is deterministic: by coordinated topics that belong to different facets, by metric requests, and by trailing explanation requests. Sub-questions carry `depends_on` references; an explanation sub-question depends on the sub-question whose result it explains.

The decomposer is **not a second planner**. It is the deterministic template-instantiation component that the planner node already has for its fast path and its fallback (I §4.3), given structured input instead of keywords. The planner still emits one `Plan` with one `intent` (I §3):

* The plan intent is the **primary** intent, chosen by a fixed precedence (taxonomy §3.4).
* A sub-question whose required tool is not allowed by the template of the primary intent is **deferred**: it is named in the answer's limitations and offered as a ready-made follow-up question. It is never dropped silently and never served by a different tool or metric.
* When the planner LLM is used, the sub-questions are given to it as an enumerated list. Each plan step declares the sub-question it serves in the existing `PlanStep.purpose` label (≤ 120 characters, "short declared label, not reasoning"), as the prefix `q{n}:`. Plan validation is extended (`QU-A-04`): the prefix must name an enumerated sub-question, and every planned sub-question must have at least one step. No field is added to `PlanStep`.

### 8.2 Budget arithmetic (limits unchanged)

| Limit | Value | Source |
|---|---|---|
| plan steps | ≤ 6 | I §3 `Plan.steps`, `PlanStep.step_id` |
| executor dispatches incl. retries and the broadened retrieval | ≤ 8 | I §4.4, F §4.8, E §3.10 CHECK |
| broadened retrievals per run | **1** (call ID `b1`) | I §4.4, F §4.8; QU-G-19 — the design assumes the stricter reading |
| metrics in one `compare_metrics` | ≤ 6; issuers 2–5 | F §4.5 `ComparisonRequest` |
| metrics per `financial_metric` template | ≤ 3 | I §4.3 |
| retrievals in a comparison | one per issuer, so attribution is unambiguous | H §4.3, H §5 |

Before planning, the decomposer counts the steps its sub-questions need. If the count exceeds 6 it applies these reductions in order, and stops as soon as the plan fits:

1. drop optional context retrievals (definitions, reconciliation context);
2. defer the last sub-questions in the user's order.

Revision 1 also merged per-issuer retrievals into one multi-issuer retrieval. That reduction is withdrawn: it would break the per-issuer attribution rule of H §4.3 for co-registrant filings and would change `per_issuer_min` behaviour, which is a frozen field of the retrieval freeze.

**No limit is raised.** A plan that needs all 6 steps leaves 2 dispatches for retries and for the single broadened retrieval.

**Planner output budget.** The planner may emit at most 400 output tokens (I §10). Because `query_text` is supplied by the executor (§10.3), a step needs only its tool, its enumerated arguments and the short `purpose` prefix. A six-step plan is then estimated at 250–350 tokens — an estimate only, because the endpoint's tokenizer and context length are measured at preflight, not assumed (I §3 `CapabilityFlags`); the real figure is measured on dev cases at M8. If the output is truncated, the existing path applies: one repair, then the deterministic fallback, which instantiates the plan from the same sub-questions. The plan for a compound question is therefore the same whether the model or the fallback produced it.

### 8.3 Worked example

> "Compare Dow and LyondellBasell's revenue, profitability and environmental liabilities, and explain the significant changes."

The example text comes from the brief for this workstream. The issuer names are illustrative mentions; this document asserts nothing about either company's catalogue status.

| Sub-question | Facet → intent | Resolution | Plan steps |
|---|---|---|---|
| SQ1 revenue | `metric_request` → `financial_metric` | "revenue" is a **reported amount**: concept group `revenue` (taxonomy §5.2). It is *not* served by a growth or margin metric. Period not stated → `latest_fy`, disclosed | `s1`, `s2` `financial_fact_lookup`, one per issuer — **only if amendment `QU-A-18` is approved** (QU-G-17) |
| SQ2 profitability | `financial_narrative` → `company_fact` | a **family word**: it names no metric, so none is computed (taxonomy §5.4). The answer says so and lists the supported metric names as follow-up offers | none of its own; covered by the MD&A retrievals of SQ4 |
| SQ3 environmental liabilities | `environmental_liabilities` → `risk_regulatory` | narrative. No section filter is applied, because the plan intent is `comparison` (§10.2); the expected sections are recorded for diagnostics | `s3`, `s4` `hybrid_retrieve`, one per issuer |
| SQ4 explain the significant changes | `financial_narrative` → `company_fact` | depends on SQ1; MD&A is the expected section | `s5`, `s6` `hybrid_retrieve`, one per issuer, `depends_on` the SQ1 steps |

Primary plan intent: `comparison` (two resolved issuers and a comparison word). Six steps, six dispatches, two in reserve.

Two things in this table are conditional and are shown rather than hidden:

* **Tools.** The `comparison` template allows `compare_metrics` and `hybrid_retrieve` only (I §4.3). `financial_fact_lookup` is in no template (QU-G-17). Until `QU-A-18` is approved, SQ1 is reported as *not plannable as a calculation*; the reported revenue figures can still be quoted from the retrieved MD&A text with citations, and the plan has four steps.
* **Profitability.** If the owner approves family membership under `QU-D-06`, SQ2 becomes one `compare_metrics` step with the approved metric IDs, disclosed by name. A later sub-question is then deferred to keep six steps.

The interpretation notes state the default period, that "profitability" named no specific metric, and, for each mention, the resolved issuer and CIK. If "Dow" matches two catalogued registrants that file jointly, the co-registrant rule of taxonomy §4.5 applies before any plan exists.

## 9. Context and clarification

* Clarification: `CLARIFICATION_POLICY.md`. It reuses `PolicyDecision.clarify` and `RunStatus.needs_clarification`. It is **stateless**: an option reply is an ordinary new question whose text already contains the chosen canonical form, sent through the unchanged `ResearchAppService.ask(session_id, text)`. No earlier run is read.
* Conversational context: `CONVERSATION_CONTEXT_DESIGN.md`. It inherits only validated structured slots from the same session's earlier runs, never text. It is the only part of this proposal that reads an earlier turn, and it is gated behind an owner decision and a flag because I §11 excludes conversational memory from the MVP.

## 10. Retrieval query formulation

### 10.1 Five separated artefacts

| # | Artefact | Content | Who writes it | May a model write it |
|---|---|---|---|---|
| 1 | Original query | N1 canonical text | user | — |
| 2 | Normalised query | N4 | deterministic annotations | no |
| 3 | Structured intent | policy decision, level-1 intent, facets, sub-questions | rules; the planner LLM chooses among enumerated intents | choice among enumerated values only |
| 4 | Entity and period filters | `issuer_ids`, `fiscal_years`, date ranges, `form_families`, `accessions`; `section_codes` only in the two cases of §10.2 | resolvers, then the executor | no — see §10.3 |
| 5 | Retrieval formulation | one `RetrievalRequest` per retrieval step: `query_text` + `RetrievalFilters` + k values | pure function `qf.v1` [N] | no |

### 10.2 Mapping to the existing interface

`RetrievalRequest` and `RetrievalFilters` (F §4.7) are used as they are.

| `RetrievalFilters` field | Derived from | Validation |
|---|---|---|
| `issuer_ids` (mandatory, H §4.3) | resolved issuers of the sub-question ∩ run scope | every ID exists in the catalogue, is research-ready (H §6 readiness) and is in scope; CIK → `issuer_id` by the executor (I §4.4) |
| `fiscal_years` | explicit fiscal years, incl. every year of a multi-year range (taxonomy §6.2) | integers; equal to the parser's output |
| `filing_date_from/to` | only expressions that are about **filing** dates ("filed since …"); the session date filter | dates from the parser or the session, never from a model |
| `report_period_from/to` | `as of` dates and `PeriodResolver` output for the scope issuer | — |
| `form_families` | form mentions | `FormFamily` enum |
| `section_codes` | **only** (a) the sealed `risk_regulatory` template hints of I §4.3, when that is the plan intent, as today; (b) an item the user named explicitly | members of the H §1.2 code set; see the rules below |
| `accessions` | an accession typed by the user, after `FilingRegistry.get_filing` confirms it exists and is linked to a scope issuer; or the result of `filing_registry_lookup` | never produced by a model |
| `include_amendments`, `content_types` | session `QueryFilters` | enum |

**Facet section expectations are not filters.** Revision 1 passed the expected sections of every facet as `section_codes`. `RetrievalFilters` map one-to-one onto Qdrant `must` conditions (H §4.3), so that would have silently excluded every chunk outside the list — including `EX13.*` exhibits that carry MD&A and financial statements incorporated by reference, and every `*.UNSECTIONED` chunk of a filing whose sectioning had low confidence — with only one broadened retrieval per run to recover (QU-G-19). In revision 2 the expected sections of a facet (taxonomy §3.3) are recorded in the understanding record and used for diagnostics only: the trace shows whether the evidence came from an expected section. They do not restrict retrieval.

When a section filter *is* applied (cases a and b), it is widened deterministically so that it cannot hide equivalent content: `10K.ITEM_7` adds `EX13.MDA`; `10K.ITEM_8` adds `EX13.FINANCIAL_STATEMENTS` and `EX13.NOTES`; any 10-K code adds `10K.UNSECTIONED` and `EX13.BODY`; any 10-Q code adds `10Q.UNSECTIONED`. Applying this widening to the sealed `risk_regulatory` hints is an amendment (`QU-A-04`) and changes agent retrieval; it is made on dev cases only and is covered by the agent freeze.

Whether expected sections should ever become filters for other facets is an experiment for dev cases, not a default (mapping §6, `QU-D-09`).

**`query_text` (`qf.v1`)** for one retrieval step is built from, in order: the sub-question's own words from N4; the canonical name of an **inherited** issuer or period (a follow-up such as "what about environmental liabilities?" carries no issuer words of its own); and, only when `query_expansion_enabled` is on, the additive expansions of unambiguous abbreviations. A **defaulted** slot adds no words: the default acts through the filters and is disclosed in a note.

The result is limited to the contract maximum of 1,000 characters (F §4.7), not to the 300-character limit that applies to planner-written text (I §4.3). If shortening is needed, whole trailing tokens are removed and a protected span is never cut. No prefix is added for the E5 model: the collection specification states that Qdrant Cloud Inference adds `query: ` itself (`qdrant-dev-collection-spec.v1.0.1.md` §6).

The contract has a single `query_text` for both retrievers (H §5, QU-G-11). A separate optional `lexical_query_text` would be an additive contract change and is listed as an option, not assumed (mapping §5, `QU-A-07`).

### 10.3 No bypass of deterministic validation

1. The planner continues to receive enumerated choices (I §4.3). Its `hybrid_retrieve` arguments are treated as a *selection* among values the resolvers already produced: the plan validator rejects any `issuer_cik`, `fiscal_year`, `section_code` or `form_family` that is not in the understanding record's resolved sets (extends the semantic checks of I §4.3; closes QU-G-12).
2. The planner's free-text `query_text` is replaced by the `qf.v1` output at dispatch for every step whose `purpose` names a sub-question; otherwise it is kept, length-checked and passed through the same protected-span check so that it cannot introduce an identifier the user did not type.
3. Accession numbers, CIKs, URLs and UUIDs are never accepted from model output anywhere (already true for citations, H §8.1).
4. Issuer scoping stays mandatory: an understanding failure can produce a clarification or an abstention, never an unscoped retrieval (H §4.3).

### 10.4 Benchmark neutrality and freezes

* **M6 is unaffected by construction.** The M6 retrieval experiments and the prompting baseline (L §3.1–§3.2) run a fixed non-agent pipeline. The baseline runner does **not** call `qf.v1` or the understanding component; it passes the bound question text as today. No invariant has to hold for the frozen baseline query to stay what it is.
* **Identity property.** `qf.v1` satisfies: with no accepted annotation, no inherited slot and expansion off, `query_text` equals the N1 text for any N1 of at most 1,000 characters. This is a property of a pure function. It is proven by property tests on generated text and on the 16 dev questions (`QF-U-01`). It is **never** checked by running held-out or supplemental text.
* **Expansion** changes query text, so `query_expansion_enabled` is off unless a freeze records it together with the lexicon hashes (`QU-A-09`).
* **Agent runs** use `qf.v1` only in the understanding mode chosen for evaluation (§11.3). In the recommended mode the agent evaluation of L §3.3 behaves exactly as the sealed design describes.

## 11. LangGraph integration

### 11.1 Placement — no new node, planner or guardrail system

```mermaid
flowchart TD
  subgraph ING["ingress - existing node, deterministic, 1 s"]
    A1["N1 canonicalise, PII, injection signals<br/>InputGuard - existing"] --> A2["N2 static protected spans<br/>InputGuard - extended"]
    A2 --> A4["issuer mentions and their spans<br/>CatalogueQuery.resolve_mentions - existing"]
    A4 --> A3["N3 annotations, facets, periods, metrics<br/>understanding component - new, pure"]
    A3 --> A5["context frame applied<br/>context resolver - new, flagged, off by default"]
  end
  subgraph POL["policy_gate - existing node"]
    B1["refusal rules, optional classifier - existing"] --> B2["answer, disclose, clarify or unavailable<br/>ScopePolicy rules - extended"]
  end
  subgraph PLN["planner - existing node"]
    C1["fast path, LLM plan, repair, fallback - existing"] --> C2["plan validation against resolved sets<br/>and sub-question coverage - extended"]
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
| Canonicalisation, static protected spans, curated spelling map | existing guardrails (`InputGuard`) | `cii.guardrails` | already owns "normalized text"; depends on `cii.platform` only |
| Refuse / clarify / allow decision and its templates | existing guardrails (`ScopePolicy`) | `cii.guardrails` | the decision already exists; everything it needs arrives as data in `PolicyContext` |
| Issuer candidates, issuer and ticker spans | existing catalogue read side | `cii.catalogue` | sole owner of issuer identity; no second alias store anywhere |
| Metric lexicon | next to the metric catalogue | `cii.finance` | a CI check keeps lexicon and catalogue consistent |
| Text → `TimeScope`, facets, decomposition, understanding record | new pure sub-package called by `ingress` and `planner` | `cii.agents` (`understanding/`) | `TimeScope` and `Plan` are agent contracts; no new module in the module map |
| Plan templates, fast path, fallback, plan validation | existing planner | `cii.agents` | one planner only |
| `qf.v1` formulation and filter mapping | existing retrieval service, called by the executor | `cii.retrieval` | a pure function of structured input; it does not import `cii.agents` |
| Understanding record, interpretation notes | existing agent state | `AgentState` (one additive optional field) | I §3 |
| Context frame | conversation-context component reading `query_run` | `cii.agents` (`context.py`), invoked from `ingress` | `cii.agents` is the sole writer of `query_run`; no new table |

### 11.2 Limits preserved

| Limit | Today | With this proposal |
|---|---|---|
| Graph nodes (`GraphNode`, E §3.10 CHECK) | 7 | 7 |
| Node executions: refusal / normal / with repair | 3 / 7 / 9 | 3 / 7 / 9; clarification 3; early "unavailable" 5 (ingress, policy_gate, planner fast path, executor, finalize) |
| `recursion_limit` | 10 | 10 |
| Plan steps / executor dispatches / broadened retrievals | 6 / 8 / 1 | 6 / 8 / 1 |
| LLM calls on the normal path | planner 1 (+1 repair), synthesis 1 (+1 repair), optional policy classifier | identical; none added. A clarification or early-unavailable run makes no model call **when the rules decide** — the optional policy classifier may still run when the domain rules are inconclusive, exactly as on the refusal path (N §5 RES-13) |
| `ingress` timeout | 1 s | 1 s; degradation rule in §11.3 |
| Token budgets (I §10) | planner ≤ 400 output | unchanged; estimate in §8.2 |
| Selected issuers / industry scope | 5 / 12 | 5 / 12 |
| Loop detection (I §9) | digests of node inputs | the understanding record is part of the digest input |

The time and token effects are stated as constraints to be measured at M8 on dev cases, not as results.

### 11.3 Feature flags, evaluation mode and degradation

| Setting | Values | Default | Effect |
|---|---|---|---|
| `understanding_mode` | `off`, `annotate_only`, `active` | `active` for `origin = 'ui'` and `'cli'` | `off`: today's behaviour. `annotate_only`: the understanding record is computed and traced, but it raises no clarification and no early-unavailable outcome, changes no scope, period, metric or filter, and `qf.v1` is not applied. `active`: this proposal |
| `eval_understanding_mode` | `annotate_only`, `active` | **`annotate_only`** (owner decision `QU-D-15`) | the mode used by runs with `origin = 'eval'`, i.e. the guarded evaluation runs of L §3.3 |
| `context_resolution_enabled` | `true`, `false` | `false` | the context resolver is invoked only when `true` **and** the run has a `session_id` and `origin ≠ 'eval'`. Evaluation runs never read or contribute a frame, whatever the flag |
| `query_expansion_enabled` | `true`, `false` | `false` | abbreviation expansion in `qf.v1` (§10.2) |

Rules:

1. All four values, the lexicon hashes, the spelling-map hash and the `qf` version are part of the understanding configuration. Proposed amendment `QU-A-09`: this configuration is included in the agent freeze's `frozen_config`, so the existing database comparison of a run's frozen fields with the freeze (E §3.14) covers it. Every run records the values it used.
2. **Why `annotate_only` is the recommended evaluation mode.** With it, the agent evaluated on the 80 cases under the agent freeze is the agent the sealed L §3.3 describes, compared with the frozen baseline on the same terms. Benchmark neutrality then holds by construction and needs no check on held-out text. The active layer is measured by the robustness suite. Choosing `active` instead is legitimate, but it makes the understanding layer part of the capstone measurement; the consequences are set out in `ROBUSTNESS_EVALUATION_PLAN.md` §7.3.
3. **Degradation.** If the understanding step fails or exceeds its time slice, a UI run proceeds as `understanding_mode = off` and records `degraded = true`. In an evaluation run a degraded step is recorded and reported with the case; in `annotate_only` mode it cannot change the outcome, so a frozen run stays reproducible. In `active` evaluation mode a degraded case is reported as an operational failure of that case, never silently scored as if the layer had run.
4. The resolver for conversational context is built **before** the agent freeze or not at all for the MVP (mapping §4, WP-M8b). No code is added to the graph after the freeze.

### 11.4 Failure handling

| Failure | Behaviour |
|---|---|
| lexicon or spelling-map file missing or invalid at start-up | process refuses to start (configuration validation), like other versioned configs |
| catalogue lookup error in `ingress` | no issuer resolution; scope falls back to the session selection (today's behaviour); `degraded = true` |
| understanding exceeds its time slice | §11.3 rule 3 |
| ambiguity record present | policy gate applies `CLARIFICATION_POLICY.md`; never guessed downstream |
| plan uses a value outside the resolved sets, or leaves a planned sub-question without a step | plan validation error → the existing single repair → deterministic fallback (I §4.3) |

## 12. Proposed contracts

Normative only if approved. Names marked **[E]** exist today without specified fields (QU-G-01). New models are additive, which F §7 classifies as a minor contract bump; they can be added after the first contracts snapshot without breaking it.

```python
class ProtectedSpan(ContractModel):
    start: int; end: int
    kinds: list[Literal["accession", "form", "period", "chemical_id", "cik", "number", "metric_term",
                        "issuer_alias", "ticker", "chemical_term", "quoted"]] = Field(min_length=1)
    # more than one kind only for a ticker / term collision (rule IR-15)

class Annotation(ContractModel):                       # N3
    start: int; end: int; replacement: str             # replacement is a vocabulary entry, never user text
    kind: Literal["spelling_map", "abbreviation", "synonym"]
    vocabulary: str                                    # '{lexicon_id}@{version}'
    rule_id: str; accepted: bool

class InputCheck(ContractModel):                       # [E] name, proposed shape
    normalized_text: str                               # N1
    pii_findings: list[str]; injection_signals: list[str]
    protected_spans: list[ProtectedSpan] = []          # static classes of N2

class IssuerCandidate(ContractModel):
    issuer: IssuerRef
    match_class: Literal["exact_id", "exact_alias", "exact_ticker_current", "derived_short_name",
                         "ticker_former", "fuzzy"]
    score: float = Field(ge=0, le=1)
    in_within: bool                                    # member of the caller's `within` set
    research_readiness: Literal["indexed", "facts_only", "metadata_only"]
    selectable: bool; related_issuer_ids: list[UUID] = []      # confirmed co-registrant / subsidiary links

class IssuerMention(ContractModel):                    # [E] name, proposed shape
    start: int; end: int
    candidates: list[IssuerCandidate]                  # ordered; empty when nothing matched

class MetricResolution(ContractModel):
    start: int; end: int
    outcome: Literal["metric", "concept_group", "family", "non_equivalent", "unsupported"]
    metric_ids: list[str] = []; concept_group: str | None = None
    lexicon_entry: str; rule_id: str

class SubQuestion(ContractModel):
    sq_id: str = Field(pattern=r"^q[1-4]$")
    facet: str; intent: Intent
    issuer_ids: list[UUID]; metric_ids: list[str] = []; concept_groups: list[str] = []
    time_scope: TimeScope; fiscal_years: list[int] = []
    span_start: int; span_end: int                     # the sub-question's words, as offsets into N1
    depends_on: list[str] = []; status: Literal["planned", "deferred", "unavailable"] = "planned"

class Ambiguity(ContractModel):
    slot: Literal["issuer", "reference", "metric", "period"]
    start: int; end: int; options: list[dict[str, JsonScalar]] = Field(max_length=4); rule_id: str

class UnavailableItem(ContractModel):
    slot: Literal["issuer", "metric", "period", "source", "capability"]
    start: int; end: int; reason_code: str; alternative: str | None = None

class InterpretationNote(ContractModel):
    slot: Literal["issuer", "metric", "period", "scope", "context", "spelling", "decomposition"]
    text: str = Field(max_length=200); rule_id: str    # built by code from canonical names and the template of rule_id

class QuestionUnderstanding(ContractModel):
    schema_version: Literal["qu.v1"]
    mode: Literal["annotate_only", "active"]; reference_date: date    # request date, for deictic periods (taxonomy §6)
    annotations: list[Annotation]
    intent_candidates: list[Intent]; facets: list[str]; signal_rule_ids: list[str]
    issuer_mentions: list[IssuerMention]; resolved_issuer_ids: list[UUID]
    metrics: list[MetricResolution]; time_scope: TimeScope | None
    subquestions: list[SubQuestion] = Field(max_length=4)
    inherited_slots: list[str] = []; context_turn_ref: UUID | None = None
    ambiguities: list[Ambiguity]; unavailable: list[UnavailableItem]; interpretation: list[InterpretationNote]
    config: dict[str, str]                             # lexicon hashes, spelling-map hash, qf version, flag values
    degraded: bool = False
```

**The record holds no user text.** Mentions, sub-questions, ambiguities and unavailable items refer to the question by **offsets into N1**; replacements and notes are built from vocabulary entries and canonical names. N1 itself stays where it is today (`AgentState.user_text`, in memory). N4 and any text handed to `qf.v1` are derived at use and not stored. Revision 1 carried `surface`, `original`, `topic_text` and `normalized_query` strings and at the same time claimed the record contained no user text; that claim was wrong and the fields are removed.

`PolicyContext` **[E]** (unspecified today) must carry, as data, everything `ScopePolicy` needs for the decision of `CLARIFICATION_POLICY.md` §3: the `QuestionUnderstanding`, the run scope and the understanding mode. `ScopePolicy` reads no store.

Proposed additive fields on existing contracts (each an **[A]** item: `QU-A-02`, `QU-A-03` in mapping §5): `AgentState.understanding: QuestionUnderstanding | None`; `AnswerEnvelope.interpretation: list[InterpretationNote]`, `AnswerEnvelope.clarification` and `AnswerEnvelope.follow_ups` (shapes in `CLARIFICATION_POLICY.md` §5). All are optional.

## 13. Security

| Threat (K §3) | Effect of this proposal |
|---|---|
| T-02 crafted query selects out-of-scope issuers or injects filter values | every filter value is a member of a resolved, validated set (§10.3); a typed accession must exist in the registry and belong to a scope issuer. **Trade-off, not a strengthening:** if the owner approves mention-derived scope (`QU-D-04` option b), the control "run scope ⊆ session selection" (ADR-0011 decision 9) is relaxed to "run scope ⊆ research-ready catalogue issuers that the user selected or named" |
| T-03 direct prompt injection | unchanged order: injection signals are computed on N1 before understanding. The planner prompt already contains the user question (I §4.3); the block this proposal adds contains identifiers and enum values only (§12), so it adds no new channel for instructions |
| T-06 hallucinated numbers, URLs, citations | unchanged; numbers in the question are protected spans and are never used as evidence |
| T-07 investment advice | unchanged rules; the forward-looking facet is separated from advice by explicit signals (taxonomy §3.5) |
| T-14 / T-17 personal data and secrets in traces and logs | the understanding record holds offsets, identifiers and vocabulary entries, no user text (§12); trace attributes are identifiers and counts (§14). N1 is unmasked in memory exactly as today and is not copied into the record. Persisting the record (`QU-D-08` option B) therefore stores no text; clarification options and follow-up offers, which do contain question text, are returned to the user and never persisted or traced (`CLARIFICATION_POLICY.md` §5) |
| new: lexicon poisoning | lexicons and the spelling map are versioned repository files, loaded with their SHA-256, reviewed like prompts; no runtime editing; provenance recorded per entry |
| new: cross-session context leakage | `CONVERSATION_CONTEXT_DESIGN.md` §6 |
| new: a clarification reply as an identifier channel | a reply is plain question text that passes through the whole pipeline again; no identifier is accepted from the client outside that text (`CLARIFICATION_POLICY.md` §5) |

## 14. Observability

Proposed additions to the `node.ingress`, `node.policy_gate` and `node.planner` span attributes (`specs/trace_schema.v1.0.yaml` is sealed, so this is an **[A]** item, `QU-A-08`): understanding mode, facet list, counts of annotations by kind, issuer mention count and match classes, collision count, ambiguity slots, unavailable reason codes, inherited slots, sub-question count and deferred count, whether evidence came from an expected section, configuration hashes, `degraded`. All are identifiers, counts and enum values; none is user text, so the `ids_only` content policy (L §7.1) is sufficient.

## 15. Not in scope of this proposal

* Any application code, LangGraph node, database table, Qdrant change, live call or credential.
* A general spell checker, a query-rewriting model, a reranker (D-18 stays open) or learned intent classifiers.
* A scenario-calculation capability (QU-G-15) — the layer does not block scenario questions; the capability is an owner decision (`QU-D-18`). Non-SEC sources (D-12), filing-level XBRL (D-21).
* Resolution of the Qdrant payload conflict (AMB-08) or of D-28.
* Any change to an evaluation dataset, overlay, manifest, hash or database guard.
