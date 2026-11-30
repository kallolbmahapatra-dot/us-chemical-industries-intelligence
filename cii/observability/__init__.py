"""Observability for CII: redaction, structured logging and tracing (F §1 module 12; K §7; L §7).

Public names
    ``DefaultRedactor`` (``Redactor``)
        Replaces secrets and personal data with ``[REDACTED:...]`` tokens. One instance serves
        logs, traces and the output guard.
    ``configure_logging``, ``get_logger``, ``bind``, ``RedactingFilter``, ``JsonFormatter``
        One redacted JSON object per line on the ``cii`` logger, with correlation ids.
    ``LocalTracer``, ``NullTracer``, ``TracerFacade`` (``Tracer``), ``LocalTraceSink``
        The tracing facade of F §2.9. It applies the trace schema, removes hidden reasoning,
        redacts and enforces the content policy before a sink receives anything.
    ``TraceAttributes``, ``GenerationRecord``, ``GenerationMessage``, ``TraceRecord``,
    ``ContentPolicy``, ``TraceHandle``, ``SpanHandle``, ``TraceSink``
        The shapes of the tracing API.
    ``DEFAULT_TRACE_SCHEMA``, ``TraceSchema``, ``load_trace_schema``, ``TraceSchemaError``
        ``trace_schema.v1.0`` as an allowlist.
    ``strip_reasoning``
        Removal of ``<think>`` blocks at the observability boundary.

Scope of this phase
    The only sink is local: an in-memory ring buffer and JSON lines on a stream the caller
    supplies. There is no Langfuse adapter and nothing here opens a network connection.

Layering (M §3)
    This package imports ``cii.contracts``, the standard library, pydantic and (only to read a
    schema file) PyYAML. It does not import ``cii.config``: every setting is a constructor
    argument, so the composition root decides where secret values and the production flag come
    from.

Each module's docstring states what it guarantees and what it does not. In short: redaction is
pattern matching plus exact matching of configured secret values, not proof that a line is free of
sensitive data; and the logging formatter cannot tell a user query formatted into a message from
any other text.
"""

from cii.observability.api import (
    ContentPolicy,
    GenerationMessage,
    GenerationRecord,
    Redactor,
    SpanHandle,
    TraceAttributes,
    TraceHandle,
    Tracer,
    TraceRecord,
    TraceSink,
)
from cii.observability.local_adapter import LocalTracer, LocalTraceSink
from cii.observability.logging import (
    JsonFormatter,
    RedactingFilter,
    bind,
    configure_logging,
    current_correlation,
    get_logger,
)
from cii.observability.reasoning import strip_reasoning
from cii.observability.redaction import (
    EMAIL_TOKEN,
    IP_TOKEN,
    NUMBER_TOKEN,
    PHONE_TOKEN,
    SECRET_TOKEN,
    DefaultRedactor,
)
from cii.observability.schema import (
    DEFAULT_TRACE_SCHEMA,
    TraceSchema,
    TraceSchemaError,
    load_trace_schema,
)
from cii.observability.tracer import NullTracer, TracerFacade

__all__ = [
    "DEFAULT_TRACE_SCHEMA",
    "EMAIL_TOKEN",
    "IP_TOKEN",
    "NUMBER_TOKEN",
    "PHONE_TOKEN",
    "SECRET_TOKEN",
    "ContentPolicy",
    "DefaultRedactor",
    "GenerationMessage",
    "GenerationRecord",
    "JsonFormatter",
    "LocalTraceSink",
    "LocalTracer",
    "NullTracer",
    "RedactingFilter",
    "Redactor",
    "SpanHandle",
    "TraceAttributes",
    "TraceHandle",
    "TraceRecord",
    "TraceSchema",
    "TraceSchemaError",
    "TraceSink",
    "Tracer",
    "TracerFacade",
    "bind",
    "configure_logging",
    "current_correlation",
    "get_logger",
    "load_trace_schema",
    "strip_reasoning",
]
