"""Entrypoint: configuration errors exit 78, the UI never receives provider secrets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cii.deploy import entrypoint
from cii.deploy.entrypoint import EXIT_CONFIG, main, ui_environment
from tests.unit.deploy.test_guard import SAFE

SECRETS = {
    "CII_IIT_API_KEY": "chat-key-DO-NOT-LEAK",
    "CII_IIT_EMBEDDING_API_KEY": "embedding-key-DO-NOT-LEAK",
    "CII_QDRANT_API_KEY": "qdrant-key-DO-NOT-LEAK",
    "CII_DATABASE_URL": "postgresql://cii_app:secret-DO-NOT-LEAK@db.cii-test.dev:5432/cii",
    "CII_SESSION_HMAC_KEY": "session-hmac-key-DO-NOT-LEAK-0123456789abcdef",
    "CII_OBJECT_STORE_SECRET_ACCESS_KEY": "s3-secret-DO-NOT-LEAK-55aa",
    "CII_MIGRATION_DATABASE_URL": "postgresql://cii_migrator:secret-DO-NOT-LEAK@db.cii-test.dev/cii",
}


def test_the_ui_environment_is_an_allow_list_without_any_secret() -> None:
    env = {**SECRETS, "PATH": "/usr/bin", "HOME": "/home/cii", "CII_UI_TRUSTED_PROXY_HOPS": "1",
           "CII_ENVIRONMENT": "production", "UNRELATED_TOKEN": "x"}
    child = ui_environment(env, api_port=8000)
    assert not set(SECRETS) & set(child)
    assert "UNRELATED_TOKEN" not in child
    assert child["CII_UI_API_MODE"] == "live"
    assert child["CII_API_BASE_URL"] == "http://127.0.0.1:8000"
    assert child["CII_UI_TRUSTED_PROXY_HOPS"] == "1" and child["PATH"] == "/usr/bin"
    assert child["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] == "false"


def _environment(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    for name in list(__import__("os").environ):
        if name.startswith(("CII_", "PORT")):
            monkeypatch.delenv(name)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_check_passes_a_safe_production_configuration(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _environment(monkeypatch, SAFE)
    assert main(["check"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True and report["environment"] == "production"


def test_check_blocks_an_unsafe_production_configuration_without_leaking(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _environment(monkeypatch, {**SAFE, "CII_API_INTERNAL_ROUTES_ENABLED": "true", **SECRETS})
    assert main(["check"]) == EXIT_CONFIG
    captured = capsys.readouterr()
    assert "internal_routes_enabled" in captured.out
    assert "DO-NOT-LEAK" not in captured.out + captured.err


def test_a_configuration_error_exits_78_and_names_the_variable_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _environment(monkeypatch, {"CII_ENVIRONMENT": "production"})  # SEC contact missing
    assert main(["check"]) == EXIT_CONFIG
    assert "CII_SEC_USER_AGENT_ORG" in capsys.readouterr().err


def test_an_unknown_role_is_a_usage_error() -> None:
    assert main(["bogus"]) == 2
    assert main([]) == 2


def test_the_container_role_can_be_switched_by_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[str] = []
    monkeypatch.setattr(entrypoint, "run_bootstrap", lambda env: called.append("bootstrap") or 0)
    monkeypatch.setattr(entrypoint, "run_web", lambda env: called.append("web") or 0)
    _environment(monkeypatch, {**SAFE, "CII_CONTAINER_ROLE": "bootstrap"})
    assert main(["web"]) == 0
    assert called == ["bootstrap"]
    _environment(monkeypatch, {**SAFE, "CII_CONTAINER_ROLE": "alembic"})
    assert main(["web"]) == 2  # migrations are never started by configuration
    _environment(monkeypatch, {**SAFE, "CII_CONTAINER_ROLE": ""})
    assert main(["web"]) == 0
    assert called == ["bootstrap", "web"]


def test_web_role_binds_the_api_to_loopback_and_hides_secrets_from_the_ui(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _environment(monkeypatch, {**SAFE, **SECRETS, "PORT": "10000"})
    captured: dict[str, object] = {}

    class FakeSupervisor:
        def __init__(self, specs: list[entrypoint.ChildSpec]) -> None:
            captured["specs"] = {spec.name: spec for spec in specs}

        def install_signal_handlers(self) -> None: ...

        def run(self) -> int:
            return 0

    monkeypatch.setattr(entrypoint, "Supervisor", FakeSupervisor)
    assert main(["web"]) == 0
    specs = captured["specs"]
    api, ui = specs["api"], specs["ui"]  # type: ignore[index]
    assert api.env["CII_API_HOST"] == "127.0.0.1" and api.env["CII_API_PORT"] == "8000"
    assert api.env["CII_API_TRUSTED_PROXY_HOPS"] == "1"
    assert api.env["CII_DATABASE_URL"] == SECRETS["CII_DATABASE_URL"]  # the API needs its own secrets
    assert not set(SECRETS) & set(ui.env)  # the UI never does
    assert "--server.port=10000" in ui.argv and "--server.address=0.0.0.0" in ui.argv
    assert ui.env["CII_API_BASE_URL"] == "http://127.0.0.1:8000"


def test_web_role_moves_the_api_off_the_ui_port_and_refuses_an_explicit_clash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    recorded: list[entrypoint.ChildSpec] = []

    class Recorder:
        def __init__(self, specs: list[entrypoint.ChildSpec]) -> None:
            recorded[:] = specs

        def install_signal_handlers(self) -> None: ...

        def run(self) -> int:
            return 0

    monkeypatch.setattr(entrypoint, "Supervisor", Recorder)
    _environment(monkeypatch, {**SAFE, "PORT": "8000"})
    assert main(["web"]) == 0
    assert {s.name: s.env.get("CII_API_PORT") for s in recorded}["api"] == "8001"
    _environment(monkeypatch, {**SAFE, "PORT": "8000", "CII_API_PORT": "8000"})
    assert main(["web"]) == EXIT_CONFIG


def test_pem_variables_are_materialized_before_settings_are_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from tests.unit.deploy.test_pem import ONE

    _environment(
        monkeypatch,
        {
            **SAFE,
            "CII_DATABASE_SSL_ROOT_CERT_PEM": ONE,
            "CII_RUNTIME_SECRETS_DIR": str(tmp_path / "s"),
        },
    )
    assert main(["check"]) == 0  # Settings accepted the generated file path as an existing file
    assert (tmp_path / "s" / "database-ca.crt").is_file()
    assert "BEGIN CERTIFICATE" not in capsys.readouterr().out


def test_the_api_hop_default_is_applied_before_the_guard_reads_the_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression: the guard once saw API hops 0 and reported a mismatch the entrypoint then fixed."""
    captured: dict[str, entrypoint.ChildSpec] = {}

    class Recorder:
        def __init__(self, specs: list[entrypoint.ChildSpec]) -> None:
            captured.update({spec.name: spec for spec in specs})

        def install_signal_handlers(self) -> None: ...

        def run(self) -> int:
            return 0

    monkeypatch.setattr(entrypoint, "Supervisor", Recorder)
    _environment(monkeypatch, {k: v for k, v in SAFE.items() if k != "CII_API_TRUSTED_PROXY_HOPS"})
    assert main(["web"]) == 0
    assert "proxy_hops_mismatch" not in capsys.readouterr().err
    assert captured["api"].env["CII_API_TRUSTED_PROXY_HOPS"] == "1"


def test_streamlit_is_started_through_the_launcher_that_skips_the_public_ip_lookup() -> None:
    argv = entrypoint._streamlit_argv(8501)
    assert argv[1:4] == ("-m", "cii.deploy.streamlit_launcher", "run")
