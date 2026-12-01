# CII post-merge closeout (2026-12-01)

Post-merge stabilization, backup/recovery readiness and production-readiness evidence for `main` at
`3b8d7f4c88c4945e6e9d38a3882e333ab157aff1` (merge of PR #47). Everything here was produced with **read-only** production
access and **disposable** local databases. Nothing was deployed, migrated, exported from production, deleted or
reconfigured. Work started 2026-12-01 22:10 UTC.

**Verdict: CONDITIONALLY READY** (see `11_final_recommendation.md`). All non-production validation that can be done
without production data passed. Three conditions remain open, each gated on the owner:
1. a verified backup of production's current revision;
2. a decision on the 2026-11-29 export copies under ADR-0020;
3. the separately approved production actions.

## Documents

| # | Document | Content |
|---|---|---|
| 01 | [Post-merge CI verification](01_post_merge_ci_verification.md) | run `46738957997`, all 5 jobs, triggers and concurrency |
| 02 | [PR merge register](02_pr_merge_register.md) | #43–#47 merge commits, `main` HEAD, PR #25 untouched |
| 03 | [Historical export inventory](03_historical_export_inventory.md) | both 2026-11-29 exports, locations, checksums, copies, ADR-0020 recommendation |
| 04 | [Backup readiness assessment](04_backup_readiness_assessment.md) | live production facts (read-only), capacity, readiness |
| 05 | [Backup approval request and runbook](05_backup_approval_request_and_runbook.md) | the exact export operation awaiting approval |
| 06 | [Restore verification](06_restore_verification.md) | **not performed** (no approved export); procedure rehearsed on PostgreSQL 17.12 |
| 07 | [Migration 0019 rehearsal and production runbook](07_migration_0019_rehearsal_and_production_runbook.md) | source review, 47-check rehearsal, guarded payloads, runbook |
| 08 | [Deployment readiness assessment](08_deployment_readiness_assessment.md) | live Render state, deploy runbook for `main`, rollback |
| 09 | [Visitor retention operator runbook](09_visitor_retention_operator_runbook.md) | CLI runbook, preflight checklist, 22-check CLI rehearsal |
| 10 | [Outstanding blocker register](10_outstanding_blocker_register.md) | consolidated register (B-01…B-17) |
| 11 | [Final recommendation](11_final_recommendation.md) | verdict, risks P0–P3, dependency-ordered next actions |
| – | [Addendum to the final engineering report](addendum_to_final_engineering_stabilization_report.md) | dated corrections; the merged report is unchanged |

## Evidence (`evidence/`) and scripts (`scripts/`)

| Path | What | How produced |
|---|---|---|
| `evidence/ci/post_merge_ci_and_pr_register.json` | run, jobs, test summaries, PostgreSQL versions and image digests, push runs on `main`, PR states | `gh api` REST, read-only |
| `evidence/production_readonly/*.json` | revision, version, size, prerequisite owners/RLS, roles, default ACLs, row counts and sizes, full catalog fingerprint | Supabase Management API: `GET` endpoints and the **read-only** SQL endpoint (`supabase_read_only_user`, `transaction_read_only = on`); catalog and counts only, no row contents |
| `evidence/render_readonly/render_service_deploys_envnames.json` | service, deploys, env var **names** | Render API `GET` only; values discarded unread |
| `evidence/historical_exports/historical_export_inventory.json` | machine-readable export inventory | committed manifests, git history, GitHub API, read-only transcript scan |
| `evidence/rehearsals/*.json` | three rehearsals, 80 checks, all passed | `scripts/rehearse_*.py` on disposable `postgres:17.12-alpine` (digest `sha256:f9cf3e1f…`, same as CI) |
| `scripts/catalog_fingerprint.sql` | catalog fingerprint query (read-only) | – |
| `scripts/build_0019_payloads.py` | generates and `--check`s the guarded 0019 payloads | – |
| `scripts/apply_0019_production.sql` / `rollback_0019_production.sql` | **not applied to production**; for a later, separately approved run | generated |

Evidence classes used throughout:
- **VERIFIED**: independently checked in this closeout, with the command or API named.
- **DOCUMENTED**: stated by committed documents, or by the transcript of the session that created the 2026-11-29
  exports (`session_01KroAiiXog9RUEFzBZkntxk`, scanned read-only). Not re-checked, because the location is unreachable.
- **INFERRED**: reasoned from verified facts.
- **UNKNOWN**: no evidence either way.

Not committed, by design: production secrets, credentials, visitor content, backup files and data exports. The
production files in `evidence/` hold catalog metadata, row counts and sizes only.
