# A — Architecture Executive Summary and Key Decisions

**Status:** Package 0.9.4 (2026-11-27) is a proposed corrective revision of 0.9.3 limited to C-14 — the role-membership precondition of migration 0014 (E §3.14; `REVISION_NOTES_0.9.4.md`); it has not been approved, and nothing else in this summary changed. Package v0.9.3 was approved by the Project Owner on 2026-11-23 as the controlling proposed architecture baseline, subject to M1 preflight and subsequent acceptance gates (`Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` §4). Individual decisions and ADRs marked **[P]** remain proposed unless separately approved through the checklist, and this package-level approval does not mean every architecture gate is complete. Package 0.9.3 (targeted corrections C-05 … C-08 to package 0.9.2; changes listed in `REVISION_NOTES_0.9.3.md`; earlier revisions in `REVISION_NOTES_0.9.2.md` and `REVISION_NOTES_0.9.1.md`). The 0.9.2 copy of this line still said 0.9.1 (see the 0.9.3 validation report §7).

## 1. What CII is

CII is a research assistant for publicly reporting US chemical-industry issuers. It discovers the issuer universe from SEC data (never from a hard-coded ticker list), classifies issuers as Core, Adjacent, Excluded or Review Required, checks what each issuer actually has on EDGAR in the last 365 calendar dates, ingests a frozen multi-year corpus of 10-K, 10-Q and selected 8-K documents, and answers research and financial-analysis questions with citations that resolve to the exact SEC document and section. Financial numbers are computed only by deterministic Python code from XBRL facts; the IIT model (shared, at most 8B parameters **[B]**) plans, writes prose and is checked by a deterministic critic. It refuses unrelated questions and personalised investment recommendations.

## 2. Architecture in one picture

```mermaid
flowchart LR
  U["Analyst / evaluator<br/>(browser)"] --> UI["Streamlit UI<br/>process: app"]
  OPS["Operator / reviewer<br/>(CLI)"] --> CLI["CLI + job worker<br/>process: worker"]
  subgraph MONO["CII modular monolith — one Python codebase, one Docker image"]
    UI --> SVC["Application services"]
    CLI --> SVC
    SVC --> MODS["12 domain modules<br/>catalogue · sec · ingestion · registry · xbrl · finance<br/>indexing · retrieval · agents · guardrails · evaluation · observability"]
    MODS --> PLAT["Platform: config, db, object store, model gateway,<br/>vector-store adapter, job queue, contracts"]
  end
  PLAT --> PG[("PostgreSQL / Supabase<br/>metadata + provenance + state")]
  PLAT --> OS[("Object storage<br/>Supabase Storage S3 API / local FS")]
  PLAT --> QD[("Qdrant Cloud<br/>rebuildable index")]
  PLAT --> IIT["IIT OpenAI-compatible<br/>chat + embeddings"]
  PLAT --> LF["Langfuse (or local trace sink)"]
  CLI --> SEC["SEC EDGAR<br/>www.sec.gov · data.sec.gov"]
```

Only the **worker** process talks to SEC. The UI never does.

## 3. Key decisions (each has an ADR)

| # | Decision | ADR | Status |
|---|---|---|---|
| 1 | **Modular monolith**: one codebase, one image, two processes (`app` = Streamlit, `worker` = CLI/job runner) sharing the same application services. No microservices, brokers or Kubernetes. PostgreSQL table acts as the job queue. | ADR-0004 | [P] |
| 2 | **PostgreSQL owns metadata, provenance and workflow state; object storage owns bytes; Qdrant owns only a rebuildable index.** Tables live in schema `cii` (not exposed by the Supabase Data API). Object storage is content-addressed by SHA-256 of the original bytes, gzip-compressed, behind a provider-neutral `ObjectStore` port (Supabase Storage via S3 API in production, local filesystem in development). | ADR-0005, ADR-0008 | [P] |
| 3 | **Discovery from the nightly SEC bulk submissions ZIP**, filtered by SIC 2800–2899 minus 2833–2836, plus previously known CIKs and reviewer nominations; single-issuer refresh via the submissions API. | ADR-0006 | [P] |
| 4 | **Eligibility = SIC default → business category → classification**, with versioned deterministic rules, append-only decisions, mandatory rationale for manual overrides, CSV review workflow. | ADR-0007 | [P] |
| 5 | **Accession number is globally unique**; a `filing_issuer` link handles co-registrant filings so documents are stored and counted once. **Archive URLs use a CIK verified from the filing header** (the accession prefix may be a filing agent and is stored separately). | ADR-0008 | [P] |
| 6 | **Availability tiers from a deterministic "expected next report" algorithm** using SEC deadlines by filer category, not filing counts, on a 365-date window; Rule 0-3 business-day roll-forward and Rule 12b-25 extensions only for a timely notice whose two Part II representations are established and whose report is filed within the extension (evidence classification, never inferred from the notice alone; 0.9.3 C-05/C-06); `data_tier` A/B/C plus `published_tier` adding `REVIEW_REQUIRED`. | ADR-0015 | [P] |
| 7 | **Company Facts projection** of a versioned concept list into `financial_fact`; full JSON retained in object storage; filing-level XBRL (segments, custom tags) designed but deferred. | ADR-0009 | [P] |
| 8 | **Deterministic calculation engine** with a versioned metric catalogue, explicit concept-group precedence, a same-filing fact-selection policy, Decimal arithmetic and a full calculation trace. The LLM never computes. | ADR-0009 | [P] |
| 9 | **Section-aware parsing, three chunking strategies**, dense IIT embeddings + BM25 (Qdrant full-text BM25 if the server supports it, else client-side sparse BM25 with IDF), **client-side RRF**, no reranker in MVP, one Qdrant collection per index version. | ADR-0010 | [P] |
| 10 | **Citations are built by code from registry metadata**; the model only references evidence labels `E1…En`; a validator checks labels, scope, registry consistency, URL host, text hashes and numeric support. | ADR-0010, ADR-0011 | [P] |
| 11 | **LangGraph Planner → Executor → Synthesizer → Critic** with typed state, ≤ 9 node executions on the longest path (hard cap 10), one repair loop, deterministic fallbacks for malformed JSON, read-only tools. | ADR-0011 | [P] |
| 12 | **Model gateway + integration preflight**: nothing about the IIT endpoints (model name, context length, dimensions, JSON mode, tool calling, quota, TLS) is assumed; M1 preflight measures it and writes capability flags. | ADR-0013 | [P] |
| 13 | **SEC compliance**: descriptive User-Agent, one egress process guarded by a PostgreSQL advisory lock, token bucket at 5 req/s (hard ceiling 9), caching of immutable archives, exponential backoff, 10-minute circuit breaker on throttling. | ADR-0014 | [P] |
| 14 | **Evaluation before agents**: frozen corpus (verified count, no index needed at M5), frozen issuer bindings, span-based golds, **all selection and tuning on the 16-case dev subset, held-out cases scored only under an evaluation freeze**, frozen evidence packs for P1/P2/P3, then agent evaluation on the same 80 cases. | ADR-0012 | [P] |
| 15 | **Observability**: vendor-neutral tracing facade; Langfuse Cloud with CII-side redaction if permitted, otherwise a local JSONL/PostgreSQL trace sink with the same schema. | ADR-0012 | [D-16] |
| 16 | **Deployment**: Docker Compose on one host (`migrate`, `app`, `worker`), managed Supabase, Qdrant Cloud and Langfuse; secrets and the IIT CA bundle mounted read-only; the current Windows 11 + WSL 2 workstation is evaluated first with host checks, a separate Linux host only if they fail. | ADR-0016 | [D-23] |

## 4. What is confirmed, assumed and open

* **Confirmed [C]:** SEC endpoints, fair-access limits, User-Agent format, submissions/Company Facts structure, Company Facts exclusion of custom and dimensional facts, filing deadlines, Rule 12b-25 / Rule 0-3 and the SEC staff interpretations, federal holidays and EDGAR closures, filing-agent and multi-filer archive behaviour (observed), SIC codes, vendor free-tier limits, Docker Desktop/WSL 2 requirements and terms (see validation report §4).
* **Assumed [A]:** 29 assumptions (A-23 closed as verified; A-28, A-29 added in 0.9.3), chiefly IIT endpoint reachability from a container on the chosen host and OpenAI compatibility, Supabase PostgreSQL ≥ 15, Qdrant ≥ 1.20 availability, alignment of `tickers`/`exchanges` arrays, the stability of the EDGAR filing-header page format, documents served from the verified archive directory, completeness of the EDGAR closure list, parseability of the NT Part II evidence and its layouts (A-27, A-28), support of the evaluation-freeze role model on the target database (A-29), the `_htm.xml` extracted instance (deferred phase).
* **Decided [D] (owner, 2026-11-23):** D-01 (0.9.3 adopted as the controlling *proposed* baseline, subject to implementation preflight and later acceptance criteria), D-14 (Supabase Free initially), D-15 (Qdrant Free initially), D-16 (local tracing initially), D-23 (Windows 11 + WSL 2 + Docker Desktop first, subject to host preflight and licence/policy checks), D-29 (data model), D-30 (Python 3.12, locked dependencies), D-32 (CII identity + monitored e-mail; the e-mail value is still to be supplied before M1), D-39, D-40, D-41 — see the register's *Decision log*.
* **Open [D]:** 30 owner decisions, none blocking M1. **D-11** (500–2,000 corpus range, corpus window; subject to mentor/rubric confirmation) blocks M5. **D-38** (baseline re-seal) is an M0 exit item. All others have defaults that can be confirmed at their gate.

## 5. Scope cut line for limited time

| Mandatory capstone (rubric) | MVP (build now) | Deferred (designed, not built) |
|---|---|---|
| IIT chat + embeddings; written spec; 80 eval queries; 3 prompt strategies; ≥ 3 chunking experiments; hybrid BM25 + dense; Recall@k separate from answer quality; ≥ 3 tools in a multi-step agent; persistent state and error handling; observability; Streamlit; Docker, rate limiting, caching; responsible-AI controls; report and demo; 500–2,000 unique source documents *if the rubric requires it* (traceability row; at least 500 per master prompt and spec; D-11). | Bulk discovery + rules + CSV review; catalogue UI with availability; registry and lineage; 10-K/10-Q + selected 8-K (EX-99) ingestion; Company Facts projection; ~15 metrics; hybrid retrieval; LangGraph agent with 7 tools; guardrails; evaluation harness; tracing; Compose deployment. | Filing-level XBRL (segments, custom tags); 20-F/40-F support; reranker; review admin UI; scheduled integrity re-verification; non-SEC supplemental sources; ticker-per-filing from cover XBRL; LangGraph checkpointer; OIDC login; TTM metrics; derived Q4. |

## 6. The three numbers that drive feasibility (all measured, none assumed)

1. **Embedding cost** = chunks in corpus × chunking configurations indexed. Mitigation: run the three experiments on the evaluation sub-corpus only (G §6, H §2.2).
2. **Unique documents** = issuer-years × documents per issuer-year after dedupe (accession, document, SHA-256). The corpus planner prints the expected count from submissions metadata before any download; the verified count is frozen at M5 and the serving index must cover every verified document at M6 (G §6).
3. **Index memory** ≈ points × dimension × 4 bytes × 1.5 (Qdrant rule of thumb) plus payload; dimension is measured at M1 (H §4.6).

## 7. Exact decisions that need approval

See `Q_ARCHITECTURE_APPROVAL_CHECKLIST.md` §3 — it lists every decision D-01 … D-41 with the recommended default and the gate it blocks.
