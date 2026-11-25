"""Migration sources and revision chain (E §3, §6). No database is used here."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from cii.config import ConfigurationError
from cii.platform import migrations
from cii.platform.migrations import (
    CONFIRM_VARIABLE,
    LAST_SEALED_REVISION,
    MIGRATIONS_ROOT,
    SEALED_SQL_DIR,
    SQL_DIR,
    URL_VARIABLE,
    MigrationError,
    environment_database_config,
    head_revision,
    migration_sql,
    script_revisions,
)

VERSIONS_DIR = MIGRATIONS_ROOT / "versions"


def _sealed_names() -> list[str]:
    return sorted(path.name for path in SEALED_SQL_DIR.glob("*.sql"))


def test_the_sealed_ddl_is_shipped_byte_for_byte() -> None:
    """0001-0014 are copies of the sealed v0.9.3 SQL; an edit to a copy fails here."""
    names = _sealed_names()
    assert len([name for name in names if not name.endswith(".down.sql")]) == 14
    for name in names:
        assert (SQL_DIR / name).read_bytes() == (SEALED_SQL_DIR / name).read_bytes(), name


def test_only_additive_scripts_exist_beyond_the_sealed_set() -> None:
    extra = sorted(path.name for path in SQL_DIR.glob("*.sql") if path.name not in _sealed_names())
    assert extra, "expected the additive migrations"
    for name in extra:
        assert int(name[:4]) > int(LAST_SEALED_REVISION), name


def test_additive_scripts_do_not_alter_or_drop_sealed_objects_destructively() -> None:
    """An additive migration may add columns, tables, indexes and reference rows, nothing else."""
    forbidden = re.compile(
        r"\b(drop\s+(table|column|view|schema|policy|trigger|function|constraint)|truncate|"
        r"alter\s+column|rename\s+(to|column)|delete\s+from|disable\s+row\s+level\s+security)\b",
        re.IGNORECASE,
    )
    for path in sorted(SQL_DIR.glob("*.sql")):
        if path.name in _sealed_names() or path.name.endswith(".down.sql"):
            continue
        statements = "\n".join(
            line.split("--", 1)[0] for line in path.read_text(encoding="utf-8").splitlines()
        )
        assert forbidden.search(statements) is None, path.name


def test_revisions_form_one_linear_chain_matching_the_sql_files() -> None:
    revisions = script_revisions()
    upgrade_scripts = sorted(
        path.name for path in SQL_DIR.glob("*.sql") if not path.name.endswith(".down.sql")
    )
    assert list(revisions) == [name[:4] for name in upgrade_scripts]
    assert head_revision() == revisions[-1]
    for name in upgrade_scripts:
        assert (VERSIONS_DIR / name.replace(".sql", ".py")).is_file(), name


def test_each_revision_runs_exactly_its_own_script() -> None:
    for path in sorted(VERSIONS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        literals = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and node.value.endswith(".sql")
        }
        assert f"{path.stem}.sql" in literals, path.name
        assert literals <= {f"{path.stem}.sql", f"{path.stem}.down.sql"}, path.name


def test_sealed_revisions_without_a_reviewed_downgrade_are_forward_only() -> None:
    for path in sorted(VERSIONS_DIR.glob("*.py")):
        has_down = (SQL_DIR / f"{path.stem}.down.sql").is_file()
        source = path.read_text(encoding="utf-8")
        assert ("NotImplementedError" in source) is (not has_down), path.name


@pytest.mark.parametrize(
    "name",
    ["../0001_schema_and_roles.sql", "0001_schema_and_roles", "/etc/passwd", "0001_Schema.sql", ""],
)
def test_script_names_are_validated_and_never_treated_as_paths(name: str) -> None:
    with pytest.raises(MigrationError):
        migration_sql(name)


def test_a_missing_script_is_reported_without_reading_anything_else() -> None:
    with pytest.raises(MigrationError):
        migration_sql("9999_not_there.sql")


def test_the_history_table_is_outside_the_application_schema() -> None:
    assert migrations.VERSION_TABLE_SCHEMA != "cii"
    assert migrations.VERSION_TABLE_SCHEMA != "public"


def test_the_command_line_environment_refuses_to_run_without_confirmation() -> None:
    """``alembic upgrade`` needs the URL and a matching database-name confirmation."""
    secret = "migration-password-DO-NOT-LEAK-77aa"
    url = f"postgresql://cii_migrator:{secret}@db.example.supabase.co:5432/postgres"
    with pytest.raises(ConfigurationError):
        environment_database_config({})
    for confirmation in ("", "other_database"):
        with pytest.raises(ConfigurationError) as excinfo:
            environment_database_config({URL_VARIABLE: url, CONFIRM_VARIABLE: confirmation})
        assert secret not in str(excinfo.value)
    config = environment_database_config({URL_VARIABLE: url, CONFIRM_VARIABLE: "postgres"})
    assert config.database == "postgres"
    assert secret not in repr(config)
    assert config.connect_args()["sslmode"] == "verify-full"


def test_the_alembic_environment_uses_the_guarded_configuration() -> None:
    source = (MIGRATIONS_ROOT / "env.py").read_text(encoding="utf-8")
    assert "environment_database_config()" in source
    assert "os.environ" not in source  # the only way to a URL is the guarded function


def test_runtime_configuration_files_equal_the_sealed_specs() -> None:
    """M §4: runtime configs are copies of the sealed specs; drift must be a reviewed change."""
    specs = SEALED_SQL_DIR.parent / "specs"
    config = Path(migrations.REPOSITORY_ROOT) / "config"
    pairs = {
        "sec_access_policy.v1.1.yaml": "sec_access_policy.v1.1.yaml",
        "eligibility_rules.v1.1.proposed.yaml": "eligibility_rules.v1.1.proposed.yaml",
        "availability_rules.v1.1.yaml": "availability_rules.v1.1.yaml",
        "edgar_business_calendar.v1.0.yaml": "edgar_business_calendar.v1.0.yaml",
        "concept_groups.v1.0.yaml": "concept_groups.v1.0.yaml",
        "metric_catalogue.v1.0.yaml": "metric_catalogue.v1.0.yaml",
        "chunking_experiments.v1.0.yaml": "chunking.v1.0.yaml",
        "corpus_selection.v1.0.yaml": "corpus_selection.v1.0.yaml",
        "integration_preflight.v1.1.yaml": "integration_preflight.v1.1.yaml",
        "trace_schema.v1.0.yaml": "trace_schema.v1.0.yaml",
    }
    for spec_name, runtime_name in pairs.items():
        assert (config / runtime_name).read_bytes() == (specs / spec_name).read_bytes(), spec_name
