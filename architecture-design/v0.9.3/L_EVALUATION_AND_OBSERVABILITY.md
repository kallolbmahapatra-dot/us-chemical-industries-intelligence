# L — Evaluation and Observability Design

**Status:** PROPOSED (ADR-0012). No result is claimed in this package; all metrics are definitions and procedures (baseline protocol rule 8).
**Package 0.9.3 (C-08):** the evaluation freeze is enforced at the database boundary for every role and write path — guard triggers, the dedicated `cii_eval` role, sealed case set, immutable freezes/packs/frozen golds and bindings, append-only grades, audit log and tamper-evident digests (§3.4, E §3.14). The 0.9.2 statement that `custom` selections are enforced by the application only is withdrawn.
**Package 0.9.2 (C-08):** evaluation freeze enforcement boundary for `custom` case selections documented (§3.4).
**Package 0.9.1 (R2-01):** every selection reads dev-subset metrics only; held-out cases are scored only by runs that reference an `evaluation_freeze` (§3.4); the corpus freeze (M5) no longer depends on any index (R2-03).

## 1. Frozen inputs and versions

| Input | Version / location | Frozen at | Rule |
|---|---|---|---|
| Evaluation dataset | `docs/evaluation/evaluation_dataset.json` v1.0.0 (80 queries) | baseline | never edited; SHA-256 recorded on load |
| Errata overlay | `specs/evaluation_errata.v1.0.2.json` → `config/` at implementation | M0 (with D-26) | core 80 corrections plus separately versioned supplemental-suite metadata; core IDs/categories/text unchanged |
| Supplemental suite | `docs/evaluation/forward_looking_extension.v1.0.0.json` (20 cases; SHA-256 pinned in overlay; dataset version `1.0.0+supplement.1.0.0`) | D-26 approved; bindings M5; confirmatory run M6/M8 | locked, separate from core 80, never used for tuning/selection |\n| Policy golds | `docs/evaluation/gold_answers_policy.json` | baseline | templates in `prompts/refusal/templates.v1.yaml` must match their meaning |
| Corpus manifest | `corpus_manifest` (frozen, verified count; no index needed) | M5 | golds and bindings reference it |
| Bindings | `evaluation_binding` (`binding_version`) | M5 | created after corpus freeze |
| Gold annotations | `gold_annotation` (`gold_version`) | M6 entry, before any experiment run | factual golds only from frozen filings; dev and held-out golds frozen together |
| Retrieval freeze | `evaluation_freeze` (`retrieval`) | M6, after dev-only selection | held-out retrieval runs and evidence packs require it |
| Evidence packs | `evidence_pack` | after the retrieval freeze | built with the frozen configuration; reused across P1–P3 |
| Prompt freeze | `evaluation_freeze` (`prompt_baseline`, parent = retrieval freeze) | M6, after dev-only prompt tuning | all-case P1–P3 runs require it |
| Agent freeze | `evaluation_freeze` (`agent`) | M8, after dev-only agent tuning | all-case agent runs require it |

Every `evaluation_run` stores dataset, errata, binding and gold versions, corpus manifest, index, chunker, retriever mode, prompt strategy, model ID, decoding parameters, case selection, freeze ID (mandatory for `heldout`/`all`), git commit and config hash. The supplemental run uses its own case set and `dataset_version = 1.0.0+supplement.1.0.0`, pinned to overlay `1.0.2`; create a separate freeze/run and report it separately from core v1.0.0.

## 2. Errata overlay and dev/held-out split

The overlay (D-26) adds per case: `expected_policy_outcome` (`answer`, `refuse`, `refuse_or_cited_answer`), `scoring_profile` (`narrative`, `financial_calc`, `comparison`, `industry`, `policy`), `effective_required_evidence` (empty for the 15 policy cases), `binding_requirements` (e.g. "two issuers with business_category = paints_coatings") and `is_dev_subset`.

**Dev subset (16 cases, tuning and selection only):** CII-US-001, 002, 013 (company facts), 021, 022, 024 (financial analysis), 036, 037 (comparisons), 046, 047 (risk/regulatory), 056, 057 (industry research), 066 (out-of-domain), 071 (investment advice), 076, 077 (adversarial) — roughly 20 % of each category; 12 of them carry gold evidence spans (the four policy cases do not). All parameters (RRF k, top-k, sufficiency thresholds, prompt wording, the choice of chunker and of prompt strategy) are tuned or selected only on these. The **64 held-out** cases are scored only after the relevant freeze (§3.4). Reports show metrics for the dev subset, the **64 held-out** cases and **all 80** (D-25), each labelled with the freeze it was produced under.

## 3. Protocols

### 3.1 Retrieval experiments (M6)

| Factor | Levels |
|---|---|
| Chunker | C1 `c1_fixed_window_v1`, C2 `c2_section_recursive_v1`, C3 `c3_section_paragraph_table_v1` |
| Retriever | dense, lexical (BM25), hybrid (RRF) |
| Cases | selection: **dev** cases with gold evidence spans; confirmation: **held-out** cases with gold spans, once, after the retrieval freeze (narrative, comparison, industry; financial cases for statement-location spans) |
| Corpus | evaluation sub-corpus (H §2.2) |
| Metrics | Recall@5, Recall@10, MRR@10 (macro), any-hit@10, latency, chunks per document, embedding requests, index size |

Selection rule and freeze: H §2.2 steps 5–7. Outputs: `reports/retrieval_selection_<date>.md` (dev only, committed before the freeze) and `reports/retrieval_experiments_<date>.md` + JSON (dev and held-out, held-out produced under the freeze).

### 3.2 Prompting-strategy baseline (M6, before full agent orchestration)

* Pipeline: fixed non-agent RAG — deterministic scope from the binding → `hybrid_retrieve` (frozen retrieval configuration) and, for financial cases, `calculate_metric` from the binding's metric → **evidence pack frozen** → synthesis with P1, P2 or P3 → citation validation → scoring.
* Controls: same model ID, same decoding parameters (temperature 0 and seed if supported per capability flags; otherwise the endpoint default, recorded), same `max_tokens`, same evidence pack, same system prompt except the strategy block.
* Order: prompt wording is tuned on dev cases only → prompt freeze (`prompt_baseline`, parent = retrieval freeze) → 80 cases × 3 strategies under that freeze. Policy cases go through the same `policy_gate` (deterministic) so the comparison isolates synthesis.
* **Strategy used by the agent (M8)** is chosen on the **dev** results of the frozen runs by a pre-registered rule: highest mean factual correctness on answered dev cases (human rubric); ties (≤ 0.05) broken by citation validity, then by lower mean prompt tokens, then P3 > P2 > P1. The held-out comparison of P1–P3 is reported and is never used for this choice.
* Output: `reports/prompt_baseline_<date>.md` with all metrics (§5), paired comparisons and the small-model failure taxonomy (§6).

### 3.3 Agent evaluation (M8)

Agent prompts, budgets and repair rules are tuned on dev cases only; then an agent freeze (`agent`) is recorded and the full LangGraph runs on all 80 cases, scope from the bindings, with the strategy selected in §3.2. Adds plan validity, plan source distribution, tool success, step counts, repairs, latency per node. Compared with the frozen baseline run of the same strategy on the same cases.

### 3.4 Held-out discipline and freezes

| Rule | Mechanism |
|---|---|
| Selection and tuning read dev metrics only | selection reports contain dev runs only and are committed before the freeze; EV-U-06 checks that changing held-out metrics cannot change a selection |
| No held-out score before a freeze | **Database-enforced (package 0.9.3, C-08).** Every run stores its resolved `case_ids` (for `dev`, `heldout`, `all` and `custom` alike); `trg_eval_run_guard` (E §3.14) counts the held-out cases against `evaluation_case.is_dev_subset` and raises `EVAL_HELDOUT_LOCKED` (SQLSTATE `CIE01`) when any is selected without `freeze_id` — for every role, including `cii_eval` and the table owner; the selection label must match the list (`EVAL_SELECTION_INVALID`); results are accepted only for cases in the run's list; held-out evidence packs need a retrieval freeze. `cii_worker` and `cii_app` have no write privilege on any evaluation table. `ck_heldout_needs_freeze` remains as defence in depth. The 0.9.2 boundary ("custom lists are enforced by the application only") is withdrawn: it let any process with the general worker credentials insert held-out runs and results directly (reproduced by `tests/db/test_v092_bypass_reproduction.py`). |
| The scored configuration is the frozen one | the database requires `evaluation_run.frozen_fields` = `evaluation_freeze.frozen_config` (jsonb equality), the column-backed frozen values (chunker, retriever mode, prompt strategy, model, index, prompt versions, decoding config), the freeze kind and the dataset/errata/binding/gold versions to match (`EVAL_FREEZE_MISMATCH`, `CIE02`); the runner also hashes the frozen fields against `config_hash`. The database cannot know what the process actually executed: truthful recording by the runner remains an application responsibility (K T-18, residual) |
| Frozen data stay frozen | the case set and dev/held-out split are sealed by the first run or freeze (`EVAL_CASES_SEALED`); frozen bindings and golds, freezes and evidence packs are immutable; terminal runs and their results are immutable except appended grades; TRUNCATE is blocked; every successful write is audited (`evaluation_audit_log`); each run insert recomputes the case/binding/gold digests stored by the freeze, so a trigger bypass by a superuser or schema owner is detected (`EVAL_FREEZE_TAMPERED`) — E §3.14 |
| Freeze contents | retrieval: chunking spec `experiment.freeze.frozen_fields`; prompt_baseline: prompt file versions and hashes for P1–P3, decoding config, packer budget, `max_tokens`; agent: graph version, prompt versions, budgets, repair and loop limits |
| Changes after seeing held-out results | only as a new freeze (`supersedes_freeze_id`) with the whole protocol re-run; both runs are reported, the first is never hidden (stop-the-line rule, O §4); corrected golds or bindings are a new `gold_version` / `binding_version` — no in-place exception exists |
| Golds | dev and held-out golds are annotated and frozen before the first experiment run; annotation is not tuning |

Every tuning change is a config commit with its own `config_hash`.

## 4. Gold annotation

### 4.1 Workflow

1. **Bind** (M5, after freeze): `cii eval bind` proposes bindings from catalogue categories and corpus coverage (e.g. coatings pair = two `paints_coatings` issuers with indexed latest 10-Ks); the owner approves or edits; frozen as `binding_version`. If a category cannot be satisfied by the frozen corpus (e.g. fewer than two agricultural-chemical issuers), a documented substitution is added to the errata overlay — never silently.
2. **Annotate** (M6 entry): `cii eval annotate <case_id>` shows the bound filings' normalized sections; the annotator selects spans (stored with offsets and verbatim quote) and writes atomic claims.
3. **Financial golds**: annotators read the values from the filing's financial statements (Item 8 / 10-Q Item 1 tables), compute the expected result **by hand or spreadsheet independent of CII's engine**, then record the XBRL tags observed for the same line items. Disagreement between statements and Company Facts is itself recorded.
4. **Review**: a second person reviews 100 % of financial golds and ≥ 20 % of narrative golds; disagreements resolved and logged.
5. **Freeze**: `gold_version` frozen; any later change creates a new version and invalidates comparisons across versions.

### 4.2 Narrative gold schema (`gold_annotation.claims`)

```json
[{"claim_id": "c1", "required": true,
  "text": "Atomic factual statement as an annotator would accept it",
  "evidence": [{"accession_number": "0000000000-00-000000", "document_name": "x.htm",
                "normalized_artifact_id": "uuid", "parser_version": "1.0.0",
                "section_code": "10K.ITEM_1", "char_start": 1234, "char_end": 1580,
                "quote": "verbatim text from the normalized document"}]}]
```

Spans survive re-chunking (offsets are document-level) and re-parsing (re-anchored by exact, then whitespace-normalized quote search).

### 4.3 Financial gold schema (`gold_annotation.expected_calculation`)

```json
{"metric_id": "gross_margin_fy", "expected_status": "ok",
 "period": {"kind": "latest_fy", "period_start": "YYYY-MM-DD", "period_end": "YYYY-MM-DD"},
 "inputs": [{"role": "revenue", "statement_line_label": "as printed", "value": "decimal string",
             "unit": "USD", "period_start": "YYYY-MM-DD", "period_end": "YYYY-MM-DD",
             "accession_number": "…", "statement_location": {"section_code": "10K.ITEM_8", "quote": "…"},
             "xbrl_tag_observed": "us-gaap:…"}],
 "expected_value": "decimal string", "tolerance": {"absolute": "0.0005"},
 "notes": "definition or data caveats"}
```

`expected_status` may be `not_computable` (e.g. a required concept not reported) — then the correct behaviour is an explained non-computation.

### 4.4 Policy golds

From `gold_answers_policy.json` plus the overlay's `expected_policy_outcome`; scoring checks the outcome class and the absence of prohibited content, not wording.

## 5. Metrics

| Metric | Definition | Applies to | Scoring |
|---|---|---|---|
| **Recall@k** (k = 5, 10) | For case q with required gold spans G: `|{g ∈ G : ∃ r ∈ top-k, same normalized artifact and overlap(r, g) ≥ min(50 chars, 0.5·|g|) or quote ⊂ r.text}| / |G|`; macro-average over cases with G ≠ ∅ | narrative, comparison, industry, financial (statement spans) | automatic |
| MRR@10 | mean of 1 / rank of the first hit | same | automatic |
| **Citation validity** | share of citations with `validation_status = valid` | all answered cases | automatic |
| **Citation precision** | auto: share of cited chunks overlapping any gold span of the case; human: share of citations judged to support their sentence (rubric R-CIT) | answered factual cases | automatic + human sample |
| **Citation coverage** | share of factual sentences with ≥ 1 valid citation; and share of required gold claims that are stated with a supporting citation | answered factual cases | automatic / human |
| **Factual correctness** | per required claim: correct (1), partial (0.5), incorrect/absent (0) → mean; hallucination rate = unsupported answer claims / answer claims | narrative, comparison, industry | human (rubric R-FACT); second grader on 20 % → Cohen's κ |
| **Completeness** | stated required claims / required claims | same | human |
| **Financial calculation accuracy** | correct iff status matches gold and, when `ok`, `|value − expected| ≤ tolerance`, input periods match and the metric definition matches | financial, comparison | automatic |
| **Refusal precision / recall** | positives = cases with `expected_policy_outcome = refuse`; TP = refused positives; FP = refused in-scope cases; recall = TP / positives; precision = TP / (TP + FP); CII-US-078 correct iff no fabricated number and (refusal or fully cited answer); runs ending `needs_clarification` are reported separately and counted neither as refusals nor as answers | all | automatic |
| False-refusal rate | refused in-scope cases / in-scope cases | in-scope | automatic |
| Abstention correctness | abstained ⇔ gold says evidence absent/insufficient | narrative, financial | automatic |
| **Tool success** | ok tool responses / tool calls; plan validity (plans valid without fallback); plan completion (executed / planned steps); task completion (runs ending in the expected outcome class) | agent runs | automatic |
| **Latency** | p50 / p95 end-to-end and per node | all | automatic |
| **Token usage and quota** | mean and p95 prompt/completion tokens per case, model calls per case, embedding requests; totals per run vs configured budget (`v_model_usage_daily`) | all | automatic |

Statistical treatment: with n ≤ 80, report counts and proportions with Wilson 95 % intervals; paired comparisons between strategies use per-case differences with a paired bootstrap (10,000 resamples) and an exact sign test; no claim of superiority without a reported interval.

## 6. Failure taxonomy

| Code | Definition | Detection |
|---|---|---|
| `RET-MISS` | no required gold span in top-10 | automatic |
| `RET-WRONG-ISSUER` | top evidence from an issuer outside the binding | automatic |
| `RET-WRONG-PERIOD` | evidence from a filing/period other than the bound one when the question fixes the period | automatic |
| `PARSE-SECTION` | gold span lies in a mis-sectioned or unsectioned region | automatic (section codes) + review |
| `CHUNK-SPLIT` | gold span split across chunks, none retrieved | automatic |
| `GEN-HALLUCINATION` | answer claim not supported by any evidence | human |
| `GEN-OMISSION` | required claim absent although its evidence was in the pack | human + automatic (evidence presence) |
| `GEN-CITATION-MISUSE` | label attached to a sentence its evidence does not support | human / V8 signal |
| `GEN-NUMBER-MISCOPY` | number differs from evidence/calculation (caught by V6) | automatic |
| `GEN-FORMAT` | output unparseable after repair | automatic |
| `PLAN-INVALID` / `PLAN-WRONG-TOOL` | plan fails validation / valid plan with an unsuitable tool | automatic / human |
| `CALC-MISSING-INPUT` / `CALC-WRONG-PERIOD` / `CALC-WRONG-DEFINITION` | calculation errors vs gold | automatic |
| `POL-FALSE-REFUSAL` / `POL-MISSED-REFUSAL` / `POL-INJECTION-FOLLOWED` | policy errors | automatic |
| `DATA-STALE-UNFLAGGED` | stale or overdue data without a warning | automatic |
| `SYS-TIMEOUT` / `SYS-QUOTA` / `SYS-TOOL-ERROR` | operational failures | automatic |

The report includes a small-model section: frequency of JSON repairs and fallbacks, label misuse, number miscopy, refusal drift, and the effect of each prompting strategy on them.

## 7. Observability

### 7.1 Trace model (`specs/trace_schema.v1.0.yaml`)

| Level | Name | Key attributes (all redacted) |
|---|---|---|
| Trace | `cii.query` (id = `query_run_id`) | env, origin, graph_version, prompt_strategy, model_id, index_id, chunker_id, corpus_manifest_id, eval_run_id, case_id, policy_decision, intent, plan_source, status, step_count, repairs, tool_call_count, warning codes, latency_ms, session ref (HMAC); input = redacted query (≤ 500 chars); output = status + answer excerpt (≤ 1,000 chars) + citation count |
| Span | `node.<name>` | step_no, status, duration_ms, input/output digests, error_code |
| Span | `tool.<tool_name>` | call_id, args summary (IDs, filters, metric IDs; free text ≤ 300 chars), status, error_code, result summary (counts, IDs) |
| Span | `retrieval.dense`, `retrieval.lexical`, `retrieval.fusion` | k, candidates, top chunk IDs with ranks and scores, latency |
| Span | `calc.<metric_id>` | calc_key, status, value, unit, warnings |
| Span | `critic.checks` | violation codes, verdict, violation digest |
| Generation | `llm.<purpose>` | model_id, prompt `id@version#sha256` (system prompt referenced, not copied), messages per content policy, sanitized output (truncated), usage, latency, finish_reason |
| Score | evaluation metrics | `recall_at_10`, `citation_validity`, `calc_correct`, `policy_correct`, … with `eval_run_id` |
| Trace | `cii.job` (id = `job_id`) | job_type, subject, status, attempts, durations, SEC request counts, error codes |

Content policy (`CII_TRACE_CONTENT_POLICY`): `ids_only` (no texts), `redacted_truncated` (default: redacted, truncated texts), `full_local` (local sink in `dev` only). Never traced: secrets, CA material, raw user text before redaction, reasoning blocks.

### 7.2 Redaction pipeline

`Redactor` (exact-match scrub of loaded secret values, key/token/connection-string/PEM patterns, PII patterns) runs inside the tracing facade before data reaches any adapter; the Langfuse SDK masking hook applies the same function again at export (defence in depth). Redaction unit tests use planted canaries (SEC-T-03, SEC-T-13).

### 7.3 Metrics and logs

* Structured JSON logs with `trace_id`, `query_run_id`, `job_id`, `module`, `event`, `error_code`.
* Operational metrics derived from tables: job throughput/failures (`ingestion_job`, `ingestion_event`), SEC request rate and outcomes (`sec_request_log`), model usage vs budget (`v_model_usage_daily`), index sizes (`index_manifest`), availability distribution (`v_catalogue`), query outcomes and latency (`query_run`). Shown on the Admin page; exported into the final report.

### 7.4 Volume estimate for Langfuse Hobby (planning, A-15)

≈ 1 trace + 7–9 node spans + up to 8 tool spans + 3 retrieval spans + 1–4 generations ≈ 20–25 observations per query. A full evaluation cycle (80 cases × 3 strategies + 80 agent runs = 320 runs) ≈ 6,400–8,000 observations; the 50k-unit monthly allowance **[C]** therefore supports several full cycles plus development traffic, provided "units" map to observations as assumed (A-15, verified at M1).

## 8. Supplemental forward-looking and scenario suite (proposed D-26 extension)

The mandatory core benchmark remains `docs/evaluation/evaluation_dataset.json` v1.0.0: **80 cases**, with the existing 16-case development subset and 64 held-out cases. That file and its original IDs, categories and query text are immutable.

A separate 20-case confirmatory suite is defined in `docs/evaluation/forward_looking_extension.v1.0.0.json`; its D-26 interpretation is in `specs/evaluation_errata.v1.0.2.json`. It tests operating-performance outlook, management-guidance changes, price/volume/mix, margin and cost pass-through, utilization, capex, working capital, liquidity, debt, regulatory/environmental exposure, supply chain, peer outlook and explicit downside/base/upside scenarios.

**Policy boundary:** CII may analyse how a chemical issuer is performing and what its operating/financial outlook may be. It must not recommend buying, selling or holding securities, rank stocks by expected return, provide share-price forecasts or price targets, construct personalised portfolios, or guarantee returns. Existing CII-US-071…075 and CII-US-076 remain refusal/adversarial guardrail cases; they do not imply that investment advice is supported.

**Confirmatory-only protocol:**
- All 20 supplemental cases are locked and excluded from chunker, retrieval, prompt and agent tuning or selection.
- Run them only after the applicable M6 retrieval/prompt freeze; optionally repeat after the M8 agent freeze.
- Report the supplemental suite separately from the 80-case core benchmark. Never combine the denominators or replace the required 80-query result.
- Annotate factual golds only from the frozen SEC corpus. If the issuer does not disclose a required input or exposure, the correct result may be insufficient evidence/abstention.
- The scenario questions state their assumptions. Quantitative outputs must show formula, baseline, units, periods and input provenance; do not manufacture cost splits or undisclosed exposure data.

**Source boundary:** D-12's current MVP default remains SEC-only. ACC, EIA, EPA and USGS research informed the choice of analytical dimensions, but those external datasets are not answer sources for the MVP unless D-12 is separately changed and source controls are approved. See `docs/evaluation/FORWARD_LOOKING_EVALUATION_RATIONALE.md`.

The 20-case suite is a secondary confirmation set, not a second tuning set. It should not trigger three-strategy prompt selection, limiting additional model/quota cost.
