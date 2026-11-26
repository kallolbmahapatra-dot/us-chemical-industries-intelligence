# M6 — Retrieval intelligence: implementation and acceptance report

**Status: PARTIALLY IMPLEMENTED** (acceptance also blocked by M5 and external inputs). Criterion-level detail: `TRACEABILITY_MATRIX.md` §M6.

## 1. Already implemented before this closeout (verified, not rebuilt)

* Canonical ingestion: HTML normalizer, 10-K/10-Q/8-K/exhibit sectioners, chunkers C1/C2/C3 matching `config/chunking.v1.0.yaml`, quality gates (`cii/ingestion/`).
* AMB08-D06 dense-unit planner (`cii/ingestion/dense_units.py`). It implements ADR-0017 D-02 items 1–5 and 7, fails closed, and refuses to plan without an approved numeric budget and a pinned tokenizer digest.
* Indexing lifecycle and Qdrant adapters (`cii/indexing/`, `cii/platform/vectorstore/`): payload v1, D10 index set, per-collection write authorization, fail-closed `doc_status`.
* Hybrid retrieval (`cii/retrieval/hybrid.py`, `fusion.py`):
  * dense, lexical (Qdrant full-text BM25, no phrase matching per AMB08-D07) and hybrid modes;
  * unit-to-chunk roll-up before RRF, with the H §5 tie-break total order;
  * duplicate collapse, a per-issuer minimum, one broadening step;
  * integrity checks (text hash, registry agreement, scope), counted and never trusted silently.
* Citation builder and validator V1–V8 and V4a (`cii/retrieval/citations.py`), with URLs built only from the verified archive CIK.
* Evidence packer (`cii/agents/evidence.py`) and the evaluation database guards (sealed SQL 0011/0014, verbatim).

## 2. Changed in this closeout

| Change | Files | Why |
|---|---|---|
| New evaluation harness (none existed) | `cii/evaluation/{dataset,metrics,freeze,selection,retrieval_experiment,robustness,errors,api}.py` | F §2.9 row 11 names `cii.evaluation`; M6 needs Recall@5/10, MRR@10, dev-only selection, freeze pre-checks and a selection report |
| EV-I-02 on the full implementation chain | `tests/integration/test_evaluation_freeze_guards_pg.py` | The sealed run covered `sql/0001–0014`; the implementation adds 0015–0017, which could weaken the guards |
| Owner decision record restored | `docs/decision-records/OWNER_DECISIONS_M6_M8_20261124.md` (cherry-picked, unchanged) | AMB08-D06/D07, D-37, QU-D-02/11 traceability was missing from the integrated branch |

## 2a. Review corrections (independent review, same day; `REVIEW_REPORT.md`)

* `2817626` fixed six defects in the new harness:
  * exact (`Fraction`) evaluation of the selection thresholds; float arithmetic had picked the worse chunker at an exact tie boundary;
  * tuned parameters bound into the grid, the selection and the held-out run;
  * held-out ids refused when passed as "dev";
  * dataset and overlay pinned to the D-38 seal and the sealed L §2 dev list;
  * invalid annotations and missing observations rejected;
  * `decoding_config` compared and the `qr-` prefix matched case-insensitively.

## 3. Verification

* `tests/unit/evaluation/test_metrics.py` covers EV-U-01…04 in 38 tests (30 originally; 8 added by the review). The Wilson values are checked against published reference values; the sign-test p-values are exact.
* `tests/unit/evaluation/test_protocol.py` covers the following in 54 tests (41 originally; the review added the boundary, parameter, pin, dev-id and H1-wording regressions):
  * EV-U-05: the held-out lock, every freeze-mismatch field and the SQLSTATE map;
  * EV-U-06: selection invariance over 25 random held-out fillings;
  * EV-U-07: robustness runs refused;
  * the H §2.2 tie rule and tie-break order;
  * the protocol order at harness level: dev grid → selection → report → freeze → held-out (EV-I-01);
  * the dataset/overlay checks: SHA-256, the 16 dev cases exactly as L §2, and refusal of an edited dataset or a moved partition.
* EV-I-02 on disposable PostgreSQL 16.15 with migrations 0001–0017: 127 passed (3 historical v0.9.2 reproductions skipped by design), 172/172 attempts raised the expected SQLSTATE.
* Existing retrieval, citation and indexing suites stay green (see `TEST_EXECUTION_REPORT.md`).

## 4. Required evaluations: status

| Evaluation (task brief / L §3.1) | Status |
|---|---|
| ≥ 3 chunking strategies, dense-only, lexical-only, hybrid | Harness ready (`run_dev_grid` enforces ≥ 3 chunkers × 3 modes); **not run**: no golds, no experiment indexes |
| Recall@5, Recall@10, MRR@10 | Implemented and tested on synthetic fixtures; no corpus result |
| Evidence-sufficiency calibration (τ) | Not done; τ stays disabled until calibrated on dev cases (H §6). See proposed decision PD-03 |
| Citation correctness and lineage | V1–V8 tested; LIN-01 not implemented (needs answers over the frozen corpus) |
| Dev, held-out and core-case evaluation | Harness and freeze pre-checks ready; blocked on golds and freezes |
| Retrieval configuration freeze | DB guards verified (EV-I-02); runner pre-checks implemented; DB-backed `FreezeService` not implemented |
| Frozen corpus / index verification | Blocked on M5 and on Qdrant access; LIN-03 and IDX-I-06 tests not implemented |

## 5. Technical decisions investigated

* **Physical Qdrant layout:** owner-conditional, with no preference. It needs the agreed tests on a real cluster and stays open.
* **Tokenizer artifact and hash:** not recorded and not invented. The public Hugging Face artifact cannot be fetched here (proxy 403), and the digest has to match the IIT deployment anyway.
* **Numeric token budget:** needs offline measurement on the frozen corpus with the pinned tokenizer, then owner approval.
* **Capacity and index configuration, schema conformance, embedding configuration:** no cluster or provider access; nothing was called or modified.
* **Authorized canonical chunk export:** none exists (no corpus).

## 6. Remaining M6 work (engineering, after the external inputs exist)

1. Gold annotation CLI (`cii eval annotate`) and binding tooling.
2. DB-backed `FreezeService` / `EvaluationRunner` as `cii_eval`.
3. Evidence-pack writer.
4. Non-agent P1–P3 baseline runner (L §3.2).
5. LIN-01, LIN-03 and IDX-I-06 tests.
6. A production `RankedRetriever` adapter over `HybridRetrieverImpl` per experiment index (`spans_from_result` already maps results to spans). The grid passes each parameter set (`rrf_k`, `dense_k`, `lexical_k`) to it.
