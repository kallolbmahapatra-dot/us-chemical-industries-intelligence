"""Static checks of the deployment artifacts: they must stay safe and complete as files change."""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest
import yaml

from tests.helpers import REPO_ROOT

DOCKERFILE = REPO_ROOT / "docker" / "Dockerfile.production"
COMPOSE = REPO_ROOT / "compose.production.yaml"
RENDER = REPO_ROOT / "deploy" / "render.yaml"
DOCS = REPO_ROOT / "docs" / "deployment"
SECRET_NAME = re.compile(r"(KEY|SECRET|TOKEN|PASSWORD|PASSCODE|_PEM|DATABASE_URL|CREDENTIAL)", re.IGNORECASE)

REQUIRED_DOCS = (
    "DEPLOYMENT_ARCHITECTURE.md",
    "DEPLOYMENT_GUIDE.md",
    "ENVIRONMENT_VARIABLES.md",
    "SECURITY_CHECKLIST.md",
    "ROLLBACK_PROCEDURE.md",
    "BACKUP_AND_RECOVERY.md",
    "POST_DEPLOYMENT_VALIDATION.md",
    "PLATFORM_SELECTION.md",
    "DATA_RETENTION_AND_LOGGING.md",
)


def _instructions() -> list[tuple[str, str]]:
    """``(INSTRUCTION, arguments)`` pairs of the Dockerfile, line continuations joined."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    joined = re.sub(r"\\\n", " ", text)
    pairs = []
    for line in joined.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            name, _, rest = stripped.partition(" ")
            pairs.append((name.upper(), rest))
    return pairs


# ------------------------------------------------------------------------------- production image
def test_every_base_image_is_pinned_by_digest() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"^ARG PYTHON_IMAGE=python:3\.12-slim@sha256:[0-9a-f]{64}$", text, re.MULTILINE)
    froms = [args for name, args in _instructions() if name == "FROM"]
    assert froms and all(args.startswith("${PYTHON_IMAGE}") for args in froms)


def test_the_image_runs_as_a_non_root_user_and_ends_there() -> None:
    users = [args for name, args in _instructions() if name == "USER"]
    assert users, "a USER instruction is required"
    assert re.fullmatch(r"[1-9][0-9]{3,}:[1-9][0-9]{3,}", users[-1]), users[-1]
    last_user_index = max(i for i, (name, _a) in enumerate(_instructions()) if name == "USER")
    assert [n for n, _a in _instructions()][last_user_index:].count("RUN") == 0  # nothing runs after


def test_no_secret_is_baked_into_the_image_environment() -> None:
    for name, args in _instructions():
        if name in ("ENV", "ARG"):
            for assignment in re.findall(r"([A-Z][A-Z0-9_]+)=", args):
                assert not SECRET_NAME.search(assignment) or assignment in {"CII_RUNTIME_SECRETS_DIR"}, assignment


def test_only_runtime_sources_are_copied_into_the_runtime_stage() -> None:
    instructions = _instructions()
    start = next(i for i, (n, a) in enumerate(instructions) if n == "FROM" and a.endswith("AS runtime"))
    runtime = instructions[start:]
    copied = [a.split()[-2] for n, a in runtime if n == "COPY" and "--from" not in a]
    allowed = {"alembic.ini", ".streamlit", "config", "prompts", "db", "api_contract", "app", "cii"}
    assert set(copied) <= allowed, set(copied) - allowed
    for forbidden in ("tests", "architecture-design", "docs", "reports", ".git", ".env", "tools", "docker"):
        assert forbidden not in copied
    assert all(name != "ADD" for name, _a in instructions)  # no remote fetch in the image


def test_dependencies_come_from_the_hash_locked_file_without_dev_tools() -> None:
    sync = [args for name, args in _instructions() if name == "RUN" and "uv sync" in args]
    assert sync and all("--locked" in args and "--no-dev" in args for args in sync)
    runtime_runs = " ".join(args for name, args in _instructions() if name == "RUN")
    assert runtime_runs.count("pip install") == 1 and 'uv==' in runtime_runs  # only uv itself, pinned


def test_the_image_has_a_health_check_a_stop_signal_and_an_exec_form_entrypoint() -> None:
    names = [n for n, _a in _instructions()]
    assert {"HEALTHCHECK", "STOPSIGNAL", "ENTRYPOINT"} <= set(names)
    entry = next(a for n, a in _instructions() if n == "ENTRYPOINT")
    assert entry.startswith("[") and "cii.deploy.entrypoint" in entry  # exec form: signals reach Python
    assert next(a for n, a in _instructions() if n == "STOPSIGNAL") == "SIGTERM"


def test_dockerignore_keeps_secrets_and_certificates_out_of_the_build_context() -> None:
    lines = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for pattern in (".git", ".env", ".env.*", "*.pem", "*.key", "*.crt"):
        assert pattern in lines
    assert lines.index("!.env.example") > lines.index(".env.*")  # the exception must come last


# ------------------------------------------------------------------------------------------ compose
def _compose() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_the_validation_stack_publishes_only_loopback_ports_and_runs_hardened() -> None:
    services = _compose()["services"]
    for name, service in services.items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), (name, port)
    for name in ("web", "worker", "migrate"):
        service = services[name]
        assert service["read_only"] is True and service["cap_drop"] == ["ALL"], name
        assert "no-new-privileges:true" in service["security_opt"], name


def test_the_validation_stack_has_no_literal_secret_and_is_not_labelled_production() -> None:
    for name, service in _compose()["services"].items():
        for key, value in (service.get("environment") or {}).items():
            if SECRET_NAME.search(key):
                assert str(value).startswith("${") or "@postgres" in str(value), (name, key)
        assert (service.get("environment") or {}).get("CII_ENVIRONMENT") != "production", name


def test_the_session_key_has_no_default_in_the_validation_stack() -> None:
    value = _compose()["services"]["web"]["environment"]["CII_SESSION_HMAC_KEY"]
    assert value.startswith("${CII_SESSION_HMAC_KEY:?")  # required: fails loudly when unset


# ------------------------------------------------------------------------------------ Render manifest
def _render() -> dict:
    return yaml.safe_load(RENDER.read_text(encoding="utf-8"))


def test_the_manifest_deploys_one_instance_and_never_deploys_automatically() -> None:
    services = _render()["services"]
    assert [s["name"] for s in services] == ["cii-web"]  # the worker is commented out until authorised
    web = services[0]
    # autoDeploy is deprecated in Render's Blueprint spec (2026-11-26); autoDeployTrigger "off" replaces
    # autoDeploy: false. The deprecated key must not reappear (it would be ignored next to the new one).
    assert web["numInstances"] == 1 and web["autoDeployTrigger"] == "off" and "autoDeploy" not in web
    assert web["healthCheckPath"] == "/_stcore/health"
    assert (REPO_ROOT / web["dockerfilePath"]).is_file()


def test_the_manifest_uses_only_the_free_plan() -> None:
    """Owner decision of 2026-11-26: Render, FREE ONLY. Every service in the Blueprint is on `free`."""
    services = _render()["services"]
    assert services and all(service["plan"] == "free" for service in services)
    assert all(service["type"] == "web" for service in services)  # no free workers or cron jobs


def test_the_manifest_holds_no_secret_value() -> None:
    for entry in _render()["services"][0]["envVars"]:
        if SECRET_NAME.search(entry["key"]):
            assert "value" not in entry, entry["key"]
            assert entry.get("sync") is False or entry.get("generateValue") is True, entry["key"]


def test_the_manifest_sets_the_safe_production_defaults() -> None:
    values = {e["key"]: e.get("value") for e in _render()["services"][0]["envVars"]}
    assert values["CII_ENVIRONMENT"] == "production"
    assert values["CII_API_INTERNAL_ROUTES_ENABLED"] == "false"
    assert values["CII_LOG_LEVEL"] != "DEBUG"
    assert "CII_API_CORS_ORIGINS" not in values  # empty CORS: the browser never calls the API


def test_every_manifest_variable_is_documented() -> None:
    documented = (DOCS / "ENVIRONMENT_VARIABLES.md").read_text(encoding="utf-8")
    for entry in _render()["services"][0]["envVars"]:
        assert f"`{entry['key']}`" in documented, entry["key"]


# ------------------------------------------------------------------------------------------- docs
def test_every_required_document_exists_and_is_not_empty() -> None:
    for name in REQUIRED_DOCS:
        path = DOCS / name
        assert path.is_file() and len(path.read_text(encoding="utf-8")) > 500, name


def test_the_variable_reference_lists_every_variable_the_code_reads() -> None:
    sources = [
        "cii/config.py", "app/config.py", "cii/deploy/pem.py", "cii/deploy/entrypoint.py",
        "cii/deploy/healthcheck.py", "cii/deploy/guard.py", "cii/platform/jobs/heartbeat.py",
        "cii/platform/migrations.py", "cii/api/main.py", "cii/cli/worker.py",
    ]
    found: set[str] = set()
    for source in sources:
        found |= set(re.findall(r"\bCII_[A-Z0-9_]*[A-Z0-9]\b", (REPO_ROOT / source).read_text(encoding="utf-8")))
    documented = (DOCS / "ENVIRONMENT_VARIABLES.md").read_text(encoding="utf-8")
    assert not [name for name in sorted(found) if f"`{name}`" not in documented]


def test_the_documents_contain_no_credential_shaped_value() -> None:
    patterns = (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(r"postgres(?:ql)?://[^\s:/@]+:[^\s@]{3,}@"),  # a URL with an embedded password
        re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"),  # a JWT
        re.compile(r"\b(?:sk|pk)[-_][A-Za-z0-9]{20,}"),
    )
    for path in [*DOCS.glob("*.md"), RENDER, COMPOSE, DOCKERFILE]:
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            assert not pattern.search(text), (path.name, pattern.pattern)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not available")
def test_no_certificate_or_key_file_is_tracked_in_git() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout.splitlines()
    if not tracked:
        pytest.skip("not a git checkout")
    suspicious = [
        t for t in tracked
        if t.lower().endswith((".pem", ".key", ".crt", ".p12", ".pfx", ".p7b", ".p7c", ".jks"))
        and not t.startswith("architecture-design")
    ]
    assert suspicious == []
