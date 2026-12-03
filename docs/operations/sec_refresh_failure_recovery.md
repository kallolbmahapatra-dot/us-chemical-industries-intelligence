# SEC refresh: failures and recovery

Applies to the daily monitor (`cii/cli/daily_monitor.py`). Every scenario below has an offline test in `tests/integration_app/test_daily_monitor.py`, simulated with a fake SEC or a failing service. None of these are live tests.

| Failure | What happens | Day status | Recovery |
|---|---|---|---|
| SEC 429 (rate limited), 5xx, timeout, connection error for an issuer | the client retries with backoff, then the issuer is a **failed check**. No successful `availability_run` is recorded, so the issuer keeps its previous check and its overdue notice. Other issuers continue. | `partial` (or `failed` if every issuer failed) | automatic on the next day; or a manual run with `--cik … --force-rerun` |
| SEC answered without a fresh request (stored or cached snapshot) | `SUBMISSIONS_NOT_FETCHED`; not counted as a check | `partial` / `failed` | automatic |
| invalid submissions metadata | validation error; the issuer is a failed check, and invalid accessions are never registered | `partial` / `failed` | investigate the SEC response in `sec_request_log` |
| incomplete or missing primary document | the download test records `failed` (HTTP status, error code), `PRIMARY_DOWNLOAD_FAILED`, tier below A. The run itself succeeds and the tier change is reported. | `succeeded` or `partial` | automatic, once SEC serves the document |
| `filing_ingest` fails, non-retryable | job `failed`; the filing stays un-ingested; reported | `partial` | **operator review**: inspect `ingestion_job.last_error` and `ingestion_event`; fix; then re-run ingestion (`python -m cii.cli.worker` after re-queueing, or a manual `filing_ingest` job with a new idempotency key) |
| `filing_ingest` fails, retryable | job requeued with backoff (`retry`) | `partial` | automatic: the next run executes the requeued job |
| `index_build` fails | job `failed`; the filing stays unindexed | `partial` | automatic: the next day queues one retry (`index_build:<index>:<accession>:retry-<date>`) |
| foreign queued jobs | downstream deferred; jobs untouched | `partial` | operator: run or cancel those jobs, then a manual run |
| run interrupted (runner killed, timeout) | the lock's lease expires within 1 hour | none recorded | the next run (same day, manual) resumes with attempt 2; downstream jobs resume through their idempotency keys |
| second run on the same day | `skipped` | `skipped` | `--force-rerun`, only if needed |
| concurrent run | `refused` | `refused` | none needed |

## Investigating a run

1. Open GitHub Actions → **Daily SEC monitor** → the run. The step summary has the Markdown report, and the artifact `daily-sec-monitor-<run id>` holds the JSON summary.
2. Look up the run id and the issuers with a change or a failure, with their `failure_code` and decisions.
3. In the database (read-only), using the run's lock key `daily-sec-monitor:<date>`:
   * `cii.availability_run` for the issuer, newest first;
   * `cii.ingestion_job WHERE requested_by LIKE 'daily-monitor:%' OR requested_by LIKE 'chain:%'` for the downstream jobs;
   * `cii.ingestion_event` for stage-level detail.
4. Compare before and after with `tools/availability_refresh_evidence.py snapshot/compare`. It flags any write outside the declared set.

## What is never done automatically

No database restore or rollback, no deletion of rows, no index rebuild or activation, no migration. Each of these needs a separate owner decision.
