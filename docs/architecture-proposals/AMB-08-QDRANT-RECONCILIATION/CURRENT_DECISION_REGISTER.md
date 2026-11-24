# AMB-08 Current Decision Register

**Status:** Reconciled owner-directed register  
**Updated:** 2026-11-25  
**Authority:** Project owner  
**Owner decision authority:** [ADR-0017 — Owner-Directed Remediation Decisions](../../decisions/ADR-0017-owner-directed-remediation-decisions.md)  
**Collection proposal:** [Qdrant Collection Specification v2.0.0](../../infrastructure/qdrant-collection-spec.v2.0.0.md)  
**Historical interim contract:** [Qdrant v1.0.1 archive](../../archive/qdrant-dev-collection-spec.v1.0.1.md)

This register reconciles the AMB-08 Qdrant decisions from PR #18 with the owner's 2026-11-25 remediation decisions. AMB-08 identifiers D01–D12 are a separate decision namespace from ADR-0017's owner docket D-01–D-07. Do not conflate similarly numbered decisions.

The v2.0.0 specification is still a proposal. It becomes normative only after the complete specification and remaining numeric/physical choices are formally approved. The v1.0.1 text is preserved unchanged in the archive; it remains the last approved interim contract, but its original development-only scope and E5/Qdrant Cloud Inference assumptions are not silently generalized to the current single CII environment.

## 1. AMB-08 owner-selected decisions

| ID | Current decision | Implementation boundary |
|---|---|---|
| D01 | Document status values are `active`, `withdrawn`, `superseded`; retrieve `active` only | Missing/unknown status fails closed |
| D02 | Integer `YYYYMMDD` date representation | Apply to filing and report-period dates; omit null report-period key |
| D03 | `payload.v1` | Use as the proposed canonical payload schema label |
| D04 | `point_id = chunk_id` | Preserve canonical chunk identity |
| D05 | Single-environment collection names: `cii_prod_{index_id}`; canary/smoke: `cii_prod_canary_{purpose}_{generation}` | Naming is not authorization to create or modify collections |
| D06 | Dense units derive from canonical chunks; canonical chunks remain citation/evaluation units; roll up unit hits before chunk-level fusion/dedup | The eight detailed design defaults are approved under ADR-0017 D-02; numeric and physical conformance gates remain |
| D07 | Qdrant full-text BM25 over `lexical_text`; word tokenizer, lowercase, Snowball English, English stopwords, BM25, phrase matching disabled | Validate exact server read-back before any separately authorized live operation |
| D08 | Draft v2.0.0 as the replacement collection specification | v2.0.0 remains non-normative until separate formal approval; v1.0.1 is preserved as historical interim contract |
| D09 | Store both verbatim `text` and `lexical_text` | `lexical_text` is retrieval-only; citations/evidence use canonical `text` |
| D10 | Eleven filter-driven indexes; `issuer_ids` keyword/MatchAny; `normalized_artifact_id` required; omit provenance echoes E1; `section_title`/`heading_path` only inside `locator` | Exact index set is specified in §3 below and in v2.0.0 |
| D11 | Derive `fiscal_year` from verified-header fiscal-year-end, `report_date` and form family; periodic reports only; null when ambiguous; recompute if header changes | M3 header-FYE semantics tests remain required |
| D12 | IIT BAAI bge-small-en-v1.5 is the dense embedding provider; application obtains/validates vectors; Qdrant stores/searches them; full-text BM25 is lexical retrieval; RRF is initial fusion | No live provider calls, embedding generation, collection operations or canaries authorized |

## 2. ADR-0017 owner remediation decisions (separate namespace)

| ADR-0017 decision | Owner choice | Current direction |
|---|---|---|
| D-01 | B | Anonymous public chatbot without login; visitor advisory, rate limits, abuse controls and explicit data-handling acceptance |
| D-02 | A | Approve all eight D06 dense-unit design defaults; numeric token budget still requires evidence and separate owner approval |
| D-03 | B | Qdrant v2.0.0 is intended as the common contract for the single CII environment |
| D-04 | A | User-selected issuers first in user order; then qualifying filing recency; then CIK ascending |
| D-05 | D | No geographic processing-region restriction for the intended public-data workload; secrets and personal data remain prohibited |
| D-06 | A | Conform to v0.9.3 embedding contract and ADR-0013 using official OpenAI SDK with explicit hardened HTTPX |
| D-07 | B | Supabase Storage via its S3-compatible API is the object-storage provider |

### Platform responsibilities

- **GitHub:** source code, versioned configuration, schemas, documentation and change history.
- **Supabase Postgres:** canonical relational metadata and workflow state.
- **Supabase Storage:** authoritative store for original SEC filing artifacts and immutable source objects, accessed through the provider-neutral ObjectStore port and S3-compatible API.
- **Qdrant:** rebuildable vector and lexical retrieval indexes and retrieval payloads; not the authoritative archive for original filings.
- **IIT:** chat and dense embedding inference. Do not send credentials, API keys, secrets, personal data or accidentally included sensitive content.
- **Application:** validates model output, owns retrieval orchestration, dense-unit roll-up, RRF, citation/evidence validation and data-handling controls.

The public-access decision does not mean no visitor data is processed. Verify actual prompt handling, network metadata, logging and retention before making “no user data collected” claims in the visitor advisory.

## 3. D10 — exact required index set

The required eleven indexes are the ten filter-driven payload indexes plus the lexical full-text index. Create them before any bulk upsert (subject to separate live-operation authorization).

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

Do not index `chunk_id`, `filing_id`, `ciks`, `form` or `chunker_id` without a new documented filter/query consumer. `normalized_artifact_id` is required but unindexed. Missing `report_period_end_int` or `fiscal_year` must not match range/equality filters; missing or unknown `doc_status` is excluded (fail closed).

## 4. D11 — fiscal-year derivation

Derive `fiscal_year` at index time from:
- `filing.form_family`;
- `filing.report_date`; and
- the verified header's `filing_header_filer.fiscal_year_end_mmdd`.

Apply only to periodic reports. Return null for 8-Ks, 8-K exhibits, transition reports and ambiguous cases. Do not write this derived value back to PostgreSQL. Recompute it if the verified header changes. M3 must test the verified-header FYE semantics before retrieval depends on this field.

## 5. D06 — approved dense-unit design defaults and remaining gates

The owner approved these defaults under ADR-0017 D-02:

1. Pin the exact BAAI/bge-small-en-v1.5 tokenizer artifact/revision and record its artifact hash and preprocessing version; no floating tokenizer.
2. Measure final serialized input lengths offline with that tokenizer. Choose a hard application token budget below the documented 512-model-token service limit with a measured safety margin. The numeric value remains unselected and requires separate owner approval; do not assume 500 tokens.
3. Preserve canonical chunk boundaries when the complete serialized input fits. Split only oversized chunks with deterministic sentence/paragraph-aware boundaries; no arbitrary truncation.
4. Preserve table-header context in each derived table unit and split by row groups. If no safe split exists, return a reason-coded unprocessable/over-limit state.
5. A canonical chunk is dense-ready only when every required dense unit has a validated vector and deterministic identity; no partial readiness.
6. Roll dense-unit hits up to canonical chunks before chunk-level fusion/dedup. Evaluate max-score and alternative aggregation, including unit-count bias, before fixing the score rule.
7. Fail closed on overflow with explicit reason codes; no provider-side silent truncation.
8. Multivector/MaxSim remains the first conformance candidate. Candidate K, physical Qdrant layout, capacity and latency remain experimental gates, not approved values.

Still open for evidence/finalization: exact tokenizer artifact/hash; serializer and deterministic identity; numeric token budget; exact reason-code catalogue; physical layout and candidate K; score aggregation after bias evaluation; capacity/latency thresholds; canary read-back and retrieval quality.

## 6. Provider and compatibility constraints

- Chat: IIT Qwen/Qwen3-8B, port 1034.
- Dense embeddings: IIT BAAI/bge-small-en-v1.5, port 1035, 384 dimensions, maximum batch 16 and documented 512 model-token service limit.
- Embedding contract: canonical domain names are `inputs`, `vectors`, `dimension`, restricted purpose and required `TokenUsage`; wire-level OpenAI-compatible fields remain adapter-only.
- Embedding transport: official OpenAI SDK over explicit hardened HTTPX; verified TLS, redirects disabled, ambient proxy use disabled, bounded uncompressed response handling and SDK retries disabled.
- Qdrant: supplied numeric vectors, named dense vector and full-text BM25 over `lexical_text`.
- Fusion: RRF after dense-unit hits are rolled up to canonical chunks.
- Never mix vectors from different model or preprocessing generations. A model/preprocessing change requires a new index generation and complete re-embedding.
- No live endpoint availability, Qdrant schema read-back, capacity, latency or retrieval-quality claim is made by offline CI.

## 7. Environment naming reconciliation

The earlier AMB-08 D05 owner selection defines the sole collection environment slug as `prod` (`CII_ENVIRONMENT=production` maps to `prod`). The active configuration and `.env.example` still contain local/development defaults such as `CII_ENVIRONMENT=local` and `CII_QDRANT_COLLECTION=cii_dev_v1`. This is an implementation/configuration drift, not a reason to create multiple hosted environments.

Do not silently change a live environment or collection name. Reconcile the application environment enum, local/test execution mode, single hosted `prod` deployment, collection-name validator and defaults in a separate reviewed change. Local unit tests remain isolated and use fake providers; no live collection operation is authorized.

## 8. Authority, validation and rollout

- ADR-0017 records owner decisions but does not make the v2.0.0 collection schema normative by itself.
- The sealed `architecture-design/v0.9.3/` baseline remains unchanged.
- The original v1.0.1 specification is preserved at `docs/archive/qdrant-dev-collection-spec.v1.0.1.md`; its original dev-only/E5 assumptions are historical.
- No collection creation, embedding generation, upsert, canary, migration, SEC ingestion, Supabase bucket operation or deployment is authorized by this register.
- The read-only Qdrant validator remains a legacy check; passing it is not M6 readiness.
- Before v2.0.0 approval: complete the payload schema, exact index/read-back contract, D06 evidence, model/index generation manifest, missing-key semantics and offline conformance tests.
- Before any live operation: obtain separate authorization, verify exact provider/API behaviour, and perform a reviewed, isolated canary without touching serving data.

## 9. Evidence status

- Owner decisions: recorded in ADR-0017 and this register.
- Offline adapter, contract, preflight and fake-store tests: 573 tests passed in GitHub Actions run 45513276249; Ruff passed; dependency audit found no known vulnerabilities; Gitleaks found no leaks.
- Live IIT availability, embedding generation, Qdrant server read-back, Supabase Storage adapter/provider behaviour, SEC ingestion, capacity/latency and retrieval quality remain unverified.
