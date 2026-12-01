# CII: final engineering stabilization report

| | |
|---|---|
| Date | 2026-12-01 |
| Repository | `kallolbmahapatra-dot/us-chemical-industries-intelligence` |
| Audited `main` HEAD | `68497f61f32e312f1c4065b3e44ec32a343b927d` (merge of PR #42) |
| Report branch | `claude/zen-bardeen-bfjsyz` (based on that HEAD) |
| Deployed commit (Render, read live) | `43322c9dae1d…` on `claude/zen-pascal-ay5u12`, deploy `dep-dc6ftj56e07s73drobtg`, live since 2026-11-30 04:44 UTC |

Every statement below is labelled with its evidence. **Verified** means executed or read live during this audit.
**Documented** means read from repository documents and not re-executed here.

---

## 1. Executive summary

- **PR #43 is fixed and green.** Head `aeb8fc0` passes every CI job (run `46722043386`). It also passes locally on PostgreSQL 16.15 and **17.12**. The six guard tests catch the regressions they claim to catch: each guard mutation fails exactly the expected cases. The role-leak fix (`SET LOCAL ROLE`) is correct for the actual transaction lifecycle. No code change was needed. It is **ready to merge on your approval**; it is not merged.
- **PR #42 (merged) holds up under re-audit.** The retention code on `main` matches the approved policy item by item, and I found no defect in it.
- **Defects found and fixed in three focused PRs, all with CI evidence:**
  - [#44](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/44): `main` was never validated after a merge, and CI tested only PostgreSQL 16 while production runs 17.12.
  - [#45](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/45): `.env.example` omitted four settings that `Settings` reads.
  - [#46](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/46): stale and contradictory retention, backup and rollback docs.
- **The repository is code-consistent.** Unit tests, PostgreSQL tests on both majors, lint, strict mypy, contracts, secret scan, dependency audit and the production image all pass. **Production operation of visitor retention is still blocked**, by backup, migration-approval, execution-environment and deployment decisions that only the owner can make (section 12).
- **Two time-sensitive owner items:**
  1. The two 2026-11-29 production exports contain the visitor-history tables. They pass ADR-0020's 3-day limit at **2026-12-02 21:01 UTC**, and their storage location is not recorded.
  2. Production has **no backup of its current state**: the last export is revision 0017 at about 107 MB, while the database is now revision 0018 at 449.6 MB. The Free plan has no PITR.
- **Nothing was merged, deployed, migrated, deleted, scheduled or reconfigured in production.** The only production contact was read-only: one metadata `SELECT` through Supabase's read-only SQL role, and `GET` requests to Render (section 13).

---

## 2. Repository HEAD and branches

| Item | Value | Evidence |
|---|---|---|
| `main` | `68497f6` | `git fetch`; `GET /pulls/42` → `merge_commit_sha` |
| CI on `main` HEAD itself | **none**: 0 check runs; no workflow run has ever been recorded on branch `main` | `GET /commits/68497f6/check-runs` → `total_count: 0`; `GET /actions/runs?branch=main` → 0 |
| Deployed branch `claude/zen-pascal-ay5u12` | `53eba09`, an ancestor of `main`. `main` is 42 commits ahead: PR #42 plus one owner-decisions document. | `git merge-base --is-ancestor`; `git log` |
| Code delta of the deployed branch tip vs the deployed commit `43322c9` (`cii`, `app`, `db`, `docker`) | none | `git diff --stat 43322c9 origin/claude/zen-pascal-ay5u12` |
| Open PRs | #43, #44, #45, #46; #25 (draft, untouched) | `GET /pulls?state=open` |
| Branch protection on `main` | unavailable (HTTP 403, "Upgrade to GitHub Pro"); `protected: false`; no required checks | `GET /branches/main` |

---

## 3. PR #43: final state

| Item | Value |
|---|---|
| Head | `aeb8fc0fc3580193d8b5932f23397fc6107bfd17` (the same as the previously reported follow-up commit) |
| Commits | `18b1566` (tests), `aeb8fc0` (harness fix) |
| Base | `main` `68497f6` (merge-base equals current `main`) |
| Diff | `tests/integration/test_visitor_retention_pg.py` only, +65 lines. Test-only. |
| Mergeable | `clean` |
| Reviews / review threads / comments | none |
| Description | updated with the verified evidence below |
| Recommendation | **Merge on owner approval.** Not merged. |

### 3.1 What failed originally and why the follow-up is correct

Run `46716382962` on `18b1566` failed in three ways:

1. **Ruff `SIM117`.**
2. **The three `owner` cases:** `must be able to SET ROLE "cii_worker"`. The session-level `SET ROLE cii_migrator` survived the commit on the pooled connection, so the next `ALTER TABLE … OWNER TO cii_worker` ran as `cii_migrator`.
3. **The three `force_rls` cases:** `psycopg.errors.RaiseException` where only `DBAPIError` was expected. The guard has one message for both conditions, so the message text was correct. Only the exception type was wrong.

The follow-up `aeb8fc0` uses `SET LOCAL ROLE`, catches `(DBAPIError, RaiseException)`, and merges the context managers.

### 3.2 Verification of the eight required properties

| # | Property | Evidence | Result |
|---|---|---|---|
| 1 | Fails for the intended reason | `match=` requires the guard message. The design is differential: only the injected property differs between the failing attempt and the succeeding one. The mutations in 3.3 prove each case depends on its own guard clause. | VERIFIED |
| 2 | Revision stays 0018 | asserted in each case | VERIFIED |
| 3 | No function left behind | `to_regprocedure(...) IS NULL` asserted | VERIFIED |
| 4 | No unintended schema or data change | Failed upgrade rolls back as one transaction (transactional DDL). The restored state then upgrades cleanly. | VERIFIED |
| 5 | Prerequisite restored correctly | the restore, then upgrade to 0019 with the function present | VERIFIED |
| 6 | Valid migration then reaches 0019 | asserted | VERIFIED |
| 7 | No role leak across pooled connections or transactions | Diagnostic on one pooled backend (same PID for every block). `current_user` = `cii_migrator` for the whole `engine.begin()`, including after Alembic returns: `in_transaction=True`, because Alembic treats the caller's transaction as external and does not commit. It is back to `postgres` after both commit and rollback. | VERIFIED |
| 8 | Catches the real exception without masking | The runner executes SQL on the raw psycopg connection (`cii/platform/migrations.py::execute_script`), so the guard surfaces as unwrapped `psycopg.errors.RaiseException`. An unrelated `DBAPIError` fails `match=` and therefore fails the test. | VERIFIED |
| – | Cleanup safe if an assertion fails | Each test gets its own database cloned from the session template, dropped in the fixture `finally` (`tests/integration/conftest.py:52-60`). `engine.dispose()` runs in the test's `finally`. | VERIFIED |
| – | Mirrors production apply mechanics | Production applied 0018 as `BEGIN; guard; SET LOCAL ROLE cii_migrator; <sql>; COMMIT` (`docs/verification/capstone_20261130/migration_0018/apply_0018_production.sql`), the same role and transaction pattern as the harness | VERIFIED (read) |

### 3.3 Mutation check (each mutation reverted afterwards)

| Mutation | Expected failures | Actual |
|---|---|---|
| Guard drops `OR c.relforcerowsecurity` | 3 `force_rls` | 3 `force_rls` failed, 3 passed |
| Guard drops `c.relowner <> fn_owner` | 3 `owner` | 3 `owner` failed, 3 passed |
| `RAISE EXCEPTION` → `RAISE NOTICE` | 6 | 6 failed |
| Harness back to session `SET ROLE` | role-leak cases | 3 `owner` failed (reproduces the original CI failure) |

## 4. PR #43: test and CI evidence

| Run | Where | Command | Result |
|---|---|---|---|
| CI `46722043386` / `postgres-tests` | GitHub, PostgreSQL 16 | `uv run --locked python -W error -m pytest -W error` | **6014 passed, 0 skipped** |
| CI `46722043386` / `unit-tests` | GitHub | the same without a database; `ruff check cii app tests tools api_contract`; `mypy cii` | **5817 passed, 197 skipped**; ruff "All checks passed!"; mypy "no issues found in 244 source files" |
| CI `46722043386` / `production-image`, `security-scans` | GitHub | – | success |
| Local: six cases one at a time | PostgreSQL 16.15 | `pytest "…::test_migration_0019_refuses_invalid_table_owner_or_force_rls[<id>]"` | 6 × 1 passed |
| Local: full suite | PostgreSQL **16.15** | as CI | **6014 passed, 0 failed, 0 skipped** |
| Local: full suite | PostgreSQL **17.12** (`postgres:17-alpine`) | as CI | **6014 passed, 0 failed, 0 skipped** |
| Local: no database | – | as CI | 5817 passed, 197 skipped. All 197 skips are "CII_TEST_DATABASE_URL is not set". No `xfail` exists. |
| Local: lint and types | – | `ruff check …`; `mypy cii` | clean; clean |

Runtime: Python 3.12.3, uv 0.11.32 (`uv sync --locked --extra dev --extra tokenizer --extra ui`), pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, Docker 29.9.3.

---

## 5. PR #42 retention implementation: verification on `main`

Files: `cii/platform/retention.py`, `cii/app_services/jobs.py::retention_gc`, `cii/cli/retention.py`, migration 0019 (SQL, down SQL, wrapper), `cii/platform/jobs/events.py::insert_event`, and the tests.

| Policy requirement | Implementation | Test(s) | Result |
|---|---|---|---|
| Anonymous `anon:` sessions only | `s.user_ref LIKE 'anon:%'` in the single predicate `_SESSION_ELIGIBLE` | `test_preview_equals_apply_and_only_qualifying_history_is_deleted` | VERIFIED |
| `last_active_at <= cutoff`, cutoff = start − 3 days | `VisitorRetentionService.run`: `started - timedelta(days=3)` | same | VERIFIED |
| Protect running or recent runs | `status = 'running' OR created_at > cutoff OR completed_at > cutoff`. `'running'` is the only non-terminal `query_run.status` (0010 CHECK). | same + race tests | VERIFIED |
| Protect non-UI and evaluation-origin runs | `origin <> 'ui'` (also inside the function, for rows RLS hides) | same | VERIFIED |
| Protect `eval_run_id`, `evaluation_result` and `model_usage_ledger` references | `SECURITY DEFINER` function, because `cii_worker` cannot see these rows | `test_the_worker_role_has_exactly_what_the_job_needs` | VERIFIED |
| Orphan UI runs out of scope | runs are selected only via chosen sessions | `test_an_orphan_ui_run_survives_preview_and_apply_with_its_children` | VERIFIED |
| Session and history deleted atomically | one transaction per batch. A session goes only when all of its runs are locked by the batch; `removed != len(whole)` raises and rolls back. | `test_every_batch_deletes_whole_sessions…`, `test_runs_are_never_committed_without_their_session`, `test_a_session_with_a_run_held_by_another_transaction_is_left_whole` | VERIFIED |
| Audit transactional with deletion | `insert_event(connection, …)` on the batch connection | `test_a_failing_batch_audit_rolls_the_batch_back` | VERIFIED |
| Preview read-only, no audit | `SET TRANSACTION READ ONLY`; `run(dry_run=True)` returns before any event write | `test_a_preview_transaction_cannot_write`, `test_batches_pin_read_committed_and_previews_are_read_only` | VERIFIED |
| Worker deletes only on JSON `false` | `job.payload.get("dry_run") is not False` | `test_the_worker_job_deletes_only_on_the_json_boolean_false`, `test_the_worker_job_previews_by_default…` | VERIFIED |
| CLI apply needs the exact phrase | `CONFIRMATION = "DELETE VISITOR HISTORY OLDER THAN 3 DAYS"`, checked before the app is built | `tests/unit/test_retention_cli.py` (7 tests) | VERIFIED |

Specific questions:

- **Does preview need 0019?** Yes. The preview's `_COUNT_ELIGIBLE` calls `cii.visitor_retention_session_protected`. Without it, preview and apply both error, so they fail closed (`test_migration_0019_downgrades_and_reapplies_and_the_job_fails_closed_without_it`).
- **Worker access, role and ACL.** `EXECUTE` is granted to `cii_worker` only; `PUBLIC` is revoked. Diagnostic ACL: `{cii_migrator=X/cii_migrator, cii_worker=X/cii_migrator}`. `cii_app` is refused with SQLSTATE 42501 (tested).
- **Function owner vs table owners.** The guard enforces `relowner = proowner` and no FORCE RLS. **Production (read live):** `query_run`, `evaluation_result` and `model_usage_ledger` are all owned by `cii_migrator`, with `relforcerowsecurity = false`. So 0019 applied as `cii_migrator` would pass its guard.
- **`search_path` and qualification.** The function pins `SET search_path = pg_catalog, pg_temp` and qualifies every table as `cii.`. The service's SQL qualifies every object. Safe.
- **Missing function fails closed.** Yes (above).
- **Downgrade removes only its own function.** `DROP FUNCTION IF EXISTS cii.visitor_retention_session_protected(uuid)`, by exact signature.
- **Locking.** `FOR UPDATE OF s SKIP LOCKED`, then a re-check, then the runs are locked, then a second re-check, under pinned `READ COMMITTED`. This is covered by 11 single-connection concurrency tests and 6 two-connection race tests, which passed on PostgreSQL 16 and 17.

**Known limitations (documented, accepted, still true):**

- Cutoff from the CLI or worker clock vs `last_active_at` from the web clock. The operator needs an NTP clock.
- The TTL>72h race caveat: production leaves `CII_API_SESSION_TTL_HOURS` unset (24h default, read live as a name only), so it does not apply today.
- No index on `last_active_at`, or on the `query_run_id` columns that are referenced.
- A session that always fails stops every run at the same place.
- CLI audit rows carry `job_id` NULL.
- The guard is checked only when 0019 is applied.

**Latent hazards, left unchanged on purpose:**

- `RetentionGcPayload.dry_run` defaults to `False` in the sealed contract. The handler ignores that default, and no code enqueues `retention_gc` (`grep`: only the job-type mapping).
- `_drain_jobs` in `cii/deploy/bootstrap_role.py` would run queued jobs. It has no caller since `8d31cad` (2026-11-29).

**No defect found in PR #42. No change made.**

---

## 6. Confirmed defects and fixes (issue and PR register)

| ID | Finding | Severity | Validation evidence | Fix | PR | CI status (latest head) | Remaining action |
|---|---|---|---|---|---|---|---|
| F-01 | Migration 0019 guard (owner / FORCE RLS) had no automated negative test | P3 | the post-merge assessment F-5; no test matched before #43 | 6 PostgreSQL cases (test-only) | [#43](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/43) `aeb8fc0` | **success** run `46722043386` | owner merge approval |
| F-02 | CI never validates commits on `main`; no `workflow_dispatch`; `main` HEAD has 0 checks | P3 | `check-runs total_count: 0`; workflow triggers | `push: main`; a per-commit (SHA) concurrency group and no cancellation on `main`; `workflow_dispatch` | [#44](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/44) `4cdd91e` | **success** run `46732883698` | owner merge approval |
| F-03 | CI tests PostgreSQL 16 only; production runs 17.12 | P2 | `python-ci.yml:77`; live `server_version = 17.12` | `postgres-tests` matrix 16 + 17, `fail-fast: false` | #44 `4cdd91e` | **success** run `46732883698`: PG17 6012 passed, PG16 6012 passed | owner merge approval |
| F-04 | `.env.example` omits 4 variables `Settings` reads, while a test docstring claims it lists "every" one | P3 | diff of `CII_*` literals in code vs the file; the new test fails on the old file with exactly those 4 | add them (empty = default; Settings shown equal); test derived from `cii/config.py` | [#45](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/45) `36dc81a` | **success** runs `46732932363` (PR), `46732917319` (push) | owner merge approval |
| F-05 | Retention doc says "not merged" / "hardening branch"; CLI prerequisites undocumented | P3 | `DATA_RETENTION_AND_LOGGING.md` §1, §5; CLI exit 2 without the SEC UA variables (reproduced) | doc reconciliation | [#46](https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence/pull/46) `e03563d` | **success** run `46733131981` | owner merge approval |
| F-06 | `BACKUP_AND_RECOVERY.md:3` says "No backup has been taken and no restore has been tested", contradicting the capstone evidence | P3 | the 0017 manifests plus two restore verifications (46/46) | status rewritten from the evidence, including what is missing | #46 `e03563d` | **success** run `46733131981` | owner merge approval |
| F-07 | `ROLLBACK_PROCEDURE.md` §4 has no `0019` row | P3 | migration files | row added | #46 `e03563d` | **success** run `46733131981` | owner merge approval |
| F-08 | **No backup of production's current state.** The last export is revision 0017 (~107 MB, 2026-11-29); production is 0018 at 449.6 MB. Supabase Free: no managed backups, no PITR. | **P0** (critical production blocker: ADR-0019 condition 3 and the 0019 procedure require a verified backup first) | manifests (`database_bytes`); live `pg_database_size`; live revision | – (owner operation) | – | – | **Owner:** take and restore-verify an export at 0018 (ideally on PostgreSQL 17) and record its location |
| F-09 | **The 2026-11-29 exports contain the visitor-history tables** and pass 3 days old at **2026-12-02 21:01 / 23:12 UTC**. Their location and retention are not recorded. | **P0** (data protection, deadline) | manifests (row counts by table); ADR-0020 backup clause | – (owner decision) | – | – | **Owner:** locate them, including derived copies (for example the D06 benchmark cache, `$D06_CACHE`); delete or document a dated exception. This conflicts with F-08, so take the new backup first. |
| F-10 | `CII_WORKER_DATABASE_URL` (the `cii_worker` credential, which can delete visitor history) is set on the **web** service, though only the bootstrap role reads it | P2 (least privilege) | Render `GET /env-vars` (names only); `cii/deploy/bootstrap_role.py:478` is the only reader | – (production config) | – | – | **Owner:** remove it from `cii-web` between bootstrap runs |
| F-11 | Production database at 449.6 MB of the 500 MB Free quota (~90%) | P2 (capacity) | live `pg_database_size = 449,640,115` | – | – | – | **Owner:** decide the capacity plan before further ingestion |
| F-12 | `main` unprotected; no required checks (not available on the current plan) | P3 (process) | `GET /branches/main` | – | – | – | **Owner decision:** paid plan or public repository |
| F-13 | No `EvaluationRunner`: the 80-case and 20-case suites cannot run in the application | P3 (known gap) | only the contract exists (`cii/contracts/evaluation.py`); documented in `FULL_APPLICATION_OPEN_ISSUES_AND_OWNER_DECISIONS.md:45-46` | not changed: a feature, not a stabilization fix | – | – | owner prioritisation |
| F-14 | `DEPLOYMENT_GUIDE.md` §11 (G8) says unenforced retention "blocks launch", while the site is public under ADR-0019 | P3 (governance) | README "Deployed"; Render live | not changed: an owner decision | – | – | **Owner:** state whether G8 item 2 is waived or the site must change |
| F-15 | Latent: contract `dry_run` default `False`; dead `_drain_jobs` | P3 | section 5 | intentionally unchanged: sealed contract and dead code, both documented, no live path | – | – | keep the "inspect queue before any worker" rule |
| F-16 | Runbook says `autoDeployTrigger: "off"`, `render.yaml` says `autoDeploy: false` | P3 | the assessment F-6 | unchanged: `render.yaml` is documentation-only, and Render reports `autoDeploy: no`, consistent with both | – | – | none |

### Independent review of the new PRs (brief step 7)

A separate reviewer, given only the diffs, checked #44, #45 and #46. It re-ran the new tests against both the old and the new files, and the full suite on a throwaway PostgreSQL 17.12 (6012 passed). Every finding was validated against the repository before anything was changed. Each fix was committed with its own CI.

| PR | Review finding | Validated | Fix |
|---|---|---|---|
| #44 | "every commit on `main` keeps a result" was false: a concurrency group keeps one pending run and drops it when a third is queued | yes (GitHub concurrency semantics) | per-SHA group on `main`, `4cdd91e` |
| #44 | the concurrency test checked substrings and accepted an always-cancel expression | yes | the test now asserts exact expressions |
| #44 | the check is renamed to `postgres-tests (PostgreSQL 16/17)` | yes; no required checks exist; older evidence docs name past runs correctly | no change |
| #45 | "Empty = none" is wrong for the bootstrap (it falls back to `config/discovery_seed_issuers.v1.yaml`) | yes, `cii/cli/bootstrap.py` | comment corrected, `36dc81a` |
| #46 | backup doc kept "could not be verified" and a blank plan field, though Free has no backups or PITR is recorded | yes, `FREE_TIER_CAPACITY_REPORT.md` | stated, `e03563d` |
| #46 | `*_PEM` claim: `cii/deploy/validate.py` also materializes PEM | yes | reworded |
| #46 | the `cii_app` preview refusal is an inference (the test calls the function directly) | yes | reworded |
| #46 | the D06 benchmark cache may hold a copy of the 2026-11-29 export | yes, `tools/d06_benchmark/README.md` | named |
| #46 | "PostgreSQL 17 not in CI yet" goes stale once #44 merges | yes | points to #44 |

Issues raised by the earlier post-merge assessment (unmerged branch `claude/zealous-wright-28uq7t`, commit `1a085fe`):

- F-5 → F-01.
- F-6 → F-05/F-06/F-07 (and F-16 left).
- F-2 → documented in #46.
- F-1 and F-4 → F-15.
- F-3 → documented in #46.

---

## 7. Tests added

| PR | Test | Fails before / passes after |
|---|---|---|
| #43 | `test_migration_0019_refuses_invalid_table_owner_or_force_rls` ×6 | no test existed before; mutation-checked (section 3.3) |
| #44 | `tests/unit/deploy/test_ci_workflow.py` (4 tests: `main` push, dispatch, the exact per-commit concurrency group and cancel expressions on `main`, PG17 in the matrix) | all 4 fail on `main`'s workflow and pass on the new one; the concurrency test also fails on the PR's first commit |
| #45 | `test_the_example_environment_file_lists_every_variable_settings_reads` | fails on the old `.env.example` (exactly the 4 names) and passes on the new one |

## 8. Full test and build results

| Scope | Commit | Environment | Command | Passed / failed / skipped |
|---|---|---|---|---|
| Unit | #43 `aeb8fc0` | CI `46722043386` | `pytest -W error` | 5817 / 0 / 197 |
| PostgreSQL | #43 `aeb8fc0` | CI, PG 16 | same + `CII_TEST_DATABASE_URL` | 6014 / 0 / 0 |
| PostgreSQL | #43 `aeb8fc0` | local PG 16.15 | same | 6014 / 0 / 0 |
| PostgreSQL | #43 `aeb8fc0` | local PG **17.12** | same | 6014 / 0 / 0 |
| Unit | #44 `4cdd91e` (first head `8d7a387`: run `46728993487`, same counts) | CI `46732883698` | same | 5821 / 0 / 191 |
| PostgreSQL | #44 `4cdd91e` | CI `46732883698`, PG 16 and **PG 17** | same | 6012 / 0 / 0 on each |
| Unit / PostgreSQL | #45 `36dc81a` (first head `451d86d`: run `46729220467`, same counts) | CI `46732932363` | same | 5818 / 0 / 191; 6009 / 0 / 0 |
| Unit / PostgreSQL | #46 `e03563d` (docs-only: the code is `main`'s; first head `ae878d6`: run `46729925964`) | CI `46733131981`, all 4 jobs green | same | 5817 / 0 / 191; 6008 / 0 / 0 |
| Ruff, strict mypy, contract export `--check`, compose `config` | every head above | CI `unit-tests` | as in the workflow | pass |
| Production image build | `main` `68497f6` | local Docker 29.9.3 (proxy CA passed as a BuildKit secret, as the Dockerfile supports) | `docker build -f docker/Dockerfile.production` | success |
| Image: non-root, no secret or test files | `68497f6` | local | CI's checks | uid 10001; none found |
| Image: unsafe-config guard | `68497f6` | local | `… check` with internal routes on | exit **78** (expected) |
| Image: web role probes and clean stop | `68497f6` | local | CI's smoke step | healthy in ~6 s; `validate public`: 7 checks, 0 failures (excluding `https_certificate`); SIGTERM exit 0 |
| Image: retention CLI present | `68497f6` | local | `python -c "import cii.cli.retention"` | importable |

Arithmetic check: `main` alone has 5817 unit tests (+191 database-gated skips) and 6008 PostgreSQL tests. PR #46's run confirms this directly, because #46 changes only docs. Each PR adds exactly its new tests: #43 +6, #44 +4, #45 +1.

Known exclusions: none in the suites. The 191/197 skips in the unit job are exactly the database-gated tests, which run in the PostgreSQL job. Live provider checks (`cii.preflight`, live IIT, Qdrant and SEC calls) are never run in CI by design. They were **not run here either: BLOCKED** (no provider credentials in this environment, and none should be used without authorization).

## 9. Security findings

| Check | Result |
|---|---|
| `pip-audit 2.10.1 --require-hashes` on the hash-locked export (2,201 lines) | **No known vulnerabilities** |
| `gitleaks 8.30.1` (checksum verified), full history, 342 commits | **no leaks** |
| `gitleaks`, working tree (clean `git archive` of HEAD, run from its root like CI) | **no leaks**. The 2 hits in my first local scan were a third-party source map inside the untracked `.venv/`; the 10 hits in a scan from an absolute path were the anchored allowlist failing to match. Both are local artefacts, not repository findings. |
| Retention least privilege | the function is `cii_worker`-only; `cii_app` gets 42501; the worker cannot read `evaluation_result` (tested) |
| Production configuration | F-10: the worker credential sits on the web service |
| Session and API boundary (live, local process) | the advisory gate refuses research before acceptance (403 `ADVISORY_REQUIRED`); without providers, research answers 503, never a fabricated answer |

## 10. Architecture and configuration findings

- **Startup and configuration.** `Settings.from_env` validates and fails closed: missing SEC User-Agent → `ConfigurationError`; the production guard refuses unsafe settings with exit 78. `.env.example` was incomplete (F-04, fixed in #45). `ENVIRONMENT_VARIABLES.md` documents all 91 variables the code reads.
- **Health and readiness.** `/health/live`, `/health/ready` (per-component `not_configured` / `ok`) and `/api/v1/health` all behave as documented (exercised live, locally).
- **Migrations.** The fresh-database path 0001→0019 is built from empty for every PostgreSQL test session, on 16 and 17. The upgrade path 0018→0019 and 0019's downgrade and re-apply are tested. Sealed 0001–0014 are byte-checked by a test. Revision chain: 0019's `down_revision = "0018"`.
- **Retrieval configuration vs the approved decisions** (`AMB-08 CURRENT_DECISION_REGISTER.md` D07/D12): the code defaults match (IIT BGE-small 384 dimensions, Qdrant full-text BM25 over `lexical_text`, no default dense layout, which stays a gate). No contradiction found. Live Qdrant and IIT behaviour was **not** re-tested (BLOCKED: credentials).
- **Evaluation datasets.**
  - The 80-case base dataset (`docs/evaluation/evaluation_dataset.json`, frozen) matches its sealed SHA-256 in `SHA256SUMS.json`.
  - The 20-case forward-looking extension and the owner-approved errata v1.0.2 are present.
  - No runner exists (F-13), so no evaluation score can be claimed. None is claimed.
  - The "220-case robustness suite" appears in `pr5-integration-persistence-foundation.md` as a **proposal** (`QU-D-11`); no dataset file for it exists in the repository.
- **Core workflow on synthetic data (executed):** `tools/dev_synthetic_backend.py` (the real composed backend over offline synthetic providers): session → advisory acceptance → research question → poll → `outcome: answered`, 3 citations, 6 agent steps.

## 11. Production readiness assessment

The repository is **code-consistent and verified at the test, image and synthetic end-to-end level**. Production is a separate question.

| Production fact | Status | Source |
|---|---|---|
| Deployed: Render Free `cii-web`, one web service, commit `43322c9` (pre-PR #42) | VERIFIED (live read) | Render API |
| Database: Supabase PostgreSQL 17.12, revision 0018, 449.6 MB of 500 MB | VERIFIED (live read-only) | Supabase read-only SQL |
| Migration 0019 applied | **No**: the function does not exist | live read-only |
| 0019 guard prerequisites in production (owner `cii_migrator`, no FORCE RLS) | satisfied | live read-only |
| Queued `retention_gc` jobs | **none** (0 rows in any status); no queued or running jobs of any type at about 19:50 UTC | live read-only |
| Worker / cron resource | **none exists** (one `web_service`; `render.yaml` worker commented out) | Render API, `deploy/render.yaml` |
| Backup of the current state | **none** (F-08) | manifests vs live |
| Production retention preview or apply | **never run** | – |
| Live answer quality | documented as accepted on 2026-11-30 (15+9 questions, `LIVE_ACCEPTANCE_REPORT.md`); **not re-verified here** | documented |

**Visitor retention is not operable in production.** That requires all of these:

1. The deployed code must contain PR #42.
2. Migration 0019 must be applied, after a backup.
3. There must be an execution path: either a validated CLI environment, or a worker, which Free does not offer.
4. The backup-retention conflict must be resolved.

## 12. Outstanding blockers, owners and actions

Section 6 of the brief: ten items reconciled with fresh evidence.

| # | Item | Current evidence | Status | Owner action |
|---|---|---|---|---|
| 1 | 0019 not confirmed applied | live: revision 0018, function absent | **Confirmed not applied** | approve the 0019 apply (after 2 and 4) |
| 2 | Preview needs 0019 | code (`_COUNT_ELIGIBLE` calls the function) + test | **Confirmed** | apply 0019 before any preview |
| 3 | Exports at 0017, not 0018/0019 | manifests: both 0017; live revision 0018 | **Confirmed** | take a new export at 0018 (F-08) |
| 4 | Backup location, retention, restore | restore verified twice, into a **disposable PG 16 only**, never into production. Location and retention **not recorded**. | Partially resolved | record the location; reconcile with the 3-day rule by 2026-12-02 21:01 UTC (F-09) |
| 5 | PG 16 rehearsal vs 17.12 production | full suite on **17.12: 6014 passed** locally, and **6012 passed** in CI (PR #44, run `46732883698`). The restore check is still on 16. | Test-level parity **verified**; restore on 17 not done | merge #44; run the next restore check on 17 |
| 6 | Operator CLI path | requirements traced to code and documented (#46). No environment identified or tested. | **BLOCKED** | choose a machine with egress to the session pooler (5432), the `cii_worker` URL, the CA file and NTP |
| 7 | Worker / scheduler not active | live: no worker or cron service | **Confirmed** | none needed unless automated runs are wanted |
| 8 | Render Free has no worker or cron | live plan `free`; one `web_service` | **Confirmed** (live plan). Render's product catalogue not re-checked. | a paid resource is an owner decision (ADR-0019 condition 2) |
| 9 | Queued `retention_gc` jobs | live: **0** in any status | **Resolved for now** (point in time) | re-run the same read-only check immediately before any worker ever starts |
| 10 | Doc discrepancy on backups | fixed in #46 | Fixed (pending merge) | merge #46 |

**Recommended next actions, in dependency order:**

1. Merge #43, #44, #45, #46.
2. Take an export at 0018 and restore-verify it (on 17).
3. Resolve the 2026-11-29 exports.
4. Approve 0019, rehearse it on that restored copy, then apply it.
5. Approve deploying `main`. This also changes web-path behaviour (the session gate refuses deleted sessions).
6. Validate a CLI environment.
7. Run a production **preview** and review it.
8. Approve the first apply.

## 13. Actions NOT performed

Not performed:

- No PR merged. PR #25 not touched. PR #42's code not modified.
- No migration applied anywhere except disposable local databases.
- No production retention preview or deletion; no count of eligible production sessions.
- No production data deleted or modified.
- No worker, cron or schedule started or created.
- No deployment. No change to Render, Supabase, Qdrant or IIT configuration, secrets or access.
- No production backup taken, deleted or restored.
- No live IIT, Qdrant or SEC call.

The only production contact was read-only:

- One metadata `SELECT` through `POST /v1/projects/<ref>/database/query/read-only`. The role was `supabase_read_only_user` and `transaction_read_only = on`, both confirmed in the response. It read: revision, server version, existence of the 0019 function, owner and RLS flags of the three guarded tables, `retention_gc` and open job counts, and database size. It read no visitor content.
- `GET` on Render: the service list, the latest 3 deploys, and environment variable **names** (no values).

## 14. Recommended next steps (dependency order)

1. **Today, owner:** decide on the 2026-11-29 exports (F-09, deadline 2026-12-02 21:01 UTC). Take a fresh export at 0018 first (F-08) so deleting the old ones does not leave you with no backup.
2. **Owner approval:** merge #43, #44, #45, #46. After #44 is merged, `main` is validated on every push. Optionally run the new `workflow_dispatch` on `main`.
3. Restore-verify the 0018 export into PostgreSQL 17 and record its location and retention.
4. Remove `CII_WORKER_DATABASE_URL` from `cii-web` while no bootstrap is running (F-10).
5. **Owner approval:** apply 0019 as `cii_migrator`, using the same `BEGIN … SET LOCAL ROLE … COMMIT` wrapper as 0018, after rehearsing it on the restored copy.
6. **Owner approval:** deploy `main` (PR #42 runtime changes included) and re-run post-deployment validation.
7. Identify and test the operator CLI environment. Re-run the read-only `retention_gc` queue check.
8. **Owner approval:** run a production preview and review its counts and cutoff.
9. **Owner approval:** first apply; then decide on recurring execution (manual CLI or a paid worker).
10. Separately: the capacity plan for the 500 MB quota (F-11), the evaluation runner (F-13), and the G8 governance statement (F-14).

---

## Status table

| Area | Status | Evidence | Remaining action |
|---|---|---|---|
| PR #43 | VERIFIED PASS | head `aeb8fc0`, CI `46722043386` all green; local PG 16.15 and 17.12 6014/0/0; mutation check | owner merge approval |
| Unit tests | VERIFIED PASS | 5817 passed / 197 DB-gated skips (CI and local, `aeb8fc0`); #44 5821, #45 5818 | – |
| PostgreSQL tests | VERIFIED PASS | PG 16: 6014 (CI and local); PG 17.12: 6014 (local), 6012 (CI #44, run `46732883698`) | merge #44 to keep PG 17 in CI |
| Security scans | VERIFIED PASS | pip-audit: 0 vulnerabilities; gitleaks history and tree: no leaks | F-10 (production configuration) is owner action |
| Application startup | VERIFIED PASS | local `uvicorn` per README (health, readiness, session gate); production image web role healthy, guard exit 78 | – |
| Database migrations | VERIFIED PASS | 0001→0019 on empty PG 16 and 17; 0018→0019, downgrade and re-apply; guard negatives (#43) | production 0019 apply needs approval (BLOCKED in production) |
| Qdrant/retrieval | BLOCKED | offline adapter and retrieval tests pass; synthetic end-to-end answered with citations; live Qdrant and IIT not callable here (no credentials, no authorization) | live re-check with an authorized preflight |
| Evaluation suite | NOT TESTED | the datasets are present (80-case hash verified) but no `EvaluationRunner` exists (F-13) | implement the runner (owner prioritisation) |
| Deployment readiness | VERIFIED FAIL | deployed `43322c9` predates `main`; no backup of the current state; DB at 90% of quota; worker credential on the web service | section 12, steps 1–6 |
| Visitor retention | BLOCKED | code VERIFIED PASS on `main`; production: 0019 absent, code not deployed, no execution environment, 0 queued jobs | section 12 |
| Backup/restore | VERIFIED FAIL | exports exist only at 0017 (restore-verified on PG 16); none at 0018; location and retention unrecorded; 3-day deadline 2026-12-02 21:01 UTC | F-08, F-09 owner actions |

---

## Direct answers

1. **Is PR #43 actually fixed and green?** Yes. Head `aeb8fc0` is green on all four CI jobs (run `46722043386`). It passes locally on PostgreSQL 16.15 and 17.12. The mutation check proves each case detects its guard. The `SET LOCAL ROLE` fix is correct for the real transaction lifecycle. It needs no further change and awaits your merge approval.
2. **Is the code on `main` internally consistent?** Yes, within what was tested: unit, PostgreSQL 16 and 17, lint, strict mypy, contract snapshots, secret and dependency scans, and the production image all pass. The PR #42 re-audit found no defect. The inconsistencies found were in CI coverage, `.env.example` and the docs (fixed in #44, #45 and #46, pending merge). `main`'s HEAD has no CI run of its own, but every PR run above tested it plus its test-only or doc-only changes.
3. **Can I run the application locally using the documented configuration?** Yes, with these limits:
   - The README's `uvicorn --factory cii.api.main:create_app_from_environment` with the SEC User-Agent pair and `CII_SESSION_HMAC_KEY` starts, answers health and readiness, and enforces the session gate. Research honestly answers 503 without providers.
   - The synthetic backend (`tools/dev_synthetic_backend.py`, the `demo` profile's API) answers research questions end to end with citations.
   - The production image's web role runs locally.
   - **Not tested here:** `docker compose up --build` (the full stack with TLS PostgreSQL and the worker), and the Streamlit UI driven in a browser. Real answers need the IIT, Qdrant and Supabase credentials, which are not in this environment.
4. **Which core workflows have been tested end to end?**
   - In this audit: session, advisory, research, polling and a cited answer over synthetic providers.
   - Health and readiness.
   - The production-image web role (UI and API probes, public validation).
   - Retention preview, apply, worker and CLI paths against disposable PostgreSQL 16 and 17, as `cii_worker`, including two-connection races.
   - Migrations 0001→0019, plus the 0019 guard.
   - **Not in this audit:** live SEC ingestion, live retrieval and live model answers. Those are documented as accepted on 2026-11-30 but were not re-verified.
5. **What still prevents production operation?** The web application is already running (as `43322c9`). What prevents operating the current `main`, and visitor retention in particular:
   - no backup of the current production state;
   - the 2026-11-29 exports' 3-day conflict;
   - 0019 not approved or applied;
   - `main` not deployed;
   - no validated CLI execution environment and no worker on Free;
   - the open G8 conditions: the advisory is a draft, and provider log and backup retention are unverified;
   - the database is near its quota.
6. **What exact actions require your approval?**
   - Merging #43, #44, #45 and #46.
   - Deleting or retaining the 2026-11-29 exports.
   - Taking and storing a new production export.
   - Applying migration 0019 to production.
   - Deploying `main` to Render.
   - Removing `CII_WORKER_DATABASE_URL` from `cii-web`.
   - Choosing a CLI environment.
   - Running the first production retention preview.
   - The first production apply.
   - Any recurring schedule or paid worker.
   - Waiving or meeting G8 item 2.
7. **What is the shortest safe path to a working deployment?** The current deployment already serves the accepted release. The shortest safe path to deploying `main` with retention is:
   1. merge the four PRs;
   2. export at 0018 and restore-verify it on 17, then settle the old exports;
   3. rehearse 0019 on the restored copy, then apply it with the 0018-style wrapper;
   4. deploy `main` and run post-deployment validation;
   5. from a validated machine, run the CLI **preview**, review it, then apply with the confirmation phrase.

   Each numbered step is an approval gate. Nothing in this path needs a paid resource.
