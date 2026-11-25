# Phase 4 (hosting): file change register

| | |
|---|---|
| Branch | `deployment/production-hosting-20261125` (PR [#24](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/24), draft, base `integration/full-application-20261125`) |
| Base commit | `683ada1bf88b57981676c63d0ad94c4095893aa3` (head of PR #23) |
| Code commit | `dd4db9a982af3848cb212d994900de1a1a874c15` (all files below except the three report files added afterwards) |
| Summary | 44 files in the code commit: 35 created, 9 modified, **0 deleted**; 4,739 insertions, 3 deletions |

Sealed baseline files (`architecture-design/`), migrations `0001` to `0017`, and historical evidence are **untouched**. No dependency
was added: `pyproject.toml` and `uv.lock` are unchanged.

## Modified (9)

| File | Why |
|---|---|
| `.dockerignore` | Also exclude `*.crt`, `*.p12`, `*.pfx`, `.claude` from the build context. The `!.env.example` exception stays after `.env.*` (order matters). |
| `.env.example` | Document the new variables (PEM certificates, runtime directory, heartbeat file, UI hop count, diagnostic, UI port). Names and safe placeholders only. |
| `.github/workflows/python-ci.yml` | New `production-image` job (compose validation, image build, non-root and no-secret-file checks, guard refusal, web smoke with clean stop); `integration/**` added to PR base branches so stacked PRs run CI. |
| `README.md` | Phase 4 status paragraph: what is prepared and verified, what is not, and the launch blockers. |
| `app/api/http_backend.py` | Add the validated visitor address as `X-Forwarded-For` when one is bound for the script run (nothing otherwise). |
| `app/config.py` | New `CII_UI_TRUSTED_PROXY_HOPS` (0 to 5, default 0) and `CII_UI_DIAGNOSE_FORWARDED_FOR` (default false), validated. |
| `app/main.py` | Per script run, bind the visitor address from the connection headers; optional once-per-session diagnostic logging an entry count only. |
| `cii/cli/worker.py` | `--heartbeat-file` (env `CII_WORKER_HEARTBEAT_FILE`); the loop refreshes progress and the file. No change when unset. |
| `tests/unit/test_architecture.py` | Place the new `deploy` package in the layering **deliberately** (top layer; it imports `cii.api` and `cii.live_checks`) and mark it a composition root. Rules are unchanged for every other module. |

## Created: runtime and delivery (14)

| File | Purpose |
|---|---|
| `docker/Dockerfile.production` | The production image (see the file header). |
| `compose.production.yaml` | Local validation stack for that image on a hardened runtime with TLS PostgreSQL; runs as `staging`; ports on loopback only. |
| `deploy/render.yaml` | Blueprint for the recommended platform; secrets `sync: false`; one instance; auto-deploy off; worker commented out. |
| `cii/deploy/__init__.py` | Package marker and purpose. |
| `cii/deploy/pem.py` | `CII_*_PEM` to private `0600` files; certificates only (a private key is refused); fixed-token errors. |
| `cii/deploy/guard.py` | Start-up review: unsafe production configuration is an error, unfinished features are warnings. |
| `cii/deploy/entrypoint.py` | Roles, UI environment allow-list, loopback API, port handling. |
| `cii/deploy/supervisor.py` | Keep UI and API together; graceful stop; fail the container if either dies. |
| `cii/deploy/healthcheck.py` | Loopback liveness probes (stdlib only) and the worker heartbeat check. |
| `cii/deploy/streamlit_launcher.py` | Start Streamlit without its public-IP lookup and with the UI security headers. |
| `cii/deploy/ui_headers.py` | ASGI middleware adding the UI security headers; installed through Streamlit's own middleware list. |
| `cii/deploy/validate.py` | The deployment validator (public and internal checks, opt-in quota checks, visitor-limit probe). |
| `cii/platform/jobs/heartbeat.py` | Worker liveness signal refreshed only while the worker makes progress. Placed under `platform` so `cii.cli` may import it. |
| `app/api/visitor_address.py` | Validate and carry the visitor address (context variable) from the browser connection to the backend call. |

## Created: documents (10)

| File | Purpose |
|---|---|
| `docs/deployment/DEPLOYMENT_ARCHITECTURE.md` | Topology, why the UI and API share a container, process model, configuration flow, failure behaviour, limits. |
| `docs/deployment/PLATFORM_SELECTION.md` | Requirements derived from the code, candidates, recommendation, cost, what is unverified and why. |
| `docs/deployment/DEPLOYMENT_GUIDE.md` | Gates G0 to G8: approvals, IIT reachability, Supabase provisioning, migrations, secrets, first deploy, visitor address, validation, domain and DNS, launch conditions, troubleshooting. |
| `docs/deployment/ENVIRONMENT_VARIABLES.md` | Every variable: secrecy, requirement, meaning, default. A test keeps it complete. |
| `docs/deployment/SECURITY_CHECKLIST.md` | Controls with an honest verification status; the secret-entry checklist; residual risks. |
| `docs/deployment/ROLLBACK_PROCEDURE.md` | Application, configuration, database, index, DNS and emergency rollbacks. |
| `docs/deployment/BACKUP_AND_RECOVERY.md` | What to back up, objectives, procedures, scenarios, test schedule. |
| `docs/deployment/POST_DEPLOYMENT_VALIDATION.md` | The validation procedure, interpretation and evidence template. |
| `docs/deployment/DATA_RETENTION_AND_LOGGING.md` | What is stored and logged, what is unknown, and the retention launch blocker. |
| `docs/implementation/PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md` | Approvals, decisions, what could not be verified, defects and limitations. |

## Created: tests (10 test files plus `tests/unit/deploy/__init__.py`; 133 tests)

| File | Tests | Covers |
|---|---|---|
| `tests/unit/deploy/test_pem.py` | 16 | PEM forms, private files and modes, refusal of keys and garbage, no content in errors |
| `tests/unit/deploy/test_guard.py` | 19 | every blocking finding, warnings, role scoping, no value in messages, hop-default regression |
| `tests/unit/deploy/test_supervisor.py` | 6 | real subprocesses: child death, requested stop, SIGTERM ignored then killed, separate environments |
| `tests/unit/deploy/test_entrypoint.py` | 10 | exit 78, UI allow-list, loopback API, port clash, PEM before Settings, hop ordering regression |
| `tests/unit/deploy/test_healthcheck.py` | 5 | probes, fixed failure tokens, worker heartbeat, port selection |
| `tests/unit/deploy/test_validate.py` | 30 | public and API failure modes, certificate grading, internal checks, quota opt-ins, visitor-limit probe |
| `tests/unit/deploy/test_streamlit_launcher.py` | 7 | IP lookup disabled, security-header middleware and its hook into Streamlit |
| `tests/unit/deploy/test_deployment_artifacts.py` | 18 | Dockerfile, compose and manifest properties; docs complete; no credential-shaped text; no certificate tracked |
| `tests/unit/platform/test_heartbeat.py` | 6 | progress-based liveness, job limit, tokens, thread lifecycle |
| `tests/unit/test_ui_visitor_address.py` | 16 | right-to-left selection, validation, isolation across threads, header forwarding, settings |

## Created after the code commit (this report set)

`PHASE_HOSTING_IMPLEMENTATION_REPORT.md`, `PHASE_HOSTING_FILE_CHANGE_REGISTER.md` (this file), `PHASE_HOSTING_TEST_EVIDENCE.md`, plus
additive edits to `CII_FULL_APPLICATION_COMPLETION_REPORT.md` and the README PR reference.

## Deleted

None.
