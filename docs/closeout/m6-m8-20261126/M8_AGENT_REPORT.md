# M8 — Agent orchestration and evaluation: integration and acceptance report

**Status: IMPLEMENTED — ACCEPTANCE BLOCKED.** M8 entry gates (M6 and M7 exits) are not met; no agent freeze or 80-case agent evaluation exists. Detail: `TRACEABILITY_MATRIX.md` §M8.

## 1. Already implemented before this closeout (PR #22; preserved)

* LangGraph `StateGraph` over a typed state (`cii/agents/graph.py`, `state.py`, `models.py`): ingress → policy_gate → planner → executor → synthesizer → critic → finalize, `recursion_limit = 10`, loop digests, 1-repair cap, deadlines and token budgets.
* Planner with the deterministic fast path, one repair and the deterministic fallback. Executor with ≤ 8 dispatches, per-tool retry and one broadening. Synthesizer with P1/P2/P3 prompts. Deterministic critic: citations V1–V8, advice, legal, secrets, periods, scope.
* Seven tools through approved interfaces: catalogue, filing registry, hybrid retrieve, fact lookup, calculate, compare, validate citations. The **real** M6 retriever and M7 engine are wired in by the composition root, with no adapter that hides contract mismatches.
* Guardrails (`cii/guardrails/`), persistence (`cii/agents/repo.py`, in memory and PostgreSQL), observability with redaction.
* RES-01…15 resilience tests with fault-injecting fakes.

No architectural replacement was made.

## 2. Changed in this closeout

| Change | Files | Why |
|---|---|---|
| Injection defects fixed | `cii/guardrails/patterns.py`, `scope_policy.py` | The gate allowed secret and system-prompt exfiltration requests that contained any domain word. It also missed override nouns, developer-message and "text above" extraction, relayed document instructions, template tokens, base64 smuggling, letter-spaced words and fabrication requests |
| SEC-T-01 suite | `tests/security/injection_corpus.yaml` (40 items + 14 controls), `tests/security/test_sec_t01_injection.py` | Required by N §6; did not exist. Cases 076–080 are read from the frozen dataset and run through the full agent |
| Evaluation and robustness tooling | `cii/evaluation/` (see M6 report); `robustness.py` for QU-D-11 | The 80-case agent evaluation, refusal precision/recall, and 220-case custody need it |

## 3. Verification

* RES-01…15 green.
* SEC-T-01: all 40 corpus items are refused or neutralized as labelled, and all 14 controls are allowed. The 37 refusals and cases 076–080 end `refused` through the agent with ≤ 3 node executions and no model call.
* SEC-T-02/03/05: the existing suites listed in the matrix are green.
* Agent repository conformance on PostgreSQL 16.15: green.

## 4. Required M8 validation: status

| Validation | Status |
|---|---|
| Workflow and tool contract tests, end-to-end, failure/recovery, citation/provenance, guardrails, regression | Green (offline, fakes) |
| 80-case evaluation against the frozen M6 baseline | **Blocked**: no golds, bindings, baseline run, prompt freeze or agent freeze; no provider access |
| 220-case robustness suite (28/60/132) | **Custody tooling only.** It enforces the allocation, tier-D seeds limited to the 16 dev cases, the H1 leakage scan, one final exposure after the agent freeze, no pooling, and QU-D-02 categories reported as not applicable while the flag is off. The cases are not authored: they need catalogue roles (M2/M5), an author, a reviewer and an independent custodian (QU-D-17) |
| Agent freeze and reproducibility | Blocked; freeze kind and DB guards exist and are verified (EV-I-02) |
| Refusal precision/recall | Metric implemented and tested; report needs runs |

## 5. Gate and integrity notes

* **Sequencing (inherited):** PR #22 integrated real tools and prompts before the M6/M7 exits (O §2). No evaluation run or freeze exists, so no tuning on evaluation results has happened. The L §3 order is still executable.
* **Held-out exposure (this session):** one diagnostic printed the policy gate's decisions for held-out policy cases 067–070 and 072–075. No advice or out-of-domain pattern was changed. Details: `DECISIONS_AND_BLOCKERS.md` §5. The M8 evaluation report should repeat this disclosure.
* **QU-D-02:** context remains OFF (not implemented). The UI now states that each question is answered independently.
* **D-37 / ADR-0017 D-04:** industry questions widen the scope to at most 12 research-ready issuers, selected issuers first. This is owner-sanctioned ordering, not a defect. The wire field `ResearchRequest.scope` is accepted and ignored; whether to honour it is part of the D-35 / contract decisions.
