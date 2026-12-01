# 06. Restore verification

**Status: NOT PERFORMED for any production backup.** No revision-0018 export has been approved, so none exists to
restore. No backup is described here as restore-verified. The two 2026-11-29 exports were restore-checked once each,
into PostgreSQL 16.15, at the time (03). They are now unlocated, so they cannot be re-checked.

## What was done instead: the full procedure on disposable PostgreSQL 17.12 (VERIFIED, 11/11)

`scripts/rehearse_backup_restore_pg17.py` → `evidence/rehearsals/rehearsal_backup_restore_pg17.json` (repository at
`3b8d7f4c`).

- **Server:** `postgres:17.12-alpine`, digest `sha256:f9cf3e1f…d07d73`, the same image the CI PostgreSQL 17 job used.
  Loopback only.
- **Source:** a disposable database at revision 0018, built by the repository's migrations, with synthetic visitor
  and evaluation rows. No production data was used.
- **Tool:** `tools/supabase_logical_backup.py`, **unchanged**. Only the transport was replaced: each query runs in a
  `READ ONLY` transaction as a local role with `supabase_read_only_user`'s attributes (`BYPASSRLS` +
  `pg_read_all_data`).

| # | Check | Result |
|---|---|---|
| 1 | source at 0018 | pass |
| 2 | export `ok: true`, `consistent_snapshot: true` | pass |
| 3 | export ran as the read-only BYPASSRLS role, `read_only = on` | pass |
| 4 | manifest records revision 0018 and PostgreSQL 17 | pass |
| 5 | all 46 tables exported | pass |
| 6 | independently recomputed SHA-256 and size match the manifest for every file | pass |
| 7 | every gzip decompresses and holds exactly `server_count` rows | pass |
| 8 | `verify-restore --disposable-target` into a second migration-built 0018 database: 46/46 tables match (count + content checksum); revision matches | pass |
| 9 | restored data equals source data, table by table | pass |
| 10 | **restored catalog equals production's 1,527-object catalog**: schemas, tables, columns, constraints, indexes, RLS policies, functions with owner and ACL, triggers, views, roles | pass |
| 11 | Alembic reports the restored revision as 0018; the next revision is 0019 | pass |

Also on 17.12: `tests/integration/test_supabase_logical_backup.py` passed (part of the 47 integration tests in 07).

## Procedure for the approved export (unchanged from the rehearsal)

1. Start `postgres:17.12-alpine` on loopback, with no production network path.
2. Create roles `cii_migrator`, `cii_worker`, `cii_app` and `cii_eval` (LOGIN, no superuser, no BYPASSRLS), plus an
   admin role modelled on Supabase `postgres` (NOSUPERUSER, BYPASSRLS, member of the four). Create the database, and
   grant CREATE on it to `cii_migrator`.
3. As the admin role: `SET ROLE cii_migrator`, then `cii.platform.migrations.upgrade(conn, "<manifest revision>")`.
4. `python tools/supabase_logical_backup.py verify-restore --backup <DIR> --database-url postgresql://postgres@127.0.0.1:<port>/<db> --disposable-target`.
   Accept only on `"ok": true`, `tables_matching = tables = 46` and `mismatches: []`.
5. Run `scripts/catalog_fingerprint.sql` on the restored database and on production (read-only). The sets must be
   equal.
6. Per-table counts must equal the manifest's `server_count`. `SELECT version_num FROM cii_meta.alembic_version`
   must equal the manifest. Report every restore error: `verify-restore` runs in one transaction and raises on any
   insert error, so no error can be suppressed.
7. Drop the database and stop the container. Nothing is connected to production.

`verify-restore` needs a superuser on the target, because it sets `session_replication_role = replica`. That is a
property of the disposable target only.
