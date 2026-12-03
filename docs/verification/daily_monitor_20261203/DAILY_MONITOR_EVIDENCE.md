# Daily SEC change detection and conditional processing: evidence report (2026-12-03)

**Summary:** the daily monitor is implemented, independently reviewed, fixed and tested. Scheduled runs start once the owner activates the schedule:
1. merge into `main`;
2. add the secrets to the `production-monitor` environment.

No scheduled run has executed yet. Statuses: **COMPLETE — VERIFIED**, **PARTIAL**, **BLOCKED — OWNER ACTION REQUIRED**, **NOT STARTED**.

## Requirements

| Mandate requirement | Status | Evidence |
|---|---|---|
| Daily monitoring at 06:00 Asia/Kolkata (00:30 UTC) | **COMPLETE — VERIFIED** (offline) | cron `30 0 * * *` pinned by `tests/unit/deploy/test_daily_monitor_workflow.py`; GitHub accepts the workflow file: after the fix in `1e52b27`, no failed workflow-file run appears on push, and `actionlint` 1.7.12 is clean |
| Change detection (filings, amendments, latest 10-K, Company Facts, tier) | **COMPLETE — VERIFIED** (offline) | scenario tests 1–5 |
| Conditional processing (no change → nothing; new 10-K → ingest, index, search check; Company Facts → projection; amendments reported) | **COMPLETE — VERIFIED** (offline) | scenario tests 2–6, 22, 23 |
| Orchestration reliability (run ids, idempotency, duplicate prevention, concurrency, retries, recovery, no false success) | **COMPLETE — VERIFIED** (offline and PostgreSQL) | lock tests (in memory and on PostgreSQL); retry, interruption, orphan and crash tests; the outstanding-state check |
| Zero-cost scheduler evaluation | **COMPLETE — VERIFIED** | `docs/operations/scheduler_and_security.md`; GitHub Actions at a $0 spending limit |
| 24 test scenarios | **COMPLETE — VERIFIED** | numbered comments in `tests/integration_app/test_daily_monitor.py` (scenarios 1–24) |
| Independent review | **COMPLETE — VERIFIED** | 4 blockers, 8 major and 12 minor findings; every finding fixed or documented (table below) |
| PR against `main` with rationale, architecture, tests, security and deployment plan | **COMPLETE — VERIFIED** | [kallolbmahapatra-dot/us-chemical-industries-intelligence#65](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/65), open and ready for review |
| Merge with required checks and owner approval | **BLOCKED — OWNER ACTION REQUIRED** | the owner reviews, approves and merges |
| Deployment and one genuine scheduled execution | **BLOCKED — OWNER ACTION REQUIRED** | needs the merge and the environment secrets; the Render service needs no redeploy (the monitor runs in GitHub Actions) |
| Production before/after comparison | **BLOCKED — OWNER ACTION REQUIRED** | `tools/availability_refresh_evidence.py snapshot/compare` around the first scheduled run |
| Operations documents (4) | **COMPLETE — VERIFIED** | `docs/operations/` |

## Independent review: findings and resolution

| Finding | Resolution | Test |
|---|---|---|
| B1: the lock leased and bounced other `availability_refresh` jobs, crashed on an invalid outcome and orphaned rows | The lock is a never-due row leased by id (`JobQueue.lease_job`); other jobs are never leased or moved; orphaned rows are retired. | `test_the_lock_row_is_never_taken_by_a_general_worker_and_never_moves_other_jobs`, `test_a_lock_row_left_queued_by_a_dead_run_is_retired`, PostgreSQL lock tests |
| B2: an unindexed filing was reported as success (embedding outage; no index service) | The day is judged by stored state (outstanding work means `partial`). The `index_build` handler fails incomplete builds. A "succeeded" build of an unindexed filing is retried daily. | `test_an_index_build_that_embedded_nothing_is_not_a_success`, `test_without_indexing_a_new_filing_is_ingested_and_the_day_is_partial` |
| B3: wrong Company Facts baseline (failed projection; availability-only refresh; new filings) | The baseline is what was actually delivered (`FactRepository.snapshot_delivered`). New filings force a projection. Failed projections mean `partial`. `--reproject-companyfacts` was added. | `test_a_failed_projection_is_partial_and_projected_on_the_next_run`, `test_a_snapshot_seen_by_the_availability_only_refresh_is_still_projected`, `test_reprojection_on_request_loads_an_unchanged_snapshot`, fact-repository conformance |
| B4: the workflow was invalid (`runner` context at job level) and injectable | Fixed in `1e52b27`: inputs go through environment variables and are validated. | workflow checks |
| M1: a rerun after a failed day was "skipped" | Only a full successful run completes the day. | `test_a_rerun_after_a_failed_day_does_the_day_again` |
| M2: limited runs completed the day; zero issuers counted as success; CIKs were not normalized | Limited runs carry a separate subject; zero issuers means `failed`; CIKs are zero-padded and sorted. | `test_a_limited_run_never_completes_the_day`, `test_selecting_no_issuer_is_a_failed_run` |
| M3: `--force-rerun` bypassed mutual exclusion | A global run number serves as the idempotency key; force never bypasses a running lock. | concurrency tests (in memory and PostgreSQL) |
| M4: the lock row was runnable by a general worker | It is scheduled in 2999 and leased only by id. | in-memory and PostgreSQL tests |
| M5: a missing document meant permanent operator review | Transient SEC causes are retried daily; `--retry-failed-ingests` handles the rest after a fix. | `test_a_missing_primary_document_is_retried_daily_until_sec_serves_it`, `test_an_ingestion_failure_is_partial_and_waits_for_an_operator` |
| M6: secrets were exposed to every step | Secrets are given to steps only, the presence check uses booleans, the `pip` upgrade was removed and the unused session key was dropped. SHA pinning is recommended to the owner. | `test_secrets_reach_only_the_steps_that_use_them` |
| M7: interruptions and exceptions blocked recovery; no report on abort | `try` starts at acquisition; SIGTERM becomes `SystemExit`; the lock is completed `failed`; the summary is always written. | `test_an_exception_fails_the_run_and_releases_the_lock`, `test_an_interrupted_run_releases_the_lock_and_keeps_its_report`, `test_a_real_run_writes_its_json_and_markdown_reports` |
| M8: unbounded run time | A monitoring deadline was added; issuers not reached are reported. Run time is still to be measured on the first runs. | `test_issuers_beyond_the_time_budget_are_reported_not_checked` |
| Minor: paging, racy foreign check, `chain:*` treated as ours, accepted failed retries, eligibility pass projecting unconditionally, lease loss only logged, retries once a day, unsorted `--max-issuers`, duplicate accessions in the summary | Paged listings; own jobs only by id (no race); `chain:` ownership via the parent; failed retries reported; the conditional service in the chain; lease loss means `partial`; in-run waits of up to 10 minutes; CIK order; compact summary. | `test_another_requesters_queued_job_for_the_same_filing_is_not_run`, `test_a_retryable_failure_is_retried_after_its_backoff_in_the_same_run`, `test_a_lock_row_that_cannot_be_completed_downgrades_success` |
| Minor: no ADR; the sealed spec's schedule differs | `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md` (proposed) | — |
| **Acceptance review (second independent audit, 2026-12-03)** | | |
| A1: `CII_IIT_EMBEDDING_BASE_URL` was passed from a secret Render does not define; empty values are rejected, so every run would have been refused | removed; production's default endpoint is used; 13 secrets | `test_the_monitor_step_loads_production_settings_from_the_render_secrets`, `test_every_secret_can_be_copied_from_the_render_service` |
| A2: object-store region and embedding CA missing from the presence checks | added | `test_every_secret_a_run_cannot_start_without_is_in_the_presence_check` |
| A3: a database outage before the lock raised a traceback with no clean report | caught; `failed` with a note and a report | `test_an_unreachable_database_before_the_lock_is_a_failed_run_with_a_report` |
| A4: the lock's lease sweep could move any requester's expired job | `sweep_expired(requested_by=…, job_ids=…)`; the monitor sweeps only its lock rows and its own jobs | conformance `test_a_narrowed_sweep_recovers_only_the_named_requester_or_jobs` (in memory and PostgreSQL) |
| A5: an already-queued retry was adopted without an ownership check | checked | `test_a_retry_queued_by_another_requester_is_not_adopted` |
| A6: the second eligibility pass could record an availability run from stored submissions | refreshes the issuer's submissions from SEC first | `test_the_second_eligibility_pass_refreshes_submissions_before_recording_a_run` |
| A7: the write set understated every-run registry updates and omitted replace-in-place deletions | corrected (`WRITE_SET`, docstring, operations table) | — |
| A8: drift between the workflow's and production's ingestion and index settings | pinned | `test_ingestion_and_index_settings_equal_the_production_service` |
| Test quality (`or` assertions) | exact assertions | `test_invalid_filing_metadata_is_a_failed_check`, missing-document test |
| **Final execution review (third independent audit, 2026-12-03 evening)** | | |
| F1: a Company Facts snapshot that could not be stored, or was not a valid body (`not_loaded`), counted as success, so the day closed without facts | `not_loaded` is now a run problem: the day is `partial` and stays open, and the next run checks the snapshot again | `test_a_snapshot_that_could_not_be_stored_is_not_a_success`, `test_an_unusable_company_facts_body_is_not_a_success` |
| F2: a download smoke test that failed for a transient reason (SEC 429/5xx/timeout/connection/circuit open, storage read or write) was ignored, so a tier that may be understated closed the day | transient download failures of the stored availability run are run problems (`partial`, day open); a definitive 404 stays a finding, not a run problem | `test_a_transient_download_test_failure_keeps_the_day_open`, `test_a_download_test_404_is_a_finding_not_a_run_problem` |
| F3: the A6 fix refreshed submissions through the 12-hour in-memory SEC cache, so the second eligibility pass could record an availability run without contacting SEC | `refresh_issuer(..., max_age=timedelta(0))`: the pass always asks SEC (200 or a 304 revalidation); an SEC failure records nothing | `test_the_second_eligibility_pass_asks_sec_even_when_a_response_is_cached`, `test_the_second_eligibility_pass_records_nothing_when_sec_fails` |

Each F-test was run against the code without its fix and failed (6 of 6), then passed with the fix (48 of 48 in `tests/integration_app/test_daily_monitor.py`).
