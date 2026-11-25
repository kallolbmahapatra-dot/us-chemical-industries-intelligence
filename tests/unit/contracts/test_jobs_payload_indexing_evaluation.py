"""Jobs, the Qdrant payload, index and evaluation contracts (F §3, §4.9, §7; AMB-08 register)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from cii.contracts.documents import IngestOptions
from cii.contracts.enums import (
    CaseSelection,
    DocStatus,
    ErrorCode,
    FormFamily,
    JobType,
    LexicalMode,
    VectorDistance,
)
from cii.contracts.errors import ErrorPayload
from cii.contracts.evaluation import EvalRunSpec, EvalRunSummary, EvaluationFreezeRecord, FreezeSpec
from cii.contracts.ids import issuer_id_for
from cii.contracts.indexing import (
    IndexBuildSummary,
    IndexManifestRecord,
    IndexScope,
    IndexSpec,
    IndexVerification,
)
from cii.contracts.jobs import (
    DEFAULT_JOB_PRIORITY,
    DEFAULT_MAX_ATTEMPTS,
    JOB_PAYLOAD_MODELS,
    EvalRunPayload,
    FilingIngestPayload,
    IndexBuildPayload,
    JobOutcome,
    JobRef,
    JobSpec,
    JobStatusView,
    LeasedJob,
    PreflightPayload,
    SubmissionsRefreshPayload,
    UsageDay,
    UsageSummary,
    parse_job_payload,
)
from cii.contracts.payload import (
    DENSE_VECTOR_NAME,
    OPTIONAL_PAYLOAD_KEYS,
    PAYLOAD_INDEXES_V1,
    PAYLOAD_SCHEMA_VERSION,
    CollectionSpec,
    LexicalQuery,
    PayloadV1,
    PointRecord,
    ScoredPoint,
    UpsertResult,
    date_from_yyyymmdd,
    yyyymmdd,
)
from tests.helpers import REPO_ROOT
from tests.unit.contracts.builders import (
    CIK_A,
    CIK_B,
    DOC_URL,
    INDEX_URL,
    NOW,
    SHA,
    U1,
    U2,
    U3,
    payload_kwargs,
)
from tests.unit.contracts.spec_readers import sql_table

# --- jobs --------------------------------------------------------------------------------------


def test_there_is_one_payload_model_per_job_type() -> None:
    assert set(JOB_PAYLOAD_MODELS) == set(JobType)
    assert len(set(JOB_PAYLOAD_MODELS.values())) == len(JobType)  # no model is shared


def test_job_spec_defaults_are_the_ddl_defaults() -> None:
    table = sql_table("ingestion_job")
    assert f"priority          smallint NOT NULL DEFAULT {DEFAULT_JOB_PRIORITY}" in table
    assert f"max_attempts      smallint NOT NULL DEFAULT {DEFAULT_MAX_ATTEMPTS}" in table
    spec = JobSpec(job_type="retention_gc", subject_type="global", requested_by="scheduler")
    assert (spec.priority, spec.max_attempts, spec.payload) == (100, 3, {})
    assert spec.subject_key is None and spec.idempotency_key is None and spec.scheduled_at is None
    assert spec.subject_type.value == "global"  # member JobSubjectType.global_


def test_job_spec_payload_must_validate_with_the_model_of_its_job_type() -> None:
    spec = JobSpec(
        job_type="filing_ingest",
        subject_type="filing",
        subject_key="0001193125-26-352325",
        idempotency_key="filing_ingest:0001193125-26-352325:parser@1.0.0",
        requested_by="cli:operator",
        priority=50,
        payload={"filing_id": str(U1), "options": {"force_refetch": True}},
    )
    typed = spec.typed_payload()
    assert isinstance(typed, FilingIngestPayload)
    assert typed.filing_id == U1 and typed.options.force_refetch is True
    assert typed.options.chunker_ids == IngestOptions().chunker_ids
    for bad in (
        {},  # filing_id is required
        {"filing_id": "not-a-uuid"},
        {"filing_id": str(U1), "unknown": 1},
        {"cik": CIK_A},  # the payload of another job type
    ):
        with pytest.raises(ValidationError):
            JobSpec(**{**spec.model_dump(), "payload": bad})
    for overrides in (
        {"max_attempts": 0},
        {"max_attempts": 11},
        {"requested_by": ""},
        {"job_type": "x"},
    ):
        with pytest.raises(ValidationError):
            JobSpec(**{**spec.model_dump(), **overrides})


@pytest.mark.parametrize(
    ("job_type", "payload"),
    [
        ("discovery_run", {"source_kind": "bulk_submissions_zip"}),
        ("availability_refresh", {}),
        ("submissions_refresh", {"cik": CIK_A, "history_since": "2021-11-26"}),
        ("companyfacts_refresh", {"cik": CIK_A}),
        ("filing_ingest", {"filing_id": str(U1)}),
        ("filing_reparse", {"filing_id": str(U1), "parser_version": "1.1.0"}),
        ("index_build", {"index_id": "c2_v1_e1"}),
        ("index_activate", {"index_id": "c2_v1_e1"}),
        ("integrity_check", {}),
        ("retention_gc", {"dry_run": True}),
        ("preflight", {"target": "sec"}),
    ],
)
def test_job_payloads_parse_from_their_stored_json(job_type: str, payload: dict[str, Any]) -> None:
    parsed = parse_job_payload(JobType(job_type), payload)
    assert type(parsed) is JOB_PAYLOAD_MODELS[JobType(job_type)]
    # A payload survives the JSONB round trip.
    assert parse_job_payload(JobType(job_type), parsed.model_dump(mode="json")) == parsed


def test_selected_job_payload_details() -> None:
    refresh = SubmissionsRefreshPayload(cik=CIK_A, history_since="2021-11-26")
    assert refresh.history_since == date(2021, 11, 26)
    with pytest.raises(ValidationError):
        SubmissionsRefreshPayload(cik="29915")
    assert IndexBuildPayload(index_id="c2_v1_e1").scope == IndexScope()
    assert PreflightPayload().target == "all"
    with pytest.raises(ValidationError):
        PreflightPayload(target="everything")
    eval_payload = EvalRunPayload(spec=_run_spec())
    assert parse_job_payload(JobType.eval_run, eval_payload.model_dump(mode="json")) == eval_payload


def test_job_ref_and_leased_job() -> None:
    ref = JobRef(
        job_id=U1, job_type="filing_ingest", status="queued", enqueued_at=NOW, deduplicated=False
    )
    assert ref.model_dump(mode="json")["status"] == "queued"
    leased = LeasedJob(
        job_id=U1,
        job_type="companyfacts_refresh",
        subject_type="issuer",
        subject_key=CIK_A,
        attempts=1,
        max_attempts=3,
        lease_owner="host:123",
        lease_expires_at=NOW,
        payload={"cik": CIK_A},
    )
    assert leased.typed_payload().model_dump() == {"cik": CIK_A}
    with pytest.raises(ValidationError):
        LeasedJob(**{**leased.model_dump(), "payload": {"cik": "bad"}})
    with pytest.raises(ValidationError):
        LeasedJob(**{**leased.model_dump(), "attempts": 0})
    with pytest.raises(ValidationError):
        JobRef(**{**ref.model_dump(), "enqueued_at": datetime(2026, 11, 25)})  # naive


ERROR = ErrorPayload(
    code=ErrorCode.SEC_HTTP_5XX, retryable=True, user_message="SEC was unavailable."
)


def test_job_outcome_fields_match_the_outcome() -> None:
    assert JobOutcome(outcome="succeeded").error is None
    assert JobOutcome(outcome="retry", error=ERROR, retry_after_s=60).retry_after_s == 60
    assert JobOutcome(outcome="failed", error=ERROR).retry_after_s is None
    assert JobOutcome(outcome="dead_letter", error=ERROR).error == ERROR
    for bad in (
        {"outcome": "succeeded", "error": ERROR},
        {"outcome": "failed"},  # a failure without an error
        {"outcome": "dead_letter"},
        {"outcome": "retry", "error": ERROR},  # a retry without a back-off
        {"outcome": "failed", "error": ERROR, "retry_after_s": 60},  # a back-off without a retry
        {"outcome": "retry", "error": ERROR, "retry_after_s": -1},
        {"outcome": "cancelled"},
    ):
        with pytest.raises(ValidationError):
            JobOutcome(**bad)


def test_admin_views() -> None:
    view = JobStatusView(
        job_id=U1,
        job_type="index_build",
        subject_type="index",  # the member named ``index``
        subject_key="c2_v1_e1",
        status="dead_letter",
        priority=50,
        attempts=3,
        max_attempts=3,
        requested_by="scheduler",
        scheduled_at=NOW,
        started_at=NOW,
        finished_at=NOW,
        last_error=ERROR,
        created_at=NOW,
    )
    assert view.subject_type.value == "index" and view.status.value == "dead_letter"
    usage = UsageSummary(
        days=7,
        rows=[
            UsageDay(
                day=date(2026, 11, 24),
                endpoint="chat",
                purpose="synthesis",
                model_id="Qwen/Qwen3-8B",
                requests=12,
                prompt_tokens=20000,
                completion_tokens=4000,
                embedding_inputs=None,
                includes_estimates=True,
            )
        ],
    )
    assert usage.rows[0].includes_estimates is True
    with pytest.raises(ValidationError):
        UsageSummary(days=0, rows=[])


# --- payload.v1 (AMB-08) -----------------------------------------------------------------------

AMB08_PAYLOAD_KEYS = {
    "payload_schema_version", "chunk_id", "filing_id", "normalized_artifact_id", "issuer_ids",
    "ciks", "issuer_names", "archive_cik", "accession_number", "form", "form_family",
    "is_amendment", "filing_date_int", "report_period_end_int", "fiscal_year", "section_code",
    "content_type", "chunker_id", "locator", "text", "text_sha256", "lexical_text",
    "embed_text_sha256", "sec_document_url", "sec_filing_index_url", "doc_status",
}  # fmt: skip


def test_payload_v1_has_exactly_the_amb08_keys() -> None:
    assert set(PayloadV1.model_fields) == AMB08_PAYLOAD_KEYS
    # Overrides of the H §4.2 table: no ``accession``, no top-level section_title/heading_path.
    assert not {"accession", "section_title", "heading_path"} & set(PayloadV1.model_fields)
    assert PAYLOAD_SCHEMA_VERSION == "payload.v1"
    assert set(OPTIONAL_PAYLOAD_KEYS) == {"issuer_names", "report_period_end_int", "fiscal_year"}
    required = {name for name, field in PayloadV1.model_fields.items() if field.is_required()}
    assert required == AMB08_PAYLOAD_KEYS - set(OPTIONAL_PAYLOAD_KEYS) - {"payload_schema_version"}


def test_a_complete_payload_serializes_every_key() -> None:
    payload = PayloadV1(**payload_kwargs(issuer_names=["Synthetic Chemical Co"]))
    stored = payload.to_qdrant_payload()
    assert set(stored) == AMB08_PAYLOAD_KEYS
    assert stored["payload_schema_version"] == "payload.v1"
    assert stored["issuer_ids"] == [str(issuer_id_for(CIK_A))] and stored["ciks"] == [CIK_A]
    assert stored["chunk_id"] == str(U3)  # UUIDs are stored as strings
    assert (stored["filing_date_int"], stored["report_period_end_int"]) == (20260205, 20251231)
    assert stored["form_family"] == "10-K" and stored["doc_status"] == "active"
    assert stored["locator"]["section_title"] == "Risk Factors"  # only inside the locator
    assert stored["locator"]["heading_path"] == ["Part I", "Item 1A. Risk Factors"]
    assert PayloadV1.from_qdrant_payload(stored) == payload


def test_absent_optional_keys_are_omitted_not_stored_as_null() -> None:
    payload = PayloadV1(**payload_kwargs(report_period_end_int=None, fiscal_year=None))
    stored = payload.to_qdrant_payload()
    for key in OPTIONAL_PAYLOAD_KEYS:
        assert key not in stored  # a missing key can never match a range or equality filter
    assert None not in stored.values()
    assert set(stored) == AMB08_PAYLOAD_KEYS - set(OPTIONAL_PAYLOAD_KEYS)
    # The locator keeps its nulls: it must validate as a Locator when read back.
    assert stored["locator"]["page_hint"] is None and stored["locator"]["table_index"] is None
    restored = PayloadV1.from_qdrant_payload(stored)
    assert restored == payload
    assert restored.report_period_end_int is None and restored.fiscal_year is None
    assert restored.issuer_names is None
    # Each optional key is omitted independently.
    only_year = PayloadV1(**payload_kwargs(report_period_end_int=None)).to_qdrant_payload()
    assert "fiscal_year" in only_year and "report_period_end_int" not in only_year
    with pytest.raises(ValidationError, match="issuer_names is omitted"):
        PayloadV1(**payload_kwargs(issuer_names=[]))


def test_payload_text_is_stored_verbatim() -> None:
    text = "  Net sales\t$ 1,234  \n"
    payload = PayloadV1(**payload_kwargs(text=text, lexical_text="Item 7\n" + text))
    assert payload.text == text and payload.to_qdrant_payload()["text"] == text


def test_co_registrant_payload_lists_every_linked_issuer_in_the_same_order() -> None:
    payload = PayloadV1(
        **payload_kwargs(
            issuer_ids=[issuer_id_for(CIK_B), issuer_id_for(CIK_A)], ciks=[CIK_B, CIK_A]
        )
    )
    assert payload.to_qdrant_payload()["ciks"] == [CIK_B, CIK_A]


@pytest.mark.parametrize(
    "overrides",
    [
        {"issuer_ids": [], "ciks": []},  # at least one issuer
        {"issuer_ids": [issuer_id_for(CIK_A)] * 2, "ciks": [CIK_A] * 2},  # unique
        {"ciks": [CIK_A, CIK_B]},  # not the same length
        {"ciks": [CIK_B]},  # not the cik of the issuer
        {  # same issuers, different order
            "issuer_ids": [issuer_id_for(CIK_A), issuer_id_for(CIK_B)],
            "ciks": [CIK_B, CIK_A],
        },
        {"issuer_ids": [UUID(int=99)]},  # not the deterministic ID of the CIK
        {"ciks": ["29915"]},
    ],
)
def test_payload_issuer_ids_and_ciks_must_be_aligned(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PayloadV1(**payload_kwargs(**overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        {"filing_date_int": 20260230},  # 30 February
        {"filing_date_int": 20261301},  # month 13
        {"filing_date_int": 2026025},  # seven digits
        {"filing_date_int": 0},
        {"report_period_end_int": 20250931},  # 31 September
        {"report_period_end_int": 20251200},
    ],
)
def test_payload_date_integers_must_be_calendar_dates(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PayloadV1(**payload_kwargs(**overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        {"doc_status": "deleted"},  # AMB-08 D01: unknown status is not representable
        {"payload_schema_version": "payload.v2"},
        {"accession": "0001193125-26-352325"},  # the H §4.2 key name is not accepted
        {"section_title": "Risk Factors"},
        {"archive_cik": "0001193125"},  # URLs are not in that CIK's archive directory
        {"sec_document_url": DOC_URL.replace("/29915/", "/1193125/")},
        {"sec_filing_index_url": INDEX_URL.replace("000119312526352325", "000119312526352399")},
        {"sec_document_url": "https://example.com/doc.htm"},
        {"normalized_artifact_id": None},
        {"filing_id": None},
        {"text_sha256": "abc"},
        {"form_family": "10-K405"},
    ],
)
def test_payload_rejects_out_of_contract_values(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PayloadV1(**payload_kwargs(**overrides))


def test_payload_enums_and_date_helpers() -> None:
    payload = PayloadV1(**payload_kwargs(doc_status="withdrawn"))
    assert payload.doc_status is DocStatus.withdrawn
    assert payload.form_family is FormFamily.form_10k
    assert yyyymmdd(date(2026, 2, 5)) == 20260205 == payload.filing_date_int
    assert date_from_yyyymmdd(20251231) == date(2025, 12, 31)
    assert date_from_yyyymmdd(yyyymmdd(date(2024, 2, 29))) == date(2024, 2, 29)
    for bad in (20250229, 99, True, "20251231", 2025123100):
        with pytest.raises(ValueError):
            date_from_yyyymmdd(bad)  # type: ignore[arg-type]
    # Range filters compare integers: the encoding preserves date order.
    assert yyyymmdd(date(2025, 12, 31)) < yyyymmdd(date(2026, 1, 1))


def test_payload_indexes_are_the_eleven_of_the_amb08_register() -> None:
    register = (
        REPO_ROOT
        / "docs/architecture-proposals/AMB-08-QDRANT-RECONCILIATION/CURRENT_DECISION_REGISTER.md"
    ).read_text(encoding="utf-8")
    section = register.split("## 3. D10", 1)[1].split("\n## 4.", 1)[0]
    rows = re.findall(r"^\| (\d+) \| `(\w+)` \| ([^|]+) \|", section, re.MULTILINE)
    assert [int(number) for number, _, _ in rows] == list(range(1, 12))
    assert [spec.field for spec in PAYLOAD_INDEXES_V1] == [field for _, field, _ in rows]
    kinds = {spec.field: spec.kind for spec in PAYLOAD_INDEXES_V1}
    for _, field, description in rows:
        expected = (
            "text_bm25" if "Full-text" in description else description.strip().split()[0].strip("`")
        )
        assert kinds[field] == expected, field
    # Every indexed field is a payload key; the register forbids indexing these without a consumer.
    assert set(kinds) <= set(PayloadV1.model_fields)
    assert not {
        "chunk_id",
        "filing_id",
        "ciks",
        "form",
        "chunker_id",
        "normalized_artifact_id",
    } & set(kinds)


def test_vector_store_port_models() -> None:
    payload = PayloadV1(**payload_kwargs())
    point = PointRecord(point_id=U3, vector=[0.1, 0.2, 0.3], payload=payload)
    assert point.point_id == payload.chunk_id  # AMB-08 D04
    with pytest.raises(ValidationError, match="point_id must equal"):
        PointRecord(point_id=U1, vector=[0.1], payload=payload)
    with pytest.raises(ValidationError):
        PointRecord(point_id=U3, vector=[], payload=payload)
    hit = ScoredPoint(point_id=U3, score=0.73, payload=payload.to_qdrant_payload())
    assert hit.payload == payload
    assert UpsertResult(upserted=1).upserted == 1
    assert LexicalQuery(text="feedstock").text == "feedstock"
    with pytest.raises(ValidationError):
        LexicalQuery(text="")

    spec = CollectionSpec(collection="cii_prod_c2_v1_e1", dense_size=384)
    assert spec.dense_vector_name == DENSE_VECTOR_NAME == "dense"
    assert spec.distance is VectorDistance.cosine
    assert spec.lexical_mode is LexicalMode.qdrant_fulltext_bm25
    assert spec.payload_indexes == list(PAYLOAD_INDEXES_V1)
    assert spec.payload_indexes is not CollectionSpec(collection="c", dense_size=1).payload_indexes
    with pytest.raises(ValidationError):
        CollectionSpec(collection="c", dense_size=0)


# --- indexing ----------------------------------------------------------------------------------


def _manifest(**overrides: Any) -> IndexManifestRecord:
    values: dict[str, Any] = {
        "index_id": "c2_v1_e1",
        "qdrant_collection": "cii_prod_c2_v1_e1",
        "purpose": "serving",
        "chunker_id": "c2_section_recursive_v1",
        "corpus_manifest_id": U1,
        "embedding_model_id": "BAAI/bge-small-en-v1.5",
        "embedding_dim": 384,
        "embedding_canary_hash": SHA,
        "distance": "cosine",
        "lexical_mode": "qdrant_fulltext_bm25",
        "lexical_config": {"tokenizer": "word", "lowercase": True, "stemmer": "snowball_english"},
        "payload_schema_version": "payload.v1",
        "qdrant_server_version": "1.20.0",
        "status": "ready",
        "is_serving_active": True,
        "point_count": 12000,
        "corpus_documents_total": 540,
        "corpus_documents_ready": 540,
        "coverage_measured_at": NOW,
        "created_at": NOW,
        "ready_at": NOW,
        "retired_at": None,
    }
    values.update(overrides)
    return IndexManifestRecord(**values)


def test_index_manifest_record_mirrors_the_ddl_checks() -> None:
    assert _manifest().is_serving_active
    _manifest(status="building", is_serving_active=False, corpus_documents_ready=None)
    for overrides in (
        {"status": "building"},  # active but not ready
        {"purpose": "experiment"},  # active but not a serving index
        {"corpus_documents_ready": 541},  # more ready than total
        {"corpus_documents_ready": -1},
        {"corpus_documents_total": None},  # ready without a total
        {"embedding_dim": 0},
        {"index_id": "C2-V1"},
        {"distance": "manhattan"},
    ):
        with pytest.raises(ValidationError):
            _manifest(**overrides)


def test_index_spec_scope_and_summaries() -> None:
    spec = IndexSpec(
        index_id="c2_v1_e1",
        purpose="serving",
        chunker_id="c2_section_recursive_v1",
        embedding_model_id="BAAI/bge-small-en-v1.5",
        embedding_dim=384,
        embedding_canary_hash=SHA,
        lexical_config={},
    )
    assert spec.distance is VectorDistance.cosine and spec.payload_schema_version == "payload.v1"
    assert spec.lexical_mode is LexicalMode.qdrant_fulltext_bm25 and spec.corpus_manifest_id is None
    with pytest.raises(ValidationError):
        IndexSpec(**{**spec.model_dump(), "embedding_dim": 0})
    assert IndexScope().filing_ids == []
    summary = IndexBuildSummary(
        index_id="c2_v1_e1", filings=2, chunks_total=10, upserted=9, failed=1, pending=0
    )
    assert summary.failed == 1
    verification = IndexVerification(
        index_id="c2_v1_e1",
        point_count=10,
        expected_point_count=10,
        sampled_points=10,
        payload_mismatches=0,
        text_hash_mismatches=0,
        readiness={
            "corpus_manifest_id": U1,
            "index_id": "c2_v1_e1",
            "verified_documents": 540,
            "retrieval_ready_documents": 539,
            "not_ready": [U2],
            "measured_at": NOW,
        },
        ok=False,
        verified_at=NOW,
    )
    assert verification.readiness is not None and verification.readiness.not_ready == [U2]


# --- evaluation --------------------------------------------------------------------------------


def _run_spec(**overrides: Any) -> EvalRunSpec:
    values: dict[str, Any] = {
        "name": "retrieval-dev-1",
        "protocol": "retrieval_experiment",
        "case_selection": "dev",
        "binding_version": "b1",
        "gold_version": "g1",
        "corpus_manifest_id": U1,
        "index_id": "c2_expv1_e1",
        "chunker_id": "c2_section_recursive_v1",
        "retriever_mode": "hybrid",
        "prompt_strategy": None,
        "model_id": None,
        "decoding_config": {},
    }
    values.update(overrides)
    return EvalRunSpec(**values)


def test_dev_runs_may_omit_the_freeze() -> None:
    spec = _run_spec()
    assert spec.freeze_id is None and spec.case_ids is None
    assert spec.case_selection is CaseSelection.dev
    assert _run_spec(freeze_id=U2).freeze_id == U2  # a dev run under a freeze is allowed


@pytest.mark.parametrize("selection", ["heldout", "all"])
def test_heldout_and_all_selections_need_a_freeze(selection: str) -> None:
    assert _run_spec(case_selection=selection, freeze_id=U2).freeze_id == U2
    with pytest.raises(ValidationError, match="need freeze_id"):
        _run_spec(case_selection=selection)


def test_case_ids_are_set_if_and_only_if_the_selection_is_custom() -> None:
    custom = _run_spec(case_selection="custom", case_ids=["CII-US-001", "CII-US-021"])
    # Whether a custom list contains a held-out case is known only to the database guard.
    assert custom.freeze_id is None and custom.case_ids == ["CII-US-001", "CII-US-021"]
    with pytest.raises(ValidationError, match="if and only if"):
        _run_spec(case_selection="custom")
    with pytest.raises(ValidationError, match="at least one case"):
        _run_spec(case_selection="custom", case_ids=[])
    with pytest.raises(ValidationError, match="if and only if"):
        _run_spec(case_selection="dev", case_ids=["CII-US-001"])


def test_freeze_spec_and_record() -> None:
    spec = FreezeSpec(
        freeze_kind="retrieval",
        name="retrieval-v1",
        dataset_version="1.0.0",
        errata_version="1.0.1",
        binding_version="b1",
        gold_version="g1",
        frozen_config={"chunker_id": "c2_section_recursive_v1", "final_k": 8, "weights": [0.5, 0.5],
                       "lexical": {"k": 1.2, "b": 0.75}},
        selection_report_artifact_id=None,
        dev_run_ids=[U1],
        frozen_by="cli:owner",
    )  # fmt: skip
    assert spec.parent_freeze_id is None and spec.supersedes_freeze_id is None
    record = EvaluationFreezeRecord(
        **spec.model_dump(),
        freeze_id=U2,
        config_hash=SHA,
        git_commit="a" * 40,
        frozen_at=NOW,
        case_set_digest=SHA,
        binding_set_digest=SHA,
        gold_set_digest=SHA,
    )
    assert isinstance(record, FreezeSpec) and record.frozen_config == spec.frozen_config
    with pytest.raises(ValidationError):
        FreezeSpec(**{**spec.model_dump(), "frozen_config": {"nested": {"too": {"deep": 1}}}})
    with pytest.raises(ValidationError):
        FreezeSpec(**{**spec.model_dump(), "freeze_kind": "corpus"})
    summary = EvalRunSummary(
        eval_run_id=U1,
        name="retrieval-dev-1",
        protocol="retrieval_experiment",
        case_selection="dev",
        case_ids=["CII-US-001"],
        freeze_id=None,
        status="succeeded",
        config_hash=SHA,
        git_commit="a" * 40,
        started_at=NOW,
        finished_at=NOW,
        summary_metrics={"recall@5": 0.75, "by_category": {"company_facts": 0.8}},
        results_artifact_id=None,
    )
    assert summary.status == "succeeded"
    with pytest.raises(ValidationError):
        EvalRunSummary(**{**summary.model_dump(), "case_ids": []})  # DDL: cardinality >= 1
