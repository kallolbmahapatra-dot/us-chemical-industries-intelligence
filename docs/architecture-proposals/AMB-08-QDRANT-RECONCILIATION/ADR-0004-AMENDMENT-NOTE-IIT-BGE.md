# ADR-0004 Amendment Note — IIT BGE Dense Embeddings

**Status:** Draft amendment note for owner review; not an accepted ADR revision.
**Date:** 2026-11-24
**Authority:** Drafting is permitted by owner-selected D08-A. This note does not amend ADR-0004, the sealed architecture package, or the governing collection specification.

## 1. Purpose

ADR-0004 currently selects IIT Qwen/Qwen3-8B for chat, Qdrant Cloud Inference with intfloat/multilingual-e5-small for dense embeddings, Qdrant full-text BM25 for lexical retrieval, and RRF as the initial hybrid candidate-fusion strategy.

The owner has since selected the separately documented IIT embedding service on port 1035 using bge-small-en-v1.5. The owner confirms this is the same BAAI bge-small-en-v1.5 model and that the IIT service's operational/API behaviour matches the Qdrant embedding-service contract. The owner also accepts the service's retention/logging and data-handling practices for this project.

## 2. Proposed replacement decision text

1. **Chat inference — retain:** Use IIT Qwen/Qwen3-8B through the assigned chat-completions endpoint on port 1034. Keep chat and embedding clients/configuration separate.
2. **Dense embeddings — replace:** Use IIT's embedding endpoint on port 1035 with model identifier bge-small-en-v1.5. The documented base URL is https://103.42.50.41:1035/v1; the documented operation is OpenAI-compatible POST /v1/embeddings, with 384-dimensional outputs, up to 16 inputs per request, and a documented 512-model-token input limit. The configured base URL already includes /v1; clients must not duplicate the version prefix.
3. **Embedding execution and storage — clarify:** The application obtains document and query vectors from IIT, validates them against the selected BGE contract, and supplies numeric vectors to Qdrant for storage and vector search. Qdrant remains the retrieval/index store; it is not the dense embedding inference provider in this revised direction.
4. **Lexical retrieval — retain:** Use Qdrant full-text payload indexing and BM25 scoring over lexical_text. This is Qdrant full-text BM25, not the separate qdrant/bm25 sparse-vector inference model.
5. **Hybrid fusion — retain provisionally:** Use RRF as the initial candidate-fusion strategy, subject to the approved evaluation protocol. Fusion occurs at canonical-chunk granularity after dense-unit hits have been rolled up to canonical chunks.
6. **Model/index compatibility — require:** E5 and BGE vectors are not interchangeable. Do not mix them in one dense vector space or query an E5 generation using BGE query vectors. A model change requires a separately versioned dense index generation and complete re-embedding/rebuild.
7. **Historical test record — preserve accurately:** The prior HTTP 404 for /v1/embeddings remains valid evidence for the earlier tested IIT service/port 1034. It does not describe the separately documented embedding service on port 1035 and must not be rewritten as a successful historical test.
8. **Data handling — record owner acceptance:** The owner accepts IIT's project-service retention/logging and data-handling practices, including retention of submitted text. This is an owner risk acceptance, not an independent legal, security or regional audit. The existing D12-R Qdrant storage-residency decision remains separate and is not expanded to make claims about IIT's physical processing region.
9. **Failure behaviour — adapt:** Treat chat and embedding services as separate dependencies with separate health/configuration/error handling. If dense embedding inference is unavailable, retrieval-dependent answers must follow the existing abstention/unavailability policy; lexical-only fallback is permitted only where the approved retrieval contract/evaluation allows it.
10. **System of record — retain:** Supabase PostgreSQL and Storage remain the canonical metadata/workflow and source-artifact systems; Qdrant remains a rebuildable retrieval index.

## 3. Explicitly unresolved; not selected by this note

- D06 detailed dense-unit serialization, planner/identity, unit size, accepted token budget, table/header/overflow policy, physical layout (named vectors versus multivector), K bound, completeness/readiness and score aggregation.
- D07 formal collection-specification amendment for the owner-selected no-phrase BM25 configuration.
- D12 port/canary/M1 wording and any implementation sequencing not already approved.
- Live endpoint availability, measured latency/capacity, retrieval quality and evaluation results.
- Full proposed collection specification v2.0.0 text and its separate owner approval.

The owner-confirmed operational equivalence to the Qdrant embedding-service contract does not select a D06 physical layout or token cap. BGE and historical E5 vectors remain incompatible despite both having 384 dimensions.

## 4. Governing-document and implementation boundary

- ADR-0004 on PR #4 remains unchanged and historically records the earlier E5/Qdrant-Inference direction until this amendment is separately reviewed and accepted.
- Collection specification v1.0.1 and its existing validators remain governing until the complete v2.0.0 replacement is separately approved.
- This note does not modify architecture-design/v0.9.3/, ADR-0004 itself, ADR-0013, data models, SQL, migrations, validators, fixtures, evaluation datasets/manifests or application code.
- No live IIT, Qdrant, SEC or Supabase request, embedding generation, collection creation, upsert, canary, migration or deployment is authorized by this note.

## 5. Sources and provenance

- IIT Track B learner guide, 5 November 2026: Qwen chat endpoint on port 1034; states embeddings are not provided on those chat endpoints and a RAG project needs a separate embeddings service.
- IIT VM02 embedding quickstart supplied by the owner: separate BGE embedding service on port 1035; 384 dimensions; up to 16 texts per request; 512 model-token limit.
- Owner confirmation in this project conversation (2026-11-24): same BAAI BGE-small-en-v1.5 model; operational/API behaviour matches Qdrant's embedding-service contract; IIT retention/logging and data handling accepted for this project.
- Existing ADR-0004 and the dated port-1034 /v1/embeddings 404 record.

No credential values or certificate contents are reproduced in this note.