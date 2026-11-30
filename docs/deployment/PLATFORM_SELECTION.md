# Hosting platform selection

Status: **recommendation for the owner's decision. Nothing has been created, purchased or applied.**
Branch: `deployment/production-hosting-20261125`.

## 0. Read this first: what is and is not verified

The build environment could not reach the platforms' own websites (`render.com`, `railway.com`, `fly.io`,
`digitalocean.com`, `docs.cloud.google.com` were all blocked by its network allow-list; four research attempts
returned no page). **Therefore no price, plan limit or feature below has been checked against a current official page.**
Everything in the "platform facts" column comes from the author's general knowledge up to mid-2026, which can be
out of date. Prices change; free tiers change faster.

What *is* firm is the **fit analysis** (section 1): it follows from this repository's code and was exercised in real
containers. That analysis, not any price, drives the recommendation. Before the owner approves any spend, the owner
(or the operator) must confirm each row marked *confirm* against the official pages listed in section 5. That
confirmation is gate G0 in `DEPLOYMENT_GUIDE.md`.

## 1. What the application requires of a platform (verified from the code)

| # | Requirement | Why | Evidence |
|---|---|---|---|
| R1 | **Exactly one API instance.** | The chat key allows one active request; the queue, retry pacing and the per-visitor rate limiter are in-process. A second instance would cause 429s from IIT and double the effective rate limit. | `cii/config.py` (`iit_chat_*`), `cii/api/security.py` ("in-process"), `cii/platform/ratelimit.py` |
| R2 | A long-lived container with a **WebSocket**-capable public HTTPS port. | Streamlit holds a WebSocket per visitor. | Streamlit; `docker/Dockerfile.production` |
| R3 | The API must **not** be reachable from the internet, and the UI reaches it over loopback. | The UI accepts plain `http` only for a loopback backend; keeping the API private makes the visitor address the UI forwards trustworthy and removes docs, internal routes and the session endpoints as a public attack surface. | `app/config.py` (`validate_base_url`), verified in a container: API refused on the non-loopback address |
| R4 | Secrets as environment variables or secret files; **no secret in the image or the repository**. | Project rule; certificates arrive as variables and become private files at start. | `cii/deploy/pem.py` |
| R5 | A health check on the public port, graceful stop (SIGTERM), restart on failure. | Verified: stop in 0.3 s with exit 0; a dead API makes the container exit 1. | `cii/deploy/supervisor.py` |
| R6 | **Outbound reachability** to `103.42.50.41:1034` and `:1035` (IIT chat and embeddings, non-443 ports, private CAs), the Supabase pooler (5432), Supabase Storage (443) and Qdrant Cloud (443). | The application calls these from the backend. | `docs/runbooks/PROVIDER_CONFIGURATION.md` |
| R7 | Possibly a **fixed outbound IP**. | The IIT servers may only accept known sources. **This is unknown** (gate G1). If IIT filters by source address, a platform without a stable egress address cannot work. | not verifiable from here |
| R8 | A region near the data: Qdrant is in `ap-northeast-2` (Seoul); IIT is in India; the Supabase region is the owner's choice. | Latency per request chain (retrieval, model calls). | `CII_QDRANT_URL` host |
| R9 | A **second, optional** always-on process (the worker) that is not exposed. | SEC ingestion, index builds; off until authorised (ADR-0017). | `cii/cli/worker.py` |
| R10 | Low, predictable cost. | Student project; the owner's budget. | project brief |

## 2. Candidates

"Platform facts" are **unverified** (section 0). Cost figures are order-of-magnitude, US dollars per month, for what
this project needs (one small always-on web container now, a second for the worker later).

| | Render | Railway | Google Cloud Run | Fly.io |
|---|---|---|---|---|
| Deploy from a Dockerfile in GitHub | yes; Blueprint file `deploy/render.yaml` | yes; `railway.toml` | yes (container image or source) | yes, with the `flyctl` CLI |
| R1 single instance | `numInstances: 1` | one replica | `max-instances=1` | one machine |
| R2 WebSocket + HTTPS | yes; managed TLS, HTTP to HTTPS redirect | yes | yes (60 min request limit; session affinity advised) | yes |
| R3 private API | not needed: UI and API share one container | same | same (or sidecar) | same |
| Always-on without cold starts | **paid** instance (the free web tier sleeps when idle) | usage-billed, always on | `min-instances=1` bills continuously | machine stays up |
| Secrets | dashboard environment variables; secret files | variables | Secret Manager | `fly secrets` |
| Health check, rollback | health-check path; one-click redeploy of an earlier deploy | health check on deploy; redeploy earlier | revisions; traffic split | health checks; `fly deploy` an earlier image |
| Worker as a separate process | background worker service | another service in the project | Cloud Run job or second service | another process group / app |
| R7 fixed outbound IP | published shared ranges per region (*confirm*); dedicated IP not assumed | on higher plans only (*confirm*) | needs VPC + NAT + reserved IP (extra cost and setup) | static egress IP available (*confirm*) |
| Asia regions | Singapore (*confirm*) | Singapore (*confirm*) | Mumbai, Seoul, Singapore (*confirm*) | Singapore, Mumbai, Tokyo (*confirm*) |
| Indicative cost: web only | about 7 | about 5 to 10, usage-based | about 0 to 25, depends on billing mode | about 3 to 6 |
| Indicative cost: web + worker | about 14 | about 10 to 20 | about 10 to 40 | about 6 to 12 |
| Account needs | card | card | **billing account** even for the free quota | card |
| Setup effort for this project | lowest: dashboard + one file | low | highest (IAM, registry, secrets, networking) | medium (CLI-centred) |

Also considered and not shortlisted: DigitalOcean App Platform and Koyeb (similar to Render; no advantage found
that offsets the unverified details), and the free tiers of any platform (they sleep when idle and cannot hold a
worker; unsuitable for a public chatbot that must answer at once).

## 3. Recommendation

**Render, one paid `starter` web service named `cii-web` in the Singapore region, from `deploy/render.yaml`.**
Add the worker (a second paid service) only after the owner authorises SEC ingestion.

Why, in order of weight:

1. It is the **simplest reproducible path**: a single committed Blueprint, a Dockerfile build from GitHub, managed
   TLS and redirect, a health-check path, one-click rollback, and a dashboard prompt for each secret (nothing in Git).
   The owner can operate it without a command-line toolchain.
2. It matches requirements R1 to R5 directly, and the single-container design means no private networking is needed.
3. The cost is small, predictable and **flat** (no per-request or per-minute metering to monitor).

Why not the others, now: Cloud Run is cheapest only at near-zero traffic with scale-to-zero, which conflicts with R1/R2
(cold starts drop WebSocket sessions and an always-warm instance is billed continuously), and its setup (IAM,
registry, Secret Manager, billing account) is the heaviest. Railway is a close second; its usage billing is harder to
bound and it has no secret-file mechanism (the PEM-variable approach in `cii/deploy/pem.py` makes this irrelevant).
Fly.io is the cheapest paid option and offers a static egress IP, but it is CLI-centred and asks more of the
operator.

**Contingency (important).** If gate G1 shows that IIT accepts connections only from known addresses, Render's
shared outbound ranges may not be acceptable to the IIT coordinator, and **Fly.io with a static egress IP becomes the
recommended platform**. The container image and every setting in this branch are platform-neutral (plain
environment variables; no platform API is used), so switching changes only the manifest.

## 4. Estimated recurring cost (unverified; confirm before approval)

| Item | When | Indicative cost |
|---|---|---|
| Render `starter` web service | from first deployment | about US$7 per month |
| Render background worker | only after SEC ingestion is authorised | about US$7 per month more |
| Supabase (database + Storage) | already chosen | free plan may suffice at first; **confirm the free plan's inactivity pause, database size and the maximum object size** before relying on it (large filings) |
| Qdrant Cloud | already chosen | free cluster may suffice; **confirm its inactivity and storage terms** |
| Custom domain | optional, later | purchase by the owner only; not done here |
| TLS certificate | automatic on the platform | included |

Initial run-rate if approved as recommended: **about US$7 per month** (web only). No cost is incurred until the owner
approves it; the branch prepares files and instructions only.

## 5. Where to confirm each fact (official pages)

* Render: pricing page; docs on free instances, background workers, health checks, secret files, outbound IP
  addresses, regions, WebSockets, rollbacks, custom domains.
* Railway: pricing and plans; private networking; health checks; static outbound IPs; regions; volumes.
* Google Cloud Run: pricing; min and max instances; secrets; static outbound IP; WebSockets; session affinity; jobs.
* Fly.io: pricing; private networking; egress IPs; regions; process groups; secrets.
* Supabase: pricing, project pause policy, Storage limits (maximum file size), connection pooling, IPv4/IPv6 access.
* Qdrant Cloud: free-tier terms.

## 6. Decisions requested from the owner

| # | Decision | Recommendation |
|---|---|---|
| P-1 | Approve the platform and the recurring cost (about US$7 per month, to be confirmed). | Approve Render `starter`, Singapore. |
| P-2 | Approve creating the Render account and the service. | After P-1 and after G1 (below) shows the IIT services are reachable. |
| P-3 | Ask the IIT coordinator whether the chat and embedding servers accept connections from public cloud addresses, or only from allow-listed addresses (and from which). | Ask now; it decides the platform (section 3, contingency). |
| P-4 | Domain: keep the platform's temporary HTTPS domain, or buy a domain later. | Keep the temporary domain for the first release; no purchase. |
