"""The evaluation services on migrations 0001-0017, connected as ``cii_eval`` (F §2.9; E §3.14).

Covers the PostgreSQL ``FreezeService`` and ``EvaluationRunner``, the binding/gold tooling and its
CLI, the evidence-pack writer and the P1-P3 baseline executor run through the runner. The runner
pre-checks are exercised first; each held-out, freeze and immutability rule is then also shown to
hold at the database boundary by a direct write that bypasses the pre-checks (the guards of 0014
answer with ``CIE0x``, mapped to the ``EVAL_*`` codes).

Data: the 80 committed core cases are loaded as metadata; bindings, golds, evidence and model
outputs are SYNTHETIC. Executors here never read a case's query text, and no component is run on
a held-out case's content, so no held-out behaviour is observed (closeout §5 custody).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import Engine, text

from cii.agents.prompts import PromptLibrary
from cii.cli.eval import main as eval_cli
from cii.contracts.enums import (
    CaseSelection,
    ErrorCode,
    EvaluationFreezeKind,
    EvaluationProtocol,
    EvidenceKind,
    PromptStrategy,
    RetrieverMode,
    RunLifecycleStatus,
    StorageProvider,
)
from cii.contracts.errors import StorageError
from cii.contracts.evaluation import EvalRunSpec, FreezeSpec, FrozenConfigValue
from cii.contracts.ids import NS_CII, sha256_hex
from cii.evaluation.baseline import (
    BaselineCase,
    BaselineExecutor,
    DecodingConfig,
    baseline_summary,
    deterministic_policy_gate,
)
from cii.evaluation.dataset import CoreDataset, load_core_cases, load_supplemental_case_ids
from cii.evaluation.errors import EvaluationError
from cii.evaluation.golds import BindingFile, GoldFile, GoldFileError, PostgresGoldService
from cii.evaluation.packs import PostgresEvidencePackWriter, build_pack
from cii.evaluation.store import (
    CaseContext,
    CaseOutcome,
    PostgresEvaluationRunner,
    PostgresFreezeService,
    RunConfiguration,
    eval_transaction,
    load_core_cases_into_database,
    read_case_split,
    read_results,
)
from cii.guardrails.input_guard import InputGuardImpl
from cii.guardrails.scope_policy import RulesScopePolicy
from cii.platform.clock import FixedClock
from cii.platform.db import SqlAlchemyDatabase
from cii.platform.objectstore.local import LocalObjectStore
from cii.registry.artifacts import ArtifactRegistryService
from cii.registry.filings import FilingRegistryService
from cii.registry.repo_pg import PostgresArtifactStore, PostgresFilingStore
from cii.sec.urls import EdgarUrls
from tests.fakes.agents import (
    CANARY,
    DEFAULT_TEXT,
    DOW,
    INDEX_ID,
    FakeCitationBuilder,
    FakeCitationValidator,
    chunk,
    model_error,
    retrieval_result,
)
from tests.fakes.chat import FakeChatModel
from tests.integration.pg import PgDatabase
from tests.unit.evaluation.test_golds import gold_for

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "docs" / "evaluation" / "evaluation_dataset.json"
OVERLAY = ROOT / "docs" / "evaluation" / "evaluation_errata.v1.0.2.json"
CORE: CoreDataset = load_core_cases(DATASET, OVERLAY)
SUPPLEMENTAL = load_supplemental_case_ids(OVERLAY)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
CHUNKER = "c2_section_recursive_v1"
BINDINGS, GOLDS = "b-syn-1", "g-syn-1"
RETRIEVAL_CONFIG: dict[str, FrozenConfigValue] = {
    "chunker_id": CHUNKER,
    "retriever_mode": "hybrid",
    "index_id": INDEX_ID,
    "rrf_k": 60,
    "dense_k": 40,
    "lexical_k": 40,
}
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


def _id(name: str) -> UUID:
    return uuid5(NS_CII, f"synthetic-eval-test:{name}")


# --- fixtures ------------------------------------------------------------------------------------


@dataclass
class Env:
    pg: PgDatabase
    admin: Engine
    db: SqlAlchemyDatabase  # cii_eval
    corpus_id: UUID
    objects: Path
    golds: PostgresGoldService = field(init=False)

    def __post_init__(self) -> None:
        self.golds = PostgresGoldService(self.db, CORE, supplemental_ids=SUPPLEMENTAL)

    def binding_id(self, case_id: str) -> UUID:
        with self.admin.begin() as connection:
            return connection.execute(
                text("SELECT binding_id FROM cii.evaluation_binding WHERE binding_version = :v AND case_id = :c"),
                {"v": BINDINGS, "c": case_id},
            ).scalar_one()


def _seed(admin: Engine, corpus_id: UUID) -> None:
    with admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, selection_rules) "
                "VALUES (:id, 'synthetic-eval-corpus', '0.0.1', 'draft', '{}'::jsonb)"
            ),
            {"id": corpus_id},
        )
        connection.execute(
            text(
                "INSERT INTO cii.chunker_config (chunker_id, strategy, params, version, config_hash, status) "
                "VALUES (:id, 'section_recursive', '{}'::jsonb, '1', :hash, 'experimental')"
            ),
            {"id": CHUNKER, "hash": sha256_hex(CHUNKER)},
        )
        connection.execute(
            text(
                "INSERT INTO cii.index_manifest (index_id, qdrant_collection, purpose, chunker_id, "
                "corpus_manifest_id, embedding_model_id, embedding_dim, embedding_canary_hash, distance, "
                "lexical_mode, lexical_config, payload_schema_version, qdrant_server_version, status) "
                "VALUES (:id, 'cii_test_' || :id, 'experiment', :chunker, :corpus, 'synthetic-embedder', 384, "
                ":canary, 'cosine', 'qdrant_fulltext_bm25', '{}'::jsonb, 'payload.v1', '0.0.0', 'ready')"
            ),
            {"id": INDEX_ID, "chunker": CHUNKER, "corpus": corpus_id, "canary": "a" * 64},
        )


@pytest.fixture
def env(pg_db: PgDatabase, tmp_path: Path) -> Iterator[Env]:
    admin = pg_db.engine()
    corpus_id = _id("corpus")
    _seed(admin, corpus_id)
    db = pg_db.database("cii_eval")
    try:
        yield Env(pg=pg_db, admin=admin, db=db, corpus_id=corpus_id, objects=tmp_path / "objects")
    finally:
        db.dispose()
        admin.dispose()


def binding_document(corpus_id: UUID, *, skip: str | None = None) -> dict[str, Any]:
    bindings = []
    for case in CORE.cases:
        if case.case_id == skip:
            continue
        record: dict[str, Any] = {"case_id": case.case_id, "rationale": "synthetic binding for harness tests"}
        if case.scoring_profile != "policy":
            record["issuer_ids"] = [str(_id(f"issuer:{case.case_id}"))]
            record["filing_ids"] = [str(_id(f"filing:{case.case_id}"))]
        bindings.append(record)
    return {"binding_version": BINDINGS, "corpus_manifest_id": str(corpus_id), "bindings": bindings}


def gold_document() -> dict[str, Any]:
    return {"gold_version": GOLDS, "binding_version": BINDINGS, "golds": [gold_for(c.case_id) for c in CORE.cases]}


def _review_enough(env: Env) -> None:
    narrative = [c.case_id for c in CORE.cases if c.scoring_profile in ("narrative", "industry", "comparison")]
    financial = [c.case_id for c in CORE.cases if c.scoring_profile == "financial_calc"]
    for case_id in financial + narrative[: -(-len(narrative) // 5)]:
        env.golds.review_gold(GOLDS, case_id, reviewer="reviewer-b")


@pytest.fixture
def frozen(env: Env) -> Env:
    """Cases loaded; bindings and golds imported, reviewed and frozen (the L §3.4 entry state)."""
    assert load_core_cases_into_database(env.db, DATASET, OVERLAY) == 80
    env.golds.import_bindings(BindingFile.model_validate(binding_document(env.corpus_id)))
    env.golds.freeze_bindings(BINDINGS)
    env.golds.import_golds(GoldFile.model_validate(gold_document()))
    _review_enough(env)
    env.golds.freeze_golds(GOLDS)
    return env


class FakeExecutor:
    """Records the cases it is asked to run and never reads their text (custody)."""

    def __init__(
        self,
        fields: dict[str, FrozenConfigValue],
        *,
        failing: frozenset[str] = frozenset(),
        protocol_error_at: str | None = None,
    ) -> None:
        self.fields = fields
        self.failing = failing
        self.protocol_error_at = protocol_error_at
        self.seen: list[CaseContext] = []

    def configuration(self) -> RunConfiguration:
        return RunConfiguration(frozen_fields=self.fields)

    def execute(self, case: CaseContext) -> CaseOutcome:
        self.seen.append(case)
        if case.case_id == self.protocol_error_at:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "synthetic"})
        if case.case_id in self.failing:
            raise model_error(ErrorCode.LLM_TIMEOUT, retryable=True)
        return CaseOutcome(retrieval_metrics={"synthetic": True}, latency_ms=1)


def spec(
    selection: CaseSelection,
    *,
    freeze_id: UUID | None = None,
    case_ids: list[str] | None = None,
    name: str = "syn-run",
    protocol: EvaluationProtocol = EvaluationProtocol.retrieval_experiment,
    corpus_id: UUID,
    **columns: Any,
) -> EvalRunSpec:
    values: dict[str, Any] = {
        "index_id": INDEX_ID,
        "chunker_id": CHUNKER,
        "retriever_mode": RetrieverMode.hybrid,
        "prompt_strategy": None,
        "model_id": None,
        "decoding_config": {},
    }
    values.update(columns)
    return EvalRunSpec(
        name=name,
        protocol=protocol,
        case_selection=selection,
        case_ids=case_ids,
        binding_version=BINDINGS,
        gold_version=GOLDS,
        freeze_id=freeze_id,
        corpus_manifest_id=corpus_id,
        **values,
    )


def retrieval_freeze(env: Env, *, dev_run_ids: list[UUID], name: str = "retrieval-syn-1") -> Any:
    return PostgresFreezeService(env.db, git_commit=COMMIT).freeze(
        FreezeSpec(
            freeze_kind=EvaluationFreezeKind.retrieval,
            name=name,
            dataset_version=CORE.dataset_version,
            errata_version=CORE.errata_version,
            binding_version=BINDINGS,
            gold_version=GOLDS,
            frozen_config=RETRIEVAL_CONFIG,
            selection_report_artifact_id=None,
            dev_run_ids=dev_run_ids,
            frozen_by="synthetic-operator",
        )
    )


def _raw_insert_run(env: Env, *, case_ids: list[str], selection: str, freeze_id: UUID | None = None,
                    frozen_fields: dict[str, Any] | None = None, chunker: str = CHUNKER) -> None:
    """A run insert that bypasses every runner pre-check: only the database guards decide."""
    with eval_transaction(env.db) as connection:
        connection.execute(
            text(
                "INSERT INTO cii.evaluation_run (name, protocol, freeze_id, dataset_version, errata_version, "
                "binding_version, gold_version, corpus_manifest_id, index_id, chunker_id, retriever_mode, "
                "case_selection, git_commit, config_hash, status, case_ids, frozen_fields) VALUES ('raw', "
                "'retrieval_experiment', :freeze, :dv, :ev, :bv, :gv, :corpus, :index, :chunker, 'hybrid', "
                ":selection, :commit, :hash, 'running', CAST(:ids AS text[]), CAST(:fields AS jsonb))"
            ),
            {
                "freeze": freeze_id, "dv": CORE.dataset_version, "ev": CORE.errata_version,
                "bv": BINDINGS, "gv": GOLDS, "corpus": env.corpus_id, "index": INDEX_ID, "chunker": chunker,
                "selection": selection, "commit": COMMIT, "hash": "b" * 64, "ids": case_ids,
                "fields": json.dumps(frozen_fields) if frozen_fields is not None else None,
            },
        )


# --- cases, bindings, golds ------------------------------------------------------------------------


def test_core_cases_load_once_identically_and_keep_the_sealed_split(env: Env) -> None:
    assert load_core_cases_into_database(env.db, DATASET, OVERLAY) == 80
    assert load_core_cases_into_database(env.db, DATASET, OVERLAY) == 0
    split = read_case_split(env.db)
    assert (len(split.dev_ids), len(split.heldout_ids)) == (16, 64)
    assert set(split.dev_ids) == set(CORE.dev_ids)
    assert (split.dataset_version, split.errata_version) == (CORE.dataset_version, CORE.errata_version)


def test_bindings_and_golds_follow_the_l41_workflow(env: Env) -> None:
    load_core_cases_into_database(env.db, DATASET, OVERLAY)
    partial = BindingFile.model_validate(binding_document(env.corpus_id, skip="CII-US-080"))
    env.golds.import_bindings(partial)
    with pytest.raises(GoldFileError, match="does not bind 1 core case"):
        env.golds.freeze_bindings(BINDINGS)
    golds = GoldFile.model_validate(gold_document())
    with pytest.raises(GoldFileError, match="frozen binding"):
        env.golds.import_golds(golds)  # golds are annotated against frozen bindings only
    env.golds.import_bindings(BindingFile.model_validate(binding_document(env.corpus_id)))
    assert env.golds.freeze_bindings(BINDINGS).rows_frozen == 80
    assert env.golds.import_golds(golds) == 80
    with pytest.raises(GoldFileError, match="different person"):
        env.golds.review_gold(GOLDS, "CII-US-021", reviewer="annotator-a")
    with pytest.raises(GoldFileError, match="financial gold"):
        env.golds.freeze_golds(GOLDS)
    _review_enough(env)
    assert env.golds.freeze_golds(GOLDS).rows_frozen == 80
    statuses = {g.status for g in env.golds.stored_golds(GOLDS)}
    assert statuses == {"frozen"}


def test_frozen_bindings_and_golds_cannot_be_changed(frozen: Env) -> None:
    env = frozen
    with pytest.raises(EvaluationError) as raised:
        env.golds.import_golds(GoldFile.model_validate(gold_document()))
    assert raised.value.code is ErrorCode.EVAL_IMMUTABLE
    with pytest.raises(EvaluationError) as raised:
        env.golds.import_bindings(BindingFile.model_validate(binding_document(env.corpus_id)))
    assert raised.value.code is ErrorCode.EVAL_IMMUTABLE
    with pytest.raises(EvaluationError) as raised:
        env.golds.review_gold(GOLDS, "CII-US-001", reviewer="reviewer-c")
    assert raised.value.code is ErrorCode.EVAL_IMMUTABLE


# --- freezes and runs ------------------------------------------------------------------------------


def test_a_dev_run_needs_no_freeze_and_records_one_result_per_dev_case(frozen: Env) -> None:
    executor = FakeExecutor(RETRIEVAL_CONFIG)
    runner = PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT)
    summary = runner.run(spec(CaseSelection.dev, corpus_id=frozen.corpus_id))
    assert summary.status is RunLifecycleStatus.succeeded and summary.freeze_id is None
    assert sorted(summary.case_ids) == sorted(CORE.dev_ids)
    assert {c.case_id for c in executor.seen} == set(CORE.dev_ids) and all(c.is_dev for c in executor.seen)
    assert summary.summary_metrics["provenance"] == "synthetic_fixture"
    assert summary.summary_metrics["executed"] == 16 and summary.git_commit == COMMIT
    results = read_results(frozen.db, summary.eval_run_id)
    assert [r["case_id"] for r in results] == sorted(CORE.dev_ids)
    assert all(r["retrieval_metrics"] == {"synthetic": True} for r in results)


def test_held_out_cases_without_a_freeze_are_refused_by_the_runner_and_the_database(frozen: Env) -> None:
    executor = FakeExecutor(RETRIEVAL_CONFIG)
    runner = PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT)
    heldout = next(c.case_id for c in CORE.cases if not c.is_dev_subset)
    with pytest.raises(EvaluationError) as raised:
        runner.run(spec(CaseSelection.custom, case_ids=["CII-US-001", heldout], corpus_id=frozen.corpus_id))
    assert raised.value.code is ErrorCode.EVAL_HELDOUT_LOCKED
    assert executor.seen == []  # nothing ran
    with pytest.raises(EvaluationError) as raised:
        _raw_insert_run(frozen, case_ids=[heldout], selection="custom")
    assert raised.value.code is ErrorCode.EVAL_HELDOUT_LOCKED
    assert raised.value.details["sqlstate"] == "CIE01"


def test_a_freeze_round_trips_and_carries_database_digests(frozen: Env) -> None:
    dev = PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit=COMMIT).run(
        spec(CaseSelection.dev, corpus_id=frozen.corpus_id)
    )
    record = retrieval_freeze(frozen, dev_run_ids=[dev.eval_run_id])
    service = PostgresFreezeService(frozen.db, git_commit=COMMIT)
    assert service.get(record.freeze_id) == record
    assert record.frozen_config == RETRIEVAL_CONFIG and record.dev_run_ids == [dev.eval_run_id]
    assert record.config_hash == sha256_hex(json.dumps(RETRIEVAL_CONFIG, sort_keys=True, separators=(",", ":")))
    for digest in (record.case_set_digest, record.binding_set_digest, record.gold_set_digest):
        assert len(digest) == 64 and digest != "0" * 64  # computed by trg_eval_freeze_guard
    with pytest.raises(EvaluationError) as raised:
        service.get(uuid4())
    assert raised.value.code is ErrorCode.EVAL_FREEZE_MISMATCH


def test_an_all_case_run_under_the_matching_freeze_is_accepted(frozen: Env) -> None:
    dev = PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit=COMMIT).run(
        spec(CaseSelection.dev, corpus_id=frozen.corpus_id)
    )
    record = retrieval_freeze(frozen, dev_run_ids=[dev.eval_run_id])
    executor = FakeExecutor(dict(RETRIEVAL_CONFIG))
    summary = PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT).run(
        spec(CaseSelection.all, freeze_id=record.freeze_id, corpus_id=frozen.corpus_id, name="syn-all")
    )
    assert summary.status is RunLifecycleStatus.succeeded and summary.freeze_id == record.freeze_id
    assert len(summary.case_ids) == 80 and summary.config_hash == record.config_hash
    assert len(read_results(frozen.db, summary.eval_run_id)) == 80
    # a run over held-out cases can never serve as selection evidence of a later freeze
    with pytest.raises(EvaluationError) as raised:
        retrieval_freeze(frozen, dev_run_ids=[summary.eval_run_id], name="retrieval-syn-2")
    assert raised.value.code is ErrorCode.EVAL_HELDOUT_LOCKED


def test_a_configuration_that_differs_from_the_freeze_is_refused(frozen: Env) -> None:
    record = retrieval_freeze(frozen, dev_run_ids=[])
    tuned = dict(RETRIEVAL_CONFIG) | {"rrf_k": 30}
    executor = FakeExecutor(tuned)
    with pytest.raises(EvaluationError) as raised:
        PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT).run(
            spec(CaseSelection.heldout, freeze_id=record.freeze_id, corpus_id=frozen.corpus_id)
        )
    assert raised.value.code is ErrorCode.EVAL_FREEZE_MISMATCH and executor.seen == []
    with pytest.raises(EvaluationError) as raised:
        PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit=COMMIT).run(
            spec(CaseSelection.heldout, freeze_id=record.freeze_id, corpus_id=frozen.corpus_id,
                 chunker_id="c1_fixed_window_v1")
        )
    assert raised.value.code is ErrorCode.EVAL_FREEZE_MISMATCH
    heldout = [c.case_id for c in CORE.cases if not c.is_dev_subset]
    with pytest.raises(EvaluationError) as raised:  # the database decides the same without pre-checks
        _raw_insert_run(frozen, case_ids=heldout, selection="heldout", freeze_id=record.freeze_id,
                        frozen_fields=tuned)
    assert raised.value.details["sqlstate"] == "CIE02"


def test_terminal_runs_results_and_freezes_are_immutable(frozen: Env) -> None:
    summary = PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit=COMMIT).run(
        spec(CaseSelection.dev, corpus_id=frozen.corpus_id)
    )
    record = retrieval_freeze(frozen, dev_run_ids=[summary.eval_run_id])
    attempts = [
        ("UPDATE cii.evaluation_run SET status = 'running' WHERE eval_run_id = :id", {"id": summary.eval_run_id}),
        (
            "UPDATE cii.evaluation_result SET retrieval_metrics = '{}'::jsonb WHERE eval_run_id = :id",
            {"id": summary.eval_run_id},
        ),
        ("UPDATE cii.evaluation_freeze SET name = 'renamed' WHERE freeze_id = :id", {"id": record.freeze_id}),
    ]
    for statement, params in attempts:
        with (
            pytest.raises(EvaluationError) as raised,
            eval_transaction(frozen.db) as connection,
        ):
                connection.execute(text(statement), params)
        assert raised.value.code is ErrorCode.EVAL_IMMUTABLE, statement
    with (
        pytest.raises(StorageError) as denied,  # cii_eval has no DELETE privilege on results at all
        eval_transaction(frozen.db) as connection,
    ):
            connection.execute(
                text("DELETE FROM cii.evaluation_result WHERE eval_run_id = :id"), {"id": summary.eval_run_id}
            )
    assert denied.value.details["sqlstate"] == "42501"
    with pytest.raises(StorageError):  # UNIQUE (freeze_kind, name): a change is a new freeze
        retrieval_freeze(frozen, dev_run_ids=[])
    # grades stay appendable on a terminal run (human grading after the run, L §5)
    with eval_transaction(frozen.db) as connection:
        connection.execute(
            text(
                "UPDATE cii.evaluation_result SET grades = grades || CAST(:g AS jsonb) "
                "WHERE eval_run_id = :id AND case_id = 'CII-US-001'"
            ),
            {"g": json.dumps([{"grader": "synthetic-grader", "rubric_version": "R-FACT@0", "factual": None}]),
             "id": summary.eval_run_id},
        )


def test_case_failures_make_a_partial_run_and_protocol_errors_fail_it(frozen: Env) -> None:
    executor = FakeExecutor(RETRIEVAL_CONFIG, failing=frozenset({"CII-US-001", "CII-US-002"}))
    summary = PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT).run(
        spec(CaseSelection.dev, corpus_id=frozen.corpus_id, name="syn-partial")
    )
    assert summary.status is RunLifecycleStatus.partial
    assert summary.summary_metrics["not_executed"] == 2
    failed = {r["case_id"]: r["failure_codes"] for r in read_results(frozen.db, summary.eval_run_id)}
    assert failed["CII-US-001"] == ["SYS-TIMEOUT"] and failed["CII-US-013"] == []

    broken = FakeExecutor(RETRIEVAL_CONFIG, protocol_error_at="CII-US-013")
    with pytest.raises(EvaluationError):
        PostgresEvaluationRunner(frozen.db, broken, git_commit=COMMIT).run(
            spec(CaseSelection.dev, corpus_id=frozen.corpus_id, name="syn-broken")
        )
    with frozen.admin.begin() as connection:
        status = connection.execute(
            text("SELECT status FROM cii.evaluation_run WHERE name = 'syn-broken'")
        ).scalar_one()
    assert status == "failed"  # never left running


def test_robustness_runs_never_reach_held_out_cases(frozen: Env) -> None:
    record = retrieval_freeze(frozen, dev_run_ids=[])
    with pytest.raises(EvaluationError) as raised:
        PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit=COMMIT).run(
            spec(CaseSelection.heldout, freeze_id=record.freeze_id, corpus_id=frozen.corpus_id, name="qr-syn")
        )
    assert raised.value.code is ErrorCode.EVAL_SELECTION_INVALID


def test_the_runner_needs_a_real_commit_id(frozen: Env) -> None:
    with pytest.raises(ValueError, match="40-character"):
        PostgresEvaluationRunner(frozen.db, FakeExecutor(RETRIEVAL_CONFIG), git_commit="HEAD")


# --- evidence packs --------------------------------------------------------------------------------


def _registry(env: Env) -> ArtifactRegistryService:
    clock = FixedClock(NOW)
    return ArtifactRegistryService(
        PostgresArtifactStore(env.db),
        LocalObjectStore(env.objects),
        filings=FilingRegistryService(PostgresFilingStore(env.db), urls=EdgarUrls(), clock=clock),
        clock=clock,
        provider=StorageProvider.local,
        bucket="cii-test-artifacts",
        writes_authorized=True,
    )


def _pack(env: Env, case_id: str, *, freeze_id: UUID | None, config_hash: str, text_: str | None = None) -> Any:
    item = chunk(DOW, text_ or DEFAULT_TEXT[DOW.cik])
    return build_pack(
        case_id=case_id,
        binding_id=env.binding_id(case_id),
        retrieval=retrieval_result([item]),
        retrieval_config_hash=config_hash,
        freeze_id=freeze_id,
    )


def test_evidence_packs_are_frozen_under_the_retrieval_freeze(frozen: Env) -> None:
    writer = PostgresEvidencePackWriter(frozen.db, _registry(frozen))
    some_hash = "c" * 64
    dev_pack = _pack(frozen, "CII-US-001", freeze_id=None, config_hash=some_hash)
    pack_id = writer.write(dev_pack)
    assert writer.write(dev_pack) == pack_id  # idempotent
    loaded = writer.load(pack_id)
    assert loaded.evidence == dev_pack.evidence and loaded.case_id == "CII-US-001"
    assert loaded.evidence[0].kind is EvidenceKind.chunk
    with pytest.raises(EvaluationError) as raised:  # same keys, other evidence: never overwritten
        writer.write(_pack(frozen, "CII-US-001", freeze_id=None, config_hash=some_hash, text_="Other synthetic text."))
    assert raised.value.code is ErrorCode.EVAL_IMMUTABLE

    heldout = next(c.case_id for c in CORE.cases if not c.is_dev_subset)
    with pytest.raises(EvaluationError) as raised:
        writer.write(_pack(frozen, heldout, freeze_id=None, config_hash=some_hash))
    assert raised.value.code is ErrorCode.EVAL_HELDOUT_LOCKED
    with (
        pytest.raises(EvaluationError) as raised,  # the guard refuses the same without the pre-check
        eval_transaction(frozen.db) as connection,
    ):
            connection.execute(
                text(
                    "INSERT INTO cii.evidence_pack (case_id, binding_id, index_id, retrieval_config_hash, items, "
                    "pack_artifact_id) VALUES (:c, :b, :i, :h, '[]'::jsonb, (SELECT pack_artifact_id FROM "
                    "cii.evidence_pack WHERE pack_id = :p))"
                ),
                {"c": heldout, "b": frozen.binding_id(heldout), "i": INDEX_ID, "h": some_hash, "p": pack_id},
            )
    assert raised.value.details["sqlstate"] == "CIE01"

    record = retrieval_freeze(frozen, dev_run_ids=[])
    with pytest.raises(EvaluationError) as raised:
        writer.write(_pack(frozen, heldout, freeze_id=record.freeze_id, config_hash=some_hash))
    assert raised.value.code is ErrorCode.EVAL_FREEZE_MISMATCH  # built with another configuration
    frozen_pack = writer.write(_pack(frozen, heldout, freeze_id=record.freeze_id, config_hash=record.config_hash))
    assert writer.load(frozen_pack).freeze_id == record.freeze_id
    with (
        pytest.raises(EvaluationError) as raised,  # packs are insert-only (trg_eval_pack_guard)
        eval_transaction(frozen.db) as connection,
    ):
            connection.execute(
                text("UPDATE cii.evidence_pack SET items = '[]'::jsonb WHERE pack_id = :p"), {"p": frozen_pack}
            )
    assert raised.value.code is ErrorCode.EVAL_IMMUTABLE
    with (
        pytest.raises(StorageError) as denied,  # and cii_eval holds no DELETE privilege on them
        eval_transaction(frozen.db) as connection,
    ):
            connection.execute(text("DELETE FROM cii.evidence_pack WHERE pack_id = :p"), {"p": frozen_pack})
    assert denied.value.details["sqlstate"] == "42501"


# --- P1-P3 baseline through the runner -------------------------------------------------------------


def _baseline_cases(env: Env, writer: PostgresEvidencePackWriter, case_ids: list[str], *,
                    freeze_id: UUID | None, config_hash: str) -> dict[str, BaselineCase]:
    cases: dict[str, BaselineCase] = {}
    for case_id in case_ids:
        pack_id = writer.write(_pack(env, case_id, freeze_id=freeze_id, config_hash=config_hash))
        pack = writer.load(pack_id)
        cases[case_id] = BaselineCase(
            case_id=case_id,
            # a synthetic question: the harness never feeds a held-out query to any component
            question="What principal risks does Dow Inc. describe in its latest 10-K?",
            scope=(DOW,),
            evidence=pack.evidence,
            expected_policy_outcome="answer",
            pack_id=pack_id,
        )
    return cases


def _baseline(cases: dict[str, BaselineCase], strategy: PromptStrategy) -> BaselineExecutor:
    answer = "Dow Inc. describes feedstock price volatility as a principal risk [E1]."
    return BaselineExecutor(
        cases=cases,
        strategy=strategy,
        chat=FakeChatModel([answer] * len(cases)),
        model_id="fake-chat-model",
        prompts=PromptLibrary(),
        citation_builder=FakeCitationBuilder(),
        citation_validator=FakeCitationValidator(),
        policy_gate=deterministic_policy_gate(InputGuardImpl(), RulesScopePolicy()),
        canary_token=CANARY,
        context_tokens=8192,
        decoding=DecodingConfig(max_tokens=600, temperature=0.0, timeout_s=30.0),
    )


def test_the_prompt_baseline_is_dev_only_until_its_freeze_exists(frozen: Env) -> None:
    writer = PostgresEvidencePackWriter(frozen.db, _registry(frozen))
    retrieval = retrieval_freeze(frozen, dev_run_ids=[])
    dev_cases = _baseline_cases(frozen, writer, list(CORE.dev_ids), freeze_id=None, config_hash=retrieval.config_hash)
    executor = _baseline(dev_cases, PromptStrategy.P1)
    runner = PostgresEvaluationRunner(frozen.db, executor, git_commit=COMMIT, summarize=baseline_summary)
    columns = {"index_id": INDEX_ID, "chunker_id": CHUNKER, "retriever_mode": RetrieverMode.hybrid,
               "prompt_strategy": PromptStrategy.P1, "model_id": "fake-chat-model",
               "decoding_config": {"max_tokens": 600, "temperature": 0.0, "timeout_s": 30.0}}
    dev = runner.run(spec(CaseSelection.dev, protocol=EvaluationProtocol.prompt_baseline,
                          corpus_id=frozen.corpus_id, name="syn-p1-dev", **columns))
    assert dev.status is RunLifecycleStatus.succeeded
    assert dev.summary_metrics["grading"] == "pending_human_rubric"
    results = read_results(frozen.db, dev.eval_run_id)
    assert all(r["evidence_pack_id"] is not None for r in results)

    heldout = next(c.case_id for c in CORE.cases if not c.is_dev_subset)
    cases = dev_cases | _baseline_cases(frozen, writer, [heldout], freeze_id=retrieval.freeze_id,
                                        config_hash=retrieval.config_hash)
    custom = ["CII-US-001", heldout]
    with pytest.raises(EvaluationError) as raised:
        PostgresEvaluationRunner(frozen.db, _baseline(cases, PromptStrategy.P1), git_commit=COMMIT).run(
            spec(CaseSelection.custom, case_ids=custom, protocol=EvaluationProtocol.prompt_baseline,
                 corpus_id=frozen.corpus_id, name="syn-p1-custom", **columns)
        )
    assert raised.value.code is ErrorCode.EVAL_HELDOUT_LOCKED

    p1 = _baseline(cases, PromptStrategy.P1)
    prompt_freeze = PostgresFreezeService(frozen.db, git_commit=COMMIT).freeze(
        FreezeSpec(
            freeze_kind=EvaluationFreezeKind.prompt_baseline,
            name="prompt-baseline-syn-1",
            dataset_version=CORE.dataset_version,
            errata_version=CORE.errata_version,
            binding_version=BINDINGS,
            gold_version=GOLDS,
            frozen_config=dict(p1.configuration().frozen_fields),
            selection_report_artifact_id=None,
            dev_run_ids=[dev.eval_run_id],
            parent_freeze_id=retrieval.freeze_id,
            frozen_by="synthetic-operator",
        )
    )
    accepted = PostgresEvaluationRunner(frozen.db, p1, git_commit=COMMIT, summarize=baseline_summary).run(
        spec(CaseSelection.custom, case_ids=custom, protocol=EvaluationProtocol.prompt_baseline,
             freeze_id=prompt_freeze.freeze_id, corpus_id=frozen.corpus_id, name="syn-p1-frozen", **columns)
    )
    assert accepted.status is RunLifecycleStatus.succeeded and accepted.freeze_id == prompt_freeze.freeze_id
    with pytest.raises(EvaluationError) as raised:  # P2 is another strategy than the frozen one
        PostgresEvaluationRunner(frozen.db, _baseline(cases, PromptStrategy.P2), git_commit=COMMIT).run(
            spec(CaseSelection.custom, case_ids=custom, protocol=EvaluationProtocol.prompt_baseline,
                 freeze_id=prompt_freeze.freeze_id, corpus_id=frozen.corpus_id, name="syn-p2-frozen",
                 **(columns | {"prompt_strategy": PromptStrategy.P2}))
        )
    assert raised.value.code is ErrorCode.EVAL_FREEZE_MISMATCH


# --- the operator CLI -------------------------------------------------------------------------------


def test_the_cli_drives_the_workflow_and_reports_refusals(env: Env, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def run(*argv: str) -> tuple[int, str, str]:
        code = eval_cli(list(argv), database=env.db)
        out, err = capsys.readouterr()
        return code, out, err

    bindings = tmp_path / "bindings.json"
    bindings.write_text(json.dumps(binding_document(env.corpus_id)), encoding="utf-8")
    golds = tmp_path / "golds.json"
    golds.write_text(json.dumps(gold_document()), encoding="utf-8")
    assert run("validate-bindings", str(bindings))[0] == 0
    assert run("validate-golds", str(golds))[0] == 0
    code, out, _ = run("load-cases")
    assert code == 0 and json.loads(out) == {"inserted": 80}
    assert run("import-bindings", str(bindings))[0] == 0
    code, out, _ = run("freeze-bindings", BINDINGS)
    assert code == 0 and json.loads(out)["frozen"] == 80
    assert json.loads(run("import-golds", str(golds))[1]) == {"imported": 80}
    code, _, err = run("review-gold", GOLDS, "CII-US-021", "--reviewer", "annotator-a")
    assert code == 2 and "different person" in err
    code, _, err = run("freeze-golds", GOLDS)
    assert code == 2 and "financial gold" in err
    narrative = [c.case_id for c in CORE.cases if c.scoring_profile in ("narrative", "industry", "comparison")]
    financial = [c.case_id for c in CORE.cases if c.scoring_profile == "financial_calc"]
    for case_id in financial + narrative[: -(-len(narrative) // 5)]:
        assert run("review-gold", GOLDS, case_id, "--reviewer", "reviewer-b")[0] == 0
    assert run("freeze-golds", GOLDS)[0] == 0
    code, _, err = run("import-golds", str(golds))
    assert code == 3 and "EVAL_IMMUTABLE" in err  # frozen golds are refused by the database
    freeze_spec = tmp_path / "freeze.json"
    freeze_spec.write_text(
        json.dumps(
            {
                "freeze_kind": "retrieval", "name": "cli-retrieval-syn", "dataset_version": CORE.dataset_version,
                "errata_version": CORE.errata_version, "binding_version": BINDINGS, "gold_version": GOLDS,
                "frozen_config": RETRIEVAL_CONFIG, "selection_report_artifact_id": None, "dev_run_ids": [],
                "frozen_by": "synthetic-operator",
            }
        ),
        encoding="utf-8",
    )
    code, out, _ = run("freeze", str(freeze_spec), "--git-commit", COMMIT)
    assert code == 0 and json.loads(out)["freeze_kind"] == "retrieval"
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")
    assert run("validate-golds", str(broken))[0] == 2
    assert eval_cli(["load-cases"]) == 4  # no database configured in the test environment
