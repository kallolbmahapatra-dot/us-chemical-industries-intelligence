# M6 evaluation tooling and lineage checks (implementation note)

**Date:** 2026-11-26 · **Scope:** the M6 engineering items the closeout listed as not implemented
(`docs/closeout/m6-m8-20261126/M6_RETRIEVAL_REPORT.md`): DB-backed `FreezeService` and
`EvaluationRunner`, gold-annotation and binding tooling, the P1/P2/P3 non-agent baseline runner,
the evidence-pack writer, the production `RankedRetriever` adapter, and the LIN-01 / LIN-03 /
IDX-I-06 tests.

**Evidence class:** implemented and tested **offline on synthetic fixtures** (deterministic fake
chat and embedding models, the HTTP-level fake Qdrant, a local object store, a disposable
PostgreSQL 16 with migrations 0001–0017). **No result is corpus-quality or provider evidence.** No
gold was written, no case was annotated, no provider was contacted, and no component was run on a
held-out query.

## What exists now

| Item | Module | What it does | Tests |
|---|---|---|---|
| Case loader | `cii/evaluation/store.py` `load_core_cases_into_database` | Loads the 80 committed cases into `evaluation_case` verbatim (dataset + overlay); a no-op when identical, refuses a different set | `tests/integration/test_evaluation_services_pg.py` |
| `FreezeService` (F §2.9) | `store.PostgresFreezeService` | Insert-only freezes as `cii_eval`; computes `config_hash`, records the commit; the database computes the digests and `frozen_at`; parent-freeze kind checked | same |
| `EvaluationRunner` (F §2.9) | `store.PostgresEvaluationRunner` + `CaseExecutor` protocol | Resolves `case_ids`, runs the `freeze.py` pre-checks, inserts the run, executes each case through the protocol's executor, records one `evaluation_result` per case, ends `succeeded` / `partial` / `failed` (never left `running`); `CIE01`–`CIE06` → `EVAL_*` | same (dev run, held-out lock, freeze match/mismatch, immutability, partial/failed) |
| Bindings and golds (L §4) | `cii/evaluation/golds.py` | L §4.2 / §4.3 / §4.4 schemas for reviewed files; validation against the dataset (gold type vs scoring profile, overlay policy outcome, no unknown/supplemental case); span verification against the stored normalized document; review (reviewer ≠ annotator); freeze rules (all 80 cases, 100 % financial and ≥ 20 % narrative reviews, frozen bindings first) | `tests/unit/evaluation/test_golds.py`, integration |
| Operator CLI | `python -m cii.cli.eval` | `validate-bindings`, `validate-golds`, `load-cases`, `import-bindings`, `freeze-bindings`, `import-golds`, `review-gold`, `freeze-golds`, `freeze` | integration (`test_the_cli_drives_the_workflow_and_reports_refusals`) |
| Evidence packs (L §1, §3.2) | `cii/evaluation/packs.py` | `build_pack` labels the frozen retrieval result (+ calculations); the writer stores the pack JSON as an `evidence_pack` artifact and the row as `cii_eval`; held-out packs need the matching retrieval freeze; `load` verifies the SHA-256 | integration |
| P1/P2/P3 baseline (L §3.2) | `cii/evaluation/baseline.py` | Frozen pack → rules-only policy gate → synthesis (one P2 repair) → citation build/validate → automatic metrics; factual correctness and completeness stay `null` (`pending_human_rubric`, D-25); frozen fields = prompt versions, decoding, packer budget, `max_tokens`, strategy, model | `tests/unit/evaluation/test_baseline.py`; integration (dev-only until a `prompt_baseline` freeze) |
| `RankedRetriever` (L §3.1) | `cii/evaluation/adapters.py` `HybridRankedRetriever` | Runs `HybridRetriever` on each chunker's experiment index with the binding scope and tuned `rrf_k` / `dense_k` / `lexical_k`; maps hits to normalized-artifact spans | `tests/unit/evaluation/test_adapters.py` |
| LIN-01 (N §4) | `cii/evaluation/lineage.py` `CitationLineageAuditor` | Read-only chain: citation → `answer_evidence` → chunk → section → normalized → original artifact → stored object → SHA-256 recomputed → SEC URL rebuilt from `archive_cik` (a header filer) | `tests/unit/retrieval/test_lin01_citation_lineage.py` (memory), `tests/integration/test_lineage_index_readiness_pg.py` (PostgreSQL) |
| LIN-03 (N §4) | `lineage.compare_index_rebuild` | Same point IDs, collection read-back, same top 10 per dev query for an index rebuilt into a new collection | integration |
| IDX-I-06 (N §3) | (existing `IndexService.verify`, sealed view) | One document's chunks fail to embed → `verify` and `v_corpus_retrieval_readiness` report 2 / 1 and list it; after the retry 2 / 2; the manifest carries `corpus_documents_total/ready` | integration |

## Still blocked (external)

* **Real runs of every item above** need the M5 frozen corpus, frozen bindings and golds written
  and reviewed by people (L §4.1; D-25 graders), IIT chat and embedding access, Qdrant access with a
  per-collection write authorization, and the D06 tokenizer, budget and layout decisions.
* **LIN-01 on 20 real citations** needs live answers over the frozen corpus; the synthetic scenario
  produces one cited chunk per answer, so the tests audit every citation they produce.
* **LIN-03 / IDX-I-06 on the serving index** need the serving index built over the frozen corpus.
* `results_artifact_id` is not written yet (results are in `evaluation_result` rows); the report
  writers of L §3.1/§3.2 (`reports/*.md` + JSON) are not part of this change.
* Factual correctness / completeness grading (rubric R-FACT, second grader, Cohen's κ) is a human
  process (D-25) and is not tooled beyond the append-only `grades` column.
