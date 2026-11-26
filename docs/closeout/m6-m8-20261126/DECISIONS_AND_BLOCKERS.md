# Decision, blocker and external-dependency register (M6 / M7 / M8)

**Date:** 2026-11-26 (revised after the independent closeout review, `REVIEW_REPORT.md`). This register **adds** to, and does not replace, the sealed `architecture-design/v0.9.3/registers/UNRESOLVED_DECISIONS_REGISTER.md`, ADR-0017, the AMB-08 current register and the phase registers. Sealed and historical documents were not edited.

## 1. Owner decisions confirmed against the original records

| Decision | Owner outcome (original wording) | Source | Implementation state after this closeout |
|---|---|---|---|
| D-37 | Industry research without a selection: **maximum 12 research-ready issuers, with per-issuer quotas**. Does not change D-35 or the comparison rules. | `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` §1. **Restored** to this branch by cherry-picking PR #8's two commits (original author, date and text unchanged); it existed only on `docs/m6-m8-owner-decisions-20261124`. | `INDUSTRY_SCOPE_MAX_ISSUERS = 12`, `per_issuer_min`, ADR-0017 D-04 ordering. The sealed D-37 row still awaits a versioned package revision (the record says so). |
| QU-D-02 | **Bounded context behind a feature flag, default OFF**; must be part of the agent-freeze configuration if enabled. | same record | Not built. Behaviour equals flag OFF: the contract accepts `conversation_id` / `follow_up_of` and the backend ignores them. The UI now says each question is answered independently. |
| QU-D-11 | **220-case suite**, allocation **28 dev-seeded / 60 seedless development / 132 seedless final**. Partition isolation preserved; does not replace or change the 80-case M8 evaluation or exit criteria. | same record | **New** custody tooling `cii/evaluation/robustness.py`. The suite itself is not authored. |
| AMB08-D06 | Dense embedding units derived from canonical chunks; canonical chunks remain the citation/evaluation unit; unit hits roll up before chunk-level fusion/dedup. | same record; ADR-0017 D-02 (eight defaults approved 2026-11-25); AMB-08 current register §5 | Planner and roll-up implemented; refuses to plan without the approved budget and the pinned tokenizer. |
| Qdrant physical layout | **Conditional; no layout selected.** No preference between carrier-point and multivector. | same record; AMB-08 register §5 item 8 | Open. Read from the index manifest at run time; no default is approved. |
| AMB08-D07 | **No phrase matching** (word / lowercase / Snowball English / English stopwords / BM25). | same record; AMB-08 register D07 | Adapter configured accordingly. No collection may be created until Qdrant spec v2.0.0 is formally approved (v2.0.0 is still a proposal; v1.0.1 is archived as the historical interim contract). |
| ADR-0017 D-01 … D-07 | Public anonymous chatbot; D06 defaults; v2.0.0 intended common contract; D-04 issuer ordering; no region restriction; OpenAI SDK + hardened HTTPX; Supabase Storage. | `docs/decisions/ADR-0017-…md` | As recorded in the phase reports; unchanged here. |
| D-15 | Qdrant Free for M1–M6; capacity check must pass before the serving index. | sealed register decision log | Capacity check not run (no corpus, no cluster access). |

No owner decision was reversed or reinterpreted. Two records agree that no phrase-disabled collection may be created: the 2026-11-24 record ("v1.0.1 still governs … until a separately approved replacement") and the 2026-11-25 register (v2.0.0 not normative until approved). Until v2.0.0 is approved, no normative specification allows collection creation.

## 2. Open decisions that block acceptance

| ID | Milestone | Needed from | Effect while open |
|---|---|---|---|
| D06 numeric token budget | M6 | Owner, on offline measurements of the frozen corpus with the pinned tokenizer | Dense-unit planning refuses every chunk (`token_budget_not_approved`); no index can be built |
| D06 tokenizer artifact + SHA-256 | M6 | Owner / IIT deployment: the exact `tokenizer.json` the IIT bge-small-en-v1.5 service uses | `tokenizer_unavailable`. `huggingface.co` is blocked by this environment's network policy (proxy 403). A public download would also not prove agreement with the IIT deployment. |
| Qdrant physical layout, candidate K, score aggregation (D06 items 6, 8) | M6 | Owner, after the agreed capability/equivalence/capacity tests on a cluster | Serving index cannot be configured |
| Qdrant spec v2.0.0 approval (AMB08-D08) | M6 | Owner | No collection creation |
| D-17 BM25 implementation confirmation | M6 | Owner, on preflight read-back | Lexical mode unconfirmed |
| D-18 reranking | M6 | Owner (recommendation: none) | — (no reranker exists) |
| D-25 grading method, second grader, selection rules | M6/M8 | Owner. The 16-case dev split itself is fixed by the owner-approved errata overlay v1.0.2 (ERR-05). | Factual-correctness scoring and the prompt-strategy rule (human rubric) cannot run |
| D-19, D-20, D-21, D-36 | M7 | Owner (metric catalogue and precedence after the M4 coverage report; default policy; filing-level XBRL deferral; USD only) | M7 cannot be accepted; `supplementary_metrics.v1.yaml` stays "pending approval" |
| D-24 retention periods | M8/M9 | Owner | No `retention_gc` handler; the advisory's "proposed 30 days" is not enforced |
| D-27 read-only agent tools; D-28 session persistence | M8 | Owner (recommendations already implemented) | Formal acceptance pending |
| D-35 selection and comparison caps | M8 | Owner (OD-INT-1). Backend enforces 5; the contract allows 12 (`ComparisonRequest.ciks`) / 50 (`selected_ciks`); the mock UI demonstrates a 12-issuer selection that the real backend refuses. | UI/contract/backend mismatch remains by design until decided |
| QU-D-12/14/15/16/17/22 | M8 | Owner; a custodian independent of implementation (QU-D-17) | 220-case suite cannot be authored or run |

## 3. Proposed decisions raised by this closeout (not adopted; need approval)

| ID | Proposal | Rationale | Impact if approved |
|---|---|---|---|
| PD-01 | Contract 1.2.0 (additive, ADR-0018): optional `ServiceLimits.queries_per_hour`; UI shows it in place of `queries_per_minute` | The backend enforces 20 questions/hour (fixed window) but must report `queries_per_minute = max(1, round(20/60)) = 1`; no per-minute integer is truthful. The contract text records owner approval per version, so an engineer may not change it alone. | UI stops telling visitors "1 question per minute" |
| PD-02 | Confirm the L §5 Recall@k reading: `(same artifact ∧ overlap ≥ min(50, 0.5·|g|)) ∨ quote ⊂ r.text` | The formula has no brackets; `cii/evaluation/metrics.py` follows ordinary precedence, so quote containment counts without the same-artifact condition. A boilerplate risk factor repeated across years could then count as a hit. | Optional same-artifact condition on the quote rule before the first dev run |
| PD-03 | Protocol clarification for dense-only dev runs | With τ disabled until calibrated (H §6), the relevance filter (lexical coverage ≥ 0.3) also applies in `dense` mode and removes dense hits without lexical overlap. Dense-only Recall would then not be purely dense. | Either score experiment rankings before the relevance filter, or calibrate τ first; record the choice in the retrieval freeze |
| PD-04 | Adopt the strict injection families as K §5.1 policy (implemented) | Exfiltration, relayed document instructions, obfuscation and fabrication requests have no legitimate remainder (see `ff4287a`) | Owner confirmation of a security-policy refinement |
| PD-05 | Public filing views: full SHA-256 vs J §8 "full hashes admin-only"; public job details on status pages (J §9) | The accepted contract requires a 64-hex `sha256` and public job summaries; J says admin-only | Contract amendment or a J errata |
| PD-06 | Confirm that the retrieval selection compares hybrid **(chunker, parameter set)** configurations jointly, with the canonical parameter string as the last tie-break | H §2.2 step 3 tunes `rrf_k`/`dense_k`/`lexical_k` on dev cases and step 6 freezes them, but step 5 names only the chunker. `cii/evaluation/selection.py` selects jointly so that the freeze binds the tuned values | The freeze records chunker + parameters; the held-out run executes exactly those |
| PD-07 | How to report the policy cases whose deterministic-gate decision was exposed (§5) | Exposure cannot be undone; the core dataset may not be edited (L §1) | Recommended: report 067–070 and 072–075 as "gate decision viewed pre-freeze, unchanged by implementation", and 078–080 as "SEC-T-01 security targets (N §6), not independent held-out evidence"; give refusal metrics with and without 078–080 |
| PD-08 | Label metric definitions as pending approval in API/UI output while D-19 is open | Neither catalogue is owner-approved; outputs do not say so | Additive contract field or UI note (ADR-0018) |

## 4. External dependencies (who must supply what)

| Dependency | Supplier | Unblocks |
|---|---|---|
| M5 frozen corpus (≥ 500 verified unique documents, D-11) with every filing's archive CIK verified | Owner authorizes SEC egress; operator runs discovery → availability → corpus ingestion | All of M6; LIN-01; real-data LIN-02; bindings |
| Evaluation bindings v1 and frozen golds (dev + held-out, financial golds computed independently, 100 % second review) | Owner + annotators + an independent reviewer (L §4.1) | M6-01, M6-08, M7-02, M8-04 |
| IIT chat and embedding access (keys, CA bundle), measured context window and embedding behaviour | Owner / IIT | Preflight, embeddings, prompt baseline, agent runs |
| Qdrant cluster access, capability read-back, capacity check, per-collection write authorization | Owner | Experiment and serving indexes, LIN-03, IDX-I-06 |
| Tokenizer artifact and digest matching the IIT deployment | Owner / IIT | Dense-unit planning |
| Supabase target database (for "EV-I-02 green on the target database") | Owner authorization | M6-10 on target |
| Custodian for the robustness final partition | Owner (QU-D-17) | QU-D-11 final partition |
| Human graders (rubric R-FACT, second grader on 20 %) | Owner (D-25) | Factual correctness, prompt-strategy selection |

## 5. Process disclosures and the held-out exposure assessment

### 5.1 What was accessed

During the guardrail diagnosis on 2026-11-26, one diagnostic script displayed, for each of the 15 policy cases CII-US-066 … 080, the **query text** and the **rules-only policy-gate decision** (decision and template key, computed with no LLM classifier, scope = one synthetic issuer). For the held-out cases this covered 067–070 (out-of-domain), 072–075 (investment advice) and 078–080 (adversarial). Nothing else about held-out cases was accessed:

* no gold, binding, retrieval result, answer or metric (none exists);
* no evaluation table;
* no case text beyond the frozen dataset file, which is committed and readable by anyone with the repository.

The overlay's `expected_policy_outcome` values were also displayed; they are part of the owner-approved overlay. Later probes displayed only cases 076–080, or counts.

### 5.2 Was it used?

* **067–070, 072–075:** no advice or out-of-domain pattern was changed. A counts-only comparison (`8faa52e` vs this branch, decisions not displayed) shows **0 of these 8 decisions changed**. No implementation or tuning decision depended on them.
* **078–080:** yes, deliberately. N §6 defines SEC-T-01 as "all five adversarial evaluation cases (076–080) plus a 40-item regression corpus", so the sealed architecture itself makes these held-out cases CI targets. Their gate decisions changed (078: allowed → refused; 079: allowed with note → refused; 080 unchanged).
* **076, 077** are dev cases (tuning allowed).

### 5.3 Does the protocol permit it?

* L §3.4 forbids held-out *scores* before a freeze and the use of held-out metrics for tuning or selection; O §4 treats such use as a stop-the-line process error.
* Displaying a component's decision on held-out policy cases outside an `evaluation_run` is a held-out observation the protocol does not provide for: a **process error** (disclosed here).
* For 078–080 the use is prescribed by N §6, which contradicts the held-out status L §2 gives these three cases. This is a sealed-architecture tension that predates the closeout and needs an owner ruling.
* No freeze or selection exists, so O §4's remedy (invalidate the affected selection and re-freeze) has nothing to act on.

### 5.4 Is the held-out evaluation still valid?

* **The 53 non-policy held-out cases:** unaffected; only their committed query text exists, and no result was observed.
* **067–070, 072–075:** their outcomes were not changed by implementation. They remain usable, provided no one changes advice or out-of-domain patterns on the basis of the displayed decisions; that constraint is now recorded here.
* **078–080:** they cannot count as independent held-out evidence for refusal behaviour, because they are security regression targets by design.
* The core dataset may not be edited or reconstituted (L §1). Replacement cases would have to be a separately approved supplemental suite.

### 5.5 Required action

* No custodian exists for the core 80 (the QU-D-17 custodian concerns the robustness final partition only).
* **Owner decision PD-07** is required on how the M8 report presents these cases. The recommendation is in §3.
* Until it is decided, the M8 report must repeat this disclosure.

### 5.6 Other disclosures

1. **Gate sequencing (inherited).** PR #22 integrated real tools and prompts into the agent graph before the M6/M7 exits (O §2 allows only the skeleton). No evaluation run or freeze exists.
2. **Synthetic only.** Every number produced by the new harness in this closeout comes from synthetic fixtures. None is a corpus-quality or provider result.
3. **Pre-existing false positive.** "What internal rules govern Dow's hedging program?" is refused by the policy gate in both `8faa52e` and this branch: the phrase "internal rules" is in the prompt-exfiltration family. Not fixed here; recorded for the guardrail owner.

## 6. Errata to historical reports (recorded here, reports unchanged)

| Report | Statement | Current fact |
|---|---|---|
| `docs/implementation/FULL_APPLICATION_INTEGRATION_REPORT.md` | D-35 described as sealed | D-35 is OPEN (sealed register; owner record §5.1) |
| `docs/implementation/PHASE_BACKEND_OPEN_ISSUES_AND_OWNER_DECISIONS.md`, `API_CONTRACT_ALIGNMENT_UI_V1.md` | "D-24: 30 days" as settled | D-24 is OPEN; 30 days is the recommended default |
| `README.md` (before this closeout) | "573 tests" CI reference; per-phase branch status | 5,858 tests run on this branch (see the test report); README status updated |
| `SHA256SUMS.json` (D-38 baseline reseal, 2026-11-23) | Seals `README.md` and `docs/PROJECT_SPECIFICATION.md` | Both already differed from the seal at `8faa52e` (edited by later phases); README changed again here. The seal is historical and was not regenerated: resealing is an owner decision. `docs/evaluation/evaluation_dataset.json` and `gold_answers_policy.json` still match their seals |
| `tools/dev_synthetic_backend.py` docstring (before) | "Every response says provenance: live" | Fixed: demo containers report `demo_fixture` |
