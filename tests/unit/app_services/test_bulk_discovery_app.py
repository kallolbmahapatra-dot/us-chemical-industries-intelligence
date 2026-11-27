"""Bulk discovery through the composed application (no database; synthetic census ZIP).

The real ``HttpSecClient`` (gate, limiter, request log) talks to ``httpx.MockTransport``; artifacts
go to a ``LocalObjectStore`` with writes authorized for the test bucket; the job handler queues the
ADR-0006 step 8 availability refresh.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from cii.app_services.composition import (
    Application,
    ObjectStoreBinding,
    Overrides,
    build_application,
)
from cii.app_services.jobs import job_handlers
from cii.app_services.providers import StorageTarget
from cii.config import Settings
from cii.contracts.enums import (
    ArtifactType,
    DiscoverySourceKind,
    JobSubjectType,
    JobType,
    RunLifecycleStatus,
)
from cii.contracts.ids import issuer_id_for
from cii.contracts.jobs import JobSpec
from cii.platform.objectstore.local import LocalObjectStore
from tests.fakes.bulk_zip import scik, standard_census
from tests.fakes.sec import FakeSecServer, ok
from tests.helpers import BASE_ENV

BULK_PATH = "/Archives/edgar/daily-index/bulkdata/submissions.zip"
HMAC_KEY = "bulk-discovery-test-hmac-key-0123456789abcdef"


@pytest.fixture
def server() -> FakeSecServer:
    body = standard_census().build()
    return FakeSecServer().add(BULK_PATH, ok(body, content_type="application/zip"))


@pytest.fixture
def app(tmp_path: Path, server: FakeSecServer) -> Iterator[Application]:
    env = {
        **BASE_ENV,
        "CII_SESSION_HMAC_KEY": HMAC_KEY,
        "CII_SEC_EGRESS_AUTHORIZED": "true",
        "CII_WORK_DIR": str(tmp_path / "work"),
    }
    binding = ObjectStoreBinding(
        store=LocalObjectStore(tmp_path / "objects"),
        target=StorageTarget(provider="local", bucket="cii-artifacts"),
        writes_authorized=True,
    )
    application = build_application(
        Settings.from_env(env),
        overrides=Overrides(
            use_database=False, sec_transport=server.transport(), object_store=binding
        ),
    )
    try:
        yield application
    finally:
        application.close()


def test_a_stored_bulk_run_through_the_application(
    app: Application, server: FakeSecServer
) -> None:
    outcome = app.discovery.run_bulk_census()
    assert outcome.summary.status is RunLifecycleStatus.succeeded
    assert server.paths == [BULK_PATH]
    resins = app.catalogue_repo.get_issuer(issuer_id_for(scik(1)))
    assert resins is not None and resins.latest_submissions_artifact_id is not None
    artifact = app.artifacts.get(resins.latest_submissions_artifact_id)
    assert artifact.artifact_type is ArtifactType.bulk_candidate_extract
    with app.artifacts.open_bytes(artifact.artifact_id, verify=True) as handle:
        assert json.loads(handle.read())["name"] == "Synthetic Resins Inc"
    assert resins.us_domiciled is True  # the US seed of migration 0016 is loaded in memory
    assert not any((Path(app.settings.work_dir or "") / "sec-bulk").glob("**/sec-*"))


def _lease_and_run(app: Application, job_type: JobType) -> None:
    leased = app.jobs.lease("test-worker", job_types={job_type})
    assert leased is not None
    job_handlers(app)[job_type](leased)


def test_the_discovery_job_queues_an_availability_refresh_for_new_eligible_issuers(
    app: Application,
) -> None:
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.discovery_run,
            subject_type=JobSubjectType.global_,
            requested_by="cli:test",
            payload={"source_kind": DiscoverySourceKind.bulk_submissions_zip.value},
        )
    )
    _lease_and_run(app, JobType.discovery_run)
    follow_up = app.jobs.lease("test-worker", job_types={JobType.availability_refresh})
    assert follow_up is not None
    assert follow_up.payload["download_test"] is False
    queued = set(follow_up.payload["issuer_ids"])  # type: ignore[arg-type]
    assert queued == {str(issuer_id_for(scik(n))) for n in (1, 2, 7, 10)}  # core and adjacent


def test_a_dry_run_discovery_job_queues_nothing(app: Application) -> None:
    app.jobs.enqueue(
        JobSpec(
            job_type=JobType.discovery_run,
            subject_type=JobSubjectType.global_,
            requested_by="cli:test",
            payload={"source_kind": "bulk_submissions_zip", "dry_run": True},
        )
    )
    _lease_and_run(app, JobType.discovery_run)
    assert app.jobs.lease("test-worker", job_types={JobType.availability_refresh}) is None
    assert app.catalogue_repo.list_issuers() == []
