# Phase 4 (hosting): implementation report

| | |
|---|---|
| Repository | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| Branch | `deployment/production-hosting-20261125` (also mirrored to the session branch `claude/relaxed-lovelace-otvrpv`) |
| Pull request | [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24), **draft**, base `integration/full-application-20261125` (stacked on PR #23) |
| Base commit | `683ada1bf88b57981676c63d0ad94c4095893aa3` |
| Code commit | `dd4db9a982af3848cb212d994900de1a1a874c15` |
| Date | 2026-11-25 |
| **Overall status** | **Deployment-ready branch; nothing deployed.** The production image, start-up guard, supervisor, validator and documents exist and were verified in local containers, tests and a real browser. **No platform is selected, no account or resource exists, no cost was incurred, no live provider was contacted.** Public launch is blocked by owner decisions (section 9), above all that data retention is not enforced. |

Companion documents: [file change register](PHASE_HOSTING_FILE_CHANGE_REGISTER.md) · [test evidence](PHASE_HOSTING_TEST_EVIDENCE.md) ·
[open issues and owner decisions](PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md) · [`docs/deployment/`](../deployment/DEPLOYMENT_GUIDE.md).

## 1. How the work was done

The existing repository was cloned, the integration branch (PR #23) checked out, and its actual contents inspected before anything was
changed: Dockerfile and compose, API and UI start-up, worker, configuration (`cii/config.py`, `app/config.py`), health endpoints, middleware,
rate limiting, sessions, migrations and roles, object-store and Qdrant adapters, the live checks, ADR-0017/0018 and the earlier reports. Sealed
`architecture-design/` files, migrations `0001` to `0017` and historical evidence were not touched. No dependency was added.

## 2. What the inspection found (production gaps in the integrated application)

| # | Finding | Consequence if unaddressed |
|---|---|---|
| F-1 | `docker/Dockerfile` is a development image (contains fixtures, `uv`, dev paths). | not usable for production |
| F-2 | All visitors reach the API through the Streamlit server, so the API's per-client limit is **one shared bucket**. | one scripted visitor could lock everyone out |
| F-3 | The UI accepts plain `http` only for a loopback backend. | a split deployment needs a public, certificated API |
| F-4 | The chat key allows one active request and the API's queue and limiter are in-process. | the API must be a **single instance** |
| F-5 | The provider adapters need CA **file paths**; hosting platforms hold secrets as variables. | certificates would have to be committed or baked in |
| F-6 | `/health/ready` checks the database only; storage, Qdrant and IIT are not probed. | no way to validate a deployment |
| F-7 | Streamlit sends **no** security headers and makes a **plain-http request to a third party** (`checkip.amazonaws.com`) at start. | clickjacking exposure; unexpected egress |
| F-8 | The worker has no port and its sealed-schema heartbeat table is never written. | no worker health signal |
| F-9 | The `retention_gc` job has **no handler**. | no retention rule is enforced; blocks public launch |
| F-10 | Migrations: `0016` is forward-only, the other down scripts are development-only. | a live rollback is a restore, not a downgrade |
| F-11 | The IIT servers are addressed by IP on non-443 ports with private CAs; reachability from a hosting provider is unknown. | may constrain the platform |

## 3. Platform selection (brief section B)

Documented in [`PLATFORM_SELECTION.md`](../deployment/PLATFORM_SELECTION.md). The fit analysis is firm (it follows from F-3 to F-5 and was exercised
in containers); **the price and feature facts are not verified**, because the build sandbox's network allow-list blocked the hosting providers'
sites and four research attempts returned nothing. No figure was filled in from memory as verified.

**Recommendation (owner decides): Render, one paid `starter` web service in Singapore, about US$7 per month (unverified), worker deferred.** Fly.io
with a static egress address is the contingency if IIT filters by source address. Owner approval is required before any account, plan or resource.

## 4. What was implemented, against the brief

| Brief | Delivered |
|---|---|
| **A** inspect | Section 2; the detailed topology in `DEPLOYMENT_ARCHITECTURE.md`. |
| **B** platform | Section 3 and `PLATFORM_SELECTION.md`. |
| **C** architecture | One public `cii-web` container (Streamlit UI on `$PORT` plus API on `127.0.0.1`), an optional worker, a one-off migration role. All IIT, Qdrant and Supabase calls originate from the API process; **the UI process receives no provider credential** (allow-listed environment, unit-tested). |
| **D** Docker and configuration | `docker/Dockerfile.production` (multi-stage, digest-pinned, locked, non-root, root-owned code, no secrets, exec entrypoint, health check, SIGTERM); `compose.production.yaml` (read-only root, no capabilities, no privilege escalation, tmpfs scratch, TLS PostgreSQL); `deploy/render.yaml`; supervisor with graceful shutdown; heartbeat and probes; `.env.example` updated. Logging is the platform's managed stream (redacted JSON, server access log off). |
| **E** security | Start-up guard (fail closed in production); TLS verification unchanged and always on; separate chat and embedding CAs, keys and files (guard warns on reuse); UI security headers (nosniff, frame denial, referrer, permissions, COOP, HSTS, limited CSP); API headers (existing); CORS **empty** by design (the browser never calls the API) with the guard refusing plain-http origins; per-visitor rate limiting via validated address forwarding; request-size limits and error sanitisation (existing); health endpoints reveal only fixed tokens; PEM certificates as private files. |
| **F** secrets and variables | `ENVIRONMENT_VARIABLES.md` (every variable; a test fails if the code reads one that is not listed); the secret-entry checklist in `SECURITY_CHECKLIST.md`; manifest with `sync: false` for every secret; no value anywhere (a test and gitleaks check). |
| **G** database and storage | `DEPLOYMENT_GUIDE.md` sections 4 and 5: role provisioning (SQL with placeholders), session-pooler and CA instructions, private bucket, migration review and run, backups (`BACKUP_AND_RECOVERY.md`), retention (`DATA_RETENTION_AND_LOGGING.md`). **Nothing was executed**: no migration, bucket, upload or production change. |
| **H** domain and HTTPS | `DEPLOYMENT_GUIDE.md` section 10: temporary platform address for the first release; custom-domain and DNS procedure; no domain purchased, no DNS changed. |
| **I** validation | `python -m cii.deploy.validate public|internal` (UI, liveness, readiness, database, storage, Qdrant, IIT chat, embeddings opt-in, worker heartbeat, per-visitor limits); non-destructive; no write to Qdrant, Supabase or a bucket. |
| **J** documentation | All seven required documents plus `PLATFORM_SELECTION.md` and `DATA_RETENTION_AND_LOGGING.md`. "Record the actual platform selected": **none is selected**; this is stated, not hidden. |
| **K** acceptance | Section 5. |

## 5. Acceptance criteria

| # | Criterion | Assessment |
|---|---|---|
| 1 | Deployment files are implemented | **Met** (Dockerfile, compose, manifest, entrypoint, supervisor, probes). |
| 2 | Production configuration is documented | **Met** (`ENVIRONMENT_VARIABLES.md`, guide, architecture). |
| 3 | Security checks are implemented | **Met** for what can be implemented offline (guard, headers, forwarding, validator). Items that need a live platform are listed as OWNER in `SECURITY_CHECKLIST.md`. |
| 4 | Health checks work | **Met in containers**: liveness, loopback API readiness, worker heartbeat, container `HEALTHCHECK`. Not exercised on a platform. |
| 5 | Deployment can be reproduced | **Met locally** (image and validation stack from the repository). **Not shown on a platform.** |
| 6 | Rollback is documented | **Met**, **not rehearsed** (no platform). A rehearsal log is provided for the owner. |
| 7 | Costs and platform requirements are known | **Requirements: met. Costs: not met**, they are unverified (section 3). |
| 8 | Owner approvals for paid resources and live changes are obtained | **Not obtained, by design.** The approval list is in the open-issues register. |

## 6. Problems met, alternatives considered, decisions taken

| # | Problem | Alternatives | Decision and why |
|---|---|---|---|
| 1 | **Topology**: UI and API as two services, or one container | (a) two public services; (b) two services with a private network; (c) one container, API on loopback | **(c)**. The UI refuses plain http to a non-loopback API (a), (b) need a public or private HTTPS API; the API must be one instance anyway; keeping it unreachable removes docs, session endpoints and forged-header risk; one fewer paid service. Cost: they restart together. An https split remains possible without code change. Verified: API refused on the external address. |
| 2 | **Certificates** need file paths, platforms hold variables | commit certs; mount platform secret files (not on every platform); materialise from variables | **Materialise from variables** at start into `0600` files in a `0700` directory; PEM text or base64; only certificates accepted (a private key is refused). Works on every platform; nothing in Git or the image. |
| 3 | **Shared rate-limit bucket** | raise the API limit; per-session limits only; forward the visitor address; an edge-only limit | **Forward the address** (validated IP, taken the configured number of hops from the right, context variable per script run), with the API trusting exactly one hop. Raising the limit removes the protection; session limits do not stop new-session spam; an edge limit is still required but cannot be the only layer. The hop count is platform-specific, so default **0** (shared limit, never over-trusting) plus an opt-in diagnostic that logs a **count**, and a validator probe that proves separate buckets. |
| 4 | **UI security headers** | accept the gap; a reverse proxy (nginx/Caddy); patch Streamlit's middleware list | **Patch the middleware list** with a pure-ASGI middleware. A proxy would add a third supervised process and could not be installed (`apt` was unreachable). The hook relies on Streamlit internals, so the version is pinned and a test fails if the wrapped function moves. Limit: no script/style CSP (Streamlit needs inline code). |
| 5 | **Streamlit's start-up IP lookup** | ignore; block at the network; stub the function | **Stub the function** in the launcher; a test proves no request is made. |
| 6 | **Production guard strictness** | fail on anything missing; fail on nothing | **Fail on unsafe, warn on unfinished.** The product must start degraded while owner decisions (D06, context window) are open, and must refuse to start unsafely. |
| 7 | **Worker readiness** | write the sealed `worker_heartbeat` table; a file heartbeat | **File heartbeat** refreshed only while the worker makes progress (a wedged loop or an over-long job stops it). The DB table is a backend change and is listed as a follow-up. |
| 8 | **Retention** | implement `retention_gc` now; document and block launch | **Document and block.** It changes what is kept and for how long (decision D-24 is open) and is backend scope. Options A and B are in the register. |
| 9 | **Migration rollback** | `alembic downgrade`; restore | **Restore from backup.** Read the revisions: `0016` is forward-only and the others are development-only. An earlier draft of the rollback text said otherwise and was corrected. |
| 10 | **Platform facts unverifiable** | fill from memory; wait for access | **State it plainly**, mark every price unverified, ground the recommendation in the code-derived fit analysis, and make everything platform-neutral so a different choice changes only the manifest. |

## 7. Commands executed (principal)

```bash
git fetch origin integration/full-application-20261125 && git checkout -b deployment/production-hosting-20261125 origin/integration/full-application-20261125
uv sync --locked --extra dev --extra tokenizer --extra ui --python 3.12
uv run --locked python -W error -m pytest -W error                       # baseline, then final (without and with PostgreSQL 16)
uv run --locked ruff check cii app tests tools api_contract ; uv run --locked python -m mypy cii
uv lock --check ; tools/export_openapi.py --check ; python -m cii.api.openapi --check ; python -m cii.contracts.export --check
docker build -f docker/Dockerfile.production --network host --secret id=build_ca,src=<sandbox CA> -t cii:production .
docker run ... cii:production check | web                                 # guard, smoke, graceful stop, child failure
docker compose -f compose.production.yaml up -d --no-build ; ... exec web python -m cii.deploy.validate internal [--probe-visitor-limits]
python -m cii.deploy.validate public --url http://127.0.0.1:8501
node (Playwright + Chromium) scripts in the session scratch space        # visitor-address forwarding, headers, framing
uv run --no-project --with pip-audit==2.10.1 pip-audit --require-hashes --disable-pip -r <locked requirements>
gitleaks detect (v8.30.1, CI's pinned release, checksum verified)         # commit, clean tree, history
git push -u origin deployment/production-hosting-20261125
```

Full output and results: [`PHASE_HOSTING_TEST_EVIDENCE.md`](PHASE_HOSTING_TEST_EVIDENCE.md).

## 8. Tests

Executed and passing: **5,652 passed, 0 failed** with PostgreSQL 16 (**133 new**); **5,497 passed, 155 skipped** without a database; ruff, strict mypy, lock,
three contract snapshots, both compose files, `pip-audit` (two sets) and `gitleaks` (commit, tree, history) clean. Real containers and a real browser
were used for behaviour that unit tests cannot show. **Not executed:** anything live or platform-side, the GitHub Actions run, an image scan (see the evidence, section 9).

## 9. Owner decisions and approvals outstanding

The complete table with recommendations is in [`PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md`](PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md). In priority order:

1. **Retention enforcement** and the retention period (blocks public launch).
2. **Ask the IIT coordinator** whether the chat and embedding servers accept public cloud addresses (may change the platform).
3. **Approve the platform and cost** after confirming prices (about US$7 per month, unverified), then each gate: account, Supabase, migrations, each live-operation gate.
4. Provider logging and retention terms in writing; approve the advisory.
5. How the pinned tokenizer file reaches the container; the D06 values and the context window.
6. Edge rate limit and abuse contact; backup objectives; acceptance of the UI's lack of a script CSP.

## 10. External services contacted; live changes

Contacted: Docker Hub (two pinned base images), PyPI, GitHub (gitleaks asset, push, PR API). Attempted and blocked: the hosting providers' websites. **Not contacted by any code:** IIT, Qdrant,
Supabase, SEC, any hosting platform. **Live data or infrastructure changes: none.**

## 11. Remaining defects and known limitations

See the register, section D. The material ones: retention not enforced (D-1); worker readiness invisible from the web container (D-2); live migration rollback is a restore (D-3);
image about 740 MB (D-4); no UI script CSP (D-5); platform facts unverified (C-1); `deploy/render.yaml` unvalidated by Render (C-2).

## 12. Follow-up dependencies for the next phase (final system testing)

1. The owner decisions above, in the order of the guide's gates G0 to G8.
2. Backend: `retention_gc` and `integrity_check` handlers; database worker heartbeat.
3. CI: an image vulnerability scan; read the result of the new `production-image` job on PR #24.
4. With a first deployment up: `POST_DEPLOYMENT_VALIDATION.md`, then the report's section 19 (live provider checks, ingestion of a small issuer set, evaluation).
