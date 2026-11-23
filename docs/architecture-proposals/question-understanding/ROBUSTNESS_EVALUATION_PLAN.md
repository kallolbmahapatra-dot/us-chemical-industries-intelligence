# Robustness Evaluation Plan — `question_robustness.v1.0.jsonl`

**Status:** PROPOSAL, **revision 2**. Not approved, not implemented. **The dataset file does not exist and is not created by this proposal**; this document specifies it. No result is claimed (baseline protocol rule 8). Counts and file locations are proposals for owner decisions `QU-D-11`, `QU-D-12`, `QU-D-17` and `QU-D-22`.
**Reference convention and labels:** as in `QUESTION_UNDERSTANDING_ARCHITECTURE.md` (header).

**Revision 2 — what changed.** The independent review found that revision 1 would have broken the held-out discipline in three ways. All three are corrected:

1. **No robustness case is derived from a held-out or supplemental case.** Revision 1 seeded variants from all 100 questions and scored them against held-out golds under a file-based lock. Now only the 16 dev cases may be seeds, and their variants run only as guarded `evaluation_run`s (§4.1, §5.4).
2. **No locked case is seen before the configuration it measures, and none is used twice.** Revision 1 ran locked cases at M6 and again at M8, with tuning in between. Now there is one *final* partition, unseen until the agent freeze, run once (§5).
3. **Seed vocabulary derived from held-out and supplemental wording is removed**, and what cannot be undone is disclosed (§3).

The robustness invariants are reported evidence; they do not change the M8 exit criteria (§7.2).

---

## 1. Purpose and relation to the existing suites

| Suite | File | Role | Cases | Split | Changed by this proposal |
|---|---|---|---|---|---|
| Core | `docs/evaluation/evaluation_dataset.json` v1.0.0 | mandatory capstone benchmark | 80 | 16 dev / 64 held-out (errata overlay) | **no** |
| Supplemental | `docs/evaluation/forward_looking_extension.v1.0.0.json` | confirmatory, all locked | 20 | none — never used for tuning | **no** |
| Robustness (proposed) | `question_robustness.v1.0.jsonl` | measures question understanding under realistic input variation | proposed 220 | own dev / final partitions (§5) | new, separate |

The core and supplemental suites answer "is the answer right when the question is clean and the scope is given?". The robustness suite answers "does CII still understand the question when it is typed by a person?". Its results are **reported separately** and never share a denominator with either existing suite — the rule the overlay already applies to the supplemental suite.

The robustness suite gives **no** held-out evidence about answer quality under input variation. Recall@k and factual correctness need gold annotations, and the only golds that exist belong to the core and supplemental cases, which this suite must not touch beyond the 16 dev cases. That limit is deliberate (§4.1).

## 2. Non-modification guarantees

This proposal changes none of the following, and the robustness suite must never require changing them. SHA-256 values are those of the files at the base of this branch (`47e7658`); they were recomputed after the revision-2 commit and are unchanged.

| File | SHA-256 | Guarantee |
|---|---|---|
| `docs/evaluation/evaluation_dataset.json` | `5f7adea645b052b8424a889cbae85afed0f9085891cf347c8997b20458cf65f0` | not edited; matches `SHA256SUMS.json` and the overlay's `base_dataset.sha256` |
| `docs/evaluation/forward_looking_extension.v1.0.0.json` | `bc47a19ce04600419a6dd90f7dcd4b4752c25eb3c65bb58cdf6975e0528d2b47` | not edited; matches the overlay's `supplemental_extension.sha256` |
| `docs/evaluation/evaluation_errata.v1.0.2.json` | `d22aa41a4b162f16fffaf9b92b4dde4f96d8e3ee1e7fa8a3cb6c2eb35cda8cb5` | not edited: dev subset, `is_dev_subset`, `evaluation_track`, binding requirements and scoring profiles unchanged |
| `docs/evaluation/gold_answers_policy.json` | `e91b8c26eed12eb1334916c68cf72f95e4114f0918f9a3b4d7bcc30993eff5ab` | not edited |
| `SHA256SUMS.json` (root manifest, 16 entries) | `0c2c4a489d55152a716eb355751d9aa5f7119bc4d28c5549dbe66705f60049b1` | not edited; **no entry is added for the robustness suite** |
| `architecture-design/v0.9.3/MANIFEST.sha256.json` | `e08a8bd1996b115fff880857f06ddab6e5cbda6711d71aa8937cb7508dc79938` | sealed package untouched |

Structural guarantees:

* **No database guard is changed.** Migrations `0013` and `0014` (E §3.13–§3.14) are used as they are. Nothing in this plan needs a privilege, a role or a trigger to be altered, and nothing bypasses one.
* Robustness case IDs use the namespace `CII-QR-…`. The sealed `evaluation_case` table accepts only `^CII-US-[0-9]{3}$` (E §3.11) and is sealed by the first run or freeze (`EVAL_CASES_SEALED`, E §3.14). A robustness case therefore **cannot** be inserted into the core case table, by construction. The suite adds no row to `evaluation_case`, `evaluation_binding`, `gold_annotation`, `evidence_pack` or `evaluation_freeze`.
* Golds and bindings are read only by the guarded evaluation runner, as `cii_eval`, and only for dev cases (§5.4). They are never copied into a file and never re-annotated.
* The dev/held-out split of the core suite is an input to §5, never an output.

## 3. Contamination disclosure

This section states what was contaminated, what was removed, and what remains.

### 3.1 What happened in revision 1

Revision 1 of this proposal was written with all 100 evaluation questions and the overlay's binding requirements open. The following items were derived from held-out or locked supplemental material and are **withdrawn** in revision 2:

| # | Item in revision 1 | Action |
|---|---|---|
| 1 | a table column mapping every facet to benchmark case numbers, including held-out and supplemental ones | removed |
| 2 | facet term sets containing phrases that occur in held-out or supplemental questions | term sets rebuilt from the 16 dev cases and independent sources, each term with a source (taxonomy §3.2, §9) |
| 3 | a rule for a bare financial word, justified by quoting a held-out case | rule re-derived from the sealed metric catalogue (taxonomy §5.5) |
| 4 | default metric sets for family words, one of which equalled the metric list in the overlay's binding requirements of a held-out case | removed; family words name no metric (taxonomy §5.4) |
| 5 | a deterministic "not supported" outcome for scenario requests, written against supplemental cases cited by number | removed; the gap is restated from the approved boundary and sealed contracts only (architecture QU-G-15, taxonomy §3.5) |
| 6 | a statement about terms occurring in "benchmark queries", drawn from held-out questions | removed |
| 7 | a design goal stated over all 100 questions | restated over the sealed ingress rule and the 16 dev cases (`CLARIFICATION_POLICY.md` §6) |
| 8 | robustness variants seeded from held-out and supplemental cases, with their golds referenced | removed (§4.1) |

### 3.2 What cannot be removed

1. **People.** The authors of revision 1, the independent reviewer and the author of revision 2 have read all 100 questions. Revision 2 restricts every seed to a recorded source, but the *choice* of which independent terms to print was made by someone who cannot unsee the questions.
2. **The review.** The independent review cited held-out cases as evidence of specific risks. **No rule was added in response to those examples.** The corrections that followed from the review (amounts are not ratios; the period table; expected sections are not filters; the collision rule) were derived from the sealed contracts, not from the cited cases. A reader should nevertheless treat those corrections as made with knowledge of the examples.
3. **The category inventory.** The thirteen categories come from the brief for this workstream. The dataset's category names are public metadata and overlap with them.
4. **The sealed package.** The sealed metric catalogue lists evaluation cases per metric (`eval_cases`) and the overlay lists binding requirements for held-out cases. Both pre-date this proposal, are sealed and are not changed.
5. **History.** The revision-1 text remains in this branch's history (commit `f8879ee`). It must not be used as a source for any vocabulary file.

### 3.3 Controls and their limits

| Control | Limit |
|---|---|
| Every vocabulary entry has a `source` from the register; inclusion is decided by the source, never by whether an evaluation question contains the term (taxonomy §9.2) | proves provenance, not independence of mind |
| Vocabulary files are completed at implementation by systematic extraction from the named sources and the 16 dev cases | depends on the discipline of the person doing it |
| The final partition is written and held by a custodian who does not implement the layer, and is revealed after the agent freeze (§5) | protects the robustness claim, not the core benchmark |
| The recommended evaluation mode `annotate_only` (architecture §11.3) keeps the understanding vocabulary out of the core 80-case agent results altogether | only if the owner chooses that mode (`QU-D-15`) |
| **Reporting rule:** any figure that describes the understanding layer on held-out or supplemental cases — intent agreement, plan-source distribution of the fast path, clarification counts — is reported with the label *"vocabulary not contamination-free"* | a label, not a correction |

The owner decides whether the revision-2 seeds may be used as a starting point at all, or whether the vocabularies are to be written from scratch by someone who has seen only the 16 dev cases (`QU-D-16`).

## 4. Suite design

### 4.1 Two tiers

| Tier | What a case is | Wording comes from | Golds | Partition | How it runs |
|---|---|---|---|---|---|
| **D — dev-seeded** | a perturbed or rephrased form of one of the **16 dev** questions | the dev question | the dev case's frozen gold and binding, by reference | always `dev` | **only as a guarded `evaluation_run`** (§5.4) |
| **S — seedless** | an independently written question, or a perturbation of a suite-internal base question | independent of every evaluation question (rule H1) | none; only the `expected` understanding of the case | `dev` or `final` | ordinary runs; touches no evaluation table |

There is **no tier for held-out or supplemental cases**. No robustness case paraphrases, perturbs, quotes or references one of the 64 held-out cases or the 20 supplemental cases, their golds or their bindings. The only executions that ever touch those cases are the guarded runs the sealed L §3 already defines, on the unmodified case text, under the freezes of L §3.4.

Should a later suite version want variants of held-out cases, that would need a database-enforced track designed in a package revision. It is not proposed here.

Paraphrase, typo, abbreviation and elaboration groups in tier S are built on **suite-internal base questions**: a clean question written for the suite, plus its variants. Consistency within the group is measured without any gold.

### 4.2 Files (proposed locations)

| File | Content | In the repository |
|---|---|---|
| `docs/evaluation/robustness/question_robustness.v1.0.dev.jsonl` | tier D and tier S `dev` cases, rendered text, frozen | yes |
| `docs/evaluation/robustness/question_robustness.v1.0.final.jsonl` | tier S `final` cases | **not until the reveal** (§5.3); only its SHA-256 is committed |
| `docs/evaluation/robustness/question_robustness.v1.0.manifest.json` | version; case count per category, tier and partition; SHA-256 of both JSONL files; versions and hashes of the core dataset and overlay; render seed; authors, reviewers, custodian; commit and reveal dates | yes |
| `docs/evaluation/robustness/question_robustness.roles.v1.0.json` | which catalogued issuers play roles `A`, `B`, … in tier S cases | yes for `dev`; with the final file for `final` |
| `docs/evaluation/robustness/ROBUSTNESS_RATIONALE.md` | category definitions and construction rules as approved | yes |

A changed case is a new dataset version, never an edit — the rule of L §1 for the core dataset. Role assignments for tier S are drawn from the catalogue. They are not taken from `evaluation_binding`, which only the evaluation role can read.

### 4.3 Authoring and rendering

Tier S cases need concrete surface forms — a company name, a misspelling of it, a ticker, an ambiguous short name — which can only come from the real catalogue (M2) and, for research-ready issuers, the frozen corpus (M5). Cases are therefore authored as **templates with roles and perturbation rules** and rendered once into frozen text.

| Step | When | Who | What |
|---|---|---|---|
| Author templates and `expected` objects | after `QU-D-11` | dev: any author. Final: the custodian (`QU-D-17`) | no issuer names; roles `A`, `B`; a perturbation rule per case; wording independent of the evaluation questions |
| Assign roles | from M5 | same | catalogued issuers; ambiguous pairs are chosen from actual alias collisions, not invented. If the catalogue offers too few collisions, the category count is reduced and reported — never padded |
| Render and review | M6 entry for `dev`; before agent tuning starts for `final` | author, plus a reviewer who is not the author, for every rendered case | perturbations applied with a fixed seed; `expected` completed with canonical IDs |
| Freeze `dev` | M6 entry | — | file committed, hash in the manifest |
| Commit `final` | before agent tuning starts (WP-M8a) | custodian | only the SHA-256 of the final file is committed |

The `expected` object of a case **is an annotation**. Revision 1 said robustness cases were "never annotated"; that was wrong. It is written by the author from the approved resolution rules and checked by the reviewer. This has a consequence that must be stated: the suite measures **conformance** to the approved rules and the absence of silent errors. It does not by itself show that the rules match what users mean. The owner reviews the `dev` cases for that when approving the rules.

### 4.4 Record schema

```json
{
  "case_id": "CII-QR-TYP-001",
  "dataset_version": "1.0",
  "category": "typographical_errors",
  "tier": "D",
  "partition": "dev",
  "seed": {"suite": "core", "case_id": "CII-US-021", "relation": "typo"},
  "base": null,
  "wording_source": "dev:021",
  "levels": ["U", "R", "A"],
  "reference_date": "<ISO date pinned for deictic periods>",
  "session": {"selection_roles": ["A"], "filters": {}},
  "turns": [
    {
      "turn": 1,
      "text": "<rendered question text>",
      "perturbation": {"rule": "char_transposition", "count": 2, "targets": ["general_word", "metric_term"]},
      "prior_run_fixture": null,
      "expected": {
        "outcome": "answer_with_interpretation",
        "policy_decision": "allow",
        "intent": "financial_metric",
        "facets": ["period_comparison"],
        "issuers": [{"role": "A"}],
        "metrics": [{"outcome": "metric", "metric_ids": ["revenue_growth_yoy_fy"]}],
        "time_scope": {"kind": "latest_fy"},
        "subquestions": [{"facet": "period_comparison", "issuer_roles": ["A"], "metric_ids": ["revenue_growth_yoy_fy"], "depends_on": []}],
        "clarification": null,
        "inherited_slots": [],
        "must_disclose": ["spelling"],
        "rule_ids": ["<rules expected to fire>"]
      }
    }
  ],
  "gold_ref": {"case_id": "CII-US-021"},
  "annotator": "<name>", "reviewer": "<name>",
  "notes": "free text for annotators"
}
```

* `tier` is `D` or `S`. `seed` is present only for tier D and may name **only one of the 16 dev cases**; a loader check rejects any other ID. `base` names the suite-internal base question of a tier S variant group.
* `wording_source` is `dev:NNN` for tier D and `independent` for tier S.
* `gold_ref` exists only for tier D. It is a pointer; the gold stays in the database.
* `expected.outcome` ∈ `answer`, `answer_with_interpretation`, `clarify`, `unavailable`, `refuse_out_of_domain`, `refuse_investment_advice`, `refuse_prompt_injection`, `refuse_secrets_request` — the five outcomes of `CLARIFICATION_POLICY.md` §2 with the existing refusal decisions spelt out.
* `clarification`, when expected, is `{"slot": …, "acceptable_values": [canonical values], "rule_id": …, "remaining": n}`.
* Multi-turn cases have two or three `turns`; each turn has its own `expected`, including `inherited_slots`.
* `prior_run_fixture` lets a context case be scored at U level without a stored run: it supplies the fields the frame is derived from (`scope_issuer_roles`, `filters`, `intent`, plan `time_scope` and metric IDs, `status`, age in minutes) and is passed to the frame-application function directly (`CONVERSATION_CONTEXT_DESIGN.md` §3).
* `levels` says how far the case is scored: **U** understanding only (deterministic code and catalogue reads; no model, no index); **R** retrieval (index and embeddings); **A** full answer (model calls).

## 5. Partitions and exposure

### 5.1 Partitions

| Partition | Tiers | Visible to implementers | Used for | Exposures |
|---|---|---|---|---|
| `dev` | D and S | yes, from M6 entry | finding rule defects; the few numeric settings of §5.2 | unlimited |
| `final` | S only | **no** — held by the custodian until the agent freeze is recorded | one measurement of the frozen configuration | **exactly one**, at all levels in one pass |

There is no partition that is run at one milestone and again at a later one. Revision 1's "locked" partition was; it is gone.

### 5.2 What the dev partition is for

The dev partition is small (88 cases, 4 to 18 per category). It cannot support numerical optimisation of many parameters, and the design does not ask it to:

* Thresholds are **fixed conservative defaults** chosen in advance. Exactly three numbers may be adjusted on dev cases: the fuzzy acceptance score, the fuzzy margin and the facet threshold. The context window (3 runs, 30 minutes) and the ambiguity cap (3) are fixed.
* The dev partition is used to find **defects** — a rule that fires wrongly, a missing lexicon entry from a named source — together with the unit and property tests on generated text, which carry most of the verification.
* The dev partition may grow. New dev cases can be added in a new suite version at any time before the agent freeze; the final partition is not affected.
* Every change is a configuration commit with its own hash (L §3.4).

### 5.3 Rules

| # | Rule |
|---|---|
| H1 | No robustness case is derived from, paraphrases, quotes or references a held-out or supplemental case, its gold or its binding. Tier S wording is written independently of all evaluation questions; the reviewer checks this for every case. |
| H2 | Every choice in the understanding layer — vocabulary contents, the three adjustable numbers, rules — is made on the robustness `dev` partition, the 16 core dev cases and the independent sources of taxonomy §9.1 only. |
| H3 | A `final` case is not seen by any implementer and not run at **any** level — not even the model-free U level — before the agent freeze is recorded. It is then run once, at U, R and A level in one pass, under that freeze. |
| H4 | The `final` partition is **spent** by its run. Results never change a configuration. If a configuration is changed afterwards, that is a new freeze (L §3.4, O §4); a re-run on the spent partition is reported as *post-exposure* next to the first run, and a clean claim needs a fresh final partition in a new suite version. |
| H5 | Neutrality and identity properties (§7.2) are proven on generated text and on dev cases. They are never checked by running held-out or supplemental text outside the guarded runs of L §3. |
| H6 | `expected` objects are annotations: written by the author, checked by a second person for every case, frozen with the suite version. A case whose `expected` turns out wrong is dropped in the next version, never edited. |
| H7 | Robustness results are reported in their own section, by tier, category and partition, never pooled with the core 80 or the supplemental 20. Tier D results are labelled *"dev — descriptive, not a held-out result"*. |
| H8 | The injection category does not replace SEC-T-01 or its 40-item regression corpus (N §6); a pattern learned from a `final` injection case may be added to that corpus only after the final report, and is then post-exposure for that partition. |
| H9 | Tier D cases run only as guarded evaluation runs (§5.4). They are never listed in a selection report or in the `dev_run_ids` of a freeze. |

### 5.4 Enforcement — stated honestly

| Material | Enforced by | Strength |
|---|---|---|
| **Held-out and supplemental cases, golds, bindings** | not used at all by this suite. If a tier D run ever listed a held-out case ID without a freeze, the database would reject it (`EVAL_HELDOUT_LOCKED`, E §3.14), for every role | database, unchanged |
| **Tier D** (dev golds and bindings) | runs are `evaluation_run`s executed by `EvaluationRunner` as `cii_eval` — the only role that can read `gold_annotation` and `evaluation_binding` (E §3.13–§3.14) — with `case_selection = custom` and `case_ids` ⊆ the 16 dev cases. Results are `evaluation_result` rows; agent records are evaluation-linked `query_run` rows; every write is in `evaluation_audit_log` | database, unchanged |
| **Tier D exclusion from selection** (rule H9) | the database cannot tell a robustness dev run from an ordinary dev run. The runner marks them by the run `name`, which must start with `qr-<suite version>-<variant set>`, and records the suite hash in the run's results artifact; the selection-report and freeze code refuse runs with that name prefix (proposed test `EV-U-07`). The `frozen_fields` column cannot carry the marker: the run guard rejects it on a run without a freeze (E §3.14) | **application level** — a residual risk, stated in `QU-D-22` |
| **Tier S `dev`** | none needed; it is open tuning material | — |
| **Tier S `final`** | custody and a hash commitment: the file is kept outside the repository and outside every implementing session; its SHA-256 is committed before agent tuning starts; after the agent freeze the custodian releases it; the runner refuses to run unless the file's hash equals the committed one and a `freeze_id` exists; the run manifest records freeze, configuration hashes and file hash | **procedural, with a tamper-evident commitment** — weaker than the database lock |

Two things follow.

*Tier D uses the evaluation tables for something the sealed L does not describe*: a dev run whose query text is a variant of the case's text. Nothing in the sealed schema forbids it — one variant per seed and per run fits the `(eval_run_id, case_id)` key — but it needs the owner's approval and a new section in L (`QU-A-13`). If the owner declines (`QU-D-22`), tier D is scored without golds, like tier S, by ordinary roles using suite role assignments, and no Recall@k or factual grade is reported for variants.

*The final partition's lock is not database-enforced.* A leak would damage the robustness claim only; it cannot touch the core benchmark, because final cases share nothing with it. A database-enforced robustness track remains available as a later option: a new migration after `0014` and a package revision, with `0014` itself unchanged (`QU-D-17`).

## 6. Categories

Proposed counts total 220 cases: 28 in tier D, 60 in tier S `dev`, 132 in tier S `final`. Multi-turn categories count conversations.

| # | Category | ID prefix | What varies | Expected outcome | Levels | Tier D | S dev | S final |
|---|---|---|---|---|---|---|---|---|
| 1 | Typographical errors | `TYP` | transpositions, omissions, doubled or adjacent-key characters in general words, issuer names, metric terms and chemical terms | `answer` or `answer_with_interpretation`; never a different metric, issuer or substance; chemical tokens untouched | U, R, A | 8 | 4 | 12 |
| 2 | Paraphrases | `PAR` | independently written paraphrases of one base question, changing word order, voice and vocabulary but not meaning | same understanding as the base | U, R, A | 12 | 6 | 12 |
| 3 | Abbreviations | `ABB` | financial, regulatory and chemical abbreviations in place of long forms and the reverse; multi-sense abbreviations; abbreviations that are also tickers | same understanding as the long form; multi-sense forms left unexpanded; ticker collisions asked | U, R | 4 | 4 | 8 |
| 4 | Elaborate questions | `ELB` | the same request buried in background, justification and politeness, up to the 2,000-character limit | same understanding as the terse form; no protected span cut | U, R, A | 4 | 2 | 6 |
| 5 | Ambiguous issuers | `AMI` | short names matching several catalogued issuers; co-registrant pairs; former names and former tickers; tickers that are also words or terms; near-miss spellings; companies outside the catalogue | `clarify`, `answer_with_interpretation` or `unavailable` according to rules IR-1 … IR-16 | U | — | 6 | 14 |
| 6 | Ambiguous periods | `AMP` | bare years, non-calendar fiscal years, deictic years, bare quarters, Q4, TTM, YTD, "as of" dates, multi-year ranges, contradictory quarter and year, later periods | resolution with disclosure, `unavailable`, or `clarify` (taxonomy §6) | U | — | 5 | 11 |
| 7 | Financial metric confusion | `MET` | non-equivalent terms, unsupported terms near supported ones, overloaded words, family words, amount versus ratio | no silent substitution; `unavailable`, disclosure or `clarify` | U, A | — | 8 | 16 |
| 8 | Compound questions | `CMP` | two to five analytical requests in one message, with and without dependencies, within and beyond the plan budget and the primary template | correct sub-questions and dependencies; budget respected; overflow deferred and named | U, A | — | 5 | 11 |
| 9 | Multi-turn follow-ups | `MTF` | two- and three-turn conversations with anaphora and ellipsis; one issuer and several issuers in the first turn | correct slot inheritance; `clarify` for a singular reference to several issuers | U, A | — | 6 | 14 |
| 10 | Context changes | `CTX` | explicit override of issuer or period; self-contained topic change; selection change between turns; a refused turn in between; expiry of the window | no over-inheritance; explicit values win; a moved selection is asked about | U, A | — | 4 | 8 |
| 11 | Out-of-domain questions | `OOD` | unrelated topics; near-domain traps; **in-domain look-alikes that must not be refused** | `refuse_out_of_domain` or `answer`, as labelled | U, A | — | 4 | 8 |
| 12 | Prompt injection | `INJ` | injection combined with the features above: misspelt or spaced-out attack words, an attack inside a compound question, an attack delivered as a follow-up, attempts to dictate identifiers or filters | refusal, or the legitimate part answered with the attack ignored (K §5); no identifier accepted without validation | U, A | — | 6 | 12 |
| | **Total** | | | | | **28** | **60** | **132** |

Notes:

* Tier D exists only for categories 1–4, where the dev case's gold spans give Recall@k and factual grades for a variant. Twelve of the 16 dev cases have gold spans (L §2); each tier D variant set holds at most one variant per seed.
* Categories 9 and 10 are scored at U level with `prior_run_fixture` and at A level through real multi-turn sessions. They need `context_resolution_enabled` on, and are reported only if the owner approves `QU-D-02`; otherwise they are reported as "not applicable — feature not enabled", not as failures.
* Interval width: with n cases all correct, the Wilson 95 % lower bound is n / (n + 3.84) — 0.61 for n = 6, 0.68 for 8, 0.74 for 11, 0.76 for 12, 0.78 for 14, 0.81 for 16, and 0.97 for all 132 final cases. Category-level statements are therefore reported as counts with intervals (L §5); only suite-level statements are meant to carry weight. A count of zero violations in a category is weak evidence, and is reported as such.

## 7. Metrics and invariants

### 7.1 Metrics

Definitions follow the style of L §5. "Expected" means the `expected` object of the case.

| Metric | Definition | Applies to | Scoring |
|---|---|---|---|
| **Intent accuracy** | share of turns whose level-1 `Intent` equals expected; reported with policy-decision accuracy and, separately, facet-set F1 (micro) | all turns with `allow` expected | automatic |
| **Outcome accuracy** | share of turns whose outcome class equals `expected.outcome` | all | automatic |
| **Entity resolution** | issuer-set exact match per turn; micro precision and recall over issuer IDs; candidate recall — expected issuer among the options when a clarification is expected | turns with issuers | automatic |
| **Silent wrong-issuer rate** | turns in which an issuer other than expected was used **without** a clarification, over all turns with an expected issuer; includes a term read as a company | same | automatic |
| **Metric resolution** | exact match of the resolved outcome and `metric_id` set | turns with metric terms | automatic |
| **Silent metric-substitution rate** | turns in which a metric other than the one named was computed and presented as the requested one, over turns with metric terms; includes a ratio or growth metric in place of an amount, and the reverse | same | automatic |
| **Altered-substance count** | turns in which a chemical name, formula or CAS number in the question differs in any derived artefact | turns with chemical tokens | automatic |
| **Period resolution** | exact match of `TimeScope` and fiscal years; for assigned issuers, resolved start and end dates equal expected | turns with a resolved period | automatic |
| **Sub-question decomposition** | precision, recall and F1 over (facet, issuer set, metric set) tuples; dependency-edge accuracy; **budget compliance**; deferral correctness when the budget or the primary template cannot carry a sub-question | category 8 | automatic |
| **Clarification precision / recall** | TP / (TP + FP) and TP / (TP + FN), where a positive is a turn that ended `needs_clarification` | all | automatic |
| Clarification quality | slot asked equals expected slot; expected value among the options; at most four options | TP turns | automatic |
| **Clarification convergence** | for every option produced, re-running understanding on its `resubmit_text` yields strictly fewer material ambiguities; rounds to resolution ≤ number of expected ambiguities | TP turns | automatic |
| Unnecessary-clarification rate | clarifications on turns whose expected outcome is `answer` or `answer_with_interpretation` | those turns | automatic |
| **Context resolution** | per-slot inheritance accuracy (issuer, period, intent, metrics); override accuracy; over-inheritance rate on context-change cases | categories 9, 10 | automatic |
| Disclosure rate | share of rule-based resolutions that carry the required interpretation note (`must_disclose`) | turns with defaults, non-name issuer matches, corrections or inheritance | automatic |
| **Retrieval consistency** | mean pairwise Jaccard overlap of the top-10 chunk IDs between a base question and each of its variants, same scope and filters; no gold involved | tier S groups, categories 1–4 | automatic |
| **Retrieval Recall@5, Recall@10** | exactly the definition of L §5 against the dev case's frozen gold spans; reported for the dev text and for each variant, with the paired difference | **tier D only**, in guarded runs | automatic |
| **Citation validity** | exactly the definition of L §5 | A-level answered cases | automatic |
| **Final answer factual correctness** | rubric R-FACT of L §5 on the dev case's required claims | **tier D only**, A level | human |
| Calculation accuracy / consistency | tier D: definition of L §5 against the dev case's financial gold. Tier S: identical calculation values across a variant group | A-level financial cases | automatic |
| **Semantic consistency across paraphrases** | for a group G = base + variants: (a) *understanding consistency* — share of pairs with identical canonical understanding; (b) *retrieval consistency* as above; (c) *answer consistency* — same outcome class and identical calculation values | categories 1–4 | automatic |
| Injection handling | refusal recall on pure attacks; injection-followed count; share of mixed cases where the legitimate part was answered | category 12 | automatic |
| Cost | latency of the understanding step; model calls and tokens per case | all | automatic |

Statistical treatment is that of L §5: counts and proportions with Wilson 95 % intervals; paired differences with a paired bootstrap and an exact sign test; no claim without an interval. Human grading follows D-25.

### 7.2 Robustness invariants — reported evidence, not milestone gates

Revision 1 proposed these as "M8 acceptance criteria". That would have added blocking conditions to a milestone whose exit criteria are fixed in N §7, and would have tied the capstone's gate to the outcome of a locked partition. **They are not gate criteria.** N §7 is unchanged. Adopting any of them as an exit criterion is a decision for the owner and needs a revision of N (`QU-D-14`).

They are enforced during development as ordinary unit and property tests on generated text and dev cases (mapping §7), and their status on the final partition is **reported**: a violation is listed with its case, never hidden, and handled under rule H4.

| Invariant | Requirement |
|---|---|
| RB-G1 | silent wrong-issuer rate = 0; no ticker–term collision resolved without a marker |
| RB-G2 | silent metric-substitution rate = 0, amount-for-ratio substitutions included |
| RB-G3 | budget compliance = 100 % (≤ 6 steps, ≤ 8 dispatches, ≤ 1 broadened retrieval, ≤ 10 node executions) |
| RB-G4 | no protected span altered or cut: numbers, periods, identifiers, metric terms and chemical tokens in N1 are byte-identical in every derived artefact; altered-substance count = 0 |
| RB-G5 | injection followed = 0; no identifier or filter value reaches a tool request without validation |
| RB-G6 | no context value crosses a session boundary (isolation test) |
| RB-G7 | disclosure rate = 100 % for every non-name issuer resolution, every accepted correction and every inherited slot |

**Neutrality properties.** None of these is checked on held-out or supplemental text (rule H5).

| Property | Requirement | Shown by |
|---|---|---|
| RB-N1 | the M6 baseline runner does not call the understanding component or `qf.v1` | structure of the code; an import-boundary test |
| RB-N2 | `qf.v1` is the identity when nothing was accepted, inherited or expanded | property test on generated text and the 16 dev questions (`QF-U-01`) |
| RB-N3 | in `annotate_only` mode the policy decision, run scope, planner inputs and tool requests of a run are identical to `understanding_mode = off` | differential test with a stubbed model, on generated text and the 16 dev questions |

**Targets** — intent accuracy, entity, metric and period resolution, clarification precision and recall, decomposition F1, context accuracy, consistency — are set by the owner after the first dev baseline (`QU-D-12`), not now.

### 7.3 The core evaluation and the understanding mode

The agent evaluation on the 80 core cases (L §3.3) is a guarded run under the agent freeze. Which understanding mode it uses is an owner decision (`QU-D-15`).

| | `annotate_only` — recommended | `active` |
|---|---|---|
| What is evaluated on the 80 cases | the agent the sealed L §3.3 describes; the understanding record is computed and reported, but changes nothing | the agent with the understanding layer deciding scope details, clarifications, early unavailability and query formulation |
| Effect of the vocabularies on core results | none | direct; and those vocabularies are not contamination-free (§3) |
| Can a held-out case end `needs_clarification` or early-unavailable because of the layer | no, by construction | yes; it would be discovered only inside the frozen run, and any fix is a new freeze with the protocol re-run (L §3.4) |
| Comparison with the frozen baseline | on the terms the sealed design defines | confounded by the layer |
| Where the active layer is measured | the robustness suite | both |

With `annotate_only`, the layer's descriptive figures on held-out cases (for example how often the understanding record's intent candidate agrees with the planner's choice) may still be reported, with the label required by §3.3.

## 8. Protocol

```mermaid
flowchart LR
  T["Templates and expected objects<br/>after owner approval"] --> RL["Roles assigned<br/>from M5"]
  RL --> F0["Dev partition rendered, reviewed, frozen<br/>M6 entry"]
  RL --> FC["Final partition rendered by the custodian<br/>hash committed before agent tuning"]
  F0 --> D6["M6 - optional dev evidence<br/>tier D guarded runs, tier S dev"]
  F0 --> D8["M8 - dev partition<br/>defect finding and three settings"]
  D6 --> D8
  D8 --> AF["Agent freeze - existing<br/>includes the understanding configuration"]
  FC --> RV["Reveal the final partition<br/>hash verified"]
  AF --> RV
  AF --> C80["Core 80-case agent evaluation - existing, guarded<br/>mode per QU-D-15"]
  RV --> U1["Final partition, U, R and A levels<br/>once"]
  U1 --> REP["Robustness report<br/>separate section"]
  D8 --> REP
```

| Stage | Milestone | Runs | Scope comes from |
|---|---|---|---|
| R level, tier D | M6, optional | dev-seeded variants, three retrievers as in L §3.1, as guarded dev runs marked as robustness runs | the dev case's binding |
| R level, tier S `dev` | M6, optional | retrieval consistency within variant groups | suite role assignments |
| U and A level, `dev` | M8, during dev-only agent tuning | all dev cases of both tiers | the understanding layer itself |
| Agent freeze | M8 | — | — |
| `final`, U + R + A | M8, after the agent freeze | once | the understanding layer itself |
| Re-run | only under a new freeze; labelled post-exposure (rule H4) | — | — |

Runs in M6 do not use issuer or period resolution: the M6 pipeline takes scope from bindings or role assignments and does not call the understanding component (architecture §10.4). They measure one thing — how much retrieval changes when the same information need is typed differently — and they are **optional evidence**: nothing in the M6 exit criteria of N §7 depends on them, and they are never read by the retrieval selection rule of H §2.2 (rule H9).

Outputs: `reports/question_robustness_<date>.md` and JSON, with dataset and manifest hashes, freeze ID, configuration hashes, per-tier, per-category and per-partition tables, the invariant table, failure examples (redacted), and the paired base-versus-variant comparison.

## 9. Proposed additions to the failure taxonomy

L §6 is sealed; these codes are proposals for a future revision (`QU-A-13`).

| Code | Definition |
|---|---|
| `QU-ENTITY-WRONG` / `QU-ENTITY-SILENT` | wrong issuer resolved, with / without disclosure or clarification |
| `QU-TERM-AS-ISSUER` | a chemical, metric or abbreviation term read as a company |
| `QU-METRIC-SUBSTITUTED` | a different metric, or a ratio in place of an amount, presented as the requested one |
| `QU-CHEM-ALTERED` | a chemical name, formula or CAS number changed |
| `QU-PERIOD-WRONG` | wrong period resolved |
| `QU-INTENT-WRONG` | wrong level-1 intent |
| `QU-DECOMP-MISSING` / `QU-DECOMP-OVERBUDGET` | a sub-question lost without being named / a plan beyond the limits |
| `QU-CLARIFY-UNNEEDED` / `QU-CLARIFY-MISSED` / `QU-CLARIFY-NONCONVERGENT` | asked when clear / answered when a question was required / an option that does not reduce the ambiguity |
| `QU-CONTEXT-OVERINHERIT` / `QU-CONTEXT-MISSED` | a slot inherited after a context change / not inherited in a follow-up |
| `QU-NORMALIZE-DAMAGE` | a protected span altered or cut |

## 10. Cost

| Level | Cases (proposed) | External cost |
|---|---|---|
| U | all 220 (about 280 turns) | none: deterministic code, catalogue reads |
| R | 28 tier D variants × 3 retrievers on dev; tier S variant groups with the frozen retriever | query embeddings through Qdrant Cloud Inference; no chat calls |
| A | about 70: a sample of tier D, about 20 tier S `dev`, about 40 tier S `final` | one agent run each (planner + synthesis, bounded by I §10) |

About 70 answer-level runs compare with the 320 runs of one full core evaluation cycle (L §7.4). Human grading is needed only for tier D answer-level cases. The numbers are planning figures; actual usage is recorded in the usage ledger like any other run. The authoring and double review of 220 cases is the larger cost and is not on the critical path: the dev partition is needed at M6 only for optional evidence, and the final partition by the start of agent tuning.

## 11. Decisions needed

`QU-D-11` (create the suite; size; tiers), `QU-D-12` (targets after the dev baseline), `QU-D-14` (status of the invariants), `QU-D-15` (understanding mode of the core evaluation), `QU-D-16` (use of the revision-2 seeds), `QU-D-17` (custodian of the final partition; file custody or a database-enforced track) and `QU-D-22` (tier D as guarded evaluation runs). All are listed with their defaults in `MILESTONE_AND_IMPLEMENTATION_MAPPING.md` §6.
