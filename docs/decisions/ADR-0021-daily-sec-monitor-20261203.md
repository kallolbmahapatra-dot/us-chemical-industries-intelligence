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

## Decisions that require the owner's approval

Nothing below is in effect until the owner approves it. Merging the pull request does not activate the schedule; the environment secrets do.

1. **Scheduler and time.** A GitHub Actions schedule at 00:30 UTC (06:00 Asia/Kolkata) replaces the worker-internal 05:00 ET schedule of G §5.7/§11.
2. **A new production write path.** GitHub-hosted runners receive 13 production secrets in the environment `production-monitor` (deployment branches: `main` only). With them the runners write as `cii_worker` to the database, to bucket `cii-artifacts` and to collection `cii_prod_c2_v1_e2`, and call the IIT embedding endpoint. ADR-0019 authorized named writes from the deployment and bootstrap only.
3. **Write scope per run** (`docs/operations/daily_sec_monitoring.md`): the availability-refresh writes every day. The following happen only on a detected need:
   * `filing_ingest` and `index_build` jobs, plus their dated daily retries;
   * projection of a Company Facts snapshot that has not delivered facts yet;
   * the incremental index build of a newly ingested filing.

   No migration, configuration change, object deletion, or index creation, rebuild or activation. The only row deletions are the pipeline's existing replace-in-place steps (a filing's header filers on archive resolution, a chunk's dense units when its plan is written). The monitor never leases, runs or sweeps another requester's job.
4. **Corpus rule for daily processing.** Only the issuer's latest original 10-K is ingested and indexed. This continues the deployed bootstrap corpus (D06 decision record; ADR-0019 "approved census/bootstrap"). It also differs from the sealed corpus plan of G §6: 10-K and 10-Q families, selected 8-Ks with EX-99, and EX-13, over a five-year frozen window.
   * New 10-Qs, 8-Ks and amendments (10-K/A, 10-Q/A) are detected and reported, never ingested.
   * Ingesting them would be a separate decision.
5. **Index growth.** A newly ingested 10-K is added to the serving index, and the issuer's earlier 10-K stays indexed: nothing is deleted. The serving corpus therefore grows from "latest 10-K at bootstrap" to "every latest 10-K ingested since". Retrieval can return either year's passages: identical passages collapse to the latest filing (`cii/retrieval/fusion.py`), and each citation names its filing.
6. **Job-queue conventions.** The run's lock is a never-due `availability_refresh` row:
   * requester `daily-monitor:lock`;
   * key `daily-sec-monitor:run:<n>`, a global run number;
   * subject `daily-sec-monitor:<date>`, with `:limited` for limited runs.

   Downstream jobs use requester `daily-monitor:<run id>`, instead of the `scheduler` / `cli:<operator>` names and `availability:{cik}:{date}` keys of G §11.
7. **Handler behaviour change.** An `index_build` job that leaves chunks failed or pending now fails, retryably, instead of succeeding.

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
