# CI/CD report and production deployment report

**Date:** 2026-11-26 · **Branch:** `claude/awesome-bell-hchifv` · Deliverables 10 and 11.

## 1. CI/CD (deliverable 10)

Workflow: `.github/workflows/python-ci.yml`.

### 1.1 What changed in this session

| Change | Why |
|---|---|
| `push` trigger on `claude/**`; `pull_request` trigger for PRs into `deployment/**` | The closeout branch `claude/pensive-fermi-ndfyta` had **never** been validated in CI: no trigger matched it (closeout `TEST_EXECUTION_REPORT.md` §3). The PR into `deployment/production-hosting-20261125` would not have run CI either. |
| New job `unit-tests-py313` (unit suite without a database + the three contract snapshot checks) | Python 3.13 compatibility; the snapshots must be byte-identical on both interpreters. First run failed because `uv run` followed `.python-version` (3.12) and rebuilt the environment without the dev extras; fixed with `UV_PYTHON=3.13` for the job (reproduced locally in a clean worktree). |
| Trivy image scan in `production-image` (scanner pinned by registry index digest) | Container vulnerability scanning was missing (hosting register C-5). Fails on a fixable CRITICAL; lists fixable HIGH. |

### 1.2 Coverage

| Requirement | Job / step |
|---|---|
| Python 3.12 | `unit-tests`, `postgres-tests`, `security-scans` |
| Python 3.13 | `unit-tests-py313` |
| Ruff | `unit-tests` (`ruff check cii app tests tools api_contract`) |
| Strict mypy | `unit-tests` (`mypy cii`) |
| Unit tests (warnings are errors) | `unit-tests`, `unit-tests-py313` |
| PostgreSQL integration (disposable PostgreSQL 16, full migration chain) | `postgres-tests` |
| API contract snapshots | `unit-tests`, `unit-tests-py313` |
| Lock check | `unit-tests` (`uv lock --check`) |
| Dependency audit | `security-scans` (`pip-audit --require-hashes`) |
| Secret scanning (history + working tree) | `security-scans` (gitleaks 8.30.1, SHA-256 verified) |
| Container build, non-root, no secrets/tests, guard refusal, web smoke, clean stop | `production-image` |
| Container vulnerability scan | `production-image` (Trivy) |
| Deployment artifact validation | `unit-tests` (`tests/unit/deploy/test_deployment_artifacts.py`: digest-pinned base image, Blueprint env vars documented, every variable the code reads documented, required deployment documents present, no credential-shaped values) and compose `config` validation |

No control was weakened, skipped or removed.

### 1.3 Results

See `README.md` §4 for the final local and CI results of the last commit.

| Run | Commit | Result |
|---|---|---|
| [45888388725](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45888388725) | `399b125` | `unit-tests`, `postgres-tests`, `production-image`, `security-scans` passed; `unit-tests-py313` failed (environment issue, fixed in `6ef682d`). First Trivy scan: 0 CRITICAL, 1 HIGH (`libzstd1` CVE-2026-124851) |
| [45888804598](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45888804598) | `6ef682d` | all five jobs passed |
| [45889515852](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/45889515852) | `2f48b85` (includes the image fix `5fb94f4`) | all five jobs passed; Trivy 0 HIGH, 0 CRITICAL |

## 2. Production deployment (deliverable 11)

### 2.1 Status: **DEPLOYMENT BLOCKED**

Nothing was deployed. No account, service, database, bucket, collection, domain or cost was created. This environment has no hosting-platform credentials, and the gates below require owner approvals that do not exist.

| Gate | Requirement | Status | What unblocks it |
|---|---|---|---|
| G0 | Platform, plan and recurring cost approved | **Blocked** — no owner approval; price not verifiable from here (`render.com` is blocked by this environment's network policy) | Owner confirms the price on Render's live pricing page and approves `cii-web` (and, for retention, a worker or the proposed cron job) |
| G1 | IIT reachable from the platform | **Unknown** | IIT coordinator answers the allow-list question (B-1); probe from the platform |
| G2 | Supabase project, four roles, private bucket, S3 keys | Not provisioned | Owner approval (A-3) |
| G3 | Migrations 0001–0017 applied after backup + rehearsal | Not applied | Rehearsal on a disposable Supabase project, backup, owner approval (A-4) |
| G4 | Secrets in the platform's secret manager | Not possible yet | After G0/G2 |
| G5 | First deployment on the temporary HTTPS domain | Not possible yet | After G0–G4 |
| G6 | Measure proxy hops; set `CII_UI_TRUSTED_PROXY_HOPS` | Not possible yet | After G5 |
| G7 | `cii.deploy.validate public/internal` on the live URL | Not possible yet | After G6 |
| G8 | Advisory approved; retention period (D-24) approved, configured and a worker/cron running; provider terms obtained; edge rate limit; backup restore and rollback rehearsed | **Not met** (retention *mechanism* now exists) | Owner decisions B-2/B-3/B-6/B-7, D-24 |

### 2.2 Platform facts (indicative, not verified)

Web search snippets of Render pages (not the live pages; the snippet of the pricing page was indexed about 240 days ago): Starter instance US$7/month with 512 MB RAM and less than one CPU, also the starting price for background workers; billing prorated by the second; a per-minute table whose smallest tier is shown at US$0.00016/minute; regions `oregon`, `ohio`, `virginia`, `frankfurt`, `singapore`; cron schedules are evaluated in UTC. The Blueprint reference now lists compute plan ids such as `0.5c-512mb`; whether `plan: starter` (used in `deploy/render.yaml`) is still accepted must be checked in the Blueprint validator. **These are not approved costs.** Sources: [Render pricing](https://render.com/pricing), [Blueprint YAML reference](https://render.com/docs/blueprint-spec), [How Render handles scheduled tasks](https://render.com/articles/how-render-handles-scheduled-tasks).

Estimated recurring cost if approved as prepared (unverified): web service ≈ US$7/month; retention by daily cron job ≈ cents per month (about one minute per day), or ≈ US$7/month for an always-on worker; Supabase, Qdrant and IIT costs depend on plans the owner chooses.

### 2.3 What was validated without deploying

| Check | Result |
|---|---|
| Production image build (`docker/Dockerfile.production`, proxy CA as build-only secret) | built locally; CI built it too |
| Non-root, no secrets or tests in image | pass (local + CI) |
| Start-up guard refuses unsafe production config | exit 78 (local + CI) |
| Web role smoke: health, page, security headers, sanitized errors, API not exposed | pass; `https_certificate` fails locally by design (no TLS) |
| Trivy image scan | CI: first scan 1 fixable HIGH (`libzstd1`), fixed in `5fb94f4`; re-scan 0 HIGH / 0 CRITICAL |

### 2.4 Rollback

Nothing is deployed, so there is nothing to roll back. For the code on this branch: the branch is not merged; reverting means not merging the PR, or `git revert` of the individual commits listed in `README.md` §3 (each is self-contained). After a future deployment, follow `docs/deployment/ROLLBACK_PROCEDURE.md` (redeploy the previous image; a live database rollback is a restore from backup because 0016 is forward-only). The new code adds no migration.
