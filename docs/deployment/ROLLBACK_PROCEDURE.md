# Rollback procedure

Status: written, **not rehearsed on a live platform** (none exists yet). Rehearse it once before the public launch
(`DEPLOYMENT_GUIDE.md` G8). Nothing here is executed by the project's tooling; each step is an operator action, and steps that alter
live data need the owner's approval.

## 1. Decide quickly: which kind of rollback?

| Symptom | Roll back | Section |
|---|---|---|
| New release crashes, fails its health check, or the site misbehaves | the **application** | 2 |
| A configuration change broke something (a variable, a secret, a certificate) | the **configuration** | 3 |
| A migration broke data access | the **database**: restore from backup (owner approval) | 4 |
| Retrieval returns wrong or no evidence after an index change | the **serving index** | 5 |
| The site must stop now (abuse, leak, wrong content) | **stop the service** | 7 |
| The domain or certificate is wrong | **DNS** | 6 |

Rule of thumb: roll back the **smallest thing that was changed last**. Application and configuration rollbacks are cheap and
reversible; a database rollback is a restore, and is the last resort.

## 2. Application rollback

The deployment is built from Git. Every image carries its commit (`org.opencontainers.image.revision`), and auto-deploy is off,
so every release is a deliberate act that can be reversed by redeploying an earlier commit.

1. Find the last good release: the platform's deploy history (for Render, the service's **Events/Deploys** list), or
   `git log` on the release branch. Record its commit.
2. Redeploy it: on the platform, roll back to or manually deploy that earlier deploy or commit (the exact button name varies by
   platform; confirm in its documentation).
3. Because the service is a single instance, expect a short interruption; visitors' anonymous sessions survive (they are in the
   database) but an in-flight question fails and can be asked again.
4. Run `POST_DEPLOYMENT_VALIDATION.md` (steps 1 and 2).
5. Write down: what failed, the bad commit, the time, and who decided.

If the platform has no rollback button, rebuild the earlier commit locally and deploy it:

```bash
git switch --detach <good-commit>
docker build -f docker/Dockerfile.production --build-arg VCS_REF=$(git rev-parse --short HEAD) -t cii:production .
```

## 3. Configuration rollback

The platform keeps the current values only; **it does not keep a history you can rely on**. So before changing any variable,
record its previous **non-secret** value (or the fact that it was unset) in the change note; for a secret, keep the previous
value in the secret manager until the new one is confirmed working.

| Change | Undo |
|---|---|
| `CII_UI_TRUSTED_PROXY_HOPS` | set the previous number; `0` is the safe state (one shared limit, never over-trusting) |
| A new certificate (`*_PEM`) | restore the previous entry; the entrypoint rewrites the files at each start |
| A rotated key | restore the previous key *only if it has not been revoked*; otherwise obtain a new one |
| A live-operation gate (`CII_SEC_EGRESS_AUTHORIZED`, `CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET`, `CII_QDRANT_WRITE_AUTHORIZED_COLLECTION`) | **clear it** (empty or `false`). This is the emergency brake: writes and SEC requests stop at the next restart. |

After any change the service restarts; run `python -m cii.deploy.entrypoint check` first when in doubt: it reports unsafe
settings by name and contacts nothing.

## 4. Database rollback (owner approval; backup first)

**For a live database, the real rollback is a restore from backup, not `alembic downgrade`.** The revisions say so themselves:

| Revision | `downgrade()` |
|---|---|
| `0019` visitor-retention protection function (not applied to production) | runs `0019...down.sql`, which drops only `cii.visitor_retention_session_protected(uuid)`; marked "development only". It holds no data. Afterwards every retention preview and apply fails closed (the function no longer exists); tested by `test_migration_0019_downgrades_and_reapplies_and_the_job_fails_closed_without_it` |
| `0018` foreign reference location codes | **forward-only**: raises `NotImplementedError` (additive reference rows only) |
| `0017` read-model view privileges | runs `0017...down.sql`; marked "development only" |
| `0016` reference location codes | **forward-only**: raises `NotImplementedError`, which also blocks downgrading past it |
| `0015` backend runtime additions | runs `0015...down.sql`; "development only; never run against a database that holds data" |
| `0014` evaluation freeze enforcement (sealed) | runs `0014...down.sql`; same warning |
| `0001` to `0013` | sealed schema; no production downgrade is defined |

So once the database is at `0016` or later, Alembic cannot step back below `0016` (at `0018` or `0019`, not below `0018`), and the down scripts exist for development
and disposable databases only.

1. **Do not roll back a migration unless the application cannot work with it.** The migrations after the sealed schema are
   additive; rolling the application back (section 2) is almost always enough, because an earlier application version ignores
   added columns and views.
2. Take a fresh backup (`BACKUP_AND_RECOVERY.md`) and record the current revision: `alembic current`.
3. If the database really must return to an earlier state: **restore the last good dump into a new, empty database**, prove it
   with `validate internal`, then repoint `CII_DATABASE_URL` of the web and worker services and restart. Keep the old database
   untouched until the new one is proven.
4. The owner approves in writing before any of this, and before a failed migration is retried.
5. Never run SQL by hand on the live database as a repair; write it down as a reviewed migration instead.

## 5. Serving index (Qdrant)

Qdrant holds a **rebuildable** index, not the archive. By default CII has no write permission to any collection
(`CII_QDRANT_WRITE_AUTHORIZED_COLLECTION` is empty), so a release cannot damage one. If an index was built and activated:

* switch the serving index back to the previous manifest through the activation procedure of the index runbook (an
  `index_activate` job needs the worker), or clear `CII_QDRANT_COLLECTION` to take retrieval offline (research chat reports
  "unavailable"; the rest of the site works);
* never delete a collection as a rollback step without the owner's approval: a collection is expensive to rebuild (embedding
  quota and time).

## 6. DNS and certificate

* Keep the old address working until the new one validates.
* To roll back a custom domain, remove or repoint the record you added (this changes DNS: owner approval) and revert to the
  platform's temporary HTTPS address, which is independent of your domain.
* A certificate that fails to issue does not affect the temporary address.

## 7. Emergency stop

1. **Suspend the service** in the platform dashboard (the site becomes unavailable; nothing is deleted).
2. Clear the live-operation gates (section 3) before resuming.
3. If a credential leaked: rotate it first (IIT: ask the coordinator for a replacement; Supabase: reset the role password or
   S3 key; Qdrant: issue a new key), update the secret manager, then resume.
4. Tell the owner immediately; record the time, what was exposed, and what was done.

## 8. After any rollback

- [ ] `validate public` and `validate internal` pass (or the same warnings as before the change).
- [ ] The status page shows the expected state.
- [ ] A note exists: trigger, decision, time, commit/revision, and follow-up.
- [ ] The cause is fixed in a new commit before redeploying the bad release; never redeploy it unchanged.

## 9. Rehearsal log (fill in before launch)

| Date | Scenario | Performed by | Result | Time to recover |
|---|---|---|---|---|
| | application rollback | | | |
| | configuration rollback (gate cleared) | | | |
| | backup restore into a test database | | | |
