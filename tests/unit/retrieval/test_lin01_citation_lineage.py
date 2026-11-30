"""N §4 LIN-01 citation lineage on the composed offline application (in memory).

Flow: the synthetic issuer of ``tests/e2e_offline/scenario.py`` is discovered, its 10-K ingested and
indexed on the fake Qdrant; the research agent answers the same synthetic question several times
(deterministic fake chat model); every answer citation is then traced read-only from
``answer_evidence`` to the stored original object (SHA-256 recomputed) and to the SEC URL rebuilt
from the verified archive CIK. Tamper cases show each link of the chain is actually checked.

N asks for 20 random citations of real answers; the synthetic scenario has one cited chunk per
answer, so the sample here holds every citation the runs produced. Real-data LIN-01 needs the
frozen corpus and live answers (closeout §4).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from cii.agents.models import AnswerEvidenceRecord
from cii.app_services.composition import Application, build_application
from cii.contracts.agent import ResearchRequest
from cii.contracts.enums import RunStatus
from cii.contracts.filing import Filing
from cii.evaluation.lineage import CitationLineageAuditor, cited_chunk_evidence, sample_citations
from tests.e2e_offline.scenario import (
    ISSUER_ID,
    PLAN,
    QUESTION,
    SYNTHESIS,
    TENK,
    Providers,
    providers,
    run_pipeline,
    settings,
)
from tests.fakes.chat import FakeChatModel

RUNS = 3


def answered_evidence(app: Application, runs: int = RUNS) -> list[AnswerEvidenceRecord]:
    """Ask the synthetic question ``runs`` times; return every stored evidence row."""
    records: list[AnswerEvidenceRecord] = []
    assert app.agent is not None
    for _ in range(runs):
        envelope = app.agent.run(
            ResearchRequest(session_id=None, origin="cli", text=QUESTION, issuer_ids=[ISSUER_ID])
        )
        assert envelope.status is RunStatus.completed, envelope.refusal
        records.extend(app.query_runs.evidence(envelope.query_run_id))
    return records


def scenario_overrides(fakes: Providers, database: object = None, *, runs: int = RUNS) -> object:
    """The scenario's adapters with a chat script long enough for ``runs`` answers."""
    return dataclasses.replace(
        fakes.overrides(database),  # type: ignore[arg-type]
        chat=FakeChatModel([PLAN, SYNTHESIS] * runs),
    )


def auditor_for(app: Application) -> CitationLineageAuditor:
    return CitationLineageAuditor(
        documents=app.documents,
        artifacts=app.artifacts,
        objects=app.object_store.store,
        filings=app.filings,
        urls=app.urls,
    )


@pytest.fixture
def answered(tmp_path: Path) -> Iterator[tuple[Application, list[AnswerEvidenceRecord], Path]]:
    fakes = providers(tmp_path)
    app = build_application(settings(tmp_path / "work"), overrides=scenario_overrides(fakes))  # type: ignore[arg-type]
    try:
        run_pipeline(app)
        yield app, answered_evidence(app), tmp_path / "objects"
    finally:
        app.close()


def test_every_answer_citation_traces_back_to_the_verified_sec_source(
    answered: tuple[Application, list[AnswerEvidenceRecord], Path],
) -> None:
    app, records, _ = answered
    sample = sample_citations(records)
    assert len(sample) == len(cited_chunk_evidence(records)) == RUNS
    results = auditor_for(app).audit_all(sample)
    assert all(result.passed for result in results), [r.failures() for r in results]
    assert {check.name for check in results[0].checks} == {
        "cited_chunk_evidence", "chunk", "section", "normalized_artifact", "original_artifact",
        "primary_storage_object", "sha256_recomputed", "filing", "archive_cik_is_header_filer",
        "sec_url_from_archive_cik",
    }
    assert all(record.accession_number == TENK for record in sample)


def test_a_changed_stored_object_fails_the_recomputed_digest(
    answered: tuple[Application, list[AnswerEvidenceRecord], Path],
) -> None:
    app, records, objects = answered
    record = sample_citations(records)[0]
    assert record.chunk_id is not None
    (chunk,) = app.documents.get_chunks([record.chunk_id])
    original = app.artifacts.get(chunk.source_artifact_id)
    assert original.primary_location is not None
    stored = objects.joinpath(*original.primary_location.object_key.split("/"))
    stored.chmod(0o600)
    stored.write_bytes(b"tampered synthetic bytes")
    result = auditor_for(app).audit(record)
    assert result.failures() == ["sha256_recomputed"]
    assert app.artifacts.get(original.artifact_id).status == original.status  # the audit is read-only


def test_each_link_of_the_chain_is_checked(
    answered: tuple[Application, list[AnswerEvidenceRecord], Path],
) -> None:
    app, records, _ = answered
    record = sample_citations(records)[0]
    auditor = auditor_for(app)
    forged_url = record.model_copy(
        update={"sec_document_url": "https://www.sec.gov/Archives/edgar/data/1/000000000126000010/x.htm"}
    )
    assert auditor.audit(forged_url).failures() == ["sec_url_from_archive_cik"]
    assert auditor.audit(record.model_copy(update={"chunk_id": uuid4()})).failures() == ["chunk"]
    assert auditor.audit(record.model_copy(update={"is_cited": False})).failures() == ["cited_chunk_evidence"]
    assert auditor.audit(record.model_copy(update={"section_code": "10K.ITEM_99"})).failures() == ["section"]

    class _NoHeaderFilers:
        def get_filing(self, ref: object) -> Filing:
            return app.filings.get_filing(ref).model_copy(update={"header_filers": []})  # type: ignore[arg-type]

    unresolved = CitationLineageAuditor(
        documents=app.documents,
        artifacts=app.artifacts,
        objects=app.object_store.store,
        filings=_NoHeaderFilers(),
        urls=app.urls,
    )
    assert unresolved.audit(record).failures() == ["archive_cik_is_header_filer"]


def test_the_sample_is_seeded_and_bounded() -> None:
    def row(n: int) -> AnswerEvidenceRecord:
        return AnswerEvidenceRecord(
            query_run_id=uuid4(), evidence_label=f"E{n}", evidence_kind="chunk",  # type: ignore[arg-type]
            chunk_id=uuid4(), index_id="c2_v1_e1", is_cited=True,
        )

    rows = [row(n) for n in range(1, 41)] + [
        AnswerEvidenceRecord(query_run_id=uuid4(), evidence_label="E1", evidence_kind="fact",  # type: ignore[arg-type]
                             fact_id=uuid4(), is_cited=True)
    ]
    first = sample_citations(rows, seed=7)
    assert len(first) == 20 and first == sample_citations(rows, seed=7)
    assert all(r.evidence_kind.value == "chunk" for r in first)
