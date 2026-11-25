"""Structured, redacted JSON logging (K §7; L §7.3; threat T-17; tests SEC-T-03, SEC-T-13).

One JSON object per line with a fixed set of top-level fields (``LOG_FIELDS``). Everything a
caller supplies - the message, its arguments, ``extra`` attributes and the exception message - is
redacted before it is written.

What is guaranteed for a line written by ``JsonFormatter``
    * It is one physical line of ASCII JSON; line breaks in any value are escaped, so a value
      cannot forge a second log record.
    * Configured secret values and the patterns of ``DefaultRedactor`` do not appear in it:
      secrets, e-mail addresses, phone numbers, card-like numbers and IP addresses are replaced by
      ``[REDACTED:...]`` tokens. The limits of pattern matching are those documented in
      ``cii.observability.redaction``.
    * ``pathname``, ``filename``, ``lineno``, ``funcName``, process and thread fields are never
      written. An exception is written as ``{"type", "message"}`` only: no traceback frames and
      no local variables, unless ``include_traceback`` is set, which production refuses. The
      formatter never renders local variables in any mode.
    * The correlation fields hold identifiers only (``[A-Za-z0-9._:-]``, at most 64 characters);
      anything else is written as ``[INVALID]``. They cannot carry free text.
    * ``extra`` values under a content key (``CONTENT_KEYS``: ``query_text``, ``prompt``,
      ``messages``, ``completion``, ``answer``, ...) are written only on DEBUG records and only
      when ``debug_content`` is enabled, redacted and cut to ``MAX_DEBUG_CONTENT_CHARS``.
      Otherwise only the length of their redacted text is written. Production refuses
      ``debug_content`` and, through ``configure_logging``, every DEBUG record (K §7).
    * Values under a reasoning key and ``<think>`` blocks in any string are removed (K §6).

What is not guaranteed
    * The formatter cannot recognise prose. A caller that formats a user query or a prompt into
      the *message* at INFO gets it logged, redacted but present. Content belongs in ``extra``
      under a content key, with a constant message.
    * A session token or other opaque value that is neither configured as a secret nor stored
      under a secret-named key (``session_token``, ``cookie``, ``*_token``) is not recognisable.
    * Only handlers installed by ``configure_logging`` are covered. ``RedactingFilter`` rewrites
      the record in place, so a later handler sees redacted values, but a handler that runs
      before it, or a third-party logger outside the ``cii`` tree, is outside this module.
    * Correlation ids are read from the context of the thread or task that emits the record. A
      queue-based handler that formats elsewhere must attach ``RedactingFilter`` at the emitting
      side, where it copies the ids onto the record.

ADR-0017 D-01: this module writes no IP address, no session token and no raw query text on its
own initiative; it has no access to request metadata. That is a statement about this formatter,
not a claim that the deployed product collects no visitor data.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import traceback
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Final, TextIO
from uuid import UUID

from pydantic import SecretStr

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import CIIError
from cii.observability.api import Redactor
from cii.observability.reasoning import is_reasoning_key, strip_reasoning
from cii.observability.redaction import UNSUPPORTED_TOKEN, DefaultRedactor

ROOT_LOGGER_NAME: Final = "cii"
CORRELATION_FIELDS: Final = ("query_run_id", "job_id", "trace_id")
LOG_FIELDS: Final = (
    "ts", "level", "logger", "message", *CORRELATION_FIELDS, "event", "error_code", "retryable",
    "exception", "extra",
)
# ``extra`` keys that hold user or model text (K §7: not logged at INFO).
CONTENT_KEYS: Final = frozenset({
    "query", "query_text", "query_text_redacted", "raw_query", "question", "user_input",
    "user_text", "prompt", "prompts", "system_prompt", "messages", "chat_history", "history",
    "completion", "completions", "response_text", "answer", "answer_excerpt", "draft", "output",
    "output_text", "content", "contents", "evidence", "text", "body", "request_body",
    "response_body",
})
_CONTENT_SUFFIXES = ("_text", "_prompt", "_body", "_content", "_completion")
MAX_DEBUG_CONTENT_CHARS: Final = 2000
# SDK loggers that write request options, including message content, at DEBUG (AMB-21).
SDK_LOGGERS: Final = ("openai", "httpx", "httpcore")

INVALID: Final = "[INVALID]"
_OMITTED_REASONING = "[OMITTED:reasoning]"
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:\-]{0,63}")
_ERROR_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
_STANDARD_ATTRIBUTES = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message", "asctime", "taskName",
}
_NO_CORRELATION: Mapping[str, str] = MappingProxyType({})
_correlation: ContextVar[Mapping[str, str]] = ContextVar(
    "cii_log_correlation", default=_NO_CORRELATION
)
_configure_lock = threading.Lock()


@contextmanager
def bind(**correlation: UUID | str | None) -> Iterator[None]:
    """Attach correlation ids to every record logged inside the ``with`` block.

    Allowed names are ``CORRELATION_FIELDS``. Values must be identifiers (a UUID, or at most 64
    characters of ``[A-Za-z0-9._:-]``); anything else raises ``ValueError`` without echoing the
    value. ``None`` removes an id for the block. Bindings nest and are restored on exit; they
    follow ``contextvars``, so they are per thread and per asyncio task.
    """
    unknown = sorted(set(correlation) - set(CORRELATION_FIELDS))
    if unknown:
        raise ValueError(f"unknown correlation fields {unknown}; allowed: {CORRELATION_FIELDS}")
    merged = dict(_correlation.get())
    for name, value in correlation.items():
        if value is None:
            merged.pop(name, None)
            continue
        text = str(value)
        if not _IDENTIFIER.fullmatch(text):
            raise ValueError(f"{name} must be an identifier (UUID or [A-Za-z0-9._:-]{{1,64}})")
        merged[name] = text
    token = _correlation.set(MappingProxyType(merged))
    try:
        yield
    finally:
        _correlation.reset(token)


def current_correlation() -> dict[str, str]:
    """The correlation ids bound in the current context."""
    return dict(_correlation.get())


def get_logger(name: str) -> logging.Logger:
    """A logger inside the ``cii`` tree, so that its records reach the redacting handler.

    ``get_logger(__name__)`` in a ``cii.*`` module returns that module's logger; any other name is
    placed under ``cii.`` (``get_logger("app.pages")`` -> ``cii.app.pages``).
    """
    cleaned = name.strip().strip(".")
    if cleaned == ROOT_LOGGER_NAME or cleaned.startswith(ROOT_LOGGER_NAME + "."):
        return logging.getLogger(cleaned)
    return logging.getLogger(f"{ROOT_LOGGER_NAME}.{cleaned}" if cleaned else ROOT_LOGGER_NAME)


def _extra_keys(record: logging.LogRecord) -> list[str]:
    return [
        key
        for key in record.__dict__
        if key not in _STANDARD_ATTRIBUTES and not key.startswith("_")
    ]


def _exception_of(record: logging.LogRecord) -> BaseException | None:
    info = record.exc_info
    if isinstance(info, tuple) and len(info) == 3 and isinstance(info[1], BaseException):
        return info[1]
    return None


def _render_message(record: logging.LogRecord, redact: Callable[[Any], Any]) -> str:
    """``msg % args`` without ever raising, with arguments redacted before and after formatting."""
    message = record.msg
    template = message if isinstance(message, str) else str(redact(message))
    if record.args:
        # Redacting the arguments first applies the structure rules (secret-named mapping keys,
        # models, exceptions); redacting the formatted text afterwards applies the text rules.
        arguments = redact(record.args)
        try:
            template = template % arguments
        except Exception:  # noqa: BLE001 - a bad format string or __str__ must not lose the record
            template = f"{template} | args={arguments!r}"
    without_reasoning, _ = strip_reasoning(template)
    return str(redact(without_reasoning))


class RedactingFilter(logging.Filter):
    """Rewrites a record in place so that no later handler or formatter sees unredacted values.

    * ``record.msg`` becomes the formatted, redacted message and ``record.args`` is cleared.
    * Every ``extra`` attribute is redacted, with the mapping-key rule applied to its name.
    * The correlation ids bound with ``bind`` are copied onto the record.
    * ``record.exc_text`` is set to ``"<Type>: <redacted message>"``. A standard
      ``logging.Formatter`` prints that text instead of formatting the traceback. The exception
      object itself stays on the record, unredacted, for a formatter that needs its type.

    Attach it to a *handler*. A filter on a logger is not consulted for records of child loggers.
    If redaction itself fails, the record is blanked rather than passed on unredacted.
    """

    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redactor = redactor

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            self._scrub(record)
        except Exception:  # noqa: BLE001 - never pass a record on unredacted
            record.msg = UNSUPPORTED_TOKEN
            record.args = None
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
            for key in _extra_keys(record):
                del record.__dict__[key]
        return True

    def _scrub(self, record: logging.LogRecord) -> None:
        redact = self._redactor.redact
        record.msg = _render_message(record, redact)
        record.args = None
        for name, value in _correlation.get().items():
            record.__dict__.setdefault(name, value)
        for key in _extra_keys(record):
            redacted = redact({key: record.__dict__[key]})
            record.__dict__[key] = next(iter(redacted.values()))
        error = _exception_of(record)
        if error is not None:
            record.exc_text = f"{type(error).__name__}: {redact(error)}"
        if record.stack_info:
            record.stack_info = str(redact(record.stack_info))


class JsonFormatter(logging.Formatter):
    """One JSON object per line with the fields of ``LOG_FIELDS`` and nothing else.

    The formatter redacts on its own, so it is safe without ``RedactingFilter``; with the filter
    in front the second pass changes nothing (redaction is idempotent). See the module docstring
    for what is and is not guaranteed.
    """

    def __init__(
        self,
        *,
        redactor: Redactor,
        production: bool,
        debug_content: bool = False,
        include_traceback: bool = False,
    ) -> None:
        if production and debug_content:
            raise ValueError("DEBUG content logging is refused in production (K §7)")
        if production and include_traceback:
            raise ValueError("traceback logging is refused in production")
        super().__init__()
        self._redactor = redactor
        self._production = production
        self._debug_content = debug_content
        self._include_traceback = include_traceback

    def format(self, record: logging.LogRecord) -> str:
        try:
            payload = self._payload(record)
        except Exception:  # noqa: BLE001 - logging must never raise into the caller
            payload = {
                "ts": _timestamp(record.created),
                "level": logging.getLevelName(record.levelno),
                "logger": ROOT_LOGGER_NAME,
                "message": "log record could not be rendered",
            }
        return json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))

    # ``logging.Formatter`` renders tracebacks through these two; they must never run unredacted.
    def formatException(self, ei: Any) -> str:
        return ""

    def formatStack(self, stack_info: str) -> str:
        return ""

    def _payload(self, record: logging.LogRecord) -> dict[str, Any]:
        redact = self._redactor.redact
        payload: dict[str, Any] = {
            "ts": _timestamp(record.created),
            "level": str(record.levelname),
            "logger": str(redact(str(record.name)))[:128],
            "message": _render_message(record, redact),
        }
        extras = {key: record.__dict__[key] for key in _extra_keys(record)}
        bound = _correlation.get()
        for name in CORRELATION_FIELDS:
            value = extras.pop(name, None)
            if value is None:
                value = bound.get(name)
            if value is not None:
                payload[name] = _identifier(value)
        event = extras.pop("event", None)
        if event is not None:
            payload["event"] = _identifier(event)
        error = _exception_of(record)
        code = extras.pop("error_code", None)
        retryable = extras.pop("retryable", None)
        if isinstance(error, CIIError):
            code = error.code if code is None else code
            retryable = error.retryable if retryable is None else retryable
        if code is not None:
            payload["error_code"] = _error_code(code)
        if isinstance(retryable, bool):
            payload["retryable"] = retryable
        if error is not None:
            payload["exception"] = self._exception(record, error)
        if extras:
            payload["extra"] = self._without_content(redact(extras), record.levelno)
        return {name: _json_safe(value) for name, value in payload.items()}

    def _exception(self, record: logging.LogRecord, error: BaseException) -> dict[str, str]:
        redact = self._redactor.redact
        message, _ = strip_reasoning(str(redact(error)))
        rendered = {"type": type(error).__name__, "message": message}
        if self._include_traceback:
            frames = "".join(traceback.format_exception(error))
            rendered["traceback"] = strip_reasoning(str(redact(frames)))[0]
            if record.stack_info:
                rendered["stack"] = strip_reasoning(str(redact(record.stack_info)))[0]
        return rendered

    def _without_content(self, value: Any, levelno: int) -> Any:
        if isinstance(value, dict):
            filtered: dict[Any, Any] = {}
            for key, item in value.items():
                if is_reasoning_key(key):
                    filtered[key] = _OMITTED_REASONING
                elif _is_content_key(key):
                    filtered[key] = self._content(item, levelno)
                else:
                    filtered[key] = self._without_content(item, levelno)
            return filtered
        if isinstance(value, list | tuple):
            return [self._without_content(item, levelno) for item in value]
        if isinstance(value, str):
            return strip_reasoning(value)[0]
        return value

    def _content(self, value: Any, levelno: int) -> Any:
        if value is None or isinstance(value, bool):
            return value
        text = value if isinstance(value, str) else json.dumps(_json_safe(value), ensure_ascii=True)
        text, _ = strip_reasoning(text)
        if not (self._debug_content and levelno <= logging.DEBUG):
            return f"[OMITTED:{len(text)} chars]"
        if len(text) > MAX_DEBUG_CONTENT_CHARS:
            dropped = len(text) - MAX_DEBUG_CONTENT_CHARS
            return f"{text[:MAX_DEBUG_CONTENT_CHARS]}[TRUNCATED:{dropped}]"
        return text


def _is_content_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    name = key.strip().lower().replace("-", "_")
    return name in CONTENT_KEYS or name.endswith(_CONTENT_SUFFIXES)


def _timestamp(created: float) -> str:
    moment = datetime.fromtimestamp(created, tz=UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _identifier(value: object) -> str:
    text = str(value)
    return text if _IDENTIFIER.fullmatch(text) else INVALID


def _error_code(value: object) -> str:
    text = value.value if isinstance(value, ErrorCode) else str(value)
    return text if _ERROR_CODE.fullmatch(text) else INVALID


def _json_safe(value: Any) -> Any:
    """Plain JSON types only: non-finite floats and unknown objects become strings."""
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else repr(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    return UNSUPPORTED_TOKEN


class _CiiHandler(logging.StreamHandler[TextIO]):
    """The handler ``configure_logging`` installs; the type marks it for replacement."""


def _level_number(level: int | str) -> int:
    if isinstance(level, bool):
        raise TypeError("level must be a logging level name or number")
    if isinstance(level, int):
        if level < 0:
            raise ValueError("level must not be negative")
        return level
    number = logging.getLevelNamesMapping().get(level.strip().upper())
    if number is None:
        raise ValueError("unknown logging level name")
    return number


def configure_logging(
    level: int | str,
    *,
    secret_values: Iterable[str | SecretStr],
    production: bool,
    stream: TextIO,
    debug_content: bool = False,
    include_traceback: bool = False,
) -> logging.Logger:
    """Install redacted JSON logging on the ``cii`` logger and return that logger.

    * One handler writing to ``stream`` is attached to the ``cii`` logger, with a
      ``RedactingFilter`` and a ``JsonFormatter`` built from ``secret_values``. Calling this again
      replaces that handler; it never adds a second one. ``stream`` is not closed.
    * ``production=True`` raises the level to at least INFO on the logger and on the handler, so
      a child logger set to DEBUG cannot get a record through (K §7), and refuses
      ``debug_content`` and ``include_traceback`` with ``ValueError``. It also pins the SDK
      loggers in ``SDK_LOGGERS`` to their current effective level, but at least INFO: at DEBUG the
      OpenAI SDK logs request options that include message content (AMB-21), and a later change
      of the root level must not re-enable that.
    * The ``cii`` logger stops propagating. Its records therefore reach no handler of the root
      logger, which this function neither reads nor changes: root handlers are not under this
      module's control and would write whatever they are given.

    Loggers outside the ``cii`` tree are not redacted by this function.
    """
    number = _level_number(level)
    if production:
        number = max(number, logging.INFO)
    redactor = DefaultRedactor(secret_values)
    formatter = JsonFormatter(
        redactor=redactor,
        production=production,
        debug_content=debug_content,
        include_traceback=include_traceback,
    )
    handler = _CiiHandler(stream)
    handler.setLevel(number)
    handler.addFilter(RedactingFilter(redactor))
    handler.setFormatter(formatter)
    logger = logging.getLogger(ROOT_LOGGER_NAME)
    with _configure_lock:
        for installed in [h for h in logger.handlers if isinstance(h, _CiiHandler)]:
            logger.removeHandler(installed)
            installed.close()
        logger.addHandler(handler)
        logger.setLevel(number)
        logger.propagate = False
        if production:
            for name in SDK_LOGGERS:
                sdk_logger = logging.getLogger(name)
                sdk_logger.setLevel(max(sdk_logger.getEffectiveLevel(), logging.INFO))
    return logger


__all__ = [
    "CONTENT_KEYS",
    "CORRELATION_FIELDS",
    "INVALID",
    "LOG_FIELDS",
    "MAX_DEBUG_CONTENT_CHARS",
    "ROOT_LOGGER_NAME",
    "SDK_LOGGERS",
    "JsonFormatter",
    "RedactingFilter",
    "bind",
    "configure_logging",
    "current_correlation",
    "get_logger",
]
