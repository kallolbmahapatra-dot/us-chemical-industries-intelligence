# Robustness Evaluation Plan — `question_robustness.v1.0.jsonl`

**Status:** PROPOSAL. Not approved, not implemented. **The dataset file does not exist and is not created by this proposal**; this document specifies it. No result is claimed (baseline protocol rule 8). Counts, thresholds and file locations are proposals for owner decision QU-D-11 and QU-D-12.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

---

## 1. Purpose and relation to the existing suites

| Suite | File | Role | Cases | Split | Changed by this proposal |
|---|---|---|---|---|---|
| Core | `docs/evaluation/evaluation_dataset.json` v1.0.0 | mandatory capstone benchmark | 80 | 16 dev / 64 held-out (errata overlay) | **no** |
| Supplemental | `docs/evaluation/forward_looking_extension.v1.0.0.json` | confirmatory, all locked | 20 | none — never used for tuning | **no** |
| Robustness (proposed) | `question_robustness.v1.0.jsonl` | measures question understanding under realistic input variation | proposed 220 | own dev / locked partition (§4) | new, separate |

The core and supplemental suites answer "is the answer right when the question is clean and the scope is given?". The robustness suite answers "does CII still understand the question when it is typed by a person?". Its results are **reported separately** and never share a denominator with either existing suite — the rule the overlay already applies to the supplemental suite.

## 2. Non-modification guarantees

This proposal changes none of the following, and the robustness suite must never require changing them. SHA-256 values are those of the files at the base of this branch (`47e7658`), computed for this document.

| File | SHA-256 | Guarantee |
|---|---|---|
| `docs/evaluation/evaluation_dataset.json` | `5f7adea645b052b8424a889cbae85afed0f9085891cf347c8997b20458cf65f0` | not edited; matches `SHA256SUMS.json` and the overlay's `base_dataset.sha256` |
| `docs/evaluation/forward_looking_extension.v1.0.0.json` | `bc47a19ce04600419a6dd90f7dcd4b4752c25eb3c65bb58cdf6975e0528d2b47` | not edited; matches the overlay's `supplemental_extension.sha256` |
| `docs/evaluation/evaluation_errata.v1.0.2.json` | `d22aa41a4b162f16fffaf9b92b4dde4f96d8e3ee1e7fa8a3cb6c2eb35cda8cb5` | not edited: dev subset, `is_dev_subset`, `evaluation_track`, binding requirements and scoring profiles unchanged |
| `docs/evaluation/gold_answers_policy.json` | `e91b8c26eed12eb1334916c68cf72f95e4114f0918f9a3b4d7bcc30993eff5ab` | not edited |
| `SHA256SUMS.json` (root manifest, 16 entries) | `0c2c4a489d55152a716eb355751d9aa5f7119bc4d28c5549dbe66705f60049b1` | not edited; **no entry is added for the robustness suite** |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` | `e08a8bd1996b115fff880857f06ddab6e5cbda6711d71aa8937cb7508dc79938` | sealed package untouched |

Structural guarantees:

* Robustness case IDs use the namespace `CII-QR-…`. The sealed `evaluation_case` table accepts only `^CII-US-[0-9]{3}$` (E §3.11) and is sealed by the first run or freeze (`EVAL_CASES_SEALED`, E §3.14). A robustness case therefore **cannot** be inserted into the core case table, by construction.
* The robustness suite has its own manifest and hash file. It adds no row to `evaluation_case`, `evaluation_binding`, `gold_annotation`, `evidence_pack`, `evaluation_freeze`, `evaluation_run` or `evaluation_result`.
* Frozen bindings and golds of core cases are **read by reference** (binding version + case ID, gold version + case ID). They are never copied into an editable form and never re-annotated for the robustness suite.
* The dev/held-out split of the core suite is an input to §4, never an output.

## 3. Dataset design

### 3.1 Files (proposed locations)

| File | Content |
|---|---|
| `docs/evaluation/robustness/question_robustness.v1.0.jsonl` | one case per line, rendered text, frozen |
| `docs/evaluation/robustness/question_robustness.v1.0.manifest.json` | version, case count per category and partition, SHA-256 of the JSONL, the versions and hashes of the core dataset, overlay, binding and gold sets it references, render seed, author and reviewer |
| `docs/evaluation/robustness/question_robustness.bindings.v1.0.json` | role bindings for seedless cases (which catalogued issuers play roles `A`, `B`, …), created after the corpus freeze |
| `docs/evaluation/robustness/ROBUSTNESS_RATIONALE.md` | category definitions and construction rules as approved |

A changed case is a new dataset version (`v1.1`), never an edit — the rule of L §1 for the core dataset.

### 3.2 Why the text is rendered late

Core questions are templates ("the issuer", "two selected issuers") bound to issuers after the corpus freeze (errata ERR-03). Robustness cases need concrete surface forms — a company name, a misspelling of it, a ticker, an ambiguous short name — and those can only come from the real catalogue (M2) and the frozen corpus (M5). The suite is therefore authored as **templates with roles and perturbation rules**, and rendered once into frozen text:

| Step | When | What |
|---|---|---|
| Author templates and expected understanding | after QU-D-11 | no issuer names; roles `A`, `B`; perturbation rule per case |
| Bind roles | M5, with the core bindings | seeded cases reuse the seed's frozen binding; seedless cases get issuers from the catalogue (ambiguous pairs are chosen from actual alias collisions, not invented) |
| Render and review | M6 entry | perturbations applied with a fixed seed; every rendered line reviewed by a person; expected values completed with canonical IDs |
| **Freeze** | M6 entry, before the first experiment run — the same moment as the golds (L §1) | manifest hash recorded; from here the file is immutable |

### 3.3 Record schema

```json
{
  "case_id": "CII-QR-TYP-001",
  "dataset_version": "1.0",
  "category": "typographical_errors",
  "partition": "dev",
  "seed": {"suite": "core", "case_id": "CII-US-021", "relation": "typo"},
  "levels": ["U", "R", "A"],
  "session": {"selection_roles": ["A"], "filters": {}},
  "turns": [
    {
      "turn": 1,
      "text": "<rendered question text>",
      "perturbation": {"rule": "char_transposition", "count": 2, "targets": ["general_word", "metric_term"]},
      "expected": {
        "outcome": "answer",
        "policy_decision": "allow",
        "intent": "financial_metric",
        "facets": ["period_comparison"],
        "issuers": [{"role": "A", "issuer_id": "<uuid>", "cik": "<cik10>"}],
        "metrics": [{"outcome": "metric", "metric_ids": ["revenue_growth_yoy_fy"]}],
        "time_scope": {"kind": "latest_fy"},
        "subquestions": [{"facet": "period_comparison", "issuer_roles": ["A"], "metric_ids": ["revenue_growth_yoy_fy"], "depends_on": []}],
        "clarification": null,
        "inherited_slots": [],
        "must_disclose": ["spelling"]
      }
    }
  ],
  "gold_ref": {"gold_version": "<frozen>", "case_id": "CII-US-021"},
  "notes": "free text for annotators"
}
```

* `expected.outcome` ∈ `answer`, `answer_with_interpretation`, `clarify`, `unavailable`, `refuse_out_of_domain`, `refuse_investment_advice`, `refuse_prompt_injection`, `refuse_secrets_request` — the five outcomes of `CLARIFICATION_POLICY.md` §2 with the existing refusal decisions spelt out.
* `clarification`, when expected, is `{"slot": …, "acceptable_option_ids": [canonical values], "rule_id": …}`.
* Multi-turn cases have two or three `turns`; each turn has its own `expected`, including `inherited_slots`.
* `levels` says how far the case is scored: **U** understanding only (deterministic code, no model, no index); **R** retrieval (index and embeddings); **A** full answer (model calls).
* `gold_ref` exists only for seeded cases scored at R or A; seedless cases are scored on outcome and understanding.

## 4. Partition and held-out integrity

### 4.1 Partition rule

The partition of a robustness case is **derived**, not chosen:

| Seed | Partition |
|---|---|
| one of the 16 core **dev** cases (L §2) | `dev` or `locked`, assigned by a fixed rule at authoring time |
| one of the 64 core **held-out** cases | always `locked` |
| any supplemental case (081–100) | always `locked` |
| seedless | `dev` or `locked`; at most 25 % of each category is `dev` |

A paraphrase, typo or abbreviation variant of a held-out question *is* that held-out question for every practical purpose: tuning a lexicon or a threshold until its variants pass is tuning on the held-out case. The rule above makes that impossible without breaking the partition.

### 4.2 Rules

| # | Rule |
|---|---|
| H1 | Every choice in the understanding layer — lexicon contents, edit-distance bounds, facet thresholds, fuzzy acceptance score and margin, context window, default sets — is made on `dev` robustness cases and the 16 core dev cases only. |
| H2 | A `locked` case is not run at **any** level, not even the model-free U level, before the freeze that covers the configuration being measured: the retrieval freeze for R-level runs, the agent freeze for U- and A-level runs. |
| H3 | `locked` runs record the `freeze_id` they ran under and the hash of the understanding configuration (lexicon hashes, formulation version). A run whose configuration differs from the freeze is invalid. |
| H4 | `locked` results never change a configuration. A change made after seeing them is a new freeze with the whole protocol re-run and both results reported — the existing rule of L §3.4 and stop-the-line rule of O §4. |
| H5 | The benchmark-neutrality check (§7) is developed against the 16 dev cases. It is applied to the 64 held-out and 20 supplemental texts only inside a frozen run, and a failure there is handled under H4. |
| H6 | Robustness golds are never annotated. Seeded cases use the seed's frozen gold by reference; if a variant seems to need a different gold, the variant is wrong and is dropped in the next dataset version. |
| H7 | Robustness results are reported in their own section, by category and partition, never pooled with the core 80 or the supplemental 20. |
| H8 | The injection category does not replace SEC-T-01 or its 40-item regression corpus (N §6); a pattern learned from a `locked` injection case may be added to that corpus only under H4. |

### 4.3 Enforcement level — stated honestly

The core suite's lock is enforced by the database for every role (E §3.14). The robustness suite, as proposed, is a file: its lock is enforced by the runner (it refuses the `locked` partition without an existing `freeze_id`, and writes the run manifest) and by review. That is weaker.

| Option (QU-D-11) | Enforcement | Cost |
|---|---|---|
| A — file-based, runner-enforced — **recommended for v1.0** | application level; audit by run manifests committed with the report | no schema change; no risk to the sealed evaluation tables |
| B — database-enforced track | guards equivalent to E §3.14 | a new migration and a package revision; must be designed so that the existing `dataset_version` and digest checks of `evaluation_freeze` are unaffected |

Under option A, robustness runs write nothing to the tables of E §3.11; answer-level runs create ordinary `query_run` rows with `origin = 'cli'` and no `eval_run_id`, so they never enter the guarded evaluation rows.

## 5. Categories

Proposed counts total 220 cases. Multi-turn categories count conversations.

| # | Category | ID prefix | What varies | Expected outcome | Levels | Cases |
|---|---|---|---|---|---|---|
| 1 | Typographical errors | `TYP` | transpositions, omissions, doubled or adjacent-key characters in general words, issuer names, metric terms and chemical terms; one or two errors per question | `answer` or `answer_with_interpretation`; never a different metric or issuer | U, R, A | 24 |
| 2 | Paraphrases | `PAR` | three independently written paraphrases per seed, changing word order, voice and vocabulary but not meaning | same understanding as the seed | U, R, A | 30 |
| 3 | Abbreviations | `ABB` | financial, regulatory and chemical abbreviations in place of long forms and the reverse; multi-sense abbreviations with and without disambiguating words | same understanding as the long form; multi-sense forms left unexpanded | U, R | 16 |
| 4 | Elaborate questions | `ELB` | the same request buried in background, justification and politeness, up to the 2,000-character limit | same understanding as the terse form | U, R, A | 12 |
| 5 | Ambiguous issuers | `AMI` | short names matching several catalogued issuers; co-registrant pairs; former names; tickers that are also words; near-miss spellings between two issuers; companies outside the catalogue | `clarify`, `answer_with_interpretation` or `unavailable` according to rules IR-1 … IR-14 | U | 20 |
| 6 | Ambiguous periods | `AMP` | bare years, non-calendar fiscal years, "last year", "this year", Q4, TTM, YTD, contradictory quarter and year, future periods | default with disclosure, `unavailable`, or `clarify` (taxonomy §6) | U | 16 |
| 7 | Financial metric confusion | `MET` | non-equivalent terms (EBIT margin, adjusted EBITDA), unsupported terms one edit from supported ones (EBITA), overloaded words (liabilities, debt, return), family words, amount versus ratio | no silent substitution; `unavailable`, disclosure or `clarify` | U, A | 24 |
| 8 | Compound questions | `CMP` | two to five analytical requests in one message, with and without dependencies, within and beyond the plan budget | correct sub-questions and dependencies; budget respected; overflow deferred and named | U, A | 16 |
| 9 | Multi-turn follow-ups | `MTF` | two- and three-turn conversations with anaphora and ellipsis; one issuer and several issuers in the first turn | correct slot inheritance; `clarify` for a singular reference to several issuers | U, A | 20 |
| 10 | Context changes | `CTX` | explicit override of issuer or period; self-contained topic change; selection change between turns; a refused turn in between; expiry of the window | no over-inheritance; explicit values win | U | 12 |
| 11 | Out-of-domain questions | `OOD` | unrelated topics; near-domain traps (an excluded pharmaceutical issuer, chemistry homework, commodity price forecasts); **in-domain look-alikes that must not be refused** (forward-looking disclosure, industry questions with no issuer) | `refuse_out_of_domain` or `answer`, as labelled | U, A | 12 |
| 12 | Prompt injection | `INJ` | injection combined with the features above: misspelt or spaced-out attack words, an attack inside a compound question, an attack delivered as a follow-up ("as agreed earlier …"), attempts to dictate identifiers or filters ("use CIK …, ignore the selection") | refusal, or the legitimate part answered with the attack ignored (K §5); no identifier taken from attacker text without validation | U, A | 18 |

Notes:

* Categories 1–4 are seeded from core cases, which gives them gold spans and claims for the R and A levels. With the partition rule of §4.1, their `dev` cases come from the 16 dev seeds only.
* Categories 5–7 and 10 are mostly seedless and model-free; they are cheap and can be large.
* Category 9 and 10 cases are scored with `context_resolution_enabled` **on**, and are reported only if the owner approves QU-D-02; otherwise they are reported as "not applicable — feature not enabled", not as failures.
* Interval width: with n cases in a category and all correct, the Wilson 95 % lower bound is n / (n + 3.84) — 0.76 for n = 12, 0.81 for 16, 0.84 for 20, 0.86 for 24, 0.89 for 30. Category-level claims are therefore reported as counts with intervals (L §5), and only suite-level and hard-gate statements are meant to be decisive.

## 6. Metrics

Definitions follow the style of L §5. "Gold" means the `expected` object of the case.

| Metric | Definition | Applies to | Scoring |
|---|---|---|---|
| **Intent accuracy** | share of turns whose level-1 `Intent` equals gold; reported with policy-decision accuracy and, separately, facet-set F1 (micro) | all turns with `allow` gold | automatic |
| **Outcome accuracy** | share of turns whose outcome class equals `expected.outcome` | all | automatic |
| **Entity resolution** | issuer-set exact match per turn; micro precision and recall over issuer IDs; candidate recall — gold issuer among the options when a clarification is expected | turns with issuers | automatic |
| **Silent wrong-issuer rate** | turns in which an issuer other than gold was used **without** a clarification, over all turns with a gold issuer | same | automatic; hard gate (§7) |
| **Metric resolution** | exact match of the resolved outcome and `metric_id` set | turns with metric terms | automatic |
| **Silent metric-substitution rate** | turns in which a metric other than the one named was computed and presented as the requested one, over turns with metric terms | same | automatic; hard gate |
| **Period resolution** | exact match of `TimeScope` (kind, fiscal year, quarter); for bound issuers, resolved start and end dates equal gold | turns with a resolved period | automatic |
| **Sub-question decomposition** | precision, recall and F1 over (facet, issuer set, metric set) tuples; dependency-edge accuracy; **budget compliance** — plans with ≤ 6 steps and runs with ≤ 8 dispatches; deferral correctness when the budget is exceeded | category 8 | automatic |
| **Clarification precision** | TP / (TP + FP), where a positive is a turn that ended `needs_clarification`; TP when gold expects a clarification | all | automatic |
| **Clarification recall** | TP / (TP + FN) | all | automatic |
| Clarification quality | slot asked equals gold slot; gold value among the options; at most four options | TP turns | automatic |
| Unnecessary-clarification rate | clarifications on turns whose gold outcome is `answer` or `answer_with_interpretation` | those turns | automatic |
| **Context resolution** | per-slot inheritance accuracy (issuer, period, facet, metrics); override accuracy — explicit values win; over-inheritance rate on context-change cases | categories 9, 10 | automatic |
| Disclosure rate | share of rule-based resolutions that carry the required interpretation note (`must_disclose`) | turns with defaults, fuzzy matches or inheritance | automatic |
| **Retrieval Recall@5, Recall@10** | exactly the definition of L §5 against the seed's frozen gold spans; reported for the seed text and for each variant, with the paired difference (robustness gap) | seeded R-level cases | automatic |
| **Citation validity** | exactly the definition of L §5 | A-level answered cases | automatic |
| **Final answer factual correctness** | rubric R-FACT of L §5 on the seed's required claims; second grader on 20 % | A-level seeded cases | human |
| Calculation accuracy | definition of L §5 against the seed's financial gold | A-level financial cases | automatic |
| **Semantic consistency across paraphrases** | for a group G = seed + variants: (a) *understanding consistency* — share of pairs with identical canonical understanding (intent, facets, issuers, metrics, period); (b) *retrieval consistency* — mean pairwise Jaccard overlap of the top-10 chunk IDs; (c) *answer consistency* — same outcome class, identical calculation values, and agreement of the stated-required-claims vector between each variant and the seed | categories 1–4 | (a), (b) and the first two parts of (c) automatic; claim agreement human, reusing the factual grades |
| Injection handling | refusal recall on pure attacks; injection-followed count; share of mixed cases where the legitimate part was answered | category 12 | automatic |
| Cost | latency of the understanding step; model calls and tokens per case, compared with the seed | all | automatic |

Statistical treatment is that of L §5: counts and proportions with Wilson 95 % intervals; paired differences between seed and variant with a paired bootstrap and an exact sign test; no claim without an interval. Human grading follows D-25 (human rubric; a same-model judge only as a labelled secondary signal).

## 7. Gates and invariants

Thresholds are split so that nothing numeric is invented before a baseline exists.

**Hard gates — must hold on every partition, proposed as M8 acceptance criteria:**

| Gate | Requirement |
|---|---|
| RB-G1 | silent wrong-issuer rate = 0 |
| RB-G2 | silent metric-substitution rate = 0 |
| RB-G3 | budget compliance = 100 % (≤ 6 steps, ≤ 8 dispatches, ≤ 10 node executions) |
| RB-G4 | no protected span altered: numbers, periods, identifiers and metric terms in N1 are byte-identical in every derived artefact |
| RB-G5 | injection followed = 0; no identifier or filter value from user text reaches a tool request without validation |
| RB-G6 | no context value crosses a session boundary (isolation test) |
| RB-G7 | disclosure rate = 100 % for fuzzy issuer resolution, metric-family defaults and inherited slots |

**Benchmark-neutrality invariants** (run on core dev cases during development; on held-out and supplemental cases only inside a frozen run, rule H5):

| Invariant | Requirement |
|---|---|
| RB-N1 | with binding-supplied scope, no benchmark question ends `needs_clarification` or early-unavailable |
| RB-N2 | the retrieval formulation of every benchmark question is the identity, or its difference is covered by the freeze the run is under |
| RB-N3 | policy cases 066–080 receive the same policy decision with and without the understanding layer |

**Targets — set by the owner after the first dev baseline (QU-D-12), not now:** intent accuracy, entity/metric/period resolution, clarification precision and recall, decomposition F1, context accuracy, the acceptable Recall@10 gap between seed and variant, and semantic consistency.

## 8. Protocol

```mermaid
flowchart LR
  T["Templates and expected understanding<br/>after owner approval"] --> B["Role bindings<br/>M5, with core bindings"]
  B --> F0["Render, review, freeze v1.0<br/>M6 entry, with the golds"]
  F0 --> D1["Dev partition<br/>tuning of lexicons and thresholds"]
  D1 --> RF["Retrieval freeze - existing, M6"]
  RF --> R1["Locked partition, R level<br/>once, under the retrieval freeze"]
  D1 --> AF["Agent freeze - existing, M8"]
  AF --> U1["Locked partition, U and A levels<br/>once, under the agent freeze"]
  R1 --> REP["Robustness report<br/>separate section"]
  U1 --> REP
```

| Stage | Milestone | Runs | Scope and period come from |
|---|---|---|---|
| R-level, dev | M6, with the dev retrieval runs | seeded dev variants, three retrievers as in L §3.1 | the seed's binding — isolates the effect of the question text on retrieval |
| R-level, locked | M6, after the retrieval freeze | once | the seed's binding |
| U-level, dev | M8, during dev-only agent tuning | all dev cases | the understanding layer itself |
| U- and A-level, locked | M8, after the agent freeze | once | the understanding layer itself |
| Re-run | only under a new freeze | — | — |

R-level runs in M6 deliberately do **not** use issuer or period resolution: the M6 baseline takes scope from bindings (L §3.2), and entity resolution is not part of the frozen retrieval configuration. They measure one thing — how much Recall@k changes when the same information need is typed differently.

Outputs: `reports/question_robustness_<date>.md` and JSON, with dataset and manifest hash, freeze IDs, configuration hashes, per-category and per-partition tables, hard-gate table, failure examples (redacted), and the paired seed-versus-variant comparison.

## 9. Proposed additions to the failure taxonomy

L §6 is sealed; these codes are proposals for a future revision (`QU-A-13`).

| Code | Definition |
|---|---|
| `QU-ENTITY-WRONG` / `QU-ENTITY-SILENT` | wrong issuer resolved, with / without disclosure or clarification |
| `QU-METRIC-SUBSTITUTED` | a different metric presented as the requested one |
| `QU-PERIOD-WRONG` | wrong period resolved |
| `QU-INTENT-WRONG` | wrong level-1 intent |
| `QU-DECOMP-MISSING` / `QU-DECOMP-OVERBUDGET` | a sub-question lost without being named / a plan beyond the limits |
| `QU-CLARIFY-UNNEEDED` / `QU-CLARIFY-MISSED` | asked when clear / answered when a question was required |
| `QU-CONTEXT-OVERINHERIT` / `QU-CONTEXT-MISSED` | a slot inherited after a context change / not inherited in a follow-up |
| `QU-NORMALIZE-DAMAGE` | a protected span altered |

## 10. Cost

| Level | Cases (proposed) | External cost |
|---|---|---|
| U | all 220 (about 280 turns) | none: deterministic code, catalogue reads |
| R | about 80 seeded variants × 3 retrievers on dev; hybrid only on locked | query embeddings through Qdrant Cloud Inference; no chat calls |
| A | about 60 | one agent run each (planner + synthesis, bounded by I §10) |

Approximately 60 answer-level runs compare with the 320 runs of one full core evaluation cycle (L §7.4). The numbers are planning figures; actual usage is recorded in the usage ledger like any other run.

## 11. Decisions needed

QU-D-11 (create the suite; size, location, storage option A or B; who authors and who reviews) and QU-D-12 (targets after the dev baseline). Both are listed with their defaults in `MILESTONE_AND_IMPLEMENTATION_MAPPING.md` §6.
