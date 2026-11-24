# D06 Decision Gate — 2026-11-25

**Status:** Owner-approved D06 design defaults; physical layout and numeric conformance parameters remain open  
**Authority:** Project owner  
**Inputs:** Owner directions recorded 2026-11-24; PR #11 technical package; PR #16 offline conformance and experiment plan

## 1. Owner-approved design defaults

The owner approved the eight proposed design defaults (ADR-0017 D-02):

- Dense units derive from canonical chunks; canonical chunks remain citation/evaluation units.
- Pin the exact BAAI/bge-small-en-v1.5 tokenizer artifact/revision and record its hash and preprocessing version; no floating tokenizer.
- Measure token counts offline and select a hard application budget below the documented 512-token service limit with a measured safety margin. The numeric budget remains to be measured and separately approved; do not assume 500.
- Preserve canonical chunk boundaries when the complete serialized input fits; split oversized chunks only with deterministic sentence/paragraph-aware boundaries.
- Preserve table header context in every table unit and split by row groups; never silently truncate. If no safe split exists, return a reason-coded unprocessable/over-limit state.
- A canonical chunk is dense-ready only when every required dense unit has a validated vector and deterministic identity; no partial readiness.
- Roll dense-unit hits up to canonical chunks before chunk-level fusion/dedup. Evaluate max-score versus alternatives and unit-count bias before fixing aggregation.
- Fail closed with explicit reason codes; no provider-side silent truncation.
- Multivector/MaxSim remains the first conformance candidate. Candidate K, physical layout, capacity and latency remain experimental gates.

The owner-approved defaults do not select a final physical layout or numeric token budget. The exact tokenizer artifact/hash, serializer/identity, numeric budget, detailed reason codes, aggregation rule and capacity thresholds remain to be evidenced or finalized.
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
