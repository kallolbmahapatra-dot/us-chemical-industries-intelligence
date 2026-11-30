# Execution report R2 — zero-cost Render launch assessment and PR #25 monitoring

**Date:** 2026-11-26 (second execution) · **Branch:** `claude/awesome-bell-hchifv` · **PR:** [kallolbmahapatra-dot/us-chemical-industries-intelligence#25](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/25) (draft, base `deployment/production-hosting-20261125` @ `8faa52e`, unchanged) · **Starting head:** `c4e9fc915f745c114c7a305968c1551ddd68a258`. This report adds to the earlier reports in this folder; none of them was edited.

**Owner decisions applied (binding):** hosting platform **Render**; launch target **real application with real SEC filings and research**; budget **free only ($0 recurring, $0 one-time)**.

## 1. Executive summary and final decision

| Question | Answer (evidence below) |
|---|---|
| 1. Is the application genuinely real-data capable? | The code path exists end to end, but it has **never run on real data**: SEC egress, IIT, Qdrant and Supabase access are not authorized or provisioned. Status: IMPLEMENTED, TESTED_SYNTHETIC. |
| 2. Does the full RAG pipeline work with real SEC filings? | **Unknown — BLOCKED.** No real filing has been fetched, chunked, embedded or indexed. |
| 3. Does the agent produce relevant, traceable citations? | Traceable: yes on synthetic data (V1–V8, LIN-01). **Relevant: not verified**, and a known gap exists (the validator checks that a quote exists, not that it answers the question; §7). |
| 4. Are LangGraph and LangChain usage accurately documented? | Yes (`RAG_AND_LANGCHAIN_LANGGRAPH.md` §4, unchanged and re-checked): LangGraph is the orchestration runtime; `langchain-core` is a dependency of LangGraph only; no LangChain runtime component is used. |
| 5. Are M6, M7 and M8 accepted? | **No.** All three are IMPLEMENTED; acceptance is BLOCKED. |
| 6. Is a Render free-tier deployment technically feasible? | **FREE_REAL_DEPLOYMENT_FEASIBLE_WITH_LIMITATIONS** — for the web tier, conditional on PD-11 (retention without a worker), PD-13 (free-tier pausing) and measured storage fit (§3). |
| 7. Is every required dependency available at $0? | Render web, Supabase and Qdrant have free tiers with material limits; Render workers and cron jobs have **no** free tier; IIT's cost and reachability are **unconfirmed**; SEC is free but not authorized (§4). |
| 8. Is the application accessible over HTTPS? | **No. Nothing is deployed.** No Render account, service or URL exists in this environment. |
| 9. Can a user complete a real SEC research journey? | **No.** BLOCKED by the authorizations in §8. |
| 10. What remains? | §8 (owner decisions) and §4 (external dependencies). |

**Final decision: `REAL_LAUNCH_BLOCKED_BY_OWNER_APPROVAL`.** The first gates are owner authorizations: SEC egress with the real contact, provisioning of Supabase and Qdrant, D06/Qdrant spec approval, D-24 and PD-11. Behind them sit external dependencies (IIT reachability from Render, provider credentials, golds and graders) and free-tier limitations (no free worker or cron, inactivity pausing, capacity). No demo was deployed or presented as a launch.

## 2. Monitoring cycle (PR #25)

| Item | Result |
|---|---|
| PR state | open, **draft**, not merged, mergeable `clean`; base unchanged at `8faa52e` |
| Head at start | `c4e9fc9`; local and remote identical; working tree clean |
| CI at start | run 95 (push) and run 96 (pull_request) on `c4e9fc9`: all five jobs passed |
| Reviews, inline threads, comments | none |
| Subscription | PR activity subscribed; CI, reviews and comments arrive as events |
| Changes this cycle | §5 |

## 3. Render free-tier feasibility (official documentation, read 2026-11-26)

Read from render.com (`/docs/free`, `/pricing`, `/docs/blueprint-spec`, `/docs/cronjobs`, `/docs/background-workers`, `/docs/docker`) after this repository's environment was given read access to `render.com`, `supabase.com` and `qdrant.tech`.

### 3.1 What Render offers for free

| Fact (quoted or paraphrased from the official pages) | Consequence for CII |
|---|---|
| Free instances exist only for web services, Render Postgres and Key Value; "Other service types don't support Free instances" | **No free background worker and no free cron job.** Retention and ingestion cannot run in a Render worker or cron at $0 |
| Free web plan id `free`: 0.1 CPU, 512 MB RAM; paid `0.5c-512mb` is US$7/month | `deploy/render.yaml` now uses `plan: free`; `starter` was not a current plan id |
| Spins down after 15 minutes without inbound traffic; about one minute to spin up | Cold starts; plus the app's own start (measured below) |
| Ephemeral filesystem, lost on redeploy, restart **and spin-down**; no persistent disks on free | No durable local state allowed (§3.3) |
| 750 free instance hours per workspace per month; services suspended when exhausted | One always-awake service uses ~720–744 h: fits, with no room for a second free service |
| Outbound bandwidth beyond the included amount is billed when a payment method exists, else services are suspended | **Do not add a payment method** if the $0 decision must be enforced by the platform |
| A free web service "that initiates an uncommonly high volume of traffic" (external databases, APIs, object storage) may be suspended | Risk during ingestion and index builds, which are traffic-heavy |
| "Render might restart a Free web service at any time"; single instance only; no SSH, no one-off jobs | Matches CII's single-instance design; operator tasks (migrations) cannot run on Render free |
| "Do not use them for production applications" | Render's own guidance; recorded as a limitation, not hidden |
| Free Render Postgres: 1 GB, **expires 30 days after creation**, no backups | **Not usable** as CII's database; Supabase remains the database |
| Docker deploys from a Dockerfile are supported; environment variables become build arguments, so no secret may be referenced as a build argument | The production Dockerfile references no secret build argument (only `PYTHON_IMAGE`, `VCS_REF`) |
| Blueprint: `autoDeploy` is deprecated, replaced by `autoDeployTrigger` (`off`); `generateValue` creates a base64 256-bit value | Blueprint updated; the generated session key (44 characters) passes the ≥ 32-character check |

### 3.2 Measured: the production web container under free limits

Local run on this machine (`docker run --memory=512m --memory-swap=512m --cpus=0.1`, staging, no providers configured; image revision `6ef682d`, the latest image buildable here because `deb.debian.org` is blocked in this environment; later commits changed only UI code, tests and documents):

| Measurement | Result |
|---|---|
| Container start to healthy (`cii.deploy.healthcheck web`) | **99 s** at 0.1 CPU |
| Memory when idle and healthy | **226 MiB** of 512 MiB |
| First landing-page render in Chromium | **22 s** |
| Memory after two full page renders | **321 MiB** of 512 MiB; no OOM kill |
| Not measured | Memory and latency of a research question (needs IIT, Qdrant and a corpus) |

A visitor arriving after 15 idle minutes therefore waits about **2.5–3 minutes** (Render spin-up plus app start plus first render). The memory headroom (~190 MiB) for concurrent research sessions is unknown until a real question can be run.

### 3.3 Where state lives, and whether it survives the free lifecycle

| State | Held in | Survives spin-down/restart? | Safe on free tier? |
|---|---|---|---|
| Catalogue, registry, sections/chunks metadata, facts, calculations, jobs, events, sessions, query runs, evaluation records | PostgreSQL (Supabase) | yes | yes, but Supabase free has **no backups**: evaluation records, golds, decisions are irreplaceable → manual `pg_dump` exports needed (B-6) |
| Original filings, normalized text, chunk sets, manifests | Object storage (Supabase Storage) | yes | yes (originals are re-downloadable from SEC; derived artifacts rebuildable) |
| Vectors and BM25 payloads | Qdrant Cloud | yes, while the cluster is active | rebuildable from storage + embeddings; **deleted after 4 weeks of suspension** (§4) |
| SEC staging and response cache (`CII_WORK_DIR`), runtime certificate files, worker heartbeat file | local filesystem | **no** | yes: all disposable or recreated at start |
| Rate-limit buckets, query-embedding cache, IIT single-request queue, Streamlit session state | process memory | **no** | acceptable: limits reset on restart (a restart only happens when idle or on Render's initiative); visitors get a new session |
| Job queue and worker liveness | PostgreSQL | yes | yes, but **no worker process exists on Render free** |

No irreplaceable data is stored on ephemeral storage by design.

### 3.4 Classification

**`FREE_REAL_DEPLOYMENT_FEASIBLE_WITH_LIMITATIONS`** for the web tier, subject to:

1. **PD-11** — how retention (and any ingestion) runs without a Render worker or cron job.
2. **PD-13** — Supabase (paused after 1 week of inactivity) and Qdrant (suspended after 1 week unused, deleted after 4 weeks) need regular activity, or an accepted manual reactivation procedure.
3. Corpus storage must fit Supabase's free 1 GB storage / 500 MB database. Estimate below; it must be **measured** at M5.
4. Render's official guidance not to use free instances for production, cold starts of ~2.5–3 minutes, and the service-initiated-traffic suspension risk during ingestion.

## 4. Dependency and zero-cost matrix

| Service | Free option (official, 2026-11-26) | Connectivity verified | Operationally sufficient | Owner approval | Result |
|---|---|---|---|---|---|
| Render web service | yes: `free` (0.1 CPU, 512 MB, sleeps after 15 min, ephemeral disk, 750 h/month) | no (no account here) | with limitations (§3) | account creation and apply | FEASIBLE_WITH_LIMITATIONS |
| Render background worker / cron | **no free plan** | — | — | — | BLOCKED at $0 (→ PD-11) |
| Render Postgres (free) | 1 GB, expires after 30 days, no backups | — | **no** | — | NOT SUITABLE (Supabase is used) |
| Supabase (Free plan) | $0: 500 MB database, 500 MB RAM shared CPU, 1 GB file storage, 50 MB max file, 5 GB egress, 2 active projects, **paused after 1 week of inactivity**, no automatic backups | no | probably for a ~500-document serving corpus (estimate); no backups; pausing risk | A-3 provision, A-4 migrations (backup + rehearsal) | FEASIBLE_WITH_LIMITATIONS (unverified) |
| Qdrant Cloud (Free tier) | $0: single node, 0.5 vCPU, 1 GB RAM, 4 GB disk (~1 M 768-d vectors), manual snapshots only, **suspended after 1 week unused, deleted after 4 weeks** | no | probably for the serving index (estimate); M6 experiment indexes may not fit together | AMB08-D08 spec, D06, D-15 capacity check, write authorization | FEASIBLE_WITH_LIMITATIONS (unverified) |
| IIT chat (port 1034) and embeddings (port 1035) | institutional service; **cost not confirmed** | no; Render outbound to 1034/1035 is not blocked by Render (only 25/465/587 on free), but IIT may require an allow-list (B-1) | unknown (context window, quotas) | keys, CAs, B-1 answer | BLOCKED (external) |
| SEC EDGAR | free public service; fair-access policy (CII limits itself to 5 req/s) | no (egress not authorized) | yes, within fair access | A-5: authorize egress with the real contact | BLOCKED (owner) |
| GitHub Actions (CI) | private repository: included minutes only | yes (CI runs) | each push to the PR runs CI twice (push + pull_request), about 25–35 runner-minutes per push | keep the account's Actions spending limit at $0 | OK, with a minutes-quota risk |
| Domain | none needed (`onrender.com` subdomain with managed TLS) | — | yes | none | OK |

Storage estimate (assumptions, not measurements): ~500 documents × ~0.3 MB gzip original + ~0.3 MB derived (normalized text, three chunk sets) ≈ 0.3 GB, plus Company Facts and submissions snapshots for ~100 issuers ≈ 0.1–0.3 GB → **~0.4–0.6 GB of the 1 GB** storage. Database: chunk text lives in object storage; ~1 KB per chunk row with indexes; ~250 rows per document for one chunker → ~125 MB for the serving chunker, roughly 3× during M6 experiments with three chunkers. Qdrant: ~190 k 384-d dense vectors for the serving index ≈ 0.3 GB of vectors plus payloads. All three must be measured during M5/M6 before relying on the free tiers.

## 5. Changes made in this cycle

| Change | Why | Test |
|---|---|---|
| `deploy/render.yaml`: `plan: free`; header rewritten from the official documentation; `autoDeploy: false` → `autoDeployTrigger: "off"` (deprecated key); worker and cron blocks marked "not available under the $0 decision", their plan ids corrected to the current paid id | Owner decision ($0); `starter` is not a current plan id; deprecated key | `tests/unit/deploy/test_deployment_artifacts.py`: new `test_the_manifest_uses_only_the_free_plan`; the existing deploy-trigger test now checks `autoDeployTrigger == "off"` and that the deprecated key is absent (same intent: never auto-deploy) |
| This report | Required evidence | — |

Local verification after the change (Python 3.12, disposable PostgreSQL 16, warnings as errors): `CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54329/postgres uv run --locked python -W error -m pytest -W error -q -p no:cacheprovider` → **5,985 passed**, 0 failed, 0 skipped; `ruff check cii app tests tools api_contract` clean; `mypy cii` clean (253 files). CI on the pushed commit: see the PR checks (this report is committed together with the change, so the run is recorded in the next monitoring report).

No owner decision was changed. D-24 is unchanged (open). No external service was contacted apart from reading the three providers' public documentation and pricing pages.

## 6. Real-data end-to-end acceptance test

**Status: BLOCKED** — SEC egress, IIT, Qdrant and Supabase are not authorized or provisioned. It was **not simulated**.

Protocol to execute once authorized (each step's evidence is recorded in a new dated evidence file):

1. Choose one approved issuer (a US chemical-industry registrant from the catalogue) and one recent 10-K.
2. Discovery and availability: record the CIK, accession number, filing date, form, archive CIK verification, and `sec_request_log` rows.
3. Retrieval: SHA-256 of the primary document; storage key; `integrity_check` result.
4. Normalization, sectioning, chunking: section codes, chunk counts per chunker, `text_sha256` values.
5. Dense units and embeddings: tokenizer SHA-256, approved budget, unit counts, embedding model id and dimension (384).
6. Indexing in a **disposable** authorized collection: point counts, schema read-back, `verify` readiness.
7. Retrieval for a fixed question: dense, BM25 and hybrid rankings with RRF scores.
8. Evidence pack, agent run (query run id, steps, tool calls), critic report.
9. A financial question: `calculate_metric` result, inputs, accession and concept lineage (LIN-02).
10. Citations: V1–V8 statuses, SEC URLs opened manually, quote verified in the filing, and a **human relevance judgement** of each cited sentence.
11. The final answer as the user sees it, with the browser journey of §15 of the brief.

## 7. M6 / M7 / M8 status (unchanged in substance)

| Milestone | Status | Blocking evidence |
|---|---|---|
| M6 | IMPLEMENTED, TESTED_SYNTHETIC; acceptance BLOCKED | frozen corpus, bindings, golds, IIT embeddings, Qdrant, D06 tokenizer/budget/layout, AMB08-D08, D-15 |
| M7 | IMPLEMENTED, TESTED_SYNTHETIC; acceptance BLOCKED | D-19/D-20/D-21/D-36; real-filing financial golds; real LIN-02 |
| M8 | IMPLEMENTED, TESTED_SYNTHETIC; acceptance BLOCKED | M6/M7; agent freeze; 80-case evaluation; 220-case suite (separate); **answer relevance (PD-12)** |

**Answer relevance (M8).** The browser journey showed answers labelled "Answered / Excerpt verified" for quotes that do not address the question. The cause is in the sealed citation rules: H §8.2 V8 measures overlap between the *answer sentence* and the *cited text*, never between the *question* and the answer. Adding a rule changes the sealed validator, so it was **not** patched in. Proposal PD-12 (§8): add a question–answer relevance check (content-term coverage of the question by the cited sentence and quote, the same measure as the H §6 retrieval relevance rule), mark low-relevance citations `weak_support` with a warning, and calibrate the threshold on the 16 dev cases during M8 tuning. Human R-FACT grading (D-25) remains the acceptance measure.

## 8. Decisions required from the owner

| ID | Current state | Why it blocks | Decision needed | Options and consequences | Safe work without it? |
|---|---|---|---|---|---|
| **A-5 SEC egress** | not authorized | no real filing can be fetched | authorize egress for a small issuer set, with the monitored contact e-mail | yes → controlled ingestion can start (in a local or CI-free operator run, since Render free has no worker); no → no real data | yes, engineering only |
| **PD-11 (new) retention and ingestion at $0** | no mechanism can run on Render free | retention (G8) and ingestion need a process Render free does not provide | choose one | (a) Supabase `pg_cron` running a reviewed SQL retention function — $0, runs while the project is active, deviates from the sealed "retention_gc in the worker" design (option B of `DATA_RETENTION_AND_LOGGING.md`); (b) a short-lived maintenance child in the web container with the `cii_worker` database credentials — $0, only while awake, weakens least privilege (worker credentials in the public service) and costs memory (~321 of 512 MiB already used); (c) a scheduled GitHub Actions workflow running `worker --once` — $0 within Actions minutes, needs worker database credentials as GitHub secrets; (d) an operator runs `worker --once` locally on a schedule — $0, manual | yes: the handlers exist; wiring waits for the choice |
| **D-24** | open, no default | visitor records are not deleted | approve a period | 30 days (sealed proposal) | yes |
| **PD-13 (new) free-tier pausing** | — | Supabase pauses after 1 week of inactivity; Qdrant suspends after 1 week and deletes after 4 weeks | accept manual reactivation, or approve a $0 keep-alive (e.g. a scheduled GitHub Actions request) | manual: risk of a deleted index (rebuildable, but needs IIT embeddings again); keep-alive: another scheduler with access to the app URL only | yes |
| **PD-12 (new) answer relevance** | sealed V1–V8 have no question-relevance rule | M8 acceptance | approve adding the check described in §7 | approve → implement and calibrate on dev cases; reject → rely on human grading only | design only |
| B-1 IIT | unanswered | chat and embeddings | ask whether Render egress addresses must be allow-listed; confirm there is no cost | — | no |
| A-3 / A-4 Supabase | not provisioned | persistence | create a free project, roles, private bucket; approve migrations after backup and rehearsal | free plan has no backups: approve manual dump exports | yes |
| D06, AMB08-D08, D-15 | open | no index can be built | tokenizer artifact + SHA-256, token budget, layout; approve spec v2.0.0; run capacity check on the free cluster | — | no |
| D-35 | open (backend 5, contract 12/50) | consistency | choose the cap | the live UI already uses the backend's 5 | yes |
| PD-01 | open | UI shows "1 question per minute" for a 20/hour limit | approve contract 1.2.0 `queries_per_hour` | — | yes |
| PD-05 | open | public full SHA-256 vs J §8 admin-only | contract amendment or errata | — | yes |
| B-3 | unknown | advisory accuracy (G8) | obtain Render, Supabase, Qdrant, IIT logging/retention terms | — | yes |
| B-7 | open | public abuse control | accept in-process limits only (Render free offers no configurable edge rate limit), or add a free CDN in front | — | yes |
| Payment method | — | Render bills bandwidth overage only when a payment method exists | keep **no** payment method on the Render workspace, so limits suspend instead of billing | — | — |

## 9. Exact next actions

1. Owner: answer A-5, PD-11, D-24 and PD-13; send B-1 to IIT; create the free Supabase project and the free Qdrant cluster (no payment method), or authorize provisioning.
2. Engineering (after PD-11): wire the chosen retention mechanism, with tests.
3. Operator (after A-5 and provisioning): run the §6 protocol on one filing locally, then measure storage and Qdrant usage against the free limits.
4. Owner (after measurements): approve D06 and Qdrant v2.0.0; then build the serving index over the frozen corpus.
5. Only then: create the Render free web service from `deploy/render.yaml`, enter secrets in the dashboard, and verify the deployed HTTPS URL with the real-data journey.
