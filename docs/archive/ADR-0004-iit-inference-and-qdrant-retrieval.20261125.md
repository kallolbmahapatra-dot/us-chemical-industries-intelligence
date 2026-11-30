# ADR-0004 — IIT Inference and Qdrant Retrieval

**Status:** Owner-directed architecture decision; implementation and live-service validation pending  
**Date:** 2026-11-25  
**Scope:** CII MVP chat, dense embedding, lexical retrieval and hybrid candidate retrieval

## Decision authority

The project owner is the final decision authority for this architecture. This decision supersedes the previous dense-inference direction and all conflicting active implementation guidance. No alternative dense inference provider is retained as an active option.

## Decision

1. **Chat inference:** Use IIT Qwen/Qwen3-8B through the chat-completions service at https://103.42.50.41:1034/v1. Keep chat configuration, credentials, health checks and error handling separate from embedding inference.
2. **Dense embedding inference:** Use IIT's BAAI bge-small-en-v1.5 service at https://103.42.50.41:1035/v1. The documented operation is POST /embeddings relative to that base URL. The model produces 384-dimensional vectors; the documented request limit is 16 texts and the input limit is 512 model tokens. Do not duplicate the /v1 path segment.
3. **Embedding ownership:** The application obtains document and query embeddings from IIT, validates response shape, dimensions, finite numeric values and input/output association, then supplies numeric vectors to Qdrant. Qdrant is the vector storage and retrieval system, not the embedding inference provider.
4. **Preprocessing contract:** Use the owner-confirmed BGE query/document preprocessing, normalization, batching and response behaviour. Apply the contract exactly once. Do not introduce preprocessing assumptions from another model.
5. **Lexical retrieval:** Use Qdrant full-text payload indexing with BM25 scoring over lexical_text. This is a Qdrant payload text index, not a separate sparse-vector inference service.
6. **Hybrid retrieval:** Retain Reciprocal Rank Fusion (RRF) as the initial candidate-fusion strategy, subject to the approved evaluation protocol. Dense-unit results must be rolled up to canonical chunks before chunk-level fusion and deduplication.
7. **Canonical evidence:** Canonical chunks remain the citation and evaluation unit. lexical_text is a retrieval representation, not citation evidence.
8. **Index compatibility:** Record provider, exact model identifier, preprocessing/tokenizer version and index generation in the index manifest. A model or preprocessing change requires a new dense index generation and complete re-embedding. Do not mix incompatible vector generations.
9. **Failure behaviour:** Chat and embedding services are independent dependencies. Dense embedding failure must be surfaced distinctly. Retrieval-dependent answers must follow the approved abstention/unavailability policy; lexical-only fallback is allowed only if the approved retrieval contract and evaluation explicitly permit it.
10. **Data handling:** The owner accepts IIT's project-service retention, logging and data-handling practices, including retention of submitted text. This is owner risk acceptance, not an independent legal, security or regional audit. Do not claim a verified physical processing region unless separately evidenced.

## Explicitly unresolved

- D06 dense-unit serialization, planner/identity, tokenizer pinning and accepted input budget, table/header handling, physical vector layout, completeness/readiness, overflow policy, candidate bound and score aggregation.
- Exact collection schema and payload/index contract pending the v2.0.0 specification and its approval.
- Live endpoint availability, measured latency/capacity, retrieval quality and operational SLOs.
- Implementation sequencing and production readiness gates.

The owner has directed that the multivector/MaxSim layout be investigated first, with minimum splitting and explicit over-limit handling. This is an investigation direction, not approval of a final physical layout or detailed D06 contract.

## Implementation and safety boundary

This decision authorizes documentation reconciliation and implementation planning only. It does not authorize live IIT, Qdrant, SEC or Supabase requests; embedding generation; collection creation or writes; canaries; migrations; deployment; or changes to sealed architecture artifacts. Those actions require their own explicit authorization and acceptance gates.
