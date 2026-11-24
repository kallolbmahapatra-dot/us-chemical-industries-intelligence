# AMB-08 — IIT BGE Embeddings and Qdrant BM25 Provider Reassessment

**Status:** Documentation-only provider reassessment and draft ADR amendment companion. The owner has selected IIT Qwen3-8B for chat and IIT BGE-small-en-v1.5 for dense embeddings, with Qdrant full-text BM25 for lexical retrieval and Qdrant as the retrieval store. The owner has confirmed that the IIT embedding service uses the same operational/API contract and behaviour as the Qdrant embedding service, and that its model is the same BAAI BGE-small-en-v1.5 model. This records owner-confirmed direction; it is not a live endpoint test or approval of the collection-specification replacement.
**Date:** 2026-11-24
**Scope:** Reconcile the newly supplied IIT embedding quickstart with the existing Qwen chat, Qdrant dense-vector, lexical retrieval, and D06 dense-unit decisions.
**Base context:** AMB-08 proposal branch; PR #4 / ADR-0004; PR #8 owner-decision record; PR #10 D09–D11 record; PR #11 D06 technical package. All referenced PRs were open and draft at the time of this reassessment unless otherwise stated.

## 1. Owner-selected direction recorded

Following review of the IIT-provided `VM02_Embeddings_Access.zip` and the subsequent owner direction in this conversation, the selected provider arrangement is:

| Capability | Selected service / mechanism | Model or method | Role |
|---|---|---|---|
| Generative chat inference | IIT chat endpoint, port 1034 | `Qwen/Qwen3-8B` | Reasoning, analysis, synthesis, structured generation |
| Dense embedding inference | IIT embedding endpoint, port 1035 | `bge-small-en-v1.5` | Document and query dense vectors |
| Lexical retrieval | Qdrant full-text payload index | BM25 scoring | Exact-term and lexical relevance |
| Vector and lexical retrieval store | Qdrant | Dense vector + indexed text payload | Filtering, retrieval and hybrid candidate generation |
| Candidate fusion | CII retrieval layer | Existing RRF direction, subject to evaluation | Combine dense and lexical candidate rankings |

This is an owner-selected provider/design direction. The operational-contract equivalence and model identity are owner-confirmed; they have not been independently re-tested in this repository session. The final D06 physical layout is not approved.

### 1.1 Endpoint contract supplied by IIT

The supplied quickstart states:

- Chat base URL: `https://103.42.50.41:1034/v1`
- Chat model: `Qwen/Qwen3-8B`
- Embedding base URL: `https://103.42.50.41:1035/v1`
- Embedding model identifier: `bge-small-en-v1.5`
- Embedding API: OpenAI-compatible `POST /v1/embeddings` (the supplied base URL already ends in `/v1`; configure the SDK/base URL and request path without duplicating the version prefix)
- Embedding dimensions: 384
- Embedding input limit: 512 model tokens per text
- Batch limit: up to 16 texts per request
- Authentication: bearer key
- TLS: IIT-provided CA certificate
- Capacity response: quickstart advises waiting briefly and retrying after capacity errors

The ZIP contains a shared API credential. It is intentionally not copied into this repository, this document, a code sample, a test fixture, a log, or a commit. Do not commit the ZIP or credential. If the archive has been distributed outside its intended secure recipients, request key rotation from IIT.

The supplied CA certificate is part of the project-provided endpoint configuration. Use the documented TLS configuration; do not change general machine trust settings as an incidental project step.

### 1.2 Evidence boundary

The package was inspected locally. No request was sent to either IIT endpoint as part of this reassessment. The supplied quickstart is evidence of the documented interface only; it does not prove:

- that either endpoint is currently reachable or that a live request has been tested in this work;
- actual deployed service availability at execution time.

### 1.3 Supplied archive inventory and integrity

The uploaded archive was re-opened for this review. Its inventory is:
- `Embedding_API_Quickstart.md` — 1,556 bytes; SHA-256 `a395fa6ec4f3b18fe223d378f1da3c694fd7f7d5694d1e925f8b5cfac57d8068`.
- `vm02-ca.crt` — 631 bytes; SHA-256 `99211b0655eebad16f589a348289cadfba3b0191298908613d76a3746a33bb77`.
- `shared-embedding-key.txt` — present; its contents were not read, copied, hashed or reproduced.

Archive SHA-256: `cb40b87848b94df559dcf40c924b372cfe8b2d91cdc7fa449c3adab176d03f2d` (1,716 bytes).

The quickstart's example request body contains the model identifier and an array of input strings. It explicitly states that each response item has an `index` and a 384-number `embedding`, allows up to 16 texts per request, requires each chunk to remain within 512 model tokens, and says to use the same model for indexing and search. The owner additionally confirms that the service's operational/API behaviour—including request/response semantics, preprocessing/instruction handling, normalization, input-limit behaviour, batching and operational handling—is identical to the Qdrant embedding-service behaviour, and confirms that the deployed model is the same BAAI `bge-small-en-v1.5` model. These are owner-confirmed facts, not independently measured live results.

The credential file is deliberately excluded from all integrity details and repository content. The archive itself must not be committed or attached to a public issue/PR.

The earlier successful Qwen3-8B chat test remains separate historical evidence. It does not validate the new port-1035 embedding service.

## 2. Important retrieval terminology: BM25 full-text index is not a sparse-vector model

The selected lexical mechanism is **Qdrant full-text search on the stored `lexical_text` payload field with BM25 scoring enabled**.

It is not:
- a third IIT model;
- Qwen-generated keyword vectors;
- BGE dense vectors treated as sparse vectors;
- Qdrant's separate `qdrant/bm25` sparse-inference model;
- SPLADE, miniCOIL or another learned sparse encoder.

Qdrant documents BM25 scoring on a full-text payload index as a mechanism that works directly from stored text and does not require generating embeddings. Qdrant separately supports BM25 sparse vectors and learned sparse models; those are distinct mechanisms. The Qdrant documentation recommends the full-text-index route for BM25 in the CII use case.

The existing D07 owner-selected text-index direction remains:

- tokenizer: `word`;
- lowercase normalization: enabled;
- stemmer: Snowball English;
- stopwords: English;
- scoring: BM25;
- phrase matching: disabled.

The phrase-matching setting is independent of BM25 scoring. Disabling phrase matching does not remove BM25 ranking. Until a separately approved replacement specification is effective, the currently governing v1.0.1 specification and its validator still require their existing phrase-matching setting. No validator change is authorized by this document.

**Implementation wording:** call this branch "lexical retrieval" or "Qdrant full-text BM25", not "IIT sparse embeddings". It is acceptable to describe the overall architecture as hybrid dense + lexical retrieval. Do not imply that the full-text index materializes sparse vectors.

## 3. What changes from ADR-0004 and the previous D06 analysis

### 3.1 Superseded factual premise

ADR-0004 states that the tested IIT pilot did not expose `/v1/embeddings` and therefore selected Qdrant Cloud Inference with `intfloat/multilingual-e5-small` for dense embeddings.

The new IIT package documents a separate embedding service on port 1035. This supersedes the earlier factual premise that IIT supplied no embedding endpoint, but does not retroactively make the old endpoint test false: the earlier test was against the then-tested service/port and returned 404.

ADR-0004 is still an existing decision record on PR #4. It must not be silently edited or treated as already amended. A separate, owner-reviewed ADR-0004 amendment is required to replace the Qdrant Cloud E5 dense-provider direction with IIT BGE while preserving the independent Qwen chat decision and Qdrant lexical BM25 direction.

### 3.2 E5 and BGE vectors are not interchangeable

Both the historical E5 model and the supplied BGE model are documented as 384-dimensional, but equal dimension does not mean equal vector space.

- Historical direction: `intfloat/multilingual-e5-small`, 384 dimensions.
- New IIT direction: `bge-small-en-v1.5`, 384 dimensions.

Vectors produced by the two models must not be mixed in one dense vector space or compared as if they were compatible. A model change requires a separately versioned index generation and a controlled full re-embedding/rebuild of the dense representation. Do not reuse old E5 vectors as BGE vectors, and do not query an E5-indexed corpus with BGE query vectors.

The old E5 tokenizer measurements, E5 prefix assumptions and E5 Cloud Inference truncation observations do not establish BGE token counts or IIT service behaviour. They remain historical E5 evidence only.

### 3.3 Existing D06 high-level direction remains

The owner-selected high-level D06 direction recorded in the AMB-08 decision material remains:

1. Derive dense embedding units from canonical chunks.
2. Keep canonical chunks as the authoritative citation and evaluation unit.
3. Roll dense-unit hits up to canonical chunks before chunk-level fusion and deduplication.

The detailed D06 unit planner, tokenizer contract, serialization, table/header treatment, physical vector layout, overflow behaviour, score aggregation, readiness and capacity remain open.

### 3.4 D12 distinction

The prior D12-R decision accepted Qdrant Cloud storage in Seoul and Qdrant Cloud Inference in the US for the then-described architecture and data classes. It does not by itself establish the processing location, retention or operational terms of the newly supplied IIT embedding service.

The owner has selected IIT as the dense embedding provider and explicitly accepts IIT's project-service retention/logging and data-handling practices, including retention of submitted text. This acceptance closes the project-level privacy/retention objection; it does not claim that IIT's processing region or contractual terms were independently audited. D12-R remains a separate decision about the Qdrant Cloud storage arrangement and is not silently rewritten here.

This document does not reverse the previously recorded D12-R acceptance for Qdrant storage or change the visitor advisory. It records that the embedding-provider component has changed and its service-specific evidence must be refreshed.

## 4. BGE-specific technical contract: owner-confirmed and remaining gates

The owner has confirmed that the IIT service uses the same operational/API contract and behaviour as the Qdrant embedding service and that the deployed model is the same BAAI `bge-small-en-v1.5` model. The table distinguishes those owner-confirmed facts from the remaining D06 corpus/layout decisions; it does not represent a live service test.

| Topic | What is known | What remains to verify |
|---|---|---|
| Exact model | Owner confirms this is the same BAAI `bge-small-en-v1.5` model | No provider-identity objection remains for this project direction; keep the model identifier explicit in manifests |
| Dimensions | Quickstart states 384 | Validate actual response vector length and reject any mismatch |
| Input window | Quickstart states 512 model tokens; owner confirms operational behaviour matches Qdrant's embedding-service contract | D06 must still measure complete serialized CII inputs and decide its accepted unit-planning budget; no 500-token cap is approved |
| Query instruction | Owner confirms IIT follows the same query/document instruction behaviour as the Qdrant embedding-service contract; model identity is BAAI BGE-small-en-v1.5 | Preserve that confirmed behaviour in the adapter contract; do not import E5-specific prefixes into BGE |
| Passage input | Owner confirms passage preprocessing follows the same operational contract as Qdrant's embedding service | Adapter must apply the confirmed contract exactly once |
| Normalization | Owner confirms normalization behaviour matches the Qdrant embedding-service contract | Preserve the confirmed normalization behaviour; do not add a second normalization step |
| Similarity metric | Owner confirms the service's similarity/normalization behaviour matches the Qdrant embedding-service contract | Keep the corresponding Qdrant-compatible vector metric in the proposed adapter/collection contract; final spec approval remains separate |
| Batch | Quickstart permits up to 16 texts; owner confirms batching and response behaviour match the Qdrant embedding-service contract | Enforce the documented batch boundary in the adapter; retain fail-closed response validation |
| Capacity | Owner confirms operational error/capacity handling matches the Qdrant embedding-service contract | Apply the same bounded retry/queue policy; no live availability/SLA claim is made |
| Privacy/operations | Owner explicitly accepts the service's retention/logging and data-handling practices for this project | No privacy/retention blocker remains under the owner's acceptance; do not claim an independent legal or regional audit |

No historical E5 token cap (including the former 500-token working budget) is carried forward as a BGE decision. No token cap below 512 is selected here. The complete serialized BGE input, including any approved instruction/context, must be measured with the exact pinned BGE tokenizer. Silent provider truncation must not be relied upon.

## 5. Consequences for D06 dense-unit planning and physical layout

The switch to IIT BGE changes the model and inference path, not the owner-selected canonical-chunk identity and roll-up principles.

### 5.1 Inference path

The application will call IIT's embedding endpoint for each document unit and query text, receive explicit 384-dimensional vectors, validate the response, and pass numeric vectors to Qdrant.

This is an external/client-side embedding path. It is not Qdrant Cloud Inference's `Document{text, model, options}` path. Do not retain assumptions that Qdrant automatically embeds the text or applies the E5 `passage:` / `query:` prefixes.

The application boundary must make the model identity, tokenizer/serializer version, vector dimension, query/passage preprocessing and index generation explicit. The exact request/response contract must be validated against IIT's deployed service before implementation.

### 5.2 Physical layout options

The prior D06 package compared three physical layout families. They remain useful, but their provider-specific assumptions must be revised:

**A — Fixed named-vector slots on one canonical point**
- Preserves D04-A (`point_id = chunk_id`).
- Each dense unit can be embedded by IIT and stored as a named 384-dimensional vector slot on the canonical point.
- No Qdrant Cloud Inference named-slot Document behaviour is required; the application supplies the numeric vectors.
- Still requires a justified maximum slot count K, deterministic slot mapping, partial-update semantics, candidate aggregation, query fan-out/latency and overflow handling.
- This is a candidate for offline conformance, not an approved layout.

**B — One multivector on one canonical point**
- Preserves D04-A and naturally represents a variable number of unit vectors.
- The application can, in principle, submit the BGE vectors as a multivector without relying on Qdrant Cloud Inference to generate them.
- Qdrant MaxSim behaviour and the use of independently generated BGE passage vectors in a late-interaction-style comparison require explicit evaluation. The fact that a multivector can store a matrix does not establish retrieval-quality equivalence to a model trained for late interaction.
- Keep as an alternative for offline testing, not an approved layout.

**C — One point per dense unit**
- Still conflicts with D04-A in a single collection if multiple unit points need the same canonical chunk ID.
- Do not implement unless the owner separately reopens D04-A and approves a new point-identity and mapping contract.

No D06 physical layout, K bound, unit size, serialization, overlap, score aggregation or overflow policy is selected by this reassessment.

### 5.3 Token and table policy

The 512-token limit makes exact BGE tokenization a hard input-contract requirement. M3 corpus measurements must be repeated using the exact BGE tokenizer and the complete final serialized input.

For tables:
- Preserve canonical table and row boundaries.
- Repeat relevant column headers when a unit contains rows whose meaning depends on them.
- Count the repeated header and any contextual metadata in every serialized unit.
- Do not silently truncate, drop cells or split a row.
- Treat a row plus required context that exceeds the accepted budget as an explicit overflow case.
- Return the actual oversized-row distribution to the owner before selecting fragmentation or fallback behaviour.

The previous E5 token measurements are not reusable as BGE measurements.

### 5.4 Query/document parity

The same deployed BGE model and compatible preprocessing must be used for indexed passages and search queries. Query-specific instruction handling may differ from passage handling only if the exact model/service contract supports and documents it.

A readiness manifest should record:
- provider and endpoint identity (without credentials);
- exact model identifier and, once confirmed, checkpoint/revision;
- tokenizer identity and file hash;
- query and passage preprocessing versions;
- serialization and dense-unit planner versions;
- vector dimension and normalization contract;
- Qdrant collection/index generation;
- expected and observed dense-unit counts and validation result.

## 6. Hybrid retrieval direction

The owner-selected arrangement is:

1. Dense branch: IIT BGE query embedding → Qdrant dense-vector search.
2. Lexical branch: query text → Qdrant full-text BM25 query over `lexical_text`.
3. Candidate normalization: map dense-unit hits to canonical chunks and deduplicate within the dense branch.
4. Fusion: combine dense and lexical rankings at canonical-chunk granularity using the existing RRF direction, subject to the approved evaluation protocol.
5. Evidence: return canonical chunk text and locator data; never use `lexical_text` as citation evidence.

The full-text BM25 index is built from stored payload text and does not require an IIT or Qdrant embedding call. The exact D07 text processing and no-phrase direction remain separate from the dense model choice.

The following are explicitly not introduced:
- Qwen-based keyword generation as a replacement for lexical indexing;
- BGE dense vectors treated as sparse vectors;
- Qdrant `qdrant/bm25` sparse inference;
- SPLADE or miniCOIL;
- a new lexical model/provider.

## 7. Required offline validation before implementation approval

No live endpoint or database access is part of this phase. Use deterministic synthetic text and mocked embedding responses only.

### 7.1 IIT adapter contract tests (mocked)
- OpenAI-compatible request path and request schema.
- Bearer header supplied only at runtime from a secret source; never persisted in fixtures.
- CA verification configuration is mandatory; no insecure TLS fallback.
- Response shape, numeric values, 384-dimension enforcement and non-finite rejection.
- Batch sizes 1 and 16; reject 17 before sending.
- Response ordering and item-to-input association.
- Missing, duplicate, malformed or partial embeddings fail closed.
- Timeouts, capacity errors and retry classification are deterministic; no unbounded retries.
- Error messages and logs never expose the key or submitted text.

These tests establish client behaviour against a mock only. They do not establish live IIT behaviour.

### 7.2 Tokenizer and preprocessing tests
- Pin the exact tokenizer package and model files after IIT confirms the deployed revision.
- Hash tokenizer assets and record provenance.
- Count complete serialized input, including approved query instruction and context.
- Test exact 512-token boundary, one token over, and substantially over-limit input.
- Test raw query vs exact BGE v1.5 instructed query (`Represent this sentence for searching relevant passages: `) and passage input independently; do not add the instruction to passages.
- Verify whether normalization occurs in the service; do not normalize twice.
- Ensure no hidden E5 prefix or E5 tokenizer logic remains in the BGE path.

### 7.3 D06 planner/layout tests
- Deterministic unit planning and stable identity for the same canonical chunk and planner version.
- Prose, MD&A, chemical terminology, numeric tables, repeated headers, long rows and Unicode fixtures.
- Option A named-slot completeness, K overflow, query aggregation and canonical-chunk dedup.
- Option B variable multivector shape, MaxSim score semantics and missing-row detection.
- Option C D04-A identity collision test.
- Fail closed on missing or invalid units; never publish a partially complete dense generation.
- Dense/lexical fusion only after canonical-chunk roll-up.

### 7.4 Retrieval evaluation
Compare at minimum:
- lexical-only Qdrant BM25;
- dense-only IIT BGE;
- hybrid BGE + BM25 with the existing RRF candidate strategy.

Use the approved, non-contaminated evaluation protocol. Report Recall@k, MRR/nDCG, citation coverage, locator correctness, exact chemical/regulatory identifier retrieval, numeric/table retrieval and query latency. Do not tune against locked held-out cases. No evaluation baseline is changed by this document.

## 8. ADR/specification reconciliation required

ADR-0004 currently records:
- IIT Qwen3-8B chat;
- Qdrant Cloud Inference with multilingual-e5-small dense embeddings;
- Qdrant full-text BM25 lexical retrieval;
- RRF candidate fusion.

A separate amendment should:
1. Preserve the Qwen3-8B chat provider and its existing independent contract.
2. Replace the Qdrant Cloud E5 dense-provider direction with IIT BGE embedding inference.
3. Record the supplied port-1035 endpoint/model contract without embedding credentials.
4. State that dense vectors are produced by the application-facing IIT adapter and then stored/searched in Qdrant.
5. Preserve Qdrant full-text BM25 as the lexical mechanism; do not substitute a sparse-vector model.
6. Preserve RRF as the initial fusion strategy, subject to evaluation.
7. State that model changes require a new dense index generation and complete re-embedding; E5 and BGE vectors must never be mixed.
8. Replace the old statement that IIT embeddings were unavailable, while preserving the historical 404 as a dated test against the previously tested endpoint.
9. Update D06 provider/tokenizer assumptions and D12 port wording without silently changing D12-R residency acceptance.
10. Keep v1.0.1 and existing validators governing until the complete proposed v2.0.0 amendment is separately approved.

This document is not itself that ADR amendment and does not authorize editing ADR-0004, spec v1.0.1, validators, application code, fixtures, schemas, SQL or migrations.

## 9. IIT clarification request

The owner has supplied the required project-level clarification for model identity, operational/API equivalence and acceptance of service retention/logging. No further IIT clarification is a prerequisite to documenting the selected provider direction. Any future discrepancy observed during implementation should be recorded as a service defect/change, not silently assumed away. The original questions below are retained as historical due-diligence prompts, not open blockers:

1. Exact model checkpoint and revision behind `bge-small-en-v1.5`.
2. Exact tokenizer and downloadable tokenizer files/revision.
3. Whether the endpoint expects raw query text or a BGE retrieval instruction; whether any prefix is applied internally.
4. Whether passage text is transformed internally.
5. Whether the endpoint normalizes vectors and which similarity metric is recommended.
6. Whether over-512-token inputs are rejected or truncated.
7. Whether the 16-text batch limit is hard; partial batch failure semantics.
8. Rate, concurrency, daily usage and capacity/retry guidance.
9. Service availability/support commitment for the capstone period.
10. Request logging/retention, access controls and processing location.
11. API-key scope, expiry, rotation and revocation procedure.
12. Whether the provided CA certificate is expected to be pinned per client and how IIT distributes future rotations.

## 10. Governance boundaries

This reassessment does not:
- merge PR #4, #8, #10 or #11;
- modify sealed `architecture-design/v0.9.3/`;
- modify approved Qdrant collection spec v1.0.1 or ADR-0004;
- change the data model, SQL, validators, fixtures, evaluation datasets or manifests;
- select a D06 physical layout, token cap, unit size, K, table overflow rule or roll-up algorithm;
- call IIT, Qdrant, SEC or Supabase;
- create collections, generate embeddings, upsert points, run canaries, migrate databases or deploy.

## 11. Source register

### Repository sources reviewed
- PR #4 — M1 foundation and ADR-0004; draft/open at review.
- `docs/decisions/ADR-0004-qdrant-cloud-inference-and-retrieval.md` at PR #4 head `47e765825ac221908fbcca6b86c3d37f1fa25f18`.
- PR #8 — owner decisions for M6/M8, including D06 high-level direction and D07 no-phrase direction; draft/open at review.
- PR #10 — D09–D11 owner-decision record; draft/open at review.
- PR #11 — prior D06 dense-unit technical package; draft/open at review.
- IIT-supplied `VM02_Embeddings_Access.zip`, inspected locally; no credentials reproduced.

### External technical references checked 2026-11-24
- Qdrant full-text index and BM25 scoring: https://qdrant.tech/documentation/manage-data/indexing/
- Qdrant BM25 distinction between full-text index and sparse-vector inference: https://qdrant.tech/documentation/inference/inference-bm25/
- Qdrant full-text search and BM25: https://qdrant.tech/documentation/search/text-search/full-text-search/
- Qdrant sparse-vector search: https://qdrant.tech/documentation/search/text-search/sparse-vector-search/
- BAAI BGE-small-en-v1.5 model card: https://huggingface.co/BAAI/bge-small-en-v1.5

Owner-confirmed model identity and operational-contract equivalence are the authority for this project direction. External model/vendor documentation and the uploaded quickstart remain supporting references; no live port-1035 request was made in this documentation-only pass.
