# ADR-0021: Daily SEC monitor in GitHub Actions with conditional downstream processing (2026-12-03)

**Status:** Proposed, for the owner's approval together with the pull request that implements it
**Authority:** Project owner (the decision is the owner's; this record describes the implementation submitted for approval)
**Scope:** The scheduled availability refresh of the sealed specification (G §5.7, nightly batch), its execution environment and its downstream processing. Sealed documents and earlier ADRs are not changed.

## Context

* The sealed specification schedules a nightly `availability_refresh` batch for all research-eligible issuers (G §5.7: 05:00 ET; G §11: worker-internal schedule, idempotency keys `availability:{cik}:{date}`, requester names `scheduler` and `cli:<operator>`).
* The deployed service runs on Render Free. It has no background worker and no cron resource, and ADR-0019 authorizes no paid resource.
* The owner asked for a daily check at 06:00 Asia/Kolkata, with processing only when something changed, at no cost.

## Decision

1. **Scheduler.** A GitHub Actions scheduled workflow (`.github/workflows/daily-sec-monitor.yml`) runs `python -m cii.cli.daily_monitor` daily at **00:30 UTC (06:00 Asia/Kolkata)**. This replaces the worker-internal 05:00 ET schedule, which cannot run on the free deployment. Render cron (paid), an in-process scheduler (the free instance sleeps) and `pg_cron` (it cannot run the pipeline) were rejected (`docs/operations/scheduler_and_security.md`).
2. **Write path from GitHub Actions.** The workflow writes to production as the least-privilege `cii_worker` role, plus Supabase Storage, the serving Qdrant collection (behind `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`) and the IIT embedding endpoint. Their credentials move into the GitHub environment `production-monitor`:
   * restricted to `main`;
   * given only to the two steps that use them;
   * never reachable from a pull-request workflow.

   This is a new production write path. ADR-0019 authorized specific writes only, so this decision needs the owner's approval.
3. **One batch run per day, recorded as one never-due job row per run.** The run is the batch `availability_refresh`.
   * Requester: `daily-monitor:lock`, instead of `scheduler`.
   * Idempotency key: `daily-sec-monitor:run:<n>`, a global run number, instead of per-issuer keys.
   * The row is scheduled in 2999, so no worker takes it; the monitor leases it by id.
   * Downstream jobs use the existing chain keys.
4. **Conditional processing.**
   * Ingest and index only what the corpus rule still needs.
   * Project Company Facts only for a snapshot that has not delivered facts yet.
   * Run only the monitor's own jobs.
   * Judge the day by the stored state after processing.

   Details: `docs/operations/conditional_filing_processing.md`.

## Consequences

* **Activation steps.** Daily monitoring needs:
  * the merge into `main`, because scheduled workflows run only from the default branch;
  * the environment's secrets;
  * a check of the first scheduled run.
* **Actions minutes.** A private repository has 2,000 minutes a month on GitHub Free. At a $0 spending limit, runs beyond the quota are refused, never billed.
* **Small platform additions:**
  * `JobQueue.lease_job`, a lease by id, in both implementations and the conformance suite;
  * `Worker.run_job`;
  * `FactRepository.snapshot_delivered`;
  * the `index_build` handler now fails an incomplete build instead of reporting success.

  There is no schema change and no migration.
* **Rollback.** Disable the workflow, or remove the environment's secrets: each run then fails visibly at the secrets check. Nothing else depends on the monitor.
