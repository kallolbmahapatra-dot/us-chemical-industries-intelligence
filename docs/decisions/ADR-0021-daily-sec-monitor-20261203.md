# ADR-0021: Daily SEC monitor in GitHub Actions with conditional downstream processing (2026-12-03)

**Status:** ACCEPTED — OWNER APPROVED (authorization date: 4 December 2026). See "Owner acceptance record (4 December 2026)" below. Operational status is separate: owner approval is not evidence of execution, and the first successful production run is recorded as operational evidence elsewhere.
**Status history:** 2026-12-03, Proposed ("Formal acceptance of this record is the owner's. Activation within the bounds below was authorized by the owner's instruction of 2026-12-03; decisions 4 and 6 remain open."). 2026-12-04, accepted by the owner, including decisions 4 and 6 as implemented.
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

*Historical wording, kept as proposed on 2026-12-03. All seven decisions were approved on 4 December 2026 (see "Owner acceptance record").*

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

## Owner authorization record (added 2026-12-03, after the owner's instruction)

The owner's instruction of 2026-12-03 ("final master execution prompt") asks for the daily SEC monitor to be activated as `.github/workflows/daily-sec-monitor.yml` running `python -m cii.cli.daily_monitor` at `30 0 * * *` (06:00 Asia/Kolkata), on `main`, with the 13 secrets in a `production-monitor` environment restricted to `main`, at zero cost, within the existing approved architecture. It also states what stays forbidden: migrations, schema changes, deleting or truncating data, index rebuild or activation, retention changes, replacing the serving collection, paid services. This record does **not** turn that instruction into acceptance of the ADR. It maps each decision to what the instruction covers, checked against the sealed text (G §5.7, §6, §11) and the code on `main`:

| # | Decision | Against the sealed specification and `main` | Status |
|---|---|---|---|
| 1 | Scheduler and time | Replaces G §5.7 / G §11's worker-internal 05:00 ET schedule. The owner named this workflow, this cron and GitHub Actions explicitly. | Authorized for activation |
| 2 | GitHub Actions write path, 13 secrets | New path; ADR-0019 named only deployment and bootstrap writes. The owner named the environment, the branch restriction and the secret count explicitly. | Authorized for activation; the environment and secrets are created by the owner (this session's GitHub access cannot manage environments or secrets) |
| 3 | Write scope per run | As tabulated in `docs/operations/daily_sec_monitoring.md`; nothing the instruction forbids is in it | Authorized for activation |
| 4 | Corpus rule: the latest original 10-K | G §6 plans 10-K/10-Q families, selected 8-K EX-99 and EX-13 over a frozen five-year window. `main` already ingests "the latest original 10-K" through `JobHandlers._queue_latest_ingest`, the chain of the deployed `availability_refresh` handler (D06; ADR-0019 bootstrap). The instruction says to keep the implemented rule and not to claim full filing coverage. | Kept as implemented. **Open owner decision:** whether to close the G §6 coverage gap (10-Q, 8-K EX-99, EX-13, amendments), a separate change |
| 5 | Index growth | G §6.4–6.5 serve an index built over a frozen manifest. The existing chain on `main` already adds a newly ingested latest 10-K to the serving collection through the incremental `index_build` handler (no rebuild, no activation, no deletion). The instruction asks that detected changes be processed. | Covered by the instruction's "process only the work justified by detected changes"; the deviation from a frozen serving corpus is recorded here |
| 6 | Job-queue conventions | Differs from G §11's `scheduler` requester and `availability:{cik}:{date}` keys | **Open owner decision** (naming only; no other requester's job is touched) |
| 7 | Incomplete `index_build` now fails | Required by the instruction's rule that a run must not succeed while the stored state is incomplete | Authorized |

## Owner acceptance record (4 December 2026)

**Authorization.** The project owner explicitly approved proceeding with ADR-0021 and authorized documenting its decisions as accepted for this release (owner instruction, 4 December 2026 IST). The authorization, as given:

* The owner approves proceeding with the daily SEC monitoring implementation.
* The owner approves the documented production monitoring workflow and its scheduled execution.
* The owner approves the documented production write scope and the required GitHub environment configuration.
* The owner authorizes proceeding with the filing coverage and job queue naming decisions documented in the current implementation.
* The owner authorizes the implementation to proceed where automated tests, security checks and architecture validation pass.
* No unrelated migrations, destructive production changes, retention changes or Qdrant index rebuilds are authorized by this approval.

**Review of each decision** against the sealed specification (G §5.7, §6, §6.4–6.5, §11), ADR-0019, the code on `main` and the recorded tests. Passing tests were not treated as approval; the approval is the owner's statement above.

| # | Decision | Classification | Evidence | Difference from the sealed text, and its impact |
|---|---|---|---|---|
| 1 | Schedule `30 0 * * *` (06:00 IST) in GitHub Actions | **SAFE WITH DOCUMENTED CONDITIONS** | workflow pinned by `tests/unit/deploy/test_daily_monitor_workflow.py`; actionlint clean; workflow `active` on `main` | Replaces G §5.7/§11's worker-internal 05:00 ET schedule, which cannot run on Render Free. Runs only from `main` and may start late under GitHub load; the 48-hour freshness window is unchanged. |
| 2 | Production write path from GitHub Actions; 13 secrets in environment `production-monitor` | **SAFE WITH DOCUMENTED CONDITIONS** | secrets reach only two steps, never job level; `main`-only environment; least-privilege `cii_worker` role; helper tests (7) | A new write path beyond ADR-0019's named writes, now owner-approved. Condition: the environment must be restricted to `main` when created. **Not configured yet** (operational, not architectural). |
| 3 | Write scope per run | **CONSISTENT WITH APPROVED ARCHITECTURE** | existing approved handlers and tables only; no migration, configuration, deletion, index creation, rebuild or activation; 48 scenario tests and 4 PostgreSQL lock tests | None. |
| 4 | Corpus rule: only the latest original 10-K is ingested and indexed | **CONFLICTS WITH SEALED SPECIFICATION** (owner-accepted for this release) | `JobHandlers._queue_latest_ingest` on `main` (D06; ADR-0019 bootstrap) | G §6 plans 10-K and 10-Q families, selected 8-Ks with EX-99 and EX-13 over a frozen five-year window. Impact: new 10-Qs, 8-Ks and amendments are detected and reported, never ingested; answers cannot cite them, and the project does not claim full G §6 coverage. Closing the gap is a separate future decision; this approval does not widen the corpus. |
| 5 | Index growth: a newly ingested latest 10-K is added; earlier 10-Ks stay | **SAFE WITH DOCUMENTED CONDITIONS** | incremental `index_build` handler already on `main`; no rebuild, activation or deletion | Deviates from G §6.4–6.5's serving index over a frozen manifest: the serving corpus grows. Retrieval may return either year's passages; identical passages collapse to the latest filing and every citation names its filing. |
| 6 | Job-queue naming: lock row `daily-monitor:lock`, key `daily-sec-monitor:run:<n>`, downstream requester `daily-monitor:<run id>` | **SAFE WITH DOCUMENTED CONDITIONS** (owner-accepted) | lease by id; the monitor never leases, runs or sweeps another requester's job (tests) | Naming differs from G §11 (`scheduler`, `cli:<operator>`, `availability:{cik}:{date}`). Impact: naming only. |
| 7 | An incomplete `index_build` now fails (retryably) | **CONSISTENT WITH APPROVED ARCHITECTURE** | handler tests; the F1–F3 false-success fixes (`docs/verification/daily_monitor_20261203/DAILY_MONITOR_EVIDENCE.md`) | None: it prevents a false success. |

No decision is BLOCKED, and none still requires an owner decision. One decision (4) conflicts with the sealed corpus plan; its impact is stated above and in the technical report's limitations.

**Operational status at acceptance (not changed by this approval):** the workflow is merged, enabled and scheduled; the `production-monitor` environment and its 13 secrets were not configured at the last check (2026-12-03); no dry run, limited run or successful scheduled production run has been demonstrated; the availability data was overdue (last successful check 2026-11-30 00:22 UTC). These are recorded as operational evidence in `capstone/submission/final_execution_report.md` (K3).

**Operational evidence after acceptance (pointer added at the release closeout, 4 December 2026; the decision is unchanged):** `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md` and `REMEDIATION_AND_VALIDATION.md` record the manual production runs of 4 December 2026, the two fixes they led to (PRs #76 and #77) and the status at the closeout: manual runs demonstrated, scheduled runs not yet observed, recurring reliability not established.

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
