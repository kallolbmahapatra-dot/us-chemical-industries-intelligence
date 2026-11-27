"""C-14 — the role-membership precondition of migration 0014 (E §3.14), executed against a real, disposable PostgreSQL.

0.9.3 rejected every membership *in* a CII role, so 0014 aborted on Supabase, where the administrative role `postgres`
is a member of the four CII roles (granted by `supabase_admin`) although no CII role is a member of another. 0.9.4
rejects a membership only when the granted role and the member role are both CII roles. Each test applies the real
generated `sql/0014_evaluation_freeze_enforcement.sql` as `cii_migrator` to its own database (0001 … 0013 applied first):

  A  a non-CII administrative role is a member of every CII role            -> 0014 applies
  B  no CII role is a member of another                                     -> 0014 applies
  C  a CII role is a member of another CII role (with and without A)        -> 0014 is rejected, nothing installed
  D  an application role is SUPERUSER / BYPASSRLS / CREATEROLE (with A)     -> 0014 is still rejected
  and a missing CII role is still rejected. The M6 entry gate (no run or freeze yet) is covered by
  test_evaluation_freeze_db.py::test_d2_reapply_refused_when_runs_exist.

Role attributes and memberships are cluster-wide, so every test restores them in `finally`; the cluster must be
disposable (see pgharness.py).
"""

from __future__ import annotations

import secrets

import pytest

from pgharness import ROLES, ROOT, Pg, available, migration

pytestmark = pytest.mark.skipif(not available(), reason="CII_TEST_PG not set or psql missing (see tests/db/pgharness.py)")

APP_ROLES = ("cii_worker", "cii_app", "cii_eval")
CII_LIST = ", ".join(f"'{r}'" for r in ROLES)
MEMBERSHIP_MSG = "0014: CII roles must not be members of one another"
ATTRIBUTE_MSG = "0014: application roles must not be SUPERUSER, BYPASSRLS or CREATEROLE"
MISSING_MSG = "0014: roles cii_migrator, cii_worker, cii_app, cii_eval must exist"
# The 0.9.3 predicate, kept here only to prove that scenario A is the state 0.9.3 rejected.
V093_PREDICATE = (f"SELECT EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid "
                  f"WHERE r.rolname IN ({CII_LIST}));")
CII_TO_CII = (f"SELECT count(*) FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid "
              f"JOIN pg_roles mr ON mr.oid = m.member WHERE g.rolname IN ({CII_LIST}) AND mr.rolname IN ({CII_LIST});")
# (member, granted role): "member is a member of granted role", i.e. GRANT <granted> TO <member>
CII_PAIRS = [("cii_worker", "cii_app"), ("cii_worker", "cii_eval"), ("cii_app", "cii_eval"), ("cii_eval", "cii_worker"),
             ("cii_migrator", "cii_eval"), ("cii_eval", "cii_migrator")]


@pytest.fixture(scope="module")
def template() -> str:
    """A database with 0001 … 0013 applied as cii_migrator; each test clones it."""
    name = "cii_c14_template"
    pg = Pg(name)
    for r in ROLES:
        pg.ok(None, f"DO $$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{r}') THEN "
                    f"CREATE ROLE {r} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOBYPASSRLS; END IF; END$$;", db="postgres")
    pg.ok(None, f"DROP DATABASE IF EXISTS {name} WITH (FORCE);", db="postgres")
    pg.ok(None, f"CREATE DATABASE {name};", db="postgres")
    pg.ok(None, f"GRANT CREATE ON DATABASE {name} TO cii_migrator;", db="postgres")
    for f in sorted(p for p in (ROOT / "sql").glob("*.sql") if not p.name.endswith(".down.sql")):
        if f.name.startswith("0014_"):
            continue
        pg.ok(None, f.read_text(encoding="utf-8"), set_role="cii_migrator")
    yield name
    pg.ok(None, f"DROP DATABASE IF EXISTS {name} WITH (FORCE);", db="postgres")


@pytest.fixture
def db(template: str) -> Pg:
    name = f"cii_c14_{secrets.token_hex(4)}"
    pg = Pg(name)
    pg.ok(None, f"CREATE DATABASE {name} TEMPLATE {template};", db="postgres")
    pg.ok(None, f"GRANT CREATE ON DATABASE {name} TO cii_migrator;", db="postgres")
    # the precondition is the state under test: every test starts without memberships between CII roles
    assert pg.value(None, CII_TO_CII) == "0"
    yield pg
    pg.ok(None, f"DROP DATABASE IF EXISTS {name} WITH (FORCE);", db="postgres")


@pytest.fixture
def supabase_admin(db: Pg) -> str:
    """A non-superuser CREATEROLE role that is a member of the four CII roles, as Supabase's `postgres` is."""
    name = f"c14_supabase_admin_{secrets.token_hex(4)}"
    db.ok(None, f"CREATE ROLE {name} NOLOGIN NOSUPERUSER CREATEROLE NOBYPASSRLS;", db="postgres")
    try:
        db.ok(None, f"GRANT {', '.join(ROLES)} TO {name} WITH ADMIN OPTION;", db="postgres")
        yield name
    finally:
        db.ok(None, f"DROP ROLE IF EXISTS {name};", db="postgres")   # also removes its memberships


def apply_0014(db: Pg):
    return db.run(None, migration("0014_evaluation_freeze_enforcement.sql"), set_role="cii_migrator")


def assert_installed(db: Pg) -> None:
    assert db.value(None, "SELECT to_regclass('cii.evaluation_audit_log') IS NOT NULL;") == "t"
    triggers = int(db.value(None, "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n "
                                  "ON n.oid = c.relnamespace WHERE n.nspname = 'cii' AND NOT t.tgisinternal AND t.tgenabled = 'O';"))
    restrictive = int(db.value(None, "SELECT count(*) FROM pg_policies WHERE schemaname = 'cii' AND permissive = 'RESTRICTIVE';"))
    assert triggers > 0 and restrictive > 0, (triggers, restrictive)
    assert db.value(None, "SELECT has_table_privilege('cii_eval', 'cii.evaluation_run', 'INSERT');") == "t"
    assert db.value(None, "SELECT has_table_privilege('cii_worker', 'cii.evaluation_run', 'INSERT');") == "f"


def assert_rejected(db: Pg, message: str) -> None:
    r = apply_0014(db)
    assert not r.ok, "0014 applied although its precondition must reject this state"
    assert r.sqlstate == "P0001" and message in r.message, (r.sqlstate, r.message)
    # the precondition runs first: nothing of 0014 was installed
    assert db.value(None, "SELECT to_regclass('cii.evaluation_audit_log') IS NULL;") == "t"


# A ----------------------------------------------------------------------------------------------------------------
def test_c14_a_administrative_membership_in_cii_roles_does_not_block_0014(db, supabase_admin):
    assert db.value(None, V093_PREDICATE) == "t", "scenario A must be the state the 0.9.3 predicate rejected"
    members = db.value(None, f"SELECT count(*) FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid "
                             f"JOIN pg_roles mr ON mr.oid = m.member WHERE mr.rolname = '{supabase_admin}' "
                             f"AND g.rolname IN ({CII_LIST});")
    assert members == "4"
    r = apply_0014(db)
    assert r.ok, f"{r.sqlstate} {r.message}"
    assert_installed(db)


# B ----------------------------------------------------------------------------------------------------------------
def test_c14_b_no_membership_between_cii_roles_allows_0014(db):
    r = apply_0014(db)
    assert r.ok, f"{r.sqlstate} {r.message}"
    assert_installed(db)


# C ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("with_admin", [False, True], ids=["alone", "with-admin-membership"])
@pytest.mark.parametrize("member,granted", CII_PAIRS, ids=[f"{m}-member-of-{g}" for m, g in CII_PAIRS])
def test_c14_c_membership_between_cii_roles_rejects_0014(db, request, member, granted, with_admin):
    if with_admin:
        request.getfixturevalue("supabase_admin")
    db.ok(None, f"GRANT {granted} TO {member};", db="postgres")
    try:
        assert db.value(None, CII_TO_CII) == "1"
        assert_rejected(db, MEMBERSHIP_MSG)
    finally:
        db.ok(None, f"REVOKE {granted} FROM {member};", db="postgres")


# D ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("attribute", ["SUPERUSER", "BYPASSRLS", "CREATEROLE"])
@pytest.mark.parametrize("role", APP_ROLES)
def test_c14_d_privileged_application_role_still_rejects_0014(db, supabase_admin, role, attribute):
    db.ok(None, f"ALTER ROLE {role} {attribute};", db="postgres")
    try:
        assert_rejected(db, ATTRIBUTE_MSG)
    finally:
        db.ok(None, f"ALTER ROLE {role} NO{attribute};", db="postgres")


def test_c14_missing_cii_role_still_rejects_0014(db, supabase_admin):
    renamed = f"c14_renamed_{secrets.token_hex(4)}"
    db.ok(None, f"ALTER ROLE cii_eval RENAME TO {renamed};", db="postgres")
    try:
        assert_rejected(db, MISSING_MSG)
    finally:
        db.ok(None, f"ALTER ROLE {renamed} RENAME TO cii_eval;", db="postgres")
