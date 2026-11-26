# M7 — Deterministic financial intelligence: implementation and acceptance report

**Status: IMPLEMENTED — ACCEPTANCE BLOCKED.** Blocked by D-19 (with D-20, D-21, D-36), the financial golds, and LIN-02 on real data. Detail: `TRACEABILITY_MATRIX.md` §M7.

## 1. Already implemented before this closeout (verified, not rebuilt)

* `config/metric_catalogue.v1.0.yaml` is byte-identical to the sealed `specs/metric_catalogue.v1.0.yaml`: 17 metrics, `definition_hash`, formula versions.
* `cii/xbrl/` Company Facts projection reads values from JSON text with `parse_float=Decimal`. It handles natural-key upserts, conflict marking and the selector policies of H §10.6.
* `cii/finance/engine.py` is a `Decimal` precision-34 engine. It covers:
  * the period resolution of H §10.5, with comparatives taken from the same basis filing;
  * the missing / variant / zero / negative / unit / period / conflict / recast semantics of H §11.3;
  * named rules (`debt_v1_rule`) and cross-checks;
  * companion values, half-up display rounding, and `calc_key` with insert-once persistence and full input provenance;
  * comparisons with the 31-day fiscal-alignment rule.
* Tests: FIN-G-01 runs every v1 metric on hand-computed facts (literal expected values with the arithmetic in comments, independent of the engine). FIN-P-02, FIN-U-03, FIN-U-04, FIN-U-06 and a runtime float check were also already present.
* `cii/finance/supplementary_metrics.v1.yaml` holds 8 reported-value metrics. Its header marks it *IMPLEMENTATION ADDITION, PENDING OWNER APPROVAL (D-19)*, which is accurate.

## 2. Changed in this closeout

| Change | Files | Why |
|---|---|---|
| LIN-02 verifier | `cii/finance/lineage.py`; wired in `cii/app_services/composition.py` (`Application.lineage`) | No implementation existed; only the `calc_key` half was unit-tested and nothing traced a fact to its stored snapshot |
| LIN-02 tests | `tests/unit/finance/test_lineage.py`; LIN-02 step in `tests/e2e_offline/test_offline_pipeline.py` | All 20 FIN-G-01 cases plus tamper cases; the composed stores, in memory and on PostgreSQL as `cii_worker` |
| FIN-U-05 static check | `tests/unit/finance/test_no_float_static.py` | N §3 asks for a static check; only a runtime check existed |

No golden was created or modified. No engine behaviour changed.

Review corrections (`63e718f`):
* LIN-02 now replays from the relational `calculation_input` rows (not the trace copy) and checks that nested inputs are the calculations those rows name.
* A fact later marked `conflicted` or `withdrawn` fails a `fact_active` check.
* Snapshot membership requires the snapshot's CIK to equal the fact's.
* A metric missing from the catalogue is a failed check, not a crash.
* The docstring now states that named rules are shared with the engine.
* FIN-U-05 documents its static limit (int/int division; a manual audit found none).

## 3. Verification

`tests/unit/finance`: 225 passed, including 34 LIN-02 tests and 2 FIN-U-05 tests. The offline e2e pipeline passes LIN-02 for `gross_margin_fy`, `net_profit_margin_fy` and `operating_cash_flow_margin_fy`, in memory and on PostgreSQL 16.15. The verifier:

* re-evaluates each expression with an evaluator separate from the engine's (named rules such as `debt_v1_rule` are shared definitions), from facts read back through the relational input rows;
* re-hashes the snapshot on read;
* detects a fact changed after the calculation, a stored value edited in place, a swapped input row, a fact conflicted after the calculation, a value missing from the snapshot, a corrupt snapshot or one of another CIK, an unstored calculation, a metric absent from the catalogue, and definition drift.

Known limit: request `params` are not persisted, so `calc_key` replay is limited to calculations without params. That is every current call site.

## 4. Required validation: status

| Validation | Status |
|---|---|
| FIN suite | Green |
| Accuracy against approved goldens | Hand-computed synthetic goldens green. **Financial golds from real filings do not exist** (L §4.1 steps 3–4 need the frozen corpus, annotators and a 100 % second review) |
| Definitions against D-19 | **D-19 OPEN**: the catalogue is the sealed proposal; owner approval pending |
| LIN-02 | Implemented and passing offline; real-data run blocked (no authorized Company Facts snapshots of corpus issuers) |
| Period alignment, selection edge cases, negative/missing/duplicate/conflicting data | Covered by existing tests |
| Unsupported calculations fail safely | Missing, invalid or conflicting inputs give `not_computable` / `not_meaningful` / `conflict` with reason codes and never a value; an unknown metric id fails with `CALC_UNKNOWN_METRIC` (non-retryable). The `REQUIRES_FILING_LEVEL_XBRL` warning code exists in the contracts, but no v1 metric needs filing-level XBRL, so the engine never emits it (D-21) |
