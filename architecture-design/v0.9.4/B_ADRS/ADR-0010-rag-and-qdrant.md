# ADR-0010: Retrieval-Augmented Generation on Qdrant — Section-Aware Chunks, Dense + BM25, Client-Side RRF

**Status:** Proposed (2026-11-23) · **Relates to:** master prompt §8, Spec §9 · **Decisions:** D-17, D-18

## Context

Requirements: filing-specific parsing for 10-K/10-Q, section-aware chunking, at least three chunking experiments, IIT embeddings, dense retrieval, BM25/sparse retrieval, Reciprocal Rank Fusion, optional reranking only if allowed and feasible, metadata filters, citation construction and validation, evidence sufficiency and abstention, Recall@5/10 measured separately. Qdrant supports sparse vectors with an IDF modifier and the Query API with prefetch/RRF **[C]**; Qdrant 1.20 added BM25 scoring on full-text payload indexes and Qdrant recommends it over sparse-vector BM25 **[C]**. The Qdrant Cloud cluster version is not yet known (A-06). The baseline names only an IIT chat endpoint and an IIT embeddings endpoint **[B]**; no reranking endpoint is in scope, and adding another model is forbidden **[B]**.

## Decision

1. **Parsing and sectioning**: HTML → normalized block stream with character offsets → form-specific sectioners (10-K items incl. 1C and 9C; 10-Q Part I/II items; 8-K items; EX-99 and EX-13 by headings) with confidence scoring and an `unsectioned` fallback (H §1).
2. **Chunking experiments** (H §2): `c1_fixed_window_v1` (≈512-token windows, 64 overlap, section-agnostic baseline), `c2_section_recursive_v1` (≈800 tokens within sections, 100 overlap, contextual header), `c3_section_paragraph_table_v1` (≈400 tokens, paragraph-grouped, tables as standalone chunks with header rows). Token sizes are *estimates* (tokenizer unknown) and are capped by the embedding input limit measured at preflight.
3. **One Qdrant collection per index version** (`cii_{env}_{index_id}`); named dense vector `dense` (size = measured dimension, cosine distance); `point_id = chunk_id`; payload schema `payload.v1` (H §4.2) with keyword/integer/bool payload indexes for every filter field.
4. **Lexical retrieval mode** chosen by preflight capability (D-17):
   * **Preferred `qdrant_fulltext_bm25`**: full-text index with `scoring: true` on payload `lexical_text` (contextual header + chunk text; English stemmer + stopwords configured identically for all indexes), queried with a text query. The verbatim `text` field used for quotes is stored separately and not indexed.
   * **Fallback `qdrant_sparse_idf`**: named sparse vector `bm25` with `modifier: idf`; CII computes BM25 term weights client-side from `lexical_text` with a deterministic tokenizer (lowercase, Unicode word split, fixed stopword list, Snowball English stemmer, 32-bit stable term hash); no model involved.
5. **Hybrid retrieval with client-side RRF**: run the dense query and the lexical query separately with identical filters, fuse with `RRF(d) = Σ 1/(k + rank_r(d))`, `k = 60` default (configurable), and keep per-retriever ranks and scores for evaluation. Server-side fusion is not used so that Recall@k can be reported per retriever and fusion is fully traceable.
6. **Filters**: issuers (payload lists `issuer_ids` / `ciks`, matched with `MatchAny`, so a co-registrant filing linked to several catalogued issuers is found from each of them — clarified in package 0.9.1, H §4.2–4.3), form/form family, amendment flag, filing date range, report period range, fiscal year, section code, content type, accession, document status. Retrieval is always scoped to the selected issuers; comparisons and industry questions use per-issuer quotas so every issuer is represented.
7. **No reranker in MVP** (D-18). An LLM-based listwise rerank may be tested as an experiment only if quota and latency measurements at M6 allow.
8. **Evidence sufficiency** (deterministic): per targeted issuer at least one fused result within the top `final_k` that passes a lexical-overlap or calibrated dense-similarity threshold, and section expectations for the intent (e.g. Item 1A for risk questions). Otherwise abstain or broaden once (H §6).
9. **Citations are constructed by code** from registry metadata of evidence items; the model writes only `[E#]` labels; the validator enforces label existence, issuer scope, registry consistency, SEC URL host/path, chunk text hash and numeric support (H §8).
10. Retrieved text is **untrusted data**: sanitized, delimited, never treated as instructions (K §5).
11. LangChain is used for the retrieval abstraction (`BaseRetriever` adapter over `HybridRetriever`) and, where helpful, its recursive text splitter inside chunker C2; the retrieval logic itself is CII code.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Qdrant server-side RRF only | Loses per-retriever ranks needed for Recall@k comparisons; harder to debug. Remains available as an optimisation. |
| PostgreSQL full-text search for BM25 | Would require chunk text in PostgreSQL (size) and a second filter implementation. |
| In-process `rank_bm25` | Memory and start-up cost in every Streamlit process; non-persistent. |
| FastEmbed BM25/SPLADE models | SPLADE/miniCOIL are neural models (forbidden); FastEmbed BM25 downloads artifacts; unnecessary given server-side or deterministic client-side BM25. |
| Single collection with all chunkers | Mixed vector spaces and payload schemas; risky deletions; one collection per index is simpler to build, swap and retire. |

## Consequences

* Positive: experiments, serving and rollback are isolated; full traceability of retrieval decisions; no extra model.
* Negative: two Qdrant round trips per query (acceptable latency, measured at M6).
* Negative: free-tier memory may limit corpus size (R-05) — sizing formula and quantization option in H §4.6.

## Verification

* M1 preflight: server version; full-text BM25 or sparse-IDF capability; Query API.
* M6 gate: retrieval report with Recall@5/10 for dense, lexical and hybrid on each chunker; chosen configuration recorded in `index_manifest` with `purpose = serving`.
