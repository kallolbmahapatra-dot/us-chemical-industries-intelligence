# ADR-0005: PostgreSQL (Supabase) for Metadata and State; Content-Addressed Object Storage for Bytes

**Status:** Proposed (2026-11-23) · **Relates to:** ADR-0002 (baseline), master prompt §2, §5, §12 · **Decisions:** D-14, D-29, D-34

## Context

The baseline fixes PostgreSQL/Supabase as database and requires "object storage with a provider-neutral adapter", preferring an already available Supabase Storage or approved S3-compatible service, with local filesystem acceptable for development. Constraints found during validation:

* Supabase Free: 500 MB database per project; Free projects are paused after insufficient activity over a week **[C]**; the transaction-mode pooler does not support prepared statements, session mode and direct connections do **[C]**.
* Supabase Storage is S3-protocol compatible; S3 access keys bypass RLS and must stay server-side **[C]**. Free storage capacity and per-object upload limits must be verified for the chosen plan (D-14).
* SEC 10-K HTML documents with inline XBRL are large text files that compress well with gzip; Company Facts JSON size per issuer is measured at M1/M4 (A-17). Actual sizes are reported, not assumed.

## Decision

1. **PostgreSQL ≥ 15** (needed for `UNIQUE … NULLS NOT DISTINCT`; **[A-04]**) on Supabase in production; `postgres:16` container in development and CI.
2. All CII tables live in schema **`cii`**, which is not exposed through the Supabase Data API. RLS is enabled with no policies for `anon`/`authenticated`; CII connects with dedicated roles (`cii_app`, `cii_worker`, `cii_eval` — added in package 0.9.3 for evaluation writes, C-08 — and `cii_migrator`) over **session-mode or direct** connections (needed for advisory locks and prepared statements).
3. Access via **SQLAlchemy 2.x Core + psycopg 3**, migrations via **Alembic** with hand-written, reviewed SQL (E §6).
4. **Object storage port** `ObjectStore` (put/get/head/delete/iter) with two adapters:
   * `S3ObjectStore` (boto3) → Supabase Storage S3 endpoint in production (or any approved S3-compatible service; D-34);
   * `LocalObjectStore` → a mounted volume in development/tests.
5. **Content addressing:** every blob is stored at `blobs/sha256/{sha[0:2]}/{sha}{ext}` where `sha` is the SHA-256 of the **original, uncompressed** bytes and `ext` is `.gz` for gzip codec. Keys are never overwritten; identical bytes are stored once; `storage_location` rows map artifacts to keys (G §8).
6. **gzip** (mtime = 0) for text-like artifacts (HTML, JSON, JSONL, XML); `identity` for already-compressed types.
7. **Selective projection** to protect database size: only concepts referenced by the versioned concept-group list are projected into `financial_fact`; chunk **text is not stored in PostgreSQL** (it lives in chunk-set artifacts and in the Qdrant payload); SEC request logs and events have retention limits (E §7).
8. **Storage URI ≠ SEC URL**: `storage_uri` is generated as `{provider}://{bucket}/{object_key}`; SEC URLs are separate columns with a host CHECK constraint.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Store raw filings as `bytea` in PostgreSQL | Blows the database size limit; mixes archive and metadata responsibilities. |
| Path-based keys (`raw/{cik}/{accession}/{file}`) | Corrections (same name, new bytes) would overwrite or need revision suffixes; co-registrant filings make the CIK component ambiguous. Content addressing gives immutability and dedupe for free; lineage lives in PostgreSQL. |
| Another cloud object store (AWS S3, GCS) | New cloud dependency without justification while Supabase Storage is already part of the approved stack. Remains possible through the S3 adapter if the owner approves (D-34). |
| PostgreSQL ENUM types | Harder to evolve; TEXT + CHECK constraints chosen (conventions §3). |
| Supabase Python client for DB access | Goes through the Data API/PostgREST; CII needs transactions, advisory locks and a non-public schema. |

## Consequences

* Positive: reproducible, verifiable archive (hash = key); trivial dedupe; provider swap without schema change.
* Positive: database stays small enough for a constrained plan if projection rules are respected.
* Negative: browsing storage by filing requires a lineage query (provided as `v_filing_lineage`).
* Negative: if the Free plan is kept, inactivity pausing threatens demos (R-06) → keep-alive or paid plan (D-14).

## Baseline impact

Implements ADR-0002 (baseline, "Proposed baseline") and adds concrete storage keys, codecs, roles and schema placement. Requires approval of D-29 (data-model refinements) and D-34 (provider).

## Verification

* M1 preflight: PostgreSQL version ≥ 15, session-mode connection, advisory lock acquire/release, prepared statement round trip; object store put/head/get/delete on a test key; maximum object size accepted.
* Unit tests: key derivation is a pure function of SHA-256; put is idempotent; re-put of different bytes under the same key is impossible by construction.
* M5: database size report (`pg_total_relation_size` per table) recorded in the corpus report.
