# Qdrant Collection Specification v2.0.0

**Status:** Proposed replacement; owner-approved for the single CII environment in principle; formal specification approval remains pending  
**Date:** 2026-11-25  
**Applies to:** The single CII environment; no separate development/evaluation/production collection-contract split is intended  
**Decision authority:** Project owner  
**Related decisions:** [ADR-0017 — Owner-Directed Remediation Decisions](../decisions/ADR-0017-owner-directed-remediation-decisions.md); sealed v0.9.3 ADR-0010 (retrieval architecture)

## 1. Purpose and authority

This document is the single proposed collection-contract source for the IIT BGE and Qdrant retrieval architecture in CII's one environment. The owner selected this common scope (ADR-0017 D-03); no dev/evaluation-versus-production split is intended. On separate formal approval, it supersedes the previous collection specification. Until that approval, v1.0.1 remains the approved interim contract and implementation must not claim that every collection-schema detail in this proposal is normative.

Qdrant is a rebuildable vector and lexical retrieval index. It is not the embedding inference provider or the system of record for source artifacts, issuer metadata or workflow state.

## 2. Selected provider and retrieval architecture

| Responsibility | Selected component | Contract |
|---|---|---|
| Chat inference | IIT Qwen/Qwen3-8B | Chat service, port 1034 |
| Dense embeddings | IIT BAAI bge-small-en-v1.5 | Embedding service, port 1035; 384 dimensions |
| Vector storage/search | Qdrant | Receives numeric vectors from the application |
| Lexical retrieval | Qdrant full-text payload index | BM25 scoring over lexical_text |
| Hybrid candidate fusion | RRF | Initial strategy, subject to evaluation |

The documented embedding base URL is https://103.42.50.41:1035/v1; use the /embeddings operation relative to that base URL without duplicating the version prefix. The documented service limits are at most 16 input texts per request and 512 model tokens per input. The owner confirms the deployed model identity and operational/API behaviour, including preprocessing/instruction, normalization, batching and response/error/capacity behaviour. This is owner-confirmed; no live service test is implied.

The application must validate every response before supplying vectors to Qdrant. At minimum: expected item count and order/association, numeric finite values, 384 dimensions, and rejection of missing, duplicate, malformed or partial results.

## 3. Dense and lexical retrieval semantics

- The application obtains both document and query vectors from the IIT embedding service.
- Qdrant stores and searches the supplied dense vectors; it does not generate those embeddings.
- Qdrant full-text BM25 indexes the payload field lexical_text; this does not require a separate sparse embedding or inference model.
- Dense-unit hits must be mapped and rolled up to canonical chunks before chunk-level fusion and deduplication.
- Canonical chunks remain the citation and evaluation unit. Return canonical source text and locator data as evidence; do not cite lexical_text.
- RRF remains the initial fusion method, subject to evaluation against dense-only and lexical-only baselines.

## 4. Collection and payload contract

The following previously owner-selected decisions remain the design inputs for the replacement specification:

- AMB-08 D01: document-status values are `active`, `withdrawn`, `superseded`; retrieve `active` only and fail closed for missing/unknown values.
- AMB-08 D02: store filing and report-period dates as integer `YYYYMMDD`; omit the report-period key when the source date is null.
- AMB-08 D03: `payload_schema_version` is `payload.v1`.
- AMB-08 D04: Qdrant point ID equals the canonical `chunk_id`.
- AMB-08 D05: use `cii_prod_{index_id}` for the single environment and `cii_prod_canary_{purpose}_{generation}` for isolated canary/smoke collections. This is a naming convention, not authorization to create a collection.
- AMB-08 D09: store both verbatim canonical `text` and retrieval-only `lexical_text`; citations and evidence use `text`, never `lexical_text`.
- AMB-08 D10: use the exact 11 filter-driven indexes below; `issuer_ids` is a required keyword/MatchAny index, `normalized_artifact_id` is required but not indexed, provenance echoes E1 are omitted, and `section_title`/`heading_path` live only inside `locator`.
- AMB-08 D11: derive `fiscal_year` from `form_family`, `report_date` and the verified header's fiscal-year-end value; periodic reports only, null when ambiguous or non-periodic, and recompute when the header changes.
- D12: use a separate embedding provider and raw-vector storage/retrieval path; CI uses fake embeddings and canary read-back is a later gated operation.

### 4.1 Owner-selected payload and index rules for the proposed contract

These are the AMB-08 owner-selected inputs to v2.0.0. They do not make the entire v2.0.0 proposal normative before its separate formal approval.

- `payload_schema_version` = `payload.v1`.
- Point ID = `chunk_id`; preserve the canonical chunk UUID as the point identity.
- Required issuer scope is `issuer_ids` (unique list of one or more issuer UUIDs); `ciks` is retained as a required aligned diagnostic/display list but is not indexed.
- Required `normalized_artifact_id` identifies the exact normalized source artifact. `section_title` and `heading_path` are fields within `locator`, not top-level echoes.
- Store both canonical `text` and retrieval-only `lexical_text`. Omit the optional provenance echo fields selected under E1.
- `doc_status` uses `active`, `withdrawn` and `superseded`; only `active` is retrievable. Missing or unknown status fails closed.
- Store `filing_date_int` and `report_period_end_int` as integer `YYYYMMDD`. Omit `report_period_end_int` when the source value is null.
- `fiscal_year` is a derived integer for periodic reports only; omit it when the rule yields null.

**Required 11 indexes (D10-B):**

| # | Payload field | Qdrant index | Query purpose |
|---:|---|---|---|
| 1 | `issuer_ids` | `keyword` (MatchAny) | Required issuer scope, including co-registrants |
| 2 | `form_family` | `keyword` (MatchAny) | Form-family filter |
| 3 | `is_amendment` | `bool` | Amendment inclusion/exclusion |
| 4 | `filing_date_int` | `integer` range | Inclusive filing-date range |
| 5 | `report_period_end_int` | `integer` range | Inclusive report-period range |
| 6 | `fiscal_year` | `integer` (MatchAny) | Fiscal-year filter |
| 7 | `section_code` | `keyword` (MatchAny) | Filing-section filter |
| 8 | `content_type` | `keyword` (MatchAny) | Narrative/table/mixed filter |
| 9 | `accession_number` | `keyword` (MatchAny) | Filing-specific filter |
| 10 | `doc_status` | `keyword` | Always require `active` |
| 11 | `lexical_text` | Full-text with BM25 | Lexical query |

Do not add indexes for `chunk_id`, `filing_id`, `ciks`, `form` or `chunker_id` without a new documented filter/query consumer. `normalized_artifact_id` remains required but unindexed. Missing `report_period_end_int` or `fiscal_year` values must not match range/equality filters; missing/unknown `doc_status` must be excluded (fail closed).

**D11 fiscal-year derivation:** derive at index time from `filing.form_family`, `filing.report_date` and the verified header's `filing_header_filer.fiscal_year_end_mmdd`. Apply only to periodic reports. Return null for 8-Ks, 8-K exhibits, transition reports and ambiguous cases. Do not write the derived value back to PostgreSQL. Recompute when the verified header changes; assert the header-FYE semantics in M3 tests.



## 5. Lexical index contract

The owner-selected D07 direction for the replacement specification is:

- Qdrant full-text payload index over lexical_text.
- Word tokenization.
- Lowercase normalization.
- Snowball English stemming.
- English stopwords.
- BM25 scoring.
- Phrase matching disabled.

This is a proposed replacement contract and must be validated against the exact supported Qdrant server/API schema before any collection operation. It is not the separate sparse-vector BM25 inference feature.

## 6. D06 dense-unit contract — owner-approved design defaults; conformance details remain gated

The owner approved the following design defaults in ADR-0017 D-02:

1. Derive dense units from canonical chunks; canonical chunks remain the citation and evaluation units.
2. Pin the exact tokenizer artifact/revision for BAAI/bge-small-en-v1.5 and record its artifact hash and preprocessing version. Floating tokenizer references are prohibited. The exact artifact/revision and hash must still be identified and evidenced.
3. Measure serialized inputs offline with the pinned tokenizer. Select a hard application budget below the documented 512-model-token service limit with a measured safety margin. The numeric budget is not yet selected and requires a separate owner approval; do not assume 500 tokens.
4. Preserve canonical chunk boundaries when the complete final serialized input fits. Split only oversized chunks with deterministic sentence/paragraph-aware boundaries; never silently truncate.
5. For tables, preserve header context in each derived unit and split by row groups. If a safe split is impossible, emit a reason-coded unprocessable/over-limit outcome.
6. A canonical chunk is dense-ready only when every required derived unit has a validated vector and deterministic identity; partial readiness is prohibited.
7. Roll dense-unit hits up to canonical chunks before chunk-level fusion and deduplication. Evaluate max-score and alternative aggregation, including unit-count bias, before fixing the score rule.
8. Fail closed on overflow with explicit reason codes; no provider-side silent truncation.
9. Multivector/MaxSim remains the first conformance candidate. Candidate K, physical Qdrant layout, capacity and latency remain experimental gates, not approved production values.

Still to be evidenced or finalized: exact tokenizer artifact/revision/hash; serializer and deterministic identity format; numeric token budget; exact reason-code catalogue; physical vector layout and candidate K; score aggregation after bias evaluation; capacity/latency thresholds; and retrieval readiness/rollout evidence. No 500-token cap, fixed K, partial-unit policy or final physical layout is approved by this document.

## 7. Model and index generation compatibility

The index manifest must identify at least the embedding provider, exact model identifier, dimensions, preprocessing/instruction version, tokenizer and serializer versions when pinned, dense-unit planner version, collection/index generation and validation status.

A change to model identity or embedding preprocessing requires a new dense index generation and a complete re-embedding/rebuild. Vectors from different model/preprocessing generations must never be mixed or queried as if compatible.

## 8. Validation and rollout gates

Before any live collection operation is proposed:

- Complete the approved D06 design in an executable contract, including tokenizer artifact/hash, measured numeric budget, serializer/identity, reason codes, physical layout, candidate K and evidence-backed score aggregation.
- Obtain separate formal approval for this v2.0.0 specification and the remaining numeric/physical choices.
- Implement a mocked IIT embedding adapter contract with fail-closed response validation.
- Validate the exact Qdrant create/read-back schema in offline fixtures.
- Verify payload, point identity, required indexes and lexical parameters against the approved version.
- Test deterministic rebuild and canonical-chunk roll-up.
- Evaluate lexical-only, dense-only and hybrid retrieval using the approved evaluation dataset and protocol.
- Record Recall@k, MRR/nDCG, citation coverage, locator correctness, numeric/table/regulatory retrieval, latency and storage.
- Obtain separate explicit authorization for any live provider call, collection creation, canary, upsert or migration.

No live operation or deployment is authorized by this proposed specification.

## 9. Supersession and history

This proposal replaces the active architecture direction for embedding inference with IIT BGE. The previous collection specification is no longer the target for future design work. Its prior Git history remains available for audit provenance; it must not be used as current implementation guidance.
