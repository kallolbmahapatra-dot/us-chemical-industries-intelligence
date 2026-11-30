"""The trace schema as an allowlist (L §7.1; ``specs/trace_schema.v1.0.yaml``; OBS-U-03)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cii.observability.api import ContentPolicy, GenerationRecord, TraceAttributes
from cii.observability.redaction import DefaultRedactor
from cii.observability.schema import (
    DEFAULT_TRACE_SCHEMA,
    LIMIT_KEYS,
    TraceSchema,
    TraceSchemaError,
    load_trace_schema,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNTIME_SCHEMA = REPO_ROOT / "config" / "trace_schema.v1.0.yaml"
SEALED_SCHEMA = REPO_ROOT / "architecture-design" / "v0.9.3" / "specs" / "trace_schema.v1.0.yaml"


@pytest.mark.parametrize("path", [RUNTIME_SCHEMA, SEALED_SCHEMA], ids=["config", "sealed-spec"])
def test_the_embedded_schema_is_exactly_the_schema_file(path: Path) -> None:
    assert load_trace_schema(path) == DEFAULT_TRACE_SCHEMA
    assert load_trace_schema(str(path)).model_dump() == DEFAULT_TRACE_SCHEMA.model_dump()


def test_the_schema_file_has_no_key_the_model_does_not_know() -> None:
    document = yaml.safe_load(RUNTIME_SCHEMA.read_text(encoding="utf-8"))
    assert set(document) == set(TraceSchema.model_fields)


def test_content_policies_and_limits_match_the_schema() -> None:
    assert {policy.value for policy in ContentPolicy} == set(
        DEFAULT_TRACE_SCHEMA.content_policy_levels
    )
    assert DEFAULT_TRACE_SCHEMA.limits_chars == {
        "query": 500,
        "answer_excerpt": 1000,
        "tool_free_text_arg": 300,
        "evidence_text_per_item": 600,
        "generation_output": 2000,
    }
    assert set(LIMIT_KEYS) == set(DEFAULT_TRACE_SCHEMA.limits_chars)
    assert DEFAULT_TRACE_SCHEMA.limit("query") == 500


def test_exact_names_and_wildcards_resolve_to_their_allowlists() -> None:
    schema = DEFAULT_TRACE_SCHEMA
    assert schema.span_attributes("node.planner") == {
        "step_no", "status", "duration_ms", "plan_source", "intent", "steps", "validation_errors",
    }  # fmt: skip
    assert schema.span_attributes("tool.hybrid_retrieve") == {
        "call_id", "args_summary", "status", "error_code", "duration_ms", "result_summary",
    }  # fmt: skip
    assert schema.span_attributes("calc.gross_margin_fy") == {
        "calc_key", "metric_id", "status", "value", "unit", "warnings",
    }  # fmt: skip
    assert schema.span_attributes("retrieval.fusion") == {
        "rrf_k", "fused", "collapsed_duplicates", "final_ids",
    }  # fmt: skip
    assert "raw_reasoning_present" in (schema.generation_attributes("llm.synthesis") or set())
    assert schema.trace_attributes("cii.job") == {
        "job_type", "subject_type", "subject_key", "status", "attempts", "duration_ms",
        "sec_requests", "error_code",
    }  # fmt: skip


@pytest.mark.parametrize("name", ["node.unknown", "tool", "tool.", "toolbox.x", "retrieval.hybrid", ""])
def test_unknown_span_names_have_no_allowlist(name: str) -> None:
    assert DEFAULT_TRACE_SCHEMA.span_attributes(name) is None


def test_unknown_trace_and_generation_names_have_no_allowlist() -> None:
    assert DEFAULT_TRACE_SCHEMA.trace_attributes("cii.other") is None
    assert DEFAULT_TRACE_SCHEMA.generation_attributes("llm.") is None
    assert DEFAULT_TRACE_SCHEMA.generation_attributes("embedding.index") is None


def test_trace_attributes_model_covers_exactly_the_schema() -> None:
    schema = DEFAULT_TRACE_SCHEMA
    allowed = set().union(*(definition.attributes for definition in schema.traces.values()))
    inputs = set().union(*(definition.input for definition in schema.traces.values()))
    assert set(TraceAttributes.model_fields) == allowed | inputs


def test_generation_record_covers_every_generation_attribute() -> None:
    attributes = set(DEFAULT_TRACE_SCHEMA.generations["llm.*"].attributes)
    fields = set(GenerationRecord.model_fields)
    assert attributes <= fields
    assert fields - attributes == {"status", "error_code", "run_id", "messages", "output", "reasoning"}


def test_no_schema_attribute_is_mistaken_for_a_secret_name() -> None:
    """``calc_key``, ``subject_key`` and ``prompt_tokens`` must survive the mapping-key rule."""
    schema = DEFAULT_TRACE_SCHEMA
    names: set[str] = set(schema.scores.names)
    for trace in schema.traces.values():
        names |= {*trace.attributes, *trace.input, *trace.output}
    for span_attributes in schema.spans.values():
        names |= set(span_attributes)
    for generation in schema.generations.values():
        names |= set(generation.attributes)
    redactor = DefaultRedactor()
    assert len(names) > 60
    for name in sorted(names):
        assert redactor.redact({name: "value"}) == {name: "value"}, name


def test_the_schema_is_immutable() -> None:
    with pytest.raises(ValueError):
        DEFAULT_TRACE_SCHEMA.version = "9.9.9"  # type: ignore[misc]


def _document() -> dict[str, object]:
    document = yaml.safe_load(RUNTIME_SCHEMA.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _write(tmp_path: Path, document: object) -> Path:
    path = tmp_path / "trace_schema.yaml"
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    return path


def test_a_schema_with_another_replacement_template_is_refused(tmp_path: Path) -> None:
    document = _document()
    document["redaction"]["replacement"] = "***"  # type: ignore[index]
    with pytest.raises(TraceSchemaError, match="replacement"):
        load_trace_schema(_write(tmp_path, document))


def test_a_schema_with_unknown_policy_levels_or_missing_limits_is_refused(tmp_path: Path) -> None:
    document = _document()
    document["content_policy_levels"]["everything"] = "all texts"  # type: ignore[index]
    with pytest.raises(TraceSchemaError, match="content_policy_levels"):
        load_trace_schema(_write(tmp_path, document))
    document = _document()
    del document["limits_chars"]["query"]  # type: ignore[attr-defined]
    with pytest.raises(TraceSchemaError, match="limits_chars"):
        load_trace_schema(_write(tmp_path, document))


def test_unknown_keys_and_non_schema_documents_are_refused(tmp_path: Path) -> None:
    document = _document()
    document["exporters"] = ["somewhere"]
    with pytest.raises(TraceSchemaError):
        load_trace_schema(_write(tmp_path, document))
    with pytest.raises(TraceSchemaError):
        load_trace_schema(_write(tmp_path, ["not", "a", "mapping"]))
    broken = tmp_path / "broken.yaml"
    broken.write_text("version: [unterminated", encoding="utf-8")
    with pytest.raises(TraceSchemaError):
        load_trace_schema(broken)


def test_yaml_object_tags_are_not_executed(tmp_path: Path) -> None:
    hostile = tmp_path / "hostile.yaml"
    hostile.write_text("version: !!python/object/apply:os.getcwd []\n", encoding="utf-8")
    with pytest.raises(TraceSchemaError):
        load_trace_schema(hostile)


def test_an_oversized_schema_file_is_refused_before_parsing(tmp_path: Path) -> None:
    big = tmp_path / "big.yaml"
    big.write_text("# padding\n" * 30_000, encoding="utf-8")
    with pytest.raises(TraceSchemaError, match="larger"):
        load_trace_schema(big)
