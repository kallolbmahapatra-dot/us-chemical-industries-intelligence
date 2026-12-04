# Daily SEC monitor: production activation evidence (4 December 2026)

Workflow: `.github/workflows/daily-sec-monitor.yml` (id 440004076) on `main`. Every run below ran in the GitHub environment `production-monitor`. Times are UTC; IST = UTC + 5:30.

Evidence sources:
* the GitHub Actions run records and job logs, quoted as the logs print them;
* read-only production snapshots taken through the Supabase Management API's read-only query endpoint (`tools/availability_refresh_evidence.py snapshot --supabase-project …`);
* read-only `SELECT` queries on `cii.availability_run`, `cii.filing`, `cii.financial_fact`, `cii.sec_request_log`, `cii.ingestion_event` and `cii.ingestion_job`.

No secret value appears in this file. The logs mask secrets as `***`.

## 1. Environment (owner)

The owner created `production-monitor` and its 13 secrets on 4 December 2026. Every run below passed the step "Refuse visibly when the production secrets are not configured". None logged the warning that the Qdrant or embedding secrets are missing. This automation cannot read the environment's settings (GitHub refuses its environments API), so the configuration is evidenced by these runs, not by a settings read.

## 2. Dry run (owner): run 47277273210

| | |
|---|---|
| Started / finished | 05:54:18 / 05:54:48 (11:24 IST) |
| Revision | `4aeabc6` |
| Inputs | `mode: dry-run` |
| Result | `{"event": "daily_finished", "status": "succeeded", "run_id": "98e9726b-…"}` |

The issuers were selected from the production database, so the runner reaches it. There was no SEC request and no write.

## 3. Limited run (owner): run 47277641940

| | |
|---|---|
| Started / finished | 05:57:27 / 06:01:18 |
| Inputs | `mode: run`, `max_issuers: 1`, `no_downstream: true` |
| Lock | `acquired`, day `daily-sec-monitor:2026-12-04`, scope `limited` (the day stays open), run number 1 |
| Issuer | CIK 0000002969 (Air Products & Chemicals) `succeeded`, change `submissions_snapshot_changed`, decision "no downstream operation needed" |
| Result | `succeeded` |

## 4. First full run: run 47280044395

| | |
|---|---|
| Started | 06:16:30 |
| Inputs | `mode: run`, all issuers, downstream enabled |
| Before snapshot | `snapshot_before_full_20261204T0614Z.json` |

The before snapshot showed:
* schema 0018;
* serving index `c2_v1_e2` / `cii_prod_c2_v1_e2`, the collection the workflow's write gate names;
* no queued or running job of any requester;
* 1 of 108 eligible issuers checked today; the other 107 last checked 29–30 November.

### Finding: about 5 minutes per issuer

At this rate the run's 120-minute budget reaches only about 25 of the 108 issuers, and every run starts again at the lowest CIK. The other issuers would never be refreshed.

Production timestamps for the first five issuers. `filing.updated_at` is the upsert transaction's start; `check_time` follows the upsert.

| CIK | Tracked filings | Upsert start → availability check | Per filing |
|---|---|---|---|
| 0000002969 | 163 | 06:17:17 → 06:19:52 (155 s) | 0.95 s |
| 0000005981 | 267 | 06:20:53 → 06:25:02 (248 s) | 0.93 s |
| 0000009326 | 242 | 06:26:03 → 06:29:49 (226 s) | 0.93 s |
| 0000016040 | 118 | 06:32:18 → 06:34:14 (116 s) | 0.98 s |
| 0000021076 | 144 | 06:35:16 → 06:37:34 (138 s) | 0.96 s |

SEC requests are not the cause:
* the submissions and Company Facts requests took 33–386 ms each, all HTTP 200;
* there was about one request a minute, far below SEC's fair-access limit.

The cause is database round trips:
* the runner is about 0.24 s from the database (Supabase, `ap-southeast-1`);
* `FilingRegistryService._upsert` made four round trips per tracked filing: `get … FOR UPDATE`, `links`, `insert`/`update`, `upsert_link`.

### Fix: PR #76, merge commit `495b84b`

The upsert now reads all selected filings and the issuer's links in two statements, and writes in three batched statements. The decisions per filing are unchanged.

Benchmark on PostgreSQL 16, through a TCP proxy adding 120 ms each way, upserting 256 filings:

| Code | Statements | Time |
|---|---|---|
| `4aeabc6` (before) | 1,026 | 250 s |
| `495b84b` (after) | 5–6 | 1.8–2.0 s |

The workflow's time budget went from 120 to 300 minutes and the job timeout from 150 to 345 minutes. The rest of an issuer's work still takes about a minute.

Validation:
* CI 5/5 on the PR head and on `main` (run 47286220808);
* the full suite on local PostgreSQL 16: 6,815 passed.

Run 47280044395 itself ran the pre-fix code that it had checked out. Section 5 covers how it ended.

## 5. The cancel of run 47280044395 and its lock: PR #77

To start the fixed code sooner, this automation cancelled run 47280044395 at 07:37:12. By then it had checked 20 issuers, all `succeeded`.

The cancel did not release the monitor's lock:
* GitHub signals a cancelled step's shell (SIGINT, then SIGTERM), not the shell's children, and then kills the children;
* so the monitor never reached the code that releases its lock row (`daily-sec-monitor:run:2`);
* the row stayed `running` until its lease ran out at 08:37:03. Any run started before then would have been refused (`in_progress`).

So cancelling delayed the next full run by about an hour; it did not save time. The next run swept the row to `dead_letter` at 08:40:07, as designed for a crashed run.

Fix: PR #77, merge commit `d9add90` (merged 07:47:51).
* The run step now starts the monitor in the background and traps INT and TERM.
* On the first signal it forwards one SIGTERM to the monitor and waits for it to exit.
* The monitor's SIGTERM handling releases the lock.
* A test runs the real step script with a stub monitor, sends SIGINT and then SIGTERM, and expects the monitor to see one SIGTERM, release, and exit 143.

A dry run (47292946317, below) then ran the new step on `d9add90` and succeeded.

## 6. Other runs on 4 December, dispatched from the owner's account by another session

Up to 11:40 this automation dispatched two runs on 4 December: 47280044395 (06:16) and 47299479987 (08:39). At 11:48 it dispatched a third, the limited PR #78 check 47328539756 (section 8.4). The other runs at `d9add90` were dispatched from the owner's account:

*Attribution (added 12:20 UTC).* Every dispatch, this automation's included, uses the owner's account, so GitHub does not show which session started a run. The parallel session's record, merged as PR #79 (`REMEDIATION_AND_VALIDATION.md` §4), says that session dispatched run 47299476968 (08:39:39) and run 47300364953 (08:45:47), and sent the cancel for 47300364953 at 11:20:17. It lists dry run 47292946317 as its "Stage 0". Where this file says "the owner" for those three runs, read "a session working for the owner, under the owner's account".

| Run | Created | Inputs | Result |
|---|---|---|---|
| 47292946317 | 07:54:04 | `mode: dry-run` | `daily_finished` `succeeded` at 07:54:30; no lock, no SEC request, no write |
| 47299476968 | 08:39:40 | `mode: run`, `max_issuers: 3`, `no_downstream: true` | Lock `daily-sec-monitor:run:3`, scope `limited`; CIKs 0000002969, 0000005981, 0000009326 `succeeded` with `no_change`; `succeeded` at 08:43:41 |
| 47300364953 | 08:45:49 | not visible until it starts | queued behind run 47299479987 (the workflow's concurrency group) |

Run 47299476968 swept the expired `run:2` lock. The full run below was queued behind it and took its lock at 08:44:10.

## 7. PR #78: the Company Facts projection (merged; exercised in production by a limited run, section 8.4)

In the full run (section 8), issuers whose Company Facts snapshot was projected took about 170 s each, against about 70 s for the others. CIKs 0000744187, 0000875582, 0000880242 and 0000883107 are examples: 2,780–3,154 facts and about 65 distinct accessions each.

The projection resolved each distinct accession with its own `FilingRegistry.get_filing`, about six round trips each. PR #78 resolves them all in one registry read.

| | |
|---|---|
| Merge commit | `b71d938` (merged 10:02:50) |
| CI | Python CI run 47310928523 on the PR head `7941e4a` and run 47312205851 on `b71d938`: 5 of 5 jobs each |
| Local | full suite on PostgreSQL 16: 6,821 passed |
| Benchmark | PostgreSQL 16 through a proxy adding 120 ms each way, Air Products Company Facts fixture (666 facts, 15 accessions): 47 statements / 23.8 s before, 3 statements / 2.2 s after |

*(Update, 11:52 UTC: the limited run 47328539756 on `b71d938` exercised it; see section 8.4. The three bullets below describe the state before that run.)*

**Not exercised in production yet.**
* Run 47299479987 was dispatched at `d9add90`, before PR #78. Its projection times are the "before" figures above, not evidence for PR #78.
* The first production run on `b71d938` or later is the next one created after the queued run 47300364953, which is also pinned to `d9add90`.
* Its job log will show the per-issuer times. Section 9 says what is still to be observed.

## 8. First full production run: run 47299479987 — succeeded

| | |
|---|---|
| Dispatched by | this automation, 08:39:42 (`mode: run`, all issuers, downstream on, no force, no reprojection) |
| Revision | `d9add90`: PRs #76 and #77, **not** PR #78 |
| Queued | behind the owner's run 47299476968; the job started at 08:43:49 |
| Lock | `daily-sec-monitor:run:4`, scope `full`, acquired 08:44:10.796. The lease was renewed throughout. The lock was released `succeeded` at 11:18:41.151 |
| Result | `{"event": "daily_finished", "status": "succeeded", "run_id": "26c488a6-…"}` at 11:18:42; job conclusion `success` (11:18:45) |
| Duration | monitor 154.5 min (lock to `daily_finished`); job 2 h 35 min (08:43:49–11:18:45); time budget 300 min |
| Report | artifact `daily-sec-monitor-47299479987` (id 15837186359, 29,611 bytes, digest `sha256:00a73863…3db470`, kept 90 days). This automation cannot download artifacts: GitHub redirects to a blob host that its proxy refuses. The figures below come from the job log and the database, not from the artifact |

### Issuers: 107 of 107 succeeded, 0 failed

Three lists are the same 107 CIKs, with no difference in either direction:
* the 107 eligible issuers of the before snapshot;
* the issuers with an `availability_run` inside the lock window;
* the 107 `issuer` events of the job log.

Every check is `run_status = succeeded`, and the job log has no `ERROR` or `WARNING` line.

| Published tier | Issuers | Note |
|---|---|---|
| A | 97 | |
| B | 8 | unchanged from their previous checks (missing core concept or period inconsistency; Purebase quarterly overdue) |
| C | 1 | Enlightify Inc. (0000857949), unchanged: no periodic report in the window |
| `REVIEW_REQUIRED` | 1 | Luxfer Holdings PLC (0001096056), **A → REVIEW_REQUIRED**, reasons `DEREGISTERED`, `IDENTITY_REVIEW`. Its issuer row is now `sec_reporting_status = deregistered`, so **106 issuers are eligible after the run** (as for Magnera Corp, 0000041719, earlier on 4 December) |

Changes reported by the monitor:
* 79 issuers `submissions_snapshot_changed`;
* 15 issuers `new_filings`: 16 new 8-K filings, and no new 10-K;
* 1 issuer `companyfacts_changed`;
* 1 issuer `tier_changed`;
* 28 issuers no change.

### Writes, attributed by the lock window

`attribution_by_lock_window.sql` / `.json` count each declared table's rows by their own timestamps inside each run's lock window. Inserted rows keep their timestamps, so these counts do not depend on when a snapshot was taken.

| Table | run:4 (this run) |
|---|---|
| `availability_run` | 107 (107 issuers, all `succeeded`) |
| `sec_request_log` | 214: 107 submissions + 107 Company Facts, all HTTP 200 (mean 127 ms and 484 ms) |
| `ingestion_event` | 424: 212 `parse/succeeded`, 212 `store/skipped` |
| `source_artifact` / `storage_location` | 65 / 65: new content only; 64 submissions JSON, 1 Company Facts JSON |
| `filing` / `filing_issuer` | 16 / 16 (8-K) |
| `financial_fact` | 3 inserted; 43,592 refreshed (`last_seen_at`) across 16 issuers; 0 conflicted |
| `ingestion_job` | 1: its own lock row. No `filing_ingest` or `index_build` job |
| `issuer_eligibility_decision` | 0 |
| `document_chunk` | 0 |

The 16 projected issuers: 15 because new filings were registered, and 0000875582 because its snapshot had not been projected yet.

### Downstream, ingestion and the index

* No new latest original 10-K appeared, so by the corpus rule nothing was ingested and no index build ran: no `filing_ingest` or `index_build` job exists.
* `document_section`, `document_chunk`, `chunk_index_entry`, `dense_unit`, `dense_unit_plan` and `chunker_config` row counts are unchanged.
* `index_manifest` is identical before and after. The serving index is `c2_v1_e2` / `cii_prod_c2_v1_e2`, with 17,323 points as recorded at 2026-11-30 02:31:57.
* The workflow's Qdrant write gate names that same collection.
* Qdrant itself was not queried: this automation holds no Qdrant credentials. The monitor writes Qdrant points only inside an index build, and none ran. The live retrieval check (section 8.3) exercises the serving index through the production application.

### Per-issuer time on `d9add90`

From consecutive `issuer` event timestamps:

| Issuers | n | Median | Mean | Range | Total |
|---|---|---|---|---|---|
| with a Company Facts projection | 16 | 161 s | 148 s | 77–174 s | 39.5 min |
| without | 91 | 72 s | 71 s | 49–78 s | 108.2 min |

After the last issuer (11:12:00) the monitor spent 6.7 min until `daily_finished`, with no downstream job to run. That time went to re-reading each issuer's stored state, from which the day's status is derived (`issuer_state` for each of the 107 issuers), at about 3.8 s each. The closing phase works; it is a candidate for the same batching as PRs #76 and #78, not a defect.

### 8.1 Snapshots and attribution

| File | Captured | Attributable to run 47299479987 alone? |
|---|---|---|
| `snapshot_before_fixed_full_20261204T0838Z.json` | 08:39:21 | It is the state before run 47299479987, but it also precedes the owner's limited run 47299476968 (08:40:09–08:43:40) |
| `snapshot_after_fixed_full_20261204T1118Z.json` | counts read just after 11:18:44; `captured_at` 11:19:30 | **No.** The owner's queued run 47300364953 took lock `run:5` at 11:19:12 and made its first SEC request at 11:19:18, while this snapshot was being read. The snapshot tool sends each query separately, so its table counts predate `run:5` and its maxima do not. Kept unchanged as evidence |
| `snapshot_after_quiescent_20261204T1126Z.json` | 11:27:39 | End state after all three runs (run:3, run:4, run:5). No job was running or queued before it, and no lock row was created during it |

The comparisons (`compare_before0838_after1118.*`, `compare_before0838_quiescent1127.*`) apply the availability-only refresh's rules. So `financial_fact` and `ingestion_job` show as "unexpected"; both are in the monitor's declared write set (Company Facts projection; one lock row per run).

Every delta from the before snapshot to the quiescent end state is the sum of the three lock windows:

| Table | Delta | run:3 + run:4 + run:5 |
|---|---|---|
| `availability_run` | +111 | 3 + 107 + 1 |
| `sec_request_log` | +223 | 6 + 214 + 3 |
| `ingestion_event` | +440 | 12 + 424 + 4 |
| `ingestion_job` | +3 | 1 + 1 + 1 |
| `filing`, `filing_issuer`, `source_artifact`, `storage_location`, `financial_fact` | +16, +16, +65, +65, +3 | 0 + all + 0 |

The schema (`0018`) and all 23 tables outside the declared write set are unchanged.

### 8.2 Run 47300364953 (parallel session, queued) and PR #77 in production

The owner's queued run started at 11:18:51, after run 47299479987 finished:
* inputs `mode: run`, `max_issuers: 10`, `no_downstream: true`, at `d9add90`;
* lock `run:5` at 11:19:12;
* CIK 0000002969 `succeeded` (`no_change`) at 11:20:08.

It was then cancelled from the owner's account; this automation issued no cancel for it. PR #79's record says its session sent the cancel at 11:20:17, deliberately, to verify PR #77.
* The monitor received the forwarded signal, completed its lock row as `failed` at 11:20:19 and printed `daily_finished` `failed` at 11:20:20.
* GitHub logged the cancel at 11:20:21.

This is PR #77's behaviour in production: a cancelled run released its own lock within two seconds. The day's full run had already succeeded, so the day stays done.

### 8.3 Live application check after the run

The browser check `tools/ui_browser_check.js` ran against https://cii-web.onrender.com (desktop, 1440 px) after the run, in `live_retrieval_check/`. It acts as an ordinary visitor and writes nothing beyond the visitor's own redacted question records.

| Attempt | Finished (UTC) | Result | Note |
|---|---|---|---|
| 1 | 11:30 | stopped | Render cold start; the page did not answer within the checker's wait (`run_attempt1_coldstart.txt`) |
| 2 | 11:32 | 24 of 25 | Industry question answered: 12 filing facts, 12 sec.gov source links. Failed: "a company can be picked from Scope & filters" (`results_attempt2.json`, `desktop_attempt2/`) |
| 3 | 11:38 | 24 of 25 | Same: 9 filing facts, 12 sec.gov links; the same check failed (`results_attempt3.json`, `desktop_attempt3/`) |
| 4 | 11:42 | **25 of 25** | After the checker fix below: 13 filing facts, 14 sec.gov links; AdvanSix picked; company answer "Answered" with 7 filing facts; no console errors (`results.json`, `desktop/`, `run_attempt4_skeleton_wait.txt`) |

**Cause of the failed check: the checker, not the application.** The screenshot `desktop_attempt3/04-scope-and-filters.png` shows the popover's company picker and filters as grey loading placeholders (Streamlit skeletons) at the moment the checker looked for the picker. A separate probe (`picker_probe_popover.png`, `picker_probe_picked.png`) polled after opening the menu: 7 skeletons at first, the 3 multiselect inputs about 2 s later, and a company could then be picked. The checker waited only for Streamlit's run-status widget, which does not cover this. It now also waits up to 30 s for the popover's skeletons to go; it checks the same thing as before. The same step had failed intermittently on 30 November (passes 2 and 3), which this explains.

**The overdue notice is gone from live answers.** A further probe asked the industry question at 11:44 UTC (run `52d742e7-40da-4568-910e-6505d316892a`, answered in 56 s) and saved the whole conversation text (`notice_probe_answer_1144Z.txt`). The application draws the availability notice, titled "Availability check overdue", above the sources whenever a cited issuer's last successful check is older than 48 hours (`app/components/answer.py`, `availability_notice`). The text contains no "overdue" at all. Before the run, the status documents recorded the notice on every answer, because the last checks dated from 29–30 November.

The industry answers were labelled "Partial answer" by the application's own grading in attempts 2–4; the company answer was "Answered". This is answer-quality behaviour of the deployed revision `59e2b23`, unchanged by the monitor.

### 8.4 PR #78 in production: limited run 47328539756 on `b71d938`

Dispatched by this automation after no run was queued or running, with read-only snapshots either side. Its inputs: `mode: run`, `max_issuers: 1`, `no_downstream: true`, `reproject_companyfacts: true`, `force_rerun: false`. The one issuer is the first by CIK, Air Products (0000002969): 4,385 facts across 71 accessions. Its facts had last been refreshed on 29 November, so the run reprojected all of them.

| | |
|---|---|
| Run | 47328539756, `workflow_dispatch`, head `b71d938` (PR #78 merged); created 11:48:44, job 11:48:51–11:50:17, conclusion `success` |
| Lock | `daily-sec-monitor:run:6`, scope `limited`, subject `daily-sec-monitor:2026-12-04:limited`; acquired 11:49:11.785, released `succeeded` at 11:50:12.053 |
| Issuer | 0000002969 `succeeded`, decision `project_companyfacts: reprojection requested`; `daily_finished` `succeeded` |
| Facts | 4,385 of 4,385 refreshed (`last_seen_at` inside the lock window), 0 inserted, row count unchanged at 328,288 |
| Links | 2,593 facts have an accession registered in `filing`; all 2,593 link to that filing; 0 wrong or missing links; 0 links to an unregistered accession |
| Writes (snapshots 11:47:53 → 11:51:48) | `availability_run` +1, `ingestion_event` +4, `sec_request_log` +2, `ingestion_job` +1 (the lock row), `financial_fact` refreshed in place. No `source_artifact` or `storage_location` row: the Company Facts content was unchanged. Schema 0018, `index_manifest`, chunk, corpus and evaluation tables unchanged (`compare_pr78_limited_1147_1151.md`). The tool marks `financial_fact` and `ingestion_job` as FAIL because it applies the availability-only rules; both are in the monitor's declared write set. |
| Log | inputs and monitor events: `run_47328539756_pr78_events.txt`; no `ERROR` or `WARNING` event |

The parallel session recorded the same run independently in PR #81: `events_run9_47328539756.jsonl`, a snapshot at 12:00 UTC (`snapshot_after_run9_20261204T1200Z.json`) and `compare_1121Z_to_1200Z.md`. Its figures agree with the table above: `financial_fact` row count 328,288 and value digest unchanged, `availability_run` +1, `sec_request_log` +2, `ingestion_event` +4, and `ingestion_job` +1 (lock row `succeeded`). That record says the run was "started under the owner's account, not by this audit". It was dispatched by this automation, under the owner's account like every other run.

**Time for the issuer** (log timestamps, lock acquired → `issuer` event):

| Run | Revision | Air Products | Work |
|---|---|---|---|
| 47299479987 (full run) | `d9add90` | 75.1 s | no change, no projection; the first issuer of the run |
| 47300364953 (parallel session, limited) | `d9add90` | 54.6 s | no change, no projection |
| **47328539756** | **`b71d938`** | **58.9 s** | **all 4,385 facts reprojected** |

On `d9add90`, issuers of similar size whose snapshot was projected took 159–162 s: Sherwin-Williams (4,478 facts, 70 accessions) 162.0 s; Minerals Technologies (4,299, 66) 159.2 s. That is about 90 s more than an issuer without projection. On `b71d938` the projection added about 4 s to the same issuer's no-change time.

**What this shows and what it does not.** PR #78's batched accession lookup ran in production, linked every fact as before, and removed nearly all of the projection's cost for a large issuer. It is one issuer in one run; the comparison issuers are different companies, and runner and network timing vary. A full run with many projections on `b71d938` has not happened yet.

## 9. What is not yet evidenced

| Item | Status on 4 December 2026, 11:55 UTC |
|---|---|
| **Scheduled execution** | **Not evidenced.** The workflow (id 440004076) is `active` on `main` with `cron: "30 0 * * *"`. The Actions API lists **zero** runs with event `schedule`, for this workflow and for the whole repository. GitHub did not create a run for the 4 December 00:30 UTC slot (the workflow is on `main` since PR #65, merged 3 December 21:29 UTC). The next slot is **5 December 00:30 UTC**, on `main` at `b71d938` or later. Every run in this file is a manual `workflow_dispatch`, which does not show that the schedule works |
| PR #78 in production | **Exercised in a limited run** (section 8.4): one issuer, 4,385 facts reprojected in 58.9 s with every link correct. Not yet exercised at scale: no full run on `b71d938` or later has happened. |
| **Recurring reliability** | **Not evidenced.** One full run succeeded. A single success does not show that the daily schedule fires, that runs keep fitting the budget on busy filing days, or that a new 10-K is ingested and indexed by the monitor in production (no 10-K arrived on 4 December, so the ingest and index path ran only in the offline tests) |
| Qdrant, directly | Not queried (no credentials in this automation). The database's index tables are unchanged and no index build ran |

A follow-up check is scheduled for 5 December 01:15 UTC. It reads the Actions API for a `schedule` run and records its id, commit, start and outcome. It will not dispatch a manual run to stand in for the scheduled one.

## 10. Documents and PDFs

The status documents and the three submission PDFs were updated from this evidence on 4 December 2026. The submission files' SHA-256 values are in `capstone/submission/release_manifest.md`, prepared by PR #79 and revised by PR #81 after section 8.4's run. PR #80 rebuilt only the technical report, to correct its R10 row, and updated those two hashes (report PDF and HTML source); the guide and overview PDFs are PR #81's files. The sealed root `SHA256SUMS.json` is unchanged.
