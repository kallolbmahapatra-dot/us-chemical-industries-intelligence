"""Container entrypoint: ``python -m cii.deploy.entrypoint <role> [args...]``.

Roles
    ``web``     the public service: Streamlit UI on ``$PORT`` plus the API on 127.0.0.1 (supervised)
    ``api``     the API alone (when it is deployed as its own service)
    ``ui``      the UI alone, talking to an https API (``CII_API_BASE_URL``)
    ``worker``  the job worker (no port; heartbeat file for the health probe)
    ``check``   review the configuration and exit; contacts nothing
    ``bootstrap`` one-shot corpus load (discovery -> serving index) with a status page on ``$PORT``
    ``alembic`` run an operator-chosen alembic command (migrations are never automatic)

Every role first turns ``CII_*_PEM`` variables into private certificate files
(``cii.deploy.pem``). Every role except ``ui`` and ``alembic`` then validates ``Settings`` and runs
the start-up guard (``cii.deploy.guard``): in production an unsafe configuration stops the
process with exit code 78 and the reason on stderr, before any port is opened.

The UI child never receives provider credentials: it gets an allow-listed environment, so a bug
in a page cannot leak a key that the process does not have.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from cii.config import ConfigurationError, Settings
from cii.deploy.guard import Finding, Role, blocking, review_settings
from cii.deploy.healthcheck import DEFAULT_HEARTBEAT_FILE
from cii.deploy.pem import PemError, materialize_pem_files
from cii.deploy.supervisor import ChildSpec, Supervisor
from cii.platform.jobs.heartbeat import HEARTBEAT_VARIABLE

EXIT_CONFIG = 78  # EX_CONFIG (sysexits.h)
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_UI_PORT = 8501
DEFAULT_API_PORT = 8000

# What the UI process may see. Provider credentials (IIT, Qdrant, Supabase, SEC, database, session
# key) are deliberately absent.
UI_ENV_NAMES = frozenset(
    {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "TZ",
        "PYTHONPATH",
        "PYTHONUNBUFFERED",
        "PYTHONDONTWRITEBYTECODE",
        "VIRTUAL_ENV",
        "CII_ENVIRONMENT",
        "CII_LOG_LEVEL",
        "CII_API_BASE_URL",
        "PORT",
    }
)
UI_ENV_PREFIXES = ("CII_UI_", "STREAMLIT_")


def ui_environment(env: Mapping[str, str], *, api_port: int | None) -> dict[str, str]:
    """The environment of the UI child: an allow-list, pointed at the loopback API if given."""
    allowed = {
        name: value
        for name, value in env.items()
        if name in UI_ENV_NAMES or name.startswith(UI_ENV_PREFIXES)
    }
    allowed["CII_UI_API_MODE"] = "live"
    if api_port is not None:
        allowed["CII_API_BASE_URL"] = f"http://127.0.0.1:{api_port}"
    allowed.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")
    return allowed


def _port(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or not 1024 <= int(raw) <= 65535:
        raise ConfigurationError(f"{name} must be a port between 1024 and 65535")
    return int(raw)


def _emit(findings: Sequence[Finding]) -> None:
    for finding in findings:
        print(json.dumps({"event": "config_finding", **finding.as_dict()}), file=sys.stderr)


def _prepare(env: dict[str, str], *, role: Role, guard: bool = True) -> Settings:
    env.update(materialize_pem_files(env))
    settings = Settings.from_env(env)
    if guard:
        findings = review_settings(settings, env, role=role)
        _emit(findings)
        if settings.environment == "production" and blocking(findings):
            raise ConfigurationError("unsafe production configuration; see config_finding events")
    return settings


def _streamlit_argv(port: int) -> tuple[str, ...]:
    return (
        sys.executable,
        "-m",
        "cii.deploy.streamlit_launcher",  # Streamlit's CLI minus its public-IP lookup
        "run",
        "app/main.py",
        "--server.address=0.0.0.0",
        f"--server.port={port}",
        "--server.headless=true",
    )


def _api_answers(port: int) -> bool:
    """True once the loopback API answers its liveness probe (the UI is started after that)."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
    try:
        with opener.open(f"http://127.0.0.1:{port}/health/live", timeout=2) as response:
            return bool(response.status == 200)
    except OSError:
        return False


def run_web(env: dict[str, str]) -> int:
    # The UI forwards exactly one visitor address to the API, so the API trusts exactly one hop.
    # Applied before the guard reads the settings, so the review sees what the process will run with.
    if env.get("CII_UI_TRUSTED_PROXY_HOPS", "0").strip() not in ("", "0"):
        env.setdefault("CII_API_TRUSTED_PROXY_HOPS", "1")
    _prepare(env, role="web")
    ui_port = _port(env, "CII_UI_PORT", _port(env, "PORT", DEFAULT_UI_PORT))
    api_port = _port(env, "CII_API_PORT", DEFAULT_API_PORT)
    if api_port == ui_port:
        if "CII_API_PORT" in env:
            raise ConfigurationError("CII_API_PORT must differ from the public UI port")
        api_port += 1
    api_env = dict(env)
    api_env["CII_API_HOST"] = "127.0.0.1"  # never reachable from outside the container
    api_env["CII_API_PORT"] = str(api_port)
    ui_env = ui_environment(env, api_port=api_port)
    ui_env["PORT"] = str(ui_port)
    supervisor = Supervisor(
        [
            ChildSpec(
                "api",
                (sys.executable, "-m", "cii.api.main"),
                api_env,
                str(REPOSITORY_ROOT),
                ready=lambda: _api_answers(api_port),
            ),
            ChildSpec("ui", _streamlit_argv(ui_port), ui_env, str(REPOSITORY_ROOT)),
        ]
    )
    supervisor.install_signal_handlers()
    return supervisor.run()


def run_api(env: dict[str, str]) -> int:
    _prepare(env, role="api")
    env.setdefault("CII_API_HOST", "0.0.0.0")  # the platform routes to this port
    if "CII_API_PORT" not in env and env.get("PORT", "").strip():
        env["CII_API_PORT"] = env["PORT"].strip()
    os.execvpe(sys.executable, [sys.executable, "-m", "cii.api.main"], env)


def run_ui(env: dict[str, str]) -> int:
    port = _port(env, "CII_UI_PORT", _port(env, "PORT", DEFAULT_UI_PORT))
    child = ui_environment(env, api_port=None)
    child["PORT"] = str(port)
    os.chdir(REPOSITORY_ROOT)
    os.execvpe(sys.executable, list(_streamlit_argv(port)), child)


def run_worker(env: dict[str, str]) -> int:
    _prepare(env, role="worker")
    env.setdefault(HEARTBEAT_VARIABLE, DEFAULT_HEARTBEAT_FILE)
    os.execvpe(sys.executable, [sys.executable, "-m", "cii.cli.worker"], env)


def run_bootstrap(env: dict[str, str]) -> int:
    """One-shot corpus load with a status page on $PORT (``cii.deploy.bootstrap_role``)."""
    from cii.deploy import bootstrap_role

    env.update(materialize_pem_files(env))
    port = _port(env, "PORT", DEFAULT_UI_PORT)
    os.chdir(REPOSITORY_ROOT)
    return bootstrap_role.run(env, port=port)


def run_check(env: dict[str, str]) -> int:
    settings = _prepare(env, role="web", guard=False)  # report every finding instead of stopping
    findings = review_settings(settings, env, role="web")
    errors = blocking(findings) if settings.environment == "production" else []
    print(
        json.dumps(
            {
                "environment": settings.environment,
                "ok": not errors,
                "findings": [finding.as_dict() for finding in findings],
            },
            indent=2,
        )
    )
    return EXIT_CONFIG if errors else 0


def run_alembic(env: dict[str, str], args: Sequence[str]) -> int:
    env.update(materialize_pem_files(env))
    os.chdir(REPOSITORY_ROOT)
    os.execvpe("alembic", ["alembic", *args], env)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    roles = ("web", "api", "ui", "worker", "check", "alembic", "bootstrap")
    if not args or args[0] not in roles:
        print("usage: python -m cii.deploy.entrypoint {" + "|".join(roles) + "} [args]", file=sys.stderr)
        return 2
    role, rest = args[0], args[1:]
    env = dict(os.environ)
    # A platform without a per-service start command (or an operator) can switch the role by
    # configuration: CII_CONTAINER_ROLE=bootstrap runs the one-shot load instead of the web role.
    override = env.get("CII_CONTAINER_ROLE", "").strip()
    if override:
        if override not in roles or override == "alembic":
            print(
                json.dumps({"event": "configuration_error", "message": "CII_CONTAINER_ROLE is not a role"}),
                file=sys.stderr,
            )
            return 2
        role, rest = override, []
    try:
        if role == "web":
            return run_web(env)
        if role == "api":
            return run_api(env)
        if role == "ui":
            return run_ui(env)
        if role == "worker":
            return run_worker(env)
        if role == "check":
            return run_check(env)
        if role == "bootstrap":
            return run_bootstrap(env)
        return run_alembic(env, rest)
    except (ConfigurationError, PemError) as exc:  # messages name variables, never values
        print(json.dumps({"event": "configuration_error", "message": str(exc)}), file=sys.stderr)
        return EXIT_CONFIG


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
