"""Field-level traceability of the contract models to the sealed architecture package.

* Every data class written in the code blocks of F (§2.2, §2.3, §3, §4, §6) and I (§3) exists in
  ``cii.contracts`` with exactly the same field names in the same order.
* Models that are rows of a table use the DDL column names.
* Conventions §4/§5: no naive ``datetime`` in any contract, no binary float in financial data.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import BaseModel

import cii.contracts
from tests.unit.contracts.spec_readers import (
    contract_models,
    resolved_fields,
    spec_model_fields,
    sql_columns,
)

CONTRACTS_DIR = Path(cii.contracts.__file__).parent

F_SPEC = spec_model_fields("F_MODULES_AND_CONTRACTS.md")
I_SPEC = spec_model_fields("I_LANGGRAPH_WORKFLOW.md")


def test_the_spec_readers_found_the_code_blocks() -> None:
    # Guards the two tests below against a reader that silently finds nothing.
    assert len(F_SPEC) == 81
    assert len(I_SPEC) == 11
    assert F_SPEC["FilingRef"][1][:3] == ["filing_id", "accession_number", "form"]
    assert I_SPEC["AgentState"][1][0] == "query_run_id"
    assert I_SPEC["AgentState"][1][-1] == "errors"
    assert resolved_fields(F_SPEC, "EvaluationFreezeRecord")[0] == "freeze_kind"  # inherited


# Fields added beyond F by a documented, additive contract change (F §7 minor bump). Each entry
# names the contract version that added it; anything else that differs from F fails the test.
DOCUMENTED_EXTENSIONS: dict[str, list[str]] = {
    "CalculationTrace": ["reasons"],  # 2.2.0: reason codes of a result without a value
    "CalculationResult": ["reasons"],  # 2.2.0: same, mirrored from the trace
    "CitationValidation": ["support"],  # 2026-12-02: V8 score per citing sentence (status unchanged, H §8.2)
}


@pytest.mark.parametrize("name", sorted(F_SPEC))
def test_f_models_have_exactly_the_specified_fields(name: str) -> None:
    models = contract_models()
    assert name in models, f"F defines {name} but cii.contracts does not"
    expected = resolved_fields(F_SPEC, name) + DOCUMENTED_EXTENSIONS.get(name, [])
    assert list(models[name].model_fields) == expected


@pytest.mark.parametrize("name", sorted(I_SPEC))
def test_i_models_have_exactly_the_specified_fields(name: str) -> None:
    models = contract_models()
    assert name in models, f"I §3 defines {name} but cii.contracts does not"
    assert list(models[name].model_fields) == resolved_fields(I_SPEC, name)


# Models that F references without defining them. Each must exist (the report lists the source
# that justified its fields).
REFERENCED_NOT_DEFINED = [
    "RuleTraceEntry", "IssuerMention", "DiscoverySource", "DiscoveryRunSummary", "IssuerSnapshot",
    "ManualDecisionCommand", "ReviewImportSummary", "AvailabilityScope",
    "AvailabilityBatchSummary", "ProcessingVersions", "FilingQuery", "FilingUpsertSummary",
    "ArtifactVerification", "FilingLineage", "CorpusSelectionRules", "CorpusManifestRecord",
    "IngestOutcome", "ChunkSetSummary", "ConceptProjection", "ConceptGroups", "FiscalPeriodRef",
    "FactQuery", "FactLoadSummary", "ResolvedPeriod", "MetricDefinition", "IndexSpec",
    "IndexManifestRecord", "IndexScope", "IndexBuildSummary", "IndexVerification",
    "CollectionSpec", "PointRecord", "UpsertResult", "ScoredPoint", "LexicalQuery", "JobSpec",
    "JobRef", "LeasedJob", "JobOutcome", "JobStatusView", "UsageSummary", "PreflightReport",
    "ResearchRequest", "InputCheck", "PolicyContext", "OutputContext", "OutputCheck",
    "CapabilityFlags", "IssuerFreshness", "RefusalInfo", "QueryFilters", "SessionState",
    "CatalogueSearch", "Page", "IssuerProfile", "DraftSentence", "CandidateCitation",
    "EvalRunSummary", "SubmissionsDoc", "SubmissionsPage", "CompanyFactsDoc",
    "CompanyConceptDoc", "FilingDirectoryIndex", "PayloadV1", "DenseUnit", "DenseUnitPlan",
    "CatalogueLookupArgs", "CatalogueLookupResult", "FilingLookupArgs", "FilingLookupResult",
    "FactLookupArgs", "CitationValidationArgs",
]  # fmt: skip


@pytest.mark.parametrize("name", REFERENCED_NOT_DEFINED)
def test_models_referenced_by_f_exist(name: str) -> None:
    assert name in contract_models()
    assert name not in F_SPEC and name not in I_SPEC  # otherwise it belongs to the tests above


# --- DDL column names --------------------------------------------------------------------------

EXACT_ROWS = [
    ("IndexManifestRecord", "index_manifest"),
    ("CorpusManifestRecord", "corpus_manifest"),
]

SAME_COLUMN_SET = [
    ("EvaluationFreezeRecord", "evaluation_freeze"),
    ("PreflightReport", "integration_preflight_run"),
]

# (model, table, fields that are deliberately not columns of that table)
COLUMN_SUBSETS: list[tuple[str, str, set[str]]] = [
    ("HeaderFiler", "filing_header_filer", set()),
    ("StorageLocation", "storage_location", set()),
    ("FinancialFact", "financial_fact", set()),
    ("DocumentSection", "document_section", set()),
    ("Chunk", "document_chunk", set()),
    ("JobSpec", "ingestion_job", set()),
    ("LeasedJob", "ingestion_job", set()),
    ("JobStatusView", "ingestion_job", set()),
    ("SessionState", "chat_session", set()),
    ("EvalRunSpec", "evaluation_run", set()),
    ("EvalRunSummary", "evaluation_run", set()),
    ("FilingIssuerLink", "filing_issuer", set()),
    # F keeps the excerpt on the record; the table stores it inside representation_evidence.
    ("LateFilingNoticeRecord", "late_filing_notice", {"excerpt"}),
    # dry_run is a parameter of run_discovery, not a column.
    ("DiscoveryRunSummary", "discovery_run", {"dry_run"}),
    # http/producer are the grouped provenance columns; primary_location is the joined location.
    ("SourceArtifact", "source_artifact", {"http", "producer", "primary_location"}),
    ("EligibilityDecision", "issuer_eligibility_decision", set()),
    ("NameAlias", "issuer_alias", set()),
    ("TickerObservation", "issuer_ticker_observation", set()),
    ("SicObservation", "issuer_sic_observation", set()),
]


@pytest.mark.parametrize(("model", "table"), EXACT_ROWS)
def test_row_models_mirror_their_table_column_for_column(model: str, table: str) -> None:
    assert list(contract_models()[model].model_fields) == sql_columns(table)


@pytest.mark.parametrize(("model", "table"), SAME_COLUMN_SET)
def test_row_models_have_exactly_the_columns_of_their_table(model: str, table: str) -> None:
    assert set(contract_models()[model].model_fields) == set(sql_columns(table))


@pytest.mark.parametrize(("model", "table", "not_columns"), COLUMN_SUBSETS)
def test_row_model_fields_are_column_names(model: str, table: str, not_columns: set[str]) -> None:
    fields = set(contract_models()[model].model_fields)
    assert not_columns <= fields
    assert fields - not_columns <= set(sql_columns(table))


def test_stage_status_set_fields_are_the_filing_stage_columns() -> None:
    fields = list(contract_models()["StageStatusSet"].model_fields)
    assert fields == ["fetch", "parse", "validate", "index"]
    assert {f"{field}_status" for field in fields} <= set(sql_columns("filing"))


def test_http_and_producer_provenance_are_the_source_artifact_columns() -> None:
    columns = set(sql_columns("source_artifact"))
    assert set(contract_models()["ProducerProvenance"].model_fields) <= columns
    http = set(contract_models()["HttpProvenance"].model_fields)
    assert {"sec_source_url", "retrieved_at", "http_status"} <= http & columns
    assert {f"http_{name}" for name in http - columns} <= columns  # etag, last_modified, ...


# --- conventions §4 and §5 ---------------------------------------------------------------------


def _annotation_names(path: Path) -> list[tuple[str, str, set[str]]]:
    """``(class, field, names used in the annotation)`` for every annotated class attribute."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                names = {n.id for n in ast.walk(item.annotation) if isinstance(n, ast.Name)}
                found.append((node.name, item.target.id, names))
    return found


def test_no_contract_field_is_a_naive_datetime() -> None:
    # Conventions §4: timestamps are timezone-aware; the contracts use pydantic.AwareDatetime.
    for path in sorted(CONTRACTS_DIR.glob("*.py")):
        for class_name, field, names in _annotation_names(path):
            assert "datetime" not in names, f"{path.name}: {class_name}.{field} is a naive datetime"


@pytest.mark.parametrize("module", ["facts.py", "calc.py", "availability.py", "issuer.py"])
def test_financial_and_catalogue_numbers_are_never_binary_floats(module: str) -> None:
    # Conventions §5: Decimal only. (Retrieval scores and capability measurements are floats.)
    for class_name, field, names in _annotation_names(CONTRACTS_DIR / module):
        assert "float" not in names, f"{module}: {class_name}.{field} uses float"


def test_every_model_is_a_pydantic_model_with_a_unique_name() -> None:
    models = contract_models()  # asserts uniqueness of class names across modules
    assert all(issubclass(model, BaseModel) for model in models.values())
    assert len(models) > 200
