# Validation Report — Package 0.9.4

**Date:** 2026-11-27 · **Package:** 0.9.4 · **Status:** proposed corrective revision; not owner-approved.

## 1. Validation scope

This report records evidence for C-14 only. It does not restate or upgrade the evidence recorded in `VALIDATION_REPORT_0.9.3.md`.

## 2. Executed checks

| Check | Result | Evidence / qualification |
|---|---|---|
| Python syntax compilation | PASS | `py_compile` completed for the changed implementation, integration tests and package tools. |
| Canonical SQL extraction | PASS | `python tools/extract_sql.py --check`; all 15 SQL files match the canonical E §3 extraction. |
| Package structural validator | PASS | `python tools/validate_package.py`; 10 checks passed, 0 failed. |
| Manifest verification | PASS | `python tools/build_release.py verify`; 101 manifest-listed files verified. |
| Release ZIP portability | PASS | `python tools/verify_release.sh`; 102 entries, manifest equality, nested extraction, checksum and deterministic rebuild all passed; the final archive checksum is recorded in `release/architecture-design-0.9.4.zip.sha256`. |
| Migration-source unit tests | PASS WITH ENVIRONMENT SHIM | 18 passed. A temporary import-only `psycopg` shim was used because the pinned driver is not installed and package download was unavailable. These tests do not open a database or exercise the driver. |
| Architecture reference-model suite | PASS, DATABASE TESTS SKIPPED | 847 passed, 130 skipped. All skips are PostgreSQL/psql-dependent database tests because `CII_TEST_PG` is not set and `psql` is unavailable. |

## 3. Not yet executed

| Check | Status | Reason |
|---|---|---|
| Disposable PostgreSQL migration integration | NOT RUN | No local PostgreSQL server/client or installed psycopg driver is available in this execution environment. |
| Direct CII-to-CII rejection | TEST ADDED; NOT EXECUTED | Requires the disposable PostgreSQL integration environment. |
| Transitive CII-to-intermediary-to-CII rejection | TEST ADDED; NOT EXECUTED | Requires the disposable PostgreSQL integration environment. |
| Supabase administrative-membership positive case | TEST ADDED; NOT EXECUTED AGAINST POSTGRESQL | Package migration and root integration harnesses now model this membership; a real disposable PostgreSQL run remains required. |
| C-08 adversarial database suite | NOT RUN | Requires the disposable PostgreSQL/psql harness. |

## 4. Environment and production boundary

No production database connection was opened. No migration was executed against Supabase. No backup was taken or restored. Production migration remains blocked until the owner-approved backup and restore gate is satisfied and the exact release artifact is reviewed.

## 5. Acceptance criteria

1. Administrative membership is allowed because membership direction is administrative role → CII role.
2. CII role → CII role membership is rejected.
3. CII role → intermediary role → CII role membership is rejected.
4. The migration aborts before creating any of its objects when either prohibited membership path exists.
5. The prior 0.9.3 package and its manifest remain unchanged.
