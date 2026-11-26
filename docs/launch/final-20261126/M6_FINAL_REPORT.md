# M6 final report — retrieval experiments and prompting baseline

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverable 2. Implementation note with module-level detail: `docs/evaluation/M6_EVALUATION_TOOLING.md`.

## Status: **IMPLEMENTED — ACCEPTANCE BLOCKED** (was PARTIALLY IMPLEMENTED at `5711e3f`)

Every engineering item the closeout listed as not implemented now exists and is tested offline. Acceptance remains blocked: there is no frozen corpus, no gold annotation, no IIT or Qdrant access and no D06 configuration, so **no M6 acceptance run has happened and no retrieval-quality number exists.** Nothing below is corpus or provider evidence.

## Engineering items completed in this session

| Item (closeout gap) | Implementation | Tests |
|---|---|---|
| DB-backed `FreezeService` | `cii/evaluation/store.py` `PostgresFreezeService` (as `cii_eval`, insert-only; database computes digests and `frozen_at`) | `tests/integration/test_evaluation_services_pg.py` |
| DB-backed `EvaluationRunner` | `store.PostgresEvaluationRunner` + `CaseExecutor`; pre-checks, then the 0014 guards decide; CIE01–CIE06 → `EVAL_*`; one result per case; terminal status always set | same (dev run, held-out lock, freeze match/mismatch, immutability, partial/failed) |
| Case loader | `store.load_core_cases_into_database` (80 cases verbatim; refuses a different set) | same |
| Gold-annotation and binding tooling | `cii/evaluation/golds.py`; CLI `python -m cii.cli.eval` (`validate-*`, `import-*`, `load-cases`, `review-gold`, `freeze-bindings`, `freeze-golds`, `freeze`); L §4.1 rules: reviewer ≠ annotator, 100 % financial and ≥ 20 % narrative reviews, all 80 cases, bindings frozen first | `tests/unit/evaluation/test_golds.py`, integration CLI test |
| P1/P2/P3 non-agent baseline runner | `cii/evaluation/baseline.py`: frozen pack → rules-only policy gate → synthesis (one P2 repair) → citation validation → automatic metrics; factual correctness left `pending_human_rubric` (D-25); held-out only under a `prompt_baseline` freeze | `tests/unit/evaluation/test_baseline.py`, integration |
| Evidence-pack writer | `cii/evaluation/packs.py`: pack artifact + `evidence_pack` row as `cii_eval`; held-out packs need the matching retrieval freeze; SHA-256 verified on read | integration |
| Production `RankedRetriever` adapter | `cii/evaluation/adapters.py` `HybridRankedRetriever` (real `HybridRetriever` per chunker experiment index, binding scope, tuned `rrf_k`/`dense_k`/`lexical_k`) | `tests/unit/evaluation/test_adapters.py` |
| LIN-01 | `cii/evaluation/lineage.py` `CitationLineageAuditor`: citation → evidence → chunk → section → normalized → original → stored object → SHA-256 recomputed → SEC URL rebuilt from the verified archive CIK; six tamper cases each break one link | `tests/unit/retrieval/test_lin01_citation_lineage.py`, `tests/integration/test_lineage_index_readiness_pg.py` |
| LIN-03 | `lineage.compare_index_rebuild`: same point IDs, read-back, same top 10 for an index rebuilt into a new collection | integration |
| IDX-I-06 | existing `IndexService.verify` + sealed view: one document failing to embed → 2 verified / 1 ready, listed; after retry 2 / 2 | integration |

One cross-module change: `cii/agents/api.py` re-exports the agent's synthesis building blocks so the baseline synthesizes exactly as the agent does, through the public API only (the module-boundary test enforces this).

## Acceptance criteria (N §7 M6)

| Criterion | State | Blocker |
|---|---|---|
| Corpus and bindings frozen | Tooling ready; nothing frozen | M5 corpus (SEC egress approval) |
| Golds reviewed and frozen | Tooling ready; no gold exists | Annotators + independent reviewer (L §4.1), D-25 |
| Three chunking strategies evaluated | C1/C2/C3 implemented; grid runner ready | Experiment indexes (IIT embeddings, Qdrant, D06) |
| Dense, lexical and hybrid evaluated; Recall@5/10, MRR@10 | Metrics and grid ready | as above |
| Evidence sufficiency calibrated (τ) | Disabled until calibrated (H §6) | Dev golds |
| Retrieval configuration frozen | Freeze service ready | Dev selection run |
| Held-out evaluation under the freeze | Freeze-bound runner ready | Freeze |
| Serving index built and verified over the frozen corpus | Index lifecycle ready; refuses without D06 | D06 budget/tokenizer/layout, Qdrant v2.0.0 approval, capacity check (D-15) |
| Citation lineage (LIN-01) and integrity checks | Implemented, tested on synthetic answers | 20 real citations need live answers |
| P1/P2/P3 baseline report | Runner ready; report writers (Markdown/JSON) and `results_artifact_id` not built | Packs, IIT, human graders |
| Evidence packs persisted | Writer ready | Retrieval freeze |

## Remaining engineering (small)

* Report writers for L §3.1/§3.2 (`reports/*.md` + JSON) and writing `evaluation_run.results_artifact_id`.
* PD-02 / PD-03 / PD-06 owner rulings may require small changes to the metric rule, the dense-only protocol and the selection record before the first dev run.
