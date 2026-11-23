# Qdrant Development Collection Specification v1.0.1

**Status:** Owner-approved design; implementation and live schema validation pending
**Date:** 23 November 2026
**Applies to:** CII development environment only
**Related decision:** ADR-0004 (D-39)
**Supersedes:** Proposed v1.0.0 for implementation detail; v1.0.0 is retained unchanged for audit history
**Collection name:** `cii_dev_v1`

## 1. Purpose and boundaries

This specification defines the development collection and payload contract for the CII MVP. It translates ADR-0004's selected retrieval components into an explicit setup and validation contract.

It does not authorize production use, production ingestion, deletion of the temporary smoke-test collection, database migrations, changes to CardWise, changes to `main`, or modification of the sealed `architecture-design/v0.9.3/` package. The owner approved the design direction; the live collection must still be created only in a separately confirmed setup step after the exact requests and preflight behavior are reviewed.

Qdrant is a rebuildable retrieval index. Supabase PostgreSQL remains canonical for metadata and workflow state; Supabase Storage retains immutable original filings and derived artifacts. A Qdrant payload is not the only retained copy of a filing or chunk.

## 2. Collection configuration

| Setting | Required value |
|---|---|
| Collection | `cii_dev_v1` |
| Dense vector name | `dense` |
| Dense dimensions | `384` |
| Distance | `Cosine` |
| Dense model | `intfloat/multilingual-e5-small` |
| Lexical mode | `qdrant_fulltext_bm25` |
| Lexical payload field | `lexical_text` |
| Full-text tokenizer | `word` |
| Lowercase normalization | `true` |
| Phrase matching | `true` |
| BM25 scoring | `scoring: { type: bm25 }` |

Qdrant 1.20.0 or later is required for BM25 scoring on a full-text payload index. The observed development cluster was Qdrant 1.20.2; the server version must be read again at setup time.

The collection must have the named dense vector `dense`, size 384 and Cosine distance. The `lexical_text` payload index must have data type `text` and the text-index parameters above, including BM25 scoring. An index on `text` alone, or a full-text index without BM25 scoring, does not satisfy the contract.

The `lexical_text` field is a CII-specific contract introduced by this specification. It is not represented as a field already defined in the sealed architecture or the pre-existing data model.

## 3. Payload contract

Each point represents one versioned document chunk. Required fields:

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `lexical_text` | string | yes | Searchable normalized chunk text used by full-text BM25 |
| `chunk_id` | string | yes | Stable canonical CII chunk identifier; keyword index |
| `issuer_id` | UUID string | yes | Canonical issuer UUID; keyword index only if issuer-ID filtering is used |
| `cik` | string | yes | Zero-padded 10-character SEC CIK; keyword index |
| `accession_number` | string | yes | SEC accession identifier; keyword index |
| `form` | string | yes | Filing form; keyword index |
| `filing_date` | RFC 3339 UTC datetime | yes | SEC filing date represented at UTC midnight; datetime index |
| `report_period_end` | RFC 3339 UTC datetime or null | no | Report period end; optional datetime index |
| `section` | string | yes | Filing section/item label; keyword index |
| `artifact_id` | UUID string | yes | Canonical source-artifact identifier; keyword index only if direct artifact filtering is used |
| `source_sha256` | 64-character lowercase hex | yes | SHA-256 of the original SEC source bytes, not the parsed text |
| `text_hash` | 64-character lowercase hex | yes | SHA-256 of the exact normalized chunk text stored in `lexical_text` |
| `source_url` | absolute HTTPS URL | yes | Canonical SEC filing/document URL used for citation |
| `locator` | object | yes | Versioned locator object defined below |
| `parser_version` | string | yes | Parser version producing the normalized text |
| `chunker_version` | string | yes | Chunking version producing the chunk |
| `embedding_model` | string | yes | Exact dense embedding model identifier |
| `payload_schema_version` | string | yes | Contract version, `1.0.1` |
| `document_status` | string | yes | Controlled state; only `indexable` is eligible for retrieval |

### 3.1 Hash and artifact semantics

- `source_sha256` always hashes the original SEC bytes downloaded for the filing/document.
- `artifact_id` identifies the exact canonical source artifact record used by the parser.
- `text_hash` hashes the exact UTF-8 normalized chunk text placed in `lexical_text`.
- Parsed text and chunks remain reproducible derived artifacts. If a parser/chunker changes, create a new derived artifact/chunk version; do not silently overwrite provenance.

This keeps original-source integrity distinct from derived-text integrity.

### 3.2 Locator object

The locator object uses this versioned shape:

```json
{
  "locator_version": "1",
  "section": "Item 1A",
  "page": null,
  "anchor": "item1a",
  "char_start": 1200,
  "char_end": 2480
}
```

Rules:
- `locator_version` is required and currently `1`.
- `section` is required and must agree with the top-level `section`.
- `page` is a positive integer or null when the source format has no reliable page number.
- `anchor` is a source-document anchor or null when unavailable.
- `char_start` and `char_end` are zero-based offsets into the exact normalized parent artifact; start is inclusive and end is exclusive.
- Character offsets must be integers with `0 <= char_start < char_end`.
- Do not invent page numbers or anchors. Null is preferable to unsupported precision.

### 3.3 Document status lifecycle

Allowed values:
- `staged`: stored but not approved for retrieval.
- `indexable`: artifact and chunk validation passed; eligible for retrieval.
- `superseded`: replaced by a newer accepted source/artifact version; excluded from default retrieval.
- `quarantined`: failed validation or requires review; excluded from retrieval.

Only `indexable` points may be returned as answer evidence. The query layer must apply a `document_status = indexable` filter. Status transitions must be driven by the canonical ingestion workflow, not by LLM output.

## 4. Point identity

Qdrant point IDs must be UUIDs or unsigned integers. The canonical `chunk_id` remains a string in PostgreSQL and the Qdrant payload.

Use deterministic UUIDv5 mapping:
- Namespace UUID: a fixed CII namespace constant committed in the application and recorded in the index manifest before the first write.
- Name: the exact canonical `chunk_id` UTF-8 string.
- Algorithm: UUIDv5(namespace, chunk_id).

The namespace constant must never change for this mapping version. A future mapping change requires a new point-ID mapping version and controlled rebuild. Do not use Python's process-randomized `hash()` or generate a random point ID on retry. Retries and rebuilds must map the same canonical chunk to the same Qdrant point ID.

## 5. Payload indexes

Create indexes before bulk point ingestion. The minimum filter index set is deliberately limited to fields used by the initial retrieval filters:

| Field | Required type | Requirement |
|---|---|---|
| `chunk_id` | keyword | required | Canonical chunk lookup and idempotent point reconciliation |
| `cik` | keyword | required |
| `accession_number` | keyword | required |
| `form` | keyword | required |
| `section` | keyword | required |
| `document_status` | keyword | required |
| `filing_date` | datetime | required |
| `lexical_text` | text | required, with tokenizer/lowercase/phrase/BM25 parameters from §2 |

Optional indexes:
- `report_period_end`: datetime, only if the first query/filter implementation uses it.
- `issuer_id` and `artifact_id`: keyword, only if query plans use these fields as direct Qdrant filters.
- Other metadata fields: do not index until a documented query/filter use case justifies the memory and disk cost.

Preflight must validate the required index names and types. For `lexical_text`, it must validate all configured text-index parameters and BM25 scoring, not just the existence of a text index. It must also validate the dense vector dimension and distance. Missing required indexes or incorrect required parameters are failures; missing optional indexes are warnings.

The exact response shape returned by the live Qdrant 1.20.2 collection-info endpoint must be captured in a synthetic test before the preflight is treated as live-schema verified.

## 6. E5 Cloud Inference input contract

The selected model is `intfloat/multilingual-e5-small`, with 384 dimensions and a documented 512-token input limit.

Qdrant Cloud Inference documentation states that supported E5 models receive automatic `passage: ` prefixes on upsert and `query: ` prefixes on search. Therefore:
- Do not manually add prefixes when using the supported Qdrant Cloud Inference Document/text path.
- Keep the canary test to confirm the actual cluster and client path uses this behavior.
- If using a different embedding path, prefix handling must be explicitly specified and tested; never assume the Cloud Inference behavior applies to a local or third-party model client.

Before corpus ingestion:
1. Use a fixed, small synthetic set of passages and queries.
2. Confirm the chosen upsert and query paths use the expected model and automatic prefix behavior.
3. Record model ID, client/API path, timestamp, request outcome, dimensions and a non-secret canary result.
4. Verify both stored and query vectors use the named 384-dimensional vector.
5. Verify no caller-side duplicate prefix is introduced.

The 512-token input limit is a hard constraint. Chunking must leave room for tokenizer and prefix behavior. Final chunk size and overlap remain an M6 evaluation decision.

## 7. Retrieval and filtering contract

- Dense retrieval uses named vector `dense`.
- Lexical retrieval uses a Qdrant text query against `lexical_text`, with BM25 scoring enabled.
- Apply metadata filters for CIK, form, filing date, section and `document_status = indexable`; accession filtering is available for filing-specific requests.
- Dense + lexical candidates may be fused using RRF as a candidate strategy under ADR-0004. Candidate limits, fusion behavior and score handling require evaluation.
- Do not add a reranker in this setup slice.
- Scores are ranking signals, not evidence. Every returned chunk must resolve through canonical IDs to retained artifacts and SEC filing locators.

## 8. Capacity and data handling

The observed development cluster is a single-node free-tier cluster with bounded RAM, disk and CPU. Do not prescribe HNSW tuning, quantization, replication, shard count, consistency or ingestion batch sizes without measurements.

Before any SEC corpus ingestion, record:
- cluster/server version and resource limits;
- collection vector and payload-index configuration;
- point count and estimated storage after the synthetic canary;
- request latency and inference token usage;
- bounded rate-limit, timeout and retry behavior.

BM25 scoring stores document-length and term-frequency statistics and therefore consumes additional memory and disk. Start with the minimum index set in §5. Keep initial setup and canary content synthetic. Do not send non-public or sensitive data to provider-managed inference until data-processing region, retention and terms are confirmed for that data class.

## 9. Acceptance gates

- [x] Owner approves the collection design direction.
- [ ] Qdrant Cloud server version is confirmed at setup time as 1.20.x or later.
- [ ] Exact create-collection request for named vector `dense`, 384 dimensions and Cosine is reviewed.
- [ ] Exact `lexical_text` full-text index request with BM25 scoring is reviewed and validated against the live cluster.
- [ ] Required keyword and datetime indexes are created and read back with correct types.
- [ ] Deterministic UUIDv5 chunk-to-point mapping and fixed namespace are implemented and tested.
- [ ] Payload round-trip test proves all required provenance and locator fields are retained.
- [ ] E5 automatic prefix canary passes on the actual cluster/client path.
- [ ] Read-only preflight validates dense dimension/distance, BM25, tokenizer, lowercase, phrase matching and required metadata indexes.
- [ ] Synthetic insert, dense query, BM25 query and metadata-filter query return the expected canary point.
- [ ] Cleanup of only the dedicated canary collection is separately reviewed and explicitly authorized.
- [ ] No SEC corpus ingestion begins until collection and source-provenance acceptance gates pass.

## 10. Deferred

- Production cluster sizing, HA, backup/restore and disaster recovery.
- Final chunk size, overlap and section-specific chunking.
- Hybrid candidate counts, RRF parameters and evaluation thresholds.
- Reranking.
- Sparse-vector BM25 or SPLADE.
- Full payload schema evolution and migration tooling.
- Automated collection creation/deletion in application preflight.

## 11. References

- Qdrant indexing and BM25 scoring: https://qdrant.tech/documentation/manage-data/indexing/
- Qdrant full-text search: https://qdrant.tech/documentation/search/text-search/full-text-search/
- Qdrant hybrid queries: https://qdrant.tech/documentation/hybrid-queries/
- Qdrant Cloud Inference and automatic query/passage prefixes: https://qdrant.tech/documentation/embeddings/qdrant-cloud-inference/
- Qdrant Cloud Inference E5 prefix implementation confirmation (29 September 2026): https://github.com/qdrant/qdrant/issues/9024
- Multilingual E5 Small model card: https://huggingface.co/intfloat/multilingual-e5-small
