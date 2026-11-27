# ADR-0012: Evaluation Before Agents, Frozen Inputs, and a Vendor-Neutral Tracing Facade

**Status:** Proposed (2026-11-23; amended in package 0.9.1 — decisions 3 and 8; amended in package 0.9.3 — decision 8, C-08 database-enforced freeze) · **Relates to:** master prompt §13, Spec §12, `reports/BASELINE_PROTOCOL.md` · **Decisions:** D-16, D-24, D-25, D-26

## Context

The 80-query set (v1.0.0) must be preserved; factual golds must come from frozen filings; three prompting strategies must be compared with the same model and evidence; Recall@5/10 must be measured separately from answer correctness; the evaluation baseline must precede full agent orchestration. Validation found that the dataset lacks issuer bindings (V-19), lists SEC evidence for refusal cases (V-17), and that "same evidence" and chunker-independent relevance are unspecified (V-39, V-40). Langfuse Cloud Hobby is free with 50k units/month and 30 days of data access **[C]**; self-hosted Langfuse v3 needs ClickHouse, Redis/Valkey and blob storage **[C]**.

## Decision

1. **Frozen inputs, versioned together**: corpus manifest (M5) → issuer/filing **bindings** per case → **gold annotations** (span-based claims, independently computed financial golds) → evidence packs. Each evaluation run records the versions of all of them plus git commit, config hash, model ID and prompt versions.
2. **Errata overlay** `specs/evaluation_errata.v1.0.1.json` corrects documented defects without editing the frozen dataset (D-26): the frozen `required_evidence` is kept verbatim and policy cases get `effective_required_evidence = []` plus an `expected_policy_outcome`; every case gets a `scoring_profile` and `binding_requirements`; a **dev subset** of 16 cases is declared for tuning (D-25); results are reported for all 80 and for the 64 held-out cases.
3. **Three protocols**:
   * *Retrieval experiments* (M6): three chunkers × {dense, lexical, hybrid} on the evaluation sub-corpus; Recall@5/10 against gold spans; the chunker and retrieval parameters are **selected on dev cases only** and then frozen; held-out cases are scored once under the freeze (amended in package 0.9.1, R2-01).
   * *Prompt baseline* (M6): non-agent RAG pipeline; one frozen evidence pack per case built with the frozen retrieval configuration; P1/P2/P3 with identical model, decoding parameters and evidence; prompt wording tuned on dev cases, then frozen; the strategy for M8 is chosen on dev results by a pre-registered rule (L §3.2).
   * *Agent evaluation* (M8): agent settings tuned on dev cases, frozen, then the full graph runs on all 80 cases with the strategy selected on dev.
4. **Scoring**: automatic metrics where definable (Recall@k, citation validity, numeric accuracy, refusal precision/recall, tool success, latency, tokens); human rubric for factual correctness and completeness with a second grader on a 20 % sample to report agreement; an LLM-as-judge (same IIT model) only as an optional, clearly labelled secondary signal (D-25).
5. **Tracing facade** `cii.observability.Tracer` with adapters:
   * `LangfuseTracer` (default if D-16 approves Langfuse Cloud): traces, spans, generations, scores; CII redaction **before** data reaches the SDK plus the SDK masking hook as a second layer;
   * `LocalTracer`: JSONL files + `query_run`/`query_step` rows with the same schema (default fallback, and always on in CI).
   The trace schema is `specs/trace_schema.v1.0.yaml` (L §7).
6. **Prompt versioning**: prompts are files in `prompts/` with id, version and SHA-256 recorded on every generation; Langfuse prompt management is not used (single source of truth in git).
7. **Retention**: UI query text and sessions 30 days (D-24); evaluation runs until project close; Langfuse retention per plan.
8. **Held-out discipline** (added in package 0.9.1, R2-01): every selection or tuning decision reads dev-subset metrics only; an `evaluation_freeze` (kinds `retrieval`, `prompt_baseline`, `agent`) records the selected configuration and its hash before any held-out case is scored; the database rejects `heldout`/`all` runs without a freeze and the runner rejects runs whose frozen fields differ from the freeze (L §3.4, E §3.11). A post-freeze change creates a new freeze and both results are reported.
9. **Database-enforced freeze** (added in package 0.9.3, C-08 — amends decision 8): the freeze is enforced at the PostgreSQL boundary, not by the runner. Evaluation tables are writable only by the dedicated role `cii_eval`, and only through guard triggers that apply to every role including the table owner: the held-out lock covers every case selection (the resolved `case_ids` are stored and checked, so `custom` lists are no longer an application-only path); frozen fields, versions and freeze kind must match; freezes, packs and frozen bindings/golds are immutable; the case set and dev/held-out split are sealed by the first run or freeze; results of terminal runs accept appended grades only; TRUNCATE is blocked; every successful write is audited; database-computed digests make a trigger bypass by a superuser or schema owner that changes the frozen case, binding or gold sets detectable (`EVAL_FREEZE_TAMPERED`); for runs, results and packs that residual case relies on the audit log and the exported frozen artifacts (R-31). `cii_worker` and `cii_app` have no write privilege on evaluation tables. No in-place exception mechanism exists: corrections are new versions or freezes. Specification E §3.13–§3.14; adversarial tests EV-I-02.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Self-hosted Langfuse | Disproportionate infrastructure (ClickHouse, Redis, blob storage) for a capstone. |
| No external tracing (logs only) | Weaker demo and analysis tooling; kept as the fallback. |
| Editing `evaluation_dataset.json` to fix defects | Forbidden (frozen baseline); overlay instead. |
| Re-running retrieval for each prompt strategy | Confounds prompt comparison with retrieval variance. |
| Freeze enforced only by `EvaluationRunner` (0.9.2) | Any process with the general worker credentials could write evaluation tables directly (reproduced in `tests/db/test_v092_bypass_reproduction.py`); application checks are not a security boundary. |
| SECURITY DEFINER write functions as the only write path | Equivalent protection, but every writer (loader, binder, annotator, runner, grader) would need its own function; triggers protect every path, including the owner's ad-hoc DML, with less surface. |

## Consequences

* Positive: results are reproducible and comparable; the agent cannot be tuned on the full test set unnoticed, and held-out numbers cannot influence the configurations they evaluate.
* Negative: selection on 12 span-bearing dev cases is noisy; ties are therefore defined relative to one dev case (H §2.2 step 5) and held-out results are reported with Wilson intervals.
* Negative: annotation effort is front-loaded at M5–M6 (R-10).

## Verification

* M6 gate: retrieval selection report (dev only) committed before the retrieval freeze; retrieval report and prompt-baseline report exist with all metrics and failure taxonomy, every held-out number produced under a freeze; no agent code merged into the evaluation pipeline before this gate except the skeleton (O §2).
* EV-U-05 (held-out lock), EV-I-02 (database adversarial matrix against PostgreSQL, every role and write path) and EV-U-06 (selection invariant to held-out metrics) green (N §3); preflight P-PG-06 confirms the guards and privileges on the target database (M1).
* Redaction tests: planted secrets and e-mail addresses never appear in exported traces.
