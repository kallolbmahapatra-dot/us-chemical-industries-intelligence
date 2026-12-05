"""Static checks of the daily SEC monitor workflow: its schedule and its security boundaries.

GitHub rejects a workflow whose expressions use a context where it is not available, and then
runs nothing at all: no job, no log, only a failed run named after the file. These checks catch
the mistakes that would silently stop daily monitoring or widen access to production secrets.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import yaml

from tests.helpers import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "daily-sec-monitor.yml"
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
# Contexts GitHub allows in workflow-level and job-level `env`
# (docs: "Contexts > Context availability").
JOB_ENV_CONTEXTS = {"github", "secrets", "inputs", "vars", "needs", "strategy", "matrix"}


def _workflow() -> dict[Any, Any]:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _triggers() -> dict[str, Any]:
    workflow = _workflow()
    triggers = workflow.get("on", workflow.get(True))  # YAML 1.1 reads the bare key `on` as True
    assert isinstance(triggers, dict)
    return triggers


def _job() -> dict[str, Any]:
    jobs = _workflow()["jobs"]
    assert list(jobs) == ["monitor"]
    job = jobs["monitor"]
    assert isinstance(job, dict)
    return job


def _contexts(value: str) -> set[str]:
    return {m.group(1) for e in EXPRESSION.findall(value) for m in re.finditer(r"\b([a-z_]+)\.", e)}


def test_it_runs_every_day_at_six_in_the_morning_india_time() -> None:
    # 00:30 UTC = 06:00 Asia/Kolkata, every day. Day of week "0-6" (Sunday to Saturday) is the same schedule as "*";
    # the expression was re-committed from the owner's account on 5 December 2026 so the schedule is registered to it.
    assert _triggers()["schedule"] == [{"cron": "30 0 * * 0-6"}]


def test_only_the_schedule_and_a_manual_dispatch_can_start_it() -> None:
    """No pull_request (or any other) trigger: untrusted code never runs with production secrets."""
    assert set(_triggers()) == {"schedule", "workflow_dispatch"}


def test_it_runs_only_on_main_in_the_protected_environment_with_read_only_token() -> None:
    workflow, job = _workflow(), _job()
    assert workflow["permissions"] == {"contents": "read"}
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["environment"] == "production-monitor"
    assert workflow["concurrency"] == {"group": "daily-sec-monitor", "cancel-in-progress": False}
    # 360 min is GitHub's limit for a hosted job; the monitor's own budget must end well before the timeout.
    assert isinstance(job["timeout-minutes"], int) and job["timeout-minutes"] <= 360


def test_the_time_budget_ends_at_least_30_minutes_before_the_job_timeout() -> None:
    """When the budget ends the run stops starting issuers and jobs; the margin lets the one in progress finish
    and the report be written and uploaded before GitHub kills the job."""
    run = next(step["run"] for step in _job()["steps"] if "cii.cli.daily_monitor" in str(step.get("run", "")))
    budget = re.search(r"--time-budget-minutes (\d+)", run)
    assert budget is not None
    assert int(budget.group(1)) + 30 <= _job()["timeout-minutes"]


def test_job_level_env_uses_only_contexts_github_allows_there() -> None:
    """`runner.temp` in job-level env made GitHub reject the whole file (fixed); keep it out."""
    for name, value in _job()["env"].items():
        used = _contexts(str(value))
        assert used <= JOB_ENV_CONTEXTS, f"{name} uses {sorted(used - JOB_ENV_CONTEXTS)}"


def test_secrets_come_only_from_the_environment_and_are_never_echoed() -> None:
    steps = _job()["steps"]
    for step in steps:
        script = step.get("run", "")
        assert "secrets." not in script, step.get("name")
        assert not re.search(r"\b(echo|printf|cat)\b[^\n]*\$\{?CII_[A-Z_]*(KEY|URL|PEM|SECRET)", script), step.get("name")


def test_secrets_reach_only_the_steps_that_use_them() -> None:
    """Never at job level: checkout, Python setup, dependency installation (third-party build backends)
    and artifact upload run without production secrets. The presence check gets booleans only."""
    assert not any("secrets." in str(value) for value in _job()["env"].values())
    holders = {}
    for step in _job()["steps"]:
        raw = {name: str(value) for name, value in (step.get("env") or {}).items() if "secrets." in str(value)}
        if raw:
            holders[step["name"]] = raw
    assert set(holders) == {
        "Refuse visibly when the production secrets are not configured",
        "Write the CA bundles to private files (paths only are passed on)",
        "Run the daily monitor",
    }
    check = holders["Refuse visibly when the production secrets are not configured"]
    assert all("!= ''" in value for value in check.values())  # whether set, never the value
    pem = holders["Write the CA bundles to private files (paths only are passed on)"]
    assert set(pem) == {"CII_DATABASE_SSL_ROOT_CERT_PEM", "CII_IIT_EMBEDDING_CA_BUNDLE_PEM"}
    assert "CII_SESSION_HMAC_KEY" not in holders["Run the daily monitor"]  # not used by the monitor
    for step in _job()["steps"]:
        if "uses" in step:
            assert not step.get("env"), step["uses"]


def test_manual_inputs_never_reach_a_script_by_interpolation() -> None:
    """Interpolating `github.event.inputs.*` into `run:` would let a dispatcher inject shell code."""
    for step in _job()["steps"]:
        assert "github.event" not in step.get("run", ""), step.get("name")


def test_manual_runs_can_force_a_rerun_or_a_reprojection() -> None:
    inputs = _triggers()["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"mode", "max_issuers", "no_downstream", "force_rerun", "reproject_companyfacts", "retry_failed_ingests"}
    assert inputs["mode"]["default"] == "dry-run"  # a manual run writes nothing unless asked
    run = {step.get("name", ""): step for step in _job()["steps"]}["Run the daily monitor"]["run"]
    assert "--force-rerun" in run and "--reproject-companyfacts" in run and "--retry-failed-ingests" in run


def test_the_real_run_is_acknowledged_and_its_report_is_kept() -> None:
    steps = {step.get("name", ""): step for step in _job()["steps"]}
    run = steps["Run the daily monitor"]["run"]
    assert "python -m cii.cli.daily_monitor" in run
    assert "--confirm-production" in run and "--acknowledge-write-set" in run
    assert "--summary-json" in run and "--report-md" in run
    keep = steps["Keep the run report (90 days)"]
    assert keep["if"] == "always()"
    assert keep["with"]["retention-days"] == 90


_STUB_MONITOR = """
import pathlib, signal, sys, time
log = pathlib.Path(sys.argv[1])
def stop(signum, frame):
    with log.open("a") as f:
        f.write(f"signal {signum}\\n")
    time.sleep(0.6)  # releasing the lock and writing the report take a moment
    with log.open("a") as f:
        f.write("released\\n")
    sys.exit(128 + signum)
signal.signal(signal.SIGTERM, stop)
log.write_text("started\\n")
time.sleep(30)
"""


def test_a_cancel_reaches_the_monitor_once_so_it_releases_its_lock(tmp_path: Path) -> None:
    """Run 47280044395 was cancelled: GitHub signalled the step's shell, then killed uv and python as orphans, so the
    monitor never released its lock (the day stayed locked until the lease expired) and wrote no report. The step
    must forward a single SIGTERM to the monitor process and wait for it to exit."""
    run = {step.get("name", ""): step for step in _job()["steps"]}["Run the daily monitor"]["run"]
    invocation = '.venv/bin/python -m cii.cli.daily_monitor "${args[@]}" &'
    assert invocation in run and "uv run" not in run
    stub, log, output = tmp_path / "monitor.py", tmp_path / "monitor.log", tmp_path / "github_output"
    stub.write_text(_STUB_MONITOR, encoding="utf-8")
    script = run.replace(invocation, f'"{sys.executable}" "{stub}" "{log}" &')
    env = {"PATH": os.environ["PATH"], "RUNNER_TEMP": str(tmp_path), "GITHUB_OUTPUT": str(output), "INPUT_MODE": "run"}
    shell = subprocess.Popen(["bash", "-e", "-c", script], env=env)  # GitHub's shell for a run step: bash -e
    try:
        deadline = time.monotonic() + 10
        while not (log.exists() and log.read_text(encoding="utf-8")):
            assert time.monotonic() < deadline, "the stub monitor did not start"
            time.sleep(0.05)
        shell.send_signal(signal.SIGINT)  # GitHub's cancel: SIGINT to the shell, then SIGTERM
        time.sleep(0.2)
        shell.send_signal(signal.SIGTERM)
        assert shell.wait(timeout=10) == 128 + signal.SIGTERM
    finally:
        if shell.poll() is None:
            shell.kill()
    assert log.read_text(encoding="utf-8").splitlines() == ["started", f"signal {signal.SIGTERM.value}", "released"]
    assert output.read_text(encoding="utf-8").strip() == f"exit_code={128 + signal.SIGTERM}"


RENDER = REPO_ROOT / "deploy" / "render.yaml"


def _render_keys() -> set[str]:
    blueprint = yaml.safe_load(RENDER.read_text(encoding="utf-8"))
    return {item["key"] for service in blueprint["services"] for item in service.get("envVars", [])}


def _monitor_env(values: dict[str, str]) -> dict[str, str]:
    """The environment the monitor step sees: job env, then step env, where GitHub turns a secret that is not set into
    an empty string. The CA-bundle step has written the database CA path to GITHUB_ENV."""
    job = _job()
    step = next(s for s in job["steps"] if s.get("name") == "Run the daily monitor")
    env = {name: str(value).replace("${{ github.workspace }}", str(REPO_ROOT)) for name, value in job["env"].items()}
    for name, value in step["env"].items():
        env[name] = values.get(name, "") if "secrets." in str(value) else ""
    env["CII_DATABASE_SSL_ROOT_CERT"] = "/tmp/cii-secrets/database-ca.crt"
    return env


PLACEHOLDERS = {
    "CII_WORKER_DATABASE_URL": "postgresql://cii_worker:placeholder@db.invalid:5432/postgres",
    "CII_SEC_USER_AGENT_ORG": "Example Org",
    "CII_SEC_USER_AGENT_EMAIL": "ops@example.com",
    "CII_OBJECT_STORE_ENDPOINT_URL": "https://storage.invalid/storage/v1/s3",
    "CII_OBJECT_STORE_REGION": "us-east-1",
    "CII_OBJECT_STORE_BUCKET": "cii-artifacts",
    "CII_OBJECT_STORE_ACCESS_KEY_ID": "placeholder",
    "CII_OBJECT_STORE_SECRET_ACCESS_KEY": "placeholder",
    "CII_QDRANT_URL": "https://qdrant.invalid",
    "CII_QDRANT_API_KEY": "placeholder",
    "CII_IIT_EMBEDDING_API_KEY": "placeholder",
}


def test_every_secret_can_be_copied_from_the_render_service() -> None:
    """The owner copies the values from `cii-web` on Render: a secret Render does not have cannot be filled."""
    referenced = set(re.findall(r"secrets\.([A-Z_]+)", WORKFLOW.read_text(encoding="utf-8")))
    assert len(referenced) == 13
    assert referenced <= _render_keys(), sorted(referenced - _render_keys())


def test_the_monitor_step_loads_production_settings_from_the_render_secrets() -> None:
    """Regression: CII_IIT_EMBEDDING_BASE_URL was passed as a secret that Render does not define; GitHub then sets
    it to "" and the settings refuse it as missing, so every run would have been refused."""
    from cii.cli.availability_refresh import preflight, settings_for_refresh

    settings = settings_for_refresh(_monitor_env(PLACEHOLDERS))
    assert settings.environment == "production"
    assert settings.qdrant_write_authorized_collection == "cii_prod_c2_v1_e2"
    assert preflight(settings, confirm_production=True, dry_run=False) == []


def test_every_secret_a_run_cannot_start_without_is_in_the_presence_check() -> None:
    """A missing required value must stop the job at the visible secrets check, not crash later."""
    step = next(s for s in _job()["steps"] if s.get("name") == "Refuse visibly when the production secrets are not configured")
    checked = set(re.findall(r"secrets\.([A-Z_]+)", " ".join(str(v) for v in step["env"].values())))
    required = {"CII_WORKER_DATABASE_URL", "CII_DATABASE_SSL_ROOT_CERT_PEM", "CII_SEC_USER_AGENT_ORG", "CII_SEC_USER_AGENT_EMAIL",
                "CII_OBJECT_STORE_ENDPOINT_URL", "CII_OBJECT_STORE_REGION", "CII_OBJECT_STORE_BUCKET",
                "CII_OBJECT_STORE_ACCESS_KEY_ID", "CII_OBJECT_STORE_SECRET_ACCESS_KEY"}
    indexing = {"CII_QDRANT_URL", "CII_QDRANT_API_KEY", "CII_IIT_EMBEDDING_API_KEY", "CII_IIT_EMBEDDING_CA_BUNDLE_PEM"}
    assert required | indexing == checked


def test_ingestion_and_index_settings_equal_the_production_service() -> None:
    """New chunks, dense units and points must be built exactly as the serving index was: the same chunker, dense
    layout, unit budget, tokenizer digest, write gates and egress switch as `cii-web`. The tokenizer path differs only
    by checkout location (the digest pins the file)."""
    blueprint = yaml.safe_load(RENDER.read_text(encoding="utf-8"))
    production = {item["key"]: str(item.get("value")) for service in blueprint["services"]
                  for item in service.get("envVars", []) if "value" in item}
    workflow = {name: str(value) for name, value in _job()["env"].items()}
    for name in ("CII_ENVIRONMENT", "CII_INGEST_CHUNKERS", "CII_DISCOVERY_TRACK_INACTIVE_FILINGS", "CII_DENSE_LAYOUT",
                 "CII_DENSE_UNIT_TOKEN_BUDGET", "CII_BGE_TOKENIZER_SHA256", "CII_IIT_CHAT_MAX_CONTEXT_TOKENS",
                 "CII_SEC_EGRESS_AUTHORIZED", "CII_OBJECT_STORE_WRITE_AUTHORIZED_BUCKET", "CII_QDRANT_WRITE_AUTHORIZED_COLLECTION"):
        assert workflow[name] == production[name], name
    assert workflow["CII_BGE_TOKENIZER_PATH"].endswith(production["CII_BGE_TOKENIZER_PATH"].removeprefix("/srv/cii"))
