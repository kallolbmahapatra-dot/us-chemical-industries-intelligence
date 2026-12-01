# Addendum (2026-12-01) to the final engineering stabilization report

The merged report `reports/production-readiness/final-engineering-stabilization-report.md` (PR #47, merge commit
`3b8d7f4c`) is **unchanged**. This addendum records new, independently verified evidence that corrects or completes
parts of it. Evidence is in this folder.

| Report item | What it said | New evidence | Effect |
|---|---|---|---|
| F-03 / CI | PG17 job added (#44); success on the PR | Post-merge `push` run 46738957997 on `3b8d7f4c`: 5/5 success. The PG17 job ran **PostgreSQL 17.12** (production's minor), 6019 passed, 0 skipped. Push runs for #44, #45 and #46 all succeeded; none was cancelled (01) | confirms; closed |
| F-08 | No backup of current state; production 0018 at 449.6 MB | Re-verified read-only: still 0018, still exactly 449,640,115 bytes, `backups: []`, `pitr_enabled: false`. Rows: 516,832 now vs 110,033 in the 0017 export (04). A backup plan and approval request are prepared (05); the restore procedure is rehearsed on PG17.12 (06) | unchanged P0; now ready for approval |
| F-09 | Exports pass 3 days at 2026-12-02 21:01 / 23:12 UTC; location and retention not recorded | Location DOCUMENTED from a read-only transcript scan: the scratchpad of the creating session's ephemeral container (`…/a1e28186-…/scratchpad/backup_prod_0017`, `…/backup_prod_pre0018`), plus five restored PG16 databases there. Not in GitHub (VERIFIED). Now unlocated. Strict upper bounds: **21:09:13Z** for 0017 (per-table stability only) and **23:12:43Z** for pre-0018 (consistent snapshot) (03) | refined; still P0 |
| (manifest checksum, quoted in the closeout brief) | "Manifest SHA-256 `70011ceff3e80e2780b49a6fc67bc18797f3436a`" | That value is the **git blob ID** of the committed manifest (`git hash-object`). SHA-256 of the committed (reduced) manifest: `77359126…87e0`. SHA-256 of the raw tool manifest: `9c96cdef…2487` (DOCUMENTED) (03) | corrected |
| §11 readiness, backup restores | restores "46/46 into a disposable local PostgreSQL" | The target was PostgreSQL **16.15** (DOCUMENTED). The restore path on **17.12** is now rehearsed, 11/11, and the restored catalog equals production's (06) | completed |
| Migration 0019 readiness | rehearsal on a disposable restored copy pending | Rehearsed 47/47 on 17.12, built to production's **exact** 0018 catalog (1,527 objects, VERIFIED equal), using a guarded production payload and a non-superuser admin role like Supabase `postgres`. Production pre-checks all pass (07) | advanced: production apply awaits approval |
| F-10 | worker URL on web service | Still present (Render env names, 22:22Z) (08) | unchanged |
| F-11 | 449.6 MB / 500 MB | Byte-identical; no growth (04) | unchanged |
| DATA_RETENTION §5 "queued `retention_gc` rows not checked" | not checked | `cii.ingestion_job` has **0 rows** (read-only, 22:38:56Z) (09) | resolved as of that time |
| Operator CLI environment | "no such environment has been identified or tested yet" | The CLI path is validated on disposable PG17.12 over verify-full TLS, 22/22 (09). A real operator machine is still not identified | partially resolved |
