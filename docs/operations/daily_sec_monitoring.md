# Daily SEC monitoring

**Status (2026-12-03):** **IMPLEMENTED AND TESTED, NOT PRODUCTION-VERIFIED.**
* Code: `cii/cli/daily_monitor.py`.
* Scheduler: `.github/workflows/daily-sec-monitor.yml`.
* Tests: `tests/integration_app/test_daily_monitor.py`, 22 tests, offline.

No scheduled execution has run yet. Scheduled workflows run only from `main`, and the production secrets must be added by the owner (`scheduler_and_security.md`). Until a scheduled run is verified, daily automation is **not active**.

## Schedule

The run starts every day at **00:30 UTC = 06:00 Asia/Kolkata** (GitHub Actions cron `30 0 * * *`). GitHub may start scheduled runs some minutes late. Only one run can execute at a time: the workflow's `concurrency` group and the database lock below both enforce this.

## What runs every day

```text
scheduler → lock → SEC monitoring → change detection → processing decision → conditional operations
          → validation → persistence → report
```

1. **Lock.** The run is the day's scheduled `availability_refresh` job (idempotency key `daily-sec-monitor:<UTC date>`), leased for the whole run and renewed every 20 minutes.
   * A second run while it is held is **refused**.
   * A run on a day that already completed is **skipped**; `--force-rerun` overrides this.
   * A crashed run's lease expires after 1 hour, and the next run **resumes**.
2. **SEC monitoring** for every research-eligible, SEC-active issuer: the same selection as the scheduled refresh, `research_refresh_issuers`.
   * The issuer's submissions are fetched from SEC. The process starts with an empty in-memory cache, and the issuer counts as checked only when SEC answered HTTP 200 in this run.
   * The approved availability evaluation then runs (`RuleBasedAvailabilityService`, unchanged rules and 48-hour window, download test on). It records an `availability_run`.
3. **Change detection** compares the stores before and after the issuer's check, using stable identifiers rather than timestamps:
   * `submissions_snapshot_changed`: the content-addressed submissions artifact differs;
   * `new_filings` and `new_amendment`: accessions that were not registered before;
   * `new_latest_10k`: the latest original 10-K accession changed;
   * `companyfacts_changed`: the content-addressed Company Facts artifact differs from the previous successful check;
   * `tier_changed`: the published availability tier changed.
4. **Processing decision and conditional operations** follow `conditional_filing_processing.md`.
5. **Report.** The workflow log, step summary and a 90-day artifact carry one JSON and one Markdown report with:
   * date, run id and revision;
   * lock state;
   * per issuer: CIK, check result (HTTP status, run id, tier, failure code), state before and after, detected changes and decisions;
   * downstream jobs and outcomes;
   * the searchability check.

## Outcome semantics

| Status | Meaning | Exit code |
|---|---|---|
| `succeeded` | every issuer checked against SEC, and every downstream job and search check succeeded | 0 |
| `partial` | at least one issuer failed, a downstream job failed or is still queued, a previous ingest failure needs review, or foreign queued jobs deferred downstream work | 3 |
| `failed` | no issuer could be checked | 1 |
| `skipped` | today's run already completed | 0 |
| `refused` | preflight failed, or another run holds the lock | 78 |

A failed check records **no** successful availability run. The issuer keeps its previous check, and its answers keep the overdue notice. A successful daily check is never presented as a successful ingestion or indexing.

## Expected database writes (normal day, nothing changed)

* `sec_request_log`: about 4 requests per issuer;
* `source_artifact` and storage: only when content changed (content-addressed);
* the issuer row's submissions fields;
* one `availability_run` per issuer;
* `ingestion_event` rows from the download smoke test;
* one `ingestion_job` row, the day's lock.

There is **no** `financial_fact` write, no ingestion and no index operation.

## SEC limits

All requests go through `HttpSecClient`:
* declared User-Agent;
* 5 requests/s shared limiter, with a 9/s ceiling;
* bounded retries with backoff and `Retry-After`;
* circuit breaker.

Issuers are processed one at a time. About 108 issuers make roughly 450 requests a day, far below SEC's fair-access limit of 10 requests/s.

## Manual execution

```bash
python -m cii.cli.daily_monitor --dry-run                                     # selection and queue inspection only
python -m cii.cli.daily_monitor --confirm-production --acknowledge-write-set  # a real run (production environment)
python -m cii.cli.daily_monitor ... --cik 0001751788 --no-downstream          # one issuer, monitor only
```

From GitHub: Actions → **Daily SEC monitor** → Run workflow. The mode is `dry-run` or `run`. The workflow runs only on `main`.
