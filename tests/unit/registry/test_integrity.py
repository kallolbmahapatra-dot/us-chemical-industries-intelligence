"""Integrity check (G §8 "Verification", §9.2): stored originals re-hashed, failures reported safely."""

from __future__ import annotations

import gzip
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from cii.contracts.enums import (
    ArtifactStatus,
    ArtifactType,
    ErrorCode,
    EventStage,
    EventType,
    StorageProvider,
)
from cii.contracts.errors import StorageError
from cii.contracts.filing import ArtifactVerification, HttpProvenance
from cii.platform.clock import FixedClock
from cii.platform.jobs.events import InMemoryJobEventLog
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.integrity import (
    MAX_FAILURE_EVENTS,
    InMemoryIntegrityScope,
    IntegrityService,
)
from cii.registry.repo import InMemoryArtifactStore, InMemoryFilingStore
from cii.sec.urls import EdgarUrls
from tests.fakes.objectstore import InMemoryObjectStore

START = datetime(2027, 1, 4, 15, 0, tzinfo=UTC)
URLS = EdgarUrls()
SHA = "a" * 64


class _Registry:
    def __init__(self) -> None:
        self.clock = FixedClock(START)
        self.objects = InMemoryObjectStore()
        self.store = InMemoryArtifactStore()
        filings = FilingRegistryService(InMemoryFilingStore(), urls=URLS, clock=self.clock)
        self.artifacts = ArtifactRegistryService(
            self.store,
            self.objects,
            filings=filings,
            clock=self.clock,
            provider=StorageProvider.local,
            bucket="cii-artifacts",
            writes_authorized=True,
        )

    def original(self, name: str, content: bytes) -> UUID:
        provenance = HttpProvenance(
            sec_source_url=URLS.bulk_submissions(), retrieved_at=START, http_status=200,
            etag=None, last_modified=None, content_type="application/json",
        )
        artifact = self.artifacts.register_original_bytes(
            content, provenance=provenance, artifact_type=ArtifactType.bulk_candidate_extract,
            issuer_id=None, document_name=name,
        )
        return artifact.artifact_id

    def tamper(self, artifact_id: UUID) -> None:
        location = self.artifacts.get(artifact_id).primary_location
        assert location is not None
        _old, content_type, codec = self.objects._objects[location.object_key]
        self.objects._objects[location.object_key] = (
            gzip.compress(b"tampered", mtime=0), content_type, codec,
        )

    def remove(self, artifact_id: UUID) -> None:
        location = self.artifacts.get(artifact_id).primary_location
        assert location is not None
        self.objects.delete(location.object_key)


def _service(registry: _Registry, events: InMemoryJobEventLog) -> IntegrityService:
    return IntegrityService(registry.artifacts, InMemoryIntegrityScope(registry.store), events)


def test_a_clean_store_verifies_every_original_and_records_a_summary() -> None:
    registry = _Registry()
    ids = [registry.original(f"CIK{i}.json", f'{{"n": {i}}}'.encode()) for i in range(3)]
    events = InMemoryJobEventLog(registry.clock)
    job_id = uuid4()
    report = _service(registry, events).run(None, job_id=job_id)
    assert report.ok and report.scope == "all_originals"
    assert (report.checked, report.verified) == (3, 3)
    assert all(registry.artifacts.get(i).status is ArtifactStatus.verified for i in ids)
    recorded = events.for_job(job_id)
    assert [e.event_type for e in recorded] == [EventType.succeeded]
    assert recorded[0].stage is EventStage.integrity and recorded[0].details["verified"] == 3


def test_tampered_and_missing_blobs_fail_the_job_and_are_quarantined() -> None:
    registry = _Registry()
    good = registry.original("good.json", b'{"ok": true}')
    bad = registry.original("bad.json", b'{"ok": false}')
    gone = registry.original("gone.json", b'{"gone": 1}')
    registry.tamper(bad)
    registry.remove(gone)
    events = InMemoryJobEventLog(registry.clock)
    job_id = uuid4()
    with pytest.raises(StorageError) as excinfo:
        _service(registry, events).run(None, job_id=job_id)
    error = excinfo.value
    assert error.code is ErrorCode.STORE_HASH_MISMATCH and error.retryable is False
    assert error.details["hash_mismatch"] == 1 and error.details["missing"] == 1
    assert registry.artifacts.get(good).status is ArtifactStatus.verified
    assert registry.artifacts.get(bad).status is ArtifactStatus.quarantined
    assert registry.artifacts.get(gone).status is ArtifactStatus.quarantined
    recorded = events.for_job(job_id)
    failed = [e for e in recorded if e.event_type is EventType.failed]
    assert {e.artifact_id for e in failed} == {bad, gone}
    assert {e.error_code for e in failed} == {ErrorCode.STORE_HASH_MISMATCH, ErrorCode.STORE_NOT_FOUND}
    # No event carries an object key, URI or content: only fixed text and counts.
    for event in recorded:
        assert "blobs/" not in (event.message or "")
        assert all("blobs/" not in str(value) for value in event.details.values())


class _Verifier:
    def __init__(self, outcomes: dict[UUID, ErrorCode | None]) -> None:
        self.outcomes = outcomes
        self.calls: list[UUID] = []

    def verify(self, artifact_id: UUID) -> ArtifactVerification:
        self.calls.append(artifact_id)
        code = self.outcomes[artifact_id]
        return ArtifactVerification(
            artifact_id=artifact_id,
            location_id=None,
            expected_sha256=SHA,
            actual_sha256=SHA if code is None else None,
            ok=code is None,
            verified_at=START,
            error_code=code,
        )


class _Scope:
    def __init__(self, corpora: dict[UUID, list[UUID]], originals: list[UUID]) -> None:
        self.corpora = corpora
        self.originals = originals

    def corpus_artifact_ids(self, corpus_manifest_id: UUID) -> list[UUID] | None:
        return self.corpora.get(corpus_manifest_id)

    def original_artifact_ids(self) -> list[UUID]:
        return list(self.originals)


def test_scope_resolution_corpus_then_serving_corpus_then_all_originals() -> None:
    a, b, c = uuid4(), uuid4(), uuid4()
    corpus, serving = uuid4(), uuid4()
    verifier = _Verifier({a: None, b: None, c: None})
    scope = _Scope({corpus: [a], serving: [b]}, [a, b, c])
    events = InMemoryJobEventLog()

    explicit = IntegrityService(verifier, scope, events).run(corpus)
    assert (explicit.scope, explicit.corpus_manifest_id, explicit.checked) == ("corpus", corpus, 1)
    served = IntegrityService(verifier, scope, events, serving_corpus=lambda: serving).run(None)
    assert (served.scope, served.corpus_manifest_id) == ("serving_corpus", serving)
    assert verifier.calls[-1] == b
    fallback = IntegrityService(verifier, scope, events).run(None)
    assert fallback.scope == "all_originals" and fallback.checked == 3


def test_an_unknown_corpus_is_refused_without_verifying_anything() -> None:
    verifier = _Verifier({})
    with pytest.raises(StorageError) as excinfo:
        IntegrityService(verifier, _Scope({}, []), InMemoryJobEventLog()).run(uuid4())
    assert excinfo.value.details["failure"] == "unknown_corpus" and not verifier.calls


def test_transient_read_failures_end_retryable() -> None:
    a, b = uuid4(), uuid4()
    verifier = _Verifier({a: None, b: ErrorCode.STORE_READ_FAILED})
    with pytest.raises(StorageError) as excinfo:
        IntegrityService(verifier, _Scope({}, [a, b]), InMemoryJobEventLog()).run(None)
    assert excinfo.value.code is ErrorCode.STORE_READ_FAILED and excinfo.value.retryable is True


def test_the_audit_trail_of_one_run_is_bounded() -> None:
    ids = [uuid4() for _ in range(MAX_FAILURE_EVENTS + 5)]
    verifier = _Verifier(dict.fromkeys(ids, ErrorCode.STORE_HASH_MISMATCH))
    events = InMemoryJobEventLog()
    job_id = uuid4()
    with pytest.raises(StorageError):
        IntegrityService(verifier, _Scope({}, ids), events).run(None, job_id=job_id)
    recorded = events.for_job(job_id, limit=10_000)
    assert sum(1 for e in recorded if e.event_type is EventType.failed) == MAX_FAILURE_EVENTS
    summary = [e for e in recorded if e.event_type is EventType.warning]
    assert len(summary) == 1 and summary[0].details["hash_mismatch"] == len(ids)
