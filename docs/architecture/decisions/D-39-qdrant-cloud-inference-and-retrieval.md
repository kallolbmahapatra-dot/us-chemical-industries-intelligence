# D-39 — Qdrant Cloud Inference and lexical retrieval

- **Status:** Proposed — owner review required before merge
- **Date:** 2026-11-23
- **Scope:** CII MVP retrieval infrastructure
- **Target baseline:** `implementation/m1-foundation`
- **Related decisions:** D-16 (tracing provider), D-26 (evaluation suite), D-38 (baseline reseal)
- **Supersedes:** The unverified assumption in the working target-architecture text that IIT provides embeddings. This record does not modify or supersede any sealed artifact.

## Context

The IIT Track B inference guide specifies the `Qwen/Qwen3-8B` chat-completions endpoint and does not provide an embeddings endpoint. A request to `/v1/embeddings` on the tested IIT host returned HTTP 404 with the response that the endpoint is not available in this pilot. CII therefore needs a separate embedding capability for retrieval.

The owner created a Qdrant Cloud free-tier cluster named `cii-dev-free` in AWS `ap-northeast-2` (Seoul), running Qdrant 1.20.2. The observed cluster limits are one node, 1 GiB RAM, 4 GB disk and 0.5 vCPU. This is a development/prototype resource, not a production availability commitment.

The following integration checks were performed against that cluster using synthetic chemical-sector disclosure text only:

1. Authenticated HTTPS access to the collections API returned HTTP 200.
2. A temporary collection with a named 384-dimensional cosine dense vector was created successfully.
3. Qdrant Cloud Inference using `intfloat/multilingual-e5-small` embedded and stored a synthetic disclosure (43 inference tokens).
4. A natural-language E5 query was embedded and retrieved the stored point (HTTP 200; 18 inference tokens; observed score 0.858266).
5. A full-text payload index on the `text` field was created with word tokenization, lowercase normalization, phrase matching and BM25 scoring.
6. A lexical query returned the synthetic point (HTTP 200; observed BM25 score 2.1216555).

These are connectivity and single-point smoke tests. They do not demonstrate multi-document relevance, ranking quality, production capacity, latency SLOs, availability, cost at scale, or hybrid retrieval quality.

## Decision proposed

1. **Chat inference:** Use the IIT-provided `Qwen/Qwen3-8B` chat-completions endpoint for model calls within the documented pilot constraints. Keep its client and configuration independent from embedding-provider configuration.
2. **Dense embeddings:** Use Qdrant Cloud Inference with `intfloat/multilingual-e5-small` as the initial dense embedding provider. The expected vector dimension is 384; collection schema and model identity must be explicit and versioned.
3. **Lexical retrieval:** Use Qdrant's indexed text payload with BM25 scoring as the initial lexical retrieval mode (`qdrant_fulltext_bm25`). Do not assume that enabling the separate `qdrant/bm25` sparse-inference model is equivalent to this full-text mode.
4. **Hybrid retrieval:** Implement dense + lexical retrieval with Reciprocal Rank Fusion (RRF) as the initial candidate fusion strategy. RRF remains subject to the locked evaluation suites and must not be treated as validated solely by the smoke tests above.
5. **System of record:** Retain Supabase Cloud PostgreSQL as the canonical metadata, workflow and evaluation store, and Supabase Storage as the retained source/artifact store. Qdrant remains a rebuildable retrieval index; it is not the authoritative archive or source of truth.
6. **Failure behavior:** If Qdrant or its inference service is unavailable, retrieval-dependent answers must abstain or clearly report retrieval unavailability. Structured financial calculations may continue only when their canonical data and provenance are available; they must not silently substitute ungrounded model knowledge.
7. **Data handling:** Only approved SEC public-source material and the minimum query/chunk content needed for retrieval may be sent to Qdrant. Credentials must be held in local secret storage or an approved secret manager and must never be committed, logged or included in reports.

## Alternatives considered

- **IIT embeddings endpoint:** Rejected for this pilot because the tested endpoint returned HTTP 404 and the learner guide does not document an embeddings service. A separate IIT-hosted service could be reconsidered only if the institute provides supported endpoint documentation and access.
- **Local FastEmbed:** Not selected as the initial path because the owner wants embedding inference hosted in the cloud rather than on the local development machine. It remains a fallback option if cloud inference cost, data handling or availability proves unsuitable.
- **Qdrant `qdrant/bm25` sparse inference:** Not selected as the initial lexical path. The full-text BM25 path has been smoke-tested and avoids conflating sparse-model inference with payload full-text indexing. Sparse retrieval can be evaluated as a separate alternative later.
- **Dense-only retrieval:** Not selected as the sole retrieval mode because exact chemical names, filing terms, accounting labels and regulatory phrases can require lexical matching. The benefit of hybrid retrieval must still be measured.

## Consequences and constraints

- The embedding provider is a separate service dependency from IIT chat inference; configuration, health checks, retries, metrics and capability flags must represent them separately.
- The current free-tier Qdrant cluster is suitable only for development and bounded evaluation. Capacity, suspension/deletion behavior, regional processing, pricing and production terms must be revalidated before production use.
- Qdrant Cloud Inference processing location and applicable data-processing terms must be confirmed against current provider documentation before sending any non-public or sensitive material. The tested cluster is in Seoul; free-model inference may be processed in a provider-managed region distinct from the cluster region.
- Embedding model changes require a new vector/index version and a controlled re-embedding/reindexing plan. Never mix vectors from different model versions in the same named vector space without an explicit compatibility design.
- Chunk text and metadata must remain reproducible from retained source artifacts and parser/chunker versions.
- The current smoke-test collection `cii_inference_smoke_20261123` is temporary and must not be treated as a production collection.
- The sealed `architecture-design/v0.9.3/` package, its manifests, evaluation baselines and locked datasets remain unchanged. Any required reconciliation is a separately versioned change with its own review and integrity checks.

## Validation required before production

- Multi-document retrieval tests over representative SEC filings, including exact-term, semantic and mixed queries.
- RRF evaluation against dense-only and lexical-only baselines using the approved evaluation protocol; do not tune on the locked held-out set.
- Citation/locator correctness and source-grounding checks.
- Rate-limit, timeout, retry, outage and recovery behavior.
- Measured latency, token usage, storage growth and cost.
- Confirmation of provider data-processing region, retention and terms for the intended data classes.
- Supabase Cloud, object storage and runtime wiring preflight.
- Reconciliation of the working target architecture and preflight capability model through a separately versioned, reviewed change; do not edit sealed v0.9.3 artifacts.

## Implementation boundary

This proposal authorizes no production deployment, no live database migration, no changes to the CardWise environment, no changes to `main`, and no modification of `architecture-design/v0.9.3/`. Implementation may proceed on a feature branch after owner review of this decision. The first implementation slice should establish configuration contracts and provider interfaces without embedding credentials or assuming that Supabase Cloud has already passed preflight.
