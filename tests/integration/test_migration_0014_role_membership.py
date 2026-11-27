"""Migration 0014's role-membership precondition through the real migration runner (E §3.14, C-14).

Production evidence (2026-11-27): on Supabase the administrative role ``postgres`` is a member of the
four CII roles (granted by ``supabase_admin``) while no CII role is a member of another. The sealed
v0.9.3 precondition rejected every membership *in* a CII role, so ``alembic upgrade`` aborted at 0014
with "CII roles must not be members of one another". v0.9.4 rejects a membership only when the
granted role and the member role are both CII roles. These tests apply the shipped migrations with
``cii.platform.migrations.upgrade`` on a disposable PostgreSQL and cover:

* A - a non-CII administrative role is a member of every CII role: 0014 and the head apply;
* B - no CII role is a member of another: 0014 applies;
* C - a CII role is a member of another CII role: 0014 is rejected and nothing of it is installed;
* D - an application role with SUPERUSER, BYPASSRLS or CREATEROLE is still rejected;
* the unchanged development downgrade of 0014 and a re-apply still work with A's membership.

Role memberships and attributes are cluster-wide; every test restores them before it returns.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator

import psycopg.errors
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from cii.platform.migrations import (
    LAST_SEALED_REVISION,
    SEALED_SQL_DIR,
    SQL_DIR,
    current_revision,
    downgrade,
    head_revision,
    upgrade,
)
from tests.integration.pg import ROLES, PgDatabase

MIGRATION_0014 = "0014_evaluation_freeze_enforcement.sql"
MEMBERSHIP_MESSAGE = "0014: CII roles must not be members of one another"
ATTRIBUTE_MESSAGE = "0014: application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE"
CII_ROLE_LIST = ", ".join(f"'{role}'" for role in ROLES)
CII_TO_CII_MEMBERSHIPS = text(
    "SELECT count(*) FROM pg_auth_members m "
    "JOIN pg_roles granted_role ON granted_role.oid = m.roleid "
    "JOIN pg_roles member_role ON member_role.oid = m.member "
    f"WHERE granted_role.rolname IN ({CII_ROLE_LIST}) AND member_role.rolname IN ({CII_ROLE_LIST})"
)
# (member, granted role): ``GRANT <granted role> TO <member>``.
CII_PAIRS = [("cii_worker", "cii_app"), ("cii_app", "cii_eval"), ("cii_eval", "cii_migrator")]


def _execute(engine: Engine, *statements: str) -> None:
    """Role DDL as the harness superuser (never as a role a previous statement switched to)."""
    with engine.begin() as connection:
        connection.execute(text("RESET ROLE"))
        for statement in statements:
            connection.execute(text(statement))


def _upgrade(engine: Engine, revision: str = "head") -> None:
    # SET LOCAL: the pooled superuser connection must not stay cii_migrator after this transaction.
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE cii_migrator"))
        upgrade(connection, revision)


def _scalar(engine: Engine, sql: str) -> object:
    with engine.connect() as connection:
        return connection.execute(text(sql)).scalar_one()


@pytest.fixture
def superuser(pg_empty: PgDatabase) -> Iterator[Engine]:
    engine = pg_empty.engine()
    try:
        assert _scalar(engine, str(CII_TO_CII_MEMBERSHIPS)) == 0
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def administrative_member(superuser: Engine) -> Iterator[str]:
    """A non-superuser CREATEROLE role that is a member of the four CII roles, as Supabase's ``postgres`` is."""
    name = f"c14_admin_{secrets.token_hex(4)}"
    _execute(superuser, f"CREATE ROLE {name} NOLOGIN NOSUPERUSER CREATEROLE NOBYPASSRLS")
    try:
        _execute(superuser, f"GRANT {', '.join(ROLES)} TO {name} WITH ADMIN OPTION")
        yield name
    finally:
        _execute(superuser, f"DROP ROLE IF EXISTS {name}")  # also removes its memberships


def _assert_0014_installed(engine: Engine) -> None:
    assert _scalar(engine, "SELECT to_regclass('cii.evaluation_audit_log') IS NOT NULL") is True
    guard_triggers = _scalar(
        engine,
        "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'cii' AND NOT t.tgisinternal AND t.tgname LIKE 'trg_eval_%' AND t.tgenabled = 'O'",
    )
    restrictive = _scalar(
        engine,
        "SELECT count(*) FROM pg_policies WHERE schemaname = 'cii' AND permissive = 'RESTRICTIVE'",
    )
    assert isinstance(guard_triggers, int) and guard_triggers > 0
    assert isinstance(restrictive, int) and restrictive > 0
    assert _scalar(engine, "SELECT has_table_privilege('cii_eval', 'cii.evaluation_run', 'INSERT')") is True
    assert _scalar(engine, "SELECT has_table_privilege('cii_worker', 'cii.evaluation_run', 'INSERT')") is False
    assert _scalar(engine, "SELECT has_table_privilege('cii_app', 'cii.evaluation_run', 'SELECT')") is False


def _assert_0014_rejected(engine: Engine, message: str) -> None:
    with pytest.raises(psycopg.errors.RaiseException) as excinfo:
        _upgrade(engine, "0014")
    assert excinfo.value.sqlstate == "P0001"
    assert message in str(excinfo.value)
    with engine.connect() as connection:
        assert current_revision(connection) == "0013"
    assert _scalar(engine, "SELECT to_regclass('cii.evaluation_audit_log') IS NULL") is True


def test_the_shipped_0014_is_the_v094_correction() -> None:
    """The runner executes the regenerated v0.9.4 script, whose predicate joins both sides of the membership."""
    shipped = (SQL_DIR / MIGRATION_0014).read_text(encoding="utf-8")
    assert shipped == (SEALED_SQL_DIR / MIGRATION_0014).read_text(encoding="utf-8")
    assert "JOIN pg_roles granted_role ON granted_role.oid = m.roleid" in shipped
    assert "JOIN pg_roles member_role  ON member_role.oid  = m.member" in shipped


# A
def test_0014_applies_when_an_administrative_role_is_a_member_of_the_cii_roles(
    superuser: Engine, administrative_member: str
) -> None:
    memberships = _scalar(
        superuser,
        "SELECT count(*) FROM pg_auth_members m JOIN pg_roles granted_role ON granted_role.oid = m.roleid "
        "JOIN pg_roles member_role ON member_role.oid = m.member "
        f"WHERE member_role.rolname = '{administrative_member}' AND granted_role.rolname IN ({CII_ROLE_LIST})",
    )
    assert memberships == len(ROLES)
    _upgrade(superuser)
    with superuser.connect() as connection:
        assert current_revision(connection) == head_revision()
    _assert_0014_installed(superuser)


def test_0014_development_downgrade_and_reapply_with_an_administrative_membership(
    superuser: Engine, administrative_member: str
) -> None:
    """The unchanged fail-closed downgrade still works, and 0014 re-applies before any evaluation run."""
    _upgrade(superuser, LAST_SEALED_REVISION)
    with superuser.begin() as connection:
        connection.execute(text("SET LOCAL ROLE cii_migrator"))
        downgrade(connection, "0013")
    with superuser.connect() as connection:
        assert current_revision(connection) == "0013"
    assert _scalar(superuser, "SELECT to_regclass('cii.evaluation_audit_log') IS NULL") is True
    assert _scalar(superuser, "SELECT has_table_privilege('cii_eval', 'cii.evaluation_run', 'INSERT')") is False
    _upgrade(superuser, LAST_SEALED_REVISION)
    _assert_0014_installed(superuser)


# B
def test_0014_applies_when_no_cii_role_is_a_member_of_another(superuser: Engine) -> None:
    _upgrade(superuser, LAST_SEALED_REVISION)
    with superuser.connect() as connection:
        assert current_revision(connection) == LAST_SEALED_REVISION
    _assert_0014_installed(superuser)


# C
@pytest.mark.parametrize(
    ("member", "granted"), CII_PAIRS, ids=[f"{m}-member-of-{g}" for m, g in CII_PAIRS]
)
def test_0014_rejects_a_membership_between_two_cii_roles(
    superuser: Engine, administrative_member: str, member: str, granted: str
) -> None:
    _upgrade(superuser, "0013")
    _execute(superuser, f"GRANT {granted} TO {member}")
    try:
        assert _scalar(superuser, str(CII_TO_CII_MEMBERSHIPS)) == 1
        _assert_0014_rejected(superuser, MEMBERSHIP_MESSAGE)
    finally:
        _execute(superuser, f"REVOKE {granted} FROM {member}")


# D
@pytest.mark.parametrize("attribute", ["SUPERUSER", "BYPASSRLS", "CREATEROLE"])
@pytest.mark.parametrize("role", ["cii_worker", "cii_app", "cii_eval"])
def test_0014_still_rejects_a_privileged_application_role(
    superuser: Engine, administrative_member: str, role: str, attribute: str
) -> None:
    _upgrade(superuser, "0013")
    _execute(superuser, f"ALTER ROLE {role} {attribute}")
    try:
        _assert_0014_rejected(superuser, ATTRIBUTE_MESSAGE)
    finally:
        _execute(superuser, f"ALTER ROLE {role} NO{attribute}")
