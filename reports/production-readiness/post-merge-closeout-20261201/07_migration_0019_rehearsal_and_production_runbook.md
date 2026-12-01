# 07. Migration 0019: source review, PostgreSQL 17.12 rehearsal, production runbook

**Status:** the rehearsal **PASSED** (47/47) on disposable PostgreSQL 17.12. **Production application is NOT approved
and was NOT performed.** Production is at 0018 and the function is absent (VERIFIED, 04).

## 1. Source review (re-read at `main` `3b8d7f4c`)

| File | SHA-256 |
|---|---|
| `db/migrations/sql/0019_visitor_retention_protection.sql` | `d35323d4ffdf2fed1c9a81ca16939253ed63448ec4fab71565e78be7ae0df167` |
| `db/migrations/sql/0019_visitor_retention_protection.down.sql` | `b1e8c1b162f167f31d27dd162416938182b81e13b2d22e986384aad6356351c0` |
| `db/migrations/versions/0019_visitor_retention_protection.py` | wrapper: `revision = "0019"`, `down_revision = "0018"`; `upgrade()` and `downgrade()` call `execute_script(op.get_bind(), migration_sql(...))` |

All the previously reviewed properties are still in the merged source:
- **Function:** `cii.visitor_retention_session_protected(p_session_id uuid) RETURNS boolean`, `LANGUAGE sql STABLE
  SECURITY DEFINER SET search_path = pg_catalog, pg_temp`. Every table reference is schema-qualified (`cii.query_run`,
  `cii.evaluation_result`, `cii.model_usage_ledger`).
- **Protected when** any run of the session has `origin <> 'ui'`, a non-null `eval_run_id`, an `evaluation_result`
  reference, or a `model_usage_ledger` reference.
- **ACL:** `REVOKE ALL … FROM PUBLIC`, then `GRANT EXECUTE … TO cii_worker`.
- **Guard (`DO` block):** raises `0019: … must be owned by the owner of the tables it reads` if any of the three
  tables has `relowner <> function owner` or `relforcerowsecurity`.
- **Downgrade:** function only (`DROP FUNCTION IF EXISTS …`), labelled "development only".
- **Runner:** `db/migrations/env.py` runs inside one Alembic transaction (`transactional_ddl=True`). For operator CLI
  use it requires `CII_MIGRATION_CONFIRM_DATABASE` = the target database name, and `sslmode=verify-full`.

**Critical execution property.** The function's owner is whichever role runs `CREATE FUNCTION`. In production, the
Management API session role is `postgres`, which is **not** a superuser (VERIFIED: `rolsuper = false`,
`rolbypassrls = true`, member of `cii_migrator`). The migration must therefore run under `SET LOCAL ROLE cii_migrator`,
as 0018 did. Without it the guard aborts the migration; that was rehearsed (check 6). Production's prerequisites as
read today (VERIFIED):
- all three tables are owned by `cii_migrator`, and none forces RLS;
- `postgres` holds `cii_migrator` with the SET option;
- no `pg_default_acl` entry exists for `cii_migrator`, so the new function gets exactly the ACL in the SQL;
- schema `cii` grants USAGE to the four CII roles only.

## 2. Rehearsal (VERIFIED)

`scripts/rehearse_0019_pg17.py` → `evidence/rehearsals/rehearsal_0019_pg17.json`. 47 checks, all passed, run on a
freshly created database.

- **Server:** `postgres:17.12-alpine`, digest `sha256:f9cf3e1f…`. Loopback only; no production credential.
- **Execution role:** `supa_admin`, built with Supabase `postgres`'s attributes (NOSUPERUSER, BYPASSRLS, member of
  the four CII roles).
- **Payload:** the exact production file, `scripts/apply_0019_production.sql` (SHA-256 `6208ab21…`), sent as **one**
  query string with `psql -c`, as the Management API does.

| Requirement | Rehearsal checks |
|---|---|
| 1. Starting revision 0018 | revision 0018, function absent |
| (equivalence) | **migration-built 0018 catalog = production's catalog, all 1,527 objects** |
| 2. Prerequisite table owners | all three `cii_migrator` |
| 3. FORCE RLS status | off on all three |
| 4. Execution role | can `SET ROLE cii_migrator`; not a superuser; BYPASSRLS |
| 5. Exact migration, intended transaction and role | payload exits 0 with no output (guards, `SET LOCAL ROLE cii_migrator`, verbatim 0019 SQL, version row, post-checks, one transaction) |
| 6. Revision 0019 | revision 0019, function present |
| 7. Owner, ACL, security | owner `cii_migrator`, `prosecdef`, `provolatile = s`, `proconfig = {search_path=pg_catalog, pg_temp}`, ACL exactly `{cii_migrator=X/cii_migrator,cii_worker=X/cii_migrator}`, returns boolean |
| 8. Worker execution | `cii_worker` gets the correct answer in all 6 cases (UI-only false, empty false, eval-linked true, CLI-linked true, result-linked true, ledger-linked true) and an unknown id is false; RLS hides the eval-linked run from `cii_worker` (count 0) and `evaluation_result` is permission-denied for `cii_worker`, which is why the function is needed |
| 9. Denied execution | `cii_app`, `cii_eval` and a `pg_read_all_data` reader get `permission denied for function`. A PUBLIC-only role is refused at the schema, and refused at the function **even with schema USAGE granted** (REVOKE FROM PUBLIC holds on its own). `has_function_privilege`: public false, cii_worker true, cii_migrator true, cii_app false, cii_eval false |
| 10. Negative owner guard | for each of the three tables owned by another role, the payload is refused with the guard message; revision stays 0018 and no function exists. Also refused when run **without** `SET ROLE cii_migrator` |
| 11. FORCE RLS guard | for each of the three tables with FORCE RLS, refused with the guard message; state unchanged |
| 12. Downgrade and re-apply | the rollback payload restores revision 0018 and a catalog and data **identical** to before 0019; re-apply restores a catalog identical to the first post-0019 state, and worker answers are unchanged |
| 13. No unrelated change | catalog diff pre/post = exactly one added function. Data diff = exactly `cii_meta.alembic_version` |
| 14. Logs and evidence | the JSON evidence file; refusals and re-run guards (at 0019; function already present at 0018; rollback at 0018) all recorded |

The repository's own tests were also run against the same 17.12 server (VERIFIED):
`CII_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55417/postgres uv run --locked python -W error -m pytest -W error tests/integration/test_visitor_retention_pg.py tests/integration/test_visitor_retention_race_pg.py tests/integration/test_migrations.py tests/integration/test_supabase_logical_backup.py`
gave **47 passed in 11.35 s**. This includes the downgrade/re-apply and owner/FORCE-RLS guard tests from #43.

Differences from production: x86_64/musl instead of aarch64/glibc, and synthetic rows instead of production data.
Neither affects this DDL. The function scans `cii.query_run` per session: production has no index on
`query_run.session_id`. That is trivial at 128 rows, and noted as P3.

## 3. Production runbook (for a later, separately approved run)

**Preconditions:** all must hold.
1. A revision-0018 backup is exported and **restore-verified** (05, 06).
2. Explicit owner approval of this exact payload (SHA-256 below).
3. `python reports/production-readiness/post-merge-closeout-20261201/scripts/build_0019_payloads.py --check` prints
   `payloads embed the current migration SQL`.
4. The read-only pre-checks below return the expected values.

**Read-only pre-checks** (`POST /v1/projects/pkysnwtvyhkrfmlwdxoc/database/query/read-only`):

```sql
SELECT (SELECT string_agg(version_num, ',') FROM cii_meta.alembic_version) AS revision,             -- expect '0018'
       to_regprocedure('cii.visitor_retention_session_protected(uuid)') IS NULL AS function_absent,  -- expect true
       (SELECT bool_and(pg_get_userbyid(relowner) = 'cii_migrator' AND NOT relforcerowsecurity) FROM pg_class
         WHERE oid IN ('cii.query_run'::regclass, 'cii.evaluation_result'::regclass,
                       'cii.model_usage_ledger'::regclass)) AS prerequisites_ok,                       -- expect true
       pg_has_role('postgres', 'cii_migrator', 'SET') AS postgres_can_set_role,                       -- expect true
       (SELECT count(*) FROM pg_default_acl WHERE pg_get_userbyid(defaclrole) = 'cii_migrator') AS default_acls; -- expect 0
```

**Apply:** send the whole of `scripts/apply_0019_production.sql`
(SHA-256 `6208ab2109501faa564947ad51bfdd7251cf01ce43105b57324d85fee4bdf14b`) as one query to the Management API
**write** endpoint (`POST /v1/projects/pkysnwtvyhkrfmlwdxoc/database/query`), the same pattern as 0018.
- Expected: HTTP 201 and an empty result.
- Any guard or post-check failure raises, and the transaction commits nothing.
- `lock_timeout = 5s` and `statement_timeout = 60s` bound the run.

**Read-only post-checks:**

```sql
SELECT (SELECT version_num FROM cii_meta.alembic_version) AS revision,                       -- expect '0019'
       pg_get_userbyid(p.proowner) AS owner, p.prosecdef, p.proconfig, p.proacl::text AS acl,  -- expect cii_migrator, true,
       has_function_privilege('public', p.oid, 'EXECUTE') AS public_exec                      --   {search_path=pg_catalog, pg_temp},
  FROM pg_proc p WHERE p.oid = 'cii.visitor_retention_session_protected(uuid)'::regprocedure; --   {cii_migrator=X/…,cii_worker=X/…}, false
```

Then re-run `catalog_fingerprint.sql`. Expected difference from the 0018 fingerprint: exactly one `function` row.

**Effect on the running service:** none.
- The deployed web code (`43322c9d`) never calls the function, and has no revision check (`git grep` at that commit).
- The only caller is the retention path (`cii/platform/retention.py`), used by the operator CLI.
- 0019 and the deploy of `main` are therefore independent of each other.

**Rollback strategy:**
- **Preferred:** leave 0019 in place. It is additive, owns no data and changes no table. Without the retention CLI it
  is never called.
- **Contingency:** `scripts/rollback_0019_production.sql` (SHA-256 `71bf15a0…`). It is guarded (revision must be
  0019, function present), function-only, and was rehearsed to restore the exact pre-0019 catalog and data. The
  reviewed down script is labelled *development only*, so running it on production needs its own explicit approval.
- If the owner chooses not to use the rollback: a failed apply leaves nothing behind (one transaction), so there is
  nothing to roll back.

**Approval wording requested:**

> Approve: apply `apply_0019_production.sql` (SHA-256 `6208ab21…`) to `cii-production` via the Management API write
> endpoint, after the revision-0018 backup `<export ID>` was restore-verified.
