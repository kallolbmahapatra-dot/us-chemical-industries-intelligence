"""PKG-V-01-style traceability: implemented enums equal the normative value sets.

The sealed architecture files are only read here, never modified.
"""

from __future__ import annotations

import re
from enum import StrEnum

import pytest

from cii.contracts.enums import (
    ErrorCode,
    GraphNode,
    Intent,
    LexicalMode,
    ModelCallPurpose,
    RunStatus,
    StorageCodec,
    ToolName,
    VectorDistance,
)
from tests.helpers import ARCHITECTURE

CONVENTIONS = (ARCHITECTURE / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")


def _conventions_values(enum_name: str) -> set[str]:
    for line in CONVENTIONS.splitlines():
        if line.startswith(f"| `{enum_name}` |"):
            cell = line.split("|")[2]
            # The value set is the leading comma-separated list; later prose in the same cell
            # (e.g. RunStatus: "... `PolicyDecision.clarify` ... allows `running`") is not part of it.
            leading = re.match(r"\s*(`[^`]+`(?:\s*,\s*`[^`]+`)*)", cell)
            assert leading, f"{enum_name}: no value list in conventions §3"
            return set(re.findall(r"`([^`]+)`", leading.group(1)))
    raise AssertionError(f"{enum_name} not found in conventions §3")


def _sql_check_values(sql_file: str, table: str, column: str) -> set[str]:
    sql = (ARCHITECTURE / "sql" / sql_file).read_text(encoding="utf-8")
    block = sql.split(f"CREATE TABLE cii.{table} (", 1)[1].split(";", 1)[0]
    match = re.search(rf"{column}\s+text NOT NULL CHECK \({column} IN \(([^)]*)\)\)", block, re.DOTALL)
    assert match, f"CHECK for {table}.{column} not found in {sql_file}"
    return set(re.findall(r"'([^']+)'", match.group(1)))


@pytest.mark.parametrize(
    "enum_cls",
    [ModelCallPurpose, StorageCodec, LexicalMode, VectorDistance, Intent, RunStatus, ToolName,
     GraphNode],
)
def test_enum_values_equal_conventions(enum_cls: type[StrEnum]) -> None:
    assert {member.value for member in enum_cls} == _conventions_values(enum_cls.__name__)


def test_model_call_purpose_equals_usage_ledger_check() -> None:
    assert {m.value for m in ModelCallPurpose} == _sql_check_values(
        "0002_platform.sql", "model_usage_ledger", "purpose"
    )


def test_storage_codec_equals_storage_location_check() -> None:
    assert {m.value for m in StorageCodec} == _sql_check_values(
        "0004_registry.sql", "storage_location", "codec"
    )


def test_error_codes_equal_conventions_section_3_7() -> None:
    section = CONVENTIONS.split("### 3.7 Error codes", 1)[1].split("\n## 4.", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ") and "---" not in line]
    documented: set[str] = set()
    for row in rows[1:]:  # skip the header row
        codes_cell = row.split("|")[2]
        documented |= {
            token
            for token in re.findall(r"`([A-Z][A-Z0-9_]+)`", codes_cell)
            if not re.fullmatch(r"CIE0\d", token)
        }
    assert {code.value for code in ErrorCode} == documented
    assert all(code.name == code.value for code in ErrorCode)


def _sql_in_values(sql_file: str, table: str, column: str) -> set[str]:
    """Values of ``column text [NOT NULL] CHECK (column IN (...))``, also across line breaks."""
    sql = (ARCHITECTURE / "sql" / sql_file).read_text(encoding="utf-8")
    # The table ends at "\n);" (column comments may contain ';').
    block = sql.split(f"CREATE TABLE cii.{table} (", 1)[1].split("\n);", 1)[0]
    match = re.search(
        rf"\b{column}\s+text(?: NOT NULL)? CHECK \({column} IN \(([^)]*)\)\)", block, re.DOTALL
    )
    assert match, f"CHECK for {table}.{column} not found in {sql_file}"
    return set(re.findall(r"'([^']+)'", match.group(1)))


def test_agent_enums_equal_the_query_run_and_query_step_checks() -> None:
    assert {m.value for m in Intent} == _sql_in_values("0010_sessions_and_agent.sql", "query_run",
                                                       "intent")
    # query_run.status additionally allows 'running' while a run is in progress (conventions §3.6).
    assert {m.value for m in RunStatus} | {"running"} == _sql_in_values(
        "0010_sessions_and_agent.sql", "query_run", "status"
    )
    assert {m.value for m in GraphNode} == _sql_in_values("0010_sessions_and_agent.sql",
                                                          "query_step", "node")


def test_member_names_equal_values_for_the_agent_enums() -> None:
    for enum_cls in (Intent, RunStatus, ToolName, GraphNode):
        assert all(member.name == member.value for member in enum_cls)
