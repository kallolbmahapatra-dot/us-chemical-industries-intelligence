# Deployment guide

Status: **instructions for the owner. Nothing in this guide has been executed against any live service.** No account,
resource, bucket, migration, DNS record or domain has been created or changed by the project's tooling. Every step that
spends money, creates infrastructure or changes live data is a **gate** that needs the owner's explicit approval.

Read `PLATFORM_SELECTION.md` first (what is unverified), then `DEPLOYMENT_ARCHITECTURE.md`.

## 0. Overview of the gates

| Gate | What | Who | Spends / changes live state? |
|---|---|---|---|
| **G0** | Approve platform, plan and recurring cost; confirm the prices on the official pages | Owner | approval only |
| **G1** | Establish that the IIT servers accept connections from the hosting platform | Owner + IIT coordinator, then operator | no |
| **G2** | Provision Supabase: roles, private bucket, CA, connection strings | Owner | **yes** (creates resources) |
| **G3** | Review and apply the database migrations | Owner approves, operator runs | **yes** (alters the database) |
| **G4** | Enter secrets in the platform's secret manager | Owner / operator | platform account |
| **G5** | First deployment on the platform's temporary HTTPS address | Operator | **yes** (paid service) |
| **G6** | Measure and set the visitor-address depth | Operator | no |
| **G7** | Validate the deployment | Operator | read-only |
| **G8** | Public-launch conditions (advisory, retention, provider terms) | Owner | no |

Do the gates in order. A failed gate stops the sequence.

## 1. Validate the production image locally first (no cost, no live service)

Requires Docker with Compose. Nothing here contacts a provider.

```bash
docker build -f docker/Dockerfile.production -t cii:production .
export CII_SESSION_HMAC_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker compose -f compose.production.yaml up -d --no-build
docker compose -f compose.production.yaml ps
```

Wait until `web` and `worker` are `healthy`, then:

```bash
docker compose -f compose.production.yaml exec web python -m cii.deploy.validate internal
python -m cii.deploy.validate public --url http://127.0.0.1:8501   # https checks fail here by design: it is plain http
docker compose -f compose.production.yaml down -v
```

Expected: `database` passes over verified TLS, `object_store` passes, providers that are not configured are `skip`, the UI
checks pass. Open `http://127.0.0.1:8501` in a browser to see the application.

Behind a TLS-intercepting proxy (this is how it was built in the project's sandbox), add
`--network host --secret id=build_ca,src=<proxy-ca.pem> --build-arg HTTPS_PROXY=...` to `docker build`; the CA is used at
build time only and is not kept in the image.

## 2. G0: approvals

The owner approves, in writing (a comment on the pull request is enough):

1. The platform and plan, after checking the prices and limits on the official pages (`PLATFORM_SELECTION.md` section 5).
2. The recurring cost.
3. That the operator may create the account and the service (and which email owns it).
4. Whether Supabase and Qdrant stay on their free plans (check each plan's inactivity pause and storage limits first).

## 3. G1: IIT reachability

The IIT servers are addressed by IP on ports 1034 (chat) and 1035 (embeddings) with private certificate authorities. The
build sandbox could not reach them (its proxy carries only port 443), so reachability from **any** cloud host is untested.

1. **Before spending:** ask the IIT coordinator whether the chat and embedding servers accept connections from public
   cloud addresses, or only from an allow-list, and if so which source addresses they would allow.
2. **After G5, before launch:** from the platform's shell run the read-only check (it sends `GET /models`, no question,
   no quota beyond one listing):

```bash
python -m cii.live_checks iit-models
```

   Interpret: `pass` means the chat service is reachable and the model is listed. A connection error means the platform's
   network cannot reach it; do not launch; use the contingency in `PLATFORM_SELECTION.md` section 3 (a static egress
   address) or ask IIT to allow the platform's addresses.
3. The embedding service has no read-only endpoint; its single synthetic request is opt-in:
   `python -m cii.live_checks iit-embeddings --allow-iit-embedding-quota` (one request, no filing data).

## 4. G2: Supabase

All of this is done by the owner in the Supabase dashboard. **Do not** run any of it from the application's tooling.

**Database roles.** The schema's own header says roles are created by the owner once per environment, with passwords kept
out of Git. Create four login roles with strong generated passwords stored only in the secret manager:

| Role | Used by | Privileges (set by migration 0013) |
|---|---|---|
| `cii_migrator` | migration runs only | owns the schema objects |
| `cii_app` | `cii-web` | read; insert and update only on session/query tables |
| `cii_worker` | `cii-worker` | read/write on pipeline tables |
| `cii_eval` | evaluation runs | read, plus evaluation inserts |

```sql
-- Run in the Supabase SQL editor as an administrator. Replace each <generated password>; never paste a real one into Git.
CREATE ROLE cii_migrator LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS PASSWORD '<generated password>';
CREATE ROLE cii_worker   LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS PASSWORD '<generated password>';
CREATE ROLE cii_app      LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS PASSWORD '<generated password>';
CREATE ROLE cii_eval     LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS PASSWORD '<generated password>';
GRANT CREATE ON DATABASE postgres TO cii_migrator;
GRANT CONNECT ON DATABASE postgres TO cii_migrator, cii_worker, cii_app, cii_eval;
```

Do **not** copy the local bootstrap's `REVOKE ALL ON DATABASE ... FROM PUBLIC`: it is correct for a private local database,
but Supabase's shared `postgres` database may be relied on by Supabase's own roles (confirm in its documentation).

**Data API.** The schema comment says `cii` is "not exposed through the Supabase Data API". Confirm that `cii` is **not**
in the project's exposed schemas (API settings). Row-level security is enabled on every table by the migrations as a second
layer. Nothing in CII uses the Supabase client libraries or the anon/service keys, and those keys must never be given to the
application.

**Connection.** Use the **session pooler** (port 5432), not the transaction pooler (port 6543), and not a direct connection
unless the platform can reach IPv6 (confirm in Supabase's connection panel). The user name carries the project reference
(for the pooler, `cii_app.<project-ref>`); the dashboard shows the exact string. The URL has no query parameters: CII sets
`sslmode=verify-full` itself.

**Certificate.** Download the project's SSL certificate (Database settings) and enter its PEM text as
`CII_DATABASE_SSL_ROOT_CERT_PEM`. Do not commit it.

**Storage.** Create one **private** bucket (public off). The application never creates buckets and never makes a public or
presigned URL. In Storage settings create S3 credentials and note the endpoint (`https://<project-ref>.supabase.co/storage/v1/s3`)
and region. Supabase S3 credentials are project-wide (confirm), so use a dedicated project for CII and keep the credentials
only in the secret manager. Check the plan's **maximum object size** against the largest filings before relying on the free
plan.

## 5. G3: migrations

Migrations alter the live database and are **owner-authorised, operator-run, once**. The application never migrates by
itself, and the deployment does not run them.

**Review procedure (before approval):**

1. `db/migrations/sql/0001` to `0014` are byte-identical copies of the sealed v0.9.3 DDL (a test compares the bytes);
   review only `0015_backend_runtime_additions`, `0016_reference_location_codes_us`, `0017_read_model_view_privileges`,
   `0018_reference_location_codes_foreign` (reference data only: 253 SEC EDGAR Canadian-province and country codes inserted
   with `ON CONFLICT (code) DO NOTHING`; no existing row changes) and `0019_visitor_retention_protection` (one
   `SECURITY DEFINER` function executable by `cii_worker` only, which the ADR-0020 visitor-history retention job needs; no
   table, row or privilege on a table changes; `DATA_RETENTION_AND_LOGGING.md` section 5).
2. Note that `0016` and `0018` are forward-only and the down scripts of `0014`, `0015`, `0017` and `0019` are development-only: on a live database the
   rollback is a **restore from backup** (`ROLLBACK_PROCEDURE.md` section 4), so a tested backup is a precondition of the run.
3. Run the migrations against a **disposable** Supabase project or the local stack first (the local stack in section 1 applies
   them to head `0019`; `0018` is applied in production, `0019` only to local and CI disposable databases and needs its
   own approval).
4. Take a backup first (`BACKUP_AND_RECOVERY.md`).

**Run (after approval):**

```bash
docker run --rm \
  -e CII_MIGRATION_DATABASE_URL='<cii_migrator session-pooler URL>' \
  -e CII_MIGRATION_CONFIRM_DATABASE='postgres' \
  -e CII_DATABASE_SSL_ROOT_CERT_PEM="$(cat supabase-ca.pem)" \
  cii:production alembic upgrade head
```

`CII_MIGRATION_CONFIRM_DATABASE` must equal the database name in the URL, or nothing runs. The URL is never printed. Unset
both variables afterwards. Check with `alembic current`.

**Supabase specifics (found on the first live run, 2026-11-27/28):**

* On Supabase `postgres` is not a superuser; creating the CII roles gives it ADMIN membership in each of them (PostgreSQL
  16+). The v0.9.3 precondition of `0014` rejected *any* membership of a CII role and failed; the whole chain runs in one
  transaction, so `0001`-`0013` rolled back with it and the database had no `cii` schema at all. The v0.9.4 `0014` rejects
  only a CII role inheriting another CII role (directly or transitively).
* The application's statement timeout is now also applied with `SET` on every connection: the session pooler accepts but
  does not forward the `options` startup parameter.
* The production database was migrated to `0017` as `cii_migrator` through the Supabase SQL API (`SET ROLE cii_migrator`,
  the same SQL files, and the `cii_meta.alembic_version` row Alembic writes), so later `alembic upgrade` runs continue from
  `0017`. The `cii_app`, `cii_worker` and `cii_migrator` passwords must match the URLs configured on the service.
* `0018` (PR #31) had to be applied, with the procedure above, before the census bootstrap: without it
  foreign-incorporated issuers are reported as "domicile not determined" instead of foreign. It has since been applied:
  the read-only production audit of 2026-12-01 records schema revision 0018
  (`docs/verification/resource_hardening_20261201/RESOURCE_HARDENING_BASELINE.md`).
* `0019` has **not** been applied to production. It needs its own approval, backup and rehearsal, and the
  visitor-history retention job cannot run without it (`DATA_RETENTION_AND_LOGGING.md` section 5).

### Loading the corpus (the `bootstrap` role)

A fresh database has no issuers, and research chat needs a serving retrieval index. `cii.cli.bootstrap` runs the whole
pipeline once: the nominated issuers of `config/issuer_nominations.v1.csv`, discovery (the seed list
`config/discovery_seed_issuers.v1.yaml`, or SEC's whole census with `CII_BOOTSTRAP_CENSUS=true`; the eligibility rules
`config/eligibility_rules.v1.2.yaml` still apply), the reviewed classifications in `config/classification_reviews.v1.csv`,
availability with Company Facts, ingestion of the latest 10-K of every publishable issuer, then the serving index
(create, build, verify, activate). It is idempotent and resumable.

The seed list loads 18 issuers (plus the nominated ones). **The full universe (107 eligible issuers, 101 distinct
companies) needs the census:** `CII_BOOTSTRAP_CENSUS=true`. The census stages SEC's `submissions.zip`
(1,578,485,771 bytes on 2026-11-28) on local disk and scans it in bounded memory; it refuses to start when the staging
directory has less than 2 GB free (`BULK_MIN_FREE_BYTES`) instead of failing part-way, and a failed census stops the
stage before any availability or ingestion work. Measured locally on 2026-11-30 against a restored copy of production
(`docs/verification/capstone_20261130/FREE_TIER_CAPACITY_REPORT.md`): about 14 minutes for discovery, availability and
ingestion, a peak of about 330 MB resident memory for the corpus stage, and the database growth that sets the
free-tier settings below. The Free instance has 0.1 CPU, so expect several times longer there.

**Free-tier storage settings (required on the Supabase Free plan):** `CII_INGEST_CHUNKERS=c2_section_recursive_v1` and
`CII_DISCOVERY_TRACK_INACTIVE_FILINGS=false`. Without them the census grows the database past the 500 MB quota.

**Stages (ADR-0019 §3).** The `bootstrap` role runs exactly one stage per deploy, chosen by the required
`CII_BOOTSTRAP_STAGE`, so each result is inspected before the next write:

| Stage | What it does | Writes |
|---|---|---|
| `preflight` | provider checks (PostgreSQL, IIT models, one chat completion, one embedding), the container's own limits (cgroup memory and CPU, free temp disk) and the Qdrant collection inventory | none |
| `corpus` | nominations, census or seed discovery, classification reviews, availability with Company Facts, ingestion of the latest 10-K of each publishable issuer, eligibility | database, `cii-artifacts`, SEC requests |
| `index` | create (if missing), build and verify `CII_BOOTSTRAP_INDEX_ID` (default `c2_v1_e2`) over the ingested filings | `cii_prod_c2_v1_e2` and its database rows; **serving index unchanged** |
| `probe` | read-only retrieval check of the new index and of the serving index with the committed probe queries (expected chunks are citations verified on sec.gov; issuer correctness) | none |
| `activate` | re-verify, check the manifest's dense generation against this deployment, activate the index named by `CII_BOOTSTRAP_ACTIVATE_INDEX`, then one research smoke question | serving-index switch; the previous index is kept |
| `smoke` | the research smoke question only | a query run |

Procedure on the Free instance (the role runs alone; the web role already uses most of the 512 MB):

1. Take and verify a logical backup first (`tools/supabase_logical_backup.py export` then `verify-restore`): the Free plan
   has no managed backups or PITR.
2. Set the D06 values, the free-tier settings, the three live gates and `CII_WORKER_DATABASE_URL` (see
   `deploy/render.yaml`) through the per-key env-var API (`PUT /v1/services/{id}/env-vars/{key}`, never the collection
   `PUT`, which replaces every variable). Set `CII_CONTAINER_ROLE=bootstrap` and `CII_BOOTSTRAP_STAGE=preflight`, deploy,
   and read `https://<service>/bootstrap/status` (JSON). The site shows "CII is loading SEC data" meanwhile.
3. Repeat with `corpus` (and `CII_BOOTSTRAP_CENSUS=true`), then `index`, inspecting the status page and the database
   (read-only SQL) after each. Then `activate` with `CII_BOOTSTRAP_ACTIVATE_INDEX=c2_v1_e2`.
4. Delete `CII_CONTAINER_ROLE`, `CII_BOOTSTRAP_STAGE`, `CII_BOOTSTRAP_CENSUS` and `CII_BOOTSTRAP_ACTIVATE_INDEX`, and
   deploy the web role. Render spins a Free service down after 15 minutes without inbound traffic; the operator's own
   reading of the status page during a stage is inbound traffic. No external keep-alive monitor is configured.

Rollback: before `activate`, nothing serves from the new index. After it, re-activating the previous index is a
database operation (the old collection is never deleted); a full return to the pre-load state is a restore of the
logical backup.

Optional: `CII_BOOTSTRAP_FORMS=10-K,10-Q`, `CII_BOOTSTRAP_PER_FORM`, `CII_BOOTSTRAP_MAX_ISSUERS`. To add an issuer whose
SEC SIC is inside the discovery scope, add its evidence-backed row to the review CSV; for one outside every discovery
SIC, add it to the nominations file as well (a nomination only makes it a candidate). Then run the role again.

## 6. G4: secrets

Follow the checklist in `SECURITY_CHECKLIST.md` section 2. In short: every secret and certificate goes **only** into the
platform's secret manager (variables marked `sync: false` in `deploy/render.yaml` prompt for them); never into Git, a chat,
an issue, a log or an image. Chat and embedding credentials and certificates are **separate** entries.

## 7. G5: first deployment (Render, if approved)

1. Render dashboard, **New Blueprint Instance**, connect the GitHub repository, choose the branch the owner approves for
   release. The dashboard validates `deploy/render.yaml` and shows errors before creating anything. (The file was written
   without access to Render's documentation; fix any complaint it raises.)
2. Review the plan and region it shows, confirm the cost, then create. Render prompts for each `sync: false` variable;
   paste each from the secret manager.
3. Wait for the first deploy. The platform's health check is `/_stcore/health`. The service is then on the platform's
   **temporary HTTPS address** (`https://<service>.onrender.com`): this is the release address until a domain exists.
4. Auto-deploy is off: later releases are triggered deliberately (`ROLLBACK_PROCEDURE.md`).
5. The expected state after the first deploy is **degraded but safe**: the site loads, the status page reports research chat
   and retrieval unavailable until the owner decisions (D06 layout and budget, context window, Qdrant collection) are made.

## 8. G6: visitor address (rate limiting per visitor)

The UI server calls the API for every visitor, so without help the API sees one client. `CII_UI_TRUSTED_PROXY_HOPS` tells the
UI how many proxies the platform puts in front of it, so it can forward each visitor's own address. The value depends on the
platform and on anything placed in front of it (for example a CDN), so measure it:

1. Set `CII_UI_DIAGNOSE_FORWARDED_FOR=true` and restart.
2. From an ordinary browser, with no VPN or proxy of your own, open the site once.
3. Read the log line `diagnostic: this visit carried N X-Forwarded-For entries`. It reports a **count**, never an address.
4. Set `CII_UI_TRUSTED_PROXY_HOPS=N`, set `CII_UI_DIAGNOSE_FORWARDED_FOR=false`, restart.
5. If you later add a CDN or proxy in front (for example for a custom domain), repeat the measurement.

Why N is the count: a browser sends no `X-Forwarded-For`; each trusted proxy appends the address it saw, so N entries mean the
visitor is the N-th from the right. Test evidence for the forwarding itself is in `PHASE_HOSTING_TEST_EVIDENCE.md`. Until this
gate is done the start-up guard warns `visitor_address_unknown`, and the API's per-address limit is shared by all visitors.

## 9. G7: validation

Run `POST_DEPLOYMENT_VALIDATION.md`: `validate public` from any machine and `validate internal` from the platform's shell. No
step writes to Supabase, Qdrant or the bucket.

## 10. Custom domain and DNS (not done; do later, only with approval)

The first release uses the platform's temporary HTTPS address. **No domain is purchased by this project.** When the owner
owns a domain:

1. In the platform, add the custom domain to `cii-web`; it shows the DNS record to create.
2. At the registrar, create exactly that record (usually a `CNAME` for a sub-domain such as `cii.<domain>`). **This changes
   DNS: owner approval.** Keep the old address working until the new one validates.
3. Wait for the platform's certificate issuance, then `python -m cii.deploy.validate public --url https://cii.<domain>`.
4. If a CDN proxy is placed in front, repeat section 8 and configure its rate-limit rule (`SECURITY_CHECKLIST.md`).
5. Update the visitor advisory text if the hosting description changes.

## 11. G8: conditions before the site is made public

These are owner decisions (ADR-0017 D-01) and are listed in `PHASE_HOSTING_OPEN_ISSUES_AND_OWNER_DECISIONS.md`:

1. The visitor advisory text is approved (it is a draft; `verification.*` are all `false`).
2. **Production retention is not yet enforced.** The `retention_gc` handler and operator CLI are implemented, but migration
   0019 has not been applied to production and no production worker or approved scheduler is configured. No cleanup has run.
   This blocks launch (`DATA_RETENTION_AND_LOGGING.md`).
3. Each provider's logging and retention terms (platform, Supabase, Qdrant, IIT) are obtained in writing and the advisory
   states them accurately. Do not claim that no visitor data is collected.
4. G1 passed (IIT reachable), G6 done, G7 passed, a backup was restored once in a test (`BACKUP_AND_RECOVERY.md`), and a
   rollback was rehearsed (`ROLLBACK_PROCEDURE.md`).
5. An edge rate limit is configured (`SECURITY_CHECKLIST.md` section 4) and the owner's contact for abuse reports exists.

## 12. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Container exits at once with code 78 | The start-up guard refused the configuration | Read the `config_finding` lines in the log; they name variables, never values. Or run `python -m cii.deploy.entrypoint check`. |
| Site loads but stays on "Please wait" | A WebSocket is refused (Streamlit's origin check) | Check the browser console. Streamlit's `server.corsAllowedOrigins` (environment `STREAMLIT_SERVER_CORS_ALLOWED_ORIGINS`) can list the public https origin. Untested here (no platform available). |
| Status page: "Backend unreachable" | The API child is down or still starting (it can come up a few seconds after the UI) | Wait; check the log; a dead API restarts the container. |
| `/health/ready` 503 | Database unreachable or wrong role/URL | Run `validate internal`; check the pooler URL, role and CA. |
| `database` check: certificate verify failed | Wrong or missing CA | Re-enter `CII_DATABASE_SSL_ROOT_CERT_PEM` from the Supabase dashboard. |
| IIT check: connection error | Network path or allow-list (G1) | Do not launch; see G1. |
| IIT 429 in logs | A second consumer uses the same chat key | Only one process may use the group key at a time, including developers' laptops. |
| Visitors report "too many requests" | `CII_UI_TRUSTED_PROXY_HOPS` is 0 (one shared limit) | Complete G6. |
