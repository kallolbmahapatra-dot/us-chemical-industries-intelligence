"""Regression coverage for the v0.9.4 sealed role-membership precondition."""

from __future__ import annotations

from cii.platform import migrations
from cii.platform.migrations import SEALED_SQL_DIR

PREVIOUS_SEALED_SQL_DIR = migrations.REPOSITORY_ROOT / "architecture-design" / "v0.9.3" / "sql"


def test_v094_changes_only_the_0014_upgrade_from_v093() -> None:
    """The compatibility correction must not silently revise any other sealed migration."""
    previous_names = sorted(path.name for path in PREVIOUS_SEALED_SQL_DIR.glob("*.sql"))
    current_names = sorted(path.name for path in SEALED_SQL_DIR.glob("*.sql"))
    assert current_names == previous_names
    for name in current_names:
        if name == "0014_evaluation_freeze_enforcement.sql":
            continue
        assert (SEALED_SQL_DIR / name).read_bytes() == (PREVIOUS_SEALED_SQL_DIR / name).read_bytes(), name


def test_0014_precondition_distinguishes_admin_membership_from_cii_role_inheritance() -> None:
    sql = (SEALED_SQL_DIR / "0014_evaluation_freeze_enforcement.sql").read_text(encoding="utf-8")
    assert "WITH RECURSIVE cii_membership_path" in sql
    assert "JOIN pg_roles member_role ON member_role.oid = m.member" in sql
    assert "JOIN pg_roles granted_role ON granted_role.oid = path.granted_oid" in sql
    assert "a CII role must not inherit another CII role" in sql
