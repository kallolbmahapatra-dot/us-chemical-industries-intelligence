# Milestone and Implementation Mapping

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented. This document proposes where the work would sit in the existing milestone plan; it changes neither `O_MILESTONE_PLAN.md` nor any gate, and it adds **no** exit criterion to any milestone.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

**Revision 2 — what changed.** Work packages now state *evidence produced*, not exit criteria: the M8 gate of N §7 is untouched (§4). The conversational-context package is built before the agent freeze or deferred (§4). Dependencies that revision 1 missed are corrected: protected metric spans no longer need the M7 lexicon, contracts are an M1 deliverable, fuzzy issuer matching leaves M2, co-registrant data arrives at M3 (§3). The lists of amendments (§5) and owner decisions (§6) are extended; decisions that are still open are collected in §6.

---

## 1. The division that was proposed

| Label | Content |
|---|---|
| M6 / "PR #8" | query normalisation, intent understanding, entity and period resolution, retrieval query formulation |
| M8 / "PR #10" | conversational context, follow-up resolution, clarification, multi-turn planning |

A note on the PR numbers: the repository has pull requests #1–#7, and no document maps a milestone to a PR number. The numbers 8 and 10 are therefore treated as the owner's planning labels; the validation below is against **milestones**, which are defined (O §2, N §7).

## 2. What the milestone plan says

| Fact | Source |
|---|---|
| M1 delivers the `contracts` package and its JSON Schemas; it is the first shared deliverable of both streams | O §2, F §8 |
| M2 delivers the catalogue (stream A); `resolve_mentions` belongs to `cii.catalogue` | O §2, F §1, F §2.1 |
| M3 parses filing headers including every filer section; co-registrant relationships are detected there and need a reviewer to be confirmed | O §2, G §4.9 |
| M6 = "Retrieval experiments and prompting baseline", built by stream B (`indexing`, `retrieval`, `finance`, `evaluation`, `guardrails`, `observability`) | O §2, F §8 |
| The M6 baseline is a fixed **non-agent** pipeline: "deterministic scope from the binding → `hybrid_retrieve` … and, for financial cases, `calculate_metric` from the binding's metric" | L §3.2 |
| Inside M6 nothing may be scored on held-out cases before the retrieval freeze, and the freeze fixes the configuration | O §3.1, H §2.2, L §3.4 |
| The retrieval freeze's fields are listed and do not include anything about the query text | `specs/chunking_experiments.v1.0.yaml` `frozen_fields` |
| Before the M6/M7 exit only the agent **skeleton** is allowed; "integrating real tools and prompts into the graph or tuning agent prompts" is not | O §2 |
| M7 owns the metric catalogue and `PeriodResolver`; D-19 (metric definitions) is open | O §2, F §2.6, decisions register |
| M8 = graph, nodes, tools, prompts, policy gate, critic, persistence. Its exit criteria: RES-01…15 and SEC-T-01/02/03/05 green; agent freeze after dev-only tuning; agent evaluation on 80 cases under that freeze reported against the frozen baseline; refusal precision and recall reported | O §2, N §7 |
| A change after a freeze is a new freeze with the whole protocol re-run and both runs reported | L §3.4, O §4 |
| D-24, D-27, D-28, D-35, D-37 are open and needed by M8 | decisions register |
| "MVP treats each question independently" | I §11 |
| M6 and M8 are both on the critical path; a LangGraph checkpointer is in the *Deferred* class | O §2, O §3, O §1 |

## 3. Assessment

**The division is right in direction and wrong in two places.** It should not be adopted as stated.

| Proposed item | Proposed home | Finding | Recommended home |
|---|---|---|---|
| Query normalisation (N1–N4, static protected spans, curated spelling map) | M6 | **Fits.** `InputGuard` is a stream-B module scheduled for M6–M7. The protective metric list is generated from the *sealed* metric catalogue specification, so it needs neither the M7 lexicon nor D-19 (architecture §5.2.1) | M6, as a library with unit tests |
| Retrieval query formulation (`qf.v1`) | M6 | **Fits as a library.** The M6 baseline runner does not call it, so the frozen baseline does not depend on it (architecture §10.4) | library M6; first used in M8 |
| Intent understanding | M6 | **Does not fit as an integrated feature.** M6 has no consumer for an intent. The level-1 intent is chosen by the planner, which is M8, and O §2 forbids integrating prompts into the graph before the M6/M7 exit. The signal tables can be written and unit-tested earlier as pure code (the skeleton allowance) | library code from M6; integration M8 |
| Entity resolution — issuers, exact | M6 | **Does not fit.** In M6 the issuer scope comes from the binding. Exact matching (CIK, full name, current ticker, short name) belongs to the catalogue read side | M2; integration M8 |
| Entity resolution — issuers, fuzzy | M6 | **Does not fit M6, and should not burden M2.** It is not needed for any M2 exit criterion | M8 |
| Entity resolution — co-registrants | M6 | depends on relationships detected at M3 and confirmed by a reviewer; before that only fixtures exist | rule M8; data from M3 |
| Entity resolution — metrics | M6 | **Does not fit.** The resolving lexicon must be consistent with the metric catalogue, which is M7 and depends on D-19 | M7 |
| Period resolution | M6 | **Split.** Text → `TimeScope` is pure code; resolving to an issuer's actual dates needs `PeriodResolver` (M7) | parser M6; issuer dates M7; integration M8 |
| Contracts (`InputCheck`, `IssuerMention`, the understanding family) | not placed | the `contracts` package is an M1 deliverable. New models are additive (F §7 minor bump), so they can be added when approved without breaking the first snapshot; they do not block M1 | when approved; no later than M8 entry |
| Clarification | M8 | **Fits.** It is a policy-gate decision that already exists; in revision 2 it is stateless and needs no conversation state | M8, core |
| Multi-intent decomposition | not placed | belongs with the planner | M8, core |
| Conversational context and follow-up resolution | M8 | **Fits by module, but is new MVP scope** (I §11) and is not in the M8 exit criteria. It must be in the graph build *before* the agent freeze, flag off, or it is deferred | M8, before the agent freeze; otherwise *Deferred* (O §1) |
| "Multi-turn planning" | M8 | **Not recommended at all.** No plan should span turns: each turn is one bounded run | none |

Reasons, in order of weight:

1. **M6's protocol has no place for entity or intent resolution.** Building them there would mean either leaving them unused until M8, or changing the M6 baseline pipeline — which would alter the meaning of the frozen baseline that M8 is compared against (L §3.3).
2. **Freeze integrity.** Nothing in this proposal runs inside the frozen M6 pipeline. In M8 the understanding configuration, including its flags, is part of the agent freeze (architecture §11.3).
3. **Dependencies.** Metric resolution depends on M7 and D-19; exact issuer resolution on the M2 catalogue; co-registrant rules on M3 data; context on D-28 and on `QU-D-02`.
4. **Critical path.** M6 and M8 are both on it. Nothing here is a precondition of an existing exit criterion.

### 3.1 Dependency edges

| Needs | Provided by | Comment |
|---|---|---|
| static protected spans incl. `metric_term` | sealed `specs/metric_catalogue.v1.0.yaml` and `concept_groups.v1.0.yaml` | available today; no dependency on M7 |
| issuer and ticker spans | `resolve_mentions` (M2) | in `ingress`, hence M8 integration |
| metric resolution outcomes | metric lexicon (M7, D-19, `QU-D-06`) | — |
| issuer period dates | `PeriodResolver` (M7) | — |
| `research_readiness = indexed` on candidates | serving index (M6) | `selectable` comes from M4 tiers |
| confirmed co-registrant links | header parsing (M3) + review | rule IR-4 step 2 inactive until then |
| role assignments for robustness cases | catalogue (M2), frozen corpus (M5) | — |
| agent freeze containing the understanding configuration | M8, amendment `QU-A-09` | precedes the single run of the final partition |

## 4. Recommended work packages

```mermaid
flowchart LR
  D["Owner decisions and package revision"] --> W2["WP-M2 exact issuer matching<br/>and resolve_mentions semantics"]
  D --> W6["WP-M6 InputGuard spans, spelling map,<br/>qf.v1 and parsers as libraries,<br/>dev partition, optional dev evidence"]
  D --> W7["WP-M7 metric lexicon with catalogue,<br/>period dates"]
  D --> FP["Final partition written by the custodian<br/>hash committed before agent tuning"]
  W2 --> W8A["WP-M8a single-turn understanding in the graph,<br/>fuzzy issuers, decomposition, clarification"]
  W6 --> W8A
  W7 --> W8A
  W8A --> W8B["WP-M8b context resolver, flag off<br/>only if QU-D-02 approved"]
  W8A --> AF["Agent freeze - existing gate step<br/>includes understanding configuration"]
  W8B --> AF
  AF --> EV["Core agent evaluation - existing<br/>and one run of the final partition"]
  FP --> EV
  EV --> W9["WP-M9 UI: notes, options, follow-up offers"]
  W9 --> W10["WP-M10 robustness section of the report"]
```

The last column lists **evidence the package produces**. None of it is an exit criterion; the exit criteria of every milestone remain exactly those of N §7.

| Package | Milestone | Stream / module | Content | Depends on | Evidence produced |
|---|---|---|---|---|---|
| WP-0 | before any contract of §5 is fixed | owner + architecture | decisions of §6; a versioned package revision carrying the approved amendments of §5 | this proposal | revision approved through the Q checklist |
| WP-M2 | M2 | A — `cii.catalogue` | `IssuerMention` / `IssuerCandidate` shape; `resolve_mentions` returning candidates for CIK, full name, current ticker and derived short name; meaning of `within`; relationship lookups | WP-0, `QU-A-01`, `QU-A-17` | unit tests on catalogue fixtures; no hard-coded issuers |
| WP-M6 | M6 | B — `cii.guardrails`, `cii.retrieval`; pure code for `cii.agents` under the skeleton allowance | `InputGuard` N1–N2 with the static classes and the protective metric list; curated spelling map; `qf.v1` with the identity property; text → `TimeScope` parser and intent-signal tables as pure code; dev partition of the robustness suite rendered and frozen; *optional* R-level dev runs | WP-0; M5 for role assignments; `QU-D-22` for tier D | protected-span and identity tests; dev manifest hash; optionally a dev robustness table in the M6 report |
| WP-M7 | M7 | B — `cii.finance` | metric lexicon file and its consistency check against the metric catalogue; unsupported list from the owner-named taxonomy; period resolution to issuer dates through the existing `PeriodResolver` | D-19, `QU-D-06` | consistency check in CI; metric-confusion unit vectors |
| WP-M8a | M8 | joint — `cii.agents`, `cii.guardrails`, `cii.catalogue` | understanding record in `ingress`; extended `ScopePolicy` rules; fuzzy issuer candidates; planner sub-question block, extended plan validation, decomposition, early-unavailable fast path; executor uses `qf.v1`; flags and modes; dev-partition runs during tuning | M6 and M7 exits (existing rule); WP-M2; `QU-A-18` for amounts | unit and property tests of §7; dev robustness tables |
| WP-M8b | M8, **before the agent freeze** | joint — `cii.agents` | context resolver, frame derivation from existing columns, slot rules, isolation tests; flag default off | `QU-D-02`; WP-M8a | `CTX-U-01`, `CTX-I-01`, `CTX-I-02`. If not ready at the freeze: deferred, not added afterwards (`QU-D-21`) |
| — | M8 | evaluation | agent freeze with the understanding configuration (`QU-A-09`); core agent evaluation exactly as L §3.3, in the mode of `QU-D-15`; then reveal and single run of the final partition | existing gate order | the M8 evidence N §7 already requires; separately, the robustness report |
| WP-M9 | M9 | UI | interpretation notes above the answer; clarification options and follow-up offers as buttons that call the existing `ask`; "scope used" line | `QU-A-15` | E2E smoke cases for a clarification and an interpreted answer |
| WP-M10 | M10 | report | robustness section, separate from the 80-case and 20-case results, with the contamination statement of the evaluation plan §3 | — | report |

Rules that keep the plan intact:

* **No gate is moved, no exit criterion is added, changed or weakened.** In particular the robustness invariants are reported evidence (evaluation plan §7.2); making any of them an M8 criterion is a separate owner decision that would need a revision of N §7 (`QU-D-14`).
* **Baseline-before-agent ordering is unchanged** (O §2, "never descoped" list of O §5): nothing in WP-M6 integrates a prompt or a tool into the graph, and the M6 runners do not call the understanding component.
* **Nothing is added to the graph after the agent freeze.** A later addition would be a superseding freeze with the held-out cases run again (L §3.4); this proposal plans none.
* **Descoping order if time runs short**, consistent with O §5: WP-M8b first; then answer-level robustness runs beyond a minimal sample; then abbreviation expansion (identity formulation stays); then fuzzy issuer matching (exact matching and clarification stay). Never descoped: protected spans, validation of every identifier and filter, the "no silent substitution" rules.

## 5. Amendments a future package revision would need

Nothing below is done by this proposal. The sealed package states that any change to its normative documents needs "a separately versioned package revision and a regenerated package manifest" (`FORWARD_LOOKING_EVALUATION_RATIONALE.md` §7).

| ID | Document | Amendment | Needed for | Kind |
|---|---|---|---|---|
| QU-A-01 | F §4.2, §4.8, new §4.x | specify `InputCheck`, `IssuerMention`, `PolicyContext`; add the `QuestionUnderstanding` family; minor `CONTRACT_VERSION` bump (F §7) | all | additive |
| QU-A-02 | I §3 | `AgentState.understanding` (optional) | WP-M8a | additive |
| QU-A-03 | F §4.8 | `AnswerEnvelope.interpretation`, `.clarification`, `.follow_ups` (optional) | WP-M8a, WP-M9 | additive |
| QU-A-04 | I §4.2, §4.3, §4.4, §5 | ingress understanding steps incl. removal of zero-width characters from input; plan validation against resolved sets and for sub-question coverage through the `purpose` prefix; decomposition rule; early-unavailable use of the fast path; widening of applied section filters by `EX13.*` and `*.UNSECTIONED` | WP-M8a | behavioural |
| QU-A-05 | I §11, ADR-0011 decision 7 | replace "each question independently" by the bounded slot-inheritance rule; keep "no conversational memory is sent to the model" | WP-M8b | scope change — `QU-D-02` |
| QU-A-06 | ADR-0011 decision 9, I §4.2, J §5 | mention-derived run scope | WP-M8a | behavioural — `QU-D-04` |
| QU-A-07 | F §4.7 | optional `RetrievalRequest.lexical_query_text` | only if expansion is to differ between dense and lexical queries | additive, optional |
| QU-A-08 | `specs/trace_schema.v1.0.yaml`, L §7.1 | understanding attributes on `node.ingress`, `node.policy_gate`, `node.planner` | observability | additive |
| QU-A-09 | L §3.4 (agent freeze contents); `specs/chunking_experiments.v1.0.yaml` `frozen_fields` only if expansion ever enters M6 | understanding configuration in the agent freeze: modes, flags, vocabulary hashes, spelling-map hash, `qf` version, context window | WP-M8a | freeze contents — `QU-D-09` |
| QU-A-10 | conventions §3.6a, §3.7 | optional codes: a degraded-understanding marker; whether unavailability reason codes become `WarningCode` values | diagnostics | enum — optional |
| QU-A-11 | E §3.10 and a new migration after `0014` | optional `query_run.understanding jsonb` (`qu.v1`, which holds no user text) and an optional selection snapshot | only `QU-D-08` option B | DDL — optional |
| QU-A-12 | N §3, §5 | test IDs of §7 below. **Not N §7.** | all | additive |
| QU-A-13 | L (new section), L §6 | robustness protocol, tiers, reporting rule, failure codes; dev-seeded variant runs as marked `evaluation_run`s | evaluation | additive — `QU-D-22` |
| QU-A-14 | M | `cii/agents/understanding/`, `cii/agents/context.py`, `cii/retrieval/formulation.py`, vocabulary files under `config/`, `docs/evaluation/robustness/` | all | additive |
| QU-A-15 | J §5 | rendering of notes, clarification options and follow-up offers | WP-M9 | additive |
| QU-A-16 | K §3, §10 | vocabulary integrity and context isolation as threats with tests; the T-02 trade-off of mention-derived scope | security record | additive |
| QU-A-17 | F §2.1, G §4.2 | `resolve_mentions` semantics: candidates, match classes, derived short names, meaning of `within` | WP-M2 | behavioural |
| QU-A-18 | I §4.3 | add `financial_fact_lookup` to the `financial_metric` and `comparison` templates, so that a reported amount can be planned (QU-G-17) | amounts in WP-M8a | behavioural — `QU-D-19` |
| QU-A-19 | F §2.10 | optional typed `resolutions` argument on `ask` — **not proposed**; the text carrier needs no interface change (`CLARIFICATION_POLICY.md` §5) | — | additive, optional |
| QU-A-20 | I §3 | a `TimeScope` kind for a set of fiscal years (QU-G-18) | readability of plans; not required | additive, optional |

Only QU-A-10 and QU-A-11 would touch an enumeration or the schema, and both are optional. The default path needs **no DDL change, no new enum value, no new graph node, no new tool, no new model-call purpose and no change to a service signature**. No amendment touches migration `0013` or `0014`, an evaluation dataset, the overlay or a manifest.

## 6. Owner decisions needed

Identifiers are prefixed `QU-D-` so that they cannot collide with the sealed register (`D-01` … `D-41`). **None is decided by this proposal; all 22 are open.** QU-D-14 … QU-D-22 are new in revision 2.

| ID | Decision | Options | Recommended default | If left open |
|---|---|---|---|---|
| QU-D-01 | Accept this proposal as input to a package revision | accept / accept with changes / reject | accept with changes recorded in the revision | no contract can be fixed |
| QU-D-02 | Conversational context in the MVP (changes I §11) | (a) none; (b) bounded slot inheritance behind a flag, default off | **(b)**, as WP-M8b, built before the agent freeze | follow-ups are treated as independent questions (today's behaviour) |
| QU-D-03 | Milestone division | as originally proposed / as refined in §3–§4 | **refined** | intent and entity work lands in M6 with no way to evaluate it |
| QU-D-04 | Issuers named outside the session selection (ADR-0011 decision 9) | (a) strict, clarification that adds the issuer to the selection; (b) mention-derived scope for exactly resolved, research-ready issuers | **(b)**, accepting the relaxed T-02 control (architecture §13) | (a) applies |
| QU-D-05 | Short name matching a co-registrant group | (a) always ask; (b) select the registrant in the selection, else the single listed registrant, and disclose | **(b)** | (a) applies |
| QU-D-06 | Metric lexicon: surface forms, `non_equivalent` list, the standard taxonomy that supplies the `unsupported` list, and whether family words resolve to metrics | approve / edit; family words: (a) name no metric; (b) an owner-approved membership table from a named taxonomy, decided without reference to evaluation bindings | approve with D-19; family words **(a)** | (a) applies |
| QU-D-07 | Representation of whole-request unavailability | (a) existing `allow` + empty plan → `abstained`; (b) new `PolicyDecision` value | **(a)** | (a) applies; no enum change |
| QU-D-08 | Persistence of the understanding record | (A) not persisted, trace attributes only; (B) `query_run.understanding jsonb` and a selection snapshot | **(A)** for the MVP | (A) applies; the context frame asks where a snapshot would decide |
| QU-D-09 | Query formulation beyond the identity: abbreviation expansion; expected sections as filters for other facets | (a) both off; (b) enable on dev evidence, recorded in the agent freeze | **(a)** | (a) applies |
| QU-D-10 | Do `needs_clarification` runs count against the 20-per-hour session limit | count / do not count | do not count when decided by rules | they count, as today |
| QU-D-11 | Robustness suite: create it; size; the two tiers | see evaluation plan §4–§6 | create; 220 cases (28 dev-seeded, 60 seedless dev, 132 seedless final); a reviewer other than the author for every case | no robustness evidence |
| QU-D-12 | Robustness targets | set now / set after the first dev baseline | **after the dev baseline** | only the invariants are reported |
| QU-D-13 | Acknowledge dependencies decided elsewhere: Qdrant payload reconciliation (AMB-08), D-28, D-19, D-10, D-12; and the observations QU-G-20 (PII masking of identifiers) and QU-G-21 (supplemental track in the sealed L and E) | — | no action here; this design must be re-checked when each is decided | period filters cannot be executed against the development collection as specified (QU-G-14) |
| QU-D-14 | Status of the robustness invariants RB-G1 … RB-G7 | (a) reported evidence only; (b) some become M8 exit criteria through a revision of N §7 | **(a)** | (a) applies; N §7 unchanged |
| QU-D-15 | Understanding mode of the guarded core agent evaluation | (a) `annotate_only`; (b) `active` | **(a)** (evaluation plan §7.3) | (a) applies |
| QU-D-16 | Use of the revision-2 seed vocabularies, given the contamination statement | (a) use as a starting point, with the provenance check and the reporting label; (b) discard and have them written by someone who has seen only the 16 dev cases | **(b)** where such a person is available, otherwise (a) | no vocabulary may be committed |
| QU-D-17 | Final partition: who is the custodian; custody with hash commitment, or a database-enforced track in a package revision | name a custodian who does not implement the layer; file custody / database track | file custody for v1.0 | no final partition; only dev results, labelled as such |
| QU-D-18 | Scenario arithmetic (QU-G-15): the approved boundary puts operating scenarios in scope, but no tool computes them | (a) leave to narrative evidence and the existing number check; (b) design a scenario capability in a separate workstream | **(b)** as a separate proposal; this layer does not block such questions either way | (a) applies |
| QU-D-19 | Reported amounts in plans (`QU-A-18`) | approve the template change / keep amounts unplannable | approve | amounts are quoted from text only; never replaced by a ratio |
| QU-D-20 | Ticker and fuzzy policy: collisions are asked (IR-15); former tickers never resolve (IR-16); a fuzzy match never widens scope (IR-6a) | approve / relax | approve | applies as written |
| QU-D-21 | If the context resolver misses the agent freeze | (a) deferred beyond the MVP; (b) a later superseding freeze, with the held-out cases run again and both runs reported | **(a)** | (a) applies |
| QU-D-22 | Dev-seeded variants as marked `evaluation_run`s over dev cases (`QU-A-13`), given that the exclusion from selection reports is enforced by the application only | (a) approve; (b) approve with a distinguishing marker added by a later migration; (c) decline — tier D is scored without golds | **(a)**, moving to (b) if a package revision is opened anyway | (c) applies |

Explicitly **not** requested: any decision on D-28. The context design works with the recommended default of D-28 and equally if the owner decides otherwise (context §8).

## 7. Proposed tests (identifiers for a future N revision)

Prefixes are new and do not collide with existing test IDs. All run on generated text, fixtures and the 16 dev questions; none reads a held-out or supplemental case. They are proposed for N §3 and N §5, not for the gate checklists of N §7.

| ID | Layer | What it checks | Package |
|---|---|---|---|
| QU-U-01 | unit | protected-span detection per class; longest-span and priority rules; `10-K`, `FY2025` and a CAS number keep their class; a bare 10-digit amount is a number | WP-M6 |
| QU-U-02 | property | no derived artefact alters or cuts a protected span (RB-G4) | WP-M6 |
| QU-U-03 | unit | curated spelling map: exact keys only; CI check rejects chemical, metric, issuer and ticker entries | WP-M6 |
| QU-U-04 | unit | multi-sense abbreviations stay unexpanded without a second signal | WP-M6 |
| QU-U-05 | unit | period expression table → `TimeScope` and filters, incl. multi-year ranges, "as of", deictic years with a pinned reference date; unsupported forms → unavailable | WP-M6 |
| QU-U-10 | property | chemical tokens: no candidate is ever generated from or toward a token with chemical morphology; near-neighbour pairs stay distinct | WP-M6 |
| QF-U-01 | property | `qf.v1` identity property (RB-N2); 1,000-character limit; span-aware shortening | WP-M6 |
| QF-U-02 | unit | every `RetrievalFilters` value is a member of a resolved set; facet expected sections never become filters; an applied section filter is widened; an unknown accession or a model-written section code is rejected | WP-M6 |
| QU-U-06 | unit | issuer rules IR-1 … IR-16 on catalogue fixtures, incl. a co-registrant pair, a former ticker and a fuzzy match outside the selection | WP-M2 / M8a |
| QU-U-11 | unit | ticker–term collision (IR-15): asked without a marker, resolved with one | WP-M8a |
| QU-U-07 | contract | metric lexicon ↔ metric catalogue consistency | WP-M7 |
| QU-U-08 | unit | metric confusion vectors: non-equivalent, unsupported, near neighbours, family words, amount versus ratio | WP-M7 |
| QU-U-09 | unit | decomposition, deferral and budget reductions; the worked example of architecture §8.3 yields six steps with `QU-A-18` and four without | WP-M8a |
| QU-U-12 | unit | vocabulary provenance: every entry has a registered `source`; no `dev:` ID outside the 16 | WP-M6 |
| CLR-U-01 | unit | decision procedure, one vector per row of the slot table | WP-M8a |
| CLR-P-02 | property | convergence: every option's `resubmit_text` yields strictly fewer material ambiguities; at most three rounds | WP-M8a |
| AG-U-02 (extension) | unit | plan validation rejects values outside the resolved sets and plans that leave a planned sub-question without a step | WP-M8a |
| RB-N1, RB-N3 | structure / differential | the M6 runners do not import the understanding component; `annotate_only` equals `off` in decision, scope, planner input and tool requests | WP-M6, WP-M8a |
| RES-16 (proposed) | resilience | understanding step fails or times out → UI run proceeds as today; evaluation run records the degradation | WP-M8a |
| RES-17 (proposed) | resilience | clarification path ≤ 3 node executions and early-unavailable path = 5, with no model call when the rules decide | WP-M8a |
| CTX-U-01 | unit | frame derivation from existing columns, precedence and slot rules; examples A–F of the context design | WP-M8b |
| CTX-I-01 | integration | isolation: two sessions, interleaved turns, no shared slot | WP-M8b |
| CTX-I-02 | unit | the resolver is not invoked when the flag is off or the origin is `eval` | WP-M8b |
| EV-U-07 (proposed) | unit | selection-report and freeze code refuse runs carrying the robustness marker (evaluation plan §5.4) | WP-M6 |
| SEC-T-01 (extension) | security | robustness injection cases added to the regression corpus only after the final report (rule H8) | WP-M8a |

## 8. Risks

| ID | Risk | Mitigation |
|---|---|---|
| QU-RK-01 | Over-clarification makes the tool tedious | resolutions with disclosure; unnecessary-clarification rate measured; one question per response; at most three rounds |
| QU-RK-02 | A vocabulary entry or threshold causes a silent wrong resolution | closed vocabularies; exact-only chemical matching; collisions asked; disclosure of every non-name resolution |
| QU-RK-03 | Ticker tokens collide with ordinary words or product abbreviations | case-sensitive matching, explicit markers, and the collision rule IR-15 for every token that is also a term |
| QU-RK-04 | The planner prompt or output grows beyond what a small model handles (A-01, R-03) | compact enumerated block; `query_text` supplied by code; deterministic fallback yields the same plan; measured at M8 on dev |
| QU-RK-05 | Understanding does not fit the 1-second `ingress` budget | in-process vocabularies, one catalogue read, one indexed `query_run` read; degrade as defined in architecture §11.3 |
| QU-RK-06 | Held-out leakage through the robustness suite | no case is derived from a held-out or supplemental case; tier D is dev-only and database-guarded; rules H1–H9 |
| QU-RK-07 | The final partition's custody lock is weaker than the database lock | hash commitment, run manifest, custodian separation; a leak cannot reach the core benchmark; database track available (`QU-D-17`) |
| QU-RK-08 | Wrong inheritance in a follow-up | marker-or-ellipsis condition; latest contributing turn only; ask when the selection moved; disclosure; flag default off |
| QU-RK-09 | Compound questions spread the evidence budget too thin for a small context window | sub-question cap of four; deferral with follow-up offers; one broadened retrieval assumed |
| QU-RK-10 | Period filters are not executable against the development Qdrant payload | depends on AMB-08; the design targets the `RetrievalFilters` contract, not a payload |
| QU-RK-11 | Vocabularies go stale as the catalogue and the metric catalogue change | CI consistency checks; versioned files; issuer vocabulary is read from the catalogue, never copied |
| QU-RK-12 | Scope creep on the critical path | work packages add evidence, not gates; WP-M8b first to be deferred; nothing added after the agent freeze |
| QU-RK-13 | Residual benchmark contamination of the seed vocabularies | provenance register and check; `annotate_only` for the core evaluation; reporting label; `QU-D-16` |
| QU-RK-14 | A robustness dev run is mistaken for a selection run | run marker and `EV-U-07`; residual until a distinguishing marker exists in the schema (`QU-D-22`) |
