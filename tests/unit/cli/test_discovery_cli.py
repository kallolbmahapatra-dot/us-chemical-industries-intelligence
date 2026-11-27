"""``python -m cii.cli.discovery`` (bulk census CLI). Synthetic ZIPs only; no network."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

import cii.cli.discovery as cli
from cii.app_services.composition import Application, ObjectStoreBinding, Overrides
from cii.app_services.composition import build_application as real_build
from cii.app_services.providers import StorageTarget
from cii.catalogue.census_export import MANIFEST_JSON, MASTER_JSON
from cii.config import Settings
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import SecError
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.bulk_zip import standard_census
from tests.fakes.sec import FakeSecServer, ok
from tests.helpers import BASE_ENV

BULK_PATH = "/Archives/edgar/daily-index/bulkdata/submissions.zip"


def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **extra: str) -> None:
    for key in list(os.environ):
        if key.startswith("CII_"):
            monkeypatch.delenv(key)
    values = {
        **BASE_ENV,
        "CII_SESSION_HMAC_KEY": "discovery-cli-test-hmac-key-0123456789abcdef",
        "CII_WORK_DIR": str(tmp_path / "work"),
        **extra,
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)


def _zip(tmp_path: Path) -> Path:
    path = tmp_path / "census.zip"
    path.write_bytes(standard_census().build())
    return path


def test_census_file_writes_the_catalogue_offline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    args = ["census-file", str(_zip(tmp_path)), "--out", str(out)]
    code = cli.main([*args, "--label", "synthetic_test_data"])
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["persisted"] is False and result["all_checks_hold"] is True
    assert result["data_label"] == "synthetic_test_data" and result["candidates"] == 7
    assert MANIFEST_JSON in result["files"]
    master = json.loads((out / MASTER_JSON).read_text())
    assert master["data_label"] == "synthetic_test_data" and master["issuer_count"] == 8
    assert {r["legal_domicile_class"] for r in master["issuers"]} == {
        "us_state_or_dc",
        "code_not_in_us_reference",
    }


def test_the_offline_service_cannot_reach_sec(tmp_path: Path) -> None:
    service = cli.offline_discovery(tmp_path)
    with pytest.raises(SecError) as caught:
        service.run_bulk_census(dry_run=True)
    assert caught.value.code is ErrorCode.SEC_EGRESS_LOCK_HELD


def test_census_file_refuses_a_missing_or_invalid_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    label = ["--out", str(tmp_path / "o"), "--label", "local_file_unverified"]
    missing = cli.main(["census-file", str(tmp_path / "nope.zip"), *label])
    assert missing == cli.EXIT_INVALID
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    refused = cli.main(["census-file", str(bad), *label])
    assert refused == cli.EXIT_REFUSED
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error_code"] == "SEC_SCHEMA_MISMATCH"
    assert not (tmp_path / "o").exists()


def test_bulk_census_is_refused_without_egress_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _env(monkeypatch, tmp_path)

    def never(*_args: Any, **_kwargs: Any) -> Application:
        raise AssertionError("nothing may be composed without SEC egress authorization")

    monkeypatch.setattr(cli, "build_application", never)
    code = cli.main(["bulk-census", "--out", str(tmp_path / "o"), "--dry-run"])
    assert code == cli.EXIT_REFUSED
    assert "CII_SEC_EGRESS_AUTHORIZED" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_bulk_census_reports_incomplete_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _env(monkeypatch, tmp_path)
    monkeypatch.delenv("CII_SEC_USER_AGENT_EMAIL")
    assert cli.main(["bulk-census", "--out", str(tmp_path / "o")]) == cli.EXIT_CONFIG


def _patched_build(server: FakeSecServer, tmp_path: Path, *, store: bool) -> Any:
    def build(settings: Settings, **_kwargs: Any) -> Application:
        binding = (
            ObjectStoreBinding(
                store=LocalObjectStore(tmp_path / "objects"),
                target=StorageTarget(provider="local", bucket="cii-artifacts"),
                writes_authorized=True,
            )
            if store
            else None
        )
        return real_build(
            settings,
            overrides=Overrides(
                use_database=False, sec_transport=server.transport(), object_store=binding
            ),
        )

    return build


def test_a_stored_bulk_census_needs_a_database_and_artifact_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _env(monkeypatch, tmp_path, CII_SEC_EGRESS_AUTHORIZED="true")
    server = FakeSecServer()
    monkeypatch.setattr(cli, "build_application", _patched_build(server, tmp_path, store=False))
    assert cli.main(["bulk-census", "--out", str(tmp_path / "o")]) == cli.EXIT_REFUSED
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert "database" in error["missing"] and "object_store" in error["missing"]
    assert server.requests == []


def test_a_dry_run_bulk_census_labels_its_output_as_live_sec_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The transport is a mock serving a synthetic ZIP: this proves the live command's labelling
    # and flow only; the files of this test are not SEC data.
    _env(monkeypatch, tmp_path, CII_SEC_EGRESS_AUTHORIZED="true")
    server = FakeSecServer().add(
        BULK_PATH, ok(standard_census().build(), content_type="application/zip")
    )
    monkeypatch.setattr(cli, "build_application", _patched_build(server, tmp_path, store=True))
    out = tmp_path / "o"
    assert cli.main(["bulk-census", "--out", str(out), "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["data_label"] == "real_sec_data" and result["persisted"] is False
    assert server.paths == [BULK_PATH]
    assert json.loads((out / MASTER_JSON).read_text())["issuer_count"] == 8
