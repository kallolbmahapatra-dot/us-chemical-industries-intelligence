# Phase 4 (hosting): open issues and owner decisions

Branch `deployment/production-hosting-20261125`. Nothing in this phase spends money, creates infrastructure or changes live data.
Every item below is something only the owner can approve, decide or supply, or a defect or limitation the owner should know. Each
has a recommendation; none is applied.

Carried over from earlier phases and still open (not repeated here): `FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md`
(OD-INT-1 to 6, A3 to A6, D06 values, live-operation authorizations) and the secret-scan history decision recorded on PR #22.

## A. Approvals required before anything is created (gates, in order)

| # | Approval | Recommendation | Blocks |
|---|---|---|---|
| A-1 | **Platform, plan and recurring cost.** Recommended: Render `starter` web service, Singapore, about US$7 per month (**unverified**, see C-1). | Approve after confirming the price on the official page; start with `cii-web` only. | everything below |
| A-2 | Create the platform account and the service (G5). | After A-1 and after the IIT answer (B-1). | first deployment |
| A-3 | Provision Supabase: four roles, a **private** bucket, S3 credentials (G2). | Approve; use a dedicated project; confirm the plan's pause policy and maximum object size first. | database, storage |
| A-4 | Apply migrations `0001` to `0017` to Supabase (G3), after a backup and a rehearsal on a disposable project. | Approve after the rehearsal. | any use of the database |
| A-5 | Live-operation gates, **each separately and later**: SEC egress (with the real contact), object-store writes to one named bucket, Qdrant writes to one named collection. | Keep all off until each has its own approval. | ingestion, index builds |
| A-6 | The worker as a second paid service (about US$7 per month more, unverified). | Defer until A-5 (SEC egress) is approved. | ingestion |
| A-7 | Domain: none purchased. DNS changes need approval. | Use the platform's temporary HTTPS address for the first release. | custom domain |

## B. Decisions and information only the owner can supply

| # | Decision | Why it matters | Recommendation |
|---|---|---|---|
| B-1 | **Ask the IIT coordinator** whether the chat (`:1034`) and embedding (`:1035`) servers accept connections from public cloud addresses or only an allow-list. | It decides whether any cloud host can work, and which platform. The build sandbox cannot reach them. | Ask now. If an allow-list is needed, prefer a platform with a static egress address (Fly.io is the contingency). |
| B-2 | **Retention enforcement.** The `retention_gc` job has no handler, so no retention rule (30 days for visitor records, 30 to 180 days for logs and ledgers) is enforced. Choose A (implement the handler and schedule it) or B (interim reviewed SQL on a schedule) and approve the period (D-24). | **Blocks public launch** (ADR-0017 D-01). The advisory's "proposed 30 days" is not true of the running system. | Option A; B only as an interim for visitor records. Not implemented here: it changes what is kept and is backend scope. |
| B-3 | **Provider logging and retention** for the platform, Supabase, Qdrant and IIT, in writing; then approve the advisory text. | The advisory must not claim "no data collected". All `verification.*` flags are `false`. | Obtain the terms; update the advisory; set the flags only then. |
| B-4 | **How the pinned BGE tokenizer file reaches the container.** `CII_BGE_TOKENIZER_PATH` needs a file; the image deliberately ships none. | Retrieval and index builds stay off without it. | Commit the pinned file (public model file) under `config/` with its SHA-256 after your approval, and `COPY` it in the Dockerfile; or have the operator supply it as a mounted file. |
| B-5 | The D06 values (token budget, layout), the measured chat context window (`8192` per the IIT guide), the Qdrant production collection name. | Research chat and retrieval stay off without them. | As recommended in the backend register. |
| B-6 | Recovery objectives, where encrypted dumps live, and whether a paid Supabase plan with scheduled backups is justified (R-1 to R-3 in `BACKUP_AND_RECOVERY.md`). | No backup exists yet. | RPO 24 h, RTO 4 h; owner-controlled encrypted storage; decide after confirming what the free plan includes. |
| B-7 | **Edge rate limit and abuse contact.** In-process limits do not stop a distributed client. | Public launch condition. | Configure the platform's or a CDN's per-IP rule; name an abuse contact. |
| B-8 | **UI script/style CSP.** Streamlit cannot take a strict one. Accept, or add a reverse proxy with a nonce-capable setup later. | Residual risk. | Accept for the first release; the UI already blocks framing and sets nosniff, referrer and HSTS. |

## C. What could not be verified, and why

| # | Item | Reason | Action |
|---|---|---|---|
| C-1 | **All platform prices, plan limits and features** | The sandbox network allow-list blocked `render.com`, `railway.com`, `fly.io`, `digitalocean.com` and `docs.cloud.google.com`; four research attempts returned no page; none of it was filled from memory as fact. | Owner or operator confirms each *confirm* item in `PLATFORM_SELECTION.md` before A-1. (The session's network allow-list can be widened to these hosts if you want me to re-run the research.) |
| C-2 | `deploy/render.yaml` against Render's real Blueprint validator | no access to Render | Validate in the dashboard before applying. It uses only the keys the author is most sure of. |
| C-3 | A real HTTPS address: certificate, redirect, platform health check, WebSocket behind the platform's proxy, edge behaviour | nothing is deployed | `POST_DEPLOYMENT_VALIDATION.md` after G5. |
| C-4 | IIT chat and embeddings, Qdrant and Supabase Storage live behaviour | no live provider was contacted (and the sandbox cannot reach IIT) | G1, then `validate internal`. |
| C-5 | Image vulnerability scan; local `gitleaks` | no scanner binary in the sandbox | CI runs `gitleaks` and `pip-audit`; add an image scanner to CI. |
| C-6 | GitHub Actions run of the new `production-image` job | the run cannot be started from here | Read the PR checks. The same shell steps were run locally and passed. |

## D. Defects and limitations found or left (none hidden)

| # | Item | Severity | Status |
|---|---|---|---|
| D-1 | `retention_gc` and `integrity_check` have no handler (`cii/app_services/jobs.py`). | **High** (launch blocker) | see B-2; not implemented |
| D-2 | `cii.worker_heartbeat` (sealed schema) is never written; worker readiness is a **file** heartbeat visible only inside the worker container. | Medium | file heartbeat implemented and tested; DB heartbeat is a follow-up (it would let `validate internal` report worker readiness from the web container) |
| D-3 | Rollback of a live database is a **restore from backup**: `0016` is forward-only and the down scripts of `0014`, `0015` and `0017` are development-only. | Medium | documented in `ROLLBACK_PROCEDURE.md`; an earlier draft of this phase's text said otherwise and was corrected after reading the revisions |
| D-4 | Image is about 740 MB. | Low | the locked stack; not changed |
| D-5 | UI has no script/style CSP; a bare 500 from Starlette's outermost handler lacks the headers (no page content). | Low | documented; B-8 |
| D-6 | Deep-linked first loads (for example `/explorer`) log two 404s from Streamlit's base-path probing. | Cosmetic | pre-existing: identical with plain `streamlit run` |
| D-7 | Streamlit 1.66's start-up request to `checkip.amazonaws.com` (public IP lookup) | Medium (unexpected egress) | **fixed**: the launcher disables it; a test fails if it returns |
| D-8 | The UI emitted no security headers | Medium | **fixed** at the launcher; verified in a real browser; see D-5 for the remainder |
| D-9 | All visitors would share one API rate-limit bucket (the API sees only the UI) | High for a public service | **fixed**: visitor address forwarding plus a validator probe; needs the one measured setting (`CII_UI_TRUSTED_PROXY_HOPS`) at G6 |
| D-10 | The first draft of the start-up guard and the entrypoint disagreed about the API's trusted-hop default (a false blocking error in production), found by running the real container. | Medium | **fixed** in the guard and entrypoint with regression tests |
| D-11 | The compose validation stack authenticates PostgreSQL with `trust` inside its private network and a throwaway CA. | Low | local only; the file says so |
| D-12 | `CII_UI_TRUSTED_PROXY_HOPS` defaults to `0` in the manifest, so the guard warns `visitor_address_unknown` until G6. | Medium | intended: wrong over-trust is worse than a shared limit |
| D-13 | The Dockerfile base-image digest and `uv` pin will age. | Low | update with the lock file; CI builds the image on every PR |
| D-14 | The first full-suite "baseline" run reported one failure (`test_every_top_level_module_has_a_layer`); it was caused by the new `cii.deploy` package appearing during the run and was fixed by placing the package in the architecture layers deliberately. | n/a | resolved; recorded in the test evidence |

## E. Follow-up work this phase depends on (for the next phase)

1. G0 to G8 of `DEPLOYMENT_GUIDE.md`, in order.
2. Backend: `retention_gc` handler, `integrity_check` handler, DB worker heartbeat.
3. CI: an image vulnerability scan.
4. Final system testing (the report's §19) can run against the first deployment once the owner decisions above are made.
