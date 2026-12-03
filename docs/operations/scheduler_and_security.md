# Scheduler, credentials and cost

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

* **Private repository:** GitHub Free includes 2,000 Actions minutes a month, shared with CI. A daily run of about 30–45 minutes for 108 issuers uses about 900–1,350 minutes a month. With CI usage this can exceed the quota.
* **At the $0 spending limit** (GitHub's default for free accounts), runs beyond the quota are refused, never billed.
* **Public repository:** Actions minutes are free and unlimited.

There is no other recurring cost.

## Secrets (owner action)

Create the environment **`production-monitor`** (Settings → Environments):

1. Set **Deployment branches** to `main` only, so pull-request workflows cannot read its secrets.
2. Add these environment secrets. Copy the values from the `cii-web` service on Render. Never put them in the repository.

| Secret | Purpose |
|---|---|
| `CII_WORKER_DATABASE_URL` | the `cii_worker` role: catalogue, jobs, documents and facts writes (least privilege for this work; never the migrator or a superuser) |
| `CII_DATABASE_SSL_ROOT_CERT_PEM` | database CA (written to a private file at run time) |
| `CII_SEC_USER_AGENT_ORG`, `CII_SEC_USER_AGENT_EMAIL` | SEC fair-access contact |
| `CII_OBJECT_STORE_ENDPOINT_URL`, `CII_OBJECT_STORE_REGION`, `CII_OBJECT_STORE_BUCKET`, `CII_OBJECT_STORE_ACCESS_KEY_ID`, `CII_OBJECT_STORE_SECRET_ACCESS_KEY` | Supabase Storage (artifact snapshots). The Supabase S3 keys are project-wide: a limitation, documented. |
| `CII_QDRANT_URL`, `CII_QDRANT_API_KEY` | serving index (incremental builds only). Writes are also gated by `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e2`, which the workflow sets. |
| `CII_IIT_EMBEDDING_BASE_URL`, `CII_IIT_EMBEDDING_API_KEY`, `CII_IIT_EMBEDDING_CA_BUNDLE_PEM` | embeddings for new chunks |

**Controls in the workflow** (pinned by `tests/unit/deploy/test_daily_monitor_workflow.py`):
* triggers are `schedule` and `workflow_dispatch` only, with no `pull_request`;
* the job runs only on `main`, in the protected environment;
* `permissions: contents: read`;
* `concurrency: daily-sec-monitor`;
* `timeout-minutes: 150`.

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
