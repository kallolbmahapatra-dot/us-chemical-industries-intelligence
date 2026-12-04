# Daily SEC monitor: remediation audit and staged production validation (4 December 2026)

Continues `ACTIVATION_EVIDENCE.md` (runs 47277273210, 47277641940 and 47280044395). Times are UTC. Every production
read below went through the Supabase Management API's **read-only** query endpoint; every production write was made by
the daily monitor itself, dispatched through the workflow on `main` (`workflow_dispatch`), inside the write set that
ADR-0021 approves. No secret value appears in this file.

## 1. Repository state at the start (07:50 UTC)

| Item | State |
|---|---|
| `main` HEAD | `d9add905c4639c926a34184c0d5f1503ccffd80d` (merge of PR #77) |
| PR #76 (batched filing upsert) | merged 07:04 UTC, merge commit `495b84b`; CI 5/5 on head `0e6d879` and on `495b84b` |
| PR #77 (cancel and timeout forwarding) | merged 07:47 UTC, merge commit `d9add90`; CI 5/5 on head `8d66328` and on `d9add90` (run 47292114305: PostgreSQL 16 and 17 6,816 passed each; unit 6,598 passed, 218 skipped) |
| PRs #68–#75 | all merged (documentation, evidence and one test-flake fix) |
| Repository | public; secret scanning **enabled**; push protection **enabled**; no branch protection on `main` |
| Workflow `daily-sec-monitor.yml` | id 440004076, `active`; on `main` since 2026-12-03 21:29 UTC (PR #65) |
| Runs before this audit | 4: #1 push on a feature branch (invalid workflow file, no job; fixed in `1e52b27`); #2 dry run, success; #3 limited run (1 issuer, no downstream), success; #4 full run, **cancelled** after 81 min |
| Scheduled runs | **none ever created by GitHub**, including the first eligible slot, 2026-12-04 00:30 UTC |
| Web deployment | Render `cii-web`, live deploy `dep-dc8uamjrjlhs739cil00` = `59e2b23` (auto-deploy off). The monitor fixes run from `main` in GitHub Actions; they are not part of the web deployment and need no redeploy |

## 2. Phase A: implementation audit

**Environment.** Runs 2–4 passed the step "Refuse visibly when the production secrets are not configured" and none
logged the missing-indexing warning, so all 13 secrets of `production-monitor` are present (presence only; this
automation cannot read the environment's settings). The database role is `cii_worker`: not superuser, no CREATEROLE or
CREATEDB, no RLS bypass, no `CREATE` on schema `cii`, owns no table, `TRUNCATE` on none of the 45 `cii` tables; RLS is
enabled on all 45. As documented, the role may read and write every `cii` table; "no deletes beyond replace-in-place"
is enforced by the code, not the role.

**Cancelled run 47280044395 (pre-fix code `4aeabc6`), from production rows:**
* 20 of 108 issuers checked (06:19:52 → 07:34:02), all `succeeded` (16 tier A, 3 B, 1 C); mean 234 s per issuer
  (min 123, max 379), dominated by the per-filing upsert round trips that PR #76 batches;
* no downstream job was queued;
* its lock row `351af6ea…` (`daily-sec-monitor:run:2`) was left `running` with lease until **08:37:03**, exactly the
  defect PR #77 fixes: GitHub's cancel signalled the step shell, not the monitor, so the monitor's SIGTERM handler,
  which releases the lock and writes the report, never ran, and no report artifact was kept.

**Code review of the two fixes on `main`:**
* PR #76: the upsert now reads the selected filings with one `SELECT … FOR UPDATE` (rows locked in `filing_id` order,
  so two writers cannot deadlock in opposite orders) and the issuer's links with one statement, then writes with three
  pipelined `executemany` batches. Per-filing decisions are unchanged; filings are written before links.
* PR #77: the step starts `.venv/bin/python -m cii.cli.daily_monitor` in the background, traps INT and TERM, forwards
  **one** SIGTERM and waits for the monitor. Python ignores SIGINT in a background job of a non-interactive shell, so
  only the forwarded SIGTERM reaches it. The monitor's handler raises `SystemExit`; `run_daily`'s `finally` completes
  the lock row, and `main`'s `finally` writes the JSON and Markdown reports.
* Every `except BaseException` in `cii/` (tracer span, SEC request log, SEC cache) re-raises, so nothing swallows the
  `SystemExit`.

No further code defect was found by inspection, so no speculative code change was made.

**Eligible issuers: 107, not 108.** Run 47280044395 refreshed Magnera Corp (CIK 0000041719) at 06:58:48 and set its
reporting status to `deregistered`, so it left the research-eligible, SEC-active set. SEC's submissions for that CIK
list two Form **15-15D** filings dated 2026-11-30 (accessions `0001140361-26-046092` and `-046097`, filed with S-8 POS
amendments), after its 10-K of 2026-11-25. The approved rule (G §4.4; `config/availability_rules.v1.1.yaml`,
`deregistration` forms) classifies any Form 15 later than the latest periodic report as deregistered, so the monitor
applied the sealed rule correctly. **Finding for owner review (rule limitation, not changed):** a 15-15D filed with
S-8 POS amendments usually suspends only the §15(d) duty for the plan securities, while the company stays registered
under §12(b) and listed (Magnera: NYSE `MAGN`). Magnera's latest 10-K stays in the serving index. Every "108 issuers"
figure dated before 4 December 2026 06:58 UTC is correct for its date.

**Expected downstream write set (read-only query, about 08:00 UTC).** Of the 107 eligible issuers, 106 have their latest
original 10-K parsed and indexed (104 distinct filings; combined filers share one 10-K). The remaining issuer (CIK
0000857949) is tier C, which the corpus rule does not ingest. So a full run queues `filing_ingest` / `index_build`
jobs only if SEC shows a new original 10-K filed since the last check. The serving index is `c2_v1_e2` /
`cii_prod_c2_v1_e2` (17,323 points), schema `0018`, and no job of any requester was queued or running.

## 3. Phase D: staged validation plan

Each stage starts only after the previous one is understood; runs never overlap (workflow `concurrency` group plus the
database lock).

| Stage | Inputs | Production writes (declared set) | Purpose |
|---|---|---|---|
| 0 | `mode: dry-run` | none | PR #77's invocation path (background `.venv` Python, trap) in Actions; database reachable; issuer selection |
| 1 | `mode: run`, `max_issuers: 3`, `no_downstream: true` (after the stale lease expired, 08:37:03) | the availability-refresh rows of the first 3 issuers by CIK; one lock row marked limited; Company Facts projection only if a snapshot has not delivered facts | stale-lock recovery (`dead_letter`), post-fix timing on the same three issuers run 4 measured pre-fix, lock release |
| 1b | `mode: run`, limited, **cancelled on purpose** while it runs | at most the rows of the issuers checked before the cancel; one lock row | PR #77: the lock row must end `failed` at once (not stay `running` for an hour) and the report must be kept |
| 2 | `mode: run`, all issuers, downstream on | the full daily write set (`docs/operations/daily_sec_monitoring.md`): availability rows for every issuer; one lock row; ingest and index jobs only for a new latest 10-K | the first full run on the fixed code: every issuer's outcome, downstream, timing, lock cleanup |

Results follow in section 4.
