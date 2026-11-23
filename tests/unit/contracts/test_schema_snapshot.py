"""CT-01: the contract JSON Schemas equal the committed snapshot (F §7, N §3)."""

from __future__ import annotations

import enum
import inspect
import json

from pydantic import BaseModel

from cii.contracts import CONTRACT_VERSION
from cii.contracts import enums as contract_enums
from cii.contracts import errors as contract_errors
from cii.contracts import model_gateway as contract_gateway
from cii.contracts.export import DEFAULT_SNAPSHOT, contract_schemas, main, render
from tests.helpers import REPO_ROOT

SNAPSHOT = REPO_ROOT / DEFAULT_SNAPSHOT

HOW_TO_FIX = (
    "The contracts changed. Regenerate the snapshot with `uv run python -m cii.contracts.export`, "
    "review the diff, and apply F §7: an additive optional field is a minor CONTRACT_VERSION "
    "bump; anything else is a major bump with an ADR amendment."
)


def test_the_committed_snapshot_equals_the_contracts() -> None:
    assert SNAPSHOT.read_text(encoding="utf-8") == render(), HOW_TO_FIX


def test_the_snapshot_records_the_contract_version() -> None:
    assert json.loads(SNAPSHOT.read_text(encoding="utf-8"))["contract_version"] == CONTRACT_VERSION


def test_every_contract_model_and_enum_is_exported_without_registration() -> None:
    exported = contract_schemas()
    for module, short in ((contract_enums, "enums"), (contract_errors, "errors"),
                          (contract_gateway, "model_gateway")):
        for name, obj in vars(module).items():
            if not inspect.isclass(obj) or obj.__module__ != module.__name__:
                continue
            if issubclass(obj, BaseModel):
                assert f"{short}.{name}" in exported["models"], name
            elif issubclass(obj, enum.Enum):
                assert f"{short}.{name}" in exported["enums"], name


def test_the_snapshot_pins_the_error_code_set_and_a_bound_that_clients_rely_on() -> None:
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert "STORE_READ_FAILED" in snapshot["enums"]["enums.ErrorCode"]
    request = snapshot["models"]["model_gateway.ChatRequest"]["properties"]
    assert request["max_tokens"]["maximum"] == 4096


def test_the_exporter_writes_only_where_it_is_told_to(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert main([]) == 0  # default path is relative to the working directory
    assert (tmp_path / "schemas" / "contracts.json").read_text(encoding="utf-8") == render()
    assert main(["--check"]) == 0
    (tmp_path / "schemas" / "contracts.json").write_text("{}\n", encoding="utf-8")
    assert main(["--check"]) == 1
