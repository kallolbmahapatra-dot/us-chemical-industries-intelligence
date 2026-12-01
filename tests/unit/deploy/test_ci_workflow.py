"""Static checks of the CI workflow: what it validates must not silently shrink."""

from __future__ import annotations

from typing import Any

import yaml

from tests.helpers import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "python-ci.yml"
# The major version production runs (Supabase reports PostgreSQL 17.12 in
# docs/verification/resource_hardening_20261201/RESOURCE_HARDENING_BASELINE.md).
PRODUCTION_POSTGRES_MAJOR = "17"


def _workflow() -> dict[Any, Any]:
    loaded = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _triggers() -> dict[str, Any]:
    workflow = _workflow()
    # YAML 1.1 reads the bare key ``on`` as the boolean True.
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def test_every_commit_on_main_is_validated() -> None:
    """A pull_request run tests the merge with the base as it was when the run started; only a
    push run tests the commit a merge produces on main."""
    assert "main" in _triggers()["push"]["branches"]


def test_ci_can_be_rerun_without_a_commit() -> None:
    assert "workflow_dispatch" in _triggers()


def test_runs_on_main_are_never_cancelled_by_a_later_commit() -> None:
    """Each commit on main has its own concurrency group (its SHA) and is never cancelled.

    Turning off cancel-in-progress alone is not enough: a group holds at most one pending run, and
    GitHub cancels the pending one when another is queued.
    """
    concurrency = _workflow()["concurrency"]
    assert concurrency["group"] == (
        "${{ github.workflow }}-${{ github.event.pull_request.number || "
        "(github.ref == 'refs/heads/main' && github.sha) || github.ref }}"
    )
    assert concurrency["cancel-in-progress"] == "${{ github.ref != 'refs/heads/main' }}"


def test_the_postgresql_suite_runs_on_the_production_major_version() -> None:
    job = _workflow()["jobs"]["postgres-tests"]
    majors = [str(major) for major in job["strategy"]["matrix"]["postgres"]]
    assert PRODUCTION_POSTGRES_MAJOR in majors
    assert job["strategy"]["fail-fast"] is False  # one major failing must not hide the other
    assert job["services"]["postgres"]["image"] == "postgres:${{ matrix.postgres }}-alpine"
