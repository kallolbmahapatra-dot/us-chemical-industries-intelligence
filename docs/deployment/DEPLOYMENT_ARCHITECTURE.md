# Deployment architecture

Status: prepared and verified **locally in containers**; **not deployed anywhere**. Platform: **Render is recommended, not
selected** (`PLATFORM_SELECTION.md`); the owner decides. Branch: `deployment/production-hosting-20261125`.

## 1. Shape of the deployment

```mermaid
flowchart LR
  V[Visitor browser] -- HTTPS / WSS --> E[Platform edge<br/>TLS, redirect]
  subgraph WEB["cii-web  (ONE container, ONE instance)"]
    UI["Streamlit UI<br/>public port $PORT<br/>allow-listed env: no secrets"]
    API["FastAPI API<br/>127.0.0.1:8000 only<br/>holds all provider secrets"]
    UI -- "http loopback + X-Forwarded-For" --> API
  end
  E --> UI
  API -- "verified TLS, own CA" --> CHAT[IIT chat Qwen3-8B :1034]
  API -- "verified TLS, own CA" --> EMB[IIT embeddings BGE :1035]
  API --> QD[Qdrant Cloud<br/>rebuildable index]
  API -- "sslmode=verify-full" --> PG[(Supabase Postgres<br/>session pooler)]
  API --> ST[(Supabase Storage<br/>private bucket, S3 API)]
  subgraph WK["cii-worker (optional, off until authorised)"]
    W[Job worker<br/>no port]
  end
  W --> PG
  W --> ST
  W --> QD
  W -. "only if CII_SEC_EGRESS_AUTHORIZED" .-> SEC[SEC EDGAR]
  MIG["migrate (operator, one-off)<br/>alembic upgrade head"] -. "owner-authorised only" .-> PG
```

| Service | Image role | Public? | Instances | Holds |
|---|---|---|---|---|
| `cii-web` | `web` | UI only | exactly 1 | UI (no secrets) and API (all backend secrets) |
| `cii-worker` | `worker` | no port | 1 (optional) | database `cii_worker` role, storage, Qdrant, SEC gates |
| migration run | `alembic ...` | no | one-off | `cii_migrator` URL, for one authorised run only |

One image (`docker/Dockerfile.production`) serves every role; the role is the container command
(`python -m cii.deploy.entrypoint <role>`).

## 2. Why the UI and API share one container

1. The UI client accepts plain `http` **only** for a loopback backend (`app/config.py`). Co-location removes the need to
   give the API a public HTTPS address and certificate.
2. The API is **not reachable from the internet**. Verified in a running container: the UI answers on the container's
   external address, the API is refused there. So the API's documentation, internal routes, and session endpoints are
   not public attack surface, and CORS is irrelevant (see section 5).
3. The visitor address that the UI forwards is trustworthy for the same reason: nobody else can talk to the API.
4. The API must be a single instance anyway (R1 in `PLATFORM_SELECTION.md`), so there is nothing to scale separately.
5. One billable service instead of two.

Costs of this choice: the UI and API restart together; they share CPU and memory; they cannot scale independently.
**Escape hatch:** the UI accepts an `https` API (`CII_API_BASE_URL`), so the two can be split later without code change;
the API must then be given its own public address, `CII_API_TRUSTED_PROXY_HOPS` set to the platform's real depth, and a
CORS allow-list (not needed while co-located).

## 3. Process model and lifecycle

`python -m cii.deploy.entrypoint web`:

1. Writes `CII_*_PEM` variables to private files (`/run/cii`, mode 0700/0600) and sets the matching `*_PATH` variables.
2. Validates settings and runs the **start-up guard**. In production an unsafe configuration stops the container with
   exit 78 *before any port opens*; incomplete features only produce warnings (section 6).
3. Starts the API (`127.0.0.1:8000`) and the UI (`0.0.0.0:$PORT`) under a small supervisor. The UI child receives an
   **allow-listed environment** with no provider credential. Streamlit is launched through
   `cii.deploy.streamlit_launcher`, which (a) removes Streamlit's start-up request to a third party for the host's public
   IP and (b) adds security headers to every HTTP response.
4. If either process exits, the other is stopped and the container exits 1 (the platform restarts it).
5. On SIGTERM both children get SIGTERM, up to 25 s to finish, then SIGKILL. Verified: stop in 0.3 s, exit code 0.

The image runs as uid 10001, with a root-owned read-only code tree and no tests, fixtures, docs, certificates or keys.
The validation stack (`compose.production.yaml`) additionally runs it with a read-only root filesystem, all Linux
capabilities dropped and `no-new-privileges`; the application worked under those restrictions.

## 4. Configuration flow

```
platform secret manager  ->  environment variables  ->  entrypoint
     (values never in Git)       CII_*  and  CII_*_PEM      |-- PEM variables -> private files
                                                            |-- Settings.from_env (validates, never echoes values)
                                                            |-- guard (production: refuse unsafe; else report)
                                                            `-- children: API gets all, UI gets an allow-list
```

All variables are documented in `ENVIRONMENT_VARIABLES.md`; a test fails if the code reads one that is not listed.
Chat and embedding credentials and certificates are separate variables, separate files and separate TLS contexts.

## 5. Security-relevant design decisions

| Concern | Decision |
|---|---|
| Provider credentials | Backend only. The UI process has none (enforced by an allow-list, unit-tested). |
| TLS to providers | Always verified; each IIT service uses its own CA file; no setting disables verification. |
| CORS | **Empty allow-list** (`CII_API_CORS_ORIGINS` unset): the browser talks only to the UI, and the UI server calls the API server-to-server. Wildcard origins are impossible by configuration. |
| Rate limiting | API: per visitor-address and per-session question limits. The UI forwards the visitor's address (`X-Forwarded-For`) so that one visitor cannot exhaust a shared limit. Needs one measured setting (`DEPLOYMENT_GUIDE.md`, "Visitor address"). The platform edge is the second layer. |
| Request size | 32 KiB request bodies (API). Streamlit upload limit is 1 MB and no uploader exists. |
| Security headers | API: full set. UI: nosniff, frame denial, referrer policy, permissions policy, COOP, HSTS, CSP limited to `frame-ancestors`, `object-src`, `base-uri`, `form-action`. **No script/style CSP** (Streamlit needs inline code). |
| Health endpoints | Fixed tokens and booleans; no versions, hosts, addresses or error text. |
| Logs | Redacted JSON on stderr; server access log off (it would record addresses and query strings). |
| Errors | Single sanitised envelope with a request id; the UI never shows error details (`showErrorDetails = none`). |
| Anonymous access | By decision D-01 there is no login. The advisory and its acceptance are in the UI and enforced by the API. |

## 6. Failure and degraded behaviour

| Situation | Behaviour |
|---|---|
| Unsafe production configuration | Container refuses to start (exit 78); reasons by variable name on stderr. |
| Chat/embedding/Qdrant not configured, D06 or context-window settings unset | Starts; research chat and retrieval report "unavailable" on the status page; the rest of the UI works. |
| Database unreachable | `/health/ready` returns 503; liveness stays up (a database outage must not restart a healthy process); the UI shows the backend state. |
| IIT answers 429/503 | One queued request at a time; retries after 2, 4 and 8 s, then a user-facing "busy" message. |
| API process dies | Container exits 1 and is restarted by the platform. |
| Worker not deployed | No ingestion or index build runs; **the retention job also does not run** (`DATA_RETENTION_AND_LOGGING.md`). |

## 7. Health and readiness model

| Probe | Where | Meaning |
|---|---|---|
| `/_stcore/health` | public UI port | UI process answers. Used by the platform's health check. |
| `/health/live` | API, loopback | API process answers. |
| `/health/ready` | API, loopback | Database answers (cached 30 s). Never spends provider quota. |
| `python -m cii.deploy.healthcheck web` | inside the container | UI and API liveness (container `HEALTHCHECK`). |
| `python -m cii.deploy.healthcheck worker` | inside the worker | Heartbeat file is fresh (progress, not mere existence). |
| `python -m cii.deploy.validate public` | any machine | Certificate, redirect, UI, headers, error pages, API not exposed. |
| `python -m cii.deploy.validate internal` | inside the container | Guard, database, object store (one read-only listing), Qdrant, IIT chat models, loopback API; quota checks only on request. |

## 8. Known limitations of this architecture (also in `PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md`)

1. **Single instance, single region.** An outage or a deploy briefly interrupts service (a rolling deploy may briefly run
   two instances; at worst one IIT request receives 429 and retries).
2. **Image size is about 740 MB** (the locked scientific stack: pandas, Arrow, Streamlit, LangChain, SQLAlchemy). Not a
   correctness problem; it lengthens builds and pulls.
3. **The UI has no script/style CSP** (Streamlit limitation).
4. **The worker's readiness is not visible from the web container.** The sealed schema has `cii.worker_heartbeat`, but the
   worker does not write to it yet; the file heartbeat serves the container health check. Writing the table would let
   `validate internal` report worker readiness from the web container.
5. **Production retention is not enforced yet.** The `retention_gc` handler and operator CLI are implemented, but migration
   0019 has not been applied and no production worker or approved scheduler is configured. Blocks public launch.
6. **IIT reachability from a hosting provider is unverified** and may require an allow-listed source address.
7. Rate limits are in-process; a distributed client is only limited by the platform edge, which must be configured by the
   owner (`SECURITY_CHECKLIST.md`).
8. Deep-linked first loads (for example `/explorer`) log two harmless 404 console messages from Streamlit's own base-path
   probing (identical with plain `streamlit run`).
