"""Redacted JSON logging end to end (K §7; L §7.3; T-17).

Every test writes through the real ``logging`` machinery into a ``StringIO`` and inspects the
emitted lines. The ``cii`` logger, the SDK loggers and the root logger are restored afterwards, so
no other test sees the configuration installed here.
"""

from __future__ import annotations

import io
import json
import logging
import re
import threading
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest

from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ModelError
from cii.observability.logging import (
    CORRELATION_FIELDS,
    INVALID,
    LOG_FIELDS,
    MAX_DEBUG_CONTENT_CHARS,
    ROOT_LOGGER_NAME,
    JsonFormatter,
    RedactingFilter,
    bind,
    configure_logging,
    current_correlation,
    get_logger,
)
from cii.observability.redaction import DefaultRedactor
from tests.unit.observability.logstate import preserved_logging
from tests.unit.observability.samples import (
    CANARY,
    EMAIL,
    FAKE_SK,
    IPV4,
    IPV6,
    PLANTED,
    SHA256,
    UUID_TEXT,
)

S = "[REDACTED:SECRET]"
E = "[REDACTED:EMAIL]"
IP = "[REDACTED:IP]"
SENSITIVE = (PLANTED, CANARY, EMAIL, IPV4, IPV6)
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    with preserved_logging():
        yield


def _configure(stream: io.StringIO, level: int | str = "DEBUG", **options: Any) -> logging.Logger:
    options.setdefault("production", False)
    return configure_logging(
        level, secret_values=[PLANTED, CANARY], stream=stream, **options
    )


def _lines(stream: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def _assert_clean(text: str) -> None:
    for value in SENSITIVE:
        assert value not in text


# --- shape of a line ----------------------------------------------------------------------------


def test_a_line_is_one_json_object_with_only_the_allowlisted_fields() -> None:
    stream = io.StringIO()
    _configure(stream)
    logger = get_logger("cii.obs_test")
    with bind(query_run_id=UUID_TEXT, job_id="job-7", trace_id=UUID_TEXT):
        try:
            raise ModelError(ErrorCode.LLM_TIMEOUT, retryable=True, user_message="Timed out.")
        except ModelError:
            logger.exception("model call %s", "failed", extra={"event": "llm.call", "attempt": 2})
    (line,) = _lines(stream)
    assert set(line) == set(LOG_FIELDS)
    assert list(line) == list(LOG_FIELDS)
    assert _TIMESTAMP.fullmatch(line["ts"])
    assert line["level"] == "ERROR"
    assert line["logger"] == "cii.obs_test"
    assert line["message"] == "model call failed"
    assert line["query_run_id"] == line["trace_id"] == UUID_TEXT
    assert line["job_id"] == "job-7"
    assert line["event"] == "llm.call"
    assert line["error_code"] == "LLM_TIMEOUT"
    assert line["retryable"] is True
    assert line["exception"] == {"type": "ModelError", "message": "LLM_TIMEOUT: Timed out."}
    assert line["extra"] == {"attempt": 2}


def test_a_minimal_line_has_the_four_mandatory_fields_only() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info("started")
    (line,) = _lines(stream)
    assert list(line) == ["ts", "level", "logger", "message"]


def test_record_location_and_process_fields_are_never_written() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").warning("where am I", stack_info=True)
    text = stream.getvalue()
    for forbidden in ("test_logging", "pathname", "lineno", "funcName", "process", "thread", "File "):
        assert forbidden not in text


def test_a_message_with_line_breaks_cannot_forge_a_second_record() -> None:
    stream = io.StringIO()
    _configure(stream)
    forged = 'done\n{"ts":"x","level":"INFO","logger":"cii","message":"forged"}\r\n more'
    get_logger("cii.obs_test").info(forged)
    assert stream.getvalue().count("\n") == 1
    assert stream.getvalue().isascii()
    (line,) = _lines(stream)
    assert line["message"] == forged


# --- redaction end to end ---------------------------------------------------------------------------


def _log_in_message(logger: logging.Logger, value: str) -> None:
    logger.info(f"value {value} seen")


def _log_in_positional_argument(logger: logging.Logger, value: str) -> None:
    logger.info("value %s seen from %r", value, value)


def _log_in_mapping_argument(logger: logging.Logger, value: str) -> None:
    logger.info("value %(v)s seen", {"v": value})


def _log_in_structured_argument(logger: logging.Logger, value: str) -> None:
    logger.info("payload %s", {"nested": [value, {"deep": value}]})


def _log_in_extra(logger: logging.Logger, value: str) -> None:
    logger.info("extra", extra={"detail": value, "nested": {"items": [value]}})


def _log_in_extra_key(logger: logging.Logger, value: str) -> None:
    logger.info("extra", extra={"labels": {value: 1}})


def _log_in_exception_message(logger: logging.Logger, value: str) -> None:
    try:
        raise RuntimeError(f"failed for {value}")
    except RuntimeError:
        logger.exception("operation failed")


def _log_in_exception_cause(logger: logging.Logger, value: str) -> None:
    try:
        try:
            raise KeyError(value)
        except KeyError as inner:
            raise RuntimeError("outer") from inner
    except RuntimeError:
        logger.exception("operation failed")


def _log_exception_as_message(logger: logging.Logger, value: str) -> None:
    logger.error(RuntimeError(f"failed for {value}"))


def _log_in_bad_format(logger: logging.Logger, value: str) -> None:
    logger.info("count %d of %d", value)  # noqa: PLE1206 - a deliberately wrong format string


PLACEMENTS = [
    _log_in_message, _log_in_positional_argument, _log_in_mapping_argument,
    _log_in_structured_argument, _log_in_extra, _log_in_extra_key, _log_in_exception_message,
    _log_in_exception_cause, _log_exception_as_message, _log_in_bad_format,
]  # fmt: skip


@pytest.mark.parametrize("place", PLACEMENTS, ids=lambda place: place.__name__)
@pytest.mark.parametrize("value", SENSITIVE)
@pytest.mark.parametrize("include_traceback", [False, True])
def test_sensitive_values_never_reach_the_emitted_line(
    place: Any, value: str, include_traceback: bool
) -> None:
    stream = io.StringIO()
    _configure(stream, include_traceback=include_traceback)
    place(get_logger("cii.obs_test"), value)
    text = stream.getvalue()
    assert text.count("\n") == 1
    json.loads(text)
    _assert_clean(text)
    assert "[REDACTED:" in text or place is _log_in_exception_cause


def test_redaction_keeps_the_rest_of_the_line_readable() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info(
        "user %s from %s used %s for accession %s",
        EMAIL, IPV4, PLANTED, "0001193125-15-118890",
        extra={"sha256": SHA256, "note": f"contact {EMAIL}", "status": 200},
    )  # fmt: skip
    (line,) = _lines(stream)
    assert line["message"] == f"user {E} from {IP} used {S} for accession 0001193125-15-118890"
    assert line["extra"] == {"sha256": SHA256, "note": f"contact {E}", "status": 200}


def test_secret_named_extras_are_replaced_whatever_they_hold() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info(
        "request",
        extra={
            "api_key": "short", "session_token": UUID_TEXT, "cookie": "sid=1",
            "headers": {"Authorization": f"Bearer {FAKE_SK}", "Accept": "application/json"},
            "session_ref_hmac": SHA256,
        },
    )  # fmt: skip
    (line,) = _lines(stream)
    assert line["extra"] == {
        "api_key": S,
        "session_token": S,
        "cookie": S,
        "headers": {"Authorization": S, "Accept": "application/json"},
        "session_ref_hmac": SHA256,
    }
    assert FAKE_SK not in stream.getvalue() and UUID_TEXT not in stream.getvalue()


def test_bad_format_arguments_do_not_raise_and_are_still_redacted() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info("count %d", EMAIL)
    (line,) = _lines(stream)
    assert line["message"] == f"count %d | args=('{E}',)"


def test_non_string_messages_are_rendered_and_redacted() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info({"contact": EMAIL, "password": "x"})
    (line,) = _lines(stream)
    assert line["message"] == f"{{'contact': '{E}', 'password': '{S}'}}"


def test_values_json_cannot_represent_are_written_as_text() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info(
        "odd", extra={"nan": float("nan"), "inf": float("-inf"), "obj": object, "b": b"\xff"}
    )
    (line,) = _lines(stream)
    assert line["extra"]["nan"] == "nan" and line["extra"]["inf"] == "-inf"
    assert line["extra"]["obj"] == "<class 'object'>"
    assert line["extra"]["b"] == "�"


# --- exceptions ---------------------------------------------------------------------------------


def _fail_with_local_secret() -> None:
    local_secret = f"local-{PLANTED}"  # must never be rendered: locals are not logged
    raise RuntimeError(f"upstream said no ({len(local_secret)})")


def test_exceptions_are_type_and_message_without_frames_by_default() -> None:
    stream = io.StringIO()
    _configure(stream)
    try:
        _fail_with_local_secret()
    except RuntimeError:
        get_logger("cii.obs_test").exception("call failed")
    (line,) = _lines(stream)
    assert line["exception"] == {"type": "RuntimeError", "message": "upstream said no (38)"}
    text = stream.getvalue()
    assert "Traceback" not in text and "_fail_with_local_secret" not in text
    assert "local_secret" not in text and PLANTED not in text


def test_opt_in_traceback_is_redacted_and_has_no_local_variables() -> None:
    stream = io.StringIO()
    _configure(stream, include_traceback=True)
    try:
        try:
            raise ValueError(f"dsn postgresql://cii:{PLANTED}@db.example.co/postgres")
        except ValueError as inner:
            raise RuntimeError(f"wrapped for {EMAIL}") from inner
    except RuntimeError:
        get_logger("cii.obs_test").exception("call failed")
    (line,) = _lines(stream)
    traceback_text = line["exception"]["traceback"]
    assert "Traceback (most recent call last)" in traceback_text
    assert "ValueError: dsn postgresql://[REDACTED:SECRET]@db.example.co/postgres" in traceback_text
    assert f"RuntimeError: wrapped for {E}" in traceback_text
    _assert_clean(stream.getvalue())


def test_error_code_and_retryable_come_from_a_cii_error_unless_given() -> None:
    stream = io.StringIO()
    _configure(stream)
    logger = get_logger("cii.obs_test")
    error = ModelError(ErrorCode.LLM_RATE_LIMITED, retryable=True, user_message="Slow down.")
    logger.error("first", exc_info=error)
    logger.error("second", exc_info=error, extra={"error_code": ErrorCode.LLM_TIMEOUT})
    logger.error("third", extra={"error_code": "TOOL_FAILED", "retryable": False})
    logger.error("fourth", extra={"error_code": f"oops {EMAIL}", "retryable": "yes"})
    first, second, third, fourth = _lines(stream)
    assert (first["error_code"], first["retryable"]) == ("LLM_RATE_LIMITED", True)
    assert (second["error_code"], second["retryable"]) == ("LLM_TIMEOUT", True)
    assert (third["error_code"], third["retryable"]) == ("TOOL_FAILED", False)
    assert fourth["error_code"] == INVALID and "retryable" not in fourth
    _assert_clean(stream.getvalue())


# --- correlation ids ---------------------------------------------------------------------------


def test_bound_correlation_ids_appear_and_are_restored() -> None:
    stream = io.StringIO()
    _configure(stream)
    logger = get_logger("cii.obs_test")
    logger.info("before")
    with bind(query_run_id=UUID(UUID_TEXT), trace_id="trace-1"):
        logger.info("outer")
        with bind(job_id="job-9", trace_id=None):
            logger.info("inner")
            assert current_correlation() == {"query_run_id": UUID_TEXT, "job_id": "job-9"}
        logger.info("outer again")
    logger.info("after")
    before, outer, inner, outer_again, after = _lines(stream)
    assert not set(before) & set(CORRELATION_FIELDS)
    assert (outer["query_run_id"], outer["trace_id"]) == (UUID_TEXT, "trace-1")
    assert (inner["query_run_id"], inner["job_id"]) == (UUID_TEXT, "job-9")
    assert "trace_id" not in inner and "job_id" not in outer_again
    assert outer_again["trace_id"] == "trace-1"
    assert not set(after) & set(CORRELATION_FIELDS)
    assert current_correlation() == {}


def test_a_binding_is_restored_when_the_block_raises() -> None:
    with pytest.raises(RuntimeError), bind(job_id="job-1"):
        raise RuntimeError("boom")
    assert current_correlation() == {}


def test_an_explicit_extra_overrides_the_bound_id() -> None:
    stream = io.StringIO()
    _configure(stream)
    with bind(job_id="bound"):
        get_logger("cii.obs_test").info("x", extra={"job_id": "explicit"})
    (line,) = _lines(stream)
    assert line["job_id"] == "explicit" and "extra" not in line


def test_correlation_fields_cannot_carry_free_text() -> None:
    free_text = f"what is the revenue of {EMAIL}"
    with pytest.raises(ValueError) as caught, bind(query_run_id=free_text):
        pass  # pragma: no cover
    assert EMAIL not in str(caught.value)
    with pytest.raises(ValueError), bind(session_token="abc"):
        pass  # pragma: no cover
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").info(
        "x", extra={"trace_id": f"free text {PLANTED}", "event": "two words"}
    )
    (line,) = _lines(stream)
    assert line["trace_id"] == INVALID and line["event"] == INVALID
    assert PLANTED not in stream.getvalue()


def test_bindings_are_per_thread() -> None:
    seen: list[dict[str, str]] = []
    with bind(job_id="main-thread"):
        worker = threading.Thread(target=lambda: seen.append(current_correlation()))
        worker.start()
        worker.join()
        assert current_correlation() == {"job_id": "main-thread"}
    assert seen == [{}]


# --- content: prompts, queries, completions, reasoning (K §6, §7) ------------------------------------

QUERY = f"What was Dow's revenue? Reply to {EMAIL}"


def test_content_is_omitted_at_info_and_above() -> None:
    stream = io.StringIO()
    _configure(stream, debug_content=True)
    get_logger("cii.obs_test").info(
        "query received",
        extra={"query_text": QUERY, "messages": [{"role": "user", "content": QUERY}], "k": 10},
    )
    (line,) = _lines(stream)
    assert line["extra"]["k"] == 10
    assert re.fullmatch(r"\[OMITTED:\d+ chars\]", line["extra"]["query_text"])
    assert re.fullmatch(r"\[OMITTED:\d+ chars\]", line["extra"]["messages"])
    assert "revenue" not in stream.getvalue()


def test_content_is_omitted_at_debug_unless_debug_content_is_enabled() -> None:
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").debug("query received", extra={"query_text": QUERY})
    (line,) = _lines(stream)
    # The length is that of the redacted text, so it does not reveal the length of the address.
    redacted_length = len(f"What was Dow's revenue? Reply to {E}")
    assert line["extra"]["query_text"] == f"[OMITTED:{redacted_length} chars]"


def test_debug_content_is_redacted_and_cut_when_enabled() -> None:
    stream = io.StringIO()
    _configure(stream, debug_content=True)
    logger = get_logger("cii.obs_test")
    logger.debug("query received", extra={"query_text": QUERY, "nested": {"prompt": QUERY}})
    logger.debug("long", extra={"completion": "x" * (MAX_DEBUG_CONTENT_CHARS + 50)})
    short, long = _lines(stream)
    redacted = f"What was Dow's revenue? Reply to {E}"
    assert short["extra"] == {"query_text": redacted, "nested": {"prompt": redacted}}
    assert long["extra"]["completion"] == "x" * MAX_DEBUG_CONTENT_CHARS + "[TRUNCATED:50]"
    assert EMAIL not in stream.getvalue()


def test_hidden_reasoning_is_never_logged() -> None:
    stream = io.StringIO()
    _configure(stream, debug_content=True)
    get_logger("cii.obs_test").debug(
        "model said <think>PLAN-A</think>42",
        extra={
            "reasoning": "PLAN-B", "reasoning_content": ["PLAN-C"],
            "completion": "<think>PLAN-D</think>final", "note": "kept </think> after PLAN-E",
        },
    )  # fmt: skip
    (line,) = _lines(stream)
    assert line["message"] == "model said 42"
    assert line["extra"] == {
        "reasoning": "[OMITTED:reasoning]",
        "reasoning_content": "[OMITTED:reasoning]",
        "completion": "final",
        "note": "after PLAN-E",
    }
    for plan in ("PLAN-A", "PLAN-B", "PLAN-C", "PLAN-D"):
        assert plan not in stream.getvalue()


def test_a_query_formatted_into_the_message_is_redacted_but_present() -> None:
    """The stated limit of the formatter: it cannot tell prose in a message from a query."""
    stream = io.StringIO()
    _configure(stream, level="INFO")
    get_logger("cii.obs_test").info("query: %s", QUERY)
    (line,) = _lines(stream)
    assert line["message"] == f"query: What was Dow's revenue? Reply to {E}"


# --- production ----------------------------------------------------------------------------------


def test_production_forces_info_even_when_debug_is_requested() -> None:
    stream = io.StringIO()
    logger = _configure(stream, level="DEBUG", production=True)
    assert logger.level == logging.INFO
    child = get_logger("cii.obs_test.child")
    child.setLevel(logging.DEBUG)  # a child set to DEBUG must not get a record through
    child.debug("prompt: %s", QUERY, extra={"prompt": QUERY})
    get_logger("cii.obs_test").debug("debug")
    get_logger("cii.obs_test").info("info")
    assert [line["message"] for line in _lines(stream)] == ["info"]


@pytest.mark.parametrize(("requested", "effective"), [(0, 20), (10, 20), ("info", 20), (30, 30)])
def test_production_never_lowers_a_stricter_level(requested: int | str, effective: int) -> None:
    assert _configure(io.StringIO(), level=requested, production=True).level == effective


def test_production_refuses_debug_content_and_tracebacks() -> None:
    redactor = DefaultRedactor()
    for option in ("debug_content", "include_traceback"):
        with pytest.raises(ValueError):
            _configure(io.StringIO(), production=True, **{option: True})
        with pytest.raises(ValueError):
            JsonFormatter(redactor=redactor, production=True, **{option: True})
    JsonFormatter(redactor=redactor, production=False, debug_content=True, include_traceback=True)


def test_a_refused_configuration_leaves_the_previous_one_in_place() -> None:
    stream = io.StringIO()
    logger = _configure(stream)
    handlers = list(logger.handlers)
    with pytest.raises(ValueError):
        _configure(io.StringIO(), production=True, debug_content=True)
    assert logger.handlers == handlers


def test_production_pins_the_sdk_loggers_at_info_or_above() -> None:
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    logging.getLogger("openai").setLevel(logging.NOTSET)
    logging.getLogger("httpx").setLevel(logging.NOTSET)
    logging.getLogger("httpcore").setLevel(logging.ERROR)
    assert logging.getLogger("openai._base_client").getEffectiveLevel() == logging.DEBUG
    _configure(io.StringIO(), production=True)
    assert logging.getLogger("openai").level == logging.INFO
    assert logging.getLogger("openai._base_client").getEffectiveLevel() == logging.INFO
    assert logging.getLogger("httpx").level == logging.INFO
    assert logging.getLogger("httpcore").level == logging.ERROR  # never lowered


def test_sdk_loggers_keep_a_quieter_inherited_level_and_stay_pinned() -> None:
    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    logging.getLogger("openai").setLevel(logging.NOTSET)
    _configure(io.StringIO(), production=True)
    assert logging.getLogger("openai").level == logging.WARNING
    root.setLevel(logging.DEBUG)  # a later change of the root level must not re-enable DEBUG
    assert logging.getLogger("openai._base_client").getEffectiveLevel() == logging.WARNING


def test_outside_production_the_sdk_loggers_are_not_touched() -> None:
    logging.getLogger("openai").setLevel(logging.NOTSET)
    _configure(io.StringIO(), production=False)
    assert logging.getLogger("openai").level == logging.NOTSET


# --- installation ------------------------------------------------------------------------------


def test_configuring_twice_does_not_duplicate_handlers_or_lines() -> None:
    first, second = io.StringIO(), io.StringIO()
    logger = _configure(first)
    before = len(logger.handlers)
    _configure(second)
    _configure(second)
    assert len(logger.handlers) == before
    get_logger("cii.obs_test").info("once")
    assert first.getvalue() == ""
    assert second.getvalue().count("\n") == 1
    assert not first.closed and not second.closed


def test_handlers_installed_by_others_on_the_cii_logger_are_kept() -> None:
    foreign = logging.NullHandler()
    logger = logging.getLogger(ROOT_LOGGER_NAME)
    logger.addHandler(foreign)
    _configure(io.StringIO())
    _configure(io.StringIO())
    assert foreign in logger.handlers


def test_the_root_logger_is_not_touched_and_receives_nothing() -> None:
    root = logging.getLogger()
    received: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            received.append(record)

    capture = _Capture()
    root.addHandler(capture)
    handlers_before, level_before = list(root.handlers), root.level
    stream = io.StringIO()
    _configure(stream)
    get_logger("cii.obs_test").error("secret %s", PLANTED)
    assert root.handlers == handlers_before and root.level == level_before
    assert received == []
    assert logging.getLogger(ROOT_LOGGER_NAME).propagate is False
    assert stream.getvalue().count("\n") == 1


def test_get_logger_places_every_name_inside_the_cii_tree() -> None:
    assert get_logger("cii").name == "cii"
    assert get_logger("cii.sec.client").name == "cii.sec.client"
    assert get_logger("app.pages").name == "cii.app.pages"
    assert get_logger("ciitools").name == "cii.ciitools"
    assert get_logger("").name == "cii"
    assert get_logger(" .worker. ").name == "cii.worker"


def test_unknown_level_names_are_rejected() -> None:
    with pytest.raises(ValueError):
        _configure(io.StringIO(), level="VERBOSE")
    with pytest.raises(TypeError):
        _configure(io.StringIO(), level=True)
    with pytest.raises(ValueError):
        _configure(io.StringIO(), level=-1)


# --- the filter and the formatter on their own -------------------------------------------------------


def _plain_logger(handler: logging.Handler) -> logging.Logger:
    logger = logging.getLogger("cii.obs_test.other")
    logger.handlers[:] = [handler]
    logger.propagate = False
    logger.setLevel(logging.DEBUG)
    return logger


def test_the_filter_protects_a_standard_formatter() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter(DefaultRedactor([PLANTED])))
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s %(detail)s %(job_id)s"))
    logger = _plain_logger(handler)
    with bind(job_id="job-3"):
        try:
            raise RuntimeError(f"failed for {EMAIL} with {PLANTED}")
        except RuntimeError:
            logger.exception("user %s at %s", EMAIL, IPV4, extra={"detail": {"password": "x"}})
    text = stream.getvalue()
    assert text == (
        f"ERROR user {E} at {IP} {{'password': '{S}'}} job-3\n"
        f"RuntimeError: failed for {E} with {S}\n"
    )
    assert "Traceback" not in text


def test_the_formatter_redacts_without_the_filter() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter(redactor=DefaultRedactor([PLANTED]), production=True))
    logger = _plain_logger(handler)
    with bind(job_id="job-4"):
        logger.info("user %s used %s", EMAIL, PLANTED, extra={"token": "abc", "ip": IPV4})
    (line,) = _lines(stream)
    assert line["message"] == f"user {E} used {S}"
    assert line["job_id"] == "job-4"
    assert line["extra"] == {"token": S, "ip": IP}


class _BrokenRedactor:
    def redact(self, value: Any) -> Any:
        raise RuntimeError(PLANTED)


def test_a_failing_redactor_blanks_the_record_instead_of_passing_it_on() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter(_BrokenRedactor()))
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = _plain_logger(handler)
    try:
        raise RuntimeError(EMAIL)
    except RuntimeError:
        logger.exception("user %s", EMAIL, extra={"detail": EMAIL})
    assert stream.getvalue() == "[REDACTED:UNSUPPORTED]\n"


def test_a_failing_redactor_makes_the_formatter_write_a_fixed_line() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter(redactor=_BrokenRedactor(), production=True))
    _plain_logger(handler).error("user %s", EMAIL)
    (line,) = _lines(stream)
    assert line["message"] == "log record could not be rendered"
    assert line["level"] == "ERROR"
    _assert_clean(stream.getvalue())
