# Revision Notes — Package 0.9.4

**Date:** 2026-11-27 · **Revises:** package 0.9.3 · **Finding:** C-14 — Supabase administrative role membership compatibility.

## 1. Scope

This is a targeted compatibility correction, not an architecture redesign. Package 0.9.3 remains preserved byte-for-byte as the prior baseline. The only normative SQL change is the role-membership precondition in migration `0014_evaluation_freeze_enforcement`.

## 2. Defect and correction

The 0.9.3 precondition rejected any row in `pg_auth_members` whose granted role was one of the four CII roles. In PostgreSQL, `pg_auth_members.member` is the role receiving membership and `roleid` is the role being granted. Supabase administrative access may therefore be represented as the administrative role (normally `postgres`) being a member of CII roles. The old predicate rejected that supported administrative relationship even though it did not represent a CII application role inheriting another CII role.

The 0.9.4 precondition traverses membership edges starting at the four CII roles and rejects a path that reaches another CII role. This catches direct and transitive CII-to-CII membership, including intermediary roles, while allowing an external administrative role to be a member of CII roles. It does not change grants, RLS, trigger behavior, ownership, or the application role privilege model.

## 3. Preserved constraints

- `architecture-design/v0.9.3/` is not modified.
- Migration identifiers `0001`–`0017` are unchanged.
- SQL `0001`–`0013` and `0014` downgrade remain byte-identical to v0.9.3.
- The only changed SQL is the normative and generated upgrade script for migration `0014`.
- No production database, Render service, secrets, firewall, or live deployment state is modified.

## 4. Required validation

The correction must pass the package validator, generated-SQL check, unit migration-source tests, and disposable PostgreSQL integration tests. The integration tests must demonstrate both accepted administrative membership and rejected direct and transitive CII-role membership. A production backup/restore rehearsal remains a separate launch gate.
