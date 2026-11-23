# Milestone and Implementation Mapping

**Status:** PROPOSAL. Not approved, not implemented. This document proposes where the work would sit in the existing milestone plan; it changes neither `O_MILESTONE_PLAN.md` nor any gate.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

---

## 1. The division that was proposed

| Label | Content |
|---|---|
| M6 / "PR #8" | query normalisation, intent understanding, entity and period resolution, retrieval query formulation |
| M8 / "PR #10" | conversational context, follow-up resolution, clarification, multi-turn planning |

A note on the PR numbers: the repository has pull requests #1–#5, and no document maps a milestone to a PR number. The numbers 8 and 10 are therefore treated as the owner's planning labels; the validation below is against **milestones**, which are defined (O §2, N §7).

## 2. What the milestone plan says

| Fact | Source |
|---|---|
| M6 = "Retrieval experiments and prompting baseline", built by stream B (`indexing`, `retrieval`, `finance`, `evaluation`, `guardrails`, `observability`) | O §2, F §8 |
| The M6 baseline is a fixed **non-agent** pipeline: "deterministic scope from the binding → `hybrid_retrieve` … and, for financial cases, `calculate_metric` from the binding's metric" | L §3.2 |
| Policy cases in M6 "go through the same `policy_gate` (deterministic)" | L §3.2 |
| Inside M6 nothing may be scored on held-out cases before the retrieval freeze, and the freeze fixes the configuration | O §3.1, H §2.2, L §3.4 |
| The retrieval freeze's fields are listed and do not include anything about the query text | `specs/chunking_experiments.v1.0.yaml` `frozen_fields` |
| Before the M6/M7 exit only the agent **skeleton** is allowed; "integrating real tools and prompts into the graph or tuning agent prompts" is not | O §2 |
| M7 owns the metric catalogue and `PeriodResolver`; D-19 (metric definitions) is open | O §2, F §2.6, decisions register |
| `resolve_mentions` belongs to `cii.catalogue`, stream A, delivered with the catalogue (M2) | F §1, F §2.1, F §8 |
| M8 = graph, nodes, tools, prompts, policy gate, critic, persistence; exit = RES-01…15, security tests, agent freeze, agent evaluation on 80 cases | O §2, N §7 |
| D-24, D-27, D-28, D-35, D-37 are open and needed by M8 | decisions register |
| "MVP treats each question independently" | I §11 |
| M6 and M8 are both on the critical path; a LangGraph checkpointer is in the *Deferred* class | O §2, O §3, O §1 |

## 3. Assessment

**The division is right in direction and wrong in two places.** It should not be adopted as stated.

| Proposed item | Proposed home | Finding | Recommended home |
|---|---|---|---|
| Query normalisation (N1–N4, protected spans, domain lexicon) | M6 | **Fits.** `InputGuard` is a stream-B module scheduled for M6–M7, and the M6 baseline already runs the deterministic policy gate | M6 |
| Retrieval query formulation (`qf.v1`) | M6 | **Fits, with a condition.** Anything that changes `query_text` changes what the retrieval freeze measures. Either the formulation is the identity in M6, or its version and the lexicon hashes become frozen fields (QU-D-09) | M6, identity by default |
| Intent understanding | M6 | **Does not fit as an integrated feature.** M6 has no consumer for an intent: the scoring profile comes from the errata overlay and the pipeline is fixed. The level-1 intent is chosen by the planner, which is M8, and O §2 forbids integrating prompts into the graph before the M6/M7 exit. The deterministic signal tables can be written and unit-tested earlier as pure code (the skeleton allowance) | library code from M6; integration M8 |
| Entity resolution — issuers | M6 | **Does not fit.** In M6 the issuer scope comes from the binding, so issuer resolution cannot be exercised or evaluated end to end. Its contract (`IssuerMention`) belongs to `cii.catalogue` and should be fixed before the catalogue read side is built | contract with M2; integration M8 |
| Entity resolution — metrics | M6 | **Does not fit.** The lexicon must be consistent with the metric catalogue, which is M7 and depends on D-19 | M7 |
| Period resolution | M6 | **Split.** Text → `TimeScope` is pure code and can be unit-tested from M6; resolving to an issuer's actual dates needs `PeriodResolver` (M7) | parser M6; issuer dates M7; integration M8 |
| Clarification | M8 | **Fits.** It is a policy-gate decision that already exists; it works for single-turn questions without any conversation state | M8, core |
| Multi-intent decomposition | not placed | belongs with the planner | M8, core |
| Conversational context and follow-up resolution | M8 | **Fits by module, but is new MVP scope** (I §11) and is not in the M8 exit criteria. It should not be able to delay the baseline-versus-agent comparison | M8 extension, behind a flag, after the single-turn gate; first to move to *Deferred* under O §5 rule 1 |
| "Multi-turn planning" | M8 | **Not recommended at all.** No plan should span turns: each turn is one bounded run. Deferred sub-questions and clarification replies are handled statelessly (context §5) | none |

Reasons, in order of weight:

1. **M6's protocol has no place for entity or intent resolution.** Building them there would mean either leaving them unused until M8, or changing the M6 baseline pipeline — which would alter the meaning of the frozen baseline that M8 is compared against (L §3.3).
2. **Freeze integrity.** A normalisation step that silently rewrites benchmark queries would make the retrieval freeze incomplete. The identity invariant (architecture §10.4) removes the problem without touching the sealed freeze fields.
3. **Dependencies.** Metric resolution depends on M7 and D-19; issuer resolution on the M2 catalogue contract; context on D-28 and on QU-D-02.
4. **Critical path.** M6 and M8 are both on it. The refinement adds to M6 only what M6 can itself measure (retrieval robustness to question wording) and keeps M8's existing exit criteria reachable without the context work.

## 4. Recommended work packages

```mermaid
flowchart LR
  D["Owner decisions QU-D-01 to QU-D-13<br/>and package revision"] --> W2["WP-M2 IssuerMention contract<br/>and resolve_mentions semantics"]
  D --> W6["WP-M6 normalisation, lexicons,<br/>qf.v1 identity, robustness suite frozen,<br/>R-level robustness runs"]
  D --> W7["WP-M7 metric lexicon with catalogue,<br/>period dates"]
  W2 --> W8A["WP-M8a single-turn understanding in the graph,<br/>decomposition, clarification,<br/>U and A level robustness"]
  W6 --> W8A
  W7 --> W8A
  W8A --> W8B["WP-M8b context resolver - flagged,<br/>only if QU-D-02 approved"]
  W8A --> W9["WP-M9 UI: notes, options, follow-up offers"]
  W8B --> W9
  W9 --> W10["WP-M10 robustness section of the report"]
```

| Package | Gate | Stream / module | Content | Depends on | Proposed exit evidence |
|---|---|---|---|---|---|
| WP-0 | before M2 contract work | owner + architecture | decisions of §6; a versioned package revision carrying the amendments of §5 | this proposal | revision approved through the Q checklist |
| WP-M2 | M2 | A — `cii.catalogue` | `IssuerMention` / `IssuerCandidate` shape; `resolve_mentions` returning candidates by match class (names, current tickers, CIK, derived short names, fuzzy); relationship lookups | WP-0, `QU-A-01`, `QU-A-17` | unit tests on catalogue fixtures; no hard-coded issuers |
| WP-M6 | M6 | B — `cii.guardrails`, `cii.retrieval`, `cii.evaluation` | `InputGuard` N1–N2 and the domain lexicon; annotation N3–N4; `qf.v1` with the identity invariant; text → `TimeScope` parser and intent-signal tables as pure code; robustness suite rendered and frozen at M6 entry; R-level robustness runs (dev, then locked under the retrieval freeze) | WP-0; M5 bindings | protected-span and identity tests green; robustness manifest hash recorded before the first experiment run; R-level table in the M6 report |
| WP-M7 | M7 | B — `cii.finance` | metric lexicon file and its consistency check against the metric catalogue; family default sets; period resolution to issuer dates through the existing `PeriodResolver` | D-19, QU-D-06 | consistency check in CI; metric-confusion unit vectors |
| WP-M8a | M8 (core) | joint — `cii.agents`, `cii.guardrails` | understanding record in `ingress`; extended `ScopePolicy` rules (five outcomes); planner hint block, extended plan validation, decomposition, early-unavailable fast path; executor uses `qf.v1`; U- and A-level robustness on dev during tuning; understanding configuration added to the agent freeze; locked robustness run once | M6 and M7 exits (existing rule); WP-M2 | RES-01…15 unchanged and green; hard gates RB-G1…G5, G7; neutrality RB-N1…N3; robustness report |
| WP-M8b | M8 (extension) | joint — `cii.agents` | context resolver, frame derivation from `query_run`, slot rules, isolation tests; flag default off | QU-D-02; WP-M8a exit | RB-G6; context metrics on categories 9–10; core agent evaluation re-confirmed identical with the flag off |
| WP-M9 | M9 | UI | interpretation notes above the answer; clarification options as buttons; follow-up offers; "scope used" line | `QU-A-15` | E2E smoke cases for a clarification and an interpreted answer |
| WP-M10 | M10 | report | robustness section, separate from the 80-case and 20-case results | — | report |

Rules that keep the plan intact:

* **No gate is moved and no existing exit criterion is weakened.** Each package only adds evidence.
* **Baseline-before-agent ordering is unchanged** (O §2, "never descoped" list of O §5): nothing in WP-M6 integrates a prompt or a tool into the graph.
* **Descoping order if time runs short**, consistent with O §5: WP-M8b first; then A-level robustness beyond a minimal sample; then abbreviation expansion (identity formulation stays); then fuzzy issuer matching (exact matching and clarification stay). Never descoped: protected spans, validation of every identifier and filter, the two "no silent substitution" gates.

## 5. Amendments a future package revision would need

Nothing below is done by this proposal. The sealed package states that any change to its normative documents needs "a separately versioned package revision and a regenerated package manifest" (`FORWARD_LOOKING_EVALUATION_RATIONALE.md` §7).

| ID | Document | Amendment | Needed for | Kind |
|---|---|---|---|---|
| QU-A-01 | F §4.2, §4.8, new §4.x | specify `InputCheck`, `IssuerMention`; add the `QuestionUnderstanding` family; minor `CONTRACT_VERSION` bump (F §7) | all | additive |
| QU-A-02 | I §3 | `AgentState.understanding` (optional) | WP-M8a | additive |
| QU-A-03 | F §4.8 | `AnswerEnvelope.interpretation`, `.clarification`, follow-up offers (optional) | WP-M8a, WP-M9 | additive |
| QU-A-04 | I §4.2, §4.3, §5 | ingress understanding steps; plan validation against resolved sets; decomposition rule; early-unavailable fast path | WP-M8a | behavioural |
| QU-A-05 | I §11, ADR-0011 decision 7 | replace "each question independently" by the bounded slot-inheritance rule; keep "no conversational memory is sent to the model" | WP-M8b | scope change — QU-D-02 |
| QU-A-06 | ADR-0011 decision 9, I §4.2, J §5 | mention-derived run scope | WP-M8a | behavioural — QU-D-04 |
| QU-A-07 | F §4.7 | optional `RetrievalRequest.lexical_query_text` | only if expansion is to differ between dense and lexical queries | additive, optional |
| QU-A-08 | `specs/trace_schema.v1.0.yaml`, L §7.1 | understanding attributes on `node.ingress`, `node.policy_gate`, `node.planner` | observability | additive |
| QU-A-09 | `specs/chunking_experiments.v1.0.yaml` `frozen_fields`, L §3.4 | formulation version and lexicon hashes in the retrieval freeze; understanding configuration in the agent freeze | any non-identity formulation; WP-M8a | freeze contents — QU-D-09 |
| QU-A-10 | conventions §3.6a, §3.7 | optional codes: a degraded-understanding marker; whether unavailability reason codes become `WarningCode` values | diagnostics | enum — optional |
| QU-A-11 | E §3.10 and a new migration after `0014` | optional `query_run.understanding jsonb` (`qu.v1`) | only QU-D-08 option B | DDL — optional |
| QU-A-12 | N §3, §5, §7 | test IDs and gate evidence of §7 below | all | additive |
| QU-A-13 | L (new section), L §6 | robustness protocol, reporting rule, failure codes | evaluation | additive |
| QU-A-14 | M | `cii/agents/understanding/`, `cii/agents/context.py`, `cii/retrieval/formulation.py`, lexicon files under `config/`, `docs/evaluation/robustness/` | all | additive |
| QU-A-15 | J §5 | rendering of notes, clarification options and follow-up offers | WP-M9 | additive |
| QU-A-16 | K §3, §10 | lexicon integrity and context isolation as threats with tests | security record | additive |
| QU-A-17 | F §2.1, G §4.2 | `resolve_mentions` semantics: candidates, match classes, derived short names | WP-M2 | behavioural |

Only QU-A-10 and QU-A-11 would touch an enumeration or the schema, and both are optional. The default path needs **no DDL change, no new enum value, no new graph node, no new tool and no new model-call purpose**.

## 6. Owner decisions needed

Identifiers are prefixed `QU-D-` so that they cannot collide with the sealed register (`D-01` … `D-41`). None is decided by this proposal.

| ID | Decision | Options | Recommended default | If left open |
|---|---|---|---|---|
| QU-D-01 | Accept this proposal as input to a package revision | accept / accept with changes / reject | accept with changes recorded in the revision | no contract can be fixed; WP-M2 risk of rework |
| QU-D-02 | Conversational context in the MVP (changes I §11) | (a) none; (b) bounded slot inheritance behind a flag, default off | **(b)**, as WP-M8b, after the single-turn gate | follow-ups are treated as independent questions (today's behaviour) |
| QU-D-03 | Milestone division | as originally proposed / as refined in §3–§4 | **refined** | intent and entity work lands in M6 with no way to evaluate it |
| QU-D-04 | Issuers named outside the session selection (ADR-0011 decision 9) | (a) strict, clarification offering a selection change; (b) mention-derived scope for uniquely resolved, research-ready issuers | **(b)** | (a) applies; named companies need a prior selection |
| QU-D-05 | Short name matching a co-registrant group | (a) always ask; (b) select the registrant in the selection, else the single listed registrant, and disclose | **(b)** | (a) applies |
| QU-D-06 | Metric lexicon: surface forms, `non_equivalent` and `unsupported` lists, family default sets | approve / edit | approve together with D-19 | family words lead to clarification instead of a disclosed default |
| QU-D-07 | Representation of whole-request unavailability | (a) existing `allow` + empty plan → `abstained`; (b) new `PolicyDecision` value | **(a)** | (a) applies; no enum change |
| QU-D-08 | Persistence of the understanding record | (A) not persisted, trace attributes only; (B) `query_run.understanding jsonb` | **(A)** for the MVP | (A) applies; context frame has no facet, clarification replies only through options |
| QU-D-09 | Freeze coverage of question understanding | (a) identity formulation in M6, understanding configuration only in the agent freeze; (b) also add formulation version and lexicon hashes to the retrieval freeze | **(a)**, moving to (b) only if dev runs show that expansion helps | (a) applies |
| QU-D-10 | Do `needs_clarification` runs count against the 20-per-hour session limit | count / do not count | do not count (no model call is made) | they count, as today |
| QU-D-11 | Robustness suite: create it; size; location; storage option A (file) or B (database-enforced); author and reviewer | see evaluation plan §3–§5 | create; 220 cases; option **A**; a reviewer other than the author for every rendered case | no robustness evidence |
| QU-D-12 | Robustness targets | set now / set after the first dev baseline | **after the dev baseline**; hard gates RB-G1…G7 apply from the start | only hard gates apply |
| QU-D-13 | Acknowledge dependencies decided elsewhere: Qdrant payload reconciliation (AMB-08, PR #5 branch), D-28, D-19, D-10, D-12 | — | no action here; this design must be re-checked when each is decided | period and section filters cannot be executed against the development collection as specified (QU-G-14) |

Explicitly **not** requested: any decision on D-28. The context design works with the recommended default of D-28 and equally if the owner decides otherwise (context §8).

## 7. Proposed tests (identifiers for a future N revision)

Prefixes are new and do not collide with existing test IDs.

| ID | Layer | What it checks | Package |
|---|---|---|---|
| QU-U-01 | unit | protected-span detection per class; overlap precedence | WP-M6 |
| QU-U-02 | property | no derived artefact alters a protected span (RB-G4) | WP-M6 |
| QU-U-03 | unit | spelling candidate conditions; nothing accepted across vocabulary classes | WP-M6 |
| QU-U-04 | unit | multi-sense abbreviations stay unexpanded without a second signal | WP-M6 |
| QU-U-05 | unit | period expression table → `TimeScope`; unsupported forms → unavailable | WP-M6 |
| QF-U-01 | property | `qf.v1` identity invariant; length caps | WP-M6 |
| QF-U-02 | unit | every `RetrievalFilters` value is a member of a resolved set; an unknown accession or a model-written section code is rejected | WP-M6 |
| QU-U-06 | unit | issuer rules IR-1 … IR-14 on catalogue fixtures, incl. a co-registrant pair and a ticker that is also a word | WP-M2 / M8a |
| QU-U-07 | contract | metric lexicon ↔ metric catalogue consistency | WP-M7 |
| QU-U-08 | unit | metric confusion vectors: non-equivalent, unsupported, one-edit neighbours, families | WP-M7 |
| QU-U-09 | unit | decomposition and budget reductions; the worked example of architecture §8.3 yields five steps | WP-M8a |
| CLR-U-01 | unit | decision procedure, one vector per row of the slot table; the one-clarification bound | WP-M8a |
| AG-U-02 (extension) | unit | plan validation rejects values outside the resolved sets | WP-M8a |
| RES-16 (proposed) | resilience | understanding step fails or times out → run proceeds as today | WP-M8a |
| RES-17 (proposed) | resilience | clarification path ≤ 3 node executions, no model call; early-unavailable path = 5 | WP-M8a |
| CTX-U-01 | unit | frame derivation, precedence and slot rules; examples A–E of the context design | WP-M8b |
| CTX-I-01 | integration | isolation: two sessions, interleaved turns, no shared slot; evaluation-origin runs neither read nor contribute | WP-M8b |
| SEC-T-01 (extension) | security | robustness injection cases, added to the regression corpus only under rule H4 | WP-M8a |
| RB-* | evaluation | gates and invariants of the evaluation plan §7 | WP-M6, M8a, M8b |

## 8. Risks

| ID | Risk | Mitigation |
|---|---|---|
| QU-RK-01 | Over-clarification makes the tool tedious | defaults with disclosure; unnecessary-clarification rate measured; one question per turn |
| QU-RK-02 | A lexicon entry or threshold causes a silent wrong resolution | closed vocabularies; uniqueness conditions; hard gates RB-G1, RB-G2; disclosure of every non-exact resolution |
| QU-RK-03 | Ticker tokens collide with ordinary words | case-sensitive matching, explicit markers, exact current observations only |
| QU-RK-04 | The planner prompt grows beyond what a small model handles (A-01, R-03) | compact enumerated block inside the existing budget; measured at M8 on dev; the deterministic fast path and fallback remain |
| QU-RK-05 | Understanding does not fit the 1-second `ingress` budget | in-process lexicons, one catalogue read, one indexed `query_run` read; degrade to today's behaviour |
| QU-RK-06 | Held-out leakage through variants of held-out questions | derived partition; rules H1–H8 |
| QU-RK-07 | File-based robustness lock is weaker than the database lock | run manifests, review, option B available |
| QU-RK-08 | Wrong inheritance in a follow-up | marker-or-ellipsis condition; latest contributing turn only; disclosure; flag default off |
| QU-RK-09 | Compound questions spread the evidence budget too thin for a small context window | sub-question cap of four; budget reductions; deferral with follow-up offers |
| QU-RK-10 | Period and section filters are not executable against the development Qdrant payload | depends on AMB-08; the design targets the `RetrievalFilters` contract, not a payload |
| QU-RK-11 | Lexicons go stale as the catalogue and the metric catalogue change | CI consistency checks; versioned files; issuer vocabulary is read from the catalogue, never copied |
| QU-RK-12 | Scope creep on the critical path | work packages add evidence, not gates; WP-M8b first to be deferred |
