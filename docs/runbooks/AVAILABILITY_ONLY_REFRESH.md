# Runbook: availability-only SEC refresh (production, owner-executed)

**Command:** `python -m cii.cli.availability_refresh` (commit `58f72e3` and later).
**Verifier:** `python tools/availability_refresh_evidence.py`, which only reads.
**Status on 4 December 2026, 11:40 UTC:** freshness was restored by the daily monitor, not by this runbook. The monitor's full run 47299479987 (08:44–11:18 UTC) recorded a successful availability check for each of the 107 eligible issuers, through the same availability writer and with no direct SQL. This runbook stays the fallback for a day the monitor misses. Evidence: `docs/verification/daily_monitor_activation_20261204/ACTIVATION_EVIDENCE.md`. The two statuses below are historical.
**Re-check on 2026-12-03, 23:14 UTC (owner asked for a manual refresh):** still not run. From the automation container the production database host does not resolve (DNS failure), so the approved command cannot connect, and no other write path was used. Read-only snapshot `docs/verification/final_execution_20261203/production_readonly/snapshot_20261203T2314Z.json`: 108 of 108 eligible issuers overdue; latest successful check 2026-11-30 00:22:20 UTC; comparison with the post-deploy snapshot: safety PASS, refresh NONE. To refresh, the owner runs §3–§5 below from their own machine.
**Executed by:** the repository owner. Agents prepare and verify; they do not run the production refresh.
**Status on 2026-12-03, 22:00 UTC:** not run today. All 108 eligible issuers are overdue (last successful check 2026-11-30 00:22 UTC; read-only snapshot `docs/verification/final_execution_20261203/production_readonly/snapshot_20261203T2126Z.json`). The agent session that prepared the final release cannot reach the production database (its container has no route to Postgres), so it could not run this command, and it did not use direct SQL to manufacture results. Freshness is restored either by the owner running this runbook, or by the first full run of the daily monitor once its environment secrets exist (`docs/operations/daily_sec_monitoring.md`): that run performs the same availability check for every eligible issuer, plus conditional processing.

## 1. What it does, and what it must not do

It does two approved service calls for each research-eligible issuer, one issuer at a time. Eligible means classification `core` or `adjacent`, and SEC reporting status `active`. On 2026-12-03 there were 108 such issuers.

1. `discovery.refresh_issuer(cik)` fetches the issuer's SEC submissions from SEC. The process's SEC cache lives in memory and starts empty, so `CII_WORK_DIR` is ignored.
2. `RuleBasedAvailabilityService.evaluate(issuer_id, download_test=True)` applies the approved availability rules unchanged: the 48-hour freshness window, and tier A requires `primary_download == ok`.

An issuer counts as refreshed only when all three hold:
* SEC answered its submissions request with HTTP 200 in this process;
* the evaluation raised nothing;
* the stored `availability_run` is `succeeded`.

Anything else counts as a failure. A failed issuer keeps its previous successful check and stays overdue. The command then exits with code `3` (partial), and the report says **partial**.

**Never done (by construction, and covered by tests in `tests/integration_app/test_availability_only_refresh.py`):**
* no ingestion job is enqueued, leased or run: no `_queue_latest_ingest`, `filing_ingest` or `index_build`, and no unrestricted worker;
* no filing ingestion, sectioning, chunking or dense units;
* no Qdrant call: the vector store is never constructed, so no index build, activation or collection change;
* no `financial_fact` write: the Company Facts projection is switched off in this command;
* no migration, and no change to configuration, retention, storage, providers or deployment;
* no change to the freshness window.

## 2. Declared write set

The command refuses to run without `--acknowledge-write-set`. It prints the set below with `--dry-run`. The owner accepted this set on 2026-12-03.

| Table / store | What is written |
|---|---|
| `sec_request_log` | one row per SEC request: submissions, Company Facts, and the smoke test's archive documents |
| `source_artifact`, `storage_location` + bucket `cii-artifacts` | a `submissions_json` and a `companyfacts_json` snapshot per issuer, only when the content changed (content-addressed). For the download smoke test, the filing header and primary document of the latest 10-K / 10-Q in the window, when not already stored. |
| `issuer` | `last_seen_at`, `latest_submissions_artifact_id`, and the submissions-derived fields (name, filer category, fiscal year end, reporting and listing status) |
| `issuer_alias`, `issuer_ticker_observation`, `issuer_sic_observation` | observations derived from the submissions |
| `filing`, `filing_issuer` | rows for filings listed in the new submissions snapshot. This is registry metadata only: no document is ingested. |
| `filing` (archive CIK), `filing_header_filer` | when the smoke test resolves a filing's archive directory |
| `issuer_eligibility_decision` | appended only if the submissions change an issuer's eligibility outcome |
| `ingestion_event` | the smoke test's fetch and parse-smoke events |
| `availability_run` | one row per evaluated issuer |

**Must not change:** every other table in schema `cii`, and in particular:
* `financial_fact`: count, value digest and `max(last_seen_at)`;
* `ingestion_job`;
* `document_section`, `document_chunk`, `dense_unit`, `dense_unit_plan` and `corpus_*`;
* `index_manifest` (including `point_count`) and `chunk_index_entry`;
* `worker_heartbeat`;
* the schema version in `cii_meta.alembic_version`.

**Ambient (not failures):** visitors using the live site write `chat_session`, `query_run`, `query_step`, `answer_evidence`, `model_usage_ledger` and `calculation_*` during the window.

## 3. Environment requirements

Run from a checkout of the tested commit, on your own machine, with Python 3.12 and `uv`. Copy the values from the `cii-web` service's environment in the Render dashboard. Never paste them into a chat, an issue or a commit.

| Variable | Value |
|---|---|
| `CII_ENVIRONMENT` | `production` |
| `CII_WORKER_DATABASE_URL` | the `cii_worker` connection URL. Catalogue writes need this role; the command uses it as the database URL. |
| `CII_DATABASE_SSL_ROOT_CERT` | **path** to the database CA bundle. Save the PEM text of the service's `CII_DATABASE_SSL_ROOT_CERT_PEM` to a file outside the repository (`chmod 600`). Connections use `sslmode=verify-full`. Only the container entrypoint converts a `_PEM` variable to a file; a local run needs the path. |
| `CII_SEC_EGRESS_AUTHORIZED` | `true` |
| `CII_SEC_USER_AGENT_ORG`, `CII_SEC_USER_AGENT_EMAIL` | the production SEC user agent |
| `CII_OBJECT_STORE_ENDPOINT_URL`, `CII_OBJECT_STORE_REGION`, `CII_OBJECT_STORE_BUCKET`, `CII_OBJECT_STORE_ACCESS_KEY_ID`, `CII_OBJECT_STORE_SECRET_ACCESS_KEY` | Supabase Storage (S3) |
| `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET` | `cii-artifacts` |
| `CII_DISCOVERY_TRACK_INACTIVE_FILINGS` | `false` (as in production) |
| `CII_SESSION_HMAC_KEY` | any 64-character value. It is not used by this command, but settings validation requires it. |

**Leave unset:** `CII_QDRANT_URL`, `CII_QDRANT_API_KEY`, `CII_IIT_*` and `CII_WORK_DIR`. Without them, the process cannot reach the vector store or a model even by mistake. Settings validation succeeds without them (checked on 2026-12-03).

**Network:**
* your machine must reach the database host named in the worker URL. Use the pooler URL if your network is IPv4-only.
* it must also reach `data.sec.gov`, `www.sec.gov` and the Supabase Storage endpoint.

**Duration:** about 30 minutes for 108 issuers. The previous full refresh, on 2026-11-30, ran from 23:50 to 00:22 UTC. SEC requests are limited to 5 per second.

## 4. Preflight checklist

Tick each item before step 5.

- [ ] The checkout is at the tested commit: `git rev-parse HEAD` matches the commit recorded in `capstone/submission/completion_evidence.md`.
- [ ] `uv sync --locked --extra dev --python 3.12` succeeded.
- [ ] The environment from section 3 is exported in this shell only (for example `set -a; . ./refresh.env; set +a`). The file `refresh.env` is outside the repository, or listed in `.gitignore`, and is deleted afterwards.
- [ ] No Qdrant or IIT variable is set: `env | grep -E 'CII_(QDRANT|IIT)_'` prints nothing.
- [ ] No other refresh, worker or bootstrap job is running. Render shows only `cii-web` (web role) live.
- [ ] Recovery point taken. This is recommended because the Free plan has no managed backups:

    ```bash
    python tools/supabase_logical_backup.py export --project-ref <project-ref> --out <backup-dir>
    ```
- [ ] Pre-snapshot taken. It is read-only:

    ```bash
    python tools/availability_refresh_evidence.py snapshot --out pre.json
    ```
- [ ] Dry run reviewed. It sends no SEC request and makes no write. It prints the issuer count and the write set:

    ```bash
    python -m cii.cli.availability_refresh --dry-run --summary-json dry_run.json --report-md dry_run.md
    ```

  Expected result: exit code `0`, 108 issuers selected, `ingestion_job` counts all zero, and the declared write set printed.

## 5. Execution

```bash
python -m cii.cli.availability_refresh --confirm-production --acknowledge-write-set \
    --summary-json refresh_summary.json --report-md refresh_report.md
```

The command prints one JSON line per issuer while it runs. Exit codes:
* `0`: every issuer was refreshed;
* `3`: partial (see the report's failure table);
* `78`: refused before any write (see the reasons it printed).

To retry only the issuers that failed, once SEC is healthy, repeat `--cik 0001234567` for each one. The newest successful check wins.

## 6. Verification

1. Take the post-snapshot, then compare:

   ```bash
   python tools/availability_refresh_evidence.py snapshot --out post.json
   python tools/availability_refresh_evidence.py compare pre.json post.json \
       --refresh-summary refresh_summary.json --out-json verdict.json --out-md verdict.md
   ```

   * **Safety verdict PASS:** nothing outside the declared and ambient sets changed. **FAIL:** an unexpected write. Stop and report it, listing the failing checks from `verdict.md`.
   * **Refresh verdict COMPLETE / PARTIAL / NONE:** how many eligible issuers have a successful check newer than the pre-snapshot. Report a partial refresh as **partial**, never as complete.
   * Exit codes: `0` means PASS and COMPLETE; `3` means PASS with PARTIAL or NONE; `1` means FAIL.
2. Review the tier changes in `verdict.md`. A downgrade (A to B or C) whose failure reason is a download or network error is transient. Re-run `--cik` for those issuers.
3. Live check on <https://cii-web.onrender.com>:
   * ask a Dow + LyondellBasell comparison, a Dow-only question and a LyondellBasell-only question;
   * each answer must show at most one grouped availability notice, and no notice at all if every issuer in scope was refreshed within 48 hours;
   * values and citations must match the previous answers;
   * open each answer's trace ("Open its trace") and record its run id and model.

## 7. Rollback and recovery

* **Nothing to undo for a normal run.** `availability_run` is append-only history. The newest successful check per issuer is what the application reads, so a new run supersedes the old one without deleting it. The other writes are content-addressed snapshots and registry metadata that a later refresh would write anyway.
* **A run partly done** (interrupted or partial): issuers already refreshed keep their new check, and the others keep their previous one. Re-run, limited to the remaining CIKs.
* **A wrong tier after a transient SEC error:** re-run `--cik` for the affected issuers when SEC is healthy. Do not edit `availability_run` by hand.
* **An unexpected write** (safety FAIL): stop. Do not re-run. Keep `pre.json`, `post.json`, `verdict.*` and `refresh_summary.json`. Compare the affected tables against the logical backup. Restoring from the backup is a separate, explicitly authorized operation: `tools/supabase_logical_backup.py verify-restore` validates a backup in a disposable database first.
* **The application:** this command does not touch the deployed service, so no redeploy or rollback of `cii-web` is involved.
* **Credentials:** delete `refresh.env` and the CA file, and clear the shell history of any line that contained a value.

## 8. Evidence to keep

Keep `dry_run.json`, `refresh_summary.json`, `refresh_report.md`, `pre.json`, `post.json`, `verdict.json` and `verdict.md`. None of them contains a secret. Add them to `docs/verification/` in a commit that names the revision that ran.
