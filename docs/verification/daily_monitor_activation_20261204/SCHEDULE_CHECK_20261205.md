# Daily SEC monitor: scheduled-run check, 5 December 2026

Applies to: `ACTIVATION_EVIDENCE.md` §9 (scheduled execution) and `SCHEDULE_EVENT_ADDENDUM_20261205.md`.
This file only adds to them; both are left unchanged.
Method: read-only. Sources are the GitHub Actions REST API, the job log, and SQL through the Supabase Management API's read-only endpoint. No run was dispatched, cancelled or re-run.

## Check at 01:16 UTC (46 minutes after the 00:30 UTC slot)

### 5 December slot: no run created

| Check | Result (01:16–01:18 UTC) |
|---|---|
| `GET actions/workflows/440004076/runs?event=schedule` | `total_count` 1: run 47344067866 (below). Nothing created at or after 2026-12-05T00:00:00Z |
| `GET actions/runs?event=schedule` (whole repository) | `total_count` 1, the same run |
| All runs of the workflow | Latest is #10 (47344067866); no run #11 |
| Monitor lock rows (`cii.ingestion_job`, `requested_by = 'daily-monitor:lock'`) | 6 rows, all for `daily-sec-monitor:2026-12-04[:limited]`; none for 2026-12-05 |
| `cii.availability_run` | 271 rows; latest `check_time` 2026-12-04 11:49:35 UTC; 0 rows on 5 December |

**Result:** GitHub has not created a run for the 5 December 00:30 UTC slot (as of 01:16 UTC), and no scheduled full sync has run. GitHub documents that `schedule` events can be delayed under high load. A late run is therefore still possible, and the follow-up check below looks for one.

### Run 47344067866 (`schedule`, 4 December 13:28 UTC), checked independently

| Field | Value |
|---|---|
| Event, run number | `schedule`, #10, attempt 1 |
| Head | `638dfe07eefb463ca6464163e61a98583157749b` on `main` (merge of PR #80) |
| Created, started | 2026-12-04 13:28:12 UTC |
| Job | `monitor` 13:28:18–13:28:44, `success`; the "Run the daily monitor" step took 11 s (13:28:28–13:28:39) |
| Inputs | `INPUT_MODE: run`; every other input empty (the schedule passes no inputs) |
| Monitor events | `lock` `already_done`, day `daily-sec-monitor:2026-12-04`, scope `full`, job `fd0d6e09-42a4-44bc-9b98-9115f56ca4b8`; then `daily_finished` `skipped` |
| The job it found | `fd0d6e09…` is `daily-sec-monitor:run:4`, the lock of full run 47299479987 (08:44:10–11:18:41, `succeeded`) |
| Production writes | None: no new lock row (6 before and after), no availability check after 11:49 UTC on 4 December |
| `actor`, `triggering_actor` | `kallolbmahapatra-dot` (the owner), both |

This agrees with `SCHEDULE_EVENT_ADDENDUM_20261205.md`. GitHub's scheduler did create a run. It was not at a slot of `cron: "30 0 * * *"`, and the run did no sync work.

## Scheduling identity and activation (investigation)

| Item | Finding |
|---|---|
| Workflow state | `active`; path `.github/workflows/daily-sec-monitor.yml`; created 2026-12-03 18:46:25 UTC, `updated_at` 2026-12-03 21:29:25 UTC |
| Default branch, latest commit | `main`; head `9ca9ab4` (pushed 2026-12-04 19:49:02 UTC, documentation only) |
| Workflow file on `main` | Last changed by `8d66328` (4 December 07:39 UTC, merged with PR #77 at 07:47 UTC). Unchanged by PRs #78–#81 and `9ca9ab4` |
| Cron line | `- cron: "30 0 * * *"` (06:00 Asia/Kolkata). It was written once, in `4558010` (3 December 18:46 UTC, GitHub account `claude`), and has not been changed since |
| Identity of the scheduled run | Run 47344067866 acts as `kallolbmahapatra-dot`, the owner, not as `claude`. The earlier hypothesis was that GitHub ties the schedule to the account that wrote the cron line and so may not create runs. This run does not support it, at least as of 13:28 UTC on 4 December. Whether the owner disabled and re-enabled the workflow (the recommended owner action) cannot be seen through the API available here |
| Repository activity | Public; pushes on 4 December. GitHub's 60-day inactivity rule does not apply |
| Timing of run 47344067866 | Created 1 h 0 min 2 s after `638dfe0` reached `main` (12:28:10 UTC). The later push at 19:49 UTC was not followed by such a run. Cause unknown; recorded only as an observation |
| GitHub status page | Not reachable from this container (proxy refusal), so incidents affecting Actions schedules could not be checked |

## Status after the 01:16 UTC check

| Category | Status |
|---|---|
| `schedule` event created by GitHub | **Yes, once**: run 47344067866, off-slot (13:28 UTC on 4 December); `skipped`, with no sync work |
| Scheduled full sync | **Not evidenced.** None for the 4 December slot; none yet for the 5 December slot (as of 01:16 UTC) |
| Recurring reliability | **Not established** |
| Data freshness | Unchanged since 4 December. Each eligible issuer's latest successful check falls between 08:45:55 and 11:11:14 UTC on 4 December; Air Products was checked again at 11:49:35 (run #9). If no run checks them again, the 48-hour notice returns from about 08:46 UTC on 6 December. The two older latest checks are CS Diagnostics Corp (30 November) and Magnera Corp (deregistered); neither is in the eligible set |

A manual run was not dispatched to stand in for the scheduled one.

## Follow-up check at 03:30 UTC (3 hours after the slot)

| Check | Result (03:30:38–03:30:50 UTC) |
|---|---|
| `GET actions/workflows/440004076/runs?event=schedule` | `total_count` 1: still only run 47344067866. Nothing created at or after 2026-12-05T00:00:00Z |
| `GET actions/runs?event=schedule` (whole repository) | `total_count` 1 |
| All runs of the workflow | Latest is still #10 |
| Workflow state, `main` | `active`, `updated_at` unchanged (2026-12-03 21:29:25 UTC); `main` still at `9ca9ab4` |
| Monitor lock rows | 6, none for 2026-12-05 |
| `cii.availability_run` | 271 rows; latest `check_time` still 2026-12-04 11:49:35 UTC |

**Result:** GitHub did not create a run for the 5 December 00:30 UTC slot, either on time or within the following 3 hours. Together with the 4 December slot, that makes two consecutive slots without a scheduled run.

The workflow's trigger block was checked again. It has `schedule` with the single entry `cron: "30 0 * * *"`, and `workflow_dispatch`. It has no branch filter. The concurrency group is `daily-sec-monitor` with `cancel-in-progress: false`. A protected environment would leave a run waiting rather than prevent it from being created. None of these explains a run that was never created.

Remaining explanations, none of them provable from here:
- GitHub dropped the scheduled events. Its documentation says scheduled runs can be delayed, or dropped, at times of high load.
- Something about how the schedule was registered. The cron line was written by the `claude` commit identity, although the one scheduled run acted as the owner.

The repository audit log, which would show whether and when the workflow was disabled or re-enabled, cannot be read through the API available to this automation.

## Status after the 03:30 UTC check

| Category | Status |
|---|---|
| `schedule` event created by GitHub | Once, off-slot (run 47344067866, 4 December 13:28 UTC, `skipped`) |
| Scheduled full sync | **Not evidenced.** No run for the 4 December slot or the 5 December slot |
| Recurring reliability | **Not established** |
| Data freshness | Unchanged. The 48-hour notice returns from about 08:46 UTC on 6 December unless a run checks the issuers again |

A manual run was not dispatched to stand in for the scheduled one. The next scheduled slot is 6 December 00:30 UTC.

## Later on 5 December: scheduled run 47497677445, a full sync (found at 13:00 UTC)

GitHub created this run for the workflow's schedule 7 h 40 min after the 00:30 UTC slot. Found and checked read-only at 13:00–13:05 UTC. No run was dispatched to stand in for it, and none was needed: the run completed the day's full sync. A manual `run` afterwards would only have found the day complete and skipped (`already_done`), as run 47344067866 did on 4 December.

| Field | Value |
|---|---|
| Event, run number | `schedule`, #11, attempt 1; `actor` and `triggering_actor` `kallolbmahapatra-dot` |
| Head | `ffa6af14ddf57b45bb95f31b9f804cf1507636c7` on `main` (merge of PR #83; application code as at `b71d938`, so PR #78 included) |
| Created, job | Created 2026-12-05 08:09:56 UTC. Job `monitor` 08:10:02–09:47:19, `success`; the "Run the daily monitor" step ran 08:10:12–09:47:15 |
| Inputs | `INPUT_MODE: run`; all others empty (the schedule passes no inputs): every issuer, downstream on |
| Lock | `daily-sec-monitor:run:7`, scope `full`, subject `daily-sec-monitor:2026-12-05`, job `3ff70eae-d497-4726-982c-95d5a7b78865`. Acquired 08:10:24.545, released `succeeded` at 09:47:14.211 |
| Issuers | 106 `issuer` events (every eligible issuer), 106 `succeeded`, 0 failed. Changes: 24 issuers with a changed submissions snapshot, 5 with new filings (1 also with changed Company Facts, 1 with a new amendment). Decisions: 82 `no_change`, 19 `recorded`, 5 `project_companyfacts: new filings registered`. The 5 new filings needed no ingest ("corpus rule ingests only the latest original 10-K") |
| Finish | `daily_finished` `succeeded`, run id `41274fd0-8a39-4f79-9187-2c73d364cac7` |
| Duration | Lock to `daily_finished`: 96.8 min. Per issuer: mean 52.1 s, median 51.6 s, maximum 75.5 s. Full run 47299479987 on `d9add90`: 154.5 min, 83 s per issuer |
| PR #78 at scale | The 5 issuers whose Company Facts were projected took 56.0–75.5 s (Air Products 62.2 s). Comparable projected issuers on `d9add90` took 159–162 s (`ACTIVATION_EVIDENCE.md` §8.4) |

### Writes (read-only snapshots 2026-12-04 14:08 → 2026-12-05 13:02:26 UTC)

The before-snapshot is `docs/verification/manual_sync_20261204/snapshot_closing_20261204T1408Z.json`, the last one taken before the run. The after-snapshot is `snapshot_after_scheduled_run11_20261205T1305Z.json`. The tool's comparison is `compare_1408Z_to_run11_1305Z.md`, unedited:
- **Refresh:** `refresh_verdict COMPLETE`, 106 of 106 eligible issuers refreshed, 0 overdue after.
- **Changed tables:**
  - `availability_run` +106 (all `succeeded`)
  - `sec_request_log` +214 (all HTTP 200)
  - `ingestion_event` +423
  - `source_artifact` and `storage_location` +27 each
  - `filing` and `filing_issuer` +5 each
  - `filing_header_filer` +1
  - `financial_fact` +47 (the 5 projections)
  - `ingestion_job` +1 (the lock row)
- **Unchanged:** schema version (no migration); `index_manifest` rows identical (no index build or activation); 23 other must-not-change tables, including the chunk, corpus and evaluation tables.
- **Safety verdict:** the tool reports `FAIL` only for `financial_fact` and `ingestion_job`, because it applies the availability-only rules. Both are in the monitor's declared write set.

**Attribution by lock window** (`attribution_run11_lock_window.{sql,json}`): every row counted above has its timestamp inside run:7's lock window (08:10:24–09:47:14 UTC). The counts for the lock window and for the whole interval between the snapshots are identical, so nothing else wrote these tables in that interval. The window also contains 0 eligibility decisions and 0 new document chunks.

### Status after run 47497677445

| Category | Status |
|---|---|
| Scheduled full sync | **Evidenced once**: run 47497677445 on 5 December, 106 of 106 issuers, lock released `succeeded`, every write in the declared write set |
| Punctuality | **Not met.** It was created 7 h 40 min after the 00:30 UTC (06:00 IST) slot. The 4 December slot produced no on-time run; the only `schedule` run that day came at 13:28 UTC |
| PR #78 in a full run | **Exercised**: 5 projections at 56–75.5 s each; run 96.8 min against 154.5 min |
| Recurring reliability | **Not established**: one scheduled full sync, created late |
| Data freshness | **Current**: all 106 eligible issuers checked between 08:10:51 and 09:41:56 UTC on 5 December; 0 overdue. Without another run, the 48-hour notice would return from about 08:11 UTC on 7 December |
| New 10-K ingest and index in production | Not exercised (no new latest original 10-K) |

## Schedule re-registered from the owner's account (5 December, 13:06 UTC)

Before this, the workflow's `updated_at` was still 2026-12-03 21:29:25 UTC. So it had not been disabled and re-enabled since it reached `main`. The owner asked this automation to fix the scheduler. It used the Actions REST API, whose token acts as `kallolbmahapatra-dot` (`GET /user`), at a time when no run was in progress, queued, waiting or pending:

| Time (UTC) | Call | Response | Workflow state afterwards |
|---|---|---|---|
| 13:06:22 | `PUT actions/workflows/440004076/enable` (permission check on the active workflow) | 204 | `active`, `updated_at` 13:06:24 |
| 13:06:35 | `PUT …/disable` | 204 | `disabled_manually` |
| 13:06:36 | `PUT …/enable` | 204 | `active`, `updated_at` 13:06:36 |

Effect: the workflow was re-enabled by the owner's account. GitHub's documentation says notifications for scheduled runs go to the account that last changed the cron line or, after a disable and re-enable, to the account that re-enabled the workflow. It could not be re-read here: docs.github.com does not resolve from this container. Failure e-mails are therefore expected to go to the owner from now on; the first failed scheduled run would confirm it. The cron line, the workflow file and the approved time (00:30 UTC, 06:00 IST) are unchanged.

What this cannot fix: when GitHub starts a scheduled run. Runs were created 7 h 40 min late on 5 December, and no on-time run appeared on 4 December. GitHub documents that scheduled runs can be delayed or dropped under load, and no workflow setting guarantees punctuality. The monitor tolerates lateness: the day's lock makes any later or second run that day skip, and the 48-hour freshness window covers a run that starts late. Whether the 6 December run is created on time will be checked read-only after its slot.

No manual run was dispatched. The day's full sync had already been completed by run 47497677445, so a manual `run` would only have skipped.

## Cron line re-committed from the owner's account (5 December)

The owner asked for the cron line to be registered to their account rather than to `claude`. The original line, `- cron: "30 0 * * *"`, was written in `4558010` by the `claude` commit identity. GitHub ties a schedule to the account that last changed the cron line, so the line had to change.

The schedule itself stays the same. The expression is now `30 0 * * 0-6`: day of week 0–6 is Sunday to Saturday, the same as `*`, so the run is still 00:30 UTC (06:00 IST) every day.

| Commit | Author and committer | Change |
|---|---|---|
| `06207c8` | Claude (this automation) | `tests/unit/deploy/test_daily_monitor_workflow.py`: the pinned expression becomes `"30 0 * * 0-6"`; the test still checks the exact expression |
| `d2fcf2c` | `kallolbmahapatra-dot` (no-reply address `347570271+kallolbmahapatra-dot@users.noreply.github.com`; GitHub links author and committer to that account) | `.github/workflows/daily-sec-monitor.yml`: only the cron line and its comment |

How it was made:
- The contents API refused writes from this container, so `d2fcf2c` was made with git and pushed. Pushes from this container appear in the repository's events as `kallolbmahapatra-dot`.
- The commit is unsigned, so GitHub shows it as "Unverified".
- The pull request is merged through the API, which also acts as `kallolbmahapatra-dot`.

Before pushing, the new workflow file was checked:
- it parses as YAML;
- the 15 workflow checks pass;
- the triggers are still only `schedule` and `workflow_dispatch`, so the change cannot start a run by itself.

Whether GitHub now registers the schedule to the owner shows on the next scheduled run: its `actor`, and notification delivery if it fails. Punctuality is a separate matter, and this change does not affect it.
