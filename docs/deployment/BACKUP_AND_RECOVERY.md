# Backup and recovery

Status: **two logical exports of production were taken and each was restored once into a disposable database; there is no
backup of the current revision and no backup routine.** The plan has two parts that are firm (what must be backed up, and
why) and two that need the owner (the recovery objectives, and the providers' terms that are still unconfirmed). Supabase's
own backup offer is now known: the project is on the Free plan, with none (section 3).

What exists (evidence in `docs/verification/capstone_20261130/backup/`, taken under ADR-0019 condition 3 before
migration 0018):

| Export | Taken (UTC) | Revision | Restore check |
|---|---|---|---|
| `backup_prod_0017_manifest.json` | 2026-11-29 21:01 | 0017 | `restore_verification_cii_restore_0017.json`: 46/46 tables match, into a disposable local PostgreSQL 16 |
| `backup_prod_pre0018_manifest.json` | 2026-11-29 23:12 | 0017 | `restore_verification_pre0018.json`: 46/46 tables match, same method |

- Method: `tools/supabase_logical_backup.py` (gzip JSON lines per table through the Supabase Management API's read-only SQL
  endpoint), not the `pg_dump` command below: the Free plan has no managed backups or point-in-time recovery, and the
  operator environment had no direct PostgreSQL connection. Production runs PostgreSQL 17.12; the restores were into 16.
- Production has been at revision **0018** since 2026-11-29 23:23 UTC. **No export at 0018 (or later) exists**; a restore
  of the exports above returns the database to 0017 and loses everything written since.
- Neither the storage location nor the retention of the export files is recorded in this repository. They contain the
  visitor-history tables, so ADR-0020's 3-day limit applies to them (section 3 and `DATA_RETENTION_AND_LOGGING.md`).
  Copies may exist wherever the exports were written and in data derived from them: the D06 offline benchmark read the
  2026-11-29 export (`tools/d06_benchmark/README.md`), and its cache (`$D06_CACHE`, default a session scratchpad) lives
  outside the repository.
- No restore into production has ever been performed.

## 1. What matters, in order

| Asset | Authoritative? | Loss means | Recovery source |
|---|---|---|---|
| **PostgreSQL** (`cii` schema): issuers, filings, facts, chunks, manifests, sessions, query records, job state | **Yes** | the application's memory and the audit chain (issuer, filing, URL, artifact, SHA-256, chunk, citation) | database backup |
| **Object storage** (original filing artifacts, content-addressed) | **Yes** (the preserved originals) | the "original artifact preserved" link of the chain breaks | bucket copy; or re-fetch from SEC and verify the SHA-256 against the recorded digest |
| **Qdrant** collection | No (rebuildable) | retrieval offline until rebuilt | rebuild from canonical chunks and embeddings (needs the worker, IIT quota and owner approval of live writes) |
| **Configuration and secrets** | held only in the platform's secret manager | the service cannot start | re-enter from their owners; keep a list of *where each came from* (never the values) |
| **Code and docs** | GitHub | | the repository |

## 2. Recovery objectives (owner decision R-1)

Proposed for a capstone service: **RPO 24 hours** (lose at most a day of visitor records and job state) and **RTO 4 hours**
(a person is available to restore within a working half-day). The owner confirms or changes these; the plan below follows them.

## 3. PostgreSQL

**Provider backups.** Supabase's plans differ in whether they include scheduled backups and point-in-time recovery. **The production project (`cii-production`) is on the Free plan: no scheduled backups and no point-in-time recovery**
(Management API: `database/backups` → `backups: []`, `pitr_enabled: false`;
`docs/verification/capstone_20261130/FREE_TIER_CAPACITY_REPORT.md`). The logical backup below is therefore the only protection.

**Logical backup** (works on any plan; take one before every migration and at least daily once visitors exist):

```bash
# Read the connection URL of a designated backup role from the secret manager into the environment; do not type it.
PGSSLMODE=verify-full PGSSLROOTCERT=supabase-ca.pem \
  pg_dump --schema=cii --format=custom --no-owner --no-privileges \
          --file="cii-$(date -u +%F-%H%M).dump" "$BACKUP_DATABASE_URL"
sha256sum cii-*.dump > cii-$(date -u +%F).sha256
```

* Store the dump **encrypted** in a location the owner controls (not Git, not the application bucket, not a laptop only).
* A dump contains visitor records (`query_text_redacted`, session hashes). **Backups are therefore subject to the same retention
  limit as the data** (`DATA_RETENTION_AND_LOGGING.md`): delete dumps older than the approved period.
* Use the session pooler or a direct connection; the transaction pooler does not suit `pg_dump`.

**Restore** (always into a **new, empty** database first; never over the live one):

1. Create a fresh database (a new Supabase project, or the local compose stack for a rehearsal) and create the four roles
   (`DEPLOYMENT_GUIDE.md` section 4).
2. `pg_restore --no-owner --role=cii_migrator --schema=cii --dbname "<new URL>" cii-<date>.dump`.
3. `alembic current` must show the revision recorded with the backup; run `python -m cii.deploy.validate internal` against it.
4. Only then repoint `CII_DATABASE_URL` of the web and worker services and restart (the old database stays untouched until the
   new one is proven).

Rehearse a restore into the local stack **before launch**; record it in the rollback rehearsal log.

## 4. Object storage

The store is content-addressed: an object's key is its SHA-256 (`blobs/sha256/<2 hex>/<64 hex>[.gz]`), objects are never
overwritten, and the adapter verifies the digest on write. Consequences:

* A **copy** can be verified by recomputing hashes; a corrupted copy is detectable.
* A **lost** object can be re-created by re-fetching the filing from SEC (a live SEC request: owner approval of egress) and
  confirming that its SHA-256 equals the recorded digest.

Backup (read-only on the bucket; S3-compatible tools work with the endpoint URL):

```bash
# Credentials from the secret manager in the environment (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY); endpoint from the settings.
aws s3 sync "s3://<bucket>" ./cii-artifacts-backup --endpoint-url "https://<project-ref>.supabase.co/storage/v1/s3"
```

Verify a sample after copying (`sha256sum` of each object must match the digest in its file name for uncompressed objects).
A full integrity job (`integrity_check`) is **not implemented** yet (no handler), so integrity verification is manual
until it is.

## 5. Qdrant

Nothing to back up for correctness, because the collection is rebuilt from the database and the embedding service. If a
rebuild would be too slow or use too much IIT quota, take a collection snapshot from the Qdrant Cloud console and note its
retention terms (**confirm for the plan**). Restoring a snapshot is a live write: owner approval and the write gate.

## 6. Secrets and configuration

* The platform's secret manager is the only copy of the live values. Keep, **in the owner's password manager, not in Git**, the
  *procedure* to regenerate each: who issues it (IIT coordinator, Supabase, Qdrant), and how to reach them.
* Export the **non-secret** variable names and values of the service (not secrets) into the change log at each change, so a
  service can be recreated from `deploy/render.yaml` plus the log.
* Losing `CII_SESSION_HMAC_KEY` is harmless (sessions end).

## 7. Disaster scenarios

| Scenario | Action | Expected loss |
|---|---|---|
| Web service lost or corrupted | redeploy from Git (`ROLLBACK_PROCEDURE.md` section 2) | none (stateless) |
| Database corrupted or deleted | restore the latest dump into a new database; repoint | up to the RPO |
| Bucket deleted | restore the bucket copy, else re-fetch from SEC and verify hashes | none if a copy exists |
| Qdrant cluster lost | recreate, rebuild the index (owner approves writes) | retrieval offline meanwhile |
| Supabase project paused or unreachable | the site's calculations and history are unavailable; `/health/ready` is 503; restore from the dump to another project if it will not return | availability |
| Leaked credential | `ROLLBACK_PROCEDURE.md` section 7 | none |

## 8. Test schedule

| Test | Before launch | Afterwards |
|---|---|---|
| Restore a dump into a fresh database and run `validate internal` | once | each quarter and after each migration |
| Verify a sample of bucket objects against their digests | once | each quarter |
| Recreate the service from `deploy/render.yaml` in a scratch account or service | optional | when the manifest changes |

## 9. Decisions requested

| # | Decision | Recommendation |
|---|---|---|
| R-1 | RPO and RTO | 24 h and 4 h |
| R-2 | Where encrypted dumps are kept, and for how long | owner-controlled encrypted storage; same retention as the data |
| R-3 | Whether a paid Supabase plan with scheduled backups is justified | decide after confirming what the free plan includes and the pause policy |
