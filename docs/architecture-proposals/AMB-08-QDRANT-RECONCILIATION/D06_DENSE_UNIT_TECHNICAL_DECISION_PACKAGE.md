# AMB-08 D06 — Dense-Unit Technical Decision Package

**Status:** Technical analysis for owner review. The owner has directed that Option B be investigated first, with minimum dense-unit splitting and explicit over-limit handling. These are investigation/planning directions only; no detailed D06 contract, physical layout, production schema or implementation is approved. BGE provider addendum dated 2026-11-24 supersedes the E5-specific assumptions identified below.
**Date:** 2026-11-24
**Decision scope:** D06 detailed dense-unit contract only.
**Governing constraints:** D04-A remains owner-selected (`point_id = chunk_id`); collection spec v1.0.1 remains governing until a complete replacement is separately approved. No implementation or live-operation authority is granted here.

## 0.1 Owner-confirmed BGE provider update — 2026-11-24

The owner selected IIT BGE-small-en-v1.5 as the dense embedding model and confirmed:

- It is the same BAAI bge-small-en-v1.5 model.
- The IIT service uses the same operational/API behaviour as the Qdrant embedding-service contract, including the previously discussed request/response, preprocessing, normalization, input-limit, batch and capacity behaviour.
- The owner accepts IIT's project-service retention/logging and data-handling practices.

The provider change supersedes the former E5/Qdrant Cloud Inference direction for future CII dense-index generations. The E5/XLM-R measurements and the historical 500-token working-budget proposal in §3 are retained only as historical evidence; they must not be used as BGE measurements or treated as an approved D06 cap. Equal 384-dimensional output does not make E5 and BGE vectors interchangeable.

**Owner directions recorded 2026-11-24 — investigation scope only:** (1) prioritize **Option B, Qdrant multivector/MaxSim**, for physical-layout investigation; (2) use **minimum splitting** as the planning direction—retain one dense unit when the complete serialized input fits the eventual accepted budget, and split only when necessary; (3) use **explicit over-limit handling**—record dense exclusion and a machine-readable reason rather than silently truncating, dropping content or pretending the chunk is dense-complete. These directions do not approve Option B as the final physical layout, do not set the accepted input budget or unit size, and do not decide whether lexical availability is sufficient for generation readiness.

**Still open:** exact CII dense-unit serialization and planner, accepted unit budget, table/header and overflow policy details, final physical layout, deterministic identity details, completeness/readiness, score aggregation and capacity. The owner's provider/operational confirmation and the three investigation directions do not decide these D06 items.

**Implementation boundary:** this addendum changes documentation only. It does not authorize embedding calls, collection creation, upserts, canaries, validators, application changes or spec v1.0.1 modification. The complete proposed v2.0.0 specification remains subject to separate owner approval.

## 1. Executive assessment

The high-level D06 direction is already owner-selected:

1. Dense embedding units are derived deterministically from canonical chunks.
2. Canonical chunks remain the authoritative citation and evaluation unit.
3. Dense-unit retrieval results are rolled up to canonical chunks before chunk-level fusion and deduplication.

The unresolved problem is how to represent multiple dense units without changing the owner-selected D04 identity rule. The owner has now selected IIT BGE-small-en-v1.5 as the dense model and confirmed that the IIT service uses the same operational/API behaviour as the Qdrant embedding-service contract. Three physical-layout families remain under assessment:

- **A — fixed named-vector slots on one canonical point:** a candidate for client-generated BGE vectors, but it requires a bounded maximum number of slots and query/update conformance evidence.
- **B — one multivector on one canonical point:** naturally represents a variable number of unit vectors and can express best-unit matching through MaxSim; BGE vectors can be supplied by the application, but retrieval quality and MaxSim semantics require evaluation.
- **C — one point per dense unit:** naturally supports variable unit counts and simple unit-level retrieval, but directly conflicts with D04-A unless the owner separately changes the identity contract.

**Owner-directed investigation priority: Option B first.** The next decisive evidence is an offline multivector shape/MaxSim conformance harness using deterministic synthetic vectors, followed by M3 corpus measurements using the pinned BGE tokenizer and complete serialized input. Option A remains a fallback comparator if B fails conformance, capacity or retrieval-quality criteria. Option C remains blocked by D04-A unless separately reopened. No live provider or database canary is authorized by this package.

## 2. Decision boundaries and authority

### 2.1 Binding owner decisions and constraints

| Item | Current authority | Consequence for D06 |
|---|---|---|
| D04-A | Owner-selected: Qdrant point ID equals canonical chunk ID | Do not assign one distinct Qdrant point ID to each dense unit without returning the conflict to the owner |
| D06 high-level direction | Owner-selected | Units derive from canonical chunks; canonical chunks remain citation/evaluation unit; unit hits roll up before fusion/dedup |
| D06 detailed contract | Open | Serialization, unit planning/identity, tokenizer/provider fit, overflow, table/header policy, roll-up, completeness and capacity are not selected |
| D08-A | Drafting authority only | A proposed v2.0.0 and ADR-0004 amendment note may be drafted; neither becomes governing without separate approval |
| Spec v1.0.1 | Governing | Its current point-ID mapping, vector contract and lexical requirements remain binding until replaced through approval |
| D09–D11 | Separate owner-decision PR #10 is open and draft as of this package | This package does not assume PR #10 has merged and does not modify its branch or decision records |
| D12 | Dual-mode technical direction exists; provider/port/canary/M1 details remain subject to the decision register | Do not treat a local fake-vector path or Cloud Inference path as permission for live operations |

### 2.2 Provider authority conflict

The provider-authority question has since been resolved by the owner: use IIT BGE-small-en-v1.5 for dense embeddings. The owner confirms the deployed model is the same BAAI BGE-small-en-v1.5 model and the service's operational/API behaviour matches the Qdrant embedding-service contract. The earlier E5/Qdrant Cloud Inference measurements below are historical evidence for that former provider only; they are not BGE tokenizer measurements, do not establish a BGE token budget and do not select a D06 layout.

### 2.3 Explicit non-authorizations

This package authorizes none of the following:

- Editing sealed architecture-design/v0.9.3, ADRs, collection spec v1.0.1, data model, SQL, validators, fixtures or evaluation manifests.
- Selecting a dense model, tokenizer, cap, serialization, maximum unit count, vector layout or roll-up rule.
- Creating or modifying a Qdrant collection, calling IIT/Qdrant/SEC/Supabase, generating embeddings, upserting points or running a live canary.
- Changing D04-A or treating this proposal as a v2.0.0 approval.

## 3. Repository evidence baseline

The following facts are recorded in the current AMB-08 proposal package on feat/amb08-qdrant-reconciliation:

1. The published multilingual-e5-small configuration identifies a 512-token input limit and a 384-dimensional dense vector.
2. The repository's local tokenizer evidence used tokenizers 0.20.3 and two independently redistributed tokenizer files with identical measured output. It does not prove byte identity with the upstream model files or identity with the tokenizer/window accounting used by Qdrant Cloud.
3. The local evidence measured 2 special tokens and a 2-token passage prefix. Under the documented 512-position assumption, 508 tokens remain for embed_text before any safety margin. A 500-token working budget was historically recommended, not owner-approved.
4. The existing sample profiles show substantial content-type variation. The income-statement table sample measured 514 actual content tokens and the long-term-debt table 454, despite estimated lengths of 325 and 274 tokens respectively.
5. At nominal C1/C2/C3 targets, the table profiles measured 844 / 1,306 / 660 actual tokens respectively. The current 0.8 × 512 character-estimate cap still measured 675 tokens for the table profile.
6. The local evidence estimates that a 64-token contextual header leaves 436 tokens for C2/C3 text under the historical 500-token working budget. A repeated table header reduces practical row capacity further.
7. Qdrant Cloud Inference documentation describes Document inputs for inference at upsert/query. The repository's compatibility analysis records no embed-only path in the reviewed v1.20.x API, and records silent truncation of over-window input as documented behaviour. Actual cluster window accounting and model behaviour remain live evidence gates.
8. The current Qdrant Cloud Inference model catalogue lists multilingual-e5-small as a 384-dimensional dense model and answerai-colbert-small-v1 as a 96-dimensional multivector model. The catalogue is time-sensitive and must be rechecked before a future implementation decision.

These measurements are not corpus-wide M3 results. They are not sufficient to choose a token cap, maximum unit count or table policy.

## 4. Physical-layout comparison

### 4.1 Option A — fixed named-vector slots on one canonical point

**Shape:** retain one Qdrant point per canonical chunk. Configure a bounded set of named dense vector fields, for example dense_00 through dense_(K-1). Each field represents the corresponding deterministic dense-unit ordinal within that chunk. A point may omit unused slots where the Qdrant API/schema permits it.

**Potential benefits**
- Preserves D04-A exactly: point identity remains canonical chunk identity.
- Can represent multiple independently embedded units without creating multiple point IDs for the same chunk.
- Uses ordinary dense vectors, so it is conceptually compatible with a 384-dimensional E5-style model.
- Query results naturally identify the canonical chunk through the point ID; the vector field identifies the slot that matched.
- A client-side max aggregation across slot scores can avoid rewarding a chunk merely because it has more units.

**Material costs and risks**
- K is a fixed schema bound. The corpus may contain chunks requiring more than K units; overflow cannot be silently dropped.
- Each named vector field has its own vector configuration and index/storage cost. Raw vector bytes scale approximately linearly with K.
- A query must search each relevant named vector field, or use a documented multi-query mechanism. Query cost and latency can therefore grow with K.
- Slot ordinal is not itself a stable semantic identity. The deterministic planner must ensure that inserting an earlier unit does not silently change the meaning of all later slots, or it must version the planner and rebuild.
- The Cloud Inference Document path must be proven to accept Documents for each named vector field in the intended Qdrant Cloud/client version. The repository has no live evidence for this.
- Partial slot population and updates must be proven not to erase or overwrite other slots unexpectedly.

**Required retrieval rule if tested:** obtain candidates per named slot, map each hit to canonical chunk ID, retain the best unit score per chunk (max aggregation as the initial test hypothesis), then perform canonical-chunk fusion/dedup. Do not sum scores across slots: that would introduce a unit-count advantage unless separately calibrated.

**Assessment:** a candidate under the selected BGE client-generated-vector path while preserving D04-A, but not selected. Do not select until schema/API conformance, bounded-K evidence, completeness and retrieval-equivalence tests pass.

### 4.2 Option B — one multivector per canonical point

**Shape:** retain one Qdrant point per canonical chunk and store a matrix of unit vectors in its multivector field. The number of rows can vary by point. Query/document matrices are compared using Qdrant's MaxSim comparator.

**Potential benefits**
- Preserves D04-A point identity.
- Naturally represents a variable number of dense units without a fixed named-slot count.
- With a single-vector query matrix, MaxSim's documented formula reduces to the best similarity against the document's unit vectors. This is conceptually close to best-unit retrieval.
- A single point hit already represents the canonical chunk, so no separate point-to-chunk roll-up is required.

**Material costs and risks**
- Qdrant multivector is commonly associated with late-interaction models such as ColBERT, but this investigation does **not** switch from BGE to ColBERT. The application obtains independent 384-dimensional BGE vectors from the owner-selected IIT service and supplies those numeric vectors to Qdrant.
- The key conformance question is whether the target Qdrant API accepts the intended multivector write shape and a one-row query matrix, and whether the returned point score follows the documented MaxSim semantics.
- For one query row `q` and document-unit rows `d_j`, MaxSim reduces to `max_j Sim(q, d_j)`. This is a best-unit score over independent BGE pooled vectors; it does not make BGE a ColBERT/late-interaction model.
- A one-row query is the investigation hypothesis, not yet verified against the target server/client. Multi-row query behaviour must also be tested to prevent accidental use of a different score aggregation.
- MaxSim returns a point-level score; do not assume it identifies the winning subvector/unit. Preserve a deterministic unit-row mapping and plan a separate diagnostic scoring path if unit-level explainability is required.
- Qdrant documents a hard subvector-count × vector-size limit below 1,048,576. The applicable model dimension and actual per-chunk unit count must be measured.
- Multivector storage and query cost can be substantial; no CII corpus capacity evidence currently exists.

**Assessment:** the owner has directed that Option B be investigated first using client-generated IIT BGE vectors. This is not a final layout selection. The central risks to test are query-matrix shape and MaxSim score semantics, lack of winning-row identity in point results, score bias as unit count grows, variable-row storage/query cost, and missing/duplicate row detection.

### 4.3 Option C — one point per dense unit

**Shape:** create a distinct Qdrant point for each dense unit. Store canonical chunk ID and unit identity/ordinal in payload. Search unit points, then roll up to canonical chunks in the retrieval layer.

**Potential benefits**
- Natural representation of an arbitrary number of units.
- Each unit has a direct identity and can be independently indexed, updated and retrieved.
- No fixed K named-vector schema.
- Straightforward unit-level diagnostics and unit-to-chunk mapping.

**Material costs and risks**
- Directly conflicts with owner-selected D04-A if the Qdrant point ID is the dense-unit ID rather than the canonical chunk ID.
- Keeping point_id = chunk_id is impossible for multiple unit points in the same collection because point IDs must be unique. Reusing the canonical ID would overwrite the previous unit.
- A second collection or alternate identity mechanism would be a material architecture change and would need a separate owner decision, collection naming/index rules, mapping and lifecycle design.
- Payload indexes and filtering would need to be duplicated or redesigned. Unit-level result counts and chunk-level fusion require careful deduplication.
- More points increase point/payload/index overhead relative to one point per chunk.

**Assessment:** do not pursue under the current D04-A contract. Retain only as a documented fallback if evidence shows that one-point representations cannot satisfy D06 and the owner explicitly reopens D04.

## 5. Comparative decision matrix

| Criterion | A — named slots | B — multivector | C — point per unit |
|---|---|---|---|
| Preserves D04-A | Yes | Yes | No, not in one collection with multiple units |
| Variable units per chunk | Bounded by K | Yes | Yes |
| Client-generated BGE vector fit | Application supplies 384D BGE vectors; validate named-slot write/query paths | Application supplies 384D BGE rows; validate multivector write and one-row query semantics | Application supplies 384D BGE vectors; identity conflict under D04-A |
| Unit identity | Deterministic ordinal/slot mapping required | Deterministic row order/sidecar mapping required | Natural unit point ID |
| Roll-up | Required in application | Point already canonical; score semantics still need validation | Required in application |
| Query complexity | One search per slot unless multi-query path proven | One multivector query | One unit search |
| Storage growth | Approximately K × vectors per canonical chunk | Approximately units-per-chunk × vectors | Approximately one point per unit |
| Completeness risk | K overflow and missing slots | Missing matrix rows / partial vector | Missing unit points |
| Main blocker | K bound, slot fan-out/update complexity and capacity | Exact API shape, MaxSim semantics, unit-count bias, row traceability and capacity | D04 conflict |
| Current disposition | Fallback comparator if B fails | **Owner-directed first investigation; not final selection** | Blocked by D04-A |

## 6. Owner-directed provisional direction — investigation order, not final approval

1. **Investigate Option B first** using client-generated IIT BGE vectors stored as one variable-row multivector on each canonical point. Test the exact target API write/query shapes, especially a one-row query matrix and the resulting point-level MaxSim score.
2. **Retain Option A as the fallback comparator.** If B fails API conformance, capacity, completeness or retrieval-quality gates, evaluate fixed named-vector slots under the same BGE vectors and D04-A identity rule.
3. **Do not pursue Option C** under the current D04-A decision. Reopen D04 only if A and B are shown unable to meet requirements and the owner separately approves the identity change.

The owner also directed **minimum splitting**: keep a canonical chunk as one dense unit when its complete final serialized input fits the accepted budget; split only when it does not. The actual budget, tokenizer revision, serializer and split boundaries remain open.

The owner directed **explicit over-limit handling**: preserve the canonical chunk and record a reason-coded dense exclusion/overflow state; never silently truncate, drop cells or mark a partial unit set complete. Whether a lexical-only chunk may remain eligible and what generation-level completeness threshold applies remain open owner decisions.

These are investigation/planning directions only. They do not select a final physical layout, K, tokenizer revision, accepted token budget, unit size, table fragmentation policy, score aggregation, completeness policy or production schema.

## 7. Dense-unit planning contract — proposed requirements

The following are requirements to validate, not an approved serialization algorithm.

### 7.1 Inputs and immutable authority

- Input is one canonical chunk produced by the existing canonical chunker.
- The canonical chunk text, canonical chunk ID, artifact identity, chunker identity and source locator remain authoritative.
- Dense units are derived views; they do not replace, renumber or become citation units.
- A dense unit must map to exactly one canonical chunk.
- A canonical chunk may produce one or more dense units. The planner must define whether zero-unit chunks are valid and how they affect index readiness.

### 7.2 Deterministic unit identity

A candidate identity formula for evaluation is:

- planner version: explicit immutable identifier, such as dense_unit_planner_v1;
- unit ordinal: zero-based order after deterministic boundary selection;
- unit ID: UUIDv5 in a dedicated CII dense-unit namespace over canonical chunk ID, planner version and ordinal;
- unit content hash: SHA-256 over the exact serialized model input bytes;
- source span: half-open character offsets into the canonical chunk text where a contiguous span exists.

The namespace value and formula are **not selected**. They must be reviewed against existing CII identity conventions before adoption.

Required invariants:
1. Same canonical chunk + same planner version + same input data produces byte-identical unit serialization, unit IDs, hashes and order.
2. Re-running planning is idempotent.
3. Rebuilding a collection with the same planner version produces identical unit identities and mappings.
4. A planner-version change creates a new identity domain and an explicit rebuild/migration plan.
5. The unit hash covers exactly the bytes sent to inference, including contextual header and repeated table headers if included. Use the owner-confirmed BGE service preprocessing contract; do not carry forward E5 passage-prefix or tokenizer arithmetic.
6. A unit never crosses canonical chunk boundaries.
7. Unit mapping and readiness state are durable and auditable; do not rely only on transient in-memory ordering.

### 7.3 Serialization and contextual metadata

The exact serialized input remains open. Candidate ingredients to evaluate separately:
- canonical chunk text span;
- compact filing/form/issuer context;
- section title and heading path;
- repeated table header for table-row units.

The serializer must define normalization, whitespace, Unicode normalization, newline handling, empty/null metadata handling, escaping, separator bytes and hash coverage. It must not duplicate provider-added prefixes.

The current local E5 evidence found that the double-newline separator normalizes to whitespace under the tested tokenizer. That observation is not proof that the provider sees the same serialization or preprocessing.

## 8. Table and header policy

Tables are the highest-risk content type in the current evidence.

1. Preserve row boundaries as the default planning boundary.
2. Repeat the table's column header for every row-group unit where needed to retain column meaning.
3. Preserve table identity, row order, units/currency, period labels, footnotes and relevant section context.
4. Do not split a row silently across units.
5. Measure the token cost of the repeated header plus each row group using the pinned local tokenizer.
6. If a single row plus required context exceeds the eventual accepted input budget, mark the affected dense unit/chunk as an explicit, reason-coded overflow/dense-exclusion case. Do not silently truncate or drop cells. Deterministic cell-group fragmentation remains a candidate only if later separately approved; the owner direction does not approve row splitting.
7. M3 must measure the frequency and maximum size of such rows. If material, return a specific policy choice to the owner: deterministic cell-group fragmentation with repeated column labels, alternate dense representation, or an explicitly documented non-dense fallback. None is selected here.
8. For prose, minimum splitting means retaining the full canonical chunk as one unit whenever it fits; only over-budget chunks are split, using deterministic paragraph boundaries first and sentence boundaries as a fallback. Overlap is not selected. Any later overlap policy must specify duplicate-span handling and must not inflate chunk-level ranking.

## 9. Roll-up and ranking semantics

### 9.1 Canonical-chunk roll-up

Every dense hit must carry or resolve to:
- canonical chunk ID;
- dense-unit identity/ordinal;
- dense score;
- vector slot or multivector row metadata where applicable;
- index generation and planner version.

The retrieval layer groups unit hits by canonical chunk ID before fusion or deduplication. It must not emit multiple citations for multiple units from the same canonical chunk.

### 9.2 Candidate score aggregation

For Option A, **max unit score per canonical chunk** is the initial hypothesis to test. It avoids a direct sum-of-units advantage. It is not yet approved and must be compared against alternatives using held-out evaluation.

For Option B, MaxSim is performed by Qdrant at the point level. Validate its score semantics and query-matrix shape against the desired best-unit behaviour. Do not apply a second max/sum over returned subvector scores unless the API actually exposes those scores and the scoring rule is specified.

For Option C, use a defined unit-to-chunk aggregation before hybrid fusion. The exact score aggregation is open and must be evaluated; do not sum unit scores by default.

### 9.3 Completeness and duplicate handling

- Multiple units from one chunk collapse to one canonical candidate.
- Ties must be deterministic (score, canonical chunk ID, unit ordinal as explicit stable tie-breakers).
- A unit cannot map to multiple chunks.
- A chunk cannot be declared dense-ready if any expected unit is missing, invalid, over-budget or associated with a different planner version.
- Partial unit sets fail closed for the relevant index generation.
- Dense and lexical candidate fusion occurs at canonical chunk granularity, not dense-unit granularity.

## 10. Readiness, lifecycle and failure handling

A candidate index generation is not ready until all applicable invariants pass:

1. Every canonical chunk has a deterministic planner result.
2. Every expected unit has a unique deterministic ID and valid mapping.
3. Every serialized unit passes the selected tokenizer/input-budget rule; no provider truncation is relied upon.
4. Every expected vector slot or multivector row is present and has the expected dimension/model identity.
5. No unexpected unit, duplicate unit ID, missing unit or cross-chunk mapping exists.
6. Point identity still satisfies D04-A.
7. Payload and relational mappings round-trip.
8. Rebuild produces identical unit plan, hashes, mappings and retrieval candidates for the same generation inputs.
9. Roll-up and canonical chunk fusion tests pass.
10. The readiness manifest records planner version, serializer version, tokenizer provenance, model/provider identity, vector layout, expected/observed unit counts and validation outcome.

Failure behaviour:
- Never silently truncate.
- Never silently drop an over-budget row or unit.
- Never mark a partial unit set ready.
- Preserve the canonical chunk and lexical evidence even when dense planning fails; whether a chunk can be explicitly excluded from dense retrieval while the overall generation remains ready is an owner decision still required.
- A failed candidate generation must not replace the currently serving generation.

## 11. Capacity model

Use measured corpus distributions and actual Qdrant configuration. Do not turn the estimates below into a capacity commitment.

Let:
- N = number of canonical chunks;
- U = total dense units across all chunks;
- K = configured named-vector slot count for Option A;
- D = vector dimension (384 for the historical E5-small evidence);
- B = bytes per stored scalar (4 for unquantized float32 as a raw lower-bound estimate).

Raw dense vector payload lower bounds:
- Option A: approximately N × K × D × B bytes at full slot occupancy; actual occupancy depends on the distribution of unit counts and omitted slots.
- Option B: approximately U × D × B bytes, plus per-point multivector metadata and graph/storage overhead.
- Option C: approximately U × D × B bytes, plus per-unit point payload, point ID, payload-index and HNSW overhead.

At D = 384 and B = 4, one raw vector is 1,536 bytes before metadata, indexing, replication, WAL, segment, quantization and allocator overhead. For 100,000 fully occupied vectors in one slot, the raw vector lower bound is about 153.6 MB decimal. This is not an estimate of provisioned cluster memory or disk.

Option A additionally creates K named vector configurations/indexes and up to K query paths. Option B's Qdrant documented multivector limit is based on subvector count × vector size < 1,048,576; verify the actual limit and model dimensions against the target server version. Option C grows point count from N to U and duplicates applicable payload/filter structures unless a separate design avoids it.

M3 must report:
- canonical chunks N and total units U;
- units-per-chunk p50/p90/p95/p99/max;
- percentage of chunks requiring more than candidate K slots;
- tokens per serialized unit p50/p90/p95/p99/max by content type and section;
- table rows per unit and oversized-row frequency;
- header-token distribution;
- vector occupancy by slot;
- projected vector bytes and measured Qdrant storage/index overhead from an isolated authorized environment;
- query latency and cost as K grows;
- retrieval quality versus the one-vector-per-canonical-chunk baseline.

## 12. Offline validation plan

All tests in this section are local/offline. They must use synthetic fixtures and deterministic fake vectors. They must not contact Qdrant, IIT, SEC or Supabase.

### 12.1 Planner and identity tests

- Same input produces byte-identical unit serialization and identities across repeated runs.
- Changing only planner version changes the unit identity domain.
- Changing canonical chunk ID changes every derived unit identity.
- Unit ordinal/order is stable under deterministic boundary selection.
- Every source span is within canonical chunk bounds and points to the expected source text.
- Every unit maps to exactly one canonical chunk.
- No unit crosses chunk boundaries.
- Empty/null headers and Unicode normalization are deterministic.

### 12.2 Prose and table fixtures

- Narrative with paragraph and sentence boundaries.
- Number-heavy MD&A with long numeric runs.
- Income statement and debt tables with repeated headers.
- Multi-period tables, units/currency, footnotes and negative values.
- Very long single row, long column header and long section heading.
- A table row that exceeds the candidate token budget.
- Unicode symbols, superscripts, non-breaking spaces and irregular whitespace.

### 12.3 Tokenizer and overflow tests

- Pin tokenizer package version and tokenizer file hash in test metadata.
- Count the complete serialized input, not just the raw text span.
- Include provider-added prefix and special-token overhead only according to the selected provider contract.
- Test exact-boundary, one-token-over and large-overflow cases.
- Assert that no truncation or silent clipping occurs.
- Verify that a repeated table header is counted in every unit.
- Preserve full source/citation text independently of dense serialization.

### 12.4 Layout conformance tests

Option A:
- Create an offline schema representation with K named vector slots.
- Test points with 1, fewer-than-K and exactly-K units.
- Test the chosen behaviour for K+1 units; expected result is explicit not-ready/failure, never silent truncation.
- Test partial vector updates and preservation of existing named vectors in a local schema/API mock.
- Test one query per slot, candidate union, deterministic max aggregation and canonical dedup.
- Test a chunk whose best unit appears in each possible slot.

Option B:
- Validate matrix shape and variable row counts.
- Test MaxSim with one-query-vector and multi-query-vector cases.
- Test deterministic row ordering and missing/duplicate unit detection.
- Test the subvector-count × dimension limit.
- Keep the model identity pinned to the owner-selected IIT BGE-small-en-v1.5 generation; do not mix with historical E5 vectors. The multivector layout does not imply a ColBERT model switch.

Option C:
- Demonstrate the D04 identity collision when two unit points attempt to use the same canonical chunk point ID.
- Verify that any alternative point identity is treated as a D04 conflict, not an implementation detail.

### 12.5 Roll-up and evaluation tests

- Multiple unit hits for one chunk produce exactly one canonical candidate.
- Max aggregation is invariant to the number of non-winning units.
- Ties resolve deterministically.
- Missing unit mappings and partial unit sets fail closed.
- Dense results fuse with BM25 results only after canonical chunk roll-up.
- Compare Recall@k, MRR/nDCG, citation coverage and financial/table-specific retrieval against the existing canonical-chunk baseline.
- Include queries whose evidence appears only in a later unit of a long chunk.
- Include numeric/table queries where repeated headers are essential to interpret values.

## 13. Required M3 evidence and owner decisions

| Gate | Evidence needed | Owner decision after evidence |
|---|---|---|
| Provider authority | Reconcile sealed IIT references, ADR-0004, PR #4 and D12 record | Which provider/model path is authoritative |
| Tokenizer/window | Exact tokenizer provenance; provider window, prefix and truncation semantics | Tokenizer and overflow contract |
| Unit planning | Corpus distributions by content type and section | Planner boundaries, overlap and maximum unit policy |
| Tables | Row/header size distribution and oversized-row frequency | Row fragmentation or explicit fallback |
| Option A K | p99/max unit count, slot occupancy, query latency and capacity | Whether fixed K is safe and what K is |
| Option B | Exact Qdrant multivector write shape; one-row and multi-row query shapes; MaxSim score parity; missing/duplicate row detection; unit-count bias; storage/query cost; held-out retrieval evaluation | Whether B satisfies conformance, quality and capacity gates; Option A fallback if it does not |
| Option C | Evidence that A/B cannot meet requirements | Whether to reopen D04-A |
| Roll-up | Held-out evaluation across prose, MD&A, tables and numeric queries | Score aggregation and fusion order |
| Readiness | Failure injection for missing/invalid units and rebuilds | Fail-closed publication policy |
| Capacity | Measured Qdrant storage, index and query costs in an authorized isolated environment | Operational sizing and budget |

## 14. Next evidence phase — within current owner directions

The next work is a **local/offline evidence phase** aligned to the owner directions; it is not a final D06 approval or live-operation authorization:
1. Build the deterministic synthetic planner/layout harness.
2. Measure existing stored chunk sets locally at M3 using the pinned tokenizer.
3. Prioritize Option B multivector conformance and capacity estimates; retain Option A as a fallback comparator and document Option C's D04-A conflict.
4. Measure minimum-split unit-count distributions and explicit over-limit/oversized-table cases across the available M3 corpus.
5. Return a concise evidence report with unresolved choices, no live provider or database activity, and no changes to sealed artifacts, spec v1.0.1, ADRs, schemas, validators or application code.

After that report, the owner can select the physical layout, serialization, unit planner, tokenizer/provider fit, overflow and table policy, roll-up semantics and readiness contract as one coherent D06 detailed decision.

## 15. Evidence availability check — 2026-11-24

A recursive inventory of the current `feat/amb08-qdrant-reconciliation` Git tree (247 tracked blob entries) found the chunking/corpus-selection specifications and evaluation datasets, but no committed M3-generated canonical chunk export or representative stored-chunk corpus suitable for the requested corpus-distribution measurement. This is a finding about the reviewed Git branch snapshot only; it does not establish that no local or external M3 artifacts exist.

**Consequence:** the synthetic offline multivector/MaxSim conformance work can proceed independently, but real M3 measurements for minimum-split unit counts, complete serialized token lengths, table/header overhead and over-limit frequency cannot be honestly reported from the repository snapshot alone. Do not substitute evaluation questions, gold answers, raw SEC filings or historical E5 measurements for the M3 chunk set. When the M3 chunk export is available in the authorized local workspace, measure it read-only and record its source revision/hash, chunk count, content-type strata and exclusion counts.

## 16. Sources

### Repository sources inspected

- `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/OPEN_DECISIONS.md` — D04 and D06 owner decisions and open detailed contract.
- `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CANONICAL_PAYLOAD_PROPOSAL.md` — canonical payload and dense-input field context.
- `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/COMPATIBILITY_AND_REBUILD_ANALYSIS.md` — §7 provider semantics, tokenizer budget, M3 dependencies and D12 context.
- `docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/EVIDENCE_LOG.md` — E1 tokenizer provenance and measurements; E2 vendor-documentation evidence.
- `docs/infrastructure/qdrant-dev-collection-spec.v1.0.1.md` — current governing collection contract.
- PR #10 — separate draft owner-decision record for D09–D11; not merged and not a dependency of this document.

### External Qdrant documentation checked 2026-11-24

- Cloud Inference model catalogue and Document inference: https://qdrant.tech/documentation/embeddings/qdrant-cloud-inference/
- Vector types, named vectors, multivectors, MaxSim and subvector limit: https://qdrant.tech/documentation/manage-data/vectors/
- Qdrant Query API and multivector query shape: https://qdrant.tech/documentation/search/
- Point and named-vector behaviour: https://qdrant.tech/documentation/manage-data/points/
- Managed Cloud inference regions and model catalogue: https://qdrant.tech/documentation/cloud/inference/

External documentation describes product capabilities; it does not prove the owner's cluster, client version, account configuration, API behaviour, cost or contractual terms. Those remain separate evidence gates.
