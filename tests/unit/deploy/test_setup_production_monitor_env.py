"""The owner's environment-setup helper (tools/setup_production_monitor_env.py): the secret names come from the
workflow, nothing is written without --apply or when a value is missing on Render, values reach ``gh`` only on
standard input and never appear in the output, and the environment is restricted to the branch main."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("setup_monitor_env", ROOT / "tools" / "setup_production_monitor_env.py")
assert _spec is not None and _spec.loader is not None
tool = importlib.util.module_from_spec(_spec)
sys.modules["setup_monitor_env"] = tool
_spec.loader.exec_module(tool)

EXPECTED = {
    "CII_WORKER_DATABASE_URL", "CII_DATABASE_SSL_ROOT_CERT_PEM", "CII_SEC_USER_AGENT_ORG", "CII_SEC_USER_AGENT_EMAIL",
    "CII_OBJECT_STORE_ENDPOINT_URL", "CII_OBJECT_STORE_REGION", "CII_OBJECT_STORE_BUCKET", "CII_OBJECT_STORE_ACCESS_KEY_ID",
    "CII_OBJECT_STORE_SECRET_ACCESS_KEY", "CII_QDRANT_URL", "CII_QDRANT_API_KEY", "CII_IIT_EMBEDDING_API_KEY",
    "CII_IIT_EMBEDDING_CA_BUNDLE_PEM",
}


def _values() -> dict[str, str]:
    values = {name: f"VALUE-OF-{name}-s3cr3t" for name in EXPECTED}
    values["CII_DATABASE_SSL_ROOT_CERT_PEM"] = "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n"
    values["CII_SESSION_HMAC_KEY"] = "not-for-the-monitor"
    return values


class FakeGh:
    def __init__(self, policies: list[dict[str, str]] | None = None) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.policies = policies if policies is not None else []
        self.secrets: dict[str, str] = {}

    def __call__(self, cmd: list[str], *, input: str | None = None, **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((cmd, input))
        args = cmd[1:]
        stdout = ""
        if args[:2] == ["secret", "set"]:
            assert input is not None
            self.secrets[args[2]] = input
        elif args[:2] == ["secret", "list"]:
            stdout = json.dumps([{"name": n} for n in self.secrets])
        elif args[:1] == ["api"] and args[-1].endswith("deployment-branch-policies") and "-X" not in args:
            stdout = json.dumps({"branch_policies": self.policies})
        elif args[:1] == ["api"] and "POST" in args:
            self.policies.append({"name": "main", "type": "branch"})
        return subprocess.CompletedProcess(cmd, 0, stdout, "")


def _run(argv: list[str], gh: FakeGh, values: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    monkeypatch.setenv("RENDER_API_KEY", "rnd_dummy")
    lines: list[str] = []
    code = tool.main(argv, run=gh, fetch=lambda _s, _k: values, out=lines.append)
    return code, "\n".join(lines)


def test_the_secret_names_are_the_thirteen_the_workflow_references() -> None:
    assert set(tool.required_secret_names()) == EXPECTED


def test_the_plan_checks_presence_and_writes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    gh = FakeGh()
    code, output = _run([], gh, _values(), monkeypatch)
    assert code == tool.EXIT_OK
    assert gh.calls == []
    assert output.count("present on Render") == 13


def test_a_secret_missing_on_render_refuses_before_any_write(monkeypatch: pytest.MonkeyPatch) -> None:
    values = _values()
    values["CII_OBJECT_STORE_REGION"] = ""
    gh = FakeGh()
    code, output = _run(["--apply"], gh, values, monkeypatch)
    assert code == tool.EXIT_REFUSED
    assert gh.calls == []
    assert "CII_OBJECT_STORE_REGION: MISSING on Render" in output


def test_without_a_render_key_nothing_happens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    gh = FakeGh()
    lines: list[str] = []
    assert tool.main(["--apply"], run=gh, fetch=lambda _s, _k: _values(), out=lines.append) == tool.EXIT_REFUSED
    assert gh.calls == []


def test_apply_restricts_the_environment_to_main_and_passes_values_only_on_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    values = _values()
    gh = FakeGh()
    code, output = _run(["--apply"], gh, values, monkeypatch)
    assert code == tool.EXIT_OK
    put = [c for c, _ in gh.calls if "PUT" in c]
    assert put and put[0][-3].endswith("/environments/production-monitor")
    body = json.loads(next(i for c, i in gh.calls if "PUT" in c) or "{}")
    assert body["deployment_branch_policy"] == {"protected_branches": False, "custom_branch_policies": True}
    assert body["reviewers"] is None
    assert ["name=main", "type=branch"] == [a for a in next(c for c, _ in gh.calls if "POST" in c) if "=" in a]
    assert gh.secrets == {name: values[name] for name in EXPECTED}  # exactly the 13, not the web-only ones
    for cmd, _ in gh.calls:  # no value on any command line
        assert not any(v in " ".join(cmd) for v in values.values())
    assert not any(v in output for v in values.values())
    assert "13 of 13 required secrets present" in output


def test_another_branch_rule_is_refused_before_any_secret_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    gh = FakeGh(policies=[{"name": "main", "type": "branch"}, {"name": "claude/*", "type": "branch"}])
    code, output = _run(["--apply"], gh, _values(), monkeypatch)
    assert code == tool.EXIT_REFUSED
    assert gh.secrets == {}
    assert "claude/*" in output


def test_verify_reports_missing_and_unused_secrets() -> None:
    gh = FakeGh()
    gh.secrets = {name: "x" for name in EXPECTED if name != "CII_QDRANT_API_KEY"} | {"CII_DATABASE_URL": "x"}
    lines: list[str] = []
    code = tool.main(["--verify"], run=gh, fetch=lambda _s, _k: {}, out=lines.append)
    assert code == tool.EXIT_REFUSED
    assert "  CII_QDRANT_API_KEY: MISSING" in lines
    assert any("CII_DATABASE_URL" in line and "remove" in line for line in lines)
