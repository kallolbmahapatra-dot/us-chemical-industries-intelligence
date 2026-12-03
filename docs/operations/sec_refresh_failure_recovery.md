# SEC refresh: failures and recovery

This applies to the daily monitor (`cii/cli/daily_monitor.py`). Every scenario below has an offline test in `tests/integration_app/test_daily_monitor.py`, simulated with a fake SEC or a failing service. These are not live tests.

| Failure | What happens | Day status | Recovery |
|---|---|---|---|
| SEC 429 (rate limited), 5xx, timeout or connection error for an issuer | The client retries with backoff. The issuer is then a **failed check**: no successful `availability_run` is recorded, so it keeps its previous check and its overdue notice. Other issuers continue. | `partial` (or `failed` if every issuer failed) | automatic on the next day, or a manual run the same day (the day is still open) |
| SEC answered without a fresh request (stored or cached snapshot) | `SUBMISSIONS_NOT_FETCHED`; not counted as a check | `partial` / `failed` | automatic |
| SEC fails during the second eligibility pass (after an ingest) | the pass bypasses the in-memory cache (`max_age=0`: a 200 or a 304 revalidation); on failure no availability run is recorded | `partial` | automatic |
| invalid submissions metadata | the whole document is rejected (`SEC_SCHEMA_MISMATCH`); a failed check, and no accession is registered | `partial` / `failed` | investigate the SEC response in `sec_request_log` |
| Company Facts fetch failed (not 200, not 404) | figures not re-checked today | `partial` | automatic |
| Company Facts projection failed | previous facts kept; the snapshot stays undelivered | `partial` | automatic: the next run projects it |
| Company Facts snapshot could not be stored (storage write failed) or is not a valid body (`not_loaded`) | no facts loaded; decision `companyfacts_not_loaded`; never counted as success | `partial` | automatic: the next run (or a manual run the same day) fetches and projects it |
| download smoke test failed for a transient reason (SEC 429/5xx/timeout/connection/circuit open, storage read or write) | the availability run is recorded with the test `failed`; the tier may be understated; decision `download_test_failed_transiently` | `partial` | automatic: the next run tests again. A definitive SEC 404 is a finding about the filing, not a run problem (see the next row) |
| missing or late primary document of a new 10-K | The download test records the failure (HTTP status, `PRIMARY_DOWNLOAD_FAILED`, tier below A). The ingest fails with `SEC_HTTP_404`. | `partial` | automatic: one ingest retry per day until SEC serves the document |
| `filing_ingest` fails for another cause (for example a parse error) | job `failed`; the filing stays outstanding; reported every day | `partial` | **operator:** inspect `ingestion_job.last_error` and `ingestion_event`; fix the cause; then run the workflow manually with `retry_failed_ingests` (CLI `--retry-failed-ingests`) |
| `filing_ingest` fails retryably | job requeued with backoff; waited for in the run when due within ten minutes | `partial` if still queued at the end | automatic: the same run or the next one executes it |
| `index_build` fails, or leaves chunks unembedded | job `failed`, or retried with backoff then `dead_letter`; the filing stays outstanding | `partial` | automatic: one index retry per day |
| Qdrant or embedding secrets missing | filings ingested, not indexed; outstanding | `partial` | owner adds the secrets; the next run indexes |
| another requester's queued job for the filing | reported, not run; the filing stays outstanding | `partial` | operator: run or cancel that job |
| other requesters' unrelated queued jobs | reported under "other requesters' queued jobs"; untouched | unaffected | none needed |
| run interrupted (Ctrl-C, or a cancelled or timed-out job) | the lock row is completed `failed` at once; the report is written | `failed` | a rerun the same day does the day again |
| run killed hard | the lock row's lease expires within 1 hour and it ends `dead_letter` | none recorded | the next run proceeds (it may be refused for up to an hour) |
| a lock row left `queued` by a run that died before leasing it | retired as `failed` by the next run once it is more than ten minutes old | — | automatic |
| second run on the same day | `skipped` only if today's full run succeeded; otherwise it does the day again | `skipped` | `--force-rerun` (workflow input `force_rerun`), only if needed |
| concurrent run (any date, forced or not) | `refused` | `refused` | none needed |

## Investigating a run

1. Open GitHub Actions → **Daily SEC monitor** → the run. The step summary has the Markdown report, and the artifact `daily-sec-monitor-<GitHub run id>` holds the JSON summary.
2. Look up the run id, its scope, and the issuers with a change, a failure or outstanding work, with their `failure_code` and decisions.
3. In the database (read-only), use the run's lock row (requester `daily-monitor:lock`):
   * `cii.ingestion_job WHERE requested_by = 'daily-monitor:lock' ORDER BY created_at DESC`: one row per run;
   * `cii.availability_run` for the issuer, newest first;
   * `cii.ingestion_job WHERE requested_by LIKE 'daily-monitor:%' OR requested_by LIKE 'chain:%'`: the downstream jobs;
   * `cii.ingestion_event` for stage-level detail.
4. Compare before and after with `tools/availability_refresh_evidence.py snapshot/compare`. It flags any write outside the declared set.

## What is never done automatically

No database restore or rollback, no row deletion beyond the pipeline's replace-in-place (a filing's header filers, a chunk's dense units), no object deletion, no index rebuild or activation, and no migration. Each needs a separate owner decision. The monitor also never runs a job that another requester queued.
