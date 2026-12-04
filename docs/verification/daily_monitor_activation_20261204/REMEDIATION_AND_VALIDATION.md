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
under §12(b) and listed (Magnera: NYSE `MAGN`). Magnera's latest 10-K stays in the serving index, but its check of 06:59:11
published tier **C**, so by the catalogue rule (`cii/catalogue/query.py`: selectable only when research-eligible and
tier A or B) Magnera is no longer selectable for questions; this follows from the code and was not exercised in the
live interface. Every "108 issuers" figure dated before 4 December 2026 06:58 UTC is
correct for its date.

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

## 4. Results

All runs below were started with `workflow_dispatch` on `main` at `d9add90` (manual runs). GitHub run ids, monitor
run ids and lock rows are quoted so each can be checked against the Actions history and the `ingestion_job` table.

### Stage 0: dry run, run #5 (`47292946317`)

* Inputs from the job log: `INPUT_MODE: dry-run`, every other input empty or `false`. Started 07:54:04, success.
* The step ran the new PR #77 script (background `.venv/bin/python`, `trap … INT TERM`); the monitor logged its write
  set and `{"event": "daily_finished", "status": "succeeded", "run_id": "cda98c7a-a91a-4925-9c0c-0c996fc7f484"}`.
* The report artifact `daily-sec-monitor-47292946317` (1,828 bytes) was kept. A dry run makes no SEC request and
  no write; none was found.

### Stage 1: limited run, run #6 (`47299476968`)

* Inputs dispatched by this audit (one `POST …/dispatches` at 08:39:39): `mode: run`, `max_issuers: 3`,
  `no_downstream: true`. Created 08:39:40, success.
* **Stale-lock recovery:** the acquire swept run 4's expired lock row `daily-sec-monitor:run:2` to `dead_letter`
  (`finished_at` 08:40:07). The new lock row `daily-sec-monitor:run:3` (job `7fdbc2bb-ab28-419c-b141-f647f27a659e`,
  subject `daily-sec-monitor:2026-12-04:limited`) was taken at 08:40:08 and completed `succeeded` at 08:43:40.
* **Issuers:** CIK 0000002969, 0000005981 and 0000009326, each `succeeded`, tier A, "no_change: availability recorded,
  nothing else done". Their checks were recorded at 08:40:41, 08:41:49 and 08:42:57: **68 s and 67 s
  apart**; in run 4, before PR #76, the same three checks were 310 s and 287 s apart (234 s mean over its 20 issuers).
* Monitor run id `a986fa6f-0cdd-4a65-8de7-3d4b3754cf15`; artifact `daily-sec-monitor-47299476968` (2,947 bytes).
* **Write set, by lock window (08:40:08.9 → 08:43:40.9):** `availability_run` +3, `ingestion_event` +12,
  `sec_request_log` +6, `source_artifact` +0, `ingestion_job` +1 (the declared lock row). `financial_fact`,
  `index_manifest`, `chunk_index_entry`, `document_chunk`, `dense_unit`, `corpus_document` and the schema version were
  unchanged (read-only snapshots 08:38:54 and 08:44:57, compared with `tools/availability_refresh_evidence.py`).
* **Reading the comparison tool's verdict.** The tool was written for the availability-only refresh, which must not
  create any job, so it reports "safety FAIL" on `ingestion_job`. The only new row in Stage 1's window is the monitor's
  own lock row, which ADR-0021's write set declares; the verdict is recorded, not edited. The after-snapshot was taken
  while run #7 (below) was starting: its job listing already holds run #7's lock row (created 08:44:09), while its
  table counts were read just before; the window-scoped counts above exclude run #7.

### Stage 2: full run, run #7 (`47299479987`)

* **Who started it.** Not this audit. It was created at 08:39:42 by a separate `workflow_dispatch` under the owner's
  account (every dispatch, this audit's included, uses that account), two seconds after this audit's single Stage 1
  dispatch. Its inputs, from the job log: `INPUT_MODE: run`, `INPUT_MAX_ISSUERS` empty, `INPUT_NO_DOWNSTREAM: false`,
  `INPUT_FORCE_RERUN`, `INPUT_REPROJECT` and `INPUT_RETRY_INGESTS` all `false`: a **full run** (all issuers, downstream
  on). This audit first mistook it for a duplicate of its own dispatch; its lock row's subject (no `:limited` suffix)
  and its log show otherwise. Because it was exactly Stage 2's planned run, on the fixed code, no other full run was
  dispatched; this audit watched it and verified it. A parallel session working for the owner committed a read-only
  snapshot "before the fixed full monitor run (08:39 UTC)" at 08:39:21 (`ab09933`, on `main` through PR #78:
  `snapshot_before_fixed_full_20261204T0838Z.json`), which is consistent with that session having dispatched it.
* **Timeline.** Queued behind run #6 by the workflow's concurrency group (job start 08:43:49); lock
  `daily-sec-monitor:run:4` (job `fd0d6e09-42a4-44bc-9b98-9115f56ca4b8`, subject `daily-sec-monitor:2026-12-04`, scope
  `full`) taken at 08:44:10; first issuer event 08:45:27, last 11:12:00; then the stored-state re-check of every issuer
  (about 7 min); `{"event": "daily_finished", "status": "succeeded", "run_id": "26c488a6-ddd9-49f4-bd50-24b57d770bf2"}` at
  11:18:42; lock row completed `succeeded` at 11:18:41. Monitor step 2 h 34 min 44 s, inside the 300-minute budget and
  the 345-minute timeout. GitHub conclusion `success` at 11:18:52.
* **Every issuer:** 107 issuer events, **107 `succeeded`**, 0 failed, 0 not checked (`events_run7_47299479987.jsonl`).
  Pace: 107 issuers in 8,868 s, **about 83 s per issuer** (234 s before PR #76); issuers with new filings or a Company
  Facts projection take longer than unchanged ones (66–68 s).
* **Changes detected:** 28 issuers no change; 79 with a changed submissions snapshot, of which 15 had new filings
  (8-Ks, 10-Qs and similar: none a new latest original 10-K), 1 changed Company Facts and 1 a tier change.
* **Downstream:** no new latest 10-K, so **no `filing_ingest` or `index_build` job was queued**; `run_downstream` found
  no own job and the post-run check found nothing outstanding. Qdrant and the index are untouched: `index_manifest`
  identical (serving `c2_v1_e2`, 17,323 points), `chunk_index_entry`, `document_chunk` and `dense_unit` unchanged.
  The ingestion and indexing paths are therefore **not exercised in production**; they remain covered by the offline
  tests.
* **Company Facts:** projected for 16 issuers (15 with new filings registered, 1 snapshot not yet delivered), as the
  write set allows. `financial_fact` 328,285 → 328,288: three new facts (CIK 0000875582, `NetIncomeLoss` from a
  DEF 14A); 43,592 facts had `last_seen_at` refreshed. **No stored value changed:** the value digest of the 328,285
  facts that existed before Stage 1 is identical (`169043035db0e864670557ce121f283a`) before and after.
* **Status changes found by the rules:** Luxfer Holdings PLC (CIK 0001096056) is now `deregistered` (Form 25-NSE of
  2026-11-19 delisted it; Form 15-12G of 2026-11-30) and its check published `REVIEW_REQUIRED` (data tier C; reasons
  `DEREGISTERED`, `IDENTITY_REVIEW`, the latter because a Form 25 with no remaining listing raises an identity
  question). This is a genuine deregistration, unlike Magnera's (§2). Eligible issuers after the run: **106** (97 A,
  8 B, 1 C), 105 with their latest 10-K indexed.
* **Write set in the lock window (08:44:09.9 → 11:18:41.2):** `availability_run` +107, `ingestion_event` +424,
  `sec_request_log` +214, `source_artifact` +65 (new content only), `filing` +16 new and 20,511 existing rows touched
  (upsert of the submissions' filings), `issuer` 107 updated, `financial_fact` +3 (above), `ingestion_job` +1 (the lock
  row). Report artifact `daily-sec-monitor-47299479987` (29,611 bytes) kept.

### Stage 1b: deliberate cancel, run #8 (`47300364953`)

* Inputs dispatched by this audit at 08:45:47: `mode: run`, `max_issuers: 10`, `no_downstream: true`. It waited behind
  run #7 in the concurrency group and started at 11:19:00.
* This audit's script sent the cancel (`POST …/actions/runs/47300364953/cancel`, HTTP 202) at **11:20:17**,
  once the run held its own lock row (`daily-sec-monitor:run:5`, job `2f11d9ed-c46d-4dd3-8f46-74544fec58db`, created
  11:19:12) and had checked one issuer (CIK 0000002969, `succeeded`).
* **Result, PR #77 verified in production:** the monitor logged `{"event": "daily_finished", "status": "failed",
  "run_id": "0011812d-4ded-4f42-aa4f-03a7e7b67b75"}`; its lock row was completed **`failed` at 11:20:19.13, two seconds
  after the cancel**, lease cleared (run 4's lock had stayed `running` for an hour); the steps "Publish the run report"
  and "Keep the run report" ran, and the artifact `daily-sec-monitor-47300364953` (2,498 bytes) was kept. GitHub
  conclusion `cancelled`. As designed, the interrupted run leaves the day's state to the stored rows.

### Before/after comparison over all three stages

`compare_0838Z_to_1121Z.md` compares the read-only snapshots of 08:38:54 and 11:21:56: `availability_run` +111 (3 + 107
+ 1), `ingestion_job` +3 (the three lock rows, nothing else), `financial_fact` +3, `filing` and `filing_issuer` +16,
`source_artifact` and `storage_location` +65, `sec_request_log` +223, `ingestion_event` +440; the 23 other
must-not-change tables (index, corpus, chunks, dense units, evaluation, relationships) unchanged; schema `0018`.
**Refresh verdict: COMPLETE, 106 of 106 eligible issuers checked successfully, 0 overdue.** The tool's "safety FAIL"
lines are `ingestion_job` and `financial_fact`: the tool encodes the availability-only refresh, which may write
neither; the monitor's write set (ADR-0021) declares its lock rows and the conditional Company Facts projection, and
the projection changed no stored value (above).

## 5. Status at the end of the validation (4 December 2026, 11:22 UTC)

| Item | Status | Evidence |
|---|---|---|
| Implementation | Implemented and tested: 48 scenario tests, 4 PostgreSQL lock tests, 15 workflow checks, 7 helper tests | CI 47292114305 on `d9add90` |
| PR #76 (batched filing upsert) | Merged; **verified in production**: 83 s per issuer over a full run (234 s before) | runs #6, #7 |
| PR #77 (cancel forwarding) | Merged; **verified in production**: lock completed `failed` 2 s after a cancel, report kept | run #8 |
| Production configuration | 13 secrets present (presence check passed in runs #2–#8); environment settings not readable by this automation | job logs |
| Limited-scope execution | Demonstrated (manual): runs #3 (1 issuer) and #6 (3 issuers) | §4 |
| Full execution | Demonstrated once (manual): run #7, 107 of 107 issuers `succeeded` | §4 |
| Downstream ingestion | Not exercised in production (no new latest 10-K); tested offline | §4 |
| Qdrant indexing | Not exercised in production; index and collection unchanged | §4 |
| Company Facts projection | Exercised on `d9add90`: 16 issuers, +3 facts, no stored value changed | §4 |
| Code on `main` after the runs | `b71d938`: PR #78 (merged 10:02 UTC, during run #7, from the parallel session) resolves the projection's accessions in one registry read; CI 5/5 (run 47312205851, 6,821 passed on PostgreSQL 16 and 17). First production run: run #9, 47328539756, dispatched 11:48 UTC under the owner's account by the activation-evidence session to validate PR #78 (`ACTIVATION_EVIDENCE.md` §8.4), not by this audit (1 issuer, CIK 0000002969, `reproject_companyfacts`, no downstream). It succeeded at 11:50. Writes: `availability_run` +1, `sec_request_log` +2, `ingestion_event` +4, `ingestion_job` +1 (its lock row, `succeeded`); `financial_fact` count and value digest unchanged, `last_seen_at` refreshed; index unchanged | `events_run9_47328539756.jsonl`, `snapshot_after_run9_20261204T1200Z.json`, `compare_1121Z_to_1200Z.md` |
| Scheduled execution | **Not observed**: GitHub has created no `schedule` run (first slot 4 December 00:30 UTC passed without one) | Actions API |
| Recurring reliability | **Not established** (one successful full run, started manually) | — |

**Scheduling ownership.** The cron line was created and last changed in commits authored by this project's automation
identity (`4558010`, GitHub account `claude`, which has read permission only on this repository). GitHub sends
scheduled-run notifications to the account that created or last changed the cron line (or that re-enabled the
workflow), so the owner would not receive failure e-mails for scheduled runs. Whether this identity is also why no
scheduled run was created is not proven. Owner action: disable and re-enable the workflow from the owner's account,
then confirm runs with event `schedule` from 5 December 00:30 UTC.

## 6. Files added with this section

* `events_run5_47292946317.jsonl`, `events_run6_47299476968.jsonl`, `events_run7_47299479987.jsonl`,
  `events_run8_47300364953.jsonl`: the monitor's own JSON events (lock, issuer, daily_finished) copied from each job
  log; the write-set event and all other log lines are omitted. The logs mask secrets as `***`; none occur here.
* `snapshot_before_stage1_20261204T0838Z.json`, `snapshot_after_stage1_20261204T0844Z.json`,
  `snapshot_after_runs7_8_20261204T1121Z.json`: read-only snapshots (`tools/availability_refresh_evidence.py snapshot`
  through the Supabase Management API's read-only endpoint).
* Added after the validation: `events_run9_47328539756.jsonl`, `snapshot_after_run9_20261204T1200Z.json` and
  `compare_1121Z_to_1200Z.md` (run #9, see the §5 row "Code on `main` after the runs").
* `compare_stage1_0838Z_to_0844Z.md`, `compare_0838Z_to_1121Z.md`: the tool's comparisons, unedited (see §4 for how to
  read their "safety FAIL" lines).
