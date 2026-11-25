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


# --- contract 2.1.0: every module, generic and recursive models included ------------------------


def test_every_module_of_the_package_is_exported() -> None:
    import importlib
    import pkgutil

    import cii.contracts

    exported = contract_schemas()
    module_names = {info.name for info in pkgutil.iter_modules(cii.contracts.__path__)}
    assert {
        "agent", "app_views", "availability", "calc", "citations", "data_warning", "documents",
        "enums", "errors", "evaluation", "facts", "filing", "ids", "indexing", "issuer", "jobs",
        "model_gateway", "payload", "retrieval", "sec_links", "sec_payloads", "storage", "tools",
        "warning_texts",
    } <= module_names  # fmt: skip
    for module_name in sorted(module_names - {"export"}):
        module = importlib.import_module(f"cii.contracts.{module_name}")
        for name, obj in vars(module).items():
            if not inspect.isclass(obj) or obj.__module__ != module.__name__:
                continue
            if issubclass(obj, BaseModel):
                assert f"{module_name}.{name}" in exported["models"], name
            elif issubclass(obj, enum.Enum):
                assert f"{module_name}.{name}" in exported["enums"], name
    assert len(exported["enums"]) == 109  # 107 in enums + ServiceMode and ProgressStage
    assert exported["enums"]["app_views.ServiceMode"] == ["demo", "live"]


def test_generic_and_recursive_models_export_a_schema() -> None:
    models = contract_schemas()["models"]
    for generic in ("sec_payloads.SecJson", "sec_payloads.SecParsed", "tools.ToolRequest",
                    "tools.ToolResponse", "app_views.Page"):  # fmt: skip
        assert models[generic]["type"] == "object", generic
    # An unparametrized generic leaves its type variable open.
    assert models["app_views.Page"]["properties"]["items"] == {
        "items": {},
        "title": "Items",
        "type": "array",
    }
    node = models["calc.ExpressionNode"]
    assert node["$ref"] == "#/$defs/ExpressionNode"  # recursive: defined once, referenced
    args = node["$defs"]["ExpressionNode"]["properties"]["args"]["items"]["anyOf"]
    assert {"$ref": "#/$defs/ExpressionNode"} in args and {"type": "string"} in args


def test_the_snapshot_pins_contracts_that_other_systems_store() -> None:
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert snapshot["contract_version"] == "2.1.0"
    payload = snapshot["models"]["payload.PayloadV1"]
    assert payload["properties"]["payload_schema_version"]["const"] == "payload.v1"
    assert "report_period_end_int" not in payload["required"]
    assert "normalized_artifact_id" in payload["required"]
    assert snapshot["enums"]["enums.DocStatus"] == ["active", "withdrawn", "superseded"]
    assert snapshot["enums"]["enums.FormFamily"][:3] == ["10-K", "10-Q", "8-K"]
    plan = snapshot["models"]["agent.Plan"]["properties"]
    assert plan["plan_version"]["const"] == "plan.v1"
    request = snapshot["models"]["agent.ResearchRequest"]
    assert "query_run_id" in request["properties"] and "query_run_id" not in request["required"]
    # The SEC mirrors are tolerant, CII's own shapes are closed.
    assert snapshot["models"]["sec_payloads.SubmissionsDoc"]["additionalProperties"] is True
    assert snapshot["models"]["sec_payloads.FilingDocumentList"]["additionalProperties"] is False
