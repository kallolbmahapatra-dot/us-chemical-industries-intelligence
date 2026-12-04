# 10. Outstanding blocker register (2026-12-01 22:40Z)

- Severity: **P0** blocks production actions or carries a hard deadline; **P1** blocks the release path; **P2** is a
  material risk; **P3** is a minor or known gap.
- "Owner" is the project owner unless stated otherwise.
- No item is marked closed without the evidence named.
- F-xx IDs refer to `reports/production-readiness/final-engineering-stabilization-report.md`.

| ID | Blocker | Severity | Evidence | Owner | Required approval | Status |
|---|---|---|---|---|---|---|
| B-01 | Post-merge CI on final `main` | – | run 46738957997: 5/5 jobs success; PG16 16.16 and PG17 17.12 both 6019 passed, 0 skipped (01) | engineering | – | **CLOSED (VERIFIED)** |
| B-02 | Historical export locations | P1 | Transcript scan: both exports written only to `…/a1e28186-…/scratchpad/` in the container of `session_01KroAiiXog9RUEFzBZkntxk`, with five restored DBs alongside; none in GitHub (VERIFIED). That container is disconnected and unreachable (03) | owner | none to confirm. Any deletion needs explicit approval | **PARTIALLY RESOLVED.** Location DOCUMENTED; current existence UNKNOWN (unlocated). Owner to state whether any copy left the container |
| B-03 | Historical export retention conflict (ADR-0020) | **P0** (deadline) | Every visitor record in the copies is past 3 days no later than **2026-12-02 21:09:13Z** (0017) and **23:12:43Z** (pre-0018); older records already are (03) | owner (legal input if needed) | owner decision: confirm no off-container copy, or authorize deletion / a written exception | **OPEN** |
| B-04 | Backup of current revision (0018) | **P0** | `backups: []`, `pitr_enabled: false`; production 0018, 449.6 MB, 516,832 rows; last export 0017 / 110,033 rows (04) | owner (operation by engineering) | **backup approval** (05 §7): operation, destination, encryption key, retention | **OPEN.** Plan ready; awaiting approval |
| B-05 | Restore verification of that backup | **P0** | none possible before B-04. Procedure rehearsed on PostgreSQL 17.12, 11/11, restored catalog equals production's (06) | engineering | covered by the B-04 approval | **OPEN** (blocked by B-04) |
| B-06 | PostgreSQL 17 migration 0019 rehearsal | – | 47/47 checks on 17.12, built to production's exact 0018 catalog (1,527 objects); repository integration tests 47 passed on 17.12 (07) | engineering | – | **CLOSED (VERIFIED)** on an equivalent disposable environment. A rehearsal on a *restored production copy* can follow B-05 (optional) |
| B-07 | Production migration 0019 | P1 | production 0018, function absent, all pre-checks pass at 22:37:50Z; payload SHA-256 `6208ab21…` (07) | owner | **separate approval** of the exact payload, after B-05 | **OPEN** (gated) |
| B-08 | Deployment of final `main` | P1 | live `43322c9d`; `main` `3b8d7f4c` CI green incl. production image; no schema or config dependency (08) | owner | **separate deploy approval** | **OPEN.** Ready, awaiting approval |
| B-09 | `CII_WORKER_DATABASE_URL` on `cii-web` (F-10) | P2 | Render env names (08); only `bootstrap_role.py:478` reads it | owner | **separate Render config approval** | **OPEN** (unchanged) |
| B-10 | Operator CLI environment | P1 | CLI path validated on disposable PG17 over verify-full: 22/22 (09). No real operator machine identified; network path to the Supabase pooler not tested | owner (+ engineering) | approval of the environment (machine, network, secret source) | **PARTIALLY RESOLVED** |
| B-11 | Production retention preview | P1 | requires 0019 (rehearsed fail-closed without it) and B-10 | owner | **separate approval** | **OPEN** (blocked by B-07, B-10) |
| B-12 | First retention apply | P1 | requires a reviewed preview; phrase-gated | owner | **separate approval** naming the preview cutoff | **OPEN** (blocked by B-11) |
| B-13 | Database capacity, 500 MB quota (F-11) | P2 | 449,640,115 bytes (89.9%), unchanged since baseline; retention frees < 1 MB | owner | capacity plan decision | **OPEN** |
| B-14 | EvaluationRunner absence (F-13) | P3 | only the contract exists; 80/20-case suites cannot run in-app | owner | scope decision | **OPEN** (known gap; does not block backup, 0019, deploy or retention) |
| B-15 | G8 public-launch conditions (F-14) | P2 (governance) | `DEPLOYMENT_GUIDE.md` §11: advisory is a draft; retention not enforced ("blocks launch"); provider terms not obtained; edge rate limit and abuse contact. Meanwhile the site is public under ADR-0019 | owner | owner statement: waive or meet each item | **OPEN** |
| B-16 | Retention cutoff uses the operator's clock | P2 (risk) | `VisitorRetentionService.run`: `cutoff = clock.now() − 3 days` (09). A fast clock deletes early | engineering / operator | none (runbook control); a code hardening would be a separate PR | **MITIGATED BY RUNBOOK** (skew check, abort over 60 s); not fixed in code |
| B-17 | `cii.deploy.validate public` cannot run behind an egress proxy | P3 | `trust_env=False` gives `ConnectError` here, and a false certificate reading (08) | engineering | – | **OPEN** (tooling note; validate from an unproxied network) |

Also noted, not blockers:
- No index on `cii.query_run.session_id`. The 0019 function and retention scan `query_run` per session; trivial at
  128 rows (P3).
- `main` is unprotected (F-12, P3).
- No queued `retention_gc` jobs exist: `cii.ingestion_job` has 0 rows (VERIFIED 22:38:56Z).
- The transcript scan saved copies of the earlier session's transcript pages under this session's container-local
  tool-results directory. They are not committed and disappear with this container.
