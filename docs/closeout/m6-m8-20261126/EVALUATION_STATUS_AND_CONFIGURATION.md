# Evaluation results and configuration references

**Real-data evaluation results: none.** No retrieval experiment, prompt baseline, agent evaluation or robustness run has been executed on corpus data. Golds, bindings, a frozen corpus and provider access do not exist yet. No number in this repository is a corpus-quality or model-quality result.

## 1. What was executed, and on what data

| Run | Data | Result | Classification |
|---|---|---|---|
| EV-U-01…04 metric tests | Hand-made synthetic spans, observations and samples | 38/38 pass | Harness verification |
| EV-U-05/06/07, EV-I-01 (harness level), dataset/overlay checks, QU-D-11 custody | Real frozen dataset and overlay (case IDs, split, SHA-256 only, no golds); synthetic retrieval scores | 54/54 pass | Harness verification |
| Synthetic dev grid (3 chunkers × 3 retrievers × 2 parameter sets) through `run_dev_grid` → `select_retrieval` → report → freeze → `run_heldout_confirmation` | `FixtureRetriever` ranked lists (synthetic) | Selection = `c2_section_recursive_v1`, `rrf_k = 60` **by construction of the fixture** | Harness verification, **not** a chunker comparison |
| EV-I-02 database adversarial matrix | Disposable PostgreSQL 16.15, migrations 0001–0017 | 127 passed, 172/172 expected SQLSTATEs | Database enforcement verified (local, not the target database) |
| LIN-02 | Synthetic reference issuer; offline pipeline snapshot (synthetic Company Facts) | All checks pass; tamper cases detected | Lineage mechanism verified, not on real filings |
| SEC-T-01 | Independently written corpus; dataset cases 076–080 | 40/40 corpus items as labelled; 18/18 plain controls and 5/5 note-allowed controls allowed; 076–080 refused | Deterministic security regression |

## 2. Frozen inputs (references for the future runs)

| Input | Version | SHA-256 |
|---|---|---|
| `docs/evaluation/evaluation_dataset.json` | 1.0.0, 80 cases | `5f7adea645b052b8424a889cbae85afed0f9085891cf347c8997b20458cf65f0` (equals overlay `base_dataset.sha256`) |
| `docs/evaluation/evaluation_errata.v1.0.2.json` | 1.0.2, owner-approved 2026-11-23 | `d22aa41a4b162f16fffaf9b92b4dde4f96d8e3ee1e7fa8a3cb6c2eb35cda8cb5` |
| `docs/evaluation/forward_looking_extension.v1.0.0.json` | supplemental 20, locked | `bc47a19ce04600419a6dd90f7dcd4b4752c25eb3c65bb58cdf6975e0528d2b47` |
| `docs/evaluation/gold_answers_policy.json` | baseline | `e91b8c26eed12eb1334916c68cf72f95e4114f0918f9a3b4d7bcc30993eff5ab` |
| `config/chunking.v1.0.yaml` | 1.0.0 (proposed) | `4eca47272d335daf17b5eefd3d059f97b424fcbd37e50a694d6025a0467a56e8` |
| `config/metric_catalogue.v1.0.yaml` | 1.0 (proposed, D-19) | `66a7fe64b20eae3714850f14b6f7ef4fd74b4134ee790cac6c72b9d8d5463c2f` |
| `config/concept_groups.v1.0.yaml` | 1.0 (proposed, D-19) | `90837ac56eebc6aa153b6f9b6efe7a1a59c7d2fc79d8d10a9587c01e7d00332f` |
| `cii/finance/supplementary_metrics.v1.yaml` | pending owner approval | `f586c89170105596a6a5c2308b8b3094e6a0fb905d9fd2be7d0a5e126a81c3b1` |
| `prompts/synthesis/P1.v1.md` / `P2.v1.md` / `P3.v1.md` | v1, not frozen | `92738663…1d413` / `d38d7ae5…75e49` / `126d213b…c6010` |
| `prompts/system/base.v1.md` | v1, not frozen | `d6bfe2f45e2eec2eb2b932d45fcfd57ff9288b02a33d4d4971f41272302e8b9f` |
| `db/migrations/sql/0014_evaluation_freeze_enforcement.sql` | sealed (byte-identical to package 0.9.3) | `15f7fcbea10639ba29016ad96dbdcf500a30d3a76d88bffcdf9d39ff63ed834d` |
| `tests/security/injection_corpus.yaml` | 1.0 (new) | `e480ce51749b5546e31209451f95c3b2b0f127dc5d1795eb9ed6e8b7f6bc8cfa` |

Dev subset (L §2, overlay ERR-05): CII-US-001, 002, 013, 021, 022, 024, 036, 037, 046, 047, 056, 057, 066, 071, 076, 077. That is 16 cases; the other 64 are held out. `load_core_cases` refuses any dataset whose SHA-256 differs and any overlay that moves a case between partitions.

## 3. Configuration that a retrieval freeze must record

From `config/chunking.v1.0.yaml` → `experiment.freeze.frozen_fields`, plus the decisions still open:

* chunker id; retriever mode; `rrf_k`, `dense_k`, `lexical_k` (grid `{20, 60, 100}` × `{20, 40, 80}` × `{20, 40, 80}`); `final_k = 10`; per-issuer rules; τ (disabled until calibrated);
* embedding model and canary hash — open (IIT bge-small-en-v1.5; tokenizer digest unsupplied);
* lexical configuration — Qdrant full-text BM25, word / lowercase / Snowball English / English stopwords, no phrase (AMB08-D07); D-17 confirmation open;
* dense-unit planner version, numeric budget, serializer `dense_serializer_v1`, physical layout and score aggregation — open (AMB08-D06 gates);
* the Recall@k quote-rule reading (PD-02) and the dense-only scoring point (PD-03), to be fixed before the first dev run.

The selection's part of the freeze comes from `RetrievalSelection.frozen_config()`: chunker, retriever mode and tuned parameters. The held-out confirmation runs exactly these. `cii.evaluation.freeze.config_hash` computes `sha256(canonical_json(frozen_config))`, the value migration 0011 stores and 0014 compares.

## 4. How to run the protocol once the inputs exist (order fixed by O §3.1)

1. Freeze golds (dev + held-out) → `gold_version`.
2. Build experiment indexes C1–C3 over the sub-corpus.
3. Run `run_dev_grid(dev cases only)` through a `HybridRetrieverImpl` adapter, once per parameter combination.
4. Run `select_retrieval`, then `render_selection_report`, and commit the report.
5. Record the retrieval freeze (`FreezeService`, as `cii_eval`).
6. Run `run_heldout_confirmation`.
7. Build the serving index and run LIN-03 / IDX-I-06.
8. Build evidence packs, tune prompts on dev cases, record the prompt freeze, and run P1–P3 on 80 cases.
9. Run `select_prompt_strategy` on dev results.
10. Tune the agent on dev cases, record the agent freeze, and run the 80-case agent evaluation.
11. Then run the QU-D-11 final partition once (`authorize_final_run`).
