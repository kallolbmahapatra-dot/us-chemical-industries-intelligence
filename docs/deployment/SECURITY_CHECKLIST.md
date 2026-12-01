# Security checklist

Status: prepared with the deployment branch. **Nothing here has been verified against a live deployment.** Every item says how far it
has been verified. Legend:

* **V-local**: verified in this branch, in real containers or tests (evidence in `PHASE_HOSTING_TEST_EVIDENCE.md`);
* **I**: implemented and unit-tested, not exercised live;
* **OWNER**: an action only the owner or operator can take, on live systems;
* **GAP**: not done; a known limitation (also in the open-issues register).

## 1. Image and runtime

| Item | Status | Detail |
|---|---|---|
| Base image pinned by digest | V-local | `python:3.12-slim@sha256:...`; checked by a test |
| Dependencies from the hash-locked file, no dev tools | V-local | `uv sync --locked --no-dev`; no `uv`, compiler or test tools in the final stage |
| Non-root user | V-local | uid 10001; checked by a test and `id` in the container |
| Code tree root-owned and not writable by the service user | V-local | `stat` in the container |
| No tests, fixtures, docs, `.env`, certificates or keys in the image | V-local | filesystem search of the image; `.dockerignore` excludes them from the build context |
| No secret in image environment or layers | V-local | image environment lists names only; a test rejects secret-named `ENV`/`ARG` |
| Read-only root filesystem, no capabilities, no privilege escalation | V-local | `compose.production.yaml`; the application ran under these limits |
| Graceful shutdown | V-local | SIGTERM: stop in 0.3 s, exit 0; a dead child exits the container 1 |
| Vulnerability scan of the locked dependencies | see test evidence | `pip-audit` result recorded there; CI repeats it |
| Image scan (OS packages) | GAP | no scanner was available; run one in CI or locally before release |

## 2. Secret handling: checklist for entering secrets in the platform's secret manager

For **each** secret and certificate in `ENVIRONMENT_VARIABLES.md` marked `yes` or `cert`:

- [ ] The value came from its owner (IIT coordinator, Supabase dashboard, Qdrant console), not from a chat, e-mail or screenshot.
- [ ] It is typed or pasted **only** into the platform's secret field (for Render: the prompt for a `sync: false` variable).
- [ ] It is **not** in Git, an issue, a pull request, a log, a ticket, a screenshot or shell history. (`history -c` after any command that contained one;
      prefer reading from a file: `"$(cat file)"`.)
- [ ] Chat and embedding credentials are **two separate entries**, with **two separate** certificate entries (the chat CA and the embedding CA differ).
- [ ] The database URL uses the **`cii_app`** role for `cii-web` and the **`cii_worker`** role for the worker; the **`cii_migrator`** URL exists only for a migration run and is removed afterwards.
- [ ] No Supabase anon or service-role key, and no database superuser credential, is given to the application.
- [ ] The Qdrant key is held only by `cii-web` and `cii-worker`; the UI process receives none (the entrypoint enforces this).
- [ ] Any secret that was ever exposed in plain text is **rotated** (the IIT guide says to ask the coordinator for a replacement key).
- [ ] Access to the platform account uses two-factor authentication; the list of people with access is reviewed.
- [ ] Secrets are rotated on a schedule the owner sets, and after any staff change. Rotating `CII_SESSION_HMAC_KEY` ends all anonymous sessions (acceptable).
- [ ] No certificate or key file is committed (a test fails if one is tracked in Git).

## 3. Transport security (HTTPS and provider TLS)

| Item | Status | Detail |
|---|---|---|
| Public HTTPS with a valid certificate, HTTP redirected | OWNER | provided by the platform; check with `validate public` (`https_certificate`, `http_redirects_to_https`) |
| HSTS on UI and API | I / V-local | UI: `max-age=31536000` without `includeSubDomains` (the app cannot know the owner's other sub-domains); API: with `includeSubDomains` |
| TLS to IIT, Qdrant, Supabase always verified | I | no setting disables verification; PostgreSQL uses `sslmode=verify-full` |
| Separate chat and embedding CAs | I | separate variables, files and TLS contexts; the guard warns if one file or key is reused |
| UI to API traffic | V-local | loopback inside the container; the API is refused on the non-loopback address |

## 4. Rate limits and abuse controls

| Item | Status | Detail |
|---|---|---|
| Per-visitor-address API limit (default 60 per minute) | I / V-local | needs `CII_UI_TRUSTED_PROXY_HOPS` measured (G6); forwarding verified end to end in a real browser (two visitors, two addresses, a spoofed left-hand entry ignored) |
| Per-session question limit (default 20 per hour), concurrency limit | I | API sessions |
| Request body limit (32 KiB) and request timeout | I | API middleware |
| Chat queue, retry pacing, one active IIT request | I | in-process; hence the single-instance rule |
| **Edge rate limit** (per IP, per path) at the platform or a CDN | **OWNER** | in-process limits do not stop a distributed client. Configure the platform's or a CDN's rule for the public host before launch |
| Abuse reporting contact and a way to block an address | OWNER | decide the contact; the platform's firewall/CDN is the blocking point |
| Cost abuse (a visitor driving IIT quota) | I | bounded by per-visitor and global limits and the one-request chat queue; monitor the platform and IIT usage |

## 5. Data stores: least privilege

| Item | Status | Detail |
|---|---|---|
| Web uses `cii_app`, worker uses `cii_worker`, migrations use `cii_migrator` | OWNER | roles and grants from migration 0013; the application cannot create roles or tables |
| Row-level security enabled on every table | I | migration 0013; verified by the migration test suite when run against PostgreSQL |
| `cii` schema not in the Supabase Data API's exposed schemas | OWNER | check the project's API settings |
| Private bucket, no public or presigned URLs | I / OWNER | the adapter has no method that makes a public or presigned URL, creates a bucket or sets a policy, and a request hook refuses anything else; the owner must create the bucket **private** |
| Content-addressed objects, SHA-256 verified, never overwritten | I | adapter and tests |
| Qdrant key isolated to the backend; writes only to one named collection | I | `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` gate, empty by default |
| Live-operation gates off by default (SEC egress, object writes, Qdrant writes) | V-local | the validation stack ran with all three off |

## 6. Logging, errors and health

| Item | Status | Detail |
|---|---|---|
| Logs are redacted JSON; configured secrets are registered with the redactor | I | `cii.observability.logging` |
| Server access log off | I / V-local | `access_log=False`; it would record addresses and query strings |
| The UI logs no address | I | `CII_UI_DIAGNOSE_FORWARDED_FOR` logs a count only, off by default |
| Health endpoints reveal nothing sensitive | V-local | fixed tokens; the container probe prints only `ok` or a failure token |
| Errors sanitised; no stack trace to visitors | I / V-local | API envelope; UI `showErrorDetails=none`; `validate public` checks a missing path |
| Platform logs contain visitor addresses | OWNER | the platform and its edge log requests; their retention must be verified before the advisory claims anything (`DATA_RETENTION_AND_LOGGING.md`) |

## 7. Security headers

| Surface | Status | Headers |
|---|---|---|
| API | I | nosniff, frame denial, no-referrer, `default-src 'none'` CSP, permissions policy, COOP, CORP, HSTS, `no-store` |
| UI | V-local | nosniff, `X-Frame-Options: DENY`, `frame-ancestors 'none'`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, no-referrer, permissions policy, COOP, HSTS. Framing from another origin did not render (browser test). |
| UI script/style CSP | **GAP** | Streamlit needs inline scripts and styles; a strict CSP would need a nonce feature it lacks. Mitigation: no user-generated HTML is rendered (safe-rendering tests from the UI phase) |
| UI bare 500 | **GAP (minor)** | an unhandled server error is written by Starlette's outermost handler, outside the middleware, so it lacks the headers; it contains no page content |

## 8. CORS

The browser talks only to the UI; the UI server calls the API server-to-server. So `CII_API_CORS_ORIGINS` stays **empty** (no
browser origin is allowed), and wildcard origins are impossible by configuration. If the API is ever deployed separately with
a public address, list only exact `https://` origins; the guard refuses a plain-`http` origin in production.

## 9. Anonymous access and the visitor advisory

| Item | Status |
|---|---|
| No login (decision D-01 = B) | implemented as decided |
| Advisory shown and acceptance required before research | I (UI + API enforce it) |
| Advisory text approved; provider logging and retention verified; retention enforced | **OWNER / GAP**: all `verification.*` flags are `false`; see `DATA_RETENTION_AND_LOGGING.md`. The notice does not claim that no data is collected, and must not until these are done. |

## 10. Residual risks the owner accepts or must close

1. IIT reachability and any source-address restriction are unverified (G1).
2. In-process limits are single-instance and address-based; an edge limit is needed.
3. No script/style CSP on the UI.
4. No image vulnerability scan was available.
5. Production retention is not enforced: the `retention_gc` handler exists, but migration 0019 has not been applied and no
   production worker or approved scheduler is configured.
6. Provider retention terms are unknown; the platform's request logs hold visitor addresses.
7. The shared IIT chat key is a single point of contention: any other user of the key (including a developer's laptop) can make the public chat return 429.
