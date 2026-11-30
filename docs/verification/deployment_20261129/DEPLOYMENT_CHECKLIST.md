# PR #31: deployment impact and rollback checklist (2026-11-29)

Prepared before any production change. **Every step marked "owner authorisation" changes production state and is
performed only after the owner authorises that step explicitly; authorising one step does not authorise the next.**
Nothing in this file has been executed unless §16.11 of `FINAL_CORRECTIONS_REPORT_20261129.md` records it.

## Production state read before any change (read-only, 2026-11-29)

| Item | Value | How read |
|---|---|---|
| PR #31 | head `9b0456436b5a0dbad8a043723558f5e8da321016`, open, `mergeable_state: clean`; base `claude/zen-pascal-ay5u12` at `3eba71e` (an ancestor of the head) | GitHub |
| CI on the head | run 46265289714: `postgres-tests`, `unit-tests`, `production-image`, `security-scans` all successful | GitHub check runs |
| Render service | `cii-web` (`srv-dc4p0q4ipgvc738euof0`), free plan, Singapore, 1 instance, auto-deploy **off**, tracks `claude/zen-pascal-ay5u12` | Render API (GET) |
| Live deploy | `dep-dc52hs5g1s2s738bh790` = commit `755fd38` (2026-11-28 01:07 UTC). `3eba71e` (docs and one test only) is on the branch but not deployed | Render API (GET) |
| Live gates (non-secret values) | `CII_SEC_EGRESS_AUTHORIZED=true`, `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET=cii-artifacts`, `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e1` (`deploy/render.yaml` says `cii_prod_c2_v1_e2`: the blueprint and the service differ); `CII_CONTAINER_ROLE` and `CII_BOOTSTRAP_CENSUS` unset | Render API (names; non-secret values only) |
| Database | Supabase `cii-production`, PostgreSQL 17; Alembic **0017**; 18 issuers; 3,293 filing rows, 18 indexed; 67,595 financial facts; 56 location codes; 58 query runs; **102 MB** | read-only SQL (`supabase_read_only_user`, `transaction_read_only=on`) |
| Backups | **none**: `backups: []`, PITR off | Supabase API (GET) |
| Serving index | `c2_v1_e1` → `cii_prod_c2_v1_e1`, ready, serving, 3,734 points, BGE-small 384 dims; no other manifest | read-only SQL |

## Findings that shape the plan

1. **The bootstrap role activates the index itself.** `cii.deploy.bootstrap_role` always builds, verifies and, if
   verification passes, activates `c2_v1_e2` in the same run (`--skip-index` exists only on the CLI, and the free
   instance has no shell). Operations 4 (census bootstrap) and 5 (build and activate `c2_v1_e2`) are therefore **one
   operation**: authorising 4 authorises 5 unless the code is changed first.
2. **The write gate names the serving collection.** With `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION=cii_prod_c2_v1_e1`
   the bootstrap's index creation is refused (fail-safe), but discovery and ingestion would still write to the
   database. It must be set to `cii_prod_c2_v1_e2` for the bootstrap.
3. **Research readiness follows filings, not the serving index.** `research_readiness = 'indexed'` comes from
   `filing.index_status = 'succeeded'` (view of 0012), which activation sets for each filing of the activated index.
   Re-activating `c2_v1_e1` after `c2_v1_e2` therefore leaves about 89 new issuers shown as research-ready with no
   vectors in the serving index: their questions retrieve nothing and abstain (safe, but misleading). Only a
   database restore undoes the bootstrap cleanly, and **no backup exists**.
4. **Database size.** The local census tracked 78,688 filings (24× production), loaded Company Facts for 119
   issuers (6.6×) and indexed 17,499 points (4.7×). Scaling production's table sizes (`financial_fact` 57 MB,
   `document_chunk` 19 MB, `filing` 1.9 MB) gives roughly **450 to 600 MB** after the census. The project disk is
   2 GB (gp3), but the organisation's plan could not be read (403). **If the project is on the Supabase Free plan,
   its 500 MB database limit can be exceeded, which puts the project in read-only mode and breaks the site.**
5. **The census has never run on Render.** It downloads SEC's 1.5 GB `submissions.zip` to `/tmp/cii-work` on a
   512 MB instance and embeds every dense unit of about 107 filings again for the new collection; the 1.5 h estimate
   comes from a local run with stand-in providers.
6. **The old build tolerates 0018.** No runtime code checks the Alembic revision, and 0018 only inserts reference
   rows, so `755fd38` can be redeployed against a 0018 database (application rollback stays available).
7. **Readiness-pass fixes not yet in PR #31.** Commit `d3494db` on `claude/focused-tesla-ugl9o7` (child of
   `9b04564`) fixes D1 to D4 (§16.11). Deploying `9b04564` without them leaves the L08 fallback half-fixed (only the
   first fiscal year named is calculated) and "How many companies … / List the companies …" questions abstaining.

## Step 0: add the readiness fixes to PR #31 (owner authorisation: push to the PR's head branch)

| | |
|---|---|
| Action | Fast-forward `claude/cii-final-capstone-integration-20261128` from `9b04564` to the readiness commits; CI runs on the new head; update the head SHA in the PR description |
| Impact | PR head SHA changes; CI must be green again before step 1. No production change |
| Pre-checks | remote head still `9b04564`; local suite 5,896 passed; ruff, strict mypy, contract and lock checks pass |
| Post-checks | PR head = pushed SHA; four CI jobs successful on it |
| Rollback | none needed for production; the branch can be reset only by its owner (no force-push by Claude) |
| Alternative | skip step 0 and merge `9b04564`; D1 to D4 then stay open in the deployed build |

## Step 1: merge PR #31 (owner authorisation)

| | |
|---|---|
| Action | Merge into `claude/zen-pascal-ay5u12` with a merge commit (the verified head SHA stays in history) |
| Impact | The branch Render tracks changes. Auto-deploy is off, so **production does not change** |
| Pre-checks | head SHA = the one authorised; CI green on it; `mergeable_state: clean`; base still `3eba71e` |
| Post-checks | branch head = merge commit; `git diff <PR head> <merge commit>` is empty (the base is an ancestor of the head) |
| Rollback | revert the merge commit on the branch (`git revert -m 1`) through a PR; production is unaffected either way |

## Step 2: apply migration 0018 (owner authorisation)

| | |
|---|---|
| Action | As 0017 was applied: one transaction through the Supabase SQL API as `cii_migrator`: `SET LOCAL ROLE cii_migrator`, the file `db/migrations/sql/0018_reference_location_codes_foreign.sql` unchanged, then `UPDATE cii_meta.alembic_version SET version_num = '0018' WHERE version_num = '0017'`. Or, if the owner prefers, `alembic upgrade head` with the `cii_migrator` URL (`DEPLOYMENT_GUIDE.md` §5) |
| Impact | Inserts 253 rows into `cii.ref_edgar_location_code` (`ON CONFLICT DO NOTHING`); no schema change; no existing row changed; the running `755fd38` is unaffected |
| Pre-checks | revision `0017`; 56 codes; 0 codes with `snapshot_date = '2026-11-28'`; the `SET ROLE cii_migrator` succeeds inside the transaction (else it rolls back and nothing changes) |
| Post-checks | revision `0018`; 309 codes; `L2` = IRELAND / `IE`; site health unchanged |
| Backup | none exists. Recommended before step 2 at the latest: a `pg_dump` by the owner (Claude has no database credentials, only the read-only role and the management API) |
| Rollback | forward-only by policy. Emergency inverse, owner-approved and **only before step 4** (afterwards `issuer.incorporation_code` references these codes and the foreign key blocks it): `DELETE FROM cii.ref_edgar_location_code WHERE snapshot_date = DATE '2026-11-28'` and the version row back to `0017`, in one transaction |

## Step 3: deploy the merged commit to `cii-web`, web role (owner authorisation)

| | |
|---|---|
| Action | Render API `POST /v1/services/srv-dc4p0q4ipgvc738euof0/deploys` with `commitId` = the merge commit. No variable changes |
| Impact | Replaces `755fd38`; single instance, so a short outage during the switch (in-flight questions fail; sessions survive). The new UI and the closure and readiness fixes go live **on the existing 18-company catalogue and index `c2_v1_e1`** (query-time retrieval does not depend on the dense-unit planner version) |
| Pre-checks | step 1 done; record the live deploy id (`dep-dc52hs5g1s2s738bh790`) |
| Post-checks | deploy `live` with the merge commit; `/_stcore/health` 200; status page; **evaluation pass A**: the 15 questions against the corrected build (18 companies), which tests the code fixes live independently of the catalogue |
| Rollback | Render API `POST /v1/services/srv-dc4p0q4ipgvc738euof0/rollback` with `deployId = dep-dc52hs5g1s2s738bh790` (compatible with a 0018 database: finding 6) |

## Steps 4 and 5: census bootstrap, which builds, verifies and activates `c2_v1_e2` (owner authorisation; one operation, finding 1)

| | |
|---|---|
| Owner decisions first | (a) confirm the Supabase plan, or accept the size risk of finding 4; (b) take a backup, or accept that the bootstrap can only be rolled forward (finding 3); (c) the value of the write gate after the run |
| Variable changes (each with the per-key endpoint `PUT/DELETE /v1/services/{id}/env-vars/{key}`, never the collection `PUT`, which replaces every variable) | add `CII_CONTAINER_ROLE=bootstrap`; add `CII_BOOTSTRAP_CENSUS=true`; change `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` from `cii_prod_c2_v1_e1` to `cii_prod_c2_v1_e2`. No credential, provider setting or classification is changed |
| Action | deploy the same merge commit; follow `https://cii-web.onrender.com/bootstrap/status` (polling also keeps the free instance awake) through `provider_checks`, `loading_corpus`, `draining_jobs`, `research_smoke`, `finished` |
| Impact | The public site shows "CII is loading SEC data" for the whole run (about 1.5 h estimated; never measured on Render). Database: about 1,355 discovered issuers, about 78,700 filing rows, Company Facts of about 119 issuers, about 107 10-Ks ingested, chunks and dense units. Object store: filing artifacts in `cii-artifacts`. Qdrant: new collection `cii_prod_c2_v1_e2` (about 17,500 points); `cii_prod_c2_v1_e1` untouched. SEC: the 1.5 GB bulk file plus per-issuer requests. IIT: every dense unit embedded once; one chat completion and one research smoke question. Activation flips serving from `c2_v1_e1` to `c2_v1_e2` in one transaction, only if verification passes |
| Abort | at any point: delete `CII_CONTAINER_ROLE` and deploy (web role). Before activation `c2_v1_e1` still serves and no new issuer is research-ready |
| After `finished` | delete `CII_CONTAINER_ROLE` and `CII_BOOTSTRAP_CENSUS`; set the write gate as decided in (c) (`cii_prod_c2_v1_e2` matches the blueprint and the previous posture "gate = serving collection"; empty is the safest); deploy the web role |
| Post-checks | read-only SQL: `c2_v1_e2` ready and serving, point count = verified count; `c2_v1_e1` ready, not serving; research-ready issuers and distinct companies (expected 107 and 101); the 18 previous issuers still core or adjacent; database size. Dashboard counters. **Evaluation pass B**: the 15 questions on the 101-company build |
| Rollback | before activation: abort as above. After activation: re-activate `c2_v1_e1` (an `index_activate` job, run by the bootstrap role's job drain), accepting finding 3, or restore the backup taken in (b). Never drop either collection without the owner's approval |

## Step 6: live evaluation and report

Run `closure_20261129/scripts/live_questions.json` against the deployed build (pass A after step 3, pass B after
steps 4 and 5). Explicitly re-test L02 (Ecolab name: known model-level limitation, not fixed), L05 and L08 (fiscal-year
figures not reported as unavailable; both years of L08), L09 (the missing-period limitation is displayed to the user),
L13 (three companies, each with its own 10-K). Record the actual results in §16; earlier results are not evidence for
the new build.
