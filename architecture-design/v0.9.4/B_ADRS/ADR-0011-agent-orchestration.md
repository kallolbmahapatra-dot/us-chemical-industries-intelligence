# ADR-0011: Bounded LangGraph Orchestration — Planner → Executor → Synthesizer → Critic

**Status:** Proposed (2026-11-23) · **Relates to:** master prompt §9, Spec §10 · **Decisions:** D-27, D-28, D-35, D-37

## Context

The agent must use LangGraph with Planner → Executor → Critic, typed state, tool schemas, bounded retries, timeouts, malformed-JSON handling, loop detection, token budgets, at most 10 graph steps, persistent session state and at least three functional tools. The model is a shared instruct model of at most 8B parameters **[B]** whose structured-output support, context length and reliability are unknown (A-01, R-03). Deterministic code must do what it can do more reliably than the agent.

## Decision

1. **Graph nodes** (I §2): `ingress` (deterministic) → `policy_gate` (rules first, LLM classifier only for ambiguous cases) → `planner` (LLM, constrained to plan templates, JSON validated; one repair; deterministic fallback) → `executor` (deterministic tool dispatch, ≤ 8 tool calls, one automatic broadened retrieval) → `synthesizer` (LLM, chosen prompt strategy, evidence labels only) → `critic` (deterministic validation: policy, citations, numbers, periods, freshness, legal-conclusion language; verdict) → `finalize` (deterministic envelope). The critic can send the draft back to the synthesizer **once** with repair instructions.
2. **Step accounting**: every node execution increments `state.step_count`. Longest path = 9 (`ingress, policy_gate, planner, executor, synthesizer, critic, synthesizer, critic, finalize`). LangGraph `recursion_limit = 10` is passed explicitly on every invocation as a backstop; `GraphRecursionError` is caught and converted into an abstention envelope.
3. **Seven tools** with Pydantic request/response models and a uniform error model (F §5): `catalogue_lookup`, `filing_registry_lookup`, `hybrid_retrieve`, `financial_fact_lookup`, `calculate_metric`, `compare_metrics`, `validate_citations` (critic-only). All are **read-only**; no tool fetches from SEC (D-27).
4. **Typed state**: a Pydantic `AgentState` (I §3); nodes return partial updates; append-only lists for tool calls, evidence and errors.
5. **Budgets**: per-run deadline (default 90 s), per-LLM-call timeout, per-tool timeout, token budget derived from preflight context length, per-session query rate limit; overruns produce `timed_out` or `budget_exhausted` envelopes with whatever *validated* content exists — never unvalidated text.
6. **Loop detection**: digests of (node, input) pairs; identical plan or identical draft twice → abstain; an unchanged violation set after repair → strip the offending sentences, or abstain if nothing valid remains (I §4.6).
7. **Persistence**: CII-owned tables (`chat_session`, `query_run`, `query_step`, `answer_evidence`) persist session context, every step's status and digests, the validated plan, the final answer and citations. LangGraph's in-memory checkpointer is used only within a run; no PostgreSQL checkpointer in MVP (D-28) — runs are short, and CII tables already provide durable, queryable state without extra library-managed tables.
8. **No hidden chain-of-thought**: prompts never ask for reasoning; any `<think>` blocks or `reasoning_content` fields returned by the endpoint are stripped before storage or tracing; only plans (declared, structured) and final outputs are stored.
9. **Scope**: issuers in a run ⊆ the session's selected issuers (max 5; D-35); industry questions with no selection use all research-ready issuers up to a cap of 12 (D-37).

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Free-form ReAct agent with tool calling | Depends on unknown tool-calling support; harder to bound; small models loop and mis-format. |
| LLM critic | Same small model judging itself adds cost and little reliability; deterministic checks cover citations, numbers, scope and policy. An LLM semantic-support check can be enabled as an experiment flag. |
| Replan loop critic → planner | Would exceed the 10-step cap; replaced by one deterministic broadened retrieval inside the executor. |
| `langgraph-checkpoint-postgres` | Extra library-managed schema, pooler/prepared-statement caveats on Supabase (R-26), and little benefit for sub-minute runs. |

## Consequences

* Positive: predictable latency and cost; every failure mode maps to an explicit status; the agent cannot invent numbers or URLs.
* Negative: less "autonomy" than a free agent; acceptable for a research tool whose value is trustworthiness.

## Verification

* Graph tests (N §5): longest path completes under `recursion_limit = 10`; malformed JSON twice → deterministic plan; tool timeout → partial/abstain; repeated violation → abstain; refusal path ≤ 3 steps.
* M8 gate: resilience suite passes; agent evaluation completed on all 80 cases.
