# CII owner decision record — M6 and M8

**Decision date:** 2026-11-24  
**Decision authority:** Project owner  
**Status:** Six owner selections recorded; dependent baseline amendments and implementation gates remain open.  
**Repository target:** Documentation-only change. This record does not amend the sealed architecture package or approve implementation/live operations.

## Later decision reconciliation — 2026-12-01

This record remains a historical snapshot of the six selections made on 2026-11-24. Later
owner-approved decisions and engineering evidence supersede the open items below where noted:

- **D06 dense-unit contract and layout:** ADR-0019 §2 delegated the detailed choices to offline
  evidence. The 2026-11-30 benchmark record
  (`docs/decisions/D06_BENCHMARK_DECISION_20261130.md`) records the selected
  `multivector_maxsim` layout, pinned tokenizer revision, 480-token input budget and aggregation
  details. This later selection supersedes the conditional/no-layout-selected status in §1 as
  of 2026-11-24.
- **D07 no-phrase direction:** carried into proposed Qdrant collection specification v2.0.0 §5.
  Formal approval of v2.0.0 remains pending; v1.0.1 remains the interim governing contract until
  that approval. The historical warning in §2 remains applicable.
- **D-37 issuer scope:** reaffirmed in ADR-0017 D-04: maximum 12 research-ready issuers with
  per-issuer quotas.
- **QU-D-02 and QU-D-11:** the 2026-11-24 selections remain the recorded direction: bounded
  conversational context behind a feature flag, default OFF, and a separate 220-case robustness
  suite. They do not replace the core agent evaluation or its exit criteria.
- **D-24 visitor retention:** open on 2026-11-24; subsequently decided by ADR-0020
  (2026-12-01) as 3 days after last activity for visitor sessions and associated UI research
  history. Other retention categories remain undecided.

This addendum does not amend the sealed architecture package, approve any still-pending
specification, or authorize live operations.

---

## 1. Decisions recorded from the owner's written instruction

The project owner explicitly selected the following six outcomes:

| Area | Owner-selected outcome | Repository decision reference | Effect and boundary |
|---|---|---|---|
| M6 embedding input design | **Dense embedding units derived from canonical chunks** | `AMB08-D06` (AMB-08 proposal) | Owner selects the units architecture as the direction. Canonical chunks remain the authoritative citation/evaluation unit; dense unit hits must roll up to the canonical chunk before chunk-level fusion/deduplication. This is an explicit alternative/refinement to the options currently written in AMB08-D06; the detailed contract and amendments remain to be drafted. |
| Qdrant physical layout | **Conditional; no layout selected now** | AMB-08 layout follow-up | Do not commit to carrier-point or multivector. Select only after the agreed capability, retrieval-equivalence, completeness, capacity and determinism tests. This decision expresses no preference between the layouts. |
| BM25 phrase matching | **No phrase matching** | `AMB08-D07`, option B | Owner selects word/lowercase/Snowball English/English stopwords/BM25 with phrase matching disabled. This departs from the currently owner-approved Qdrant collection specification v1.0.1, which requires phrase matching. The new behaviour must not be used for collection creation or indexing until the governing specification and validator are formally amended and approved. |
| M8 conversational context | **Bounded context behind a feature flag, default OFF** | `QU-D-02`, option (b) | Bounded slot inheritance may be implemented behind a flag, but must remain disabled by default. It must be included in the agent-freeze configuration if enabled. |
| M8 industry research without issuer selection | **Maximum 12 research-ready issuers, with per-issuer quotas** | `D-37` in the sealed decision register | Owner selects the existing recommended scope. This does not change the separate selected-issuer limit in D-35 or comparison rules. |
| M8 robustness evaluation | **220-case suite** | `QU-D-11` | Owner selects the 220-case suite. The proposal's current allocation is 28 dev-seeded, 60 seedless development and 132 seedless final cases. Preserve partition isolation and the existing M8 exit criteria; this selection does not add or weaken exit criteria. |

### Identifier collision safeguards

The repository already uses `D-01` through `D-41` in the sealed architecture decision register. In particular:

- Sealed-register `D-06` means **supplemental discovery SICs outside 2800–2899**. It is not changed by the owner's M6 units decision.
- `AMB08-D06` is the separate Qdrant proposal identifier for embedding input and chunk size.
- Sealed-register `D-07` is a different decision from `AMB08-D07`; the latter concerns BM25 text-index behaviour.
- `D-17` concerns the BM25 implementation choice (Qdrant full-text BM25 versus sparse IDF fallback), not phrase matching.
- `D-37` is the sealed-register industry-research scope decision.
- `QU-D-02` and `QU-D-11` are question-understanding proposal identifiers.

No new `D-42`…`D-59` identifiers are created by this record. Any future numbering must first be reconciled with the repository's established `AMB08-` and `QU-D-` namespaces and its sealed D-01…D-41 register.

## 2. What these decisions do not approve

These are owner decisions on the six selected outcomes only. They do **not**:

- approve the full AMB-08 proposal, the full question-understanding proposal, or Opus's revised R1 package;
- decide the embedding provider or resolve the IIT-versus-Qdrant-Cloud-Inference provider references;
- approve a physical Qdrant layout;
- approve the detailed unit planner, tokenizer artifact, input-window/overflow policy, header overflow behaviour, table-header repetition, unit identity, query-fit rule, aggregation implementation or readiness exception policy;
- amend the approved Qdrant collection specification v1.0.1, ADRs, data model E, SQL, payload contract, validators or sealed architecture package;
- authorize repository changes beyond this decision-record branch/PR, merges, migrations, collection creation, embeddings, upserts, live provider/cluster calls or deployment.

The current approved v1.0.1 Qdrant contract remains governing until a separately approved amendment replaces it. In particular, `no_phrase` is an owner-selected amendment direction, not permission to deploy a phrase-disabled collection under the unchanged v1.0.1 contract.

## 3. Required specification and contract amendments

| Decision | Dependent artefacts requiring reconciliation | Still required before implementation |
|---|---|---|
| `AMB08-D06` — dense units | AMB-08 D06/D06a/D06b/D06c proposal; chunking specification; ADR-0010 and a new/revised ADR; chunk and embedding-unit contracts; payload and index-manifest schema; data model E; SQL generated from E; Qdrant adapter/validator; ingestion/readiness rules; retrieval aggregation and trace schema; M6 experiment/evaluation protocol | Define deterministic unit planning and identifiers; serialized input/hash semantics; tokenizer provenance and provider-fit/overflow behaviour; table/header treatment; unit-to-chunk roll-up; all-units completeness; capacity and deterministic rebuild tests. Any change to owner-approved D-29 data-model content requires a separate concrete-text owner vote. |
| Conditional Qdrant layout | Qdrant collection/payload contract; VectorStore interface; upsert/query/delete paths; validator; readiness checks; trace fields | Fix layout acceptance gates before testing. Compare carrier-point and multivector against the same controls. Record results and obtain a later owner selection. No layout is selected in this record. |
| `AMB08-D07` — no phrase matching | Qdrant collection specification v1.0.1 → separately versioned replacement; ADR-0004; PR #4 preflight validator and tests; BM25 retrieval configuration and M6 freeze fields | Resolve the authority/amendment vehicle first. Until the replacement is separately approved, v1.0.1's phrase-matching requirement remains in force. |
| `QU-D-02` — context flag off | ADR-0011 decision 7; architecture I §11; context design and feature-flag configuration; agent freeze; context isolation tests | Approve/adopt the wider question-understanding proposal changes that are actually needed. Keep flag default OFF; do not add a new persistence schema unless separately decided. |
| `D-37` — issuer scope 12 | Sealed decision register's D-37 row in a future versioned package/revision; ADR-0011 scope wording; planner scope limits and tests | Preserve per-issuer quotas and explicit research-ready eligibility. Do not modify the sealed v0.9.3 register in place. |
| `QU-D-11` — 220 cases | Robustness evaluation plan; evaluation protocol/reporting; case manifests and partition custody; test/report tooling | Preserve the proposed 28/60/132 allocation unless revised by an explicit decision; prevent final-partition leakage; identify a custodian independent of implementation; keep robustness reporting separate from the 80-case core agent evaluation. |

## 4. Remaining M6 blockers

### 4.1 AMB-08 decisions and contract conflicts

The following AMB-08 items remain open in the proposal:

- `AMB08-D09` citation-text placement;
- `AMB08-D10` index set and echoes;
- `AMB08-D11` fiscal-year rule;
- `AMB08-D12` embedding port, canary and M1 wording. The separate D12-R data-handling/residency choice is already recorded; it does not close these other D12 choices.

Decision status:
- `AMB08-D01`–`D05`: owner-selected outcomes.
- `AMB08-D06`: high-level direction selected — dense embedding units derive from canonical chunks; canonical chunks remain the citation/evaluation unit; unit hits roll up before chunk-level fusion/dedup. Detailed unit contract and amendments remain open.
- `AMB08-D07`: no-phrase direction selected (word/lowercase/Snowball English/English stopwords/BM25). Spec v1.0.1 still governs and requires phrase matching until a separately approved replacement takes effect.
- `AMB08-D08`: drafting direction selected; the resulting spec v2.0.0 and ADR-0004 amendment note require separate approval.
- `AMB08-D12-R`: owner-selected data-handling/residency direction; remaining D12 port, canary and M1 wording choices remain open.

This is status reporting only. It does not enlarge the six decisions in §1 or approve implementation.

### 4.2 Other M6 decisions and evidence gates

- **D-15:** Qdrant Free for M1–M6 is already decided; the M6 capacity check is still required before the serving index.
- **D-17:** full-text BM25 if the cluster is at least 1.20, otherwise sparse IDF, remains to be confirmed against actual capability. This is separate from the no-phrase decision.
- **D-18:** no reranking in MVP remains a recommendation, not an owner decision.
- **D-25:** human grading, second-grader sampling, the 16-case dev subset, held-out isolation and freeze/reporting rules remain open.
- **M5 exit:** the verified corpus must be frozen before M6 indexing; M5 counts verified unique source documents, not chunks.
- **Provider and cluster evidence:** preflight, Qdrant capability/read-back, actual embedding-window/overflow behaviour, tokenizer agreement, BM25 behaviour and measured capacity remain evidence gates. No live evidence is claimed by this record.
- **M6 order:** golds freeze first; experiment indexes and selection use dev only; retrieval freeze precedes the full serving index and held-out run; prompt tuning is dev-only before prompt freeze.

## 5. Remaining M8 blockers

### 5.1 Sealed M8 decisions

- **D-24:** retention periods — open.
- **D-27:** whether agent tools are read-only against SEC and refresh through a job queue — open.
- **D-28:** session persistence mechanism — open.
- **D-35:** selected-issuer and comparison limits — open.
- **D-37:** industry research cap of 12 with per-issuer quotas — owner-selected in this record; formal sealed-package revision remains pending.

### 5.2 Question-understanding proposal

`QU-D-02` and `QU-D-11` have owner-selected outcomes. The other decisions `QU-D-01`, `QU-D-03`–`QU-D-10`, and `QU-D-12`–`QU-D-22` remain open. Priority items include:

- adoption of the proposal and its milestone split (`QU-D-01`, `QU-D-03`);
- issuer scope derived from mentions and short-name/co-registrant resolution (`QU-D-04`, `QU-D-05`);
- metric lexicon and reported-amount planning (`QU-D-06`, `QU-D-19`);
- understanding-record persistence (`QU-D-08`);
- clarification rate-limit treatment (`QU-D-10`);
- robustness targets, invariant status and final-partition custody (`QU-D-12`, `QU-D-14`, `QU-D-16`, `QU-D-17`, `QU-D-22`);
- core evaluation mode and ticker/fuzzy safeguards (`QU-D-15`, `QU-D-20`);
- context-resolver timing relative to agent freeze (`QU-D-21`).

### 5.3 Milestone dependency that cannot be bypassed

M8 real agent tools/prompts and full orchestration remain gated on **both M6 and M7 exits**. The existing milestone plan permits only the agent skeleton (state model, graph wiring with stub nodes, JSON extraction utilities and unit tests) before those gates. The 220-case robustness suite does not replace or alter the existing 80-case M8 evaluation or the M8 exit criteria.

## 6. Opus R1 review: useful findings and items not adopted

The supplied Opus review is treated as technical review input, not owner authority. Its findings should be reconciled with the repository before further ballots.

1. **Identifier scheme:** Opus's proposed D-42…D-59 allocation is not adopted. The repository's AMB-08 register explicitly uses `AMB08-D01…D12` to avoid collisions with sealed `D-01…D-41`; the question-understanding proposal uses `QU-D-` identifiers.
2. **Embedding-provider conflict:** Opus R1 states the baseline embedding provider is IIT. PR #4 describes Qdrant Cloud Inference E5 dense embeddings alongside IIT Qwen chat. This is a material cross-artifact conflict and must be resolved from the controlling approved decision/ADR before provider-specific unit design or preflight assumptions are accepted. The owner made no provider selection in the six decisions above.
3. **Physical layout:** Opus recommends preferring multivector if it passes. The owner selected conditional layout only; no preference is approved.
4. **D-29/data model:** Opus identifies a potential data-model amendment and proposes a later vote. No D-29 amendment is approved here. The concrete E text and any resulting SQL/schema change require a separate owner decision.
5. **Other technical proposals:** tokenizer ratification, header-overflow handling, table-header repetition, zero-margin policy, query-side fit, max aggregation, unit ID algorithm, readiness exceptions and the proposed v0.10.0 package vehicle remain open unless separately selected by the owner.

## 7. Recommended closure order

1. Reconcile the authoritative embedding-provider decision across ADR-0004, ADR-0010, ADR-0013, the master prompt and the M1 implementation branch.
2. Close AMB08-D08 (authority/amendment vehicle), then draft the formal D06 units and D07 no-phrase amendments without touching sealed baselines.
3. Close the detailed unit-planning, tokenizer/provider-fit, table and readiness contracts; keep Qdrant layout conditional until evidence-based comparison.
4. Close D-17, D-18 and D-25; complete M5 corpus freeze and M6 evidence gates.
5. Close M8 D-24, D-27, D-28 and D-35; resolve the priority QU-D decisions and final-partition custody.
6. Preserve the M6/M7-before-M8 integration gate and the existing M8 evaluation/exit criteria.

## 8. Source references

- [Sealed unresolved-decision register, architecture v0.9.3](../../architecture-design/v0.9.3/registers/UNRESOLVED_DECISIONS_REGISTER.md)
- [M6/M8 milestone plan, architecture v0.9.3](../../architecture-design/v0.9.3/O_MILESTONE_PLAN.md)
- [AMB-08 Qdrant reconciliation proposal, PR #7](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/tree/feat/amb08-qdrant-reconciliation/docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION)
- [Question-understanding proposal, PR #6](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/tree/feat/question-understanding-architecture/docs/architecture-proposals/question-understanding)
- [M1 Qdrant/embedding decision, PR #4](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/4)
- [Integration/persistence foundation, PR #5](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/5)

---

**Recording note:** This file records the project owner's six explicit decisions as of 2026-11-24. It is not the versioned architecture amendment, does not update the sealed decision register, and does not make any pending recommendation binding.
