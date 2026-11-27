# CII — Free hosting comparison: Fly.io Free plan vs Render Free

**Date:** 2026-11-27 · **Branch:** `claude/free-hosting-comparison-20261127`, based on `claude/awesome-bell-hchifv` @ `c19cae6` (head of draft [PR #25](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/25)) · **Budget rule:** strictly $0 (owner decision of 2026-11-26) · **Status:** ASSESSMENT ONLY.

Nothing was created on Fly.io or Render: no account, app, Machine, volume, database, IP address, billing configuration or deployment. The `fly` CLI was not used, and CII was not built or run on Fly.io. Every price and policy below comes from an official page fetched on 2026-11-27 (section 2). Figures marked *derived* are computed from those pages; the method is shown.

## 1. Answer

**Recommendation: keep Render Free as CII's host, on a Render workspace with no payment method, and do not use Fly.io under the $0 rule.**

**Neither platform gives CII a reliable zero-cost always-on deployment.**

- **Fly.io** is always-on only while paid usage stays under $5 a month. That needs a credit card on file. Going even one cent over moves the organization to Pay As You Go and bills the whole month. Fly.io offers no spending cap and no billing alerts.
- **Render Free** cannot charge an account that has no payment method: when a limit is reached, the service is suspended instead of billed. But it is not always-on. It spins down after 15 idle minutes and takes about 2.5–3 minutes to serve the first page again (R2 §3.2).

The evidence is in section 8.

## 2. Sources (fetched 2026-11-27)

| Source | Status |
|---|---|
| [fly.io/changelog/introducing-the-free-plan](https://fly.io/changelog/introducing-the-free-plan/) (dated Nov 23, 2026) | 200 |
| [fly.io/pricing](https://fly.io/pricing/) (page source holds the per-region price multipliers) | 200 |
| [docs.fly.io/about/free-plan](https://docs.fly.io/about/free-plan) (served at `/about/free-trial`) | 200 |
| [docs.fly.io/about/pricing](https://docs.fly.io/about/pricing) | 200 |
| [docs.fly.io/about/billing](https://docs.fly.io/about/billing) | 200 |
| [docs.fly.io/about/cost-management](https://docs.fly.io/about/cost-management) | 200 |
| [docs.fly.io/launch/autostop-autostart](https://docs.fly.io/launch/autostop-autostart) | 200 |
| [docs.fly.io/networking/services](https://docs.fly.io/networking/services) | 200 |
| [docs.fly.io/machines/runtime-environment](https://docs.fly.io/machines/runtime-environment), [/reference/health-checks](https://docs.fly.io/reference/health-checks), [/apps/secrets](https://docs.fly.io/apps/secrets), [/networking/custom-domain](https://docs.fly.io/networking/custom-domain) | 200 |
| [render.com/docs/free](https://render.com/docs/free) | 200 |
| [render.com/pricing](https://render.com/pricing) | 200 |
| [render.com/docs/health-checks](https://render.com/docs/health-checks) | 200 |
| [render.com/docs/outbound-ip-addresses](https://render.com/docs/outbound-ip-addresses) | 200 |
| [render.com/terms](https://render.com/terms) (Last Modified: July 10, 2026) | 200 |
| [render.com/acceptable-use](https://render.com/acceptable-use) (Last Modified: August 22, 2025) | 200 |

`fly.io/docs/...` now redirects (301) to `docs.fly.io/...`. The docs pages were read in their Markdown form (`<page>.md`).

## 3. Fly.io Free plan: questions 1–7

### Q1. What is included?

| Item | Free plan | Source |
|---|---|---|
| Monthly allowance | "$5 of usage every month" with a credit card; without a card, "$1 of credit … It's a one-time credit, and it expires after 7 days" | free-plan doc |
| What the allowance covers | "Machines; Volumes and volume snapshots; Data transfer; Sprites; One Managed Postgres cluster on the $4 Developer plan" | free-plan doc |
| Machines | "up to 3, with no performance Machines" | free-plan doc |
| Volumes | "up to 5GB each" | free-plan doc |
| Members | 1 | free-plan doc |
| Managed Postgres | 1 cluster, Developer plan ($4/month, counted against the $5) | free-plan doc |
| Support | Community support | free-plan doc |
| Not available on Free | "Managed Postgres plans other than Developer; Extensions such as Tigris, Supabase and Upstash Redis; **Dedicated IPv4 addresses and static egress IP addresses**; Linked organizations" | free-plan doc |
| Scope | Only the personal organization; "Each card can be on only one organization's Free plan." | free-plan doc |
| Always free on every plan | shared IPv4, IPv6, inbound data, first 10 single-hostname certificates, first 10 GB of snapshots | docs pricing |

`fly deploy` "creates 2 Machines per app by default"; `fly deploy --ha=false` runs one (free-plan doc).

### Q2. Is the $5 a hard spending cap?

**No.** The changelog says: "At $5, you move to Pay As You Go and keep running. Nothing gets shut off." The pricing page says Pay As You Go has "no caps on compute or spend". The cost-management doc says: "On Pay As You Go, there's no cap."

### Q3. What happens when the $5 is used up?

From the free-plan doc:

> We email you when you have $1 or less of the month's $5 left.
>
> When you use up the $5, your organization moves to Pay As You Go automatically, so nothing stops. The month's $5 is removed, and the whole month's usage is billed at standard rates from the first cent, not just the usage above $5. The Free plan limits are lifted.

So exceeding the allowance costs the **whole month**, not just the overage. For example, a month that uses $5.05 is billed $5.05. Once moved, the Free limits are lifted: more Machines, a dedicated IPv4 address and paid extensions all become possible and billable.

### Q4. Machine prices

Fly.io bills Machines "by the second while running". Its prices are for 30 days of continuous running; the docs note that "an always-on Machine costs slightly more in a 31-day month". The published table is for Ashburn (`iad`) and Secaucus (`ewr`), "our lowest-priced regions", and "Machine prices vary by region".

| Machine | Ashburn / Secaucus, per hour | Ashburn / Secaucus, 30 days | Singapore (`sin`), 30 days *(derived)* | Singapore, 31-day month *(derived)* |
|---|---|---|---|---|
| `shared-cpu-1x` 256 MB | $0.0030 | **$2.19** | $2.78 | $2.88 |
| `shared-cpu-2x` 512 MB | $0.0061 | **$4.39** | $5.57 | $5.76 |
| `shared-cpu-1x` 512 MB (CII's minimum, Q8) | — | $3.69 | $4.69 | $4.84 |
| `shared-cpu-1x` 1 GB | — | $6.70 | $8.50 (published) | $8.78 |
| Stopped Machine | — | $0.15 per GB of root file system | | |
| Additional RAM | — | $6.00 per GB | | |

*Derivation:* the region selector on fly.io/pricing multiplies the base price by a per-region factor; Singapore's is `1.269230769`. Two checks against Fly.io's own examples hold: Singapore `shared-cpu-1x` 1 GB is published as $8.50, and the derived value is $8.496. San Jose `shared-cpu-1x` 256 MB is published as $2.62, and the derived value is $2.616.

The R2 report placed CII in Singapore, near Qdrant (Seoul) and IIT.

### Q5. Other charges

| Item | Price | On the Free plan |
|---|---|---|
| Volume | $0.15 per GB per month of provisioned capacity, billed even when detached or when its Machine is stopped | allowed, up to 5 GB each, paid from the $5 |
| Volume snapshots | $0.08 per GB per month; first 10 GB free. Daily snapshots are on by default for new volumes | paid from the $5 |
| Outbound data to the internet | $0.02/GB in North America and Europe; **$0.04/GB in Asia Pacific**, Oceania and South America; $0.12/GB in Africa and India. Inbound is free | paid from the $5 |
| Private network data between regions | $0.006, $0.015 or $0.050 per GB by region group; free within a region | paid from the $5 |
| Shared IPv4 and IPv6 | free | included |
| Dedicated IPv4 | $2/month | **not available** |
| Static egress IP | about $3.60/month | **not available** |
| SSL certificates | $0.10/month per hostname; first 10 free; wildcard $1/month | first 10 free |
| Managed Postgres | Developer $4/month (storage included up to 5 GB; "pauses after 15 minutes without a client"); Basic $38; Starter $72 and up | Developer only |
| Support | Community free; Standard $29/month and up | community only |
| Builders and registry | currently free ("We may start charging … we'll give you advance notice") | free |

### Q6. Is a credit card required?

**Yes, for anything beyond a seven-day trial.** Without a card, an account gets a one-time $1 credit that expires after 7 days. After that, "you can't create new resources". The $5 a month needs a card ("Credit card required." — fly.io/pricing).

The docs contradict themselves on this point:

- The free-plan FAQ says a card is not needed for the $1 credit.
- docs.fly.io/about/pricing says "All organizations (except for Linked Organizations) require a credit card on file".
- docs.fly.io/about/billing says Fly.io "may send a pre-authorization request" of usually under US$10.

Either way, the plan CII would need comes with a card on file and therefore automatic billing (Q3).

### Q7. Can spending be capped or stopped automatically?

**No.** The cost-management doc says: "free allowances don't cap your bill … But there's no soft ceiling. If you go over, we'll bill you. We don't support billing alerts (yet), so budget accordingly."

The only signal is the email at "$1 or less" of the month's $5 left. Nothing stops automatically: the changelog promises "Nothing gets shut off".

Fly.io has no spend limit. The only ways to stay at $0 are manual: stop or destroy Machines in time, and never create billable extras.

## 4. CII on Fly.io: questions 8–11

### Q8. What does CII need?

The `web` role runs two Python processes under one supervisor (`cii/deploy/entrypoint.py`, `cii/deploy/supervisor.py`):

- the Streamlit UI on `$PORT`, default 8501;
- the FastAPI API on 127.0.0.1:8000.

Measured in the R2 report (§3.2) with `docker run --memory=512m --memory-swap=512m --cpus=0.1` on image revision `6ef682d`:

| Measurement | Result |
|---|---|
| Start to healthy | 99 s at 0.1 CPU |
| Memory, idle and healthy | 226 MiB |
| Memory after two full page renders | 321 MiB; no out-of-memory kill |
| Memory during a research question | **not measured** (needs IIT, Qdrant and a corpus) |

**What this means:**

- 256 MB is not enough: the idle footprint alone is 226 MiB.
- 512 MB is the minimum, and tight, the same as Render Free.
- 1 GB would give real headroom but costs $6.70–$8.50 a month on Fly.io, above $5.
- One shared CPU is enough for a low-traffic demo.
- Exactly one instance must run (comment in `deploy/render.yaml`): the IIT chat key allows one active request, and the request queue and rate limiter live in the process.

### Q9. Can the current image and entrypoint run on Fly.io unchanged?

**Yes, technically, with no architectural change.** `docker/Dockerfile.production` is an ordinary OCI image:

- It listens on `0.0.0.0` on `$PORT`, or 8501 when `PORT` is unset. Fly.io's documented runtime variables are `FLY_*` and `PRIMARY_REGION`, not `PORT` (docs.fly.io/machines/runtime-environment).
- It runs as a non-root user (uid 10001).
- It needs no volume.
- It takes all configuration from environment variables.
- It writes its CA certificates to private files at start-up (`cii/deploy/pem.py`).
- The optional BuildKit build secret (`required=false`) does not block a remote build.

Two caveats:

- Fly.io health checks are declared in `fly.toml` (docs.fly.io/reference/health-checks). Its documentation does not mention the image's Docker `HEALTHCHECK` instruction, so the checks must be declared there (Q10).
- This was **not** verified by building or running on Fly.io, which this assessment does not allow.

### Q10. What would have to change?

| Area | Change needed for Fly.io (none of it is made) |
|---|---|
| Deployment configuration | A new `fly.toml` in place of `deploy/render.yaml`. It would set the app name, `primary_region = "sin"`, `[build] dockerfile = "docker/Dockerfile.production"`, `[http_service] internal_port = 8501` with `force_https = true`, and `[[vm]] size = "shared-cpu-1x"` with `memory = "512mb"`. Deploy with `fly deploy --ha=false`, because the default of 2 Machines doubles the cost and breaks the one-instance rule. |
| Always-on vs auto-stop | Always-on: `auto_stop_machines = "off"`. Auto-stop (`"stop"`, `min_machines_running = 0`) cuts compute cost, but every cold start adds CII's own ~99 s start-up to Fly.io's machine start. |
| Health checks | `[[http_service.checks]]` with `GET /_stcore/health` and a grace period above CII's 99 s start-up. The loopback API probe (`python -m cii.deploy.healthcheck web`) cannot be declared as an HTTP check on the public port. |
| Networking | The shared IPv4 and IPv6 addresses are free; a dedicated IPv4 is not available on Free. **Outbound IPs are not static:** "A Machine's outbound IP is liable to change without notice." Static egress IPs cost about $3.60/month and are not on Free. If IIT requires an IP allow-list (open question B-1), Fly Free cannot meet it at $0. `CII_UI_TRUSTED_PROXY_HOPS` would have to be measured behind Fly.io's proxy, as it would on Render. |
| TLS | Fly.io terminates HTTPS at its edge with a managed certificate (`*.fly.dev`, or up to 10 custom hostnames free). The application's outgoing TLS does not change: `sslmode=verify-full` to Supabase, and its own CAs for IIT and Qdrant. |
| Secrets | Every `sync: false` variable in `deploy/render.yaml` would become a Fly secret. Multi-line PEM values can be passed on stdin, which `fly secrets` accepts (docs.fly.io/apps/secrets). `CII_SESSION_HMAC_KEY` would have to be generated by the operator, since Render's `generateValue` has no Fly equivalent. |
| Persistent storage | None. CII keeps its state in Supabase Postgres and Supabase Storage, and the root file system is ephemeral. A Fly volume must **not** be created: volumes bill even when stopped. |
| Worker and cron | No change to open question PD-11. An always-on worker Machine would add its own compute cost to the same $5, which the web Machine already nearly uses up (section 5). |

### Q11. Can Fly.io host the web app while Supabase and Qdrant stay external?

**Yes.** Machines have outbound internet access, and Supabase (pooler, TLS `verify-full`) and Qdrant Cloud (HTTPS) are reached the same way from any host.

Two notes:

- Fly.io bills every byte the Machine sends to them as outbound data, at $0.04/GB from Singapore.
- Fly.io's own "Supabase extension" is a different product and is not available on Free. CII uses its own external Supabase project, so the extension is not involved.

## 5. Q12. Does Fly.io offer reliable, zero-cost, always-on hosting for CII?

**No.** The reasons, from the sections above:

1. **The $5 is not a cap.** Usage over $5 moves the organization to Pay As You Go and bills the whole month (Q2, Q3). Fly.io has no spend limit and no billing alerts (Q7). The only warning is one email at "$1 or less" left.
2. **CII nearly fills the allowance.** CII needs 512 MB (Q8).
   - In Singapore, an always-on `shared-cpu-1x` 512 MB Machine uses **$4.84 of the $5** in a 31-day month. That leaves about $0.16, or **3.9 GB of outbound data at $0.04/GB**, before the whole month becomes billable.
   - Any of these also crosses $5: a second Machine (`fly deploy` makes two by default), a 1 GB Machine, a volume, or a few GB of traffic.
3. **Ashburn leaves more room** ($3.82 a month, about 59 GB of outbound data). But it is on the other side of the world from Qdrant (Seoul) and IIT, so every request pays that latency.
4. **Auto-stop is not always-on.** It lowers the bill, but each wake-up costs CII's ~99 s start-up.
5. **A card on file means unattended billing.** Under the owner's rule, this is a service that "can silently exceed $0", and the risk cannot be designed away: Fly.io offers no switch that stops spending.

Fly.io would be $0 only in a month where every byte and second stays under $5, watched by hand.

## 6. Render Free: verified facts

| Item | Render Free | Source |
|---|---|---|
| Size | 0.1 CPU, 512 MB | docs/free, pricing |
| Hours | "750 Free instance hours to each workspace per calendar month"; spun-down services use none | docs/free |
| Idle spin-down | after "15 minutes without receiving any inbound traffic"; spin-up "takes about one minute" (CII then needs its own ~99 s; R2 measured 2.5–3 minutes to first page) | docs/free, R2 §3.2 |
| Hours exhausted | Render "*suspends* all of your Free web services until the start of the next month" (no charge stated) | docs/free |
| Bandwidth over the included amount | "Render bills you for a supplementary amount. If you haven't added a payment method, Render instead suspends all of your Free services for the remainder of the month." | docs/free |
| Payment method | not stated as required. The docs describe Free services running on a workspace that "haven't added a payment method" | docs/free |
| Restarts | "Render might restart a Free web service at any time." | docs/free |
| Production use | "Do not use them for production applications." | docs/free |
| Workers, cron, disks | no free workers or cron jobs; Free web services "cannot" attach a persistent disk | docs/free |
| Service-initiated traffic | "Render may suspend a Free web service that initiates an uncommonly high volume of traffic over the public internet." | docs/free |
| Health checks | HTTP check on `healthCheckPath`, 2xx/3xx within 5 s; restart after 60 s of failures | docs/health-checks |
| Outbound IPs | "Render services send outbound traffic through specific sets of IP ranges depending on their region … shared across all services in the same region" (usable for an allow-list at $0) | docs/outbound-ip-addresses |
| Removing the limits | "To remove the Free instance limitations described below, you can upgrade your service to any paid compute plan." | docs/free |

**On keeping a Free service awake:**

- Render's documentation does not mention uptime monitors or pings.
- Its Acceptable Use Policy forbids using the Service to "bypass, circumvent, or defeat any access or usage restrictions", and to "intentionally misuse the Service to avoid payment or financial responsibility".
- Idle spin-down is one of the listed Free limitations that the docs say are removed by upgrading.

A monitor whose purpose is to defeat spin-down therefore carries a policy risk.

**Result of the Phase 3 policy check (2026-11-27):** keeping the Free service awake with an UptimeRobot check every 5 minutes would defeat that documented limitation without paying. That is within the plain wording of the two AUP clauses quoted above, so the work stopped there. No monitor, runbook, endpoint or code was created.

The approach can be reconsidered only if Render confirms in writing that it is acceptable. No new endpoint would be needed: `/_stcore/health` already serves as a lightweight liveness check that makes no dependency calls.

## 7. Side by side

| Question | Fly.io Free plan | Render Free |
|---|---|---|
| Card needed for the CII setup | **yes** (the $5/month needs one; without a card: $1 for 7 days) | not required (docs describe Free use without a payment method) |
| What happens at the limit | **automatic move to Pay As You Go; whole month billed** | **suspension** until next month (with no payment method) |
| Spending cap or alerts | none; no billing alerts; one email at ≤ $1 left | no charge possible without a payment method |
| CII-sized instance (512 MB) | $3.82–$4.84 a month of the $5, by region | $0, within 750 hours |
| Always-on | yes, while under $5 | **no**: spins down after 15 idle minutes; restarts at any time |
| First page after idle | instant if always-on; ~2 s + ~99 s with auto-stop | ~2.5–3 minutes (R2) |
| Outbound IP for an IIT allow-list | changes without notice; static IP is paid and not on Free | stable regional ranges, free |
| Worker or cron for retention (PD-11) | costs money; Machine limit 3 | not available on Free |
| Image changes | none; a new `fly.toml` | none; `deploy/render.yaml` exists |
| Vendor's production guidance | community support only | "Do not use them for production applications." |

## 8. Recommendation and evidence

**Keep Render Free (`deploy/render.yaml`, `plan: free`) and create the Render workspace without a payment method. Do not adopt Fly.io while the budget is strictly $0.**

The evidence:

1. **Only Render Free cannot charge the owner.** With no payment method, Render suspends rather than bills when instance hours or bandwidth run out (render.com/docs/free). Fly.io's Free plan needs a card, and over $5 it bills "the whole month's usage … from the first cent" automatically, with "no cap" and no billing alerts (docs.fly.io/about/free-plan, cost-management).
2. **CII's measured size leaves Fly.io no safety margin.** At 226–321 MiB (R2 §3.2), CII needs at least 512 MB. In Singapore that costs $4.84 of the $5 in a 31-day month, leaving 3.9 GB of outbound data before the whole month is billed (section 5).
3. **Fly Free cannot provide a stable outbound IP.** If IIT requires an allow-list (B-1), Fly.io needs a paid static egress IP, which the Free plan does not offer. Render's regional outbound ranges are free (Q10, section 6).
4. **No migration is needed.** The Render Blueprint, the image and its health check (`/_stcore/health`) already exist. Fly.io would need new configuration and secrets work for no cost advantage.

What the owner accepts with this recommendation:

- CII is **not always-on**: after 15 idle minutes, the next visitor waits about 2.5–3 minutes.
- Render may restart the service at any time.
- There is no worker or cron, so PD-11 stays open.
- Render says Free instances are not for production.
- If the workspace ever gets a payment method, bandwidth overages become billable. So no payment method should be added while the budget is $0.

Revisit Fly.io only if the budget allows a card on file with a few dollars of tolerated overrun, or if Fly.io adds a hard spend limit.

## 9. Limitations of this assessment

- No resource was created on Fly.io or Render. CII was not deployed, built or run on either platform. Q9 and Q10 come from reading the image, the entrypoint, `deploy/render.yaml` and Fly.io's documentation.
- Singapore prices are *derived* from the per-region multiplier in the fly.io/pricing page source. They were checked against two of Fly.io's published examples, but are not separately published per size.
- Memory figures come from the R2 report (local Docker at 0.1 CPU and 512 MiB, image revision `6ef682d`). They were not re-measured. Memory during a research question is unknown.
- Fly.io's documents disagree on whether a card is needed at sign-up (Q6). Render's pages do not say outright whether a payment method is needed to create a Free web service.
- Prices and policies were read on 2026-11-27. The Fly.io Free plan is four days old, and both vendors may change their terms.
