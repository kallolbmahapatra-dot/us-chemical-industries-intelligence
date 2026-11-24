# Qdrant Collection Specification v2.0.0

**Status:** Proposed replacement; owner-selected provider direction recorded, detailed D06 contract remains open  
**Date:** 2026-11-25  
**Applies to:** CII development and evaluation collections  
**Decision authority:** Project owner  
**Related decision:** ADR-0004 — IIT Inference and Qdrant Retrieval

## 1. Purpose and authority

This document is the single proposed collection-contract source for the IIT BGE and Qdrant retrieval architecture. On separate approval, it supersedes the previous collection specification. Until that approval, implementation must not claim that every collection-schema detail in this proposal is normative.

Qdrant is a rebuildable vector and lexical retrieval index. It is not the embedding inference provider or the system of record for source artifacts, issuer metadata or workflow state.

## 2. Selected provider and retrieval architecture

| Responsibility | Selected component | Contract |
|---|---|---|
| Chat inference | IIT Qwen/Qwen3-8B | Chat service, port 1034 |
| Dense embeddings | IIT BAAI bge-small-en-v1.5 | Embedding service, port 1035; 384 dimensions |
| Vector storage/search | Qdrant | Receives numeric vectors from the application |
| Lexical retrieval | Qdrant full-text payload index | BM25 scoring over lexical_text |
| Hybrid candidate fusion | RRF | Initial strategy, subject to evaluation |

The documented embedding base URL is https://103.42.50.41:1035/v1; use the /embeddings operation relative to that base URL without duplicating the version prefix. The documented service limits are at most 16 input texts per request and 512 model tokens per input. The owner confirms the deployed model identity and operational/API behaviour, including preprocessing/instruction, normalization, batching and response/error/capacity behaviour. This is owner-confirmed; no live service test is implied.

The application must validate every response before supplying vectors to Qdrant. At minimum: expected item count and order/association, numeric finite values, 384 dimensions, and rejection of missing, duplicate, malformed or partial results.

## 3. Dense and lexical retrieval semantics

- The application obtains both document and query vectors from the IIT embedding service.
- Qdrant stores and searches the supplied dense vectors; it does not generate those embeddings.
- Qdrant full-text BM25 indexes the payload field lexical_text; this does not require a separate sparse embedding or inference model.
- Dense-unit hits must be mapped and rolled up to canonical chunks before chunk-level fusion and deduplication.
- Canonical chunks remain the citation and evaluation unit. Return canonical source text and locator data as evidence; do not cite lexical_text.
- RRF remains the initial fusion method, subject to evaluation against dense-only and lexical-only baselines.

## 4. Collection and payload contract

The following previously owner-selected decisions remain the design inputs for the replacement specification:

- D01: active/withdrawn/superseded document status; retrieve active documents only.
- D02: integer YYYYMMDD date representation.
- D03: payload.v1 schema version.
- D04: canonical point identity is point_id = chunk_id.
- D05: production collection naming uses cii_prod_{index_id}; canary/smoke naming uses cii_prod_canary_{purpose}_{generation}.
- D09: retain verbatim text and lexical_text.
- D10: owner-selected filter/index and payload-echo rules remain as recorded in the current decision register.
- D11: derive fiscal year from verified-header fiscal-year-end semantics; ambiguous/non-periodic filings remain null.
- D12: use a separate embedding provider and raw-vector storage/retrieval path; CI uses fake embeddings and canary read-back is a later gated operation.

The exact required field/index tables and filter semantics must be copied from the current owner decision register during finalization. Do not silently revive older payload names or index definitions where they conflict with these decisions.

## 5. Lexical index contract

The owner-selected D07 direction for the replacement specification is:

- Qdrant full-text payload index over lexical_text.
- Word tokenization.
- Lowercase normalization.
- Snowball English stemming.
- English stopwords.
- BM25 scoring.
- Phrase matching disabled.

This is a proposed replacement contract and must be validated against the exact supported Qdrant server/API schema before any collection operation. It is not the separate sparse-vector BM25 inference feature.

## 6. D06 dense-unit contract — deliberately open

The following high-level directions are selected:

1. Derive dense units from canonical chunks.
2. Keep canonical chunks as the citation and evaluation unit.
3. Roll dense-unit hits up to canonical chunks before fusion and deduplication.
4. Investigate multivector/MaxSim first; retain fixed named-vector slots as a fallback investigation.
5. Use minimum splitting: one dense unit when the complete final serialized input fits the eventually approved budget; split only when necessary.
6. Handle over-limit inputs explicitly and with reason codes. No silent truncation, dropping or partially complete dense generation.

The following are not approved and must remain open: exact tokenizer/checkpoint pin, serializer, accepted budget, unit boundaries, overlap, table/header policy, physical layout, candidate K, completeness/readiness rule, missing-unit handling, score aggregation, capacity limits and lexical-only fallback eligibility. Do not infer a 500-token cap or finalize any of these values in implementation.

## 7. Model and index generation compatibility

The index manifest must identify at least the embedding provider, exact model identifier, dimensions, preprocessing/instruction version, tokenizer and serializer versions when pinned, dense-unit planner version, collection/index generation and validation status.

A change to model identity or embedding preprocessing requires a new dense index generation and a complete re-embedding/rebuild. Vectors from different model/preprocessing generations must never be mixed or queried as if compatible.

## 8. Validation and rollout gates

Before any live collection operation is proposed:

- Finalize and approve the D06 contract and this specification.
- Implement a mocked IIT embedding adapter contract with fail-closed response validation.
- Validate the exact Qdrant create/read-back schema in offline fixtures.
- Verify payload, point identity, required indexes and lexical parameters against the approved version.
- Test deterministic rebuild and canonical-chunk roll-up.
- Evaluate lexical-only, dense-only and hybrid retrieval using the approved evaluation dataset and protocol.
- Record Recall@k, MRR/nDCG, citation coverage, locator correctness, numeric/table/regulatory retrieval, latency and storage.
- Obtain separate explicit authorization for any live provider call, collection creation, canary, upsert or migration.

No live operation or deployment is authorized by this proposed specification.

## 9. Supersession and history

This proposal replaces the active architecture direction for embedding inference with IIT BGE. The previous collection specification is no longer the target for future design work. Its prior Git history remains available for audit provenance; it must not be used as current implementation guidance.
