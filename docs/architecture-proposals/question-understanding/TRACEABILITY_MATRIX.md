# Traceability Matrix

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented.
**Reference convention:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header). Document abbreviations used below: **ARCH** = `QUESTION_UNDERSTANDING_ARCHITECTURE.md`, **TAX** = `INTENT_AND_ENTITY_TAXONOMY.md`, **CTX** = `CONVERSATION_CONTEXT_DESIGN.md`, **CLR** = `CLARIFICATION_POLICY.md`, **EVAL** = `ROBUSTNESS_EVALUATION_PLAN.md`, **MAP** = `MILESTONE_AND_IMPLEMENTATION_MAPPING.md`.

Columns: *Reused* = existing architecture the design builds on, with its section; *Gap* = identifier in ARCH §3; *Amend.* = amendment in MAP §5; *Decision* = MAP §6; *Package* = MAP §4; *Verification* = MAP §7 test IDs and EVAL categories, invariants and properties.

**Revision 2** adds §5, which maps every finding of the independent review to the place where it is resolved, and updates §1–§4 to the revised design.

---

## 1. Requirements from the brief → design → verification

### 1.1 Input normalisation

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-01 | Handle spelling errors | ARCH §5.3 (curated map; candidates for issuers and metrics only) | — | QU-G-02 | QU-A-01 | — | WP-M6 | QU-U-03; EVAL `TYP` |
| QU-R-02 | Handle grammar variations | ARCH §5.4; TAX §3.2 (term-set signals) | dense retrieval, H §5 | QU-G-02 | — | — | WP-M6 / M8a | EVAL `PAR`, `ELB`; semantic consistency |
| QU-R-03 | Unicode normalisation and whitespace | ARCH §5.1 layer N1 | I §4.2, K §7, `InputGuard` (F §2.9) | — | QU-A-04 (zero-width characters) | — | existing | existing GR-U tests |
| QU-R-04 | Common abbreviations | ARCH §5.4; TAX §7 | — | QU-G-02 | QU-A-14 | QU-D-09 | WP-M6 | QU-U-04; EVAL `ABB` |
| QU-R-05 | Chemical industry terminology | TAX §7 | `BusinessCategory` (conventions §3.1) for context only | QU-G-02 | QU-A-14 | QU-D-16 | WP-M6 | QU-U-04, QU-U-10; EVAL `ABB`, `TYP` |
| QU-R-06 | Financial vocabulary | TAX §5 | metric catalogue, concept groups (H §10.4, §11.2) | QU-G-03 | QU-A-14 | QU-D-06 | WP-M7 | QU-U-07, QU-U-08 |
| QU-R-07 | Protect company names | ARCH §5.2 `issuer_alias` | `issuer_alias.normalized_name` (E §3.3, G §4.2) | QU-G-02 | QU-A-01 | — | WP-M2 / M8a | QU-U-01, QU-U-02; RB-G4 |
| QU-R-08 | Protect tickers | ARCH §5.2 `ticker`; TAX §4.2, IR-15 | `issuer_ticker_observation`, ticker regex (conventions §2.1) | QU-G-04 | QU-A-01 | QU-D-20 | WP-M2 / M8a | QU-U-06, QU-U-11 |
| QU-R-09 | Protect CIKs and accession numbers | ARCH §5.2; TAX §8 | conventions §2.1 regexes; F §4.1 | QU-G-20 (observation) | QU-A-01 | — | WP-M6 | QU-U-01, QF-U-02; RB-G4 |
| QU-R-10 | Protect chemical names | ARCH §5.2 `chemical_id`, `chemical_term`; ARCH §5.3; TAX §7 | — | QU-G-02 | QU-A-14 | — | WP-M6 | QU-U-01, QU-U-10; RB-G4 |
| QU-R-11 | Protect financial metric names | ARCH §5.2 `metric_term`, §5.2.1; TAX §5 | `not_equivalent_to` (H §11.1) | QU-G-03 | QU-A-14 | QU-D-06 | WP-M6 / M7 | QU-U-08; RB-G2 |
| QU-R-12 | Protect numeric values and reporting periods | ARCH §5.2 `number`, `period` | conventions §4, §5 | — | — | — | WP-M6 | QU-U-01, QU-U-02; RB-G4 |
| QU-R-13 | Never silently change one metric into another | ARCH §4 principle 5, §5.5; TAX §5.2–§5.4 | H §11.2 non-equivalences | QU-G-03, QU-G-17 | QU-A-18 | QU-D-06, QU-D-19 | WP-M7 / M8a | QU-U-08; EVAL `MET`; RB-G2 |

### 1.2 Intent classification

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-20 | Structured taxonomy covering the 13 listed categories | TAX §2 (mapping), §3 (facets) | `Intent`, `PolicyDecision` (conventions §3.6) | QU-G-06 | QU-A-01 | — | WP-M8a | EVAL intent accuracy, facet F1 |
| QU-R-21 | Reuse existing intent and policy definitions | TAX §1–§3.1: no enum value added; facet → intent is a function | conventions §3.6; E §3.10 CHECKs; I §4.3 templates | — | none | — | — | review; CT-01 schema snapshot unchanged for the two enums |
| QU-R-22 | Out-of-domain questions | TAX §2; CLR §3 | `refuse_out_of_domain`, K §6, policy golds | — | — | — | existing + WP-M8a | EVAL `OOD`; RB-N3 |
| QU-R-23 | Investment advice requests | TAX §3.5; CLR §3 | `refuse_investment_advice`, K §6; rationale §1 | — | — | — | existing + WP-M8a | EVAL `OOD`; RB-N3 |
| QU-R-24 | Forward-looking disclosures | TAX §3.5, facet `forward_looking_disclosure` | approved product boundary (rationale §1) | QU-G-06, QU-G-15 | — | QU-D-18 | WP-M8a | EVAL `OOD` look-alikes |
| QU-R-25 | Feedstock, environmental, regulatory, filing research | TAX §3.1–§3.3 | section codes H §1.2; I §4.3 `risk_regulatory` hints | QU-G-06 | QU-A-04 | — | WP-M8a | EVAL `PAR`, `CMP` |

### 1.3 Entity resolution

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-30 | Issuer names | TAX §4.2–§4.4 | `resolve_mentions` (F §2.1), alias table | QU-G-04 | QU-A-01, QU-A-17 | — | WP-M2 | QU-U-06; EVAL `AMI`, `TYP` |
| QU-R-31 | Subsidiaries | TAX §4.5 | `issuer_relationship` (E §3.3), G §4.9 | QU-G-04 | QU-A-17 | — | WP-M2 | QU-U-06 |
| QU-R-32 | Tickers | TAX §4.2, IR-2a, IR-15, IR-16 | ticker observations; "never a key" (conventions §2.1) | QU-G-04 | QU-A-17 | QU-D-20 | WP-M2 / M8a | QU-U-06, QU-U-11; QU-RK-03 |
| QU-R-33 | SEC CIKs | TAX §4.2 `exact_id`, §8; ARCH §5.2 | conventions §2.1 | — | QU-A-17 | — | WP-M2 | QU-U-01, QU-U-06 |
| QU-R-34 | Multiple issuers | TAX §4.5; ARCH §8 | D-35 (≤ 5), D-37 (12), `INPUT_TOO_MANY_ISSUERS` | — | — | — | WP-M8a | QU-U-06; EVAL `CMP` |
| QU-R-35 | Co-registrants | TAX §4.5 rule IR-4 | G §4.9; H §4.3 attribution; SEC-U-08 (b) fixture | QU-G-04 | QU-A-17 | QU-D-05 | WP-M8a (data from M3) | QU-U-06; EVAL `AMI` |
| QU-R-36 | Chemical products and feedstocks | TAX §7 (search terms, not filters; exact matching only) | H §4.2 (no product field), H §10.2 | — | — | — | WP-M6 | QU-U-10; EVAL `ABB`, `PAR` |
| QU-R-37 | Financial metrics | TAX §5 | `MetricCatalogue` (F §2.6) | QU-G-03, QU-G-17 | QU-A-14, QU-A-18 | QU-D-06, QU-D-19 | WP-M7 | QU-U-07, QU-U-08; EVAL `MET` |
| QU-R-38 | Reporting periods | TAX §6 | `TimeScope` (I §3), `PeriodSpec` (F §4.5), `PeriodResolver` (H §10.5), conventions §4 | QU-G-05, QU-G-18 | QU-A-20 (optional) | — | WP-M6 / M7 | QU-U-05; EVAL `AMP` |
| QU-R-39 | Every issuer identity validated against the canonical catalogue | ARCH §7; TAX §4.1, §4.3 | CIK identity (ADR-0007), `IssuerRef` (F §4.2) | — | — | — | WP-M2 | QU-U-06; QF-U-02; SEC-T-07 |
| QU-R-40 | Fuzzy matching suggests but never silently selects among plausible matches | TAX §4.4 IR-6, IR-6a, IR-7 and invariants | — | QU-G-04 | — | QU-D-20 | WP-M8a | QU-U-06; EVAL `AMI`; RB-G1, RB-G7 |

### 1.4 Multi-intent decomposition

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-50 | Bounded analytical sub-questions with explicit dependencies | ARCH §8.1, §12 `SubQuestion` | `PlanStep.depends_on`, `PlanStep.purpose` (I §3) | QU-G-07 | QU-A-01, QU-A-04 | — | WP-M8a | QU-U-09; AG-U-02 extension; EVAL `CMP` |
| QU-R-51 | Worked example (Dow / LyondellBasell) | ARCH §8.3 | `comparison` template (I §4.3), per-issuer retrieval (H §4.3, H §5) | QU-G-17 | QU-A-18 | QU-D-06, QU-D-19 | WP-M8a | QU-U-09 (six steps, or four without QU-A-18) |
| QU-R-52 | Preserve planner and tool-call budgets; no increase without justification | ARCH §8.2, §11.2 — no limit raised | ≤ 6 steps, ≤ 8 dispatches, one `b1` (I §3, §4.4; F §4.8; E §3.10) | QU-G-19 | none | — | WP-M8a | RB-G3; RES-12, RES-17 |

### 1.5 Context resolution

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-60 | Bounded conversational context | CTX §2–§3 | `chat_session`, `query_run` columns (E §3.10) | QU-G-10 | QU-A-05 | QU-D-02, QU-D-21 | WP-M8b | CTX-U-01; EVAL `MTF` |
| QU-R-61 | Inherit issuer and period where unambiguous | CTX §3.1, §4.3, example A | — | QU-G-10 | — | QU-D-02 | WP-M8b | CTX-U-01; context accuracy |
| QU-R-62 | Ambiguous reference after a two-issuer question may need clarification | CTX §4.4, examples B and F; CLR §3.2 | `clarify` (I §5) | QU-G-08 | — | QU-D-02 | WP-M8b | CTX-U-01; clarification recall on `MTF` |
| QU-R-63 | Explicit new information overrides inherited context | CTX §4.1, example C | — | — | — | — | WP-M8b | CTX-U-01; EVAL `CTX` override accuracy |
| QU-R-64 | No leakage across sessions | CTX §6 | `session_id`, `user_ref` HMAC (K §7); RLS on evaluation rows (E §3.14) | — | QU-A-16 | — | WP-M8b | CTX-I-01, CTX-I-02; RB-G6 |

### 1.6 Clarification engine

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-70 | Answer directly | CLR §2, §3 | `allow` | — | — | — | WP-M8a | CLR-U-01 |
| QU-R-71 | Resolve an ambiguity deterministically | CLR §2, §3.2; interpretation notes ARCH §12 | — | QU-G-08 | QU-A-03 | — | WP-M8a | CLR-U-01; RB-G7 |
| QU-R-72 | Ask a clarification question | CLR §3–§5 | `clarify`, `needs_clarification` (conventions §3.6, I §5); `ask`, `update_selection` (F §2.10) | QU-G-08 | QU-A-03 | QU-D-10 | WP-M8a | CLR-U-01, CLR-P-02; clarification precision / recall / convergence |
| QU-R-73 | Explain that information is unavailable | CLR §2, §7 | `abstained` (H §6, I §5); planner fast path (I §4.3) | QU-G-09 | QU-A-04 | QU-D-07 | WP-M8a | CLR-U-01; RES-17; EVAL `AMP`, `MET`, `AMI` |
| QU-R-74 | Reject an out-of-scope request | CLR §3 | four `refuse_*` decisions; refusal templates | — | — | — | existing | EVAL `OOD`, `INJ` |
| QU-R-75 | No unnecessary clarification when the interpretation is clear | CLR §6 | — | — | — | — | WP-M8a | unnecessary-clarification rate |

### 1.7 Retrieval query formulation

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-80 | Map structured understanding to the existing hybrid Qdrant retrieval interface | ARCH §10.2 | `RetrievalRequest`, `RetrievalFilters` (F §4.7); H §4.3, §5; `docs/decisions/ADR-0004` | QU-G-11 | — | QU-D-09 | WP-M6 | QF-U-01, QF-U-02; EVAL retrieval consistency |
| QU-R-81 | Separate original query, normalised query, structured intent, entity and period filters, retrieval formulation | ARCH §5.1, §10.1 | — | QU-G-11 | QU-A-01 | — | WP-M6 | QF-U-01 |
| QU-R-82 | No model-generated filter or identifier bypasses deterministic validation | ARCH §10.3; CLR §5 | I §1 rule 4; plan validation (I §4.3); `SecUrls` only (F §2.2); K T-02 | QU-G-12 | QU-A-04 | — | WP-M6 / M8a | QF-U-02; AG-U-02 extension; RB-G5; SEC-T-07 |
| QU-R-83 | Do not modify Qdrant | ARCH §10, §15 | — | QU-G-14 (dependency) | none | QU-D-13 | — | review of the diff |

### 1.8 LangGraph integration

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-90 | Place each part in existing guardrails, planner, retrieval service, agent state or a future context service | ARCH §11.1 table | F §1 module map; I §4 | — | QU-A-02, QU-A-04, QU-A-14 | — | WP-M6 … M8b | import-linter contracts (existing, M §3) |
| QU-R-91 | No second planner, no duplicate guardrail system | ARCH §8.1, §11.1: no node, tool or model-call purpose added; the decomposer is the planner's template instantiation | 7 nodes (I §2), `ModelCallPurpose` (conventions §3.5) | — | none | — | — | review; `GraphNode` enum unchanged |
| QU-R-92 | Preserve execution and recursion limits | ARCH §11.2 | `recursion_limit = 10`, paths 3 / 7 / 9 (I §2) | — | none | — | WP-M8a | RES-12, RES-13, RES-17; RB-G3 |
| QU-R-93 | Feature flags and evaluation mode are explicit and frozen | ARCH §11.3 | agent freeze, frozen-field comparison (L §3.4, E §3.14) | — | QU-A-09 | QU-D-15 | WP-M8a | RB-N3; CTX-I-02 |

### 1.9 Evaluation strategy

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-100 | Separate robustness dataset `question_robustness.v1.0.jsonl` | EVAL §4 | L §1 versioning rules | QU-G-13 | QU-A-13 | QU-D-11 | WP-M6 | dev manifest hash at M6 entry; final hash before agent tuning |
| QU-R-101 | Do not modify the 80-case dataset, the 20-case dataset, their manifests, hashes, split, frozen annotations or database guards | EVAL §2 | `SHA256SUMS.json`; errata overlay v1.0.2; E §3.13–§3.14 | — | none | — | — | SHA-256 table in EVAL §2; the diff of this branch contains only files under `docs/architecture-proposals/` |
| QU-R-102 | Twelve test categories | EVAL §6 | — | QU-G-13 | — | QU-D-11 | WP-M6 | category table |
| QU-R-103 | Metrics for intent, entity, metric, period, decomposition, clarification, context | EVAL §7.1 | L §5 style and statistics | — | QU-A-13 | QU-D-12 | WP-M8a / M8b | EVAL §7.1 |
| QU-R-104 | Retrieval Recall@5 / @10, citation validity, factual correctness | EVAL §7.1 — definitions of L §5 unchanged; gold-based metrics for dev-seeded cases only | L §5 | — | QU-A-13 | QU-D-22 | WP-M6 / M8a | EVAL §7.1, §8 |
| QU-R-105 | Semantic consistency across paraphrases | EVAL §7.1 | — | — | QU-A-13 | QU-D-12 | WP-M8a | EVAL `PAR` groups |
| QU-R-106 | Preserve held-out evaluation integrity | EVAL §3 (disclosure), §4.1 (no held-out or supplemental seeds), §5 (one exposure of the final partition, rules H1–H9, enforcement) | L §2, §3.4; E §3.14; O §4 stop-the-line rule | — | — | QU-D-15, QU-D-16, QU-D-17 | WP-M6 / M8a | guarded runs for dev-seeded cases; hash commitment and run manifest for the final partition; neutrality properties on generated and dev text only |

### 1.10 Milestones

| ID | Requirement | Design | Reused | Gap | Amend. | Decision | Package | Verification |
|---|---|---|---|---|---|---|---|---|
| QU-R-110 | Validate the M6 / M8 division against the milestone plan | MAP §2–§3 | O §2, §3.1, §5; L §3.2; F §8; N §7 | — | — | QU-D-03 | — | MAP §3 assessment table and §3.1 dependency edges |
| QU-R-111 | Implementation mapping without changing a gate | MAP §4 | O §2 gates and N §7 criteria unchanged | — | QU-A-12 | QU-D-03, QU-D-14, QU-D-21 | WP-0 … WP-M10 | evidence produced per package; no exit criterion added |

## 2. Boundaries of this workstream → evidence

| Boundary | How it is met |
|---|---|
| No application code | the branch contains seven Markdown files only |
| Sealed package v0.9.3 not edited | no path under `architecture-design/` is changed; `MANIFEST.sha256.json` hash in EVAL §2 |
| Core and supplemental datasets, overlay, manifests and hashes not modified | EVAL §2 |
| Database freeze guards not modified or bypassed | EVAL §2, §5.4; no amendment in MAP §5 touches migration `0013` or `0014` |
| No evaluation case created from held-out or supplemental wording | EVAL §4.1 and rule H1; the suite is specified, not created |
| PR #4, PR #5 and PR #7 not modified | this branch starts from the PR #4 head; no commit is pushed to any of those branches |
| No LangGraph node, database table or Qdrant change | proposals only; MAP §5 lists every amendment as *not done* |
| No live service contacted, no credential requested | documents only |
| D-28 and other owner decisions not made | CTX §8; MAP §6 lists 22 open decisions with recommended defaults and nothing decided |

## 3. Existing architecture elements → where they are reused

| Existing element | Section | Reused in |
|---|---|---|
| `InputGuard`, `ScopePolicy` | F §2.9 | ARCH §5, §11.1; CLR §3 |
| `CatalogueQuery.resolve_mentions` | F §2.1 | ARCH §5.2, §7; TAX §4 |
| `ResearchAppService.ask`, `update_selection` | F §2.10 | CLR §5; CTX §7 |
| `issuer_alias`, `issuer_ticker_observation`, `issuer_relationship` | E §3.3 | TAX §4.2, §4.5 |
| Name normalisation rule | G §4.2 | TAX §4.2 |
| Co-registrant handling | G §4.9; H §4.3 | TAX §4.5; ARCH §8.2 |
| `Intent`, `PolicyDecision`, `RunStatus` | conventions §3.6 | TAX §1–§2; CLR §2 |
| `Plan`, `PlanStep`, `TimeScope`, `AgentState` | I §3 | ARCH §8, §11, §12; TAX §6 |
| Planner templates, fast path, validation, fallback | I §4.3 | ARCH §8, §10.3; TAX §3.1, §3.4; CLR §2 |
| Graph, paths and limits | I §2, §4.4, §5, §9, §10 | ARCH §8.2, §11.2 |
| `PeriodSpec`, `PeriodResolver` | F §4.5, §2.6; H §10.5 | TAX §6 |
| Metric catalogue and non-equivalences | H §11.1–§11.2; `specs/metric_catalogue.v1.0.yaml` | ARCH §5.2.1; TAX §5 |
| Concept groups | H §10.4 | TAX §5.2 |
| `RetrievalRequest`, `RetrievalFilters`, hybrid algorithm | F §4.7; H §4.3, §5 | ARCH §10 |
| Section codes and section expectation | H §1.2, §6 | TAX §3.3; ARCH §10.2 |
| Tool contracts and issuer limits | F §5 | ARCH §3 (QU-G-17), §8.2 |
| Session and run tables | E §3.10 | CTX §1–§3 |
| Retention | E §7 | CTX §6 |
| Threat model and injection layers | K §3, §5, §6, §7 | ARCH §13; CTX §6; CLR §3 |
| Evaluation freezes, held-out discipline, roles and guards, metrics, statistics | L §1–§5; E §3.13–§3.14 | EVAL §2, §5, §7 |
| Approved product boundary | `FORWARD_LOOKING_EVALUATION_RATIONALE.md` §1 | TAX §3.5; ARCH §3 (QU-G-15) |
| Milestones, ordering, descoping | O §1–§5; N §7 | MAP §2–§4 |
| Qdrant decision and development collection specification | `docs/decisions/ADR-0004`; `qdrant-dev-collection-spec.v1.0.1.md` §3, §5, §6 | ARCH §3 (QU-G-14), §10.2 |

## 4. Gaps → where each is addressed

| Gap | Addressed in | Status after this proposal |
|---|---|---|
| QU-G-01 unspecified contracts | ARCH §12 | shapes proposed for `InputCheck`, `IssuerMention`; required content stated for `PolicyContext`; `QueryFilters`, `ResearchRequest`, `RefusalInfo` still to be specified by the package owner |
| QU-G-02 normalisation | ARCH §5 | designed |
| QU-G-03 metric keyword table | TAX §5 | designed; contents need `QU-D-06` and D-19 |
| QU-G-04 issuer mentions | TAX §4; ARCH §7 | designed; `QU-D-04`, `QU-D-05`, `QU-D-20` open |
| QU-G-05 period parsing | TAX §6 | designed |
| QU-G-06 coarse intents | TAX §2–§3 | designed without changing the enum |
| QU-G-07 decomposition | ARCH §8 | designed within existing limits |
| QU-G-08 clarification criteria | CLR | designed, stateless |
| QU-G-09 early unavailability | CLR §2, §7 | designed; `QU-D-07` open |
| QU-G-10 conversational context | CTX | designed from existing columns; conditional on `QU-D-02` |
| QU-G-11 query formulation | ARCH §10 | designed; `QU-D-09` open |
| QU-G-12 model-written filters | ARCH §10.3 | designed |
| QU-G-13 robustness evidence | EVAL | specified; creation needs `QU-D-11`, `QU-D-17`, `QU-D-22` |
| QU-G-14 Qdrant payload conflict | — | **not addressed here**; dependency (`QU-D-13`, AMB-08) |
| QU-G-15 scenario arithmetic | TAX §3.5 | the layer does not block scenario requests; capability **not designed here** (`QU-D-18`) |
| QU-G-16 identifier collisions | — | **not addressed here**; reported to the owner |
| QU-G-17 `financial_fact_lookup` in no template | TAX §3.1, §5.2; ARCH §8.3 | amendment `QU-A-18` proposed; without it amounts are reported as not plannable, never substituted |
| QU-G-18 `TimeScope` cannot express a year set | TAX §6.2 | worked around with `any` plus step arguments; optional amendment `QU-A-20` |
| QU-G-19 one broadened retrieval per run | ARCH §8.2, §10.2 | the design assumes the stricter reading; the sealed ambiguity is reported to the owner |
| QU-G-20 PII masking of identifiers | TAX §8 | **not addressed here**; reported (`QU-D-13`) |
| QU-G-21 supplemental track in the sealed L and E | — | **not addressed here**; reported (`QU-D-13`) |

## 5. Independent review findings → resolution

Finding identifiers are those of the independent review of revision 1.

### 5.1 Critical

| Finding | Resolution | Where | Open decision |
|---|---|---|---|
| C-1 file-based suite scored held-out material outside the database guard | no robustness case is derived from a held-out or supplemental case; dev-seeded cases run only as guarded `evaluation_run`s as `cii_eval`; seedless cases touch no evaluation table | EVAL §4.1, §5.4; rule H1, H9 | QU-D-22 |
| C-2 locked partition exposed before the configuration it measures, then reused; context cases could not run under the agent freeze | one `final` partition, unseen until the agent freeze, run once at all levels; no M6 run of it; the context resolver is in the frozen build | EVAL §5.1, §5.3 (H3, H4), §8; CTX §7 | QU-D-17, QU-D-21 |
| C-3 seed vocabulary and rules derived from held-out and supplemental wording | withdrawn items listed; seeds rebuilt from the 16 dev cases and independent sources with a source per term; residual contamination disclosed | EVAL §3; TAX §3.2, §3.5, §5.4, §5.5, §9 | QU-D-16 |

### 5.2 High

| Finding | Resolution | Where | Open decision |
|---|---|---|---|
| H-1 the layer could change core agent outcomes; neutrality only checkable on held-out; RB gates became M8 criteria | explicit evaluation mode, `annotate_only` recommended; neutrality shown by properties on generated and dev text; invariants are reported evidence and N §7 is unchanged | ARCH §11.3; EVAL §7.2, §7.3; MAP §4 | QU-D-14, QU-D-15 |
| H-2 worked example substituted a growth metric for an amount; `financial_fact_lookup` in no template | amounts are never served by a ratio; gap QU-G-17 and amendment `QU-A-18`; worked example redone; family words name no metric | ARCH §8.3; TAX §3.1, §5.2, §5.4 | QU-D-06, QU-D-19 |
| H-3 chemical names could be silently corrected | no edit distance on or toward chemical vocabulary; chemical morphology protected; general spelling by curated pairs only; every accepted correction disclosed | ARCH §5.3; TAX §7 | — |
| H-4 ticker resolution silent and ahead of chemical abbreviations | collision rule IR-15 produces a clarification; every ticker and short-name resolution is disclosed; former tickers never resolve | ARCH §5.2; TAX §4.4 | QU-D-20 |
| H-5 clarification dead end; no carrier in the `ask` API | stateless convergent clarification, at most three rounds; the reply is a complete question sent through the unchanged `ask`; `update_selection` for the strict scope option | CLR §4, §5 | QU-D-10 |
| H-6 context package sequenced after the agent freeze | built before the freeze with the flag off, or deferred; no re-run of held-out cases; evaluation runs cannot reach the resolver | CTX §7; MAP §4; ARCH §11.3 | QU-D-21 |

### 5.3 Medium

| Finding | Resolution | Where |
|---|---|---|
| M-1 period table | multi-year ranges use `fiscal_years`, not filing dates; "as of" is not a fiscal-year label; deictic years use a recorded reference date and never coincide; bare quarters disclosed; data state and reference date defined; reproducibility claim corrected | TAX §6 |
| M-2 span precedence, CIK detection, identity, truncation | longest span wins, then a corrected priority; a bare 10-digit number is a CIK only with a leading zero; defaulted slots add no query words; 1,000-character limit with span-aware shortening; the M6 runner does not call `qf.v1` | ARCH §5.2, §10.2, §10.4 |
| M-3 facet mapping | facet → intent is a function; tools column equals the template; primary intent table states what is deferred | TAX §3.1, §3.4 |
| M-4 context frame not derivable; origin mismatch; U-level multi-turn; prompt and PII claims | frame defined on existing columns; subset rule for issuers; reader matches `ui` and `cli`; `prior_run_fixture` for U level; claims corrected; the record holds no user text | CTX §2, §3, §6; EVAL §4.4; ARCH §12, §13 |
| M-5 budget consistency | one broadened retrieval assumed; merge reduction withdrawn; sub-question reference carried in `PlanStep.purpose`; planner output estimate and fallback equivalence; decomposer is the planner's template instantiation | ARCH §8.1, §8.2 |
| M-6 section hints as hard filters | expected sections are diagnostics; filters only for the sealed `risk_regulatory` hints and user-named items, widened by `EX13.*` and `*.UNSECTIONED` | ARCH §10.2; TAX §3.3 |
| M-7 milestone dependencies and ownership | protective metric list from the sealed specification; contracts as additive models; fuzzy matching in M8; co-registrant data from M3; `within` semantics; no alias copy in guardrails | ARCH §5.2.1, §7; MAP §3, §3.1 |
| M-8 flags | three settings plus the evaluation mode, all frozen and recorded per run; degradation rule; no cross-turn read on the default path | ARCH §11.3; CLR §4 |
| M-9 scenario handling | "scenario not supported" withdrawn; in scope per the approved boundary; capability is an owner decision | TAX §3.5; CLR §7; MAP §6 `QU-D-18` |
| M-10 issuer rules | fuzzy resolves only inside the selection and with disclosure; former tickers never resolve; mixed mention and selection scope defined; T-02 stated as a trade-off | TAX §4.4, §4.5; ARCH §13 |
| M-11 suite construction | dev partition used for defects and three settings; counts and cost table reconciled; `expected` objects called annotations; conformance limit stated | EVAL §4.3, §5.2, §6, §10 |

### 5.4 Low

| Finding | Resolution | Where |
|---|---|---|
| L-1 "zero model calls" ignored the policy classifier | "none when the rules decide", as in RES-13 | CLR §2; ARCH §11.2; MAP §7 RES-17 |
| L-2 zero-width removal labelled existing | marked new, amendment `QU-A-04` | ARCH §5.1 |
| L-3 wrong citation for the advice mixing rule | K §6 cited | TAX §3.5 |
| L-4 a common metric misspelling forced a clarification with an unsupported option | options label entries CII does not calculate; choosing one leads to the explanation | TAX §5.3; CLR §5 |
| L-5 overlay v1.0.2 and the extension outside the root manifest; sealed L and E name overlay 1.0.1 | recorded as observation QU-G-21 for the package owner; nothing changed here | ARCH §3; MAP §6 `QU-D-13` |
