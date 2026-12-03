"""Owner-run: create the GitHub environment ``production-monitor`` and copy the daily SEC monitor's secrets into it
from the ``cii-web`` service on Render. No secret value is ever printed, logged or written to disk.

    export RENDER_API_KEY=...            # Render dashboard -> Account settings -> API keys
    gh auth login                         # an account with admin rights on the repository
    uv run --locked python tools/setup_production_monitor_env.py              # plan only: presence checks, no write
    uv run --locked python tools/setup_production_monitor_env.py --apply      # create/restrict the environment, set secrets
    uv run --locked python tools/setup_production_monitor_env.py --verify     # compare the environment's secret names

What it does:

* The secret NAMES come from ``.github/workflows/daily-sec-monitor.yml`` itself (every ``secrets.X`` it references),
  so this tool and the workflow cannot drift apart. There are 13 (``docs/operations/scheduler_and_security.md``).
* Plan (default): checks that every name exists on the Render service with a non-empty value. It prints names and
  "present"/"MISSING" only. Exit 78 when one is missing; nothing is written.
* ``--apply``: creates or updates the environment with no required reviewers (a reviewer would hold every scheduled
  run) and a custom deployment-branch policy, adds the branch rule ``main`` and refuses (exit 78) if any other
  branch rule exists. Then it sets each secret with ``gh secret set NAME --env production-monitor``, passing the value
  on standard input, and finally runs the ``--verify`` comparison.
* ``--verify``: lists the environment's secret names with ``gh secret list`` and compares them with the workflow's.

Why a tool: the two CA bundles are multi-line PEM texts, which are easy to damage when copied by hand, and an unset
secret reaches the workflow as an empty string that the settings reject.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily-sec-monitor.yml"
ENVIRONMENT = "production-monitor"
DEFAULT_REPO = "kallolbmahapatra-dot/us-chemical-industries-intelligence"
DEFAULT_SERVICE = "srv-dc4p0q4ipgvc738euof0"  # cii-web on Render
RENDER_API = "https://api.render.com/v1"
EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 1, 78

Runner = Callable[..., subprocess.CompletedProcess[str]]


def required_secret_names(workflow: Path = WORKFLOW) -> list[str]:
    """Every secret the workflow references, in a stable order."""
    return sorted(set(re.findall(r"secrets\.([A-Z0-9_]+)", workflow.read_text(encoding="utf-8"))))


def render_env_values(service: str, api_key: str, opener: Callable[..., Any] = urllib.request.urlopen) -> dict[str, str]:
    """The service's environment variables (key -> value), following Render's cursor pagination."""
    values: dict[str, str] = {}
    cursor = ""
    while True:
        url = f"{RENDER_API}/services/{service}/env-vars?limit=100" + (f"&cursor={cursor}" if cursor else "")
        request = urllib.request.Request(url, headers={"Accept": "application/json", "Authorization": f"Bearer {api_key}"})
        with opener(request, timeout=30) as response:
            page = json.load(response)
        for item in page:
            var = item.get("envVar", {})
            values[var.get("key", "")] = var.get("value") or ""
        if len(page) < 100:
            return values
        cursor = page[-1].get("cursor", "")
        if not cursor:
            return values


def _gh(run: Runner, args: Sequence[str], *, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return run(["gh", *args], input=stdin, capture_output=True, text=True, check=False)


def ensure_environment(run: Runner, repo: str) -> list[str]:
    """Create/update the environment restricted to ``main``. Returns problems (empty when it is correct)."""
    body = json.dumps({"wait_timer": 0, "reviewers": None,
                       "deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}})
    created = _gh(run, ["api", "-X", "PUT", f"repos/{repo}/environments/{ENVIRONMENT}", "--input", "-"], stdin=body)
    if created.returncode != 0:
        return [f"could not create or update the environment: {created.stderr.strip()[:300]}"]
    listed = _gh(run, ["api", f"repos/{repo}/environments/{ENVIRONMENT}/deployment-branch-policies"])
    if listed.returncode != 0:
        return [f"could not read the branch rules: {listed.stderr.strip()[:300]}"]
    policies = json.loads(listed.stdout or "{}").get("branch_policies", [])
    others = sorted(p.get("name", "") for p in policies if not (p.get("name") == "main" and p.get("type", "branch") == "branch"))
    if others:
        return [f"other deployment branch rules exist ({', '.join(others)}): remove them so only main can read the secrets"]
    if not policies:
        added = _gh(run, ["api", "-X", "POST", f"repos/{repo}/environments/{ENVIRONMENT}/deployment-branch-policies",
                          "-f", "name=main", "-f", "type=branch"])
        if added.returncode != 0:
            return [f"could not add the branch rule main: {added.stderr.strip()[:300]}"]
    return []


def environment_secret_names(run: Runner, repo: str) -> set[str] | None:
    listed = _gh(run, ["secret", "list", "--env", ENVIRONMENT, "--repo", repo, "--json", "name"])
    if listed.returncode != 0:
        return None
    return {item["name"] for item in json.loads(listed.stdout or "[]")}


def verify(run: Runner, repo: str, names: Sequence[str], out: Callable[[str], None]) -> int:
    present = environment_secret_names(run, repo)
    if present is None:
        out(f"could not list the secrets of environment {ENVIRONMENT} (does it exist?)")
        return EXIT_FAILED
    missing = [n for n in names if n not in present]
    extra = sorted(present - set(names))
    for name in names:
        out(f"  {name}: {'present' if name in present else 'MISSING'}")
    if extra:
        out(f"  not used by the workflow (remove them): {', '.join(extra)}")
    out(f"{len(names) - len(missing)} of {len(names)} required secrets present in environment {ENVIRONMENT}")
    return EXIT_OK if not missing else EXIT_REFUSED


def main(argv: Sequence[str] | None = None, *, run: Runner = subprocess.run,
         fetch: Callable[[str, str], dict[str, str]] = render_env_values, out: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--render-service", default=DEFAULT_SERVICE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="create the environment and set the secrets")
    mode.add_argument("--verify", action="store_true", help="only compare the environment's secret names")
    args = parser.parse_args(argv)
    names = required_secret_names()
    out(f"The daily monitor workflow needs {len(names)} secrets in environment {ENVIRONMENT}.")
    if args.verify:
        return verify(run, args.repo, names, out)

    api_key = os.environ.get("RENDER_API_KEY", "")
    if not api_key:
        out("RENDER_API_KEY is not set (Render dashboard -> Account settings -> API keys). Nothing was written.")
        return EXIT_REFUSED
    values = fetch(args.render_service, api_key)
    missing = [n for n in names if not values.get(n)]
    for name in names:
        out(f"  {name}: {'present on Render' if values.get(name) else 'MISSING on Render'}")
    if missing:
        out(f"Refused: {len(missing)} secret(s) missing or empty on Render. Nothing was written.")
        return EXIT_REFUSED
    if not args.apply:
        out("Plan only. Re-run with --apply to create the environment (branch main only) and set these secrets.")
        return EXIT_OK

    problems = ensure_environment(run, args.repo)
    if problems:
        for problem in problems:
            out(f"Refused: {problem}")
        return EXIT_REFUSED
    out(f"Environment {ENVIRONMENT}: deployment branches restricted to main; no required reviewers.")
    for name in names:
        result = _gh(run, ["secret", "set", name, "--env", ENVIRONMENT, "--repo", args.repo], stdin=values[name])
        if result.returncode != 0:
            out(f"Failed to set {name} (gh exit {result.returncode}). Fix the cause and re-run --apply.")
            return EXIT_FAILED
        out(f"  set {name}")
    return verify(run, args.repo, names, out)


if __name__ == "__main__":
    sys.exit(main())
