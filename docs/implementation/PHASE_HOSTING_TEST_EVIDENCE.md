# Phase 4 (hosting): test evidence

Everything below is an **actual result observed in this session**, in the build sandbox (Linux, Docker 29.9.3, Python 3.12 through `uv`). Nothing
was run against a live deployment, a hosting platform, or any live provider. Section 9 lists what was **not** executed.

| | |
|---|---|
| Branch | `deployment/production-hosting-20261125` |
| Base | `683ada1bf88b57981676c63d0ad94c4095893aa3` (PR #23 head) |
| Code commit tested | `dd4db9a982af3848cb212d994900de1a1a874c15` (working tree identical to the commit when the final runs were made) |
| Production image tested | `sha256:e66d70d039e0ac4c05bd54233f8990b908fa36da2e0f70173355c180449c4d0a`, built from that commit (`revision` label `dd4db9a`), 740,284,867 bytes |

## 1. Automated test suite

| Run | Command | Result |
|---|---|---|
| Baseline at the base commit (started before any change) | `uv run --locked python -W error -m pytest -W error` | **1 failed, 5,363 passed, 155 skipped** in 104.14 s. The one failure, `test_architecture.py::test_every_top_level_module_has_a_layer`, was caused by **this phase's own new `cii/deploy` package appearing while the run was in progress**; it is not a defect of the base. Fixed by placing the package in the layering deliberately (`tests/unit/test_architecture.py`). The base is therefore 5,364 passing, 155 skipped. |
| Final, no database (the CI `unit-tests` job) | same | **5,497 passed, 155 skipped** in 95.62 s (the 155 are PostgreSQL tests) |
| First attempt with a database | `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres ...` | **155 errors, not a test result**: the sandbox's Docker has no default bridge, so `-p` publishing did nothing and the connection was refused. The container was restarted on host networking. |
| Final, with disposable PostgreSQL 16 (the CI `postgres-tests` job) | same command, `postgres:16-alpine` on host network, port 54329, trust auth | **5,652 passed, 0 failed, 0 skipped** in 110.42 s |

The suite grew from 5,519 tests (5,363 + 155 + 1) to 5,652: **133 new tests**, all passing:

| New test file | Tests |
|---|---|
| `tests/unit/deploy/test_pem.py` | 16 |
| `tests/unit/deploy/test_guard.py` | 19 |
| `tests/unit/deploy/test_supervisor.py` | 6 |
| `tests/unit/deploy/test_entrypoint.py` | 10 |
| `tests/unit/deploy/test_healthcheck.py` | 5 |
| `tests/unit/deploy/test_validate.py` | 30 |
| `tests/unit/deploy/test_streamlit_launcher.py` | 7 |
| `tests/unit/deploy/test_deployment_artifacts.py` | 18 |
| `tests/unit/platform/test_heartbeat.py` | 6 |
| `tests/unit/test_ui_visitor_address.py` | 16 |

Warnings are errors (`-W error`) in every run, as in CI. The existing UI, API, backend and integration suites, including the migration and
row-level-security tests against PostgreSQL, still pass unchanged.

## 2. Static checks (the CI steps, run locally)

| Check | Result |
|---|---|
| `uv lock --check` | `Resolved 95 packages` (lock current; `pyproject.toml` and `uv.lock` unchanged) |
| `ruff check cii app tests tools api_contract` | All checks passed |
| `python -m mypy cii` (strict) | Success: no issues found in 232 source files |
| `tools/export_openapi.py --check` | `docs/api/cii-api-v1.yaml is up to date` |
| `python -m cii.api.openapi --check` | `schemas/openapi.v1.json matches the API` |
| `python -m cii.contracts.export --check` | `schemas/contracts.json matches the contracts` |
| `docker compose -f compose.yaml config --quiet` | valid |
| `docker compose -f compose.production.yaml config --quiet` | valid (with `CII_SESSION_HMAC_KEY` set; unset, it fails loudly by design) |

## 3. Security scans

| Scan | Result |
|---|---|
| `pip-audit` 2.10.1 on the CI set (`--extra dev --extra tokenizer --extra ui`, 2,201 hashed lines) | No known vulnerabilities found |
| `pip-audit` on the production set (`--no-dev`, 1,944 lines; what the image installs) | No known vulnerabilities found |
| `gitleaks` 8.30.1 (CI's pinned release, SHA-256 verified against CI's value) on this phase's commit (`683ada1..HEAD`) | no leaks found |
| `gitleaks` on a clean export of the committed tree, CI-style | no leaks found |
| `gitleaks` on the full history, CI-style | no leaks found |
| A scan of the working directory including the untracked `.venv` and `.pyc` files reported 3 hits in those gitignored files; they are not in the repository and CI never sees them | not a finding of the repository |

## 4. Production image, in real containers

Built with `docker build -f docker/Dockerfile.production --network host --secret id=build_ca,...` (the sandbox's TLS-intercepting proxy CA
is used at build time only and is not kept).

| Check | Observed |
|---|---|
| Image | user `10001:10001`; entrypoint `python -m cii.deploy.entrypoint`; `CMD ["web"]`; `HEALTHCHECK` present; `STOPSIGNAL SIGTERM`; size 740,284,867 bytes |
| Environment baked into the image | names only: `CII_ENVIRONMENT`, `CII_RUNTIME_SECRETS_DIR`, `CII_WORK_DIR`, `STREAMLIT_BROWSER_GATHER_USAGE_STATS`, `HOME`, `PATH`, `PYTHONUNBUFFERED`, `PYTHONDONTWRITEBYTECODE`, `PYTHONPATH`, and the base image's own `LANG`, `GPG_KEY` (a public key id), `PYTHON_VERSION`, `PYTHON_SHA256`. No secret. |
| Contents | `/srv/cii` holds only `.streamlit`, `alembic.ini`, `api_contract`, `app`, `cii`, `config`, `db`, `prompts`. No `tests`, `architecture-design`, `docs`, `.env`, `.git`, certificate or key beyond the base image's own system CA store. |
| Ownership | `/srv/cii` and `/srv/cii/cii`: `root:root 755` (not writable by the service user); `/run/cii` and `/home/cii`: `cii:cii 700` |
| Guard, no configuration at all | `{"event": "configuration_error", "message": "Required configuration is missing: CII_SEC_USER_AGENT_ORG"}` |
| Guard, unsafe production configuration with secret-looking values present | **exit 78**; three blocking findings named (`object_store_local`, `internal_routes_enabled`, `log_level_debug`); `grep -c DO-NOT-LEAK` on the output: **0** |
| Guard in the CI step form (`check` with internal routes on) | exit 78; errors `session_key_missing`, `database_missing`, `object_store_incomplete`, `internal_routes_enabled` |
| Web role start | UI answering **5.3 to 5.9 s** after `docker run` (three runs); both UI and API answering within 5.3 to 5.7 s in the later runs (in the first run the API came up a few seconds after the UI) |
| Container probe | `{"healthy": true, "checks": {"ui": "ok", "api": "ok"}}` |
| **API not public** | on the container's non-loopback address (host network): UI `/_stcore/health` **200**; API `/health/live` **000 (refused)** |
| Processes | entrypoint, `cii.api.main`, Streamlit; all as uid 10001 |
| Graceful stop | `docker stop -t 30`: **0.3 s, exit code 0**, uvicorn "Shutting down / Application shutdown complete" |
| Child failure | `kill -9` of the API process: the container **exited with code 1** (`child exited unexpectedly child=api exit_code=-9`) |
| No third-party start-up request | `grep -c -E "proxy_hops_mismatch\|External URL\|checkip"` on the log: **0** (before the launcher, the log printed an External URL, proving the lookup ran) |

## 5. Local production-image stack (`compose.production.yaml`)

Services `certs`, `postgres` (TLS), `migrate`, `web`, `worker` on the production image with `read_only: true`, `cap_drop: [ALL]`,
`no-new-privileges`, tmpfs scratch space.

| Check | Observed |
|---|---|
| Migrations as the hardened non-root container | `local database 'cii': revision none -> 0017 (head 0017)`, exit 0 |
| Services | `web` (healthy), `worker` (healthy), `postgres` (healthy) |
| Worker | `python -m cii.deploy.healthcheck worker` -> `{"healthy": true, "checks": {"worker": "ok"}}`; heartbeat file written on the read-only filesystem |
| `validate internal` in the web container | ok=True; `database` **pass** (verified TLS, `sslmode=verify-full`); `object_store` **pass** (read-only listing); `api_local_ready` **pass**; `qdrant`, `iit_chat_models` **skip** (not configured); quota checks **skip**; `configuration` **warn** (unfinished features; not a failure) |
| `validate internal --probe-visitor-limits` (against the real API, limit 60) | **pass**: "visitor A limited after 61 requests; visitor B unaffected" (run twice, on two image builds, the second on the committed-HEAD image) |
| `validate public --url http://127.0.0.1:8501` before the header work | `ui_security_headers` **warn**: missing HSTS, nosniff, Referrer-Policy, clickjacking protection (this exposed the gap) |
| Same, after | `ui_health`, `ui_page`, `ui_security_headers`, `error_pages_sanitized`, `api_not_exposed_on_ui_host`: all **pass**; `https_certificate` **fail** and `http_redirects_to_https` skip, correctly, because this local stack is plain http |
| Response headers on the real service | `x-content-type-options: nosniff`, `x-frame-options: DENY`, `content-security-policy: frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'`, `referrer-policy: no-referrer`, `permissions-policy`, `cross-origin-opener-policy: same-origin`, `strict-transport-security: max-age=31536000` |

## 6. Real-browser checks (Chromium via Playwright, against locally run Streamlit)

| Check | Observed |
|---|---|
| Visitor address forwarding, end to end | A recording reference API showed each call's `X-Forwarded-For`. Two browser contexts sent `X-Forwarded-For: 198.51.100.9, 203.0.113.50` and `..., 203.0.113.77` (hops=1). Visitor 1's calls reached the API as `203.0.113.50` (`/api/v1/issuers`, `/issuers/facets`, `/metrics`), visitor 2's as `203.0.113.77` (`/filings`, `/system/status`). The spoofed left-hand entry never reached the API. (On the very first page, visitor 2 made **no** API call because the UI's shared public-data cache answered it; that is by design, and uncached calls carry the visitor's own address.) |
| App renders under the security headers | title `CII · Chemical Industries Intelligence`; **no console errors, no CSP messages**; the sidebar showed the backend state |
| Framing refused | the UI embedded in an iframe from another origin did **not** render its content (observed outcome; the browser's refusal message is not surfaced to the parent page's console, and no control frame was run) |
| Deep-link console 404s | opening `/explorer` first logs two 404s (`/explorer/_stcore/health`, `/explorer/_stcore/host-config`); the **same two** occur with plain `streamlit run` and no change of this phase: pre-existing Streamlit base-path probing |

## 7. CI steps replicated locally

The new `production-image` job's shell steps were run against the built image: non-root check (`uid ok`), no forbidden files (`ok`), guard refusal
(`exit code: 78`), and the web smoke (healthcheck ok, `validate public` with no unexpected failure, `docker stop` exit code `0`). One local run failed
because a leftover compose stack still held port 8501; it was a sandbox artefact and passed once the stack was removed.

## 8. Problems found by this testing, and their resolution

| Found by | Problem | Resolution |
|---|---|---|
| Baseline run | architecture test needs every package placed in the layering | placed `deploy` at the top layer, deliberately |
| Real container (staging) | the guard reported a trusted-hop mismatch that the entrypoint was about to resolve (a false blocking error in production) | default applied before the guard reads settings; the guard also treats "unset" as correct; two regression tests |
| Container log | Streamlit sent a plain-http request to `checkip.amazonaws.com` at start | launcher disables it; a test proves no request is made |
| `validate public` | the UI sent none of the standard security headers | ASGI middleware installed through Streamlit's own middleware list; verified in container and browser (the first attempt targeted Tornado, which this Streamlit version does not use: found by the unit test failing on import, then corrected) |
| Reading the Alembic revisions | live-database migration rollback is not `alembic downgrade` (`0016` forward-only; others development-only) | rollback and guide documents corrected |
| Reading the code | the `retention_gc` job has no handler | documented as a launch blocker; not implemented (owner decision) |

## 9. Not executed (and why)

| Not executed | Why |
|---|---|
| Any deployment, any hosting-platform account or resource | requires the owner's approval (nothing approved) |
| Real HTTPS, certificate renewal, redirect, platform health check, WebSocket through a real proxy, edge rate limiting | no deployment exists |
| `deploy/render.yaml` validation by Render | no access to Render |
| Live IIT chat, IIT embeddings, Qdrant, Supabase Storage, SEC | none was contacted by code; the sandbox cannot reach the IIT hosts; `validate internal` skipped them as unconfigured |
| Platform price and feature research | five hosting providers' sites were unreachable from the sandbox; four research attempts returned no content; nothing from memory is presented as verified |
| Migrations on Supabase | owner approval; they were applied only to the throwaway local PostgreSQL |
| GitHub Actions run of the new job | cannot be triggered from here; read the PR checks |
| Image vulnerability scan | no scanner in the sandbox |
| `validate public --api-url` and `--probe-rate-limit` against a real separately deployed API | no such deployment; their logic is unit-tested against simulated servers |
| `--allow-iit-quota`, `--allow-iit-embedding-quota` | spend IIT quota; owner decision |

## 10. External services actually contacted

* **Docker Hub**: pulled `python:3.12-slim` (pinned digest) and `postgres:16-alpine` (pinned digest) through the sandbox proxy.
* **PyPI**: dependency installs (`uv`) and `pip-audit` vulnerability data.
* **GitHub**: the release asset of `gitleaks` 8.30.1; `git push`; the pull-request API.
* Attempted and **blocked**: `render.com`, `railway.com`, `fly.io`, `digitalocean.com`, `docs.cloud.google.com`, `cloud.google.com` pricing pages (no content returned).
* **Not contacted by any code of this repository:** IIT chat, IIT embeddings, Qdrant, Supabase, SEC, any hosting platform. Streamlit's own request to `checkip.amazonaws.com`
  occurred in the early container runs and was then removed.

## 11. Live data or infrastructure changes

None. Local Docker containers, images and volumes were created and removed in the sandbox only.
