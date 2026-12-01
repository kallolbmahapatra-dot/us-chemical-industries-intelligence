# Visitor-history retention (ADR-0020): post-merge production-readiness assessment

| | |
|---|---|
| Date | 2026-12-01 (UTC) |
| Scope | PR #42 ("[Hardening] Enforce three-day visitor history retention safely"): code, migration 0019, execution path, data protection, backups, dry-run and rollout preparation |
| Repository | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| Assessed SHA | `68497f61f32e312f1c4065b3e44ec32a343b927d` (current `main`) |
| Mode | Assessment and preparation only. **No production system was contacted** (section 12) |
| Evidence files | `reports/production-readiness/evidence/` (local rehearsal scripts and their results) |

**Status labels.** VERIFIED: checked independently in this assessment. PASS: meets the criterion on the evidence cited.
FAIL: does not meet it. UNKNOWN: no evidence exists. BLOCKED: cannot proceed until a named prerequisite is met.
REQUIRES OWNER APPROVAL: a decision only the project owner can take.

**Evidence boundary.** Every production fact below comes from **earlier, already-committed read-only evidence**: the
production audit of 2026-12-01 and the capstone reports of 2026-11-29/30. This assessment did not query Supabase or
Render. Proxy credentials for both APIs were available in this environment but were deliberately not used, because the
brief forbids connecting to production. No production state is claimed as verified here.

---

## 1. Executive verdict

The implementation merged by PR #42 is sound. Its behaviour matches its documentation, and it is protected in depth
against accidental deletion. CI ran **6,008 tests (0 skipped)** on PostgreSQL 16. This assessment re-ran the 35
retention and session PostgreSQL tests locally (35/35 passed). It also rehearsed migration 0019, including its untested
refusal guard, on a disposable database, and ran the real CLI end to end against disposable data. **No blocking code
defect was found.**

Production activation is **not** blocked by code. It is blocked by missing evidence and owner decisions:

1. **No validated execution environment.** The CLI needs a direct `cii_worker` PostgreSQL connection. The documented
   operator environment has none (`tools/supabase_logical_backup.py:3-5`), and Render Free has no worker, cron or
   approved one-off runner (`deploy/render.yaml:26-29`).
2. **Even a dry-run needs migration 0019 in production.** The preview calls the 0019 function and fails closed without
   it (`cii/platform/retention.py:175`, test `test_migration_0019_..._fails_closed_without_it`). Applying 0019 is a
   production DDL change. It needs a fresh backup, a rehearsal and owner approval.
3. **No current backup exists.** Supabase Free has no managed backups or PITR (observed 2026-11-29). The only logical
   backups date from 2026-11-29 at revision 0017, their storage location is unrecorded, and their retention conflicts
   with ADR-0020's 3-day rule for backups.
4. **Live-state facts are stale or missing.** Current deploy, queued `retention_gc` rows, table ownership and the
   session-TTL setting need fresh read-only checks.

**Final decision: BLOCKED — ADDITIONAL EVIDENCE REQUIRED** (section 13).

---

## 2. Exact merged SHA and repository state

| Check | Evidence | Status |
|---|---|---|
| PR #42 merged | GitHub API `pulls/42`: `merged: true`, `merged_at 2026-12-01T17:31:09Z`, base `main`, head `hardening/visitor-retention-20261201` | VERIFIED |
| Merge commit | `merge_commit_sha 68497f61f32e312f1c4065b3e44ec32a343b927d`; parents `b5ce775d…` (main) and `de5a36d48d06a1df1c35fc0d4a68f9690899cbac` (PR head) | VERIFIED |
| `main` HEAD | GitHub `branches/main` = `68497f6…`; `commits?sha=main` shows no commit after the merge | VERIFIED |
| Merge changed nothing | `git diff de5a36d 68497f6` is empty: the merged tree is byte-identical to the reviewed PR head | VERIFIED |
| Files present | PR #42 changed 25 files, including all files listed in the brief (`gh api pulls/42/files`) | VERIFIED |
| CI on the reviewed head | Run [46702988477](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/actions/runs/46702988477): `unit-tests`, `postgres-tests`, `production-image`, `security-scans` all succeeded. The `postgres-tests` job (142841341917) log shows `6008 passed`, 0 skipped, including `test_visitor_retention_pg.py` (23), `test_visitor_retention_race_pg.py` (6) and `test_retention_cli.py` (7) | VERIFIED |
| CI on the merge commit | None: `python-ci.yml:19-22` has no `push` trigger for `main`. Mitigated by the identical tree | PASS |
| PR #25 | Not touched by this assessment | — |

All conclusions apply to `68497f6` as of 2026-12-01 ~17:45 UTC. Any later commit to the files in section 3 invalidates
Gate A.

---

## 3. Implementation verification

| Component | Verified behaviour | Evidence | Status |
|---|---|---|---|
| Policy constant | 3 days, fixed and not configurable | `cii/platform/retention.py:113`, `499-500` | VERIFIED |
| Service default | `run(dry_run=True)` by default | `retention.py:498` | VERIFIED |
| CLI default | Preview unless `--apply`; `dry_run=not args.apply` | `cii/cli/retention.py:34-38`, `71-73` | VERIFIED |
| CLI confirmation | `--apply` requires `--confirm "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"` exactly. `--confirm` without `--apply` and a batch size outside 1–1000 are both refused before any connection | `cli/retention.py:29`, `50-58`; local run, evidence JSON `cli_refusals` | VERIFIED |
| CLI errors | Print the exception type only; a failed apply explains that committed batches stay deleted and are audited | `cli/retention.py:59-86` | VERIFIED |
| Worker handler | Deletes only when the stored payload holds the JSON boolean `false`. Omitted, `0`, `"false"`, `"no"`, `"off"`, `"0"` and `true` all preview | `cii/app_services/jobs.py:276-308` (key line `292`); test `test_the_worker_job_deletes_only_on_the_json_boolean_false` | VERIFIED |
| Handler registration | Registered only when a database is configured | `jobs.py:320-321` | VERIFIED |
| Payload stored verbatim | `{}` stays `{}` (no model normalization), so it previews | `cii/platform/jobs/queue.py:353` | VERIFIED |
| Audit helper | `insert_event` writes on the caller's transaction; `PostgresJobEventLog.record` reuses it | `cii/platform/jobs/events.py:113-139`, `147-149` | VERIFIED |
| Session gate | A session-gated request whose activity `UPDATE` matches no row is refused (401 / 410) | `cii/app_services/sessions.py:288-295` | VERIFIED |

**Non-blocking findings** (no code change made here; recommended follow-ups in section 11):

| # | Finding | Evidence | Risk |
|---|---|---|---|
| F-1 | `RetentionGcPayload.dry_run` defaults to **`False`** (deletion) in the contract. The handler deliberately ignores the default, but any future code that enqueues `RetentionGcPayload().model_dump()` would request deletion. | `cii/contracts/jobs.py:99-102`; mitigation at `jobs.py:289-292` (comment and check) | Latent; mitigated |
| F-2 | The CLI requires `CII_SEC_USER_AGENT_ORG` and `CII_SEC_USER_AGENT_EMAIL`, which have nothing to do with retention, and the retention docs do not mention them. Without them the CLI exits 2 before connecting. | `cii/config.py:362-365`; local run | Usability (fails safe) |
| F-3 | CLI runs write audit rows with `job_id = NULL`. A run can only be correlated by its exact `cutoff`. | `cli/retention.py:71-73`; local apply, evidence JSON `after_apply.gc_events` | Auditability (procedural fix) |
| F-4 | `_drain_jobs` in the bootstrap role would run queued `retention_gc` jobs if it were ever wired in. It is currently never called. | `cii/deploy/bootstrap_role.py:245-275`; `grep _drain_jobs` finds only the definition | Latent |
| F-5 | The 0019 refusal guard (owner mismatch / FORCE RLS) has **no automated test**. It was rehearsed manually here and refuses correctly (section 4). | No test matches; evidence JSON `migration_0019_rehearsal` | Test gap |
| F-6 | Documentation drift: `DATA_RETENTION_AND_LOGGING.md:9-13` and `:78` still say "not merged". `BACKUP_AND_RECOVERY.md:3` says "No backup has been taken", contradicting `docs/verification/capstone_20261130/backup/`. `ROLLBACK_PROCEDURE.md` §4 has no row for 0019. The runbook (line 23) cites `autoDeployTrigger: "off"` while `deploy/render.yaml:41` uses `autoDeploy: false`. | Files cited | Documentation |

---

## 4. Migration 0019 risk assessment

### 4.1 What it creates and changes

| Item | Detail | Evidence |
|---|---|---|
| Objects created | One function, `cii.visitor_retention_session_protected(uuid) RETURNS boolean`: `LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp`, fully schema-qualified body | `db/migrations/sql/0019_visitor_retention_protection.sql:17-28` |
| What it reads | `cii.query_run`, `cii.evaluation_result`, `cii.model_usage_ledger` (SELECT only) | same, `:19-27` |
| Privileges | `REVOKE ALL … FROM PUBLIC`; `GRANT EXECUTE … TO cii_worker` | `:29-30` |
| Guard | Raises, rolling back the transaction, if any of the three tables is owned by someone other than the function owner, or has `FORCE ROW LEVEL SECURITY` | `:31-43` |
| Tables / rows / table privileges | **None changed** | whole file |
| Revision chain | `revision "0019"`, `down_revision "0018"`; no other prerequisite | `db/migrations/versions/0019_visitor_retention_protection.py:12-15` |
| Down script | `DROP FUNCTION IF EXISTS …` (marked development only) | `0019_….down.sql:1-2` |
| Transactionality | Alembic runs with `transactional_ddl=True`; the precedent production payload (0018) wraps everything in one `BEGIN … COMMIT` | `db/migrations/env.py:41-49`; `docs/verification/capstone_20261130/migration_0018/apply_0018_production.sql` |

### 4.2 Assessment

| Question | Finding | Status |
|---|---|---|
| Additive? | Yes: one new function and nothing else | PASS (VERIFIED) |
| Ownership and SECURITY DEFINER | Runs as its owner. Locally the owner is `cii_migrator` = the table owner, so it is exempt from RLS on those tables (no FORCE) | VERIFIED locally; **production ownership UNKNOWN** |
| EXECUTE / PUBLIC | Local ACL `{cii_migrator=X/cii_migrator,cii_worker=X/cii_migrator}`: no PUBLIC; `cii_app` and `cii_eval` cannot execute | VERIFIED locally (evidence JSON) |
| RLS assumptions | `cii_worker` cannot see evaluation-linked runs (`0014_…sql:452-457`) and has no privilege on `evaluation_result` (`0014:432-437`). The function is how those rows are seen. `cii_worker` has DELETE on the in-scope tables and INSERT on `ingestion_event` (`0013_security.sql:13-44`) | PASS (VERIFIED, test `test_the_worker_role_has_exactly_what_the_job_needs`) |
| Matches documented production schema | Production was at **0018** on 2026-12-01 (`docs/verification/resource_hardening_20261201/RESOURCE_HARDENING_BASELINE.md:7`); 0019's `down_revision` is 0018 | PASS (on prior evidence) |
| Missing prerequisites | None in the chain. Roles `cii_migrator` and `cii_worker` must exist (the bootstrap uses `cii_worker`: `deploy/render.yaml:82-84`) | PASS |
| Could it break existing roles or permissions? | No: no table grant, policy or role changes; `cii_app` is unaffected | PASS |
| Old web code compatible? | Yes. The deployed code (last documented: `43322c9`) never references the function | PASS |
| Guard works | Local rehearsal: **refused** for FORCE RLS on `query_run`, FORCE RLS on `evaluation_result`, and an owner mismatch on `model_usage_ledger` | VERIFIED locally (no CI test: F-5) |
| Reversible? | Yes. Local rehearsal: no dependent objects (`pg_depend` = 0); a guarded down payload returns to 0018 and drops the function | VERIFIED locally |
| Rollback after use | Dropping the function only disables retention; it **does not restore deleted rows** (section 9) | — |
| Ordering and procedure | 0019 must precede any preview or apply. The documented procedure (`DEPLOYMENT_GUIDE.md:131-176`) requires review, a disposable run, a backup and approval | PASS (procedure) / BLOCKED (backup) |
| Version parity | CI and the local rehearsal used PostgreSQL **16**; production is **17.12** (`backup_prod_pre0018_manifest.json` `source.server_version`). Nothing used is version-sensitive (`FOR UPDATE SKIP LOCKED`, `SECURITY DEFINER`, RLS), but PG 17 is not proven | UNKNOWN |

**Residual risk.** A restore built from the logical backups creates the schema "by the repository migrations as
`cii_migrator`" (`FREE_TIER_CAPACITY_REPORT.md:16-17`). It therefore **cannot** reveal production's actual table
ownership, and that must be read from production. If ownership differs, the guard fails the migration closed and the
transaction rolls back. Separately, any future DDL that changes the owner of these tables or sets FORCE RLS must
re-check the function (`DATA_RETENTION_AND_LOGGING.md:92`).

### 4.3 Migration rehearsal checklist (before any production apply)

1. [ ] Owner approves a **fresh** verified logical backup at 0018 (`tools/supabase_logical_backup.py export` +
   `verify-restore`), plus a storage location and deletion date for it (Gate B).
2. [ ] Restore it into a disposable database, preferably **PostgreSQL 17**, built to 0018.
3. [ ] On the restore, apply the exact production payload: guard (revision = `0018`, function absent),
   `SET LOCAL ROLE cii_migrator`, 0019 SQL unchanged, `UPDATE cii_meta.alembic_version … '0018' → '0019'`. Record its
   SHA-256. A template is in `evidence/rehearse_0019_local.py`.
4. [ ] Post-checks on the restore: revision `0019`; `prosecdef = t`; owner = table owner; ACL = `{owner, cii_worker}`
   only; `has_function_privilege('cii_app', …) = f`; row counts and checksums of every table unchanged.
5. [ ] Negative checks on the restore: re-applying the payload is refused, and the guard refuses under FORCE RLS.
6. [ ] Run the CLI **preview** against the restore as `cii_worker` and compare it with the reconciliation SQL
   (section 8.4).
7. [ ] Rehearse the rollback payload (section 9.1) on the restore.
8. [ ] Read-only production pre-checks through the read-only endpoint (authorized separately):
   ```sql
   SELECT version_num FROM cii_meta.alembic_version;                                   -- expect 0018
   SELECT to_regprocedure('cii.visitor_retention_session_protected(uuid)');            -- expect NULL
   SELECT relname, pg_get_userbyid(relowner) AS owner, relforcerowsecurity
     FROM pg_class WHERE oid IN ('cii.query_run'::regclass, 'cii.evaluation_result'::regclass,
                                 'cii.model_usage_ledger'::regclass);                  -- expect cii_migrator, f
   SELECT rolname FROM pg_roles WHERE rolname IN ('cii_migrator', 'cii_worker');       -- expect both
   SELECT job_id, status, payload, requested_by, created_at
     FROM cii.ingestion_job WHERE job_type = 'retention_gc';                            -- expect 0 rows
   ```
9. [ ] Owner approves the payload by SHA-256 and approves the execution window.

---

## 5. Production execution-path assessment

| Question | Finding | Evidence | Status |
|---|---|---|---|
| Render topology | One Free web service `cii-web`, one instance, `autoDeploy: false`. The background worker is commented out as "a paid resource, not authorized" | `deploy/render.yaml:26-41`, `125-141` | PASS (repo); live UNKNOWN |
| Scheduler / cron | None. No scheduler module exists (`cii/platform/jobs/` holds `events, heartbeat, queue, worker`); the runbook confirms no worker or cron | `docs/runbooks/RENDER_UPTIMEROBOT_FREE_RUNBOOK_20261127.md:16` | VERIFIED (repo) |
| Code that enqueues `retention_gc` | None. Enqueue sites: `jobs.py:228,248` (ingest / index) and `catalogue.py:172` (availability). `cii_app` can insert only `availability_refresh` / `submissions_refresh` (`0013_security.sql:47-49`). `cii_worker` could insert one by hand-written SQL | grep; migration | VERIFIED |
| Queued `retention_gc` rows | **0 rows in `cii.ingestion_job` on 2026-11-29 23:12 UTC** (`backup_prod_pre0018_manifest.json`, table `ingestion_job`, `server_count: 0`). Current state UNKNOWN | manifest | UNKNOWN (current) |
| Handler in the deployed app | The last documented deploy is `dep-dc6ftj56e07s73drobtg` = `43322c9` on branch `claude/zen-pascal-ay5u12` (`docs/verification/capstone_20261130/FINAL_CAPSTONE_REPORT.md:65`). That commit has **no** retention code: its `jobs.py:33` says `retention_gc` "has no handler", and the branch head `53eba09` has none either. Production is therefore believed **not** to run the handler, the session-gate fix or the CLI | `git ls-tree 43322c9` | PASS (repo); live UNKNOWN |
| Who can run handlers | The worker leases only job types in its handler table (`cii/platform/jobs/worker.py:103-104`; `queue.py:407`). The only runners are `python -m cii.cli.worker` (the image's `worker` role, not deployed) and the uncalled `_drain_jobs` (F-4) | code | VERIFIED |
| Unexpected activation vectors | All need a deliberate production change: (a) deploying `main` **and** starting a worker (for example `CII_CONTAINER_ROLE=worker` on `cii-web`, which `entrypoint.py:225-233` allows) **and** a queued row with `"dry_run": false`; (b) a hand-written SQL insert by a `cii_worker` holder; (c) someone running the CLI with `--apply --confirm …`. Before 0019 is applied, every path fails closed (undefined function) | code; test `…fails_closed_without_it` | PASS (no automatic path) |
| `dry_run` safe by default | CLI, service and handler all default to preview | section 3 | VERIFIED |
| Omitted parameter → deletion? | No on every current path. The latent contract default is F-1 | section 3 | PASS |
| Confirmation enforced | Yes: an exact string match, checked before the application is built | `cli/retention.py:50-52` | VERIFIED |
| Operator-run CLI supported by the plan? | The plan says the CLI "can be run from an approved environment with the worker database role" (`DATA_RETENTION_AND_LOGGING.md:95`). **No such environment is identified.** The operator environment has no direct PostgreSQL connection (`tools/supabase_logical_backup.py:3-5`), and the CLI is not a console script (`pyproject.toml` `[project.scripts]` has only `cii-preflight`) | files | **BLOCKED** |
| Database role the CLI must use | `cii_worker`. The web's `CII_DATABASE_URL` is `cii_app` (`deploy/render.yaml:93-95`), and with it the preview fails closed (local run: exit 1, `StorageError`). The `cii_worker` URL is already held in Render as `CII_WORKER_DATABASE_URL` (`render.yaml:82-84`) | local run | VERIFIED (locally) |

**No-cost execution options** (none validated; the owner must choose one):

| Option | Use | Cost | Notes |
|---|---|---|---|
| **A. Owner-controlled machine** (recommended) running `python -m cii.cli.retention` from a checkout of the approved SHA | preview **and** apply | $0 | Needs TCP egress to the Supabase **session pooler** (5432; the transaction pooler is refused, `cii/platform/db.py`), the `cii_worker` URL, the Supabase CA **as a file**, and an NTP-synced clock. Not yet tested. |
| B. Supabase Management API SQL endpoint, one transaction: `SET TRANSACTION READ ONLY; SET LOCAL ROLE cii_worker;` then the `_COUNT_ELIGIBLE` SQL from `retention.py:226-246` with a literal cutoff | **preview only** | $0 | The channel used for 0017/0018. It reproduces the counts but is not the CLI, it uses the privileged write endpoint, and it must **never** be used for deletion. Separate authorization. |
| C. Render worker / cron, keep-alive monitors | — | Paid / prohibited | Excluded (ADR-0020; `render.yaml:29`; runbook §2) |
| D. GitHub Actions `workflow_dispatch` | — | Needs production secrets in GitHub | Excluded here: it changes GitHub secrets, which the brief prohibits; it would need its own owner decision |

Whatever runs the CLI, retention is **manual**. ADR-0020's "at least daily" cadence stays unmet until a $0 scheduler is
approved separately.

---

## 6. Data protection and concurrency assessment

### 6.1 Retention semantics

| Property | Implementation | Evidence | Status |
|---|---|---|---|
| Anonymous only | `s.user_ref LIKE 'anon:%'` | `retention.py:163`; seed `user_session` survives | VERIFIED |
| Cutoff | `started = clock.now()` (UTC-aware `datetime.now(UTC)`, `cii/platform/clock.py:23-24`); `cutoff = started − 72 h`; `last_active_at <= cutoff` (boundary inclusive) | `retention.py:499-500`, `164`; tests `boundary_session` (eligible) and `just_after_session` (+1 µs, kept) | VERIFIED |
| Timezone | Aware UTC compared with `timestamptz`; independent of the session TimeZone; no DST effect (fixed 72 h) | as above; local output `cutoff "…+00:00"` | VERIFIED |
| Recent activity | Session kept if any run was created or completed after the cutoff | `retention.py:171-172` | VERIFIED |
| Running query | Kept while any run is `running` | `:170` | VERIFIED, **see risk R-3** |
| Non-UI query | Kept if any run has `origin <> 'ui'` | `:169`; function `0019:23` | VERIFIED |
| Evaluation-linked | Kept via `eval_run_id IS NOT NULL` in the function (invisible to `cii_worker` under RLS) | `0019:24` | VERIFIED |
| `evaluation_result` | Kept via `EXISTS … evaluation_result` in the function | `0019:25` | VERIFIED |
| `model_usage_ledger` | Kept via `EXISTS … model_usage_ledger` in the function (avoids `ON DELETE SET NULL`, `0010_…sql:100`) | `0019:26` | VERIFIED |
| Orphan UI runs | `session_id IS NULL` runs are **never** deleted (outside ADR-0020) | `retention.py:25-28`; test `test_an_orphan_ui_run_survives…` | VERIFIED, **see risk R-4** |
| FK graph | `query_step` / `answer_evidence` cascade (`0010:54,69`); `evaluation_result.query_run_id` has no action (`0011:130`); ledger `SET NULL` (`0010:100`); `query_run.session_id` `SET NULL` (`0010:15`). The protections stop every out-of-policy rewrite | migrations; test assertions on surviving links | VERIFIED |
| Eval guard triggers | `trg_eval_qr/qs/ae_guard` fire on deletion but pass through when `eval_run_id IS NULL` | `0014:357-381`, `414-416` | VERIFIED |

### 6.2 Concurrency

| Property | Mechanism | Evidence | Status |
|---|---|---|---|
| Isolation | `SET TRANSACTION ISOLATION LEVEL READ COMMITTED` on every batch | `retention.py:251`, `437`; test `test_batches_pin_read_committed…` | VERIFIED |
| Batch locking | `FOR UPDATE OF s SKIP LOCKED`, re-check in a new statement, whole sessions only, runs locked with `SKIP LOCKED`, re-check again, delete only sessions whose runs were **all** locked | `retention.py:188-224`, `422-481` | VERIFIED |
| Partial-history guard | Raises and rolls back if a session cannot be deleted after its runs were | `:457-469`; test `test_runs_are_never_committed_without_their_session` (fault injection) | VERIFIED |
| Audit atomicity | Batch event written in the deleting transaction; a failed audit write rolls the batch back | `:471-475`; test `test_a_failing_batch_audit_rolls_the_batch_back` | VERIFIED |
| Dry-run read-only | `SET TRANSACTION READ ONLY`; SELECTs only | `:306-308`; tests `test_a_preview_transaction_cannot_write`; local CLI fingerprint unchanged, 0 events | VERIFIED |
| Retry / partial failure | Committed batches stay deleted and audited; a rerun continues | tests `…stops_between_batches…`, `test_an_interrupted_run…`; local idle rerun deletes nothing | VERIFIED |
| Two cleanups at once | Share the work without double counting | test `test_two_concurrent_cleanups_share_the_work…` | VERIFIED |
| Visitor vs retention | Six two-connection race tests run the real API and real retention service; blocking is observed through `pg_blocking_pids`, not assumed | `tests/integration/test_visitor_retention_race_pg.py` (module docstring; tests at `:412-674`) | VERIFIED (PG 16) |

**What the tests establish, and what they do not.** The race suite deterministically forces the specific
interleavings it names: an uncommitted touch, a commit inside the lock statement's snapshot window, a request blocked by
a deleting or a rolling-back batch, a run inserted inside the lock window, and a return between batches. It does not
prove the absence of every possible interleaving, and it ran only on PostgreSQL 16. I rate concurrency safety as
**strongly evidenced for the enumerated cases, not formally proven.**

### 6.3 Risks and unverified assumptions

| # | Risk | Status |
|---|---|---|
| R-1 | **Deployed code lacks PR #42's session gate.** Old `resolve()` (`43322c9:cii/app_services/sessions.py:339-353`) refuses an expired token before any activity update, so with TTL ≤ 72 h a deletable session can never be in use. If live `CII_API_SESSION_TTL_HOURS` > 72 (allowed up to 720, `cii/config.py:524-525`), a request racing a deletion could be answered without being stored. The default is 24 and `render.yaml` does not set it, but the **live value is UNKNOWN**. Precondition: confirm live TTL ≤ 72, or deploy `main` first. | UNKNOWN |
| R-2 | **Clock skew.** The cutoff uses the clock of the machine running the CLI, while `last_active_at` comes from the web service. A machine clock ahead shortens the period (`DATA_RETENTION_AND_LOGGING.md:87`). Control: compare the printed `started_at` with database `now()` (section 8). | Procedural |
| R-3 | **Stale `running` runs keep sessions indefinitely.** There is no sweeper. Acceptance pass 2 had two out-of-memory restarts (`LIVE_ACCEPTANCE_REPORT.md:24`), so stale `running` rows are plausible in production. They appear in `retained_sessions`; a sweeper would be a new rule. | REQUIRES OWNER APPROVAL |
| R-4 | **Orphan UI runs are retained indefinitely**, outside ADR-0020's clock. | REQUIRES OWNER APPROVAL |
| R-5 | **PostgreSQL 17 parity** is not tested (CI and local runs used 16). | UNKNOWN |
| R-6 | **Preview → apply drift.** Apply recomputes its own cutoff, so it can delete sessions that crossed the cutoff after the preview (`DATA_RETENTION_AND_LOGGING.md:85`). Control: approve a scope as "the preview count plus any newly eligible sessions", or re-preview immediately before apply. | Procedural |

---

## 7. Backup and provider retention evidence

| Item | Evidence | Status |
|---|---|---|
| Supabase managed backups | `GET database/backups` → `backups: []`, `pitr_enabled: false`, Free plan, observed 2026-11-29 (`FREE_TIER_CAPACITY_REPORT.md:9`; `docs/verification/deployment_20261129/DEPLOYMENT_CHECKLIST.md:17`; `DEPLOYMENT_GUIDE.md:212-213`) | VERIFIED (as of 2026-11-29); current UNKNOWN |
| Point-in-time recovery | Off (same evidence) | VERIFIED (as of 2026-11-29) |
| Operator logical backups | Two exports at revision 0017 on 2026-11-29 (21:01 and 23:12 UTC), 46 tables, consistent snapshots; restores verified 46/46 into disposable **PG 16** (`docs/verification/capstone_20261130/backup/*.json`). They contain visitor rows (`chat_session` 29, `query_run` 58, `query_step` 396, `answer_evidence` 365). **No backup exists at 0018 or later.** | VERIFIED (manifests) |
| Location / encryption / deletion of those backups | Not recorded anywhere. The tool writes to an operator-chosen `--out DIR`; no data files are tracked in Git (checked across all history) | **UNKNOWN** |
| ADR-0020 backup rule | "Any backup containing these visitor records is subject to the same 3-day retention requirement" (ADR-0020:32-34). If the 2026-11-29 exports still exist, they hold visitor records older than 3 days | **UNKNOWN → owner action** |
| Render log retention | Not documented (`DATA_RETENTION_AND_LOGGING.md:48`, `:109` blank) | UNKNOWN |
| Supabase log retention | Not documented (`:49`) | UNKNOWN |
| Application logs | Redacted JSON to stderr; no access log (`DATA_RETENTION_AND_LOGGING.md:36-42`). The retention handler logs counts only (`jobs.py:296-307`). Not verified in production | PASS (code); production UNKNOWN |
| Audit records | `cii.ingestion_event` `gc` rows hold counts, cutoff and policy identifiers only (test asserts the key set). They are retained indefinitely, since ingestion-event retention is unapproved (ADR-0020:36-47) | VERIFIED |
| IIT, Qdrant and other processors | Unverified (`DATA_RETENTION_AND_LOGGING.md:44-55`) | UNKNOWN |

**Deleting database records is not deleting every copy.** The retention job removes rows from the live `cii` schema
only. It does **not** reach:
- logical backup files and any restored or disposable copies of them;
- Render and Supabase platform logs;
- the IIT inference services, which receive the question text by design;
- Qdrant request metadata;
- any copy an operator made.

Until each of these is either verified to expire within 3 days or explicitly accepted by the owner, nobody may claim
that visitor history is deleted after 3 days, and the advisory's `verification` flags must stay `false`
(`DATA_RETENTION_AND_LOGGING.md:104`, `114-119`).

**Exact evidence still required:**
1. Current `GET /v1/projects/{ref}/database/backups` output (read-only).
2. The storage location, encryption and existence of the 2026-11-29 exports, and a deletion record if they have been
   deleted.
3. Render's written or documented log retention for the Free plan.
4. Supabase's log retention for the Free plan.
5. IIT's statement on prompt and completion retention.
6. An owner decision reconciling the pre-migration / pre-apply backup with the 3-day rule (section 9.3).

---

## 8. Dry-run procedure (prepared; NOT executed)

### 8.1 Preconditions (all required)

1. Gates A–C are passed (section 10). Migration 0019 is applied in production under its own approval; it is required
   because the preview calls the function.
2. A fresh read-only check shows revision `0019`, the function ACL as in section 4.3 step 4, and **0** `retention_gc`
   rows in `cii.ingestion_job`.
3. Live `CII_API_SESSION_TTL_HOURS` is unset or ≤ 72 (R-1). This matters before apply, and it is cheap to confirm at
   dry-run time.
4. Execution machine (option A): checkout of the approved SHA (`git rev-parse HEAD` recorded), `uv sync --locked`,
   NTP-synced (`timedatectl` or equivalent recorded).

### 8.2 Command (verified against source and run against disposable data in this assessment)

Environment variables. The values come from the owner's secret store and are never typed into shell history:

| Variable | Value | Why |
|---|---|---|
| `CII_DATABASE_URL` | the **`cii_worker`** session-pooler URL (the same value as Render's `CII_WORKER_DATABASE_URL`) | the job's role; `cii_app` fails closed |
| `CII_DATABASE_SSL_ROOT_CERT` | **path** to the Supabase CA PEM file | `sslmode=verify-full` (`cii/platform/db.py:143-151`); the CLI does not read `…_PEM` variables |
| `CII_SEC_USER_AGENT_ORG`, `CII_SEC_USER_AGENT_EMAIL` | the operator's SEC contact (valid email format) | required by `Settings` (`config.py:362-365`); SEC egress stays off by default |
| `CII_ENVIRONMENT` | `production` (optional) | accepted |

```bash
uv run --locked python -m cii.cli.retention
```

The same command from the production image (its default entrypoint has no retention role, `docker/Dockerfile.production:88-89`):

```bash
docker run --rm --entrypoint python --env-file retention.env -v "$PWD/supabase-ca.pem:/run/ca.pem:ro" -e CII_DATABASE_SSL_ROOT_CERT=/run/ca.pem cii:production -m cii.cli.retention
```

Do **not** pass `--apply` or `--confirm`. The default `--batch-size 100` is irrelevant to a preview.

### 8.3 Expected behaviour and output

- One `READ ONLY` transaction of SELECTs plus function calls. No rows change and no audit event is written.
- Exit code `0`. Stdout is a JSON object with the keys `started_at`, `cutoff` (= `started_at` − 3 days, `+00:00`),
  `dry_run: true`, `counts{chat_session, query_run, query_step, answer_evidence}`, `retained_sessions`,
  `pending_sessions: 0` and `batches: 0`. The shape was observed in `evidence/local_rehearsal_results_20261201.json`.
- Failure modes are all non-destructive: exit 2 for configuration, exit 1 with `StorageError` for wrong role, TLS
  failure or a missing function.

**Evidence to preserve** (no secrets, no visitor content):
- The command line with values redacted, the SHA, the `uv.lock` SHA-256, the machine's UTC time and NTP status.
- Stdout, stderr and the exit code.
- Database `now()` read within a few seconds of the run.
- Read-only before/after snapshots of `pg_stat_user_tables.n_tup_del` for `chat_session`, `query_run`, `query_step` and
  `answer_evidence`.
- The count of `cii.ingestion_event WHERE stage = 'gc'`.
- The reconciliation outputs (8.4).

### 8.4 Validating the counts independently (read-only role)

`supabase_read_only_user` reads every row: the backups exported RLS-protected tables in full. It can therefore recompute
eligibility from raw tables without the function. Substitute the CLI's printed cutoff:

```sql
WITH c AS (SELECT TIMESTAMPTZ '<cutoff from CLI output>' AS cutoff),
anon_old AS (SELECT s.session_id FROM cii.chat_session s, c
             WHERE s.user_ref LIKE 'anon:%' AND s.last_active_at <= c.cutoff),
reasons AS (
  SELECT q.session_id,
         bool_or(q.origin <> 'ui')                                   AS non_ui,
         bool_or(q.status = 'running')                               AS running,
         bool_or(q.created_at > c.cutoff OR q.completed_at > c.cutoff) AS recent_run,
         bool_or(q.eval_run_id IS NOT NULL)                          AS eval_linked,
         bool_or(EXISTS (SELECT 1 FROM cii.evaluation_result r WHERE r.query_run_id = q.query_run_id)) AS eval_result,
         bool_or(EXISTS (SELECT 1 FROM cii.model_usage_ledger u WHERE u.query_run_id = q.query_run_id)) AS ledger
  FROM cii.query_run q JOIN anon_old a USING (session_id), c GROUP BY q.session_id),
prot AS (SELECT session_id FROM reasons
         WHERE non_ui OR running OR recent_run OR eval_linked OR eval_result OR ledger)
SELECT
  (SELECT count(*) FROM anon_old)                                                   AS anon_past_cutoff,
  (SELECT count(*) FROM anon_old WHERE session_id NOT IN (SELECT session_id FROM prot)) AS eligible_sessions,
  (SELECT count(*) FROM prot)                                                       AS retained_sessions,
  (SELECT count(*) FROM cii.query_run q WHERE q.session_id IN
     (SELECT session_id FROM anon_old EXCEPT SELECT session_id FROM prot))          AS eligible_runs,
  (SELECT count(*) FILTER (WHERE running) FROM reasons)     AS retained_running,
  (SELECT count(*) FILTER (WHERE non_ui) FROM reasons)      AS retained_non_ui,
  (SELECT count(*) FILTER (WHERE recent_run) FROM reasons)  AS retained_recent_run,
  (SELECT count(*) FILTER (WHERE eval_linked OR eval_result) FROM reasons) AS retained_eval,
  (SELECT count(*) FILTER (WHERE ledger) FROM reasons)      AS retained_ledger,
  (SELECT count(*) FROM cii.query_run, c WHERE session_id IS NULL AND origin = 'ui'
     AND created_at <= c.cutoff)                                                    AS orphan_ui_runs_out_of_scope,
  (SELECT count(*) FROM cii.chat_session WHERE user_ref NOT LIKE 'anon:%')          AS non_anonymous_sessions;
```

The same SQL can be run **before** migration 0019 as a fully read-only estimate (Gate D0).

### 8.5 Safe and unsafe results

| Safe (all must hold) | Unsafe (any one stops the rollout) |
|---|---|
| Exit 0, `dry_run: true`, `batches: 0` | Any `n_tup_del` increase, or any new `gc` event, during the run window |
| `started_at` within 60 s of database `now()` | A cutoff off by more than 60 s, or not exactly 3 days before `started_at` |
| `counts.chat_session` = `eligible_sessions`; `counts.query_run` = `eligible_runs`; `retained_sessions` matches (any mismatch is re-run once and must then match) | An unexplained mismatch with the reconciliation |
| Every retained session explained by a reason column | An eligible session with a non-UI, evaluation or ledger link |
| Plausible against the baseline (98 sessions and 128 runs on 2026-12-01, `RESOURCE_HARDENING_BASELINE.md:22-23`) | `eligible_sessions` > `anon_past_cutoff` |

### 8.6 Approval of the result

The project owner (ADR-0020 authority) reviews the preserved evidence and approves in writing. Only then may a deletion
be considered (Gate E).

---

## 9. Rollback plan

### 9.1 Rolling back migration 0019 itself (before or after use)

- **Documented procedure.** Restore from backup into a new database and repoint (`ROLLBACK_PROCEDURE.md` §4;
  `DEPLOYMENT_GUIDE.md:139-140` calls 0019's down script development-only).
- **Lower-impact alternative** (REQUIRES OWNER APPROVAL, and a documentation update to `ROLLBACK_PROCEDURE.md` §4).
  0019 adds only a function with no dependants, so a guarded transaction suffices:
  1. the guard (revision = `0019`);
  2. `SET LOCAL ROLE cii_migrator`;
  3. `DROP FUNCTION IF EXISTS cii.visitor_retention_session_protected(uuid)`;
  4. `UPDATE cii_meta.alembic_version SET version_num = '0018' WHERE version_num = '0019'`.

  This was rehearsed locally (evidence JSON `rollback_*`). Its effect is that every preview and apply fails closed.
  Application rows are unaffected.

### 9.2 After a deletion has run

Dropping the function does **not** restore deleted rows. The only recovery source is a logical backup taken before the
apply. Restoring visitor rows re-creates data that ADR-0020 says must be gone. A restore is justified only for a
**wrongful** deletion (a row that should have been protected), it is selective (those rows only, through
`json_populate_record` from the backup files), and it needs owner approval. Rehearse a selective restore on the
disposable copy before the first apply.

To stop a running apply: interrupt the CLI. The open batch rolls back; committed batches remain, each audited
(`cli/retention.py:78-85`).

### 9.3 The backup vs. 3-day conflict (REQUIRES OWNER APPROVAL)

A backup taken before migration or apply necessarily contains the very records that are due for deletion. The owner
must approve one of these, in writing:
- (a) keep that backup only for a short, stated window after a verified apply (for example ≤ 72 h), then delete it with
  a deletion record; or
- (b) another documented scheme that satisfies ADR-0020:32-34.

The 2026-11-29 exports must be located and brought under the same decision.

---

## 10. Staged rollout checklist

| Gate | Criterion | Status | Evidence / next action |
|---|---|---|---|
| **A** | Exact merged SHA verified | **PASS** (VERIFIED) | §2 |
| A | Migration reviewed | **PASS** | §4: static review + local PG 16 rehearsal |
| A | No unresolved implementation defects | **PASS** (non-blocking F-1…F-6 open) | §3; recommended follow-up PRs in §11 |
| **B** | Backup evidence obtained | **BLOCKED** | No managed backups; no backup at 0018; take a fresh verified logical backup |
| B | Restore / rehearsal strategy approved | **REQUIRES OWNER APPROVAL** | §4.3 checklist; PG 17 restore preferred |
| B | Rollback limitations documented | **PASS** (this report) / FAIL (repo docs) | §9; `ROLLBACK_PROCEDURE.md` §4 lacks 0019 (F-6) |
| B | Backup retention reconciled with the 3-day rule | **REQUIRES OWNER APPROVAL** | §9.3; locate the 2026-11-29 exports |
| **C** | Approved no-cost execution method identified | **BLOCKED** | §5 option A (or B for preview only); owner designates and validates the machine |
| C | No accidental automatic execution | **PASS** (repo) / UNKNOWN (live) | §5; fresh read-only check of queued jobs and the current deploy |
| C | Operator permissions and confirmation validated | **PASS** (locally) / UNKNOWN (production credential availability) | §3, §5 |
| **D0** | Optional read-only pre-migration estimate (§8.4 SQL) | Not started; needs authorization | Read-only endpoint |
| **D** | Migration state verified through an authorized process | **BLOCKED** (0019 not applied; needs Gates B and C) | §4.3 steps 8–9 |
| D | Dry-run output reviewed | **BLOCKED** | §8 |
| D | Candidate counts and exclusions reconciled | **BLOCKED** | §8.4–8.5 |
| **E** | Named owner approval | **REQUIRES OWNER APPROVAL** | — |
| E | Written deletion scope (count + cutoff, drift rule R-6) | **REQUIRES OWNER APPROVAL** | — |
| E | Approved execution window | **REQUIRES OWNER APPROVAL** | — |
| E | Evidence capture plan | Prepared (§8.3) — **REQUIRES OWNER APPROVAL** | Correlate audit rows by `cutoff` (F-3) |
| E | Recovery and incident plan | Prepared (§9) — **REQUIRES OWNER APPROVAL** | Includes R-1 (TTL) precondition |

No gate has been passed on assumptions. Gate A's "PASS" rests on repository and CI evidence only.

---

## 11. Open blockers and evidence gaps

**Blockers (in order of priority)**

1. **B-1 Backup.** Supabase Free has no managed backup or PITR, and no backup exists at 0018 or later. A fresh
   verified logical backup is required (Gate B).
2. **B-2 Execution environment.** None is validated for a direct `cii_worker` connection. The owner must designate
   option A (or B for preview only) and prove its connectivity with a read-only health check (Gate C).
3. **B-3 Migration 0019 approval.** It is required before any preview. Rehearse on a restored copy, preferably PG 17;
   then the read-only production pre-checks; then owner approval of the payload by SHA-256 (Gate D).
4. **B-4 Backup retention decision.** Reconcile pre-apply backups and the 2026-11-29 exports with ADR-0020's 3-day
   rule (owner).

**Evidence gaps (UNKNOWN)**
- Current Render deploy commit and environment variable *names*, including whether `CII_API_SESSION_TTL_HOURS` is set
  (R-1) and whether `CII_CONTAINER_ROLE` is set.
- Current queued `retention_gc` rows.
- Production ownership and FORCE RLS state of the three tables the function reads.
- Current Supabase backup and PITR status.
- Render, Supabase, IIT and Qdrant log and retention terms.
- PostgreSQL 17 behaviour of the retention suite (R-5).
- Count of stale `running` runs (R-3) and orphan UI runs (R-4).

**Recommended separate, narrowly scoped PRs** (none implemented here; none blocks a dry-run):

| PR | Content |
|---|---|
| Docs | Fix F-6: merged status, backup evidence, a 0019 row in `ROLLBACK_PROCEDURE.md` §4, `autoDeploy`. Document the CLI's required environment (F-2), the `--entrypoint` form, and run correlation by `cutoff` (F-3). |
| Test | An automated negative test for the 0019 guard (F-5), modelled on `evidence/rehearse_0019_local.py`. |
| Hardening (optional) | Remove `_drain_jobs` or exclude `retention_gc` from it (F-4). Optionally give the CLI a run identifier for audit rows (F-3). Amending the sealed contract default (F-1) would need an ADR; the handler's mitigation is adequate meanwhile. |
| CI (optional) | A PostgreSQL 17 matrix leg for `postgres-tests` (R-5). |

---

## 12. What was NOT executed

- No connection to production Supabase/PostgreSQL, Render, Qdrant, IIT or SEC. Proxy credentials for
  `api.supabase.com` and `api.render.com` were available and **not used**.
- Migration 0019 was **not** applied to production. No production DDL, DELETE, UPDATE, TRUNCATE or cleanup.
- No retention worker was started, enabled or scheduled; no `retention_gc` job was created; no scheduler, cron or
  keep-alive was added.
- No change to Supabase, Render, Qdrant or GitHub settings or secrets; no deploy or restart.
- No PR was merged or created; PR #25 was not touched; no sealed document, approved ADR or historical evidence was
  edited.
- **What *was* executed, locally only, on a disposable PostgreSQL 16.15 on 127.0.0.1 that was deleted afterwards:**
  - the retention, race and session test suites;
  - the 0019 rehearsal (`evidence/rehearse_0019_local.py`);
  - the CLI preview, the refusal cases and **one apply against seeded throwaway rows**
    (`evidence/seed_cli_local_db.py`), to confirm the CLI's real behaviour.

  Results are in `evidence/local_rehearsal_results_20261201.json`.

---

## 13. Final decision

## BLOCKED — ADDITIONAL EVIDENCE REQUIRED

**Why.** The code and migration are ready on every check this assessment could perform, and no code change is needed
to reach a production dry-run. The dry-run itself cannot yet proceed safely:
- it requires migration 0019 in production, which requires a fresh verified backup and owner approval;
- there is no validated, no-cost environment from which the `cii_worker` CLI can reach production;
- the live state (deploy, queued jobs, ownership, TTL, backups) rests on evidence 1–2 days old or on none.

"Not ready" would wrongly imply a defect to fix. "Ready for owner approval" would skip evidence the owner needs before
approving anything.

**Remaining actions, in priority order**

1. Owner authorizes **read-only** production checks (Supabase read-only endpoint and Render GET): §4.3 step 8 queries;
   backups/PITR status; current deploy commit; environment variable names (TTL, `CII_CONTAINER_ROLE`).
2. Owner designates the execution environment (§5 option A) and proves it with a read-only health check using the
   `cii_worker` URL and CA file.
3. Owner decides backup retention (§9.3) and locates or disposes of the 2026-11-29 exports.
4. Take a fresh verified logical backup at 0018, restore it (PG 17 preferred), and run the §4.3 rehearsal, including
   the CLI preview and reconciliation on the restore.
5. Optional Gate D0: the read-only reconciliation SQL (§8.4) on production, before migrating.
6. Owner approves the 0019 payload (SHA-256) and the window; apply; post-checks.
7. Run the production dry-run (§8); review it against §8.5; owner approves in writing.
8. Gate E: written deletion scope, window, evidence plan and incident plan, then (separately) the first apply.
9. In parallel, non-blocking: the docs, test and optional hardening PRs of §11; owner decisions on R-3 and R-4; provider
   retention evidence before any change to the visitor advisory.
