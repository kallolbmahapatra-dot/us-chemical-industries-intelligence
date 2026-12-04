# Daily SEC monitor: production activation evidence (4 December 2026)

Workflow: `.github/workflows/daily-sec-monitor.yml` (id 440004076) on `main`. Every run below ran in the GitHub environment `production-monitor`. Times are UTC; IST = UTC + 5:30.

Evidence sources:
* the GitHub Actions run records and job logs, quoted as the logs print them;
* read-only production snapshots taken through the Supabase Management API's read-only query endpoint (`tools/availability_refresh_evidence.py snapshot --supabase-project …`);
* read-only `SELECT` queries on `cii.availability_run`, `cii.filing`, `cii.sec_request_log`, `cii.ingestion_event` and `cii.ingestion_job`.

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

## 6. Other runs on 4 December, dispatched from the owner's account

This automation dispatched only two runs on 4 December: 47280044395 (06:16) and 47299479987 (08:39). The other runs at `d9add90` were dispatched from the owner's account:

| Run | Created | Inputs | Result |
|---|---|---|---|
| 47292946317 | 07:54:04 | `mode: dry-run` | `daily_finished` `succeeded` at 07:54:30; no lock, no SEC request, no write |
| 47299476968 | 08:39:40 | `mode: run`, `max_issuers: 3`, `no_downstream: true` | Lock `daily-sec-monitor:run:3`, scope `limited`; CIKs 0000002969, 0000005981, 0000009326 `succeeded` with `no_change`; `succeeded` at 08:43:41 |
| 47300364953 | 08:45:49 | not visible until it starts | queued behind run 47299479987 (the workflow's concurrency group) |

Run 47299476968 swept the expired `run:2` lock. The full run below was queued behind it and took its lock at 08:44:10.

## 7. PR #78: the Company Facts projection (merged, not yet exercised in production)

In the full run (section 8), issuers whose Company Facts snapshot was projected took about 170 s each, against about 70 s for the others. CIKs 0000744187, 0000875582, 0000880242 and 0000883107 are examples: 2,780–3,154 facts and about 65 distinct accessions each.

The projection resolved each distinct accession with its own `FilingRegistry.get_filing`, about six round trips each. PR #78 resolves them all in one registry read.

| | |
|---|---|
| Merge commit | `b71d938` (merged 10:02:50) |
| CI | Python CI run 47310928523 on the PR head `7941e4a` and run 47312205851 on `b71d938`: 5 of 5 jobs each |
| Local | full suite on PostgreSQL 16: 6,821 passed |
| Benchmark | PostgreSQL 16 through a proxy adding 120 ms each way, Air Products Company Facts fixture (666 facts, 15 accessions): 47 statements / 23.8 s before, 3 statements / 2.2 s after |

**Not exercised in production yet.**
* Run 47299479987 was dispatched at `d9add90`, before PR #78. Its projection times are the "before" figures above, not evidence for PR #78.
* The first production run on `b71d938` or later is the next one created after the queued run 47300364953, which is also pinned to `d9add90`.
* Its job log will show the per-issuer times. Section 9 says what is still to be observed.
