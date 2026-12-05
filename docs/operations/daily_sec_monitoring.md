# Daily SEC monitoring

**Status at the release closeout (4 December 2026; ADR-0021 accepted, owner approved):** implemented, tested and configured. The owner created the `production-monitor` environment and its 13 secrets on 4 December; every run since passed the secrets check.
* **Demonstrated on manual runs** (`workflow_dispatch`): the first full attempt, run 47280044395 on `4aeabc6`, was cancelled after 81 minutes (234 s per issuer; the cancel left its lock held). PR #76 (batched filing upsert) and PR #77 (cancel and timeout forwarding) fixed both causes. On `d9add90`: dry run 47292946317, 3-issuer run 47299476968 and the full run 47299479987 over all 107 issuers eligible at its start succeeded. Run 47300364953 was cancelled on purpose after one issuer: its lock row was completed `failed` 2 s after the cancel and its report was kept (PR #77 verified in production). `main` has since gained PR #78 (`b71d938`: the Company Facts projection resolves its accessions in one registry read), first exercised in production by run 47328539756 (11:48 UTC, 1 issuer, Company Facts reprojection, no downstream), which succeeded.
* **Scheduled runs (update, 5 December):** the first scheduled full sync ran on 5 December. Run 47497677445 was created at 08:09 UTC, 7 h 40 min after the 00:30 UTC slot. It checked 106 of 106 issuers in 96.8 min (52 s each), released its lock `succeeded`, and every write was in the declared write set. Punctuality is not met and recurring reliability is not established. Earlier record: GitHub created none for the 4 December 00:30 UTC slot. Its only `schedule` run that day was off-slot: 47344067866 at 13:28 UTC on 4 December, which skipped (`already_done`) because the day's full run had finished. For the 5 December slot, no run existed at the checks at 01:16 and 03:30 UTC; the run above came later. Both scheduled runs acted as the owner's account, not as `claude`, the automation commit identity that wrote the cron line. On 5 December at 13:06 UTC the workflow was disabled and re-enabled from the owner's account (through the API, at the owner's request), so notifications for scheduled runs are expected to go to the owner (per GitHub's documentation; not yet observed). The cron line was then re-committed from the owner's account (`d2fcf2c`). The schedule is unchanged and written `30 0 * * 0-6`: day of week 0-6 is every day. Evidence: `docs/verification/daily_monitor_activation_20261204/SCHEDULE_CHECK_20261205.md`.
* **Not established:** recurring reliability. **Not exercised in production:** ingestion and indexing of a new 10-K (none appeared during the runs).
* Evidence: `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md` and `REMEDIATION_AND_VALIDATION.md`.

*Earlier statuses, kept for history:*

**Operational status (last checked 2026-12-03, 23:10 UTC):** not operational yet. The GitHub environment `production-monitor` and its 13 secrets are not configured (this project's automation is refused on GitHub's environment and secret APIs, HTTP 403), so no dry run, limited run or successful scheduled production run has been demonstrated, and no issuer has been processed by the monitor. The first scheduled event is due 2026-12-04 00:30 UTC and is expected to stop at the secrets check (exit 78) and write nothing. The availability data is overdue: the last successful check was 2026-11-30 00:22 UTC.

**Status (2026-12-03, 22:00 UTC):** **implemented, tested and merged into `main`** (PR #65, merge commit `f3b5d49`, 21:29 UTC). The workflow is enabled on `main`, so GitHub starts it every day at 00:30 UTC. **It cannot do its work until the owner creates the `production-monitor` environment and its 13 secrets** (this session's GitHub access cannot manage environments or secrets). Until then each scheduled run stops at the secrets check with exit 78 and writes nothing. No scheduled run has executed yet.
* **Code:** `cii/cli/daily_monitor.py`.
* **Scheduler:** `.github/workflows/daily-sec-monitor.yml`.
* **Offline tests** (simulated SEC and services):
  * `tests/integration_app/test_daily_monitor.py`: 48 tests covering the 24 required scenarios and the cases of three independent reviews;
  * `tests/integration/test_daily_monitor_lock_pg.py`: 4 lock tests on PostgreSQL;
  * `tests/unit/deploy/test_daily_monitor_workflow.py`: 15 workflow checks (13 originally; PR #76 added the time-budget margin check and PR #77 the cancel-forwarding check, which runs the workflow's own step script with a stub monitor);
  * the batched filing upsert of PR #76: registry conformance tests (in-memory and PostgreSQL) and a PostgreSQL test that the upsert's statement count does not grow with the number of filings.

**Activation** (owner, see `scheduler_and_security.md`):
1. ~~merge the change into `main`~~: done (`f3b5d49`); scheduled workflows run only from the default branch;
2. add the secrets to the GitHub environment `production-monitor`: one command, `tools/setup_production_monitor_env.py --apply` (copies the 13 values from the Render service; values are never printed);
3. confirm the first scheduled run's report.

Until then, freshness depends on the owner-run refresh (`docs/runbooks/AVAILABILITY_ONLY_REFRESH.md`).

The design decision is recorded in `docs/decisions/ADR-0021-daily-sec-monitor-20261203.md` (**accepted, owner approved, 4 December 2026**; proposed on 2026-12-03).

## Safe activation sequence (owner)

No production write happens before step 5, and each write step needs the owner's go-ahead.

1. **Merge.** Done on 2026-12-03 at 21:29 UTC (`f3b5d49`), with the workflow left enabled because the owner's instruction asks for activation. Consequence: a scheduled run before step 3 references an environment that does not exist yet, so GitHub creates `production-monitor` with no protection rules and no secrets; that run stops at the secrets check (exit 78) and writes nothing. Step 3's helper then restricts the environment to `main` (it handles an auto-created environment: it sets the custom branch policy and adds the rule `main`, and refuses if any other rule exists).
2. **Read-only preconditions.** Run these queries (Supabase SQL editor, read-only):
   * `SELECT index_id, qdrant_collection FROM cii.index_manifest WHERE is_serving_active` must return `c2_v1_e2` / `cii_prod_c2_v1_e2`, the collection the workflow's write gate names;
   * `SELECT count(*) FROM cii.ingestion_job WHERE status IN ('queued','running')` shows any jobs of other requesters, which the monitor will report and not run.
3. **Environment.** Create `production-monitor`:
   * deployment branches `main` only;
   * no required reviewers;
   * the 13 secrets of `scheduler_and_security.md`.

   With `gh` signed in as the repository admin and a Render API key: `RENDER_API_KEY=... uv run --locked python tools/setup_production_monitor_env.py` (plan: presence checks only), then the same with `--apply`, then `--verify`. The plan was run in this session against the live Render service: all 13 names present, exit 0.
4. **Dry run.** Enable the workflow (a disabled workflow cannot be run manually). This also arms the 00:30 UTC schedule, so finish steps 4 and 5 before then, or disable it again if either fails. Then Actions → Daily SEC monitor → Run workflow, mode `dry-run`. Expected:
   * exit 0, the issuers selected (about 108);
   * no SEC request and no write.

   This also proves that the runner reaches the database. Stop here if it fails.
5. **Limited authorized run.** Run it manually: mode `run`, `max_issuers` 1, `no_downstream` true.
   * **Writes:** one issuer's availability check, its registry rows, and one lock row marked limited, so the day stays open.
   * **Possibly also:** that issuer's Company Facts projection, if today's snapshot has not delivered facts yet.

   Around the run:
   1. Take a before snapshot first with `tools/availability_refresh_evidence.py snapshot`.
   2. After the run, take an after snapshot and `compare`. Check that every write is in the declared set.
6. **First scheduled run.** The next 00:30 UTC run is the first full run.
   * Before it, take a read-only snapshot; after it, take one and compare.
   * Read the step summary: lock `acquired`, issuers checked, changes, downstream jobs, the outcome.
   * Confirm in the database that the lock row has subject `daily-sec-monitor:<date>` and status `succeeded`, or see why it is `partial`.
7. **Record the evidence** (run id, summary artifact, before/after comparison). Only then call daily monitoring operational.

## Schedule

The workflow starts every day at **00:30 UTC = 06:00 Asia/Kolkata** (GitHub Actions cron `30 0 * * 0-6` since 5 December, re-committed from the owner's account; until then `30 0 * * *`, the same schedule). GitHub may start a scheduled run some minutes late. Only one run executes at a time: the workflow's `concurrency` group and the database lock below both enforce this.

## What runs every day

```text
scheduler → lock → SEC monitoring → change detection → processing decision → conditional operations
          → validation of the resulting state → report
```

1. **Lock.** Each run first takes a lock. The lock is one `ingestion_job` row:
   * type `availability_refresh`, requester `daily-monitor:lock`;
   * scheduled in the year 2999, so no worker ever takes it; the monitor leases it by id;
   * renewed every 20 minutes;
   * its idempotency key is a global run number, `daily-sec-monitor:run:<n>`. Two runs that start together compute the same number, and only one gets in, whatever their dates and whether forced.

   How the lock behaves:
   * **Refused** while another run's lock row is running, or was created in the last ten minutes. `--force-rerun` does not bypass this.
   * **Skipped** on a day whose **full** run already **succeeded** (unless `--force-rerun` is given). A full run covers all issuers with downstream on.
   * A failed, partial, interrupted or limited run (`--cik`, `--max-issuers`, `--no-downstream`) leaves the day **open**. A rerun does the day again, and completed work is not repeated (content addressing and idempotency keys).
   * **Interrupted** (Ctrl-C, or a cancelled or timed-out job, which sends SIGTERM): the row is completed `failed` at once, and the report is still written.
   * **Hard kill:** the row's one-hour lease expires, it ends `dead_letter`, and the next run proceeds.
2. **SEC monitoring** for every research-eligible, SEC-active issuer, in CIK order. This is the same selection as the scheduled refresh, `research_refresh_issuers`.
   * The issuer's submissions are fetched from SEC. Each run is a new process with an empty in-memory SEC cache, and the issuer counts as checked only when SEC answered HTTP 200 in this run.
   * The approved availability evaluation then runs (`RuleBasedAvailabilityService`, unchanged rules, download test on). It records an `availability_run`.
   * The 48-hour freshness limit is unchanged.
3. **Change detection** compares the stores before and after the issuer's check, using stable identifiers rather than timestamps:
   * `submissions_snapshot_changed`: the content-addressed submissions artifact differs;
   * `new_filings` and `new_amendment`: accessions that were not registered before;
   * `new_latest_10k`: the latest original 10-K accession changed;
   * `companyfacts_changed`: the content-addressed Company Facts artifact differs from the previous successful check;
   * `tier_changed`: the published availability tier changed.
4. **Processing decision and conditional operations** follow `conditional_filing_processing.md`.
5. **Validation.** After the downstream jobs, the stored state decides:
   * a latest 10-K that the corpus rule wants ingested or indexed, and that is not, is **outstanding** and makes the day `partial`, whatever any job reported;
   * a newly indexed filing must be returned by a retrieval query filtered to its accession.
6. **Report.** The workflow log, step summary and a 90-day artifact carry one JSON and one Markdown report with:
   * the date, run id, revision and scope;
   * the lock state;
   * per issuer: the CIK, the check result (HTTP status, run id, tier, failure code), the state before and after, detected changes, decisions and outstanding work;
   * the downstream jobs and their outcomes;
   * the retrieval checks;
   * other requesters' queued jobs, which are reported and never run, leased or swept.

## Outcome semantics

| Status | Meaning | Exit code |
|---|---|---|
| `succeeded` | every selected issuer was checked against SEC, and nothing is failed, pending, outstanding or awaiting review | 0 |
| `partial` | any of: an issuer check failed; an issuer was not reached within the time budget; a Company Facts fetch or projection failed, or the snapshot could not be stored or was not a valid body (`not_loaded`); a download smoke test failed for a transient reason (SEC 429/5xx/timeout/connection/circuit open, storage read or write), so the tier may be understated; a downstream job failed or is still queued; a latest 10-K is outstanding; a newly indexed filing was not found; a failed ingest awaits operator review; the lock row could not be completed | 3 |
| `failed` | no issuer could be checked, or no issuer was selected (an empty catalogue, the wrong database or a wrong `--cik` is never a success), or the run aborted | 1 |
| `skipped` | today's full run already succeeded | 0 |
| `refused` | preflight failed, or another run holds the lock | 78 |

A failed check records **no** successful availability run. The issuer keeps its previous check, and its answers keep the overdue notice. A successful check is never presented as a successful ingestion or indexing.

## Production resources read and written

Derived from the code, not from intent. An independent audit traced every write path, with file and line references.
* **Credentials:** the run connects as `cii_worker`, which may read and write every `cii` table but cannot run DDL, `TRUNCATE` or migrations.
* **Code-enforced limits:** "no deletes beyond replace-in-place" and "no activation" are enforced by the code, not by the role.

| Resource | Access | Purpose | When | Authorization (gate) | Recovery |
|---|---|---|---|---|---|
| `sec_request_log` | insert | audit of every SEC request | every run | worker role | append-only log |
| `issuer`, `issuer_alias`, ticker and SIC observations | upsert, touch `last_observed_at`, insert or close an observation on change | registry from the issuer's SEC submissions | every run, every issuer | worker role | the next refresh rewrites them from SEC |
| `filing`, `filing_issuer` | upsert of the submissions' filings; stage and index status | filing registry | every run (status on ingest/index) | worker role | idempotent; the next run converges |
| `filing_header_filer` | replace (delete + insert) for one filing | the filers named in the archive header | first verified archive resolution (download test of a new 10-K/10-Q, or ingest) | worker role | rebuilt from the stored header |
| `issuer_eligibility_decision` | insert | classification decision | only when the outcome changes | worker role | append-only history |
| `availability_run` | insert | the day's availability check (tier, freshness) | every issuer checked (second pass: only after a fresh SEC request in this run, never from cache; nothing is recorded when SEC fails) | worker role | append-only; the latest successful run counts |
| `ingestion_event` | insert | stage-level audit (download test, jobs) | every run | worker role | append-only |
| `source_artifact`, `storage_location` | insert (content-addressed); status `superseded` or `quarantined` | provenance of SEC bytes | new content only | worker role | content-addressed: never overwritten |
| Supabase Storage bucket `cii-artifacts` | conditional PUT (`If-None-Match`), GET | SEC snapshots and documents; chunk text for builds | new content; reads every run | `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=cii-artifacts` must equal the bucket | never overwritten, never deleted |
| `financial_fact` | insert, refresh; conflicting values marked `conflicted` | XBRL facts | a snapshot not yet delivered, new filings registered, or `--reproject-companyfacts` | worker role | values never overwritten; the next projection converges |
| `ingestion_job` | insert one never-due lock row per run; insert `filing_ingest` / `index_build` (and dated retries) on need; lease, heartbeat and complete **only those rows**; sweep only the lock rows and the run's own jobs | run lock and downstream work | every run (lock); on need | worker role; requester `daily-monitor:*` | lock lease expires in 1 h; idempotency keys |
| `document_section`, `document_chunk`, `chunker_config` (insert if missing) | upsert | ingestion of a latest 10-K | `filing_ingest` only | worker role | idempotent re-ingest |
| `dense_unit_plan`, `dense_unit` | upsert plan; replace a chunk's units | dense units for embedding | `index_build` only | worker role | rebuilt from the chunk |
| `chunk_index_entry` | insert / update | per-chunk index status | `index_build` only | worker role | resumable build |
| Qdrant collection `cii_prod_c2_v1_e2` | point upserts (`PUT …/points`); read-only queries for the retrieval check | serving index, incremental | `index_build`; retrieval check | `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` checked three times, and it must equal the serving manifest's collection | upsert by point id: a retry is safe |
| IIT embedding endpoint | `POST /embeddings` (stateless) | vectors for new dense units and the check query | `index_build`; retrieval check | API key and CA bundle | none needed |
| SEC (`data.sec.gov`, `www.sec.gov`) | GET only, 5 requests/s | submissions, Company Facts, archives | every run | `CII_SEC_EGRESS_AUTHORIZED`, declared User-Agent | — |

**Never written:**
* `index_manifest` and the corpus, session, query, calculation and evaluation tables;
* no Qdrant collection is created, recreated or deleted, and no payload index is created;
* no point is deleted, and no index is activated;
* no migration runs;
* no configuration changes, other than `chunker_config` insert-if-missing.

**Normal day, nothing changed:** the "every run" rows above, plus one lock row. There is no `financial_fact` write, no ingestion and no index operation.

## SEC limits and run time

All requests go through `HttpSecClient`:
* a declared User-Agent;
* a shared limiter of 5 requests/s, with a 9/s ceiling;
* bounded retries with backoff and `Retry-After`;
* a circuit breaker.

Issuers are processed one at a time. About 108 issuers make roughly 450 requests a day, far below SEC's fair-access limit of 10 requests/s.

The **time budget** in the workflow is 300 minutes, and the job timeout is 345 minutes (GitHub's limit for a hosted job is 360; Actions minutes are free for a public repository). When the budget ends, the run stops starting issuers and downstream jobs and reports what was not done; a test keeps the budget at least 30 minutes below the timeout. Cancelling a run (or a job timeout) is safe: the step forwards one SIGTERM to the monitor, which releases its lock and writes its report. Before this was fixed, a cancel on 4 December (run 47280044395) killed the monitor without its handler, so the day stayed locked until the lock's one-hour lease expired.

**Measured run time (4 December 2026).** The first full run from a GitHub-hosted runner (run 47280044395) took about 5 minutes per issuer, so a 120-minute budget would have reached only about 25 of the 108 issuers, and every run starts again at the lowest CIK. The runner is about 0.24 s from the database (Supabase, ap-southeast-1), and the submissions upsert made four round trips per tracked filing (0.95 s per filing; a large filer has 250). The upsert now reads in two statements and writes in three, whatever the number of filings: a 256-filing upsert through a simulated 0.24 s round trip went from 1,026 statements and 250 s to 5 statements and 2 s (`tests/integration/test_sec_registry_pg.py`). The rest of an issuer's work takes about a minute, so a full day needs about two hours of the budget.

## Manual execution

```bash
python -m cii.cli.daily_monitor --dry-run                                     # selection and queue inspection only
python -m cii.cli.daily_monitor --confirm-production --acknowledge-write-set  # a real run (production environment)
python -m cii.cli.daily_monitor ... --cik 1751788 --no-downstream             # one issuer, monitor only (a limited run)
python -m cii.cli.daily_monitor ... --force-rerun                             # again, after a successful day
python -m cii.cli.daily_monitor ... --retry-failed-ingests                    # after an operator fixed a failed ingest
python -m cii.cli.daily_monitor ... --reproject-companyfacts                  # after a concept-group or extraction change
```

From GitHub: Actions → **Daily SEC monitor** → Run workflow. Inputs:
* `mode`: `dry-run` (the default) or `run`;
* `max_issuers`;
* `no_downstream`;
* `force_rerun`;
* `reproject_companyfacts`;
* `retry_failed_ingests`.

The workflow runs only on `main`.
