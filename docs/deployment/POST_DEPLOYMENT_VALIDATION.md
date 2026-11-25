# Post-deployment validation

Status: **procedure and tooling are ready and were exercised against the local production-image stack; they have not been run against
a live deployment** (none exists). Run it after G5 (first deployment) and after every release. Nothing in it writes to Supabase,
Qdrant or the bucket, and the two checks that spend IIT quota are opt-in.

## 1. What each tool checks

| Tool | Run from | Needs secrets? | Checks |
|---|---|---|---|
| `python -m cii.deploy.validate public --url <https://site>` | any machine | no | certificate chain, hostname and expiry; HTTP redirects to HTTPS; UI health and page; UI security headers; error pages without stack traces; the API (and its docs and internal routes) not answering on the UI's host |
| `python -m cii.deploy.validate public --url <ui> --api-url <api> [--probe-rate-limit]` | any machine | no | only when the API is deployed **separately**: probes, headers, docs and internal routes off, CORS refuses an unknown origin, sanitised errors, optional 429 test |
| `python -m cii.deploy.validate internal` | the platform's shell on `cii-web` | uses the container's environment | start-up guard review; database over verified TLS; object storage (one read-only listing); Qdrant (read-only inspection); IIT chat model list (read-only); loopback API readiness |
| `... internal --probe-visitor-limits` | same | same | two synthetic visitor addresses get separate rate-limit buckets (proves the trusted-hop setting) |
| `... internal --allow-iit-embedding-quota` / `--allow-iit-quota` | same | same | one synthetic embedding / one short chat completion (**uses IIT quota**; ask first) |
| `python -m cii.deploy.healthcheck worker` | the platform's shell on `cii-worker` | no | the worker's heartbeat file is fresh |

Output is JSON with `pass`, `warn`, `fail` and `skip` per check, fixed tokens only (no body, header value or secret). Exit code 0
means nothing failed; `--strict` also fails on warnings.

## 2. Procedure

Record every result (copy the JSON) in the release note.

1. **Public checks.** `python -m cii.deploy.validate public --url https://<service>.onrender.com`.
   Expected: all `pass`. A `warn` on `http_redirects_to_https` means plain http is not answered; a `warn` on `ui_security_headers`
   means a header is missing (see the detail).
2. **Internal checks** from the platform's shell on `cii-web`: `python -m cii.deploy.validate internal`.
   Expected at the first deployment: `database` and `object_store` `pass`; `qdrant` and `iit_chat_models` `pass` once configured and
   reachable (otherwise `skip` with the missing variable names, or `fail` with an error code: see `DEPLOYMENT_GUIDE.md` G1);
   `configuration` is `warn` while owner decisions are open (research off), never `fail`.
3. **Visitor limits** (after G6): `python -m cii.deploy.validate internal --probe-visitor-limits`. Expected: `visitor_limits` `pass`.
   If it fails with "share one limit", `CII_UI_TRUSTED_PROXY_HOPS` is still 0.
4. **Worker** (only if deployed): `python -m cii.deploy.healthcheck worker` in the worker's shell. Expected `{"healthy": true, ...}`.
5. **Browser check** (manual, 5 minutes). Open the site in a current browser with the developer console open.
   - [ ] The page renders; the sidebar states the data mode (`Live data`, or the backend state).
   - [ ] **No console errors.** (A first load at a deep link such as `/explorer` logs two 404s for Streamlit's own base-path probes; this is
         identical with plain Streamlit and is not an error of the application.)
   - [ ] The visitor advisory page shows the draft notice; research asks for acceptance before accepting a question.
   - [ ] The status page reflects reality (research unavailable while owner decisions are open).
   - [ ] Reloading the page keeps working; a different browser works.
6. **Front-end to back-end connectivity.** The status page shows the backend as reachable; `internal` shows `api_local_ready` `pass`.
7. **Rate limiting, public.** The in-process limits are verified by step 3. The **edge** limit (platform or CDN) is configured by the
   owner (`SECURITY_CHECKLIST.md` section 4); test it from a scratch machine by sending a burst to the public URL and confirming the edge
   answers 429, then confirm a normal visit still works.
8. **CORS.** In the supported topology no browser origin is allowed: the public check `api_not_exposed_on_ui_host` shows the API is not on
   the public host. If the API was deployed separately, `api_cors_refuses_unknown_origin` must `pass`.
9. **Certificate.** `https_certificate` must `pass` with at least 14 days left; the platform renews automatically, but check after a
   custom domain is added.

## 3. Quota-spending checks (ask first)

Run at most once per release, when the owner agrees:

```bash
python -m cii.deploy.validate internal --allow-iit-embedding-quota   # one synthetic embedding, no filing data
python -m cii.deploy.validate internal --allow-iit-quota             # one short chat completion
```

Only one process may use the chat key at a time: run it when no visitor traffic is expected, or expect a 429 retry.

## 4. Failure interpretation

| Check | `fail` means | First action |
|---|---|---|
| `https_certificate` | chain, hostname or expiry invalid | platform dashboard: domain and certificate status |
| `ui_health` / `ui_page` | the UI does not answer | service logs; restart; roll back (`ROLLBACK_PROCEDURE.md`) |
| `api_not_exposed_on_ui_host` | the API is reachable from the internet | **stop**: someone changed the topology or exposed a port; suspend the service |
| `database` | verified TLS or credentials failed, or the role cannot read | CA entry, role, session pooler URL |
| `object_store` | credentials, bucket name or endpoint wrong, or bucket missing | S3 variables; bucket must exist and be private |
| `qdrant` | URL, key or collection wrong | `CII_QDRANT_*` |
| `iit_chat_models` | IIT unreachable from this host, wrong key or CA | G1; chat key and CA |
| `visitor_limits` | visitors share one bucket, or the limit never triggers | G6; `CII_API_REQUESTS_PER_MINUTE` |
| `worker_heartbeat` | the worker is not making progress | worker logs; database reachability; restart |

## 5. Evidence template

```
Release: <commit>  Date: <UTC>  Operator: <name>  Address: <https URL>
public:   ok=<true|false>  counts=<...>
internal: ok=<true|false>  counts=<...>   (visitor-limits probe: <pass|fail|not run>)
worker:   <healthy|not deployed>
browser console errors: <none | list>
Deviations / owner decisions pending: <...>
```

## 6. What this validation cannot show

* That the IIT services answer correctly under load or that research quality is acceptable: that is the evaluation suite.
* That the platform's edge limit works, or its logging policy: owner steps above.
* Anything about a feature that is off (research chat, retrieval) until its owner decisions are made.
