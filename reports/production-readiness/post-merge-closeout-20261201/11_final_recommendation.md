# 11. Final recommendation

## Verdict: **CONDITIONALLY READY**

All non-production validation that does not need production data has passed. Three of the four conditions below need
a production export, a production action, or an owner decision, so they cannot be completed without approval.
- **Not "READY FOR PRODUCTION APPROVAL":** the restore-verification of a *current* backup cannot exist until an export
  is approved, and the operator environment is not identified.
- **Not "BLOCKED":** no engineering defect was found, and each remaining item has a prepared, rehearsed runbook.

"Tests passed" is not used here as a synonym for production readiness.

**Conditions**
1. **C1 (P0):** a revision-0018 backup is exported, independently checksummed and restore-verified (B-04, B-05).
2. **C2 (P0, deadline 2026-12-02 21:09Z / 23:12Z):** the owner decides on the 2026-11-29 export copies under
   ADR-0020 (B-02, B-03).
3. **C3 (P1):** an approved operator environment for the retention CLI (B-10).
4. **C4 (P2, governance):** an owner statement on G8 and on F-10 (B-15, B-09).

## Prioritized risks

| P | Finding | Evidence |
|---|---|---|
| **P0** | No recoverable copy of production's current state. Free plan: `backups: []`, `pitr_enabled: false`. The only verified exports are revision 0017 with 21% of today's rows, and they are now unlocated | 03, 04 |
| **P0** | ADR-0020: visitor-history copies (two exports, five restored DBs) in an unreachable container. Every record in them is past 3 days by 2026-12-02 21:09:13Z / 23:12:43Z. Production itself still holds un-retained visitor history | 03 |
| P1 | Migration 0019 is not applied, so retention preview and apply cannot run (they fail closed, rehearsed) | 07, 09 |
| P1 | Production runs the pre-#42 build `43322c9d`; `main` is 54 commits ahead (deploy is ready) | 08 |
| P1 | No operator machine or network path identified for the CLI | 09 |
| P2 | `CII_WORKER_DATABASE_URL` (can delete visitor history once 0019 is live) sits on the public web service | 08 |
| P2 | 449.6 MB of the 500 MB quota | 04 |
| P2 | Retention cutoff depends on the operator's clock (runbook skew check) | 09 |
| P2 | G8 conditions open while the site is public | 10 |
| P3 | Earlier reports quoted a git blob ID as a "SHA-256"; the 2026-11-29 restores were into PG16, not 17 | addendum |
| P3 | No index on `query_run.session_id`; `validate public` unusable behind a proxy; `main` unprotected; no EvaluationRunner | 10 |

## Exact next actions (dependency order)

| # | Action | Approval |
|---|---|---|
| 1 | Review and merge this closeout PR (documentation, evidence, scripts; no runtime code) | **owner merge approval** |
| 2 | State whether any copy of the 2026-11-29 exports or restored DBs left that container (03). If none, record them as unlocated and close B-02 | owner statement (no approval needed to state) |
| 3 | Approve the revision-0018 export: operation, destination A/B/C, encryption key, retention R-a/R-b (05 §7) | **explicit owner approval** |
| 4 | Engineering: export, independent checksums, restore-verify in disposable PostgreSQL 17.12, catalog equality, hand-over; record in the inventory (05, 06) | covered by #3 |
| 5 | Decide the ADR-0020 handling of any existing old copies (delete, or written exception), and the policy for future backups (R-a rotation or the R-c non-visitor variant) | **owner decision** |
| 6 | Optional: re-run `rehearse_0019_pg17.py` against the restored production copy from #4 | none (disposable) |
| 7 | Apply migration 0019 with `apply_0019_production.sql` (SHA-256 `6208ab21…`), with read-only pre- and post-checks (07 §3) | **separate explicit approval**; after #4 |
| 8 | Deploy `main` `3b8d7f4c` to `cii-web` without config change (08 §2). Independent of #7; can go before or after | **separate explicit approval** |
| 9 | Remove `CII_WORKER_DATABASE_URL` from `cii-web` (F-10) | **separate explicit approval** |
| 10 | Identify and approve the operator environment: machine, network to the pooler, secret source, NTP (09 §2) | **owner approval** |
| 11 | Run the production retention preview; save the JSON | **separate explicit approval**; after #7 and #10 |
| 12 | First apply with the phrase, naming the reviewed cutoff; audit verification | **separate explicit approval**; after #11 |
| 13 | Advisory wording, G8 statement, capacity plan, EvaluationRunner scope | owner decisions |

Can proceed without approval:
- opening this closeout PR (it is opened, not merged);
- further read-only checks;
- disposable rehearsals;
- a follow-up PR to harden the retention clock (compare against the database `now()`), or to add a non-visitor
  backup variant, each only if the owner wants it.

## What was NOT done (by rule)

- No deployment.
- No production write. No migration. No export. No retention preview or apply.
- No Render, Supabase or secret change.
- No deletion of anything.
- No change to PR #25, sealed packages, ADRs, historical migrations or frozen datasets.
- No merge.
