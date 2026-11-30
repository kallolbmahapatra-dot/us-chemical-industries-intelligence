"""Readers of the sealed architecture package, shared by the contract tests.

Nothing here modifies ``architecture-design/``: the files are only read, so that the contracts
are compared with the normative text itself rather than with a copy of it.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import re
from functools import cache

from pydantic import BaseModel

import cii.contracts
from tests.helpers import ARCHITECTURE

OPEN = "([{"
CLOSE = ")]}"


def read(name: str) -> str:
    return (ARCHITECTURE / name).read_text(encoding="utf-8")


# --- conventions §3 ----------------------------------------------------------------------------


def conventions_row_tokens(enum_name: str) -> list[str]:
    """Every back-quoted token of the values cell of an enumeration row of conventions §3."""
    for line in read("00_CONVENTIONS_AND_GLOSSARY.md").splitlines():
        if line.startswith(f"| `{enum_name}` |"):
            return re.findall(r"`([^`]+)`", line.split("|")[2])
    raise AssertionError(f"{enum_name} not found in conventions §3")


def conventions_enum_names() -> list[str]:
    """Names of the enumerations that have their own row in conventions §3.1-§3.6b."""
    text = read("00_CONVENTIONS_AND_GLOSSARY.md")
    section = text.split("## 3. Canonical enumerations", 1)[1].split("### 3.7 Error codes", 1)[0]
    return re.findall(r"^\| `([A-Z][A-Za-z0-9]+)` \|", section, re.MULTILINE)


# --- DDL ---------------------------------------------------------------------------------------


@cache
def _sql() -> str:
    parts = []
    for path in sorted((ARCHITECTURE / "sql").glob("*.sql")):
        if path.name.endswith(".down.sql"):
            continue
        # Comments are removed first: several contain ';', '(' or ')'.
        parts.append(re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8")))
    return "\n".join(parts)


def _balanced(text: str, start: int) -> str:
    """The text between the bracket at ``start`` and its matching closing bracket."""
    depth = 0
    for index in range(start, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : index]
    raise AssertionError("unbalanced brackets in the DDL")


def sql_table(table: str) -> str:
    """The body of ``CREATE TABLE cii.<table> ( ... )`` without comments."""
    marker = f"CREATE TABLE cii.{table} ("
    sql = _sql()
    assert marker in sql, f"table {table} not found in the DDL"
    return _balanced(sql, sql.index(marker) + len(marker) - 1)


def sql_check_values(table: str, column: str) -> set[str]:
    """The value list of ``CHECK (<column> IN (...))`` or ``<column> <@ ARRAY[...]``."""
    body = sql_table(table)
    match = re.search(rf"CHECK\s*\(\s*{column}\s+IN\s*\(([^)]*)\)", body)
    if match is None:
        match = re.search(rf"CHECK\s*\(\s*{column}\s*<@\s*ARRAY\[([^\]]*)\]", body)
    assert match, f"no value-list CHECK for {table}.{column}"
    return set(re.findall(r"'([^']+)'", match.group(1)))


def sql_columns(table: str) -> list[str]:
    """Column names of a table, in declaration order (constraints skipped)."""
    columns = []
    for item in _split_top_level(sql_table(table), ","):
        words = item.split()
        if words and words[0] not in {"CONSTRAINT", "CHECK", "PRIMARY", "UNIQUE", "FOREIGN"}:
            columns.append(words[0])
    return columns


# --- Python code blocks of F and I -------------------------------------------------------------


def _split_top_level(text: str, separators: str) -> list[str]:
    """Split on separator characters that are outside brackets and string literals."""
    parts, current, depth, quote = [], [], 0, ""
    for char in text:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
        elif char in OPEN:
            depth += 1
        elif char in CLOSE:
            depth -= 1
        if char in separators and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def spec_model_fields(document: str) -> dict[str, tuple[list[str], list[str]]]:
    """``{class name: (base names, field names)}`` for the data classes in a document.

    Reads the ``python`` code blocks of an architecture document. Protocols, exceptions and
    adapters are skipped; a class body may put several ``name: type`` fields on one line.
    """
    found: dict[str, tuple[list[str], list[str]]] = {}
    for block in re.findall(r"```python\n(.*?)```", read(document), re.DOTALL):
        lines = [line.split("#", 1)[0].rstrip() for line in block.splitlines()]
        index = 0
        while index < len(lines):
            header = re.match(r"class (\w+)\(([^)]*(?:\[[^\]]*\])?[^)]*)\):(.*)", lines[index])
            index += 1
            if header is None:
                continue
            name, bases, rest = header.group(1), header.group(2), header.group(3)
            body = [rest]
            while index < len(lines) and (not lines[index] or lines[index].startswith(" ")):
                body.append(lines[index])
                index += 1
            base_names = [base.strip().split("[")[0] for base in bases.split(",")]
            if {"Protocol", "Exception", "CIIError", "BaseRetriever"} & set(base_names):
                continue
            fields = []
            for statement in _split_top_level("\n".join(body), ";\n"):
                field = re.match(r"([A-Za-z_]\w*)\s*:", statement)
                if field and not statement.startswith("def "):
                    fields.append(field.group(1))
            found[name] = (base_names, fields)
    return found


def resolved_fields(spec: dict[str, tuple[list[str], list[str]]], name: str) -> list[str]:
    """Field names of a spec class including the fields of its spec-defined base classes."""
    bases, fields = spec[name]
    inherited: list[str] = []
    for base in bases:
        if base in spec and base != name:
            inherited += resolved_fields(spec, base)
    return inherited + fields


# --- the contracts package ---------------------------------------------------------------------


@cache
def contract_models() -> dict[str, type[BaseModel]]:
    """Every pydantic model defined in a ``cii.contracts`` module, by class name."""
    models: dict[str, type[BaseModel]] = {}
    for info in pkgutil.iter_modules(cii.contracts.__path__):
        module = importlib.import_module(f"cii.contracts.{info.name}")
        for name, obj in vars(module).items():
            if (
                inspect.isclass(obj)
                and issubclass(obj, BaseModel)
                and obj.__module__ == module.__name__
            ):
                assert name not in models, f"{name} is defined in two contract modules"
                models[name] = obj
    return models
