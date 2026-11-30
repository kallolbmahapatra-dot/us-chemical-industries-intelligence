# ADR-0004 (D-39): Qdrant Cloud Inference and Retrieval

**Status:** Accepted for implementation on the feature branch; merge remains subject to PR review  
**Date:** 2026-11-23  
**Scope:** CII MVP model and retrieval infrastructure  
**Related decisions:** ADR-0002 (source and storage registry), D-16 (tracing), D-26 (evaluation), D-38 (baseline reseal)

## Context

The IIT Track B guide documents the `Qwen/Qwen3-8B` chat-completions endpoint but does not provide an embeddings endpoint. A request to `/v1/embeddings` on the tested IIT host returned HTTP 404 with the message that the endpoint is unavailable in this pilot. CII therefore requires a separate embedding service.

The owner created Qdrant Cloud cluster `cii-dev-free` in AWS `ap-northeast-2` (Seoul), running Qdrant 1.20.2. Observed limits: one node, 1 GiB RAM, 4 GB disk and 0.5 vCPU. This is a development/prototype cluster, not a production availability commitment.

Synthetic-disclosure smoke-test evidence:

1. Authenticated HTTPS collections request: HTTP 200.
2. Temporary collection with a named 384-dimensional cosine dense vector: created.
3. Qdrant Cloud Inference using `intfloat/multilingual-e5-small`: synthetic disclosure embedded and stored (43 inference tokens).
4. Natural-language E5 query: embedded and retrieved the stored point (HTTP 200; 18 inference tokens; observed score 0.858266).
5. Full-text payload index on `text`: created with word tokenization, lowercase normalization, phrase matching and BM25 scoring.
6. Lexical query: retrieved the synthetic point (HTTP 200; observed BM25 score 2.1216555).

These are connectivity/single-point smoke tests only. They do not establish multi-document relevance, ranking quality, production capacity, latency SLOs, availability, cost at scale or hybrid retrieval quality.

## Decision

1. **Chat inference:** Use the IIT-provided `Qwen/Qwen3-8B` chat-completions endpoint within the documented pilot constraints. Keep chat configuration and client separate from embeddings.
2. **Dense embeddings:** Use Qdrant Cloud Inference with `intfloat/multilingual-e5-small` as the initial dense embedding provider. Pin model identity and expected 384-dimensional vector schema explicitly.
3. **Lexical retrieval:** Use Qdrant's indexed text payload with BM25 scoring as the initial lexical mode, identified as `qdrant_fulltext_bm25`. This is distinct from the separately enabled `qdrant/bm25` sparse-inference model.
4. **Hybrid retrieval:** Implement dense + lexical retrieval with Reciprocal Rank Fusion (RRF) as the initial candidate fusion strategy. RRF is not validated by the smoke tests and remains subject to the approved evaluation protocol.
5. **System of record:** Supabase Cloud PostgreSQL remains canonical for metadata, workflow and evaluation state; Supabase Storage retains raw SEC filings and derived artifacts. Qdrant stores rebuildable retrieval indexes only.
6. **Failure behavior:** If Qdrant or its inference service is unavailable, retrieval-dependent answers must abstain or explicitly report retrieval unavailability. Structured financial calculations may continue only when canonical data and provenance are available.
7. **Data handling:** Send only approved SEC public-source material and the minimum query/chunk content required for retrieval. Never commit or log credentials.

## Alternatives considered

- **IIT embeddings:** Not available at the tested pilot endpoint; reconsider only if IIT supplies a documented, supported embeddings service.
- **Local FastEmbed:** Not selected because the owner prefers cloud-hosted embedding inference. Retain as a fallback if cloud cost, availability or data terms prove unsuitable.
- **Qdrant `qdrant/bm25` sparse inference:** Not selected as the initial lexical mode. Evaluate separately rather than conflating it with full-text BM25.
- **Dense-only retrieval:** Not selected as the sole mode because exact chemical names, accounting labels and regulatory phrases may require lexical matching. Hybrid benefit must be measured.

## Consequences and constraints

- Embeddings are a separate service dependency from IIT chat; health checks, retries, metrics and capability flags must distinguish them.
- The current Qdrant free-tier cluster is for development and bounded evaluation only. Revalidate capacity, pricing, availability and provider terms before production.
- Confirm Qdrant Cloud Inference processing region, retention and data-processing terms before sending non-public or sensitive material. The cluster is in Seoul; inference processing may occur in a provider-managed region distinct from the cluster region.
- Model changes require a new vector/index version and a controlled re-embedding plan. Do not mix incompatible model vectors in the same named vector space.
- Chunk text and metadata must be reproducible from retained source artifacts and parser/chunker versions.
- Temporary collection `cii_inference_smoke_20261123` is not a production collection.
- This ADR supersedes the IIT-embeddings assumptions in `docs/PROJECT_SPECIFICATION.md` §6.1 and §9, `docs/architecture/TARGET_ARCHITECTURE.md` ingestion flow, and `docs/REQUIREMENTS_TRACEABILITY.md` hosted-embeddings row. Those baseline files require a separately versioned reconciliation; this ADR does not rewrite them.
- The sealed `architecture-design/v0.9.3/` package, its manifests, evaluation baselines and locked datasets remain unchanged.

## Required validation before production

- Multi-document retrieval tests on representative SEC filings: exact-term, semantic and mixed queries.
- RRF comparison against dense-only and lexical-only baselines using the approved evaluation protocol; do not tune against locked held-out cases.
- Citation/locator correctness and source-grounding checks.
- Rate-limit, timeout, retry, outage and recovery behavior.
- Measured latency, token usage, storage growth and cost.
- Provider data-processing region, retention and terms verified for intended data classes.
- Supabase Cloud, object storage and runtime wiring preflight completed.

## Implementation boundary

Implementation may proceed on a feature branch after this owner direction. This ADR authorizes no production deployment, live database migration, CardWise environment change, change to `main`, or modification of `architecture-design/v0.9.3/`. The first M1 slice must establish configuration contracts and provider interfaces without embedding credentials or assuming Supabase Cloud has passed preflight.
