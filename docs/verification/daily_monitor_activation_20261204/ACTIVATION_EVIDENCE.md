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

Run 47280044395 itself ran the pre-fix code that it had checked out, and was left to finish within its budget. The workflow never cancels a running monitor.
