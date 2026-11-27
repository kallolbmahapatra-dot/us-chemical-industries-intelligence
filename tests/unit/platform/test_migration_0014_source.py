"""Migration 0014 is generated from its normative source and v0.9.4 changes nothing else (C-14).

E_DATA_MODEL.md §3 is the single normative source of the sealed DDL; ``sql/`` is extracted from it
by the package's own ``tools/extract_sql.py``. These checks need no database: they fail when the
shipped script drifts from the v0.9.4 source, or when the v0.9.4 revision changes any sealed script
other than the 0014 upgrade relative to the sealed v0.9.3 package.
"""

from __future__ import annotations

import hashlib
import json
import re
from types import ModuleType

from cii.platform.migrations import REPOSITORY_ROOT, SEALED_SQL_DIR, SQL_DIR

V093 = REPOSITORY_ROOT / "architecture-design" / "v0.9.3"
V094 = REPOSITORY_ROOT / "architecture-design" / "v0.9.4"
MIGRATION_0014 = "0014_evaluation_freeze_enforcement.sql"
CII_ROLES = "'cii_migrator','cii_worker','cii_app','cii_eval'"


def _extractor() -> ModuleType:
    """The package's own generator, loaded without writing bytecode into the sealed package tree
    (``tools/build_release.py`` refuses to seal or verify a tree that contains ``__pycache__``)."""
    path = V094 / "tools" / "extract_sql.py"
    module = ModuleType("v094_extract_sql")
    module.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)  # noqa: S102
    return module


def _precondition_block(sql: str) -> str:
    start = sql.index("-- 0. Preconditions")
    return sql[start : sql.index("END $$;", start)]


def _code(sql: str) -> str:
    """SQL without comments, whitespace collapsed to single spaces."""
    return " ".join(" ".join(line.split("--", 1)[0] for line in sql.splitlines()).split())


def test_the_migrations_ship_the_v094_package() -> None:
    assert SEALED_SQL_DIR == V094 / "sql"


def test_the_v094_sql_equals_a_fresh_extraction_of_its_normative_source() -> None:
    generated = _extractor().migrations((V094 / "E_DATA_MODEL.md").read_text(encoding="utf-8"))
    on_disk = {path.name: path.read_text(encoding="utf-8") for path in (V094 / "sql").glob("*.sql")}
    assert generated == on_disk
    assert generated[MIGRATION_0014] == (SQL_DIR / MIGRATION_0014).read_text(encoding="utf-8")


def test_v094_changes_only_the_0014_upgrade_relative_to_the_sealed_v093_package() -> None:
    v093 = {path.name: path.read_bytes() for path in (V093 / "sql").glob("*.sql")}
    v094 = {path.name: path.read_bytes() for path in (V094 / "sql").glob("*.sql")}
    assert sorted(v093) == sorted(v094)
    assert [name for name in sorted(v094) if v093[name] != v094[name]] == [MIGRATION_0014]


def test_the_0014_preconditions_differ_from_v093_only_in_the_membership_predicate() -> None:
    def statements(sql: str) -> list[str]:
        return [part.strip() for part in _code(_precondition_block(sql)).split("END IF;") if part.strip()]

    old = statements((V093 / "sql" / MIGRATION_0014).read_text(encoding="utf-8"))
    new = statements((V094 / "sql" / MIGRATION_0014).read_text(encoding="utf-8"))
    assert len(old) == len(new) == 4
    changed = [index for index, (a, b) in enumerate(zip(old, new, strict=True)) if a != b]
    assert changed == [2], "only the role-membership check may change"
    v093_rest = (V093 / "sql" / MIGRATION_0014).read_text(encoding="utf-8").split("END $$;", 1)[1]
    v094_rest = (V094 / "sql" / MIGRATION_0014).read_text(encoding="utf-8").split("END $$;", 1)[1]
    assert v093_rest == v094_rest, "everything after the precondition block is unchanged"


def test_the_membership_predicate_requires_a_cii_role_on_both_sides() -> None:
    block = _code(_precondition_block((SQL_DIR / MIGRATION_0014).read_text(encoding="utf-8")))
    predicate = re.search(r"IF EXISTS \(SELECT 1 FROM pg_auth_members m (.*?)\) THEN RAISE EXCEPTION "
                          r"'0014: CII roles must not be members of one another'", block)
    assert predicate is not None
    body = predicate.group(1)
    assert "JOIN pg_roles granted_role ON granted_role.oid = m.roleid" in body
    assert "JOIN pg_roles member_role ON member_role.oid = m.member" in body
    assert f"granted_role.rolname IN ({CII_ROLES})" in body
    assert f"AND member_role.rolname IN ({CII_ROLES})" in body


def test_the_other_0014_preconditions_are_unchanged() -> None:
    block = _precondition_block((SQL_DIR / MIGRATION_0014).read_text(encoding="utf-8"))
    assert f"WHERE rolname IN ({CII_ROLES})) <> 4" in block
    assert "AND (rolsuper OR rolbypassrls OR rolcreaterole)" in block
    assert "IF EXISTS (SELECT 1 FROM cii.evaluation_run) OR EXISTS (SELECT 1 FROM cii.evaluation_freeze)" in block


def test_the_sealed_v093_package_is_not_modified() -> None:
    """v0.9.3 stays byte-identical to its own sealed manifest; corrections live in v0.9.4."""
    manifest = json.loads((V093 / "MANIFEST.sha256.json").read_text(encoding="utf-8"))
    for relative, digest in manifest["files"].items():
        assert hashlib.sha256((V093 / relative).read_bytes()).hexdigest() == digest, relative
    path = V093 / "release" / "architecture-design-0.9.3.zip"
    recorded = (V093 / "release" / "architecture-design-0.9.3.zip.sha256").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == recorded
