# RAG architecture, operational validation, and LangChain / LangGraph usage

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` (based on `claude/pensive-fermi-ndfyta` @ `5711e3f`) · Deliverables 5 and 6.

Every statement below was checked against the code on this branch, not taken from earlier reports. "Tested" means tested offline on synthetic fixtures or deterministic fakes. **No step of this pipeline has run against a real SEC corpus, the IIT embedding service or a real Qdrant cluster.** Retrieval quality is therefore unknown, not "good".

## 1. Pipeline as implemented

| # | Stage | Module | State | Evidence |
|---|---|---|---|---|
| 1 | Authorized SEC filing metadata | `cii/sec/client.py`, `cii/catalogue/discovery.py`, `cii/registry/filings.py` | Implemented; egress refused unless `CII_SEC_EGRESS_AUTHORIZED=true` | unit + PG tests over scripted SEC fakes |
| 2 | Fetch and preserve artifacts (content-addressed, immutable) | `cii/registry/artifacts.py`, `cii/platform/objectstore/*` | Implemented; uploads refused without a named authorized bucket | registry conformance (memory + PG) |
| 3 | Normalize HTML | `cii/ingestion/html_normalizer.py` | Implemented | ingestion goldens |
| 4 | Sectioning (10-K / 10-Q / 8-K) | `cii/ingestion/sectioners/*` | Implemented | sectioner tests |
| 5 | Canonical chunks, 3 strategies C1/C2/C3 | `cii/ingestion/chunking/strategies.py`, `config/chunking.v1.0.yaml` | Implemented | ING-G-03 goldens |
| 6 | Derived dense units (AMB08-D06) | `cii/ingestion/dense_units.py` | Implemented; **refuses to plan** without the owner-approved token budget and the pinned tokenizer (`token_budget_not_approved`, `tokenizer_unavailable`) | dense-unit tests |
| 7 | Embeddings (IIT `bge-small-en-v1.5`, 384-d, raw input) | `cii/platform/models/iit_embeddings.py`, `embedding_batch.py` | Implemented; never called live | adapter tests incl. 401/429/503/TLS failures |
| 8 | Index canonical chunk references + vectors | `cii/indexing/service.py`, `cii/platform/vectorstore/qdrant_search.py` | Implemented; writes refused without per-collection authorization; no collection may be created until Qdrant spec v2.0.0 is approved | indexing tests over the fake Qdrant |
| 9–11 | Dense, BM25 lexical, hybrid retrieval | `cii/retrieval/hybrid.py` | Implemented (Qdrant full-text BM25, word tokenizer, lowercase, Snowball English, English stopwords, **no phrase matching** — AMB08-D07) | `test_hybrid.py` |
| 12 | Roll-up of dense-unit hits to canonical chunks **before** fusion | `hybrid.py` step 5 | Implemented (aggregation pluggable, default max; D06 item 6 open) | `test_hybrid.py` |
| 13 | RRF + deterministic tie-breaks | `cii/retrieval/fusion.py` | Implemented | `test_fusion.py` |
| 14 | Issuer / filing / period filters | `hybrid.py` steps 3, 6, 8 | Implemented; scope is mandatory | `test_hybrid.py` |
| 15 | Integrity and lineage (`sha256(text)`, registry cross-check) | `hybrid.py` steps 4, 6 | Implemented; mismatches dropped and counted | `test_hybrid.py` |
| 16 | Deduplication | `hybrid.py` step 7 | Implemented | `test_hybrid.py` |
| 17 | Evidence packing for the agent | `cii/agents/evidence.py` | Implemented | `test_evidence_pack.py` |
| 18 | Citations V1–V8, V4a; SEC archive URLs | `cii/retrieval/citations.py` | Implemented | `test_citations.py` |
| 19 | Explicit insufficient evidence | `hybrid.py` step 8; agent abstention | Implemented: zero items → `sufficient = False`, `RETRIEVAL_EMPTY`; one broadening attempt | `test_hybrid.py`, RES-* |

## 2. Retrieval evaluation status

| Item | State |
|---|---|
| Metrics (Recall@5/10, MRR@10, any-hit, citation validity) | Implemented and tested (`cii/evaluation/metrics.py`) |
| Chunker × retriever × parameter grid; dev-only selection; freeze-bound held-out run | Implemented and tested (`retrieval_experiment.py`, `selection.py`, `freeze.py`) |
| DB-backed freeze / run services, annotation tooling, baseline runner, evidence-pack writer, production `RankedRetriever` adapter, LIN-01/LIN-03/IDX-I-06 tests | **Implemented and tested in this session** (synthetic only; `M6_FINAL_REPORT.md`) |
| Evidence-sufficiency calibration (τ) | **Blocked**: needs dev golds over the frozen corpus |
| Any real Recall/MRR number | **None exists.** No frozen corpus, golds, embeddings or index. No synthetic number is presented as retrieval quality. |

## 3. Operational validation performed in this session

* The full offline pipeline (`tests/e2e_offline`) ran green in memory and on PostgreSQL 16 as part of the suite.
* The real backend over synthetic providers was driven through the browser (`e2e/README.md`): scope → retrieval → citation → critic → answer mechanics, labelled `demo_fixture`.
* Not performed (blocked): embeddings from IIT, a Qdrant collection read-back, a serving index over a frozen corpus, a capacity check (D-15).

## 4. LangChain assessment (deliverable 6)

### 4.1 What is actually used

| Component | Kind | Where | Notes |
|---|---|---|---|
| `langgraph==1.2.24` | **LangGraph orchestration (runtime)** | `cii/agents/graph.py` (`StateGraph`, `START`, `END`), `cii/agents/agent.py` (`GraphRecursionError`) | The bounded research graph: ingress → policy gate → planner → executor → synthesizer → critic → finalize. No checkpointer (D-28). `recursion_limit` passed on every invocation. |
| `langchain-core==1.8.4` | **Dependency only** (pinned in `pyproject.toml`) | not imported by CII code | Required by `langgraph` (its `Requires:` list: `langchain-core, langgraph-checkpoint, langgraph-prebuilt, langgraph-sdk, pydantic, xxhash`). LangGraph uses it internally. |
| LangChain runtime components (document loaders, text splitters, retrievers, chat model wrappers, prompt templates, chains, callbacks) | — | **none** | |
| Recursive splitter | **Custom CII component** | `cii/ingestion/chunking/splitting.py` `recursive_split` | Follows the *behaviour* of LangChain's `RecursiveCharacterTextSplitter` (H §2.1 C2) without importing it, so offsets and goldens are exact and owned. |
| Retrieval, fusion, citations, evidence packing, provider adapters, prompts, guardrails | **Custom CII components** behind typed ports (`cii/retrieval/api.py`, `cii/platform/models/gateway.py`, …) | | |

### 4.2 Decision: no new LangChain integration

Assessed against the six criteria of the assignment:

| Criterion | Would LangChain materially improve it? | Reason |
|---|---|---|
| Document abstractions | No | CII's unit is a canonical chunk with span offsets, SHA-256 lineage, archive CIK and registry cross-checks (`cii/contracts/documents.py`). A LangChain `Document` (`page_content` + free `metadata` dict) would lose the typed, validated lineage that citations V1–V8 depend on. |
| Prompt management | No | Prompts are versioned files with SHA-256 pins recorded in `query_run.prompt_versions` and frozen by the evaluation protocol (`cii/agents/prompts.py`). Template objects would add an indirection the freeze would also have to pin. |
| Runnable composition | No | Orchestration is LangGraph (which already sits on LangChain Core). Wrapping nodes in LCEL chains would duplicate the graph's routing table (`TRANSITIONS`) and its loop digest. |
| Retriever interoperability | No | `BaseRetriever` returns a flat document list; CII needs dense-unit roll-up **before** RRF, scope enforcement, integrity drops with counters, one-shot broadening and an explicit sufficiency verdict. None of these fit the interface without bypassing it. |
| Tracing and observability | No (for now) | `cii/observability` already redacts by key and value (secrets registered with the redactor). LangChain callbacks/LangSmith would be a new data processor the visitor advisory would have to list. |
| Provider integration | No | The IIT adapters enforce per-service keys and CAs, `verify-full` TLS, a single-request queue, bounded retries and sanitized errors (OpenAI SDK + hardened HTTPX, ADR-0017 D-06). A LangChain chat wrapper would sit on top of the same client and add surface without removing any of this. |

Conclusion: the existing typed ports and custom implementations are better suited to CII. No LangChain abstraction was introduced, so no new dependency, contract test or pin was needed. The LangGraph architecture is unchanged; it was not replaced with generic chains.
