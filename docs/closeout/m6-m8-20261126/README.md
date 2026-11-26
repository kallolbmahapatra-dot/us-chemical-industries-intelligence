# M6 / M7 / M8 closeout — final milestone status and release readiness

**Date:** 2026-11-26 (revised after the independent review) · **Branch:** `claude/pensive-fermi-ndfyta`, started from `deployment/production-hosting-20261125` @ `8faa52e482034798382637c26f44e7b92304fe22` (the previously audited commit; the head of PR #24). Local commits only, nothing pushed or merged.

## Final status

| Milestone | Status | Why not accepted |
|---|---|---|
| **M6** Retrieval intelligence | **PARTIALLY IMPLEMENTED** | Engineering still missing: gold-annotation tooling, the non-agent P1–P3 baseline runner, the evidence-pack writer, DB-backed `FreezeService`/`EvaluationRunner`, LIN-01/LIN-03/IDX-I-06 tests. External: M5 frozen corpus, golds, IIT embeddings, Qdrant access, the D06 tokenizer digest, token budget and physical layout |
| **M7** Deterministic financial intelligence | **IMPLEMENTED — ACCEPTANCE BLOCKED** | D-19 (and D-20, D-21, D-36) open; no financial golds from real filings; LIN-02 verified offline only |
| **M8** Agent orchestration and evaluation | **IMPLEMENTED — ACCEPTANCE BLOCKED** | M6/M7 entry gates; no agent freeze; no 80-case evaluation; 220-case suite content not authored (custody tooling done) |

**No milestone is ACCEPTED.** **Release readiness: not release-ready.** By N §7, a release needs M6–M8 accepted plus M9 (deployment on the target host, full security suite, image and secret scans) and the open launch blockers of `docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md` (e.g. retention not enforced, D-24). None of these is met.

## Documents

| # | Deliverable | File |
|---|---|---|
| 1 | M6 implementation and acceptance report | [M6_RETRIEVAL_REPORT.md](M6_RETRIEVAL_REPORT.md) |
| 2 | M7 implementation and acceptance report | [M7_FINANCIAL_REPORT.md](M7_FINANCIAL_REPORT.md) |
| 3 | M8 integration and acceptance report | [M8_AGENT_REPORT.md](M8_AGENT_REPORT.md) |
| 4 | M6/M7/M8 traceability matrix | [TRACEABILITY_MATRIX.md](TRACEABILITY_MATRIX.md) |
| 5 | Decision and blocker register | [DECISIONS_AND_BLOCKERS.md](DECISIONS_AND_BLOCKERS.md) §1–§3, §5–§6 |
| 6 | Test execution report | [TEST_EXECUTION_REPORT.md](TEST_EXECUTION_REPORT.md) |
| 7 | Evaluation results and configuration references | [EVALUATION_STATUS_AND_CONFIGURATION.md](EVALUATION_STATUS_AND_CONFIGURATION.md) |
| 8 | Remaining external dependency list | [DECISIONS_AND_BLOCKERS.md](DECISIONS_AND_BLOCKERS.md) §4 |
| 9 | Final milestone status and release readiness | this file |
| 10 | Independent closeout review (before publication) | [REVIEW_REPORT.md](REVIEW_REPORT.md) |

## What this closeout changed (commits on the branch)

| Commit | Change |
|---|---|
| `129ea6b`, `041e790` | Owner decision record of 2026-11-24 (AMB08-D06/D07, D-37, QU-D-02, QU-D-11) cherry-picked unchanged from PR #8; it was missing from the integrated branch |
| `8badc49` | New `cii.evaluation` harness (EV-U-01…07, harness-level EV-I-01, QU-D-11 custody) and the EV-I-02 suite on migrations 0001–0017 |
| `13a18fc` | LIN-02 lineage verifier (`Application.lineage`) and the FIN-U-05 static no-float check |
| `ff4287a`, `f118c3b` | Prompt-injection gate fixes and the SEC-T-01 corpus/tests (formatter churn removed in the second commit) |
| `c469d5f` | Honest provenance for demo data, honest readiness, no contradictory 429 headers, internal routes off in staging, Gitleaks allowlist `AND`, UI note that questions are independent |
| `7c3fa8b` | This closeout, `.python-version`, README status |
| `2817626` | Review fix: exact selection arithmetic, freeze-bound parameters, sealed dataset/dev pins, held-out ids refused as dev, invalid annotations rejected |
| `63e718f` | Review fix: LIN-02 replays from the relational input rows; fact status, snapshot CIK and catalogue checks |
| `6d603ba` | Review fix: injection gate no longer refuses research questions that mention secret or prompt words |
| `18e743e` | Review fix: OpenAPI document independent of the Python version (snapshot byte-identical) |
| `b44e360` | `REVIEW_REPORT.md`; corrected matrix, register and reports |
| (final docs commit) | Final test execution report |

Classification of evidence: **original implementation** is the PRs #22–#24 code, kept as is. **New implementation** is the commits above. **New test results** are in `TEST_EXECUTION_REPORT.md`. **Real-corpus or provider validation:** none. **Owner decisions:** `DECISIONS_AND_BLOCKERS.md` §1. **Outstanding external dependencies:** §4 of the same file.

## Recommended next actions (in order)

1. Owner reviews and approves PD-01…PD-08 (PD-07: how to report the exposed policy cases) and closes D-19/D-20/D-21/D-36. This unblocks M7 apart from the golds.
2. Owner authorizes SEC egress for M2–M5. The operator freezes the M5 corpus (≥ 500 verified documents) and creates bindings v1.
3. Annotators freeze golds, including financial golds with a second review (L §4.1).
4. Owner or IIT supplies the tokenizer artifact digest. Measure serialized lengths offline, then approve the numeric D06 budget. Run the agreed layout tests on the Qdrant cluster, then select the layout and approve Qdrant spec v2.0.0.
5. Engineering builds the M6 items listed above and runs the protocol in the order of `EVALUATION_STATUS_AND_CONFIGURATION.md` §4.
6. The custodian authors the QU-D-11 final partition and commits its SHA-256 before agent tuning.
