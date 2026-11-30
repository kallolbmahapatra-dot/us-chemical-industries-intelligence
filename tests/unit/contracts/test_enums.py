"""PKG-V-01-style traceability: implemented enums equal the normative value sets.

The sealed architecture files are only read here, never modified. Three independent sources are
compared with ``cii.contracts.enums``: the enumeration tables of conventions §3, the CHECK
constraints of the DDL (``architecture-design/v0.9.3/sql``), and the ``Literal`` types that
F writes in the models.
"""

from __future__ import annotations

import inspect
import keyword
import re
from enum import StrEnum
from typing import Any, Literal, get_args, get_origin

import pytest
from pydantic import BaseModel

from cii.contracts import enums
from cii.contracts.agent import AgentState, PlanStep, ResearchRequest, TimeScope
from cii.contracts.availability import (
    AvailabilityResult,
    ExpectedCoverage,
    LateFilingNoticeRecord,
    LateNoticeAssessment,
)
from cii.contracts.enums import (
    ErrorCode,
    LexicalMode,
    ModelCallPurpose,
    StorageCodec,
    VectorDistance,
)
from cii.contracts.facts import PeriodSpec
from cii.contracts.filing import ArchiveCandidate, ArchiveProbe, StorageLocation
from cii.contracts.issuer import NameAlias, SicObservation, TickerObservation
from cii.contracts.retrieval import RetrievalRequest
from tests.helpers import ARCHITECTURE
from tests.unit.contracts.spec_readers import (
    conventions_enum_names,
    conventions_row_tokens,
    sql_check_values,
)

CONVENTIONS = (ARCHITECTURE / "00_CONVENTIONS_AND_GLOSSARY.md").read_text(encoding="utf-8")

ALL_ENUMS: dict[str, type[StrEnum]] = {
    name: obj
    for name, obj in vars(enums).items()
    if inspect.isclass(obj) and issubclass(obj, StrEnum) and obj is not StrEnum
}

# Enumerations that are deliberately not rows of conventions §3 (see the enums module docstring).
NOT_IN_CONVENTIONS_TABLES = {
    "DocStatus",  # AMB-08 D01
    "DenseUnitReason",  # proposed, ADR-0017 D-02
    "WarningCode",  # §3.6a is a paragraph, tested below
    "ErrorCode",  # §3.7 is a table by domain, tested below
    "SecHost",  # share one row "SecHost / HttpMethod", tested below
    "HttpMethod",
}

# Back-quoted tokens in a values cell that are prose, not values: references to other names,
# superseded 0.9.2 values, and reserved values. Pinned so that a change to the row is noticed.
PROSE_TOKENS: dict[str, set[str]] = {
    "NtRepresentationStatus": {
        "nt_part2@3.0.0",
        "all_checked",
        "partial_checked",
        "none_checked",
        "manual_all_checked",
        "manual_not_all_checked",
    },
    "RepresentationEvidenceStatus": {"late_filing_notice.representation_detail[].status"},
    "EvidenceCompleteness": {
        "evidence_gaps",
        "period_of_report_unknown",
        "notice_with_unknown_period_in_notice_window",
        "representation_not_assessed",
        "part2_evidence_undetermined",
        "single_box_requires_review",
        "conflicting_representation_evidence",
    },
    "LateNoticeOutcome": {"LateNoticeReason"},
    "CalendarCoverage": {"specs/edgar_business_calendar.v1.0.yaml"},
    "ArchiveCandidateSource": {"archive_candidates@2.0.0"},
    "ArtifactType": {"discovery_run.source_metadata"},
    "PeriodBasis": {"TTM"},  # reserved, not implemented in MVP
    "RunStatus": {"PolicyDecision.clarify", "query_run.status", "running"},
}

# The only members whose name differs from their value (enums module docstring).
NAME_EXCEPTIONS = {
    ("FormFamily", "form_10k"): "10-K",
    ("FormFamily", "form_10q"): "10-Q",
    ("FormFamily", "form_8k"): "8-K",
    ("FormFamily", "form_20f"): "20-F",
    ("FormFamily", "form_40f"): "40-F",
    ("FormFamily", "form_6k"): "6-K",
    ("ConsistencyStatus", "passed"): "pass",
    ("CriticVerdict", "passed"): "pass",
    ("JobSubjectType", "global_"): "global",
    ("SecHost", "www_sec_gov"): "www.sec.gov",
    ("SecHost", "data_sec_gov"): "data.sec.gov",
}


def _values(enum_cls: type[StrEnum]) -> set[str]:
    return {member.value for member in enum_cls}


def _conventions_values(enum_name: str) -> set[str]:
    return set(conventions_row_tokens(enum_name))


def _sql_check_values(sql_file: str, table: str, column: str) -> set[str]:
    sql = (ARCHITECTURE / "sql" / sql_file).read_text(encoding="utf-8")
    block = sql.split(f"CREATE TABLE cii.{table} (", 1)[1].split(";", 1)[0]
    match = re.search(rf"{column}\s+text NOT NULL CHECK \({column} IN \(([^)]*)\)\)", block, re.DOTALL)
    assert match, f"CHECK for {table}.{column} not found in {sql_file}"
    return set(re.findall(r"'([^']+)'", match.group(1)))


@pytest.mark.parametrize(
    "enum_cls", [ModelCallPurpose, StorageCodec, LexicalMode, VectorDistance]
)
def test_enum_values_equal_conventions(enum_cls: type[StrEnum]) -> None:
    assert {member.value for member in enum_cls} == _conventions_values(enum_cls.__name__)


def test_model_call_purpose_equals_usage_ledger_check() -> None:
    assert {m.value for m in ModelCallPurpose} == _sql_check_values(
        "0002_platform.sql", "model_usage_ledger", "purpose"
    )


def test_storage_codec_equals_storage_location_check() -> None:
    assert {m.value for m in StorageCodec} == _sql_check_values(
        "0004_registry.sql", "storage_location", "codec"
    )


def test_error_codes_equal_conventions_section_3_7() -> None:
    section = CONVENTIONS.split("### 3.7 Error codes", 1)[1].split("\n## 4.", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ") and "---" not in line]
    documented: set[str] = set()
    for row in rows[1:]:  # skip the header row
        codes_cell = row.split("|")[2]
        documented |= {
            token
            for token in re.findall(r"`([A-Z][A-Z0-9_]+)`", codes_cell)
            if not re.fullmatch(r"CIE0\d", token)
        }
    assert {code.value for code in ErrorCode} == documented
    assert all(code.name == code.value for code in ErrorCode)


# --- conventions §3.1-§3.6b: every table row ---------------------------------------------------


def test_every_conventions_enumeration_is_defined_except_environment() -> None:
    documented = set(conventions_enum_names())
    assert documented - set(ALL_ENUMS) == {"Environment"}  # open owner item, deliberately absent
    assert set(ALL_ENUMS) - documented == NOT_IN_CONVENTIONS_TABLES
    assert not hasattr(enums, "Environment")


@pytest.mark.parametrize("enum_name", sorted(set(ALL_ENUMS) - NOT_IN_CONVENTIONS_TABLES))
def test_enum_values_equal_the_conventions_row(enum_name: str) -> None:
    tokens = _conventions_values(enum_name)
    prose = PROSE_TOKENS.get(enum_name, set())
    assert prose <= tokens, "the pinned prose tokens no longer appear in the row"
    assert _values(ALL_ENUMS[enum_name]) == tokens - prose


def test_warning_codes_equal_conventions_section_3_6a() -> None:
    paragraph = CONVENTIONS.split("### 3.6a Data warnings", 1)[1].split("### 3.6b", 1)[0]
    documented = set(re.findall(r"`([A-Z][A-Z0-9_]+)`", paragraph)) - {"WarningCode"}
    assert _values(enums.WarningCode) == documented
    assert len(documented) == 20


def test_sec_host_and_http_method_equal_their_shared_conventions_row() -> None:
    row = next(line for line in CONVENTIONS.splitlines() if line.startswith("| `SecHost` /"))
    hosts, methods = (set(re.findall(r"`([^`]+)`", part)) for part in row.split("|")[2].split("/"))
    assert _values(enums.SecHost) == hosts == {"www.sec.gov", "data.sec.gov"}
    assert _values(enums.HttpMethod) == methods == {"GET", "HEAD"}


def test_enumerations_that_are_not_in_conventions_are_pinned() -> None:
    assert [m.value for m in enums.DocStatus] == ["active", "withdrawn", "superseded"]  # AMB-08 D01
    assert [m.value for m in enums.DenseUnitReason] == [
        "ok",
        "token_budget_not_approved",
        "tokenizer_unavailable",
        "over_limit_no_safe_split",
        "over_limit_table_row",
        "empty_input",
    ]


# --- DDL CHECK constraints ---------------------------------------------------------------------

DDL_CHECKS: list[tuple[str, str, type[StrEnum]]] = [
    ("ingestion_job", "job_type", enums.JobType),
    ("ingestion_job", "subject_type", enums.JobSubjectType),
    ("ingestion_job", "status", enums.JobStatus),
    ("ingestion_event", "stage", enums.EventStage),
    ("ingestion_event", "event_type", enums.EventType),
    ("sec_request_log", "method", enums.HttpMethod),
    ("sec_request_log", "host", enums.SecHost),
    ("sec_request_log", "purpose", enums.SecRequestPurpose),
    ("sec_request_log", "outcome", enums.SecRequestOutcome),
    ("integration_preflight_run", "status", enums.PreflightStatus),
    ("model_usage_ledger", "endpoint", enums.ModelEndpoint),
    ("model_usage_ledger", "purpose", enums.ModelCallPurpose),
    ("model_usage_ledger", "status", enums.ModelCallStatus),
    ("discovery_run", "source_kind", enums.DiscoverySourceKind),
    ("discovery_run", "status", enums.RunLifecycleStatus),
    ("issuer", "sec_reporting_status", enums.SecReportingStatus),
    ("issuer", "exchange_listing_status", enums.ExchangeListingStatus),
    ("issuer", "classification", enums.IndustryClassification),
    ("issuer", "business_category", enums.BusinessCategory),
    ("issuer", "discovery_presence", enums.DiscoveryPresence),
    ("issuer_alias", "alias_type", enums.AliasType),
    ("issuer_eligibility_decision", "classification", enums.IndustryClassification),
    ("issuer_eligibility_decision", "business_category", enums.BusinessCategory),
    ("issuer_eligibility_decision", "decision_basis", enums.DecisionBasis),
    ("issuer_relationship", "relationship_type", enums.RelationshipType),
    ("issuer_relationship", "basis", enums.RelationshipBasis),
    ("issuer_relationship", "status", enums.RelationshipStatus),
    ("filing", "form_family", enums.FormFamily),
    ("filing", "archive_cik_status", enums.ArchiveCikStatus),
    ("filing", "sec_presence", enums.SecPresence),
    ("filing", "amends_link_basis", enums.AmendsLinkBasis),
    ("filing", "fetch_status", enums.StageStatus),
    ("filing", "parse_status", enums.StageStatus),
    ("filing", "validate_status", enums.StageStatus),
    ("filing", "index_status", enums.StageStatus),
    ("filing", "last_successful_stage", enums.LastSuccessfulStage),
    ("filing_issuer", "evidence", enums.FilingIssuerEvidence),
    ("source_artifact", "artifact_class", enums.ArtifactClass),
    ("source_artifact", "artifact_type", enums.ArtifactType),
    ("source_artifact", "status", enums.ArtifactStatus),
    ("storage_location", "provider", enums.StorageProvider),
    ("storage_location", "codec", enums.StorageCodec),
    ("storage_location", "retention_class", enums.RetentionClass),
    ("storage_location", "status", enums.StorageLocationStatus),
    ("availability_run", "expected_coverage_status", enums.ExpectedCoverageStatus),
    ("availability_run", "primary_download_status", enums.DownloadTestStatus),
    ("availability_run", "companyfacts_status", enums.CompanyFactsStatus),
    ("availability_run", "period_consistency_status", enums.ConsistencyStatus),
    ("availability_run", "unit_consistency_status", enums.ConsistencyStatus),
    ("availability_run", "data_tier", enums.DataTier),
    ("availability_run", "published_tier", enums.PublishedTier),
    ("availability_run", "failure_reasons", enums.AvailabilityReason),
    ("availability_run", "run_status", enums.AvailabilityRunStatus),
    ("late_filing_notice", "representation_status", enums.NtRepresentationStatus),
    ("late_filing_notice", "part2_layout", enums.Part2Layout),
    ("chunker_config", "strategy", enums.ChunkStrategy),
    ("chunker_config", "status", enums.ChunkerStatus),
    ("document_section", "extraction_method", enums.SectionExtractionMethod),
    ("document_section", "extraction_confidence", enums.Confidence),
    ("document_section", "status", enums.DerivedRowStatus),
    ("document_chunk", "content_type", enums.ChunkContentType),
    ("document_chunk", "status", enums.DerivedRowStatus),
    ("financial_fact", "period_type", enums.PeriodType),
    ("financial_fact", "source_kind", enums.FactSourceKind),
    ("financial_fact", "status", enums.FactStatus),
    ("calculation_result", "period_basis", enums.PeriodBasis),
    ("calculation_result", "selection_policy", enums.FactSelectionPolicy),
    ("calculation_result", "status", enums.CalcStatus),
    ("corpus_manifest", "status", enums.CorpusStatus),
    ("corpus_document", "document_role", enums.CorpusDocumentRole),
    ("corpus_document", "exclusion_reason", enums.CorpusExclusionReason),
    ("index_manifest", "purpose", enums.IndexPurpose),
    ("index_manifest", "distance", enums.VectorDistance),
    ("index_manifest", "lexical_mode", enums.LexicalMode),
    ("index_manifest", "status", enums.IndexStatus),
    ("chunk_index_entry", "status", enums.ChunkIndexStatus),
    ("chat_session", "status", enums.ChatSessionStatus),
    ("query_run", "origin", enums.QueryOrigin),
    ("query_run", "policy_decision", enums.PolicyDecision),
    ("query_run", "intent", enums.Intent),
    ("query_run", "plan_source", enums.PlanSource),
    ("query_run", "prompt_strategy", enums.PromptStrategy),
    ("query_step", "node", enums.GraphNode),
    ("query_step", "status", enums.QueryStepStatus),
    ("answer_evidence", "evidence_kind", enums.EvidenceKind),
    ("answer_evidence", "validation_status", enums.CitationValidationStatus),
    ("evaluation_case", "category", enums.EvaluationCategory),
    ("evaluation_case", "expected_policy_outcome", enums.ExpectedPolicyOutcome),
    ("evaluation_case", "scoring_profile", enums.ScoringProfile),
    ("gold_annotation", "gold_type", enums.GoldType),
    ("gold_annotation", "status", enums.GoldStatus),
    ("evaluation_freeze", "freeze_kind", enums.EvaluationFreezeKind),
    ("evaluation_run", "protocol", enums.EvaluationProtocol),
    ("evaluation_run", "retriever_mode", enums.RetrieverMode),
    ("evaluation_run", "prompt_strategy", enums.PromptStrategy),
    ("evaluation_run", "case_selection", enums.CaseSelection),
    ("evaluation_run", "status", enums.RunLifecycleStatus),
]


@pytest.mark.parametrize(
    ("table", "column", "enum_cls"), DDL_CHECKS, ids=[f"{t}.{c}" for t, c, _ in DDL_CHECKS]
)
def test_enum_values_equal_the_ddl_check(table: str, column: str, enum_cls: type[StrEnum]) -> None:
    assert _values(enum_cls) == sql_check_values(table, column)


def test_run_status_is_the_query_run_status_check_minus_running() -> None:
    assert sql_check_values("query_run", "status") - {"running"} == _values(enums.RunStatus)
    assert "running" in sql_check_values("query_run", "status")


def test_observation_source_is_the_union_of_the_three_observation_tables() -> None:
    names = sql_check_values("issuer_alias", "source")
    tickers = sql_check_values("issuer_ticker_observation", "source")
    sic = sql_check_values("issuer_sic_observation", "source")
    assert names | tickers | sic == _values(enums.ObservationSource)
    assert names == {"submissions_api", "bulk_submissions_zip"}
    assert tickers == _literal_values(TickerObservation, "source")
    assert sic == _literal_values(SicObservation, "source")


def test_doc_status_is_not_a_ddl_value_set_but_the_payload_contract() -> None:
    # AMB-08 D01: the three values live in the Qdrant payload, not in a PostgreSQL column.
    assert _values(enums.DocStatus) == {"active", "withdrawn", "superseded"}


# --- Literal types written in F / I equal the enumerations they name ---------------------------


def _literal_values(model: type[BaseModel], field: str) -> set[Any]:
    def collect(annotation: Any) -> set[Any]:
        if get_origin(annotation) is Literal:
            return set(get_args(annotation))
        found: set[Any] = set()
        for arg in get_args(annotation):
            found |= collect(arg)
        return found

    values = collect(model.model_fields[field].annotation)
    assert values, f"{model.__name__}.{field} has no Literal values"
    return values


_NOTICE_PERIOD_BASIS = sql_check_values("late_filing_notice", "period_basis")

LITERAL_FIELDS: list[tuple[type[BaseModel], str, set[str]]] = [
    (NameAlias, "alias_type", _values(enums.AliasType)),
    (ArchiveProbe, "outcome", _values(enums.ArchiveProbeOutcome)),
    (ArchiveCandidate, "source", _values(enums.ArchiveCandidateSource)),
    (StorageLocation, "status", _values(enums.StorageLocationStatus)),
    (LateNoticeAssessment, "evidence_completeness", _values(enums.EvidenceCompleteness)),
    (ExpectedCoverage, "calendar_coverage", _values(enums.CalendarCoverage)),
    (AvailabilityResult, "run_status", _values(enums.AvailabilityRunStatus)),
    (PeriodSpec, "kind", _values(enums.PeriodSpecKind)),
    (TimeScope, "kind", _values(enums.PlanTimeScopeKind)),
    (RetrievalRequest, "mode", _values(enums.RetrieverMode)),
    (ResearchRequest, "origin", _values(enums.QueryOrigin)),
    (AgentState, "origin", _values(enums.QueryOrigin)),
    (PlanStep, "tool", _values(enums.ToolName) - {"validate_citations"}),  # critic-only tool
    (
        LateFilingNoticeRecord,
        "target_form_family",
        sql_check_values("late_filing_notice", "target_form_family"),
    ),
    (LateFilingNoticeRecord, "period_basis", _NOTICE_PERIOD_BASIS),
    (LateNoticeAssessment, "period_basis", _NOTICE_PERIOD_BASIS),
]


@pytest.mark.parametrize(
    ("model", "field", "expected"),
    LITERAL_FIELDS,
    ids=[f"{m.__name__}.{f}" for m, f, _ in LITERAL_FIELDS],
)
def test_literal_fields_equal_their_enumeration(
    model: type[BaseModel], field: str, expected: set[str]
) -> None:
    assert _literal_values(model, field) == expected


def test_agent_state_status_is_running_or_a_run_status() -> None:
    assert _literal_values(AgentState, "status") == {"running"}
    state_status = AgentState.model_fields["status"].annotation
    assert enums.RunStatus in get_args(state_status)


# --- member naming rule ------------------------------------------------------------------------


def test_member_names_equal_values_except_the_documented_exceptions() -> None:
    different = {
        (name, member.name): member.value
        for name, enum_cls in ALL_ENUMS.items()
        for member in enum_cls
        if member.name != member.value
    }
    assert different == NAME_EXCEPTIONS
    for (enum_name, member), value in NAME_EXCEPTIONS.items():
        assert not value.isidentifier() or keyword.iskeyword(value)
        assert ALL_ENUMS[enum_name](value).name == member  # lookup by value always works
    assert enums.__doc__ is not None
    for (enum_name, member), value in NAME_EXCEPTIONS.items():
        assert re.search(rf"``{enum_name}``\s+``{re.escape(value)}``\s+``{member}``", enums.__doc__)


def test_the_index_member_is_the_member_and_not_the_str_method() -> None:
    for enum_cls in (
        enums.PipelineStage,
        enums.LastSuccessfulStage,
        enums.JobSubjectType,
        enums.EventStage,
    ):
        member = enum_cls.index
        assert isinstance(member, enum_cls)
        assert member.value == "index"
        assert member == "index"
        assert enum_cls("index") is member


def test_values_are_unique_within_an_enumeration_and_all_is_complete() -> None:
    for enum_cls in ALL_ENUMS.values():
        assert len(_values(enum_cls)) == len(list(enum_cls))
    assert sorted(enums.__all__) == sorted(ALL_ENUMS)
    assert len(ALL_ENUMS) == 107


def test_sibling_agent_enums_keep_their_exact_members() -> None:
    # Verbatim from origin/feat/m8-agent-skeleton-json-extraction (eba60d1).
    assert [m.name for m in enums.Intent] == [
        "company_fact",
        "financial_metric",
        "comparison",
        "risk_regulatory",
        "industry_research",
        "catalogue_question",
        "help",
    ]
    assert [m.name for m in enums.RunStatus] == [
        "completed",
        "abstained",
        "refused",
        "needs_clarification",
        "failed",
        "timed_out",
        "budget_exhausted",
    ]
    assert [m.name for m in enums.ToolName][-1] == "validate_citations"
    assert [m.name for m in enums.GraphNode] == [
        "ingress",
        "policy_gate",
        "planner",
        "executor",
        "synthesizer",
        "critic",
        "finalize",
    ]
