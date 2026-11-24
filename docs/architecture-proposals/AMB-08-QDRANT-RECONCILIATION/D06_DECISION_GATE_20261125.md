# D06 Decision Gate — 2026-11-25

**Status:** Technical recommendation only; no final physical layout or complete D06 contract selected  
**Authority:** Project owner  
**Inputs:** Owner directions recorded 2026-11-24; PR #11 technical package; PR #16 offline conformance and experiment plan

## 1. What is already selected

- Dense units derive from canonical chunks.
- Canonical chunks remain the citation and evaluation unit.
- Dense-unit search results roll up to canonical chunks before chunk-level fusion and deduplication.
- Investigate Option B (Qdrant multivector/MaxSim) first.
- Minimum splitting: one dense unit when the complete final serialized input fits the accepted budget; split only when required.
- Over-limit inputs require explicit reason-coded handling. Silent truncation, silent dropping and partial-success reporting are not acceptable.

These are owner-selected high-level directions, not a completed physical schema or executable D06 contract.

## 2. Technical comparison

### B1 — direct one-row MaxSim over multivector points

- Uses one point per canonical chunk and retains D04-A point identity.
- A one-row query scores a point by the maximum cosine similarity across its dense-unit rows.
- Avoids a separate prefetch vector and the B2 candidate-recall ceiling.
- Main unresolved risk: direct multivector ANN/HNSW behaviour and recall/latency are not established by vendor documentation or offline synthetic tests.
- Must compare approximate search against exact search on a sufficiently large fixture and prove HNSW actually ran; small fixtures below the indexing threshold cannot answer the question.

### B2 — dense prefetch followed by MaxSim reranking

- Needs a second ordinary dense vector per canonical chunk.
- The prefetch vector for a multi-unit chunk is not defined by the current owner decisions.
- First-unit prefetch is structurally blind to later-unit evidence. Synthetic results show that candidate-recall ceiling can be poor for later-unit matches; these results are mechanism evidence only.
- Centroid/pooled vectors are application-generated representations, not model outputs, and their behaviour on real BGE vectors is unmeasured.
- Do not implement B2 until the owner approves a prefetch-vector definition and the M3/BGE evidence supports it.

### Option A — fixed named-vector slots

- Remains a comparator/fallback, not the selected layout.
- Requires a fixed K, multiple searches and client-side score merging.
- K and overflow semantics remain unresolved. Silent truncation is prohibited.
- Any partial indexing policy requires an explicit owner decision and completeness/readiness semantics.

## 3. Recommended next experiment sequence

1. Keep B1 as the first conformance candidate, not as an approved production layout.
2. Use exact MaxSim as the correctness oracle and compare direct approximate B1 against exact results.
3. Prove ANN/HNSW execution with telemetry and segment/index settings; report recall@k and latency over multiple ef settings.
4. Compare Option A only with an explicitly reason-coded over-limit path; do not silently clip to K.
5. Evaluate B2 only after a prefetch vector is defined and separately approved.
6. Repeat relevant tests using real BGE vectors and the M3 canonical chunk export once those inputs are available and separately authorized.

## 4. Still-open contract items

- Exact BGE tokenizer/checkpoint revision and tokenizer asset provenance.
- Final serializer and deterministic hash semantics.
- Accepted model-token budget below or equal to the documented service limit.
- Paragraph/sentence boundaries, overlap and stable dense-unit identifiers.
- Table and repeated-header handling.
- Final Qdrant physical layout and vector field names.
- Candidate K and query strategy, if any.
- Unit-to-chunk mapping, completeness and missing-unit handling.
- Reason-coded over-limit outcome, including whether a chunk can be lexical-only or is excluded from retrieval readiness.
- Score aggregation and unit-count bias controls.
- Capacity, latency, rebuild determinism and rollout thresholds.

No 500-token cap, fixed K, pooled vector, centroid vector, or partial-unit policy is approved by this document.

## 5. Gates and authorization

- Offline tests may be developed against fakes and synthetic fixtures.
- Qdrant server/container tests require the separately documented environment authorization and pinned server/client.
- Real BGE vector generation requires explicit provider authorization, input/cost scope and M3 data availability.
- No live IIT request, Qdrant collection creation, point write, canary, migration or deployment is authorized by this decision-gate note.

## 6. Decision requested after evidence

After the required conformance, M3 distribution and BGE retrieval evidence exists, present one complete D06 proposal to the owner covering physical layout, serialization, planner/identity, token budget, table handling, overflow, readiness, score aggregation and capacity. Until that point, D06 remains open.
