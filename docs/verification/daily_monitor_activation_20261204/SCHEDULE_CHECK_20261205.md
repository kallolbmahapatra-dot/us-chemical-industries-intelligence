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

## Status after this check

| Category | Status |
|---|---|
| `schedule` event created by GitHub | **Yes, once**: run 47344067866, off-slot (13:28 UTC on 4 December); `skipped`, with no sync work |
| Scheduled full sync | **Not evidenced.** None for the 4 December slot; none yet for the 5 December slot (as of 01:16 UTC) |
| Recurring reliability | **Not established** |
| Data freshness | Unchanged since 4 December. Each eligible issuer's latest successful check falls between 08:45:55 and 11:11:14 UTC on 4 December; Air Products was checked again at 11:49:35 (run #9). If no run checks them again, the 48-hour notice returns from about 08:46 UTC on 6 December. The two older latest checks are CS Diagnostics Corp (30 November) and Magnera Corp (deregistered); neither is in the eligible set |

A manual run was not dispatched to stand in for the scheduled one.

## Follow-up

Next read-only check: 5 December 03:30 UTC. If GitHub created the run late, that check records its id, head, timestamps and outcome. If the run has finished by then, it also records the lock, issuer and `daily_finished` events and the per-issuer times. This would be the first full run on code that includes PR #78.
