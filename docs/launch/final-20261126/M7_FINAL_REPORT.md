# M7 final report — deterministic financial intelligence

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverable 3.

## Status: **IMPLEMENTED — ACCEPTANCE BLOCKED**

No M7 code changed in this session: the closeout's M7 implementation was re-verified (suite green on Python 3.12 with PostgreSQL 16, and on 3.13) and no defect was found that warranted a change. Acceptance stays blocked by owner decisions and real-filing golds, which engineering cannot supply.

## Acceptance criteria (N §7 M7)

| Criterion | State | Evidence | What blocks acceptance |
|---|---|---|---|
| Metric definitions approved (D-19) | **Not approved** | `config/metric_catalogue.v1.0.yaml` status `proposed` (byte-identical to the sealed spec); `cii/finance/supplementary_metrics.v1.yaml` status `implementation_addition_pending_owner_approval` | Owner decisions D-19, D-20, D-21, D-36 (supplementary metrics were **not** promoted to normative) |
| Financial golds from real filings | **None** | — | M5 frozen corpus; hand-computed golds with 100 % second review (L §4.1); SEC egress |
| FIN tests pass | Pass | FIN-G-01 (every v1 metric, literal expected values), FIN-P-02, FIN-U-03/04/05 (runtime + static no-float), FIN-U-06 | — |
| Deterministic calculations match approved goldens | Match the **hand-computed synthetic** goldens only | `tests/unit/finance/test_engine_metrics.py` | Approved real goldens |
| Period alignment | Implemented, tested | `cii/finance/periods.py`, `test_periods.py` | Real-filing validation |
| XBRL fact selection (issuer/filing attribution, units/scales, missing/conflicting facts) | Implemented, tested | `cii/xbrl/selector.py`, `test_engine_semantics.py`, `tests/unit/xbrl` | M4 concept-coverage report for precedence confirmation |
| `Decimal` arithmetic only | Enforced | FIN-U-05 runtime + AST check | — |
| Calculation lineage LIN-02 | Implemented, tested offline | `cii/finance/lineage.py` (`Application.lineage`), 34 tests incl. tamper/conflict/CIK/catalogue; e2e offline in memory and PostgreSQL as `cii_worker` | Real Company Facts snapshots |
| LIN-01 and other provenance checks | See `M6_FINAL_REPORT.md` for LIN-01 | | Real citations |
| The LLM is never the authoritative calculator | Enforced | calculations only through `calculate_metric` / `compare_metrics`; critic V6 numeric support; RES-06/RES-15 | — |

## Required actions to accept

1. Owner decides D-19 (catalogue and precedence, after the M4 coverage report), D-20, D-21, D-36.
2. Owner authorizes SEC egress; the M5 corpus is frozen.
3. Annotators compute financial golds by hand from frozen filings with a 100 % second review.
4. Run calculation accuracy (`cii/evaluation/metrics.py` `calc_correct`) and LIN-02 on the real snapshots.
