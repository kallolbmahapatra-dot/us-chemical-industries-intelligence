# Manual production data sync: execution report (4 December 2026)

**Final status: NOT EXECUTED.** The owner withheld execution authorization at the gate.

| | |
|---|---|
| Execution ID | `cii-manual-sync-20261204-01` (operation ID; no daily-monitor `run_id` exists because nothing ran) |
| Commit | `638dfe07eefb463ca6464163e61a98583157749b` (`main`; branch `claude/sweet-edison-tijq30` at the same commit) |
| Preflight | 13:43–13:50 UTC, read-only (`manual-sync-preflight-report.md`) |
| Authorization gate | 13:50 UTC question to the owner; answer **"Do not execute"** |
| Closing read-only verification | 14:08:48 UTC snapshot; comparison with the 13:46:20 snapshot |
| Execution start / completion | **not applicable: not executed** |

## 1. Why it stopped

1. **Instruction conflict.** The request forbids triggering the daily monitor, but `cii.cli.daily_monitor` is the only approved end-to-end sync (SEC → change detection → Company Facts projection → latest 10-K ingest → incremental index build → validation). The availability-only refresh does no facts, ingestion or indexing. Bootstrap creates and activates indexes. Neither is a substitute.
2. **The day is already synced.** Today's full run (lock `daily-sec-monitor:run:4`, GitHub run 47299479987, 08:44:10–11:18:41 UTC, 107/107 issuers `succeeded`) closed the day key `daily-sec-monitor:2026-12-04`. Another full run needs `force_rerun: true`. The scheduled run 47344067866 at 13:28 UTC showed this: lock `already_done`, status `skipped`.
3. **No safe local path.** This container has no production credentials, and SEC refuses it (HTTP 403). Copying the 13 secrets from Render into the session was rejected as secret exposure.

The owner was asked to waive point 1 and authorize the force flag. They chose not to execute.

## 2. Metrics

None of these was measured, because no sync ran. Nothing is estimated in their place.

| Metric | Value |
|---|---|
| Issuer count (selected for a sync) | not executed. *Eligible at preflight: 106* |
| Filings discovered | not executed |
| Filings successfully retrieved | not executed |
| Filings processed (ingested / indexed) | not executed |
| Observations inserted (`financial_fact`) | not executed. Measured delta in the window: **0** |
| Observations updated | not executed. Measured delta in the window: **0** (`max(last_seen_at)` and value digest unchanged) |
| Records skipped / duplicates | not executed |
| Failures and warnings (sync) | not executed. See §4 for preflight findings |
| Reconciliation results | not executed. See `manual-sync-validation-results.md` for the read-only state checks |

## 3. Production writes made by this operation

**None.** Comparison of the 13:46:20 and 14:08:48 UTC snapshots (`compare_preflight_to_closing.md`):
* safety verdict **PASS**, no unexpected writes;
* every table in schema `cii` has delta **+0**, declared and ambient alike;
* `ingestion_job` has 6 rows before and after, with 0 queued or running;
* the newest `sec_request_log` row is 11:49:57 UTC (run:6) and the newest `availability_run` is 11:49:35 UTC;
* the Actions API lists 10 runs of the workflow before and after; no dispatch was made.

The comparison tool's exit code is 3 (refresh verdict NONE). That is the expected result when nothing runs, not a failure.

## 4. Findings and warnings

| # | Finding | Severity |
|---|---|---|
| F1 | The request's "do not trigger the daily monitor" conflicts with the only approved full-sync implementation. A future manual sync request must either allow the daily monitor (with `force_rerun` if the day's full run already succeeded) or be scoped to the availability-only refresh, which is not a full sync | blocking (decision) |
| F2 | **First `schedule` event observed:** run 47344067866, created 13:28:12 UTC on 4 Dec, at `638dfe0`, triggering actor the repository owner. It was skipped correctly (`already_done`, job `fd0d6e09-42a4-44bc-9b98-9115f56ca4b8`) and wrote no lock row. GitHub created it about 13 hours after the 00:30 UTC slot. No status document records it yet (`ACTIVATION_EVIDENCE.md` §9 still says zero `schedule` runs). This operation did not edit that sealed evidence | information |
| F3 | Repository migration head `0019` vs production `0018`. Documented as intentionally unapplied; the sync never uses it | information (compatible) |
| F4 | The `filing_ingest` → `index_build` path has never run in production (no new 10-K since activation). It is covered offline only | residual risk |
| F5 | SEC-side changes since 11:18 UTC are **unknown** (SEC refuses this container) | information |
| F6 | The web service runs `59e2b23`. Main has writer-side changes since then (PRs #76–#78), with no schema or contract change | information |

## 5. Recommendation

* Take no manual action today: the 08:44–11:18 UTC run is a complete, validated full sync of all eligible issuers.
* Let the scheduled run on **5 December at 00:30 UTC** (day key `2026-12-05`) do the next full sync. It will pick up today's EDGAR filings up to 19:30 ET. The planned 01:15 UTC verification is unchanged. Note that a `schedule` run (F2) now already exists, so that check should look for a run created after 5 Dec 00:00 UTC.
* If a specific filing must be in production before then, request a forced manual run explicitly ("daily monitor allowed, `force_rerun` authorized"). The prepared command and write set are in `manual-sync-preflight-report.md` §6.
