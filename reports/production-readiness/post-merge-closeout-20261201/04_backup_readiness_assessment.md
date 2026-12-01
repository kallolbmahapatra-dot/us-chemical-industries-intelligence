# 04. Current production backup readiness

**Status: NOT READY.** No backup of the current revision exists, and none can be taken without owner approval. The
procedure itself is rehearsed and ready (06).

## Live production facts (VERIFIED, read-only, 2026-12-01 22:15Z)

Method: Supabase Management API `GET /v1/projects`, `GET /v1/projects/{ref}/database/backups`, and
`POST /v1/projects/{ref}/database/query/read-only`. That endpoint returned `current_user = supabase_read_only_user`
and `transaction_read_only = on`. Only catalog queries and `count(*)` ran; no row contents were read. Outputs are in
`evidence/production_readonly/`.

| Fact | Value | Previously documented | Changed? |
|---|---|---|---|
| Project | `cii-production` (`pkysnwtvyhkrfmlwdxoc`), ap-southeast-1, `ACTIVE_HEALTHY` | same | no |
| PostgreSQL | `17.12` (`17.12.0.002`) on aarch64 | 17.12 | no |
| Migration revision | **`0018`** (one row in `cii_meta.alembic_version`) | 0018 | no |
| 0019 function | **absent** (`to_regprocedure(...) IS NULL`) | not applied | no |
| `pg_database_size` | **449,640,115 bytes** (`pg_size_pretty` 429 MB) | 449,640,115 | **byte-identical**: no growth since the 2026-12-01 baseline |
| Quota | Free plan, 500 MB. `pg_database_size` is 449.6 MB in decimal units (89.9%); Supabase's own quota meter may count differently | ~90% | no |
| Managed backups | `backups: []`, `pitr_enabled: false` (`walg_enabled: true` is reported but lists no backup) | none, no PITR | no |
| Tables | 46 in `cii` and `cii_meta`; **516,832 rows**; 428.8 MB total relation size | – | grown 4.7× since the 0017 export (110,033 rows) |
| Largest | `financial_fact` 328,285 rows / 333.8 MB; `document_chunk` 32,367 / 33.7 MB; `filing` 27,981 / 15.8 MB | – | – |
| Visitor history | `chat_session` 98, `query_run` 128, `query_step` 904, `answer_evidence` 939 rows; `evaluation_result` 0, `model_usage_ledger` 0 | – | – |
| Ownership and RLS | every table owned by `cii_migrator`; `FORCE ROW LEVEL SECURITY` on none | – | – |
| Read-only role | `supabase_read_only_user`: `BYPASSRLS` and `pg_read_all_data`, so an export sees every row, including evaluation rows hidden from `cii_worker` | – | – |

**Schema equivalence (VERIFIED).** The production catalog fingerprint has 1,527 objects: every column, constraint,
index, RLS policy, function (with owner, ACL and source MD5), trigger, view, sequence, schema ACL and CII role. It is
**identical**, object for object, to a disposable PostgreSQL 17.12 database built from the repository's migrations
0001–0018 (`evidence/rehearsals/rehearsal_0019_pg17.json`, step 2). This proves two things:
- production has no schema drift from the migrations;
- the logical backup's restore method (data files plus schema from migrations at the same revision) rebuilds
  production's exact schema, including roles' grants, RLS policies and SECURITY DEFINER functions.

## Readiness against the required properties

| Required | Status | Evidence |
|---|---|---|
| Exact database and source revision | ready: `postgres` on `pkysnwtvyhkrfmlwdxoc`, revision 0018 (re-check immediately before) | above |
| Mechanism | ready: `tools/supabase_logical_backup.py export` (SHA-256 `e07f8ab4…`), unchanged since 2026-11-29 | 05 |
| Read-only role | yes: `supabase_read_only_user`, `transaction_read_only = on`, no write path in the tool | tool source, 2026-11-29 manifests |
| Destination | **owner decision** | 05 §2 |
| Encryption and access | **owner decision** (the tool writes plain gzip) | 05 §3 |
| Capacity | about 50 MB compressed (estimate; 40–75 MB range) plus a 10–20× larger restored database | 05 §4 |
| Checksums and manifest | ready: per-file SHA-256 plus server-side count and content checksum per table; manifest `cii-logical-backup/1`; independent recomputation scripted | rehearsal (06) |
| Restore procedure | ready and rehearsed on PostgreSQL 17.12, 11/11 checks | 06 |
| PostgreSQL compatibility | export is version-independent JSON lines; restore rehearsed on 17.12, earlier restores on 16.15 | 06 |
| Retention and access policy | **owner decision** (ADR-0020 conflict) | 03, 05 §6 |

## Capacity (database quota)

At 449.6 MB of 500 MB, production has about 50 MB of headroom by `pg_database_size`. A retention apply would free
little: visitor history is under 1 MB in total. Further ingestion, or any index or table rewrite, could exhaust the
Free quota. An export is read-only and does not change the database size. **Owner decision** (unchanged F-11):
capacity plan before more ingestion.
