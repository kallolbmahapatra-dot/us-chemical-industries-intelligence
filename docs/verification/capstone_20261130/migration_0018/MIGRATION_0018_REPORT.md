# Migration 0018 — production evidence (capstone, 2026-11-30)

**Migration:** `0018_reference_location_codes_foreign` — additive reference data for `cii.ref_edgar_location_code`
(Canadian province and foreign country codes of the SEC EDGAR state/country table), so a foreign-incorporated
issuer resolves to `us_domiciled = false` instead of `NULL` (G §4.6, D-08).
**Authority:** ADR-0019 (owner authorization of 2026-11-30), operation "migration 0018, insert-only, 253 codes".
**Target:** Supabase project `cii-production` (Free plan), at revision `0017` before the apply.

## Preconditions met before any write

| Gate | Evidence |
|---|---|
| Verified free logical backup of production at 0017 | `../backup/backup_prod_pre0018_manifest.json` — 46 tables, `consistent_snapshot: true` (all-table checksums equal at start and end of the export), 215 read-only requests |
| Disposable restore of that backup | `../backup/restore_verification_pre0018.json` — 46/46 tables restored with per-table checksums equal, restored revision 0017, 8.0 s, into a disposable local PostgreSQL 16 (never into production) |
| Insert-only payload, guarded | `apply_0018_production.sql` (SHA-256 `b0dcb1723fc873e19981c534d8b7ae5edcae19529200d557d35aaee7aca1ccac`): one transaction; a guard refuses unless the database is at exactly `0017` and no row of the 2026-11-28 snapshot exists; `SET LOCAL ROLE cii_migrator`; reference rows by `INSERT … ON CONFLICT (code) DO NOTHING` (no `DELETE`, no DDL); the only `UPDATE` is the Alembic version row (`0017` → `0018`, conditional on `0017`) |
| Dry run | the pre-checks (revision, code counts, MD5 of the existing rows, database size) run first through the read-only endpoint (role `supabase_read_only_user`) without sending the payload |

## Apply and result (`production_apply_evidence.json`)

| | Before | After |
|---|---|---|
| Alembic revision | 0017 | **0018** |
| Location codes | 56 | **309** (+253, all from snapshot 2026-11-28) |
| Foreign codes | 0 | 253 (spot check: `L2` → `IRELAND`, `IE`) |
| MD5 of the 56 pre-existing rows | `ce1d2ab6…5c20` | `ce1d2ab6…5c20` (unchanged) |
| Database size | 106.7 MB | 106.7 MB (+65 KB) |

Apply: one HTTP 201 from the Management API write endpoint, 1.99 s, 2026-11-29 23:23 UTC. Pre- and post-checks
through the read-only endpoint. No other table was touched; existing codes were never changed.

## Not done

Migration 0014 was not re-run (production was already at 0017). No schema change, no deletion, no change to the
sealed SQL under `architecture-design/v0.9.3/`.
