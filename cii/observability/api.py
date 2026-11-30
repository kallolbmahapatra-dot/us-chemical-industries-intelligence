"""Public interface of ``cii.observability`` (F §2.9): ``Tracer`` and ``Redactor``.

F §2.9 names ``TraceAttributes``, ``TraceHandle``, ``SpanHandle`` and ``GenerationRecord`` without
defining them. They are defined here with the minimum the trace schema implies
(``specs/trace_schema.v1.0.yaml``): every field of ``TraceAttributes`` is an attribute of
``cii.query`` or ``cii.job`` (or the ``cii.query`` input), and every attribute field of
``GenerationRecord`` is an attribute of ``llm.*``. Three fields go beyond the schema and are
marked below: ``GenerationRecord.status`` and ``.error_code`` (the outcome of the model call) and
``GenerationRecord.reasoning`` (accepted so that it can be dropped, never stored).

The models carry text that has not been redacted yet. Their ``repr`` therefore omits every text
field, so that logging a record by accident cannot print a prompt or a completion.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from contextlib import AbstractContextManager
from enum import StrEnum
from types import TracebackType
from typing import Any, Literal, Protocol, Self, runtime_checkable
from uuid import UUID

from pydantic import Field, field_validator

from cii.contracts.base import ContractModel, JsonScalar
from cii.contracts.enums import ErrorCode

PROMPT_REF_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._\-]{0,127}@[A-Za-z0-9][A-Za-z0-9._\-]{0,63}#[0-9a-f]{64}"
)
_PURPOSE_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")

RecordKind = Literal["trace_start", "trace_end", "span", "generation", "event", "score"]


class ContentPolicy(StrEnum):
    """``content_policy_levels`` of the trace schema (L §7.1, ``CII_TRACE_CONTENT_POLICY``)."""

    ids_only = "ids_only"  # identifiers, codes, counts, timings; texts only as digest and length
    redacted_truncated = "redacted_truncated"  # plus redacted texts cut to the schema limits
    full_local = "full_local"  # full redacted texts; local sink, never in production


class TraceAttributes(ContractModel):
    """Attributes of one trace: the union of ``cii.query`` and ``cii.job`` in the trace schema.

    The tracer keeps only the attributes the schema lists for the trace being started and redacts
    every value. ``session_ref_hmac`` must be the HMAC of the browser token (K §7), never the
    token itself; the tracer cannot tell the two apart.
    """

    # cii.query
    env: str | None = None
    origin: str | None = None
    graph_version: str | None = None
    prompt_strategy: str | None = None
    model_id: str | None = None
    index_id: str | None = None
    chunker_id: str | None = None
    corpus_manifest_id: UUID | str | None = None
    eval_run_id: UUID | str | None = None
    case_id: str | None = None
    policy_decision: str | None = None
    intent: str | None = None
    plan_source: str | None = None
    status: str | None = None  # also cii.job
    step_count: int | None = Field(default=None, ge=0)
    repairs: int | None = Field(default=None, ge=0)
    tool_call_count: int | None = Field(default=None, ge=0)
    warning_codes: tuple[str, ...] = ()
    latency_ms: int | None = Field(default=None, ge=0)
    session_ref_hmac: str | None = None
    # cii.query input. Redacted again by the tracer and stored only as the content policy allows.
    query_text_redacted: str | None = Field(default=None, repr=False)
    # cii.job
    job_type: str | None = None
    subject_type: str | None = None
    subject_key: str | None = None
    attempts: int | None = Field(default=None, ge=0)
    duration_ms: int | None = Field(default=None, ge=0)
    sec_requests: int | None = Field(default=None, ge=0)
    error_code: ErrorCode | None = None


class GenerationMessage(ContractModel):
    """One prompt message of a model call. A ``system`` message is never copied into a trace."""

    role: str
    content: str = Field(repr=False)


class GenerationRecord(ContractModel):
    """One model call (``llm.<purpose>`` in the trace schema).

    Stored for every content policy: the attributes below. Stored only as the content policy
    allows: ``messages`` and ``output``. Never stored: ``reasoning`` and any ``<think>`` block
    inside ``messages`` or ``output``; they only set ``raw_reasoning_present``.
    """

    purpose: str  # ``ModelCallPurpose`` value; the generation is named ``llm.<purpose>``
    model_id: str
    prompt_ref: str | None = None  # ``{prompt_id}@{version}#{sha256}``
    max_tokens: int | None = Field(default=None, ge=1)
    temperature_sent: float | None = None
    json_mode_sent: bool | None = None
    finish_reason: str | None = None
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    tokens_estimated: bool
    latency_ms: int = Field(ge=0)
    raw_reasoning_present: bool = False
    status: str = "ok"  # beyond the schema: ``ModelCallStatus`` value
    error_code: ErrorCode | None = None  # beyond the schema
    run_id: UUID | None = None  # the run to attach to; default: the run bound to this context
    messages: tuple[GenerationMessage, ...] = Field(default=(), repr=False)
    output: str | None = Field(default=None, repr=False)
    reasoning: str | None = Field(default=None, repr=False)  # dropped by the tracer

    @field_validator("purpose")
    @classmethod
    def _purpose_is_an_identifier(cls, value: str) -> str:
        if not _PURPOSE_PATTERN.fullmatch(value):
            raise ValueError("purpose must be a lower-case identifier such as 'synthesis'")
        return value

    @field_validator("prompt_ref")
    @classmethod
    def _prompt_ref_has_the_schema_format(cls, value: str | None) -> str | None:
        if value is not None and not PROMPT_REF_PATTERN.fullmatch(value):
            raise ValueError("prompt_ref must have the form {prompt_id}@{version}#{sha256}")
        return value


class TraceRecord(ContractModel):
    """What a ``TraceSink`` receives: already filtered by the schema, redacted and JSON-safe."""

    kind: RecordKind
    name: str
    ts: str  # UTC, ISO-8601, millisecond precision
    schema_version: str
    content_policy: ContentPolicy
    run_id: str | None = None
    span_id: str | None = None
    parent_span_id: str | None = None
    duration_ms: int | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    dropped_attributes: tuple[str, ...] = ()  # names the schema does not allow for this record

    def to_json(self) -> str:
        """One JSON object on one physical line (ASCII only, no raw line breaks)."""
        document = self.model_dump(mode="json", exclude_none=True)
        if not document["dropped_attributes"]:
            del document["dropped_attributes"]
        return json.dumps(document, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


@runtime_checkable
class Redactor(Protocol):
    def redact(self, value: Any) -> Any: ...  # recursive; strings, dicts, lists, models


class TraceHandle(Protocol):
    """One started run. Use it as a context manager to bind the run to the current context.

    Inside ``with tracer.start_run(...) as run:`` every ``span``, ``event`` and ``generation`` of
    that tracer is attached to the run, and log records carry its correlation ids. Leaving the
    block ends the run. Without ``with``, call ``end()`` yourself; spans are then not attached.
    """

    @property
    def run_id(self) -> UUID: ...
    @property
    def name(self) -> str: ...
    def update(self, attributes: TraceAttributes) -> None: ...
    def set_output(
        self,
        *,
        status: str,
        answer_excerpt: str | None = None,
        citation_count: int | None = None,
    ) -> None: ...
    def end(self) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class SpanHandle(Protocol):
    """One open span; attributes set here are filtered and redacted when the span closes."""

    @property
    def name(self) -> str: ...
    @property
    def span_id(self) -> str: ...
    @property
    def run_id(self) -> UUID | None: ...
    def set_attribute(self, key: str, value: JsonScalar) -> None: ...
    def set_attributes(self, attributes: Mapping[str, JsonScalar]) -> None: ...
    def set_status(self, status: str, *, error_code: ErrorCode | None = None) -> None: ...


class Tracer(Protocol):
    """F §2.9. Everything passed in is redacted by the facade before it reaches a sink."""

    def start_run(
        self, *, run_id: UUID, name: str, attributes: TraceAttributes
    ) -> TraceHandle: ...
    def span(
        self, name: str, *, attributes: Mapping[str, JsonScalar]
    ) -> AbstractContextManager[SpanHandle]: ...
    def generation(self, rec: GenerationRecord) -> None: ...
    def event(self, name: str, *, attributes: Mapping[str, JsonScalar]) -> None: ...
    def score(
        self, run_id: UUID, name: str, value: float, comment: str | None = None
    ) -> None: ...
    def flush(self) -> None: ...


class TraceSink(Protocol):
    """An adapter behind the facade. It receives redacted ``TraceRecord`` objects only.

    ``local`` is true for a sink that keeps records on this machine. The ``full_local`` content
    policy is refused for any other sink.
    """

    @property
    def local(self) -> bool: ...
    def emit(self, record: TraceRecord) -> None: ...
    def flush(self) -> None: ...


__all__ = [
    "PROMPT_REF_PATTERN",
    "ContentPolicy",
    "GenerationMessage",
    "GenerationRecord",
    "RecordKind",
    "Redactor",
    "SpanHandle",
    "TraceAttributes",
    "TraceHandle",
    "TraceRecord",
    "TraceSink",
    "Tracer",
]
