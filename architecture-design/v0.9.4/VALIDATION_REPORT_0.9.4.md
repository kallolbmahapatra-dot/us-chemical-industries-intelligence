# Validation Report — Package 0.9.4

**Date:** 2026-11-27 · **Scope:** C-14 (the role-membership precondition of `0014_evaluation_freeze_enforcement`, E §3.14) and a full re-run of the 0.9.3 package validation on the 0.9.4 tree. Everything below was executed in a disposable local environment; **nothing was executed against the target Supabase project**, and no claim is made about it beyond the production evidence the owner supplied.
**Not an independent review.** Executed by the author of the correction.

## 1. Environment

| Item | Value |
|---|---|
| PostgreSQL | 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1), a fresh cluster created for this run with `initdb -A trust`, listening on 127.0.0.1 only, discarded afterwards |
| Python / pytest / PyYAML | 3.12.3 / 9.2.0 / 6.0.4 (the implementation repository's locked environment) |
| Mermaid | mermaid-cli 11.4.2 with a local Chromium (`--no-sandbox`) |

## 2. Defect reproduced (executed)

1. Production evidence (owner, 2026-11-27, read-only queries on the Supabase project): 0014 aborted with `0014: CII roles must not be members of one another`; `cii_app`, `cii_eval`, `cii_migrator`, `cii_worker` are granted to `postgres`, granted by `supabase_admin`; a query restricting both the granted role and the member role to the four CII roles returned zero rows.
2. Local reproduction with the **0.9.3** files: a non-CII role granted the four CII roles, then `sql/0001 … 0014` applied as `cii_migrator` → `ERROR: 0014: CII roles must not be members of one another` although `SELECT … WHERE granted IN (CII) AND member IN (CII)` returns no row.
3. How such memberships arise (observed on PostgreSQL 16.15): a non-superuser role with CREATEROLE that runs `CREATE ROLE x` is automatically recorded as a member of `x` with ADMIN OPTION (INHERIT and SET false), granted by the bootstrap superuser. This matches the production grantor pattern; whether it is the mechanism on the Supabase project (whose PostgreSQL version and role tooling were not inspected) is not verified.

## 3. Commands executed and results

| # | Command (from the package root unless stated) | Result |
|---|---|---|
| 1 | `python tools/extract_sql.py --check` before regeneration | `STALE sql/0014_evaluation_freeze_enforcement.sql` (E edited, `sql/` not yet regenerated) |
| 2 | `python tools/extract_sql.py` then `python tools/extract_sql.py --check` | `wrote 15 files to sql/`; check exit 0 |
| 3 | byte comparison of `sql/*.sql` with `../v0.9.3/sql/*.sql` | only `0014_evaluation_freeze_enforcement.sql` differs; the 0014 downgrade and 0001 … 0013 are identical |
| 4 | `CII_TEST_PG="host=127.0.0.1 port=…" python -m pytest -q tests/db/test_role_membership_precondition.py` | **24 passed** |
| 5 | the same 24 tests with `sql/0014_evaluation_freeze_enforcement.sql` replaced by the 0.9.3 file (negative control) | 1 failed (`test_c14_a_administrative_membership_in_cii_roles_does_not_block_0014`), 23 passed — the tests detect the production defect |
| 6 | `CII_TEST_PG=… bash tools/run_validation.sh` | reference tests **847 passed**; mutation check **11/11**; db tests **154 passed** (130 from 0.9.3 + 24 C-14); C-14 db mutation check **5/5 required killed**; DDL 0001 … 0014 applied: ok; Mermaid **25/25**; validator **10/10** |
| 7 | `bash tools/verify_release.sh` | manifest PASS; ZIP portability PASS; checksum OK; rebuild byte-identical (`release/VERIFICATION.txt`) |

## 4. C-14 tests (`tests/db/test_role_membership_precondition.py`, executed on PostgreSQL 16.15)

Each test clones a database with 0001 … 0013 applied and applies the generated `sql/0014_evaluation_freeze_enforcement.sql` as `cii_migrator`. Role memberships and attributes are cluster-wide and are restored in `finally`.

| Case | State | Expected | Result |
|---|---|---|---|
| A | a non-superuser CREATEROLE role is a member of all four CII roles (WITH ADMIN OPTION) — the state the 0.9.3 predicate rejected, asserted in the test | 0014 applies; audit log, enabled guard triggers, RESTRICTIVE policies and `cii_eval`-only write privileges present | pass |
| B | no CII role is a member of another | 0014 applies, objects present | pass |
| C | `GRANT <granted> TO <member>` for six pairs (`cii_worker`→`cii_app`, `cii_worker`→`cii_eval`, `cii_app`→`cii_eval`, `cii_eval`→`cii_worker`, `cii_migrator`→`cii_eval`, `cii_eval`→`cii_migrator`), each alone and together with case A's membership | `P0001` "CII roles must not be members of one another"; `cii.evaluation_audit_log` absent (nothing installed) | 12 pass |
| D | each of `cii_worker`, `cii_app`, `cii_eval` with SUPERUSER, BYPASSRLS or CREATEROLE, with case A's membership present | `P0001` "application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE"; nothing installed | 9 pass |
| — | `cii_eval` renamed (role missing), with case A's membership present | `P0001` "roles … must exist"; nothing installed | pass |
| — | M6 entry gate (a run exists) | rejected | covered by `tests/db/test_evaluation_freeze_db.py::test_d2_reapply_refused_when_runs_exist` (pass, row 6) |

Mutation check (`tools/mutation_check_db.py`, `evidence/c14_mutation_check_db.txt`): killed — membership check removed (12 failures), member-side condition dropped = 0.9.3 predicate (1), role-attribute check removed (9), role-existence check removed (1), `cii_migrator` missing from the member-side list (2). **Survived, by design:** dropping the granted-side condition (i.e. "a CII role may not be a member of any role"). That predicate is stricter than the specified one and satisfies every required case; no test places a CII role inside a non-CII role (§6).

## 5. Unchanged behaviour (executed)

* `evidence/c08_privilege_snapshot.txt` is **byte-identical** to 0.9.3: same object counts (43 tables, 7 views, 29 user triggers, 147 RLS policies, 0 tables without RLS), role attributes, privileges on evaluation tables, CREATE on schema `cii`, guard functions (SECURITY DEFINER, fixed `search_path`, no PUBLIC EXECUTE), triggers and RESTRICTIVE policies after 0001 … 0014.
* `evidence/c08_db_attempt_matrix.json`: the same 172 attempts with the same expected and actual outcomes as 0.9.3; 0 mismatches.
* `evidence/mutation_check.txt`, `evidence/mermaid_render.txt`, `evidence/ddl_v092_baseline.txt`: identical to 0.9.3.
* `evidence/test_db_enforcement.txt`: the 130 tests of 0.9.3 pass; two parameter ids are shorter because pytest 9.2 abbreviates long parameter values.
* `evidence/BASELINE_IDENTITY.json`: the root `SHA256SUMS.json` now matches 14 of 16 files (mismatching: `README.md`, `docs/PROJECT_SPECIFICATION.md`; the master prompt now matches). These root files changed in the repository after 0.9.3 and are not touched by 0.9.4 (AMB-13, D-38).

## 6. Observations for the owner

1. **Transitive membership is not checked.** As in 0.9.3, the check reads direct rows of `pg_auth_members`. With 0.9.4, `cii_worker` → X → `cii_eval` (X a non-CII role) passes. 0.9.3 rejected that case only because it rejected every membership in a CII role. If the owner wants it rejected, a recursive variant over `pg_auth_members` starting from the CII roles as members is required; it has not been added because the requested correction is limited to direct CII-to-CII memberships.
2. **Memberships of CII roles in other roles are not checked** (0.9.3 did not check them either). K §4 and the E §3.14 prose of 0.9.3 ("a member of another role") read more broadly than either predicate. A stricter check would need a read-only production query first, to confirm that no CII role is a member of a Supabase role:
   `SELECT m.rolname AS member, g.rolname AS granted FROM pg_auth_members a JOIN pg_roles m ON m.oid = a.member JOIN pg_roles g ON g.oid = a.roleid WHERE m.rolname IN ('cii_migrator','cii_worker','cii_app','cii_eval');`
3. **Before the production re-run** (owner action, outside this package): confirm the four application-role attributes, the absence of CII-to-CII memberships, and that `cii`, `cii_meta` do not exist (all read-only); then apply the migrations of the commit that ships `db/migrations/sql/0014_evaluation_freeze_enforcement.sql` equal to this package's file.

## 7. Not performed

* Any operation on the target Supabase project (A-29, P-PG-04, P-PG-06 remain open there). The correction is shown to work on PostgreSQL 16.15 with a membership pattern equivalent to the production evidence; Supabase-specific role tooling was not reproduced.
* PostgreSQL versions other than 16.15.
* An independent review.

## 8. Reproduction

```bash
python tools/extract_sql.py --check
```

```bash
CII_TEST_PG="host=127.0.0.1 port=55432" python -m pytest -q tests/db/test_role_membership_precondition.py
```

```bash
CII_TEST_PG="host=127.0.0.1 port=55432" bash tools/run_validation.sh
```

```bash
bash tools/verify_release.sh
```
