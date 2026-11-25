"""The tracing facade (F §2.9; L §7.1, §7.2; threat T-14; tests SEC-T-03, SEC-T-13, OBS-U-02).

``TracerFacade`` implements the ``Tracer`` protocol in front of one ``TraceSink``. Everything a
caller passes to ``start_run``, ``span``, ``event``, ``generation`` or ``score`` goes through four
steps here, before the sink sees it (L §7.2 "inside the tracing facade before data reaches any
adapter"):

1. **Schema allowlist.** A trace, span or generation attribute that ``trace_schema.v1.0`` does
   not list for that name is dropped; only its name is recorded (``dropped_attributes``).
   Events have no allowlist in the schema, so all their attributes pass to the next steps.
2. **Reasoning removal.** ``<think>`` blocks are cut out of every string and attributes named
   like reasoning are dropped. A generation records only ``raw_reasoning_present``.
3. **Redaction.** Every value goes through the ``Redactor``.
4. **Content policy.** Texts are stored as the policy allows:

   * ``ids_only``: identifiers, codes, counts and timings. A free-text attribute, a prompt
     message, a completion or a query is stored as ``<name>_sha256`` and ``<name>_chars`` only.
   * ``redacted_truncated``: the redacted text, cut to the ``limits_chars`` of the schema.
   * ``full_local``: the full redacted text. Refused in production and for a non-local sink.

   The default is ``ids_only`` in production and ``redacted_truncated`` (the schema default)
   otherwise. A system prompt is never copied under any policy: it is referenced by
   ``prompt_ref`` and stored as digest and length.

   Limits used under ``redacted_truncated``: ``query`` for the run input, ``answer_excerpt`` for
   the run output, ``tool_free_text_arg`` for free-text attributes and score comments, and
   ``generation_output`` for a completion and for each prompt message (the schema names no
   separate limit for messages). Any other string attribute is cut at ``MAX_ATTRIBUTE_CHARS``.
   ``evidence_text_per_item`` is not applied here: F §2.9 gives the facade no evidence-typed
   argument, so whoever builds a message from evidence items cuts each item.

What is and is not guaranteed
    * Digests are SHA-256 of the *redacted* text, so a detected secret or e-mail address never
      enters a digest. A digest of a short or guessable text can still be confirmed by someone
      who guesses the text: ``ids_only`` hides content, it does not make it unlinkable.
    * Under ``ids_only`` a string counts as an identifier when it has no whitespace and only
      ``[A-Za-z0-9_.:@#/+=,;|-]``; any other string is stored as a digest. A caller that puts a
      one-word user text into an identifier attribute defeats this; the attributes that the
      schema defines as free text (``args_summary``, ``result_summary``, ``validation_errors``)
      are always treated as text.
    * Tracing never raises into the caller unless ``strict=True``: a failing sink, an unknown
      name or a disallowed attribute is counted (``stats``) and the call returns. With
      ``strict=True`` a schema violation raises ``TraceSchemaError``; use it in tests.
    * The redaction limits are those documented in ``cii.observability.redaction``.

Spans, events and generations attach to the run that is bound to the current context, that is
the run whose handle is used as a context manager. Bindings follow ``contextvars``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, ExitStack, contextmanager
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Final, Self
from uuid import UUID

from cii.contracts.base import JsonScalar
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError
from cii.observability.api import (
    ContentPolicy,
    GenerationRecord,
    RecordKind,
    Redactor,
    SpanHandle,
    TraceAttributes,
    TraceHandle,
    TraceRecord,
    TraceSink,
)
from cii.observability.logging import CORRELATION_FIELDS, bind
from cii.observability.reasoning import is_reasoning_key, strip_reasoning
from cii.observability.schema import DEFAULT_TRACE_SCHEMA, TraceSchema, TraceSchemaError

# Attributes the schema describes as free text ("free text <= 300 chars", L §7.1).
FREE_TEXT_ATTRIBUTES: Final = frozenset({"args_summary", "result_summary", "validation_errors"})
# Beyond the schema: the outcome of a model call is part of every generation record.
GENERATION_EXTENSION_ATTRIBUTES: Final = ("status", "error_code")
MAX_ATTRIBUTE_CHARS: Final = 1024
MAX_NAME_CHARS: Final = 128
MAX_GENERATION_MESSAGES: Final = 64
MAX_TRACKED_RUNS: Final = 4096
FAILED_STATUS: Final = "failed"

_IDENTIFIER_VALUE = re.compile(r"[A-Za-z0-9_.:@#/+=,;|\-]{1,1024}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}")


class _RunInfo:
    __slots__ = ("has_eval_run", "name")

    def __init__(self, name: str, has_eval_run: bool) -> None:
        self.name = name
        self.has_eval_run = has_eval_run


class _BoundRun:
    """Context-manager half of a run handle: binds the run and the log correlation ids."""

    def __init__(self, run_id: UUID, name: str, id_field: str | None) -> None:
        self._run_id = run_id
        self._name = name
        self._id_field = id_field
        self._stack: ExitStack | None = None
        self._token: Token[_BoundRun | None] | None = None

    @property
    def run_id(self) -> UUID:
        return self._run_id

    @property
    def name(self) -> str:
        return self._name

    def __repr__(self) -> str:
        return f"{type(self).__name__}(run_id={self._run_id}, name={self._name!r})"

    def end(self) -> None:
        raise NotImplementedError

    def _failed(self, error: BaseException) -> None:
        """Called when the ``with`` block is left by an exception, before ``end``."""

    def __enter__(self) -> Self:
        if self._stack is not None:
            raise RuntimeError("a run handle cannot be entered twice")
        correlation: dict[str, UUID] = {"trace_id": self._run_id}
        if self._id_field in CORRELATION_FIELDS:
            correlation[self._id_field] = self._run_id
        stack = ExitStack()
        stack.enter_context(bind(**correlation))
        self._stack = stack
        self._token = _current_run.set(self)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            if exc is not None:
                self._failed(exc)
            self.end()
        finally:
            if self._token is not None:
                _current_run.reset(self._token)
                self._token = None
            if self._stack is not None:
                self._stack.close()
                self._stack = None


_current_run: ContextVar[_BoundRun | None] = ContextVar("cii_trace_run", default=None)
_current_span: ContextVar[_Span | None] = ContextVar("cii_trace_span", default=None)


class _Run(_BoundRun):
    def __init__(
        self, tracer: TracerFacade, run_id: UUID, name: str, id_field: str | None, started: float
    ) -> None:
        super().__init__(run_id, name, id_field)
        self._tracer = tracer
        self._started = started
        self._updates: dict[str, Any] = {}
        self._output: dict[str, Any] | None = None
        self._ended = False

    def update(self, attributes: TraceAttributes) -> None:
        dumped = _dump_attributes(attributes)
        allowed = self._tracer._trace_allowlist(self._name)
        for key in dumped:
            self._tracer._check_attribute("trace", self._name, key, allowed)
        self._updates.update(dumped)
        self._tracer._note_run(self._run_id, self._name, self._updates)

    def set_output(
        self,
        *,
        status: str,
        answer_excerpt: str | None = None,
        citation_count: int | None = None,
    ) -> None:
        self._output = {
            "status": status,
            "answer_excerpt": answer_excerpt,
            "citation_count": citation_count,
        }

    def _failed(self, error: BaseException) -> None:
        if isinstance(error, CIIError) and "error_code" in self._tracer._trace_allowlist(
            self._name
        ):
            self._updates.setdefault("error_code", error.code.value)

    def end(self) -> None:
        if self._ended:
            return
        self._ended = True
        self._tracer._end_run(self, self._started, self._updates, self._output)


class _Span:
    def __init__(
        self,
        tracer: TracerFacade,
        name: str,
        allowed: frozenset[str] | None,
        run: _BoundRun | None,
        parent: _Span | None,
    ) -> None:
        self._tracer = tracer
        self._name = name
        self._allowed = allowed
        self._run_id = run.run_id if run is not None else None
        self._span_id = uuid.uuid4().hex[:16]
        self._parent_span_id = parent.span_id if parent is not None else None
        self._attributes: dict[str, Any] = {}

    @property
    def name(self) -> str:
        return self._name

    @property
    def span_id(self) -> str:
        return self._span_id

    @property
    def run_id(self) -> UUID | None:
        return self._run_id

    def __repr__(self) -> str:
        return f"SpanHandle(name={self._name!r}, span_id={self._span_id!r})"

    def set_attribute(self, key: str, value: JsonScalar) -> None:
        self._tracer._check_attribute("span", self._name, key, self._allowed)
        self._attributes[key] = value

    def set_attributes(self, attributes: Mapping[str, JsonScalar]) -> None:
        for key, value in attributes.items():
            self.set_attribute(key, value)

    def set_status(self, status: str, *, error_code: ErrorCode | None = None) -> None:
        self.set_attribute("status", status)
        if error_code is not None:
            self.set_attribute("error_code", error_code.value)

    def _failed(self, error: BaseException) -> None:
        """Record a failure without ever raising: only attributes the schema allows are set."""
        allowed = self._allowed
        if allowed is None or "status" in allowed:
            self._attributes.setdefault("status", FAILED_STATUS)
        if isinstance(error, CIIError) and (allowed is None or "error_code" in allowed):
            self._attributes.setdefault("error_code", error.code.value)


def _dump_attributes(attributes: TraceAttributes) -> dict[str, Any]:
    dumped = attributes.model_dump(mode="json", exclude_none=True)
    if not dumped.get("warning_codes"):
        dumped.pop("warning_codes", None)
    return dumped


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}[TRUNCATED:{len(text) - limit}]"


class TracerFacade:
    """``Tracer`` (F §2.9) over one sink; see the module docstring for the guarantees."""

    def __init__(
        self,
        sink: TraceSink,
        *,
        redactor: Redactor,
        production: bool,
        content_policy: ContentPolicy | None = None,
        schema: TraceSchema = DEFAULT_TRACE_SCHEMA,
        strict: bool = False,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        """``content_policy=None`` selects ``ids_only`` in production and ``redacted_truncated``
        otherwise. ``full_local`` raises ``ValueError`` in production or for a non-local sink.
        """
        if content_policy is None:
            policy = ContentPolicy.ids_only if production else ContentPolicy.redacted_truncated
        else:
            policy = ContentPolicy(content_policy)
        if policy is ContentPolicy.full_local and (production or not sink.local):
            raise ValueError("content policy full_local is allowed only for a local sink in dev")
        self._sink = sink
        self._redactor = redactor
        self._production = production
        self._policy = policy
        self._schema = schema
        self._strict = strict
        self._clock = clock
        self._now = now
        self._lock = threading.Lock()
        self._runs: OrderedDict[UUID, _RunInfo] = OrderedDict()
        self._stats = {"emitted": 0, "rejected": 0, "sink_errors": 0, "dropped_attributes": 0}

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(content_policy={self._policy.value!r}, "
            f"production={self._production}, strict={self._strict}, "
            f"schema_version={self._schema.version!r})"
        )

    @property
    def content_policy(self) -> ContentPolicy:
        return self._policy

    @property
    def stats(self) -> dict[str, int]:
        """Counters: records emitted, records rejected, sink failures, attributes dropped."""
        with self._lock:
            return dict(self._stats)

    # --- Tracer protocol ------------------------------------------------------------------------

    def start_run(self, *, run_id: UUID, name: str, attributes: TraceAttributes) -> TraceHandle:
        definition = self._schema.traces.get(name)
        if definition is None:
            self._violation(f"unknown trace name {self._safe_name(name)!r}", count=False)
        self._guarded(lambda: self._start_run(run_id, name, attributes))
        id_field = definition.id if definition is not None else None
        return _Run(self, run_id, name, id_field, self._clock())

    def _start_run(self, run_id: UUID, name: str, attributes: TraceAttributes) -> None:
        definition = self._schema.traces.get(name)
        raw = _dump_attributes(attributes)
        self._note_run(run_id, name, raw)
        query = raw.pop("query_text_redacted", None)
        allowed = frozenset(definition.attributes) if definition is not None else frozenset()
        kept, dropped = self._attributes("trace", name, raw, allowed)
        record_input: dict[str, Any] | None = None
        if query is not None:
            if definition is not None and "query_text_redacted" in definition.input:
                record_input = self._text_entry(
                    "query_text_redacted", self._clean_text(query), self._schema.limit("query")
                )
            else:
                dropped = (*dropped, "query_text_redacted")
        self._emit(
            "trace_start", name, run_id=run_id, attributes=kept, dropped=dropped,
            record_input=record_input,
        )

    def span(
        self, name: str, *, attributes: Mapping[str, JsonScalar]
    ) -> AbstractContextManager[SpanHandle]:
        return self._span(name, attributes)

    def generation(self, rec: GenerationRecord) -> None:
        self._guarded(lambda: self._generation(rec))

    def _generation(self, rec: GenerationRecord) -> None:
        name = f"llm.{rec.purpose}"
        allowed = self._schema.generation_attributes(name)
        if allowed is None:
            self._violation(f"unknown generation name {name!r}", count=False)
            allowed = frozenset()
        reasoning = rec.raw_reasoning_present or bool(rec.reasoning and rec.reasoning.strip())
        limit = self._schema.limit("generation_output")
        messages: list[dict[str, Any]] = []
        for message in rec.messages[:MAX_GENERATION_MESSAGES]:
            content, found = strip_reasoning(message.content)
            reasoning = reasoning or found
            text = self._redact_text(content)
            entry: dict[str, Any] = {"role": self._safe_name(message.role)[:32]}
            if message.role.strip().lower() == "system":
                # Referenced by prompt_ref, never copied (trace schema, generations.llm.*).
                entry.update(sha256=_digest(text), chars=len(text))
            else:
                entry.update(self._content_entry(text, limit))
            messages.append(entry)
        record_input: dict[str, Any] = {"messages": messages}
        if len(rec.messages) > MAX_GENERATION_MESSAGES:
            record_input["messages_omitted"] = len(rec.messages) - MAX_GENERATION_MESSAGES
        record_output: dict[str, Any] | None = None
        if rec.output is not None:
            output, found = strip_reasoning(rec.output)
            reasoning = reasoning or found
            record_output = self._content_entry(self._redact_text(output), limit)
        raw: dict[str, Any] = rec.model_dump(
            mode="json",
            exclude_none=True,
            exclude={"messages", "output", "reasoning", "run_id", "raw_reasoning_present"},
        )
        raw["raw_reasoning_present"] = reasoning
        kept, dropped = self._attributes(
            "generation", name, raw, allowed | set(GENERATION_EXTENSION_ATTRIBUTES)
        )
        run = _current_run.get()
        parent = _current_span.get()
        self._emit(
            "generation", name,
            run_id=rec.run_id if rec.run_id is not None else (run.run_id if run else None),
            parent_span_id=parent.span_id if parent is not None else None,
            duration_ms=rec.latency_ms, attributes=kept, dropped=dropped,
            record_input=record_input, record_output=record_output,
        )

    def event(self, name: str, *, attributes: Mapping[str, JsonScalar]) -> None:
        self._guarded(lambda: self._event(name, attributes))

    def _event(self, name: str, attributes: Mapping[str, JsonScalar]) -> None:
        if not _NAME.fullmatch(name):
            self._violation("event names must be identifiers", count=False)
        kept, dropped = self._attributes("event", name, attributes, None)
        run = _current_run.get()
        parent = _current_span.get()
        self._emit(
            "event", name,
            run_id=run.run_id if run is not None else None,
            parent_span_id=parent.span_id if parent is not None else None,
            attributes=kept, dropped=dropped,
        )

    def score(self, run_id: UUID, name: str, value: float, comment: str | None = None) -> None:
        """Attach an evaluation metric to a ``cii.query`` run that has an ``eval_run_id``.

        A score whose name is not in the schema, whose value is not finite, or whose run was
        started by this tracer without ``eval_run_id`` (or as another trace type) is rejected. A
        run this tracer has not seen cannot be checked and is accepted.
        """
        self._guarded(lambda: self._score(run_id, name, value, comment))

    def _score(self, run_id: UUID, name: str, value: float, comment: str | None) -> None:
        scores = self._schema.scores
        problem: str | None = None
        if name not in scores.names:
            problem = f"unknown score name {self._safe_name(name)!r}"
        elif isinstance(value, bool) or not isinstance(value, int | float):
            problem = "score values must be numbers"
        elif not math.isfinite(value):
            problem = "score values must be finite"
        else:
            with self._lock:
                info = self._runs.get(run_id)
            if info is not None and info.name != scores.attach_to:
                problem = f"scores attach to {scores.attach_to} runs only"
            elif info is not None and not info.has_eval_run:
                problem = f"scores require {scores.require} on the run"
        if problem is not None:
            self._violation(problem, count=True)
            return
        attributes: dict[str, Any] = {"value": float(value)}
        if comment is not None:
            attributes.update(
                self._text_entry(
                    "comment", self._clean_text(comment), self._schema.limit("tool_free_text_arg")
                )
            )
        self._emit("score", name, run_id=run_id, attributes=attributes)

    def flush(self) -> None:
        try:
            self._sink.flush()
        except Exception:  # noqa: BLE001 - a failing sink must not break the request
            self._count("sink_errors")

    # --- internals ------------------------------------------------------------------------------

    @contextmanager
    def _span(self, name: str, attributes: Mapping[str, JsonScalar]) -> Iterator[SpanHandle]:
        allowed = self._schema.span_attributes(name)
        if allowed is None:
            self._violation(f"unknown span name {self._safe_name(name)!r}", count=False)
            allowed = frozenset()
        handle = _Span(self, name, allowed, _current_run.get(), _current_span.get())
        self._guarded(lambda: handle.set_attributes(attributes))
        token = _current_span.set(handle)
        started = self._clock()
        try:
            yield handle
        except BaseException as error:
            handle._failed(error)
            raise
        finally:
            _current_span.reset(token)
            try:
                self._close_span(handle, allowed, started)
            except Exception:  # noqa: BLE001 - must not replace the caller's exception
                self._count("rejected")

    def _close_span(self, handle: _Span, allowed: frozenset[str], started: float) -> None:
        duration_ms = max(0, int((self._clock() - started) * 1000))
        raw = dict(handle._attributes)
        for timing in ("duration_ms", "latency_ms"):
            if timing in allowed:
                raw.setdefault(timing, duration_ms)
        kept, dropped = self._attributes("span", handle.name, raw, allowed, check=False)
        self._emit(
            "span", handle.name, run_id=handle.run_id, span_id=handle.span_id,
            parent_span_id=handle._parent_span_id, duration_ms=duration_ms,
            attributes=kept, dropped=dropped,
        )

    def _trace_allowlist(self, name: str) -> frozenset[str]:
        allowed = self._schema.trace_attributes(name)
        if allowed is None:
            return frozenset()
        definition = self._schema.traces[name]
        return allowed | set(definition.input)

    def _guarded(self, action: Callable[[], None]) -> None:
        """Run ``action``; outside strict mode no failure of tracing reaches the caller."""
        try:
            action()
        except TraceSchemaError:
            raise
        except Exception:  # noqa: BLE001 - tracing must not break the request
            self._count("rejected")

    def _note_run(self, run_id: UUID, name: str, attributes: Mapping[str, Any]) -> None:
        with self._lock:
            info = self._runs.get(run_id)
            has_eval_run = attributes.get("eval_run_id") is not None
            if info is None:
                self._runs[run_id] = _RunInfo(name, has_eval_run)
                while len(self._runs) > MAX_TRACKED_RUNS:
                    self._runs.popitem(last=False)
            elif has_eval_run:
                info.has_eval_run = True

    def _end_run(
        self,
        run: _Run,
        started: float,
        updates: Mapping[str, Any],
        output: Mapping[str, Any] | None,
    ) -> None:
        try:
            self._close_run(run, started, updates, output)
        except Exception:  # noqa: BLE001 - must not replace the caller's exception
            self._count("rejected")

    def _close_run(
        self,
        run: _Run,
        started: float,
        updates: Mapping[str, Any],
        output: Mapping[str, Any] | None,
    ) -> None:
        definition = self._schema.traces.get(run.name)
        allowed = frozenset(definition.attributes) if definition is not None else frozenset()
        raw = dict(updates)
        late_query = raw.pop("query_text_redacted", None)
        kept, dropped = self._attributes("trace", run.name, raw, allowed, check=False)
        if late_query is not None:
            dropped = (*dropped, "query_text_redacted")  # the input is recorded at start only
        record_output: dict[str, Any] | None = None
        if output is not None:
            if definition is not None and definition.output:
                record_output = self._run_output(output, frozenset(definition.output))
            else:
                dropped = (*dropped, "output")
        self._emit(
            "trace_end", run.name, run_id=run.run_id,
            duration_ms=max(0, int((self._clock() - started) * 1000)),
            attributes=kept, dropped=dropped, record_output=record_output,
        )

    def _run_output(self, output: Mapping[str, Any], allowed: frozenset[str]) -> dict[str, Any]:
        rendered: dict[str, Any] = {}
        if "status" in allowed and output.get("status") is not None:
            self._store(rendered, "status", output["status"])
        count = output.get("citation_count")
        if "citation_count" in allowed and isinstance(count, int) and not isinstance(count, bool):
            rendered["citation_count"] = count
        excerpt = output.get("answer_excerpt")
        if "answer_excerpt" in allowed and excerpt is not None:
            rendered.update(
                self._text_entry(
                    "answer_excerpt",
                    self._clean_text(str(excerpt)),
                    self._schema.limit("answer_excerpt"),
                )
            )
        return rendered

    def _check_attribute(
        self, kind: str, name: str, key: str, allowed: frozenset[str] | None
    ) -> None:
        if self._strict and allowed is not None and key not in allowed:
            raise TraceSchemaError(
                f"attribute {self._safe_name(key)!r} is not allowed on {kind} "
                f"{self._safe_name(name)!r}"
            )

    def _attributes(
        self,
        kind: str,
        name: str,
        raw: Mapping[str, Any],
        allowed: frozenset[str] | None,
        *,
        check: bool = True,
    ) -> tuple[dict[str, Any], tuple[str, ...]]:
        kept: dict[str, Any] = {}
        dropped: list[str] = []
        for key, value in raw.items():
            key_text = str(key)
            if is_reasoning_key(key_text):
                dropped.append(key_text)  # hidden reasoning is never stored (K §6)
                continue
            if allowed is not None and key_text not in allowed:
                if check:
                    self._check_attribute(kind, name, key_text, allowed)
                dropped.append(key_text)
                continue
            self._store(kept, key_text if allowed is not None else self._safe_name(key_text), value)
        if dropped:
            self._count("dropped_attributes", len(dropped))
        return kept, tuple(sorted({self._safe_name(key) for key in dropped}))

    def _store(self, target: dict[str, Any], name: str, value: Any) -> None:
        """Redact ``value`` (the mapping-key rule sees ``name``) and store it under the policy."""
        wrapped = self._redactor.redact({name: value})
        # A redactor that does not return the mapping it was given stores nothing for this name.
        intact = isinstance(wrapped, Mapping) and bool(wrapped)
        redacted = next(iter(wrapped.values())) if intact else None
        if redacted is None or isinstance(redacted, bool | int):
            target[name] = redacted
        elif isinstance(redacted, float):
            target[name] = redacted if math.isfinite(redacted) else repr(redacted)
        elif isinstance(redacted, list | tuple):
            target[name] = [self._element(item) for item in redacted]
        else:
            text = redacted if isinstance(redacted, str) else _compact_json(redacted)
            text, _ = strip_reasoning(text)
            if name in FREE_TEXT_ATTRIBUTES:
                target.update(
                    self._text_entry(name, text, self._schema.limit("tool_free_text_arg"))
                )
            elif self._policy is ContentPolicy.ids_only and not _IDENTIFIER_VALUE.fullmatch(text):
                target.update({f"{name}_sha256": _digest(text), f"{name}_chars": len(text)})
            elif self._policy is ContentPolicy.full_local:
                target[name] = text
            else:
                target[name] = _cut(text, MAX_ATTRIBUTE_CHARS)

    def _element(self, item: Any) -> Any:
        if item is None or isinstance(item, bool | int):
            return item
        if isinstance(item, float):
            return item if math.isfinite(item) else repr(item)
        text = item if isinstance(item, str) else _compact_json(item)
        text, _ = strip_reasoning(text)
        if self._policy is ContentPolicy.ids_only and not _IDENTIFIER_VALUE.fullmatch(text):
            return f"sha256:{_digest(text)}"
        if self._policy is ContentPolicy.full_local:
            return text
        return _cut(text, MAX_ATTRIBUTE_CHARS)

    def _text_entry(self, name: str, text: str, limit: int) -> dict[str, Any]:
        """A named text under the content policy: digest and length, cut text, or full text."""
        if self._policy is ContentPolicy.ids_only:
            return {f"{name}_sha256": _digest(text), f"{name}_chars": len(text)}
        if self._policy is ContentPolicy.full_local:
            return {name: text}
        return {name: _cut(text, limit)}

    def _content_entry(self, text: str, limit: int) -> dict[str, Any]:
        """A prompt message or completion: always digest and length, text only if allowed."""
        entry: dict[str, Any] = {"sha256": _digest(text), "chars": len(text)}
        if self._policy is ContentPolicy.redacted_truncated:
            entry["text"] = _cut(text, limit)
        elif self._policy is ContentPolicy.full_local:
            entry["text"] = text
        return entry

    def _clean_text(self, text: str) -> str:
        return self._redact_text(strip_reasoning(text)[0])

    def _redact_text(self, text: str) -> str:
        return str(self._redactor.redact(text))

    def _safe_name(self, name: object) -> str:
        return self._redact_text(str(name))[:MAX_NAME_CHARS]

    def _violation(self, problem: str, *, count: bool) -> None:
        if self._strict:
            raise TraceSchemaError(problem)
        if count:
            self._count("rejected")

    def _count(self, counter: str, amount: int = 1) -> None:
        with self._lock:
            self._stats[counter] += amount

    def _emit(
        self,
        kind: RecordKind,
        name: str,
        *,
        run_id: UUID | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
        duration_ms: int | None = None,
        attributes: dict[str, Any] | None = None,
        dropped: tuple[str, ...] = (),
        record_input: dict[str, Any] | None = None,
        record_output: dict[str, Any] | None = None,
    ) -> None:
        try:
            record = TraceRecord(
                kind=kind,
                name=self._safe_name(name),
                ts=_iso(self._now()),
                schema_version=self._schema.version,
                content_policy=self._policy,
                run_id=str(run_id) if run_id is not None else None,
                span_id=span_id,
                parent_span_id=parent_span_id,
                duration_ms=duration_ms,
                attributes=attributes or {},
                input=record_input,
                output=record_output,
                dropped_attributes=dropped,
            )
        except Exception:  # noqa: BLE001 - an unrepresentable record is dropped, not raised
            self._count("rejected")
            return
        try:
            self._sink.emit(record)
        except Exception:  # noqa: BLE001 - a failing sink must not break the request
            self._count("sink_errors")
            return
        self._count("emitted")


def _compact_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return str(value)


class _NullRun(_BoundRun):
    def update(self, attributes: TraceAttributes) -> None:
        return None

    def set_output(
        self,
        *,
        status: str,
        answer_excerpt: str | None = None,
        citation_count: int | None = None,
    ) -> None:
        return None

    def end(self) -> None:
        return None


class _NullSpan:
    def __init__(self, name: str, run_id: UUID | None) -> None:
        self._name = name
        self._run_id = run_id

    @property
    def name(self) -> str:
        return self._name

    @property
    def span_id(self) -> str:
        return ""

    @property
    def run_id(self) -> UUID | None:
        return self._run_id

    def set_attribute(self, key: str, value: JsonScalar) -> None:
        return None

    def set_attributes(self, attributes: Mapping[str, JsonScalar]) -> None:
        return None

    def set_status(self, status: str, *, error_code: ErrorCode | None = None) -> None:
        return None


class NullTracer:
    """A ``Tracer`` that records nothing and keeps no reference to anything it is given.

    The run handle still binds the log correlation ids inside its ``with`` block, so log records
    are correlated in the same way whether tracing is enabled or not.
    """

    def start_run(self, *, run_id: UUID, name: str, attributes: TraceAttributes) -> TraceHandle:
        definition = DEFAULT_TRACE_SCHEMA.traces.get(name)
        return _NullRun(run_id, name, definition.id if definition is not None else None)

    def span(
        self, name: str, *, attributes: Mapping[str, JsonScalar]
    ) -> AbstractContextManager[SpanHandle]:
        return self._span(name)

    @contextmanager
    def _span(self, name: str) -> Iterator[SpanHandle]:
        run = _current_run.get()
        yield _NullSpan(name, run.run_id if run is not None else None)

    def generation(self, rec: GenerationRecord) -> None:
        return None

    def event(self, name: str, *, attributes: Mapping[str, JsonScalar]) -> None:
        return None

    def score(self, run_id: UUID, name: str, value: float, comment: str | None = None) -> None:
        return None

    def flush(self) -> None:
        return None


__all__ = [
    "FAILED_STATUS",
    "FREE_TEXT_ATTRIBUTES",
    "GENERATION_EXTENSION_ATTRIBUTES",
    "MAX_ATTRIBUTE_CHARS",
    "MAX_GENERATION_MESSAGES",
    "MAX_NAME_CHARS",
    "MAX_TRACKED_RUNS",
    "NullTracer",
    "TracerFacade",
]
