# ADR-0017 — Owner-Directed Remediation Decisions

**Status:** Owner-approved direction; implementation and release gates remain pending  
**Date:** 2026-11-25  
**Authority:** Project owner  
**Decision record:** [CII remediation owner decision docket](../remediation/OWNER_DECISION_DOCKET_20261125.md)

This ADR records owner decisions made during the 2026-11-25 remediation review. It is an additive decision record. It does not rewrite the sealed architecture-design/v0.9.3 baseline or its evidence. It consolidates the current owner direction and supersedes the conflicting implementation directions in the two colliding root-level ADR-0004 documents; their exact historical contents are preserved in docs/archive/ADR-0004-qdrant-cloud-inference-and-retrieval.20261123.md and docs/archive/ADR-0004-iit-inference-and-qdrant-retrieval.20261125.md. ADR-0017 is the next unique project-wide ADR number after the sealed baseline ADR-0001 through ADR-0016. Where a recorded owner decision conflicts with an earlier proposed or sealed direction, this ADR records the current owner direction and identifies the superseded scope.

## D-01 — Public access model

**Decision: B — anonymous public chatbot without login.**

The intended internet-facing chatbot does not require visitor accounts or a shared passcode. The public experience must include a visitor advisory, rate limits, abuse controls and explicit data-handling acceptance.

This decision supersedes the earlier passcode-only/no-anonymous-public-URL direction for the current CII product scope. It does not waive security controls, data minimization, secret protection, abuse monitoring or applicable privacy obligations.

**Important distinction:** anonymous access is not proof that no visitor data is processed. Network infrastructure may process IP addresses and request metadata, and the application may process submitted prompts. Before public release, document exactly what is collected, logged, retained and shared with IIT/Supabase, and make the visitor advisory accurate. Do not claim “zero user data collection” until the implemented logging and retention behaviour has been verified.

## D-02 — Dense-unit design defaults (architecture D06)

**Decision: A — approve all eight proposed design defaults.**

1. Pin the exact tokenizer artifact/revision belonging to BAAI/bge-small-en-v1.5 and record its artifact hash and preprocessing version. Do not use a floating tokenizer.
2. Measure input lengths offline with that pinned tokenizer. Select a hard application token budget below the documented 512-model-token service limit with a measured safety margin. The numeric budget is not yet set; it must be documented from evidence and presented for owner approval. Do not assume 500 tokens.
3. Preserve canonical chunk boundaries whenever the complete final serialized input fits. Split only oversized chunks using deterministic sentence/paragraph-aware boundaries; do not arbitrarily truncate.
4. Preserve table-header context in each derived table unit; split by row groups. Never silently truncate an oversized row or table. If no safe split exists, return a reason-coded unprocessable/over-limit state.
5. A canonical chunk is dense-ready only when every required derived dense unit has a validated vector and deterministic identity. No partial readiness.
6. Roll dense-unit hits up to canonical chunks before chunk-level fusion and deduplication. Evaluate max-score and any alternative aggregation, including unit-count bias, before fixing the score rule.
7. Fail closed on overflow with explicit reason codes; do not rely on provider-side silent truncation.
8. Candidate K, physical Qdrant layout, capacity and latency remain experimental gates. Multivector/MaxSim remains the first conformance candidate, not a final approved physical layout.

Canonical chunks remain the citation and evaluation units. Dense units derive from canonical chunks. The selected unit-to-chunk roll-up occurs before chunk-level fusion and deduplication.

## D-03 — Qdrant v2.0.0 scope

**Decision: B — the v2.0.0 contract is intended for the single CII environment.**

CII is currently operated as one environment; do not invent a dev/evaluation-versus-production collection-contract split. The completed and formally approved v2.0.0 specification is intended to govern that single environment.

Until v2.0.0 is completed and formally approved, v1.0.1 remains the approved interim contract. This owner decision does not itself authorize a live collection rebuild, schema change, collection creation or write.

## D-04 — Issuer ordering

**Decision: A.**

When more than 12 research-ready issuers qualify:
1. Place user-selected issuers first, preserving the user's selection order.
2. Order remaining eligible issuers by most recent qualifying filing date.
3. Break remaining ties by CIK ascending.

The existing maximum of 12 research-ready issuers and per-issuer quotas remain in force. The UI demo's Tier A/date/name fallback is not approved.

## D-05 — IIT processing region and workload

**Decision: D — no geographic processing-region restriction for the intended public-data workload.**

CII focuses on public information about US chemical-industry companies and is not intended to collect user data. Any IIT processing region is acceptable for this intended workload; do not claim a specific region unless independently verified.

This is not permission to send credentials, API keys, secrets, personal data or accidentally included sensitive content to an inference provider. Continue prompt minimization, secret isolation and appropriate logging controls. The public-access decision in D-01 also means the product must verify what visitor/request metadata is processed and retained.

## D-06 — Embedding contract and transport

**Decision: A — conform to the v0.9.3 canonical embedding contract and ADR-0013.**

The public application contract uses:
- `EmbeddingRequest.purpose`: restricted to `embedding_index`, `embedding_query` or `preflight`;
- `EmbeddingRequest.inputs`;
- `EmbeddingResponse.vectors`;
- `EmbeddingResponse.dimension`;
- required `EmbeddingResponse.usage: TokenUsage`.

Use the official OpenAI Python SDK with an explicit hardened HTTPX client, verified TLS, redirects disabled, ambient proxy configuration disabled, bounded uncompressed response handling and SDK retries disabled. CII owns retry, timeout, quota and error mapping.

For token accounting, use valid endpoint-reported prompt usage when present; otherwise use ADR-0013's deterministic character-based estimate and mark it estimated. Embeddings have zero completion tokens. Never fabricate provider usage.

The provider's OpenAI-compatible wire schema (including `input`, `data[].embedding`, `data[].index` and `usage`) is an adapter concern; it must not leak into the canonical domain contract.

## D-07 — Object storage provider

**Decision: B — Supabase Storage through its S3-compatible API.**

The selected platform responsibilities are:
- **GitHub:** source code, versioned configuration, schemas, documentation and change history.
- **Supabase Postgres:** canonical relational application metadata and state.
- **Supabase Storage:** authoritative object storage for original SEC filing artifacts and other immutable source objects, accessed through the provider-neutral `ObjectStore` port and Supabase Storage's S3-compatible API.
- **Qdrant:** rebuildable vector and lexical retrieval indexes and associated retrieval payloads; not the authoritative archive for original filing documents.

The existing content-addressing rule remains: SHA-256 is computed over original uncompressed bytes; gzip is a storage codec, not part of the digest identity. The Supabase Storage adapter must preserve immutability, hash verification, idempotency and server-side secret handling.

This decision selects the provider but does not authorize bucket creation, live configuration changes, production uploads, migrations or other live Supabase operations. Provider adapter implementation and mocked conformance tests may proceed offline.

## Authority and release gates

- This ADR records owner decisions; it does not make the proposed Qdrant v2.0.0 schema normative before its formal approval.
- Preserve sealed architecture-design/v0.9.3 files and historical evidence. Amendments belong in additive decision/remediation documents.
- No live IIT calls, embedding generation, Qdrant collection operations, SEC ingestion, Supabase bucket operations, database migrations or deployment are authorized by this ADR.
- Anonymous public release requires an implemented and verified visitor advisory, rate limiting, abuse controls, logging/retention disclosure and secret/data minimization.
- All implementation changes require focused tests and CI evidence. Do not report tests as passing until they have actually run.
