# 03 — Why every availability check is overdue, and the refresh that needs authorization

Mandate §6. Investigation and code fix only: **no production refresh was run** in this mandate. Production was read
through Supabase read-only SQL (`/database/query/read-only`); nothing was written to it.

## Production state (read-only, 2026-12-03 00:33 UTC)

| Query | Result |
|---|---|
| `availability_run` rows by status | 138 `succeeded`; no failed or partial run |
| Issuers with a successful run | 109 |
| Each issuer's latest successful check | from 2026-11-29 23:50:49 to 2026-11-30 00:22:20 UTC |
| First successful check ever | 2026-11-28 00:26:11 UTC |
| `ingestion_job` rows (the job queue) | 0 |
| Dow / LyondellBasell latest check | 2026-11-30 00:12:00 (2 runs) / 00:07:45 (1 run) |

The 48-hour window behind `STALE_AVAILABILITY` ended for the last issuer at 2026-12-02 00:22 UTC. Since then every
answer about any issuer carries the overdue notice. That is correct: the notice states a fact about the data.

## Root cause

1. **Nothing in production runs an availability refresh.** The deployment is the free Render web service
   (`srv-dc4p0q4ipgvc738euof0`). It has no background worker and no cron. The free plan offers neither, and both are
   paid resources (`docs/runbooks/RENDER_UPTIMEROBOT_FREE_RUNBOOK_20261127.md`: "Render worker / cron — Not enabled").
   * The availability runs that exist were written by the operator's one-shot `bootstrap` container role. Its
     `corpus` stage (ADR-0019 §3) ran over 2026-11-29 23:50 – 2026-11-30 00:22 UTC.
   * A user's "refresh" request (`POST /issuers/{cik}/refresh`) only enqueues an `availability_refresh` job. With no
     worker, nothing would run it. The queue is empty, so none is pending.

   This part is an **infrastructure decision**, not a code defect. Closing it needs either an owner-authorized
   operator run (below) or a zero-cost scheduler chosen by the owner.

2. **A code defect would have produced false freshness once a scheduler existed (fixed).** A scheduled refresh is an
   `availability_refresh` job with no `issuer_ids`. It called `AvailabilityService.refresh_batch`, which evaluates the
   **stored** submissions snapshots.
   * It recorded a `succeeded` run for every issuer, restarting the 48-hour clock, without one request to SEC. It did
     this even with SEC egress refused.
   * Any scheduler would therefore have cleared every overdue notice while proving nothing about new filings.

   Fix (`cii/app_services/jobs.py::JobHandlers._refresh_every_issuer`, PR
   [#61](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/61)):
   * each research-eligible, SEC-active issuer's submissions are fetched from SEC first (`discovery.refresh_issuer`),
     then evaluated, as for a user-requested refresh;
   * an issuer whose fetch or evaluation fails is not recorded as checked, so it keeps its last check and stays overdue;
   * the job then fails with `availability_refresh_partial` (total, failed count, first 20 CIKs). A partial refresh is
     never recorded as a complete one, and the worker retries when the failures are retryable.

   Tests (`tests/integration_app/test_refresh_chain.py`):
   * `test_a_scheduled_refresh_fetches_sec_submissions_before_recording_a_check`: SEC is asked, then a new run is
     recorded;
   * `test_a_scheduled_refresh_whose_sec_request_fails_does_not_clear_the_overdue_check`: SEC 5xx means no new
     successful run, the previous check stays latest, and the job fails as retryable.

3. **The notice reads only successful checks.** `CatalogueEntry.last_success_at` is the latest *succeeded* run. A
   failed or partial refresh therefore never hides the notice; this was confirmed and left unchanged.

## The production refresh — requires explicit owner authorization

Running any of the following **writes availability runs (and possibly ingestion jobs and filings) to the production
database and makes SEC requests from production**. Under the mandate's rule 4 it needs separate, explicit
authorization. It was not run.

Option A is the existing, documented operator path; it is the one that produced the current runs. It uses the free
plan only, but changes the web service's configuration for the duration, so the public site shows the bootstrap
status page instead of the app:

1. On `cii-web`, set `CII_CONTAINER_ROLE=bootstrap` and `CII_BOOTSTRAP_STAGE=corpus`. The existing
   `CII_WORKER_DATABASE_URL` and `CII_SEC_EGRESS_AUTHORIZED` gates must be set as they were for the 2026-11-29 run.
   Then deploy the current deploy-branch commit (`POST /v1/services/srv-dc4p0q4ipgvc738euof0/deploys`).
2. Watch `/bootstrap/status` until the stage reports finished. It runs discovery, availability with Company Facts for
   every candidate, and ingestion of new 10-K filings.
3. Remove `CII_CONTAINER_ROLE` (back to `web`) and deploy the same commit again. Check `/_stcore/health`, then ask one
   question and confirm that no "Availability check overdue" notice appears for a freshly checked issuer.

Option B gives the same effect from an operator machine with production credentials and SEC egress. It writes the
same tables and does not touch the web service:

```bash
# environment: production CII_DATABASE_URL / CII_WORKER_DATABASE_URL, CII_SEC_EGRESS_AUTHORIZED, CII_SEC_USER_AGENT_ORG/_EMAIL
python -m cii.cli.bootstrap --forms 10-K --per-form 1 --skip-index
```

(or enqueue one `availability_refresh` job with payload `{}` and run `python -m cii.cli.worker --once`; with the fix
above it fetches each issuer from SEC before recording a check).

## Keeping it fresh at zero cost — owner decision

The 48-hour window means a refresh every one or two days. The free options all need an owner decision; none was
made or configured here:

* a scheduled GitHub Actions workflow that runs Option B, which needs production database and SEC credentials as
  repository secrets;
* a manual operator routine every 48 hours;
* changing the 48-hour window (G §5.8), which is an approved-design change.

Until one of these is chosen and authorized, the single overdue notice stays on every answer, correctly. The live
"no overdue notice" check is blocked on this; see `05_DEPLOYMENT_AND_LIVE.md`.
