# 08. Production deployment readiness

**Status:** `main` `3b8d7f4c` is **technically ready to deploy**: CI is green, including the production-image job, and
there is no schema dependency. **Deployment is NOT approved and was NOT performed.** No Render setting was changed.

## 1. Current deployment (VERIFIED, Render API GET only, 2026-12-01 about 22:22Z)

Evidence: `evidence/render_readonly/render_service_deploys_envnames.json`.

| Item | Value |
|---|---|
| Services in the account | **1**: `cii-web` (`srv-dc4p0q4ipgvc738euof0`), `web_service`, plan **free**, Docker, Singapore, 1 instance, `https://cii-web.onrender.com`, health check `/_stcore/health` |
| Worker / cron resources | **none** (no `background_worker` or `cron_job` service; 0 env groups) |
| Tracked branch / auto-deploy | `claude/zen-pascal-ay5u12` / `autoDeploy: no` |
| Live deploy | `dep-dc6ftj56e07s73drobtg`, status `live`, trigger `api`, commit **`43322c9dae1d0b999c1f70cf3f7098ccffaa52d5`** (merge of PR #38), finished 2026-11-30 04:44:27Z |
| Relation to `main` | `43322c9d` is an ancestor of `main`. `main` is 54 commits ahead, including the merges of PRs #39, #40, #42 (retention) and #43–#47 (`git log --merges 43322c9d..origin/main`) |
| Env vars | 32 **names**; values were not read into any output. `CII_WORKER_DATABASE_URL` is **still set** on `cii-web` (F-10) |
| Container role | no `CII_CONTAINER_ROLE` / `CII_BOOTSTRAP_*` names, so the service runs the **web** role |

**Public probes** (VERIFIED with `curl` through the sandbox egress proxy, 22:25–22:27Z):
- `/_stcore/health` returned `200 ok`. The first request took 62.8 s: the Free instance was asleep and cold-started.
- `/` returned 200 `text/html` with `strict-transport-security: max-age=31536000`, `x-content-type-options: nosniff`,
  `referrer-policy: no-referrer`, `x-frame-options: DENY`, and
  `content-security-policy: frame-ancestors 'none'; object-src 'none'; …`.
- An unknown path returned Streamlit HTML with no stack trace.
- `/health/ready` on the UI host returned Streamlit's catch-all HTML, not the API (`api_not_exposed_on_ui_host: pass`).
- TLS certificate: `CN=onrender.com`, issuer Google Trust Services WE1, valid until **2027-02-17** (`curl -v`).

**Tool limitation (recorded, not a site failure).** `python -m cii.deploy.validate public` builds its HTTP client with
`trust_env=False`. It therefore bypasses the sandbox proxy, and reported `ConnectError` for `ui_health`, `ui_page` and
`error_pages_sanitized`. Its `https_certificate: pass` ("expires in 29 days") came from a direct socket that this
sandbox intercepts. Render's real certificate expires 2027-02-17, so that PASS is **not** valid evidence. Run the
validator from an unproxied network for a clean report.

**Can the current deployment stay up while the release is pending?** Yes (INFERRED from verified facts).
- It does not depend on 0019, and it has no runtime revision check (`git grep head_revision|current_revision` at
  `43322c9d`: none outside the migration module).
- 0019 adds a function that this build never calls.
- A retention apply is also safe alongside it. The old `resolve()` refuses any session whose `expires_at` has passed
  (24 h TTL), and every session that retention can delete has been inactive for at least 3 days, so the old build
  never touches a deleted row.
- Residual risk: F-10. The worker credential sits on the web service.

## 2. Deployment runbook for `main` (for a later, separately approved run)

1. **Commit:** `3b8d7f4c88c4945e6e9d38a3882e333ab157aff1`. Deploy by commit, through the Render API or dashboard
   "Deploy a specific commit". Do **not** switch the tracked branch or turn on auto-deploy as part of this change.
2. **Build and image:** `docker/Dockerfile.production` with `VCS_REF` = the commit. CI run 46738957997
   `production-image` built and smoke-tested exactly this commit (non-root UID 10001, unsafe-config guard exit 78,
   probes healthy, clean SIGTERM). Render builds from the same Dockerfile. Check its build log for the same commit.
3. **Configuration:** no new required variable since `43322c9d`. The `render.yaml` diff is a comment; the
   `.env.example` additions document existing settings (#45). Keep every current value. Do not remove
   `CII_WORKER_DATABASE_URL` in the same change: that is a separate approval (B-09).
4. **Migration dependencies:** none for the web role. 0019 is independent: before, after, or never for the web.
5. **Health:** Render's health check `/_stcore/health` must return `200 ok`. Allow for a Free-tier cold start of
   about 60 s.
6. **Readiness:** in the container, `python -m cii.deploy.healthcheck web` must report `{"healthy": true}`, with `ui`
   and `api` both ok. Externally, run `python -m cii.deploy.validate public --url https://cii-web.onrender.com` from
   an unproxied network: no `fail` other than an expected certificate warning.
7. **Session gate:** a new visitor must accept the advisory before any research call; the advisory version is
   unchanged. New in `main` (PR #42): when a session row no longer exists, `save()` reports it and the request is
   refused as `session_invalid`, like an unknown token. Without retention running, rows never disappear, so visitors
   see no difference. Acceptance: open a session, accept the advisory, run one question, reload the session.
8. **Rollback:** redeploy commit `43322c9dae1d0b999c1f70cf3f7098ccffaa52d5` by API or dashboard. No database step is
   needed, because the web change has no schema dependency. This is `ROLLBACK_PROCEDURE.md` §2.
9. **Log monitoring (first 30 min and first day):** Render logs for 5xx responses, `session_invalid` spikes, database
   connection errors (`StorageError`), memory restarts (512 MB Free limit), and startup-guard exits (code 78).
10. **Post-deployment acceptance:**
    - the deployed commit reads `3b8d7f4c` (`GET /v1/services/{id}/deploys`);
    - health is 200 and security headers are present (as in §1);
    - one end-to-end research question returns cited evidence;
    - no errors in logs for 30 minutes;
    - the service stays the only Render resource, with no worker or cron created.

**Approval wording requested:**

> Approve: deploy commit `3b8d7f4c` to `cii-web` (no configuration change).
