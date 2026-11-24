# AMB-08 Current Decision Register

**Status:** Current owner-directed register  
**Updated:** 2026-11-25  
**Authority:** Project owner  
**Normative provider decision:** ADR-0004 — IIT Inference and Qdrant Retrieval  
**Collection contract:** Proposed Qdrant Collection Specification v2.0.0

This register replaces the previous verbose AMB-08 decision brief, open-decision matrix and traceability matrix as the concise current decision source. Earlier contents remain available in Git history for audit provenance; they are not active implementation guidance.

## Owner-selected decisions

| ID | Current decision | Implementation boundary |
|---|---|---|
| D01 | Document status values: active, withdrawn, superseded; retrieve active only | Preserve fail-closed handling for missing/unknown status |
| D02 | Integer YYYYMMDD date representation | Apply consistently to filing and report-period date fields |
| D03 | payload.v1 | Use the canonical payload contract; do not revive superseded payload names |
| D04 | point_id = chunk_id | Preserve canonical chunk identity |
| D05 | Production collections use cii_prod_{index_id}; canary/smoke collections use cii_prod_canary_{purpose}_{generation} | Collection creation requires separate authorization |
| D06 | Dense units derive from canonical chunks; canonical chunks remain citation/evaluation units; roll up dense-unit hits before fusion/dedup | Detailed contract remains open; see below |
| D07 | Qdrant full-text BM25 over lexical_text; word tokenizer, lowercase, Snowball English, English stopwords, BM25, phrase matching disabled | Validate exact server read-back before live collection operations |
| D08 | Draft replacement specification v2.0.0 and current ADR-0004; approval of unresolved D06 details remains separate | Previous specification is superseded as the target; proposed v2.0.0 is not a complete D06 implementation contract |
| D09 | Store verbatim text and lexical_text | lexical_text is retrieval-only; cite canonical text |
| D10 | Use the owner-selected 11 filter-driven indexes, issuer_ids keyword, normalized_artifact_id required, omit provenance echoes E1, and keep section_title/heading_path in locator only | Exact index table must be carried into the final approved specification |
| D11 | Derive fiscal_year from verified-header fiscal-year-end, report_date and form; periodic reports only; null when ambiguous; recompute if header changes | M3 header-FYE semantics check remains |
| D12 | IIT BAAI bge-small-en-v1.5 is the dense embedding provider; application obtains/validates vectors; Qdrant stores and retrieves them; Qdrant full-text BM25 is lexical retrieval; RRF is the initial fusion method | No live provider calls or collection operations are authorized here |

## Provider architecture

- Chat: IIT Qwen/Qwen3-8B, port 1034.
- Dense embeddings: IIT BAAI bge-small-en-v1.5, port 1035, 384 dimensions, documented maximum batch 16 and 512 model-token input limit.
- Application: performs embedding requests, validates response count/order, finite numeric values and dimensions, and supplies vectors to Qdrant.
- Qdrant: vector storage/search and full-text BM25 over lexical_text.
- Fusion: RRF after dense-unit results are rolled up to canonical chunks.
- Owner accepts IIT service retention/logging and data-handling practices, including retention of submitted text. This is owner risk acceptance, not an independent legal or regional audit.

## D06 — unresolved implementation contract

Owner-directed investigation:
1. Investigate multivector/MaxSim first; fixed named-vector slots remain fallback.
2. Minimum splitting: one dense unit if the complete final serialized input fits the ultimately approved budget; split only when necessary.
3. Over-limit inputs require explicit reason-coded handling. No silent truncation, dropping or partially complete dense generation.

Still open: exact tokenizer/checkpoint pin, serializer and hash semantics, accepted budget, unit boundaries, overlap, table/header policy, final physical layout, candidate K, completeness/readiness, missing-unit handling, score aggregation, capacity and lexical-only fallback eligibility. No 500-token cap is approved.

## Compatibility and rollout

- Do not mix vectors from different model or preprocessing generations.
- Model/preprocessing changes require a new dense index generation and complete re-embedding.
- CI uses fake embeddings; no live calls from unit tests.
- No collection creation, embedding generation, upserts, canaries, migrations or deployment are authorized by this register.
- The existing Qdrant read-only validator is legacy and must not be used as the M6 acceptance gate until reconciled with the approved specification.
- Proposed v2.0.0 must be completed and approved before it becomes normative. D06 details remain explicit open items.

## Evidence and open gates

- IIT model identity, service contract equivalence and data-handling acceptance are owner-confirmed; not independently live-tested here.
- Live endpoint availability, measured capacity/latency, Qdrant server read-back and retrieval quality remain unverified.
- M3 canonical chunk export and labelled retrieval evaluation remain required for meaningful retrieval evaluation.
