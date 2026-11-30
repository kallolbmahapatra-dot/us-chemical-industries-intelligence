# Render Free + UptimeRobot Free runbook

Status: **operator guidance only; this document does not authorize a monitor or keep-awake traffic.**
Last reviewed: 2026-12-01. Verify the live Render dashboard and UptimeRobot account before acting; historical values below are not a substitute for a current check.

This runbook applies the owner's $0 constraint. It does not authorize creating provider accounts,
resources, monitors, secrets, database objects, DNS records, or making live requests.

## 1. Selected topology

| Component | Selection | Constraints |
|---|---|---|
| Application | Render Free web service | 0.1 CPU, 512 MB RAM; sleeps after 15 minutes without inbound HTTP/WebSocket traffic; cold starts are expected |
| Monitoring | UptimeRobot Free | $0, no card, 50 monitors; five-minute minimum interval |
| Render instances | Exactly one | Required by the in-process request queue and rate limiter |
| Render worker / cron | Not enabled | No free worker or cron plan; retention and ingestion scheduling remain unresolved |
| Persistent disk | None | Render Free does not provide one; application state remains in external stores |
| Auto-deploy | Off | Deployments are deliberate and must follow an approved release process |
| Health endpoint | `/_stcore/health` | Existing lightweight liveness endpoint; do not add a duplicate endpoint |

The Render Blueprint is `deploy/render.yaml`. On the selected branch it uses `plan: free`,
`region: singapore`, `numInstances: 1`, `healthCheckPath: /_stcore/health`, and
`autoDeployTrigger: "off"`. Do not change the plan to a paid identifier or add a worker/cron
resource without a new owner decision.

## 2. Important interaction: UptimeRobot checks and Render sleep

Render Free spins down after 15 minutes without inbound HTTP requests or WebSocket messages.
UptimeRobot Free checks at five-minute intervals. A five-minute HTTP monitor against the Render
service therefore sends traffic frequently enough to prevent the 15-minute idle period from
completing. In effect, it acts as a keep-awake mechanism, even if named an uptime monitor.

**Do not create or enable a five-minute monitor against the Render service unless Render has
confirmed in writing that this monitoring pattern is acceptable for a Free service.** Render's
Acceptable Use Policy prohibits bypassing usage restrictions and intentionally misusing the service
to avoid payment. Do not treat an UptimeRobot monitor as an approved workaround.

Until written confirmation exists:
- Accept Render's normal sleep and cold-start behaviour.
- Do not configure scheduled pings, synthetic transactions, cron jobs, external workflows, or
  other traffic intended to keep the service active.
- Do not claim continuous uptime or production-grade availability.
- Keep this monitoring setup pending; no monitor has been created.

If Render confirms the pattern in writing, retain that confirmation and then configure one
HTTP(s) monitor as described below. If Render does not confirm it, use UptimeRobot only for
services or endpoints whose monitoring does not defeat Render's idle policy, or leave the Render
monitor disabled.

## 3. Redeployment and configuration changes

For any future redeployment or configuration change, re-check and obtain owner approval for the existing deployment
gates in `docs/deployment/DEPLOYMENT_GUIDE.md`. Do not create a second service merely to follow this runbook:

1. **G0 — platform and resource approval.** Confirm Render Free and $0; ensure no payment method
   is added to the Render workspace while the project budget remains $0.
2. **G1 — IIT reachability.** Ask the IIT coordinator whether the chat and embedding endpoints
   accept connections from Render's Singapore outbound address ranges or require allow-listing.
   Do not send a test request until separately authorized.
3. **G2 — Supabase provisioning.** Create the least-privilege roles, private object bucket,
   connection settings, and CA material through the owner-controlled dashboard.
4. **G3 — migrations.** Review the migrations and obtain explicit approval before any live
   database migration. A tested backup is a prerequisite.
5. **G4 — secrets.** Enter secrets and PEM certificates only in Render's secret fields. Never
   put them in Git, a PR, a chat, logs, or the image.
6. **G5 — deployment.** Validate the Blueprint in Render before creating a service. Confirm it
   displays the Free plan, Singapore region, one instance, and no worker/cron. Do not proceed
   if the dashboard proposes a paid resource or unexpected charge.
7. **G6/G7 — post-deploy checks.** Measure trusted proxy hops and run the public/internal
   validation procedures from the existing deployment guide.

The current Blueprint includes required `sync: false` variables. Do not enter placeholders as
if they were working provider credentials. Do not enable SEC egress, object-store writes, or
Qdrant writes without their separate owner authorizations. Do not run migrations or provider
preflight checks merely to test whether deployment works.

## 4. UptimeRobot setup — only after Render's written approval

This runbook does not create an UptimeRobot account or monitor. Verify the account directly; do not assume a monitor exists.

After written approval is obtained:

1. Create or use an UptimeRobot Free account; verify the dashboard shows the Free plan ($0).
2. Add one **HTTP(s)** monitor.
3. Friendly name: `CII — Render web liveness`.
4. URL: `https://<actual-render-service-host>/_stcore/health`.
5. Expected response: HTTP 2xx; do not monitor a readiness endpoint that depends on Supabase,
   Qdrant, IIT, or SEC.
6. Interval: the Free plan's five-minute interval. This is the traffic pattern that needs
   Render's written approval; do not change it into a keep-alive workaround.
7. Configure an email alert contact controlled by the project owner. Avoid public status pages
   until the owner approves what operational information may be disclosed.
8. Save the monitor only after confirming the written approval is retained with project evidence.

If the service is asleep, the check may trigger a cold start. CII's locally measured startup was
about 99 seconds, and prior Render estimates put first-page availability around 2.5–3 minutes.
A short monitor timeout may therefore report a false failure during wake-up. Validate the actual
monitor timeout/retry behaviour before relying on alerts; do not increase traffic frequency to
mask cold starts.

## 5. Operational expectations and limits

- Render may restart a Free service at any time.
- Free services share 750 instance hours per workspace per calendar month.
- Free service storage is ephemeral; do not store authoritative application data on the instance.
- Free services have no free background worker or cron. The current design's retention job and
  ingestion/index-build scheduling are therefore not solved by this hosting selection.
- Supabase and Qdrant free-tier pausing, quotas, backup/recovery, and storage limits remain
  separate operational risks.
- The existing health endpoint is liveness only. A 200 response does not prove that the database,
  object store, Qdrant, IIT, SEC, retrieval, or answer quality is healthy.
- The app remains a capstone/demo deployment candidate, not a production availability commitment.
  Render explicitly advises against using Free instances for production applications.

## 6. Evidence and change control

Record:
- Render's written response approving or rejecting the monitoring pattern;
- the Render service plan, region, instance count, Blueprint validation result, and deployment
  commit;
- UptimeRobot plan, monitor type, URL, interval, alert contact, and first test result (if approved);
- public/internal validation output and unresolved owner decisions.

Never record secret values, visitor addresses, session tokens, or provider response bodies.

No deployment, monitor, account, resource, secret, migration, DNS change, SEC request, IIT quota
request, Qdrant write, or object-store write is authorized by this document.
