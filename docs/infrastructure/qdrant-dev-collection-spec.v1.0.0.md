# Qdrant Development Collection Specification v1.0.0

**Status:** Proposed; owner review required before collection creation
**Date:** 23 November 2026
**Applies to:** CII development environment only
**Related decision:** ADR-0004 (D-39)
**Collection name:** `cii_dev_v1`

## 1. Purpose and boundaries

This specification proposes a reproducible Qdrant Cloud development collection for the CII MVP. It translates ADR-0004's selected retrieval components into a concrete collection and payload contract.

It does not authorize production use, collection creation, index creation, ingestion, deletion of the temporary smoke-test collection, or changes to Supabase, CardWise, `main`, or the sealed `architecture-design/v0.9.3/` package.

Qdrant remains a rebuildable retrieval index. Supabase PostgreSQL remains canonical for metadata and workflow state; Supabase Storage remains the retained location for immutable source filings and derived artifacts. A Qdrant payload is not the only retained copy of a filing or chunk.

## 2. Proposed collection configuration

| Setting | Proposed value | Rationale |
|---|---|---|
| Collection | `cii_dev_v1` | Matches the current local configuration default |
| Dense vector name | `dense` | Matches the current configuration and smoke-test vector name |
| Dense dimensions | `384` | Qdrant Cloud Inference model output for `intfloat/multilingual-e5-small` |
| Distance | `Cosine` | Matches the completed synthetic smoke test and embedding comparison convention |
| Dense model | `intfloat/multilingual-e5-small` | Selected by ADR-0004 |
| Lexical mode | `qdrant_fulltext_bm25` | Qdrant 1.20+ full-text payload index with BM25 scoring; not the `qdrant/bm25` sparse model |
| Lexical payload field | `lexical_text` | Explicit, versioned field containing the chunk's searchable text |
| Text tokenizer | `word` | Initial English financial/filing text baseline |
| Lowercase | `true` | Case-insensitive term matching |
| Phrase matching | `true` | Supports exact phrase conditions where needed |
| BM25 scoring | `bm25` | Required for ranked full-text search; introduced in Qdrant 1.20 |

The collection must be created with the named dense vector configuration. The full-text payload index must be created on `lexical_text` with BM25 scoring enabled. An index on a field named `text` alone does not satisfy this proposed contract.

The `lexical_text` name is a new CII contract proposed here; it is not claimed to be defined by the sealed architecture or the existing data model. The prior synthetic smoke test used a temporary `text` payload field and therefore does not validate this proposed field name or its production index configuration.

## 3. Payload contract

Each point represents one versioned document chunk. The payload must include the following fields:

| Field | Type | Required | Purpose / index |
|---|---|---:|---|
| `lexical_text` | string | yes | Chunk text searched by full-text BM25; text index with scoring |
| `chunk_id` | string | yes | Stable CII chunk identifier; keyword index |
| `issuer_id` | string | yes | Canonical issuer UUID; keyword index |
| `cik` | string | yes | Zero-padded 10-character SEC CIK; keyword index |
| `accession_number` | string | yes | Filing accession identifier; keyword index |
| `form` | string | yes | Filing form, e.g. 10-K / 10-Q; keyword index |
| `filing_date` | RFC 3339 datetime | yes | SEC filing date represented as a UTC datetime; datetime index |
| `report_period_end` | RFC 3339 datetime or null | no | Report period end; datetime index when present |
| `section` | string | yes | Filing section/item label; keyword index |
| `artifact_id` | string | yes | Canonical source-artifact UUID; keyword index |
| `source_sha256` | string | yes | Hash of the retained source artifact or derived artifact specified by the chunk manifest |
| `source_url` | string | yes | Canonical SEC filing/document URL used for citation |
| `locator` | object | yes | Page, section, item, anchor or character offsets needed to resolve the chunk |
| `text_hash` | string | yes | SHA-256 of the exact normalized chunk text |
| `parser_version` | string | yes | Parser version used to produce the text |
| `chunker_version` | string | yes | Chunking version used to produce the chunk |
| `embedding_model` | string | yes | Exact dense model identifier |
| `payload_schema_version` | string | yes | This specification's payload contract version, `1.0.0` |
| `document_status` | string | yes | Controlled lifecycle state; only approved/indexable states are searchable |

The payload is a retrieval projection, not a replacement for the canonical relational records. Avoid duplicating unnecessary filing bodies, raw SEC responses, secrets, or unrelated issuer information in Qdrant.

### 3.1 Point identity

Qdrant point IDs must be UUIDs or unsigned integers. The canonical `chunk_id` remains a string in the payload and PostgreSQL. Before implementation, the ingestion design must select and test one deterministic mapping from canonical chunk identity to a Qdrant UUID. The mapping must be stable across retries and rebuilds, and must not depend on Python's process-randomized hash function.

Do not use a newly generated random point ID for every retry; that would create duplicate points for the same canonical chunk.

## 4. Payload indexes

Create payload indexes before bulk point ingestion where practical:

- Keyword: `chunk_id`, `issuer_id`, `cik`, `accession_number`, `form`, `section`, `artifact_id`, `parser_version`, `chunker_version`, `embedding_model`, `payload_schema_version`, `document_status`.
- Datetime: `filing_date`, and `report_period_end` if the selected client/API supports the chosen nullable-field behavior.
- Full text: `lexical_text`, with word tokenization, lowercase normalization, phrase matching and BM25 scoring.

The exact accepted JSON shape for the BM25 scoring option and the nullable datetime index must be confirmed against the live Qdrant 1.20.2 cluster before applying setup. A successful HTTP response alone is insufficient: read back collection configuration and payload schema and assert every required field/index.

## 5. E5 embedding input contract

The model card for `intfloat/multilingual-e5-small` specifies `passage: ` for indexed passages and `query: ` for retrieval queries. Qdrant Cloud Inference documentation states that it applies automatic query/passage prefixes for models that require them. Because incorrect prefix handling can silently degrade retrieval, implementation must run a bounded canary against the actual CII cluster before indexing any SEC corpus:

1. Embed a small fixed set of synthetic passages and queries using the selected Cloud Inference path.
2. Confirm the provider/client path applies the expected passage/query treatment; do not add prefixes manually unless the tested path requires caller-supplied prefixes.
3. Record model ID, client version, timestamp, request outcome, vector dimensions and a non-secret canary result.
4. Verify that stored and query vectors both use the configured 384-dimensional named vector.
5. Do not treat the previous single-point smoke test as proof of E5 prefix correctness or retrieval quality.

The model's documented 512-token input limit is a hard chunking constraint to validate. Chunking must leave room for any model-side prefix/tokenization behavior. The final chunk size and overlap remain an M6 evaluation decision, not fixed by this collection specification.

## 6. Retrieval and filtering contract

- Dense retrieval uses named vector `dense` and the selected E5 model.
- Lexical retrieval uses a Qdrant text query against indexed field `lexical_text`, with BM25 scoring enabled.
- Metadata filters must be applied using the payload fields above, especially CIK, form, filing date, section and document status.
- Hybrid dense + lexical candidate retrieval may be fused using RRF as a candidate strategy under ADR-0004. Candidate limits, fusion behavior and score handling require measured evaluation.
- Do not add a reranker in this setup slice.
- Never infer answer evidence solely from a score. Returned chunks must resolve through their canonical IDs to retained artifacts and SEC filing locators.

## 7. Capacity and operating constraints

The observed development cluster is a single-node free-tier cluster with bounded RAM, disk and CPU. This specification intentionally does not prescribe HNSW tuning, quantization, replication, shard count, write consistency, or ingestion batch sizes without workload measurements.

Before any corpus ingestion, record:
- current cluster/server version and resource limits;
- collection vector and payload-index configuration;
- collection point count and estimated storage after a small synthetic canary;
- request latency and inference token usage;
- behavior under bounded rate-limit and timeout tests.

Keep the first setup and validation dataset synthetic. Do not send non-public or sensitive data to provider-managed inference until data-processing region, retention and terms are confirmed for that data class.

## 8. Required acceptance checks before collection creation or ingestion

- [ ] Owner approves this versioned specification.
- [ ] Qdrant Cloud server version is confirmed as 1.20.x or later.
- [ ] Exact create-collection request for named vector `dense`, 384 dimensions and Cosine is reviewed.
- [ ] Exact `lexical_text` full-text index request with BM25 scoring is reviewed and validated against Qdrant 1.20.2.
- [ ] Required keyword and datetime payload indexes are enumerated and validated.
- [ ] Stable canonical chunk ID → Qdrant point UUID mapping is implemented and tested.
- [ ] Payload round-trip test proves every required provenance field is retained.
- [ ] E5 query/passage prefix canary passes on the actual cluster/client path.
- [ ] Read-back preflight recognizes the approved collection schema and reports missing required indexes as warnings/failures rather than false passes.
- [ ] A synthetic insert, dense query, BM25 text query and metadata-filter query all return the expected canary point.
- [ ] Cleanup of only the dedicated canary collection is reviewed and explicitly authorized.
- [ ] No SEC corpus ingestion begins until the collection contract and source-provenance path are accepted.

## 9. Explicitly deferred

- Production cluster sizing, HA, backup/restore and disaster recovery.
- Final chunk size, overlap and section-specific chunking.
- Hybrid candidate counts, RRF parameters and evaluation thresholds.
- Reranking.
- Sparse-vector BM25 or SPLADE.
- Full payload schema evolution and migration tooling beyond this initial version.
- Automated collection creation/deletion in application preflight.

## 10. References

- Qdrant full-text indexing and BM25 scoring: https://qdrant.tech/documentation/manage-data/indexing/
- Qdrant full-text search: https://qdrant.tech/documentation/search/text-search/full-text-search/
- Qdrant hybrid and multi-stage queries: https://qdrant.tech/documentation/hybrid-queries/
- Qdrant Cloud Inference model catalogue and query/passage prefix behavior: https://qdrant.tech/documentation/embeddings/qdrant-cloud-inference/
- Multilingual E5 Small model card: https://huggingface.co/intfloat/multilingual-e5-small
