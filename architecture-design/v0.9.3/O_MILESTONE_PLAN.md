# O — Milestone Implementation Plan and Dependency Graph

**Status:** PROPOSED. Gates M0–M10 are the baseline gates (spec §14) with explicit entry/exit criteria; no calendar is implied. Exit criteria are the acceptance checklists in N §7.
**Package 0.9.1:** M5 freezes the verified corpus without any index; serving-index coverage moved to the M6 exit (R2-03); M6 internal order enforces dev-only selection before any held-out scoring (R2-01, §3.1); M1 starts with host checks on the Windows/WSL 2 profile before a separate Linux host is considered (R2-09).

## 1. Scope classes

| Class | Items |
|---|---|
| **Mandatory capstone** (rubric, traceability doc) | IIT chat + embeddings; written spec; 80-query evaluation; three prompting strategies; ≥ 3 chunking experiments; hybrid BM25 + dense; Recall@k separate from answer quality; multi-step agent with ≥ 3 tools; persistent state and error handling; observability; Streamlit; Docker, rate limiting, caching; responsible-AI controls; technical report and demo; 500–2,000 unique source documents as recorded in the traceability row ("if rubric requirement applies"; at least 500 per master prompt and spec), applicability confirmed under D-11 |
| **MVP** (build in this project) | bulk discovery, rules, CSV review; availability tiers; registry and lineage; ingestion of 10-K/10-Q and selected 8-K (+EX-99, EX-13 when incorporated); filing-header SIC observations; Company Facts projection; metric catalogue v1; hybrid retrieval with client RRF; citation builder/validator; LangGraph agent with 7 tools; guardrails; evaluation harness and reports; tracing facade (Langfuse or local); Compose deployment; admin page (jobs, review export, preflight, usage) |
| **Deferred** (designed, built only if time remains after M10 requirements are met) | filing-level XBRL (segments, custom tags, cover-page tickers); 20-F/40-F support; reranker experiment; review admin UI (instead of CSV); scheduled integrity re-verification; supplemental non-SEC sources; LangGraph PostgreSQL checkpointer; OIDC login; TTM and derived-Q4 metrics; frames-based peer aggregates; LLM classification suggestions |

## 2. Milestones

| Gate | Goal | Entry | Main work | Exit (N §7) | Parallel streams |
|---|---|---|---|---|---|
| **M0** | Approve scope, definitions, source policy, evaluation design | this package | owner decisions; errata overlay; re-seal checksums | checklist signed | — |
| **M1** | Integration preflight | M0 | host checks P-HOST-01 … 10 on the D-23 candidate host (first the current Windows 11 + WSL 2 workstation); repo skeleton; `contracts` + JSON Schemas; settings; migrations 0001–0004; ports + fakes; SEC client (limiter, UA, breaker); archive-CIK resolver and its recorded fixtures (P-SEC-07); model gateway; Qdrant/PostgreSQL/object-store/Langfuse adapters; `cii preflight run` | preflight passed; capability flags | A: SEC + DB + storage · B: gateway + Qdrant + tracing |
| **M2** | Catalogue | M1 | bulk discovery; identity and observations; eligibility rules; review export/import; reporting/listing status; domicile | catalogue report with actual counts | A: discovery/identity · B: eligibility/review + reference codes |
| **M3** | Registry and ingestion | M2 (catalogue for pilot issuers) | filing registry from submissions (+pages); archive-CIK resolution; header parser incl. all FILER sections; document selection; fetch/store protocol; normalizer; sectioners; chunkers C1–C3; quality gates; job framework | pilot ingestion + LIN-01 | A: registry/fetch/storage · B: normalizer/sectioners/chunkers |
| **M4** | Availability and XBRL coverage | M3 (download test), M2 | availability algorithm with the EDGAR business calendar and Rule 12b-25 notice validation; NT Part II parser and review CLI; Company Facts projection; archive resolution of fact-basis filings; coverage; tiers; thin catalogue UI page (D-33) | all eligible issuers tiered | A: availability · B: xbrl projection + coverage · UI thin page |
| **M5** | Corpus collected and frozen | M4 | corpus planner (dry run, three-level dedupe, header refinement); binding draft → must-include issuers; corpus ingestion (fetch, parse, chunk, validate — **no embedding or indexing**); verified counting; freeze; bindings v1 | frozen manifest + verified count | A: corpus ingestion ops · B: bindings + annotation tooling |
| **M6** | Retrieval experiments and prompting baseline | M5 | golds (dev + held-out) frozen first; indexing (experiment indexes on sub-corpus); hybrid retrieval; sufficiency; dev-only selection → retrieval freeze; serving index on the full frozen corpus + retrieval-readiness check; held-out retrieval run; packer; citation builder/validator; evidence packs; dev-only prompt tuning → prompt freeze; baseline runner P1–P3 | selection report, retrieval + baseline reports, readiness = verified documents | A: indexing + serving build + readiness · B: golds + runners + metrics + freezes |
| **M7** | Deterministic financial tools | M4 (facts); can start in parallel with M5–M6 | metric catalogue; selector; engine; comparisons; traces; financial goldens | FIN tests + calc accuracy | B (or A after M5) |
| **M8** | LangGraph orchestration and guardrails | **M6 and M7** (baseline gate) | graph, nodes, tools, prompts, policy gate, critic, persistence; resilience tests; dev-only agent tuning → agent freeze; agent evaluation on 80 cases | RES + agent evaluation | A: tools + persistence · B: nodes/prompts/critic + guardrails |
| **M9** | UI, observability, deployment hardening | M8 | full Streamlit pages; admin; access gate; Compose on the D-23 host (localhost-bound ports unless TLS + gate); security suite; runbook | E2E + security + deployment | A: deployment/security · B: UI |
| **M10** | Evaluation report, failure taxonomy, technical report, demo | M9 | final evaluation runs; reports; demo script; archive | report + demo | both |

Allowed before the baseline gate: the agent **skeleton** (state model, graph wiring with stub nodes, JSON extraction utilities, unit tests) from M1. Not allowed before M6/M7 exit: integrating real tools and prompts into the graph or tuning agent prompts (spec §14: "Do not start full agent orchestration before the baseline and retrieval gates").

## 3. Dependency graph

```mermaid
flowchart LR
  M0["M0 Approve scope, decisions, errata"] --> M1["M1 Integration preflight"]
  M1 --> M2["M2 Catalogue"]
  M2 --> M3["M3 Registry and ingestion"]
  M3 --> M4["M4 Availability and XBRL coverage"]
  M2 --> M4
  M4 --> M5["M5 Corpus frozen and bindings"]
  M5 --> M6["M6 Retrieval experiments and prompt baseline"]
  M4 --> M7["M7 Financial tools"]
  M6 --> M8["M8 LangGraph agent and guardrails"]
  M7 --> M8
  M8 --> M9["M9 UI, observability, deployment"]
  M9 --> M10["M10 Reports and demo"]
  M1 -.-> SK["Agent skeleton - stubs only"]
  SK -.-> M8
  M4 -.-> UI0["Thin catalogue page - D-33"]
  UI0 -.-> M9
```

**Critical path:** M0 → M1 → M2 → M3 → M4 → M5 → M6 → M8 → M9 → M10. M7 runs beside M5–M6 and must finish before M8. M5 has no dependency on any index: the corpus is frozen from verified documents only, and the serving index (built in M6 over that frozen manifest) is checked against it.

### 3.1 Order inside M6 (no held-out scoring before a freeze)

```mermaid
flowchart LR
  G0["Golds frozen<br/>dev + held-out"] --> X1["Experiment indexes<br/>C1, C2, C3 on sub-corpus"]
  X1 --> D1["Dev runs only<br/>3 chunkers x 3 retrievers, grid"]
  D1 --> S1["Selection report<br/>dev metrics only"]
  S1 --> F1["Retrieval freeze"]
  F1 --> SI["Serving index<br/>full frozen corpus"]
  SI --> RR["Retrieval readiness<br/>= verified documents"]
  F1 --> H1["Held-out retrieval run<br/>under the freeze"]
  RR --> EP["Evidence packs<br/>frozen retrieval config"]
  EP --> PT["Prompt tuning<br/>dev cases only"]
  PT --> F2["Prompt freeze"]
  F2 --> B1["P1, P2, P3 on 80 cases"]
  B1 --> SEL["Agent strategy chosen<br/>on dev results"]
```

## 4. Stop-the-line rules

| Condition | Action |
|---|---|
| Preflight shows the embeddings quota cannot cover even the evaluation sub-corpus | stop; owner decision on corpus size or quota before M3 continues (R-02) |
| Qdrant tier cannot hold the planned serving index (sizing check) | stop; D-15 (upgrade, on-disk/quantization, or smaller corpus) |
| Counted unique documents after M5 below the target | report the actual number; owner decides (more years/issuers vs accept) — never pad |
| Any SEC 403 or repeated 429 | stop all SEC jobs; investigate User-Agent/egress; resume after cool-down |
| Citation lineage test (LIN-01) fails | stop releases until fixed |
| Held-out metrics used for tuning or selection | technically blocked at the database boundary by the freeze guards (E §3.14; EV-I-02, EV-U-05); if it happens through a process error: invalidate the affected selection, record a new freeze (`supersedes_freeze_id`), re-run the protocol and report both runs (L §3.4) |
| A corpus filing has `archive_cik_status = failed` at freeze time | resolve (operator retry) or exclude it with a recorded reason before `cii corpus freeze`; never build URLs from an unverified CIK |
| Host checks P-HOST-05/06 fail on the Windows profile | try the alternative Windows profile (Docker Engine in WSL 2, mirrored networking) before requesting a separate Linux host (D-23) |

## 5. Descoping order if time runs short (smallest compliant alternatives)

1. Defer all items in the "Deferred" class (already excluded).
2. Reduce corpus issuers/years to the minimum that satisfies D-11 (or the agreed target), keeping evaluation bindings intact.
3. Limit selected 8-K ingestion to items 2.02 and 8.01.
4. Restrict P2 (structured JSON) prompt to markdown claims if JSON adherence is poor (keeps three strategies, changes the output form; documented).
5. Use the local trace sink instead of Langfuse (justified alternative).
6. Replace the Streamlit admin page by CLI commands (UI keeps catalogue, details, chat, financials).
Never descoped: CIK identity, provenance chain, deterministic calculations, citation validation, refusals, baseline-before-agent ordering, SEC compliance controls.
