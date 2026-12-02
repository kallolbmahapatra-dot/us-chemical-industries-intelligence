# CII functional remediation — 2026-12-02

Additive record of the "Comprehensive Functional Remediation, Financial Accuracy, Chatbot Quality and Live Application
Validation" mandate. It does not replace any earlier report: the capstone reports of 2026-11-30 (`../capstone_20261130/`) and every
earlier verification record are unchanged. The readiness deployment of 2026-12-02 morning (PR #51, `ebfc857`) is the
baseline here (`01_BASELINE.md`).

| Document | Content |
|---|---|
| [01_BASELINE.md](01_BASELINE.md) | State before any change: `main`, PRs, deploy, health, database revision, index, model, data freshness |
| [02_DEFECT_REGISTER.md](02_DEFECT_REGISTER.md) | Every defect (R-01 … R-26): where seen, root cause, fix, commit, PR, tests |
| [03_TESTS_AND_COMMANDS.md](03_TESTS_AND_COMMANDS.md) | Commands, full-suite results per PR, new tests by mandate area, local harness |
| [04_SEC_TRUTH_TABLE_METHODOLOGY.md](04_SEC_TRUTH_TABLE_METHODOLOGY.md) | Independent SEC truth table (17 issuers × 26 metrics) and the result (442/442 equal) |
| [05_ACCEPTANCE_RESULTS.md](05_ACCEPTANCE_RESULTS.md) | Local real-data acceptance across the remediation |
| [06_PRODUCTION_MODEL_VALIDATION.md](06_PRODUCTION_MODEL_VALIDATION.md) | Live validation with Qwen3-8B: per-scenario answers, expected SEC values, citations, run ids, latency |
| [07_CITATION_QUALITY.md](07_CITATION_QUALITY.md) | Citation validation results and the SEC check of every live calculation |
| [08_DEPLOYMENT_EVIDENCE.md](08_DEPLOYMENT_EVIDENCE.md) | PRs, CI, merge commits, deploy ids, post-deploy checks, rollback targets |
| [09_REMAINING_LIMITATIONS.md](09_REMAINING_LIMITATIONS.md) | Open owner decisions and functional limitations |
| [decisions/](decisions/) | Owner decision papers D-19/A (debt), D-19/B (net income attribution), D-19/C (cash), D-19/D (pre-tax substitutes), and the SEC evidence behind them |

Production safety: no migration, schema or data change; no Qdrant, Storage, retention or provider change; no paid
resource; no secret in any file. Production was inspected read-only (Render API, Supabase read-only SQL, public health
endpoint, the public UI).
