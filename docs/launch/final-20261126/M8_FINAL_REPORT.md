# M8 final report — LangGraph orchestration, agent evaluation and guardrails

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverable 4.

## Status: **IMPLEMENTED — ACCEPTANCE BLOCKED**

The agent was re-verified, not rewritten. Its entry gates (M6 and M7 accepted) are not met, so no agent freeze, 80-case evaluation or robustness run could be performed under the protocol.

## Workflow verified

`ingress → policy gate → planner → executor → synthesizer → critic → finalize` (`cii/agents/graph.py`, routing table `TRANSITIONS`, LangGraph `StateGraph`). Verified by the suite (RES-01…15, AG-U-01…04 by content, SEC-T-01/02/03/05) on Python 3.12 with PostgreSQL 16 and on 3.13, and through the browser journey over the real backend with a non-LLM synthetic chat model (`e2e/README.md`).

| Capability | State |
|---|---|
| Typed state and validation; plan.v1; strict JSON extraction | implemented, tested |
| Scope classification (rules + LLM classifier), refusal and abstention | implemented, tested |
| Planning with fallback; executor ≤ 8 tool calls; critic with one bounded repair; recursion limit 10; loop digest | implemented, tested |
| Tools: hybrid retrieval, financial fact lookup, deterministic calculations and comparisons, citation validation | implemented, tested |
| Token budgets, deadlines, retries (IIT single-request queue) | implemented, tested |
| Persistence and recovery (query runs, steps, evidence; memory + PostgreSQL) | implemented, tested |
| Redacted observability | implemented, tested |
| QU-D-02 conversation context | **OFF** (not built). The contract accepts `conversation_id`/`follow_up_of`; the backend ignores them; the UI says each question is answered independently. No memory is implied. |
| D-37 industry scope ≤ 12 research-ready issuers with per-issuer quotas | implemented, tested |
| API contract mismatches | Rate-limit wording (PD-01) and selection caps (D-35) remain owner decisions; the live UI already uses the backend's selection cap (`app/state.py` `cap()`) |

## Acceptance criteria (N §7 M8)

| Criterion | State | Blocker |
|---|---|---|
| M6 and M7 accepted | No | see `M6_FINAL_REPORT.md`, `M7_FINAL_REPORT.md` |
| Agent configuration frozen (prompts, model, decoding) | No freeze exists | M6/M7 exits; IIT access; dev tuning runs |
| 80-case evaluation vs the frozen baseline | Not run | golds, bindings, baseline run, agent freeze, IIT, Qdrant |
| Held-out integrity | Preserved since the closeout disclosure; **no held-out case was run, scored or displayed in this session** | PD-07 (how to report cases 067–070, 072–075, 078–080) |
| 220-case robustness suite (QU-D-11, 28/60/132) | Custody tooling implemented; suite **not authored** | custodian (QU-D-17), QU-D-12/14/15/16/22 |
| Security and resilience tests | Pass (SEC-T-01/02/03/05, RES-01…15) | — |
| Tool and citation contracts | Pass | — |
| Failure and recovery | Pass offline (IIT 401/429/503/TLS failures through the real adapter, timeouts, budget exhaustion, loop detection) | Live provider behaviour |

No tuning was done on held-out data; no evaluation result of any kind exists.
