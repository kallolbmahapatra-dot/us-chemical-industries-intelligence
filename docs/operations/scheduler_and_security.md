# Scheduler, credentials and cost

**Status (4 December 2026, ADR-0021 accepted, owner approved):** The project owner has approved proceeding with ADR-0021 and the daily SEC monitoring implementation. The monitoring workflow is included in the application repository and configured for daily execution at 06:00 IST. Its implementation and automated test coverage have been validated through the recorded CI results. Production execution evidence, including the first successful scheduled run and issuer processing results, is recorded separately as operational evidence.

**Status at the release closeout (4 December 2026):** the owner created `production-monitor` and its 13 secrets on 4 December; every run since passed the secrets check (presence only: this project's automation cannot read environment settings, so the deployment-branch restriction to `main` is for the owner to confirm). Manual runs are demonstrated; no scheduled run has been observed yet. **Notifications:** GitHub sends scheduled-run notifications to the account that created or last changed the cron line, and associates scheduled runs with it; here that is the automation's commit identity (GitHub account `claude`, read-only on this repository). The owner should disable and re-enable the workflow from their own account. Details: `daily_sec_monitoring.md` and `docs/verification/daily_monitor_activation_20261204/REMEDIATION_AND_VALIDATION.md`.

*Earlier status, kept for history:* **Operational status (last checked 2026-12-03, 23:10 UTC):** not operational yet. The GitHub environment `production-monitor` and its 13 secrets are not configured (this project's automation is refused on GitHub's environment and secret APIs, HTTP 403), so no dry run, limited run or successful scheduled production run has been demonstrated, and no issuer has been processed by the monitor. The first scheduled event is due 2026-12-04 00:30 UTC and is expected to stop at the secrets check (exit 78) and write nothing. The availability data is overdue: the last successful check was 2026-11-30 00:22 UTC.

## Choice of scheduler

| Option | Reaches the production database? | Cost | Reliability | Decision |
|---|---|---|---|---|
| Render cron job | yes | **paid** (Render cron jobs are not on the free plan) | good | rejected: cost |
| In-process scheduler in `cii-web` | yes | free | **poor**: the free instance sleeps after inactivity and has 512 MB, too little for ingestion beside the web app | rejected |
| Supabase `pg_cron` | database only | free | cannot run the Python pipeline, SEC client or embeddings | rejected |
| **GitHub Actions scheduled workflow** | yes: Supabase Postgres is reachable over TLS (`sslmode=verify-full`) with the `cii_worker` role; SEC, Supabase Storage, Qdrant Cloud and the IIT endpoints are internet services | free within the account's Actions minutes; never billed when the spending limit is $0 | runs only from `main`; may start late under load | **chosen** |

**Confirmed by the first scheduled run (after activation).** Several things can only be measured on GitHub's runners:
* that a GitHub-hosted runner can reach each service: database, storage, Qdrant and the IIT embedding endpoint;
* how long a full run takes;
* the minutes it uses.

If the IIT embedding endpoint refuses GitHub runners, index builds fail. The new filings then stay outstanding and the run reports `partial`, while monitoring and ingestion still work.

## Cost

* **Private repository:** GitHub Free includes 2,000 Actions minutes a month, shared with CI.
  * The daily run's duration has not been measured; the first runs will show it. The estimate is 30–45 minutes for 108 issuers, or 900–1,350 minutes a month.
  * One CI run of this repository uses about 35 minutes (5 parallel jobs of 6–8 minutes; run 47187946011).
  * Together they can exceed the quota.
* **At the $0 spending limit** (GitHub's default for free accounts), runs beyond the quota are refused, never billed.
* **Public repository:** Actions minutes are free and unlimited.

There is no other recurring cost.

## Missed runs and an exhausted quota

* **GitHub skips or delays a scheduled run.** GitHub may start scheduled runs late and, under heavy load, drop them. 00:30 UTC avoids the busiest time, the top of the hour.
  * A dropped run writes nothing and leaves no lock row.
  * Issuers keep their previous check. Once a check is older than 48 hours, answers carry the overdue notice; it is never hidden.
  * The next run catches up. Detection compares the stored state with SEC rather than replaying events, so filings published on the missed day are found and processed then.
  * A manual run (`workflow_dispatch`, mode `run`) can stand in for a missed day.
* **The free minutes run out (private repository, $0 limit).** GitHub refuses to start the job. Nothing runs and nothing is written; the run shows as failed in Actions.
  * Freshness decays as above until the quota resets with the billing cycle.
  * Remedies: make the repository public (free minutes), or run CI less often. A higher spending limit would be a paid decision, which ADR-0019 does not authorize.
* **A public repository with no activity for 60 days** has its scheduled workflows disabled by GitHub. Re-enable it in Actions.

## Secrets (owner action)

**State on 2026-12-03, 22:00 UTC:** the pull request is merged (`f3b5d49`) and the workflow is enabled; the environment and its secrets do not exist yet. They cannot be created from the session that implemented the monitor: its GitHub access is refused on the environments and secrets APIs (HTTP 403), so this is the owner's step. A scheduled run that starts before it makes GitHub create the environment with no rules; that run stops at the secrets check (exit 78) and writes nothing.

**Fastest path (recommended): the helper.** `tools/setup_production_monitor_env.py` reads the 13 names from the workflow file itself, copies each value from the `cii-web` service on Render, and never prints, logs or stores a value (values reach `gh secret set` on standard input only). It creates or updates the environment with no reviewers and the deployment-branch rule `main`, and refuses if any other rule exists. Tested by `tests/unit/deploy/test_setup_production_monitor_env.py` (7 tests).

```bash
export RENDER_API_KEY=...   # Render dashboard -> Account settings -> API keys
gh auth login               # the repository admin account
uv run --locked python tools/setup_production_monitor_env.py            # plan: names and present/MISSING only
uv run --locked python tools/setup_production_monitor_env.py --apply    # create/restrict the environment, set the 13 secrets
uv run --locked python tools/setup_production_monitor_env.py --verify   # compare the environment's secret names
```

The plan was run in this session against the live Render service: all 13 names "present on Render", exit 0 (presence only; no value was displayed).

**By hand** (Settings → Environments), equivalent:

1. **Deployment branches and tags:** "Selected branches and tags", rule `main` only. Pull-request workflows and other branches then cannot read its secrets.
2. **Required reviewers:** leave this off. A required reviewer would hold every scheduled run until someone approves it.
3. **Secrets:** add these 13 environment secrets (not repository secrets). Copy each value from the `cii-web` service on Render; the workflow's checks require each name to exist there. Never put them in the repository.

| Secret | Why the monitor needs it | Required |
|---|---|---|
| `CII_WORKER_DATABASE_URL` | Connection of the `cii_worker` role: catalogue, registry, availability, jobs, documents and facts writes. This is least privilege for this work: never the migrator or a superuser. | yes: the run is refused without it |
| `CII_DATABASE_SSL_ROOT_CERT_PEM` | the database CA, so TLS is verified (`sslmode=verify-full`); written to a `0600` file at run time | yes |
| `CII_SEC_USER_AGENT_ORG`, `CII_SEC_USER_AGENT_EMAIL` | the declared SEC User-Agent that SEC fair access requires; no SEC request is made without it | yes |
| `CII_OBJECT_STORE_ENDPOINT_URL`, `CII_OBJECT_STORE_REGION`, `CII_OBJECT_STORE_BUCKET`, `CII_OBJECT_STORE_ACCESS_KEY_ID`, `CII_OBJECT_STORE_SECRET_ACCESS_KEY` | Supabase Storage. It holds content-addressed snapshots of SEC responses and documents, and is where the download test and ingestion read and write. Writes are also gated by `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=cii-artifacts`. The Supabase S3 keys are project-wide, a documented limitation. | yes (all five) |
| `CII_QDRANT_URL`, `CII_QDRANT_API_KEY` | the serving index: incremental builds of newly ingested filings and the retrieval check. Writes are gated by `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e2`. | for indexing; without them new filings stay outstanding and the run is `partial` |
| `CII_IIT_EMBEDDING_API_KEY`, `CII_IIT_EMBEDDING_CA_BUNDLE_PEM` | embeddings for new chunks and for the retrieval check's query; the CA bundle verifies the IIT endpoint's TLS | for indexing (as above) |

**Not passed, on purpose:**
* `CII_IIT_EMBEDDING_BASE_URL`: production uses the built-in default endpoint, and an unset secret would arrive as an empty string that the settings reject.
* `CII_IIT_API_KEY` and `CII_IIT_CA_BUNDLE_PEM`: the monitor makes no chat-model call.
* `CII_SESSION_HMAC_KEY`: no visitor sessions.
* `CII_DATABASE_URL`: the web role's connection; the monitor uses the worker role.

**Controls in the workflow** (pinned by `tests/unit/deploy/test_daily_monitor_workflow.py`):
* triggers are `schedule` and `workflow_dispatch` only, with no `pull_request`;
* the job runs only on `main`, in the protected environment;
* `permissions: contents: read`;
* `concurrency: daily-sec-monitor`;
* `timeout-minutes: 345`, with the monitor's own time budget (300 minutes) at least 30 minutes below it.

How secrets are handled:
* Secrets are **never set at job level**. Only two steps receive them: the step that writes the CA bundles (the two `*_PEM` secrets) and the step that runs the monitor.
* Checkout, Python setup, the locked dependency installation and the artifact upload run without them.
* The presence check sees only booleans (whether each secret is set).
* No value is echoed. CA bundles become `0600` files in the runner's temporary directory, and the runner is discarded after the job.
* Manual-run inputs reach the shell only as environment variables; `max_issuers` must be a whole number.

**Recommended hardening (owner):** pin `actions/checkout`, `actions/setup-python` and `actions/upload-artifact` to full commit SHAs in both workflows. The repository's CI pins them by major tag today, and this workflow follows that convention. None of these actions receives a secret.

## Disable and re-enable

* **Disable:** Actions → Daily SEC monitor → ⋯ → **Disable workflow** (or `gh api -X PUT repos/<owner>/<repo>/actions/workflows/daily-sec-monitor.yml/disable`). Removing the environment's secrets also stops real runs: each run then fails visibly at the secrets check.
* **Re-enable:** Actions → Daily SEC monitor → **Enable workflow**. Note that GitHub disables scheduled workflows in **public** repositories with no activity for 60 days.

## Monitoring and alerting

* A failed or partial run makes the workflow run fail (non-zero exit code). GitHub then e-mails the workflow's last editor and repository watchers, depending on their notification settings. A day with nothing selected (an empty catalogue or the wrong database) is a failed run, never a success.
* The step summary and the 90-day artifact keep each run's report.
* Within CII, the System & data status page and each answer's availability notice show the last successful check per issuer. An issuer not checked for over 48 hours stays visibly overdue.
