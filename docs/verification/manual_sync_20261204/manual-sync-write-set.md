# Manual production data sync: write set (4 December 2026)

## 1. Actual writes of this operation

**None.** The operation stopped at the authorization gate. The snapshots at 13:46:20 and 14:08:48 UTC show delta +0 for every table in schema `cii` (`compare_preflight_to_closing.md`). No Storage object, Qdrant point, job or configuration was written, and no workflow was dispatched.

Read-only access used:

| Channel | Access |
|---|---|
| Supabase Management API `POST /v1/projects/{ref}/database/query/read-only` | `SELECT` only: two snapshots (`tools/availability_refresh_evidence.py snapshot`) and the queries in `preflight_readonly_queries_20261204T1350Z.jsonl` |
| Supabase Management API `GET /v1/projects` | project status |
| Render API `GET /v1/services`, `GET …/deploys` | service and deploy metadata; **environment values were not read** |
| GitHub REST API (`gh api`, GET) | workflow state, run list, run and job metadata, job log of run 47344067866 |

## 2. Declared write set of the approved path (had it been authorized)

Source: `cii/cli/daily_monitor.py` `WRITE_SET` / `NOT_WRITTEN`, and the resource table in `docs/operations/daily_sec_monitoring.md`. Role: `cii_worker` (no DDL, no `TRUNCATE`, no migrations).

| Resource | Operation | Condition |
|---|---|---|
| `sec_request_log` | insert | every SEC request |
| `issuer`, `issuer_alias`, ticker and SIC observations | upsert / touch | every issuer |
| `filing`, `filing_issuer` | upsert | filings in the submissions |
| `filing_header_filer` | replace for one filing | first archive resolution |
| `issuer_eligibility_decision` | insert | only when the outcome changes |
| `availability_run` | insert (append-only) | every issuer checked with a fresh SEC 200 |
| `ingestion_event` | insert | every run |
| `source_artifact`, `storage_location`, bucket `cii-artifacts` | insert, conditional PUT | new content only |
| `financial_fact` | insert / refresh; conflicts marked, never overwritten | undelivered snapshot, or new filings registered |
| `ingestion_job` | 1 lock row; `filing_ingest` / `index_build` on need | every run / new latest 10-K |
| `document_section`, `document_chunk`, `chunker_config` (insert if missing) | upsert | `filing_ingest` only |
| `dense_unit_plan`, `dense_unit`, `chunk_index_entry` | upsert / replace a chunk's units | `index_build` only |
| Qdrant `cii_prod_c2_v1_e2` | point upserts | `index_build` only, behind `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` |

**Never written:** schema, configuration, `index_manifest`, corpus, session, query, calculation and evaluation tables; no index creation, rebuild or activation; no other collection; no deletes beyond the replace-in-place steps above; other requesters' jobs.

**Expected magnitude for a forced full run at about 14:00 UTC**, which was not run: about 106 `availability_run`, about 212 `sec_request_log`, about 424 `ingestion_event`, +1 `ingestion_job`. Facts would change only for issuers with filings registered after 11:18 UTC. Ingestion and indexing would run only if a new latest original 10-K had appeared. These figures are an estimate from run:4, not a measurement.

The write set was **not broader than expected**. The gate stopped on the instruction conflict and the force flag, not on the write set.
