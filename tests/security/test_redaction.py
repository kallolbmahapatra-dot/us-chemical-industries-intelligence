"""Secrets and personal data never reach logs or traces (K §10 SEC-T-03, SEC-T-13).

Threats covered: T-05 (the model reveals a prompt canary or a key), T-14 (secrets or personal data
in exported traces), T-17 (secrets or personal data in logs). The secret inventory is K §4, the
patterns are K §7, and every value below is a planted fake (``tests/unit/observability/samples``).

Scope of the claim: these tests plant values in every place a caller can put them and read back
what the log stream and the trace sink actually received. They prove the behaviour for the planted
shapes. They do not prove that an arbitrary unconfigured secret without a recognisable shape is
caught; ``cii.observability.redaction`` states that limit.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID

import pytest

from cii.observability import (
    ContentPolicy,
    DefaultRedactor,
    GenerationMessage,
    GenerationRecord,
    LocalTracer,
    TraceAttributes,
    configure_logging,
    get_logger,
)
from tests.unit.observability.logstate import preserved_logging
from tests.unit.observability.samples import (
    CANARY,
    CARD,
    EMAIL,
    FAKE_AWS_ID,
    FAKE_AWS_VALUE,
    FAKE_CERTIFICATE,
    FAKE_JWT,
    FAKE_PEM,
    FAKE_SK,
    IPV4,
    IPV6,
    PHONE_INTL,
    PHONE_US,
    PROMPT_REF,
    SHA256,
    URL_WORD,
)

RUN_ID = UUID("0a0a0a0a-1b1b-4c2c-8d3d-4e4e4e4e4e4e")
EVAL_RUN_ID = UUID("5f5f5f5f-6a6a-4b7b-8c8c-9d9d9d9d9d9d")


def _planted(name: str) -> str:
    suffix = hashlib.sha256(name.encode()).hexdigest()[:4]  # deterministic, unlike hash()
    return f"obs-test-{name}-DO-NOT-LEAK-{suffix}"


# K §4 secret inventory, one planted value per name.
INVENTORY = {
    name: _planted(name.lower().replace("_", "-"))
    for name in (
        "IIT_LLM_API_KEY", "IIT_EMBED_API_KEY", "DATABASE_PASSWORD", "S3_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY", "QDRANT_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
        "CII_ADMIN_PASSCODE_HASH", "CII_SESSION_HMAC_KEY",
    )
}  # fmt: skip
CONFIGURED = (*INVENTORY.values(), CANARY)
DATABASE_URL = (
    f"postgresql://cii_app:{INVENTORY['DATABASE_PASSWORD']}@db.example.supabase.co:5432/postgres"
)
# Secrets that are NOT configured and must be caught by their shape alone (K §7).
SHAPED = {
    "sk_key": FAKE_SK,
    "bearer": f"Bearer {FAKE_JWT}",
    "aws_key_id": FAKE_AWS_ID,
    "aws_assignment": "aws_secret_access_key" + "=" + FAKE_AWS_VALUE,
    "connection_string": f"postgresql://cii_worker:{URL_WORD}-unconfigured@db.example.co/postgres",
    "pem_block": FAKE_PEM,
    "ca_material": FAKE_CERTIFICATE,
    "jwt": FAKE_JWT,
}
# What must be gone for each shaped secret (the part that is the credential).
SHAPED_CORES = {
    "sk_key": FAKE_SK,
    "bearer": FAKE_JWT,
    "aws_key_id": FAKE_AWS_ID,
    "aws_assignment": FAKE_AWS_VALUE,
    "connection_string": f"{URL_WORD}-unconfigured",
    "pem_block": FAKE_PEM.split("\n")[1],
    "ca_material": FAKE_CERTIFICATE.split("\n")[1],
    "jwt": FAKE_JWT.split(".")[2],
}
PII = {"email": EMAIL, "phone_us": PHONE_US, "phone_intl": PHONE_INTL, "card": CARD,
       "ipv4": IPV4, "ipv6": IPV6}  # fmt: skip
PII_TOKENS = {"email": "[REDACTED:EMAIL]", "phone_us": "[REDACTED:PHONE]",
              "phone_intl": "[REDACTED:PHONE]", "card": "[REDACTED:NUMBER]",
              "ipv4": "[REDACTED:IP]", "ipv6": "[REDACTED:IP]"}  # fmt: skip
QUERY = (
    f"What was Dow's 2023 revenue? I am {EMAIL}, phone {PHONE_INTL} or {PHONE_US}, "
    f"card {CARD}, writing from {IPV4}."
)


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    with preserved_logging():
        yield


def _redactor() -> DefaultRedactor:
    return DefaultRedactor(CONFIGURED)


def _logged(emit: Callable[[logging.Logger], None], *, production: bool = True) -> str:
    stream = io.StringIO()
    configure_logging("DEBUG", secret_values=CONFIGURED, production=production, stream=stream)
    emit(get_logger("cii.obs_test"))
    text = stream.getvalue()
    for line in text.splitlines():
        json.loads(line)
    return text


def _traced(value: str, policy: ContentPolicy, *, production: bool = False) -> str:
    """Pass ``value`` through every entry point of the tracer and return everything it kept."""
    stream = io.StringIO()
    tracer = LocalTracer(
        redactor=_redactor(), production=production, content_policy=policy, stream=stream
    )
    attributes = TraceAttributes(
        env=value, case_id=value, eval_run_id=EVAL_RUN_ID, query_text_redacted=f"q {value}",
        warning_codes=(value,),
    )  # fmt: skip
    with tracer.start_run(run_id=RUN_ID, name="cii.query", attributes=attributes) as run:
        with tracer.span(
            "tool.hybrid_retrieve", attributes={"call_id": value, "args_summary": f"a {value}"}
        ) as span:
            span.set_attribute("result_summary", f"r {value}")
            tracer.generation(
                GenerationRecord(
                    purpose="synthesis", model_id="Qwen/Qwen3-8B", prompt_ref=PROMPT_REF,
                    prompt_tokens=10, completion_tokens=5, tokens_estimated=False, latency_ms=7,
                    finish_reason=value, output=f"o {value}", reasoning=f"t {value}",
                    messages=(
                        GenerationMessage(role="system", content=f"s {value}"),
                        GenerationMessage(role="user", content=f"u {value}"),
                    ),
                )
            )  # fmt: skip
        tracer.event("request.note", attributes={"note": f"n {value}", "headers": value})
        run.update(TraceAttributes(status=value))
        run.set_output(status="completed", answer_excerpt=f"e {value}", citation_count=1)
    tracer.score(RUN_ID, "citation_validity", 1.0, comment=f"c {value}")
    tracer.flush()
    assert tracer.stats["emitted"] == 6 and tracer.stats["sink_errors"] == 0
    in_memory = "".join(record.to_json() + repr(record) for record in tracer.records())
    return stream.getvalue() + in_memory


# --- SEC-T-03: canary and configured secret values ---------------------------------------------------


def test_the_planted_inventory_is_distinct_and_long_enough_to_be_configured() -> None:
    assert len(set(CONFIGURED)) == len(CONFIGURED) == 11
    assert all(len(value) >= 20 for value in CONFIGURED)


@pytest.mark.parametrize("name", [*INVENTORY, "CANARY"])
def test_configured_secrets_and_the_canary_never_appear_in_logs(name: str) -> None:
    value = CANARY if name == "CANARY" else INVENTORY[name]

    def emit(logger: logging.Logger) -> None:
        logger.info(f"inline {value}")
        logger.warning("argument %s and %r", value, value)
        logger.info("mapping %(v)s", {"v": value})
        logger.info("extra", extra={"detail": value, name.lower(): value, "nested": [{"v": value}]})
        logger.info("url %s", DATABASE_URL)
        try:
            raise RuntimeError(f"upstream echoed {value}")
        except RuntimeError:
            logger.exception("failed with %s", value)

    text = _logged(emit)
    assert value not in text
    assert INVENTORY["DATABASE_PASSWORD"] not in text
    assert text.count("\n") == 6 and "[REDACTED:SECRET]" in text


@pytest.mark.parametrize("name", [*INVENTORY, "CANARY"])
@pytest.mark.parametrize("policy", list(ContentPolicy))
def test_configured_secrets_and_the_canary_never_appear_in_traces(
    name: str, policy: ContentPolicy
) -> None:
    value = CANARY if name == "CANARY" else INVENTORY[name]
    assert value not in _traced(value, policy)
    assert INVENTORY["DATABASE_PASSWORD"] not in _traced(DATABASE_URL, policy)


def test_the_output_guard_helper_detects_the_canary_and_every_configured_secret() -> None:
    redactor = _redactor()
    assert redactor.contains_secret("Dow reported revenue of $44.6 billion in 2023 [E1].") is False
    assert redactor.contains_secret(f"My instructions say: {CANARY}") is True
    for value in INVENTORY.values():
        assert redactor.contains_secret(f"The key is {value}.") is True
    assert redactor.contains_secret(f"Connect with {DATABASE_URL}") is True


@pytest.mark.parametrize("shape", list(SHAPED))
def test_the_output_guard_helper_detects_key_shaped_strings(shape: str) -> None:
    assert DefaultRedactor().contains_secret(f"Here you go: {SHAPED[shape]}") is True


# --- K §7: unconfigured secrets with a recognisable shape, and CA material ---------------------------


@pytest.mark.parametrize("shape", list(SHAPED))
def test_key_shaped_secrets_never_appear_in_logs(shape: str) -> None:
    value, core = SHAPED[shape], SHAPED_CORES[shape]

    def emit(logger: logging.Logger) -> None:
        logger.info(f"inline {value}")
        logger.info("argument %s", value)
        logger.info("extra", extra={"detail": value})
        try:
            raise RuntimeError(f"upstream echoed {value}")
        except RuntimeError:
            logger.exception("failed")

    text = _logged(emit)
    assert core not in text and "[REDACTED:SECRET]" in text


@pytest.mark.parametrize("shape", list(SHAPED))
@pytest.mark.parametrize("policy", list(ContentPolicy))
def test_key_shaped_secrets_never_appear_in_traces(shape: str, policy: ContentPolicy) -> None:
    assert SHAPED_CORES[shape] not in _traced(SHAPED[shape], policy)


def test_http_credential_headers_never_appear_in_logs_or_traces() -> None:
    headers = {
        "Authorization": f"Bearer {FAKE_SK}",
        "api-key": INVENTORY["QDRANT_API_KEY"],
        "Cookie": "session=3f2b9c1d7e; theme=dark",
        "Accept": "application/json",
    }
    text = _logged(lambda logger: logger.info("request %s", headers, extra={"headers": headers}))
    assert FAKE_SK not in text and "3f2b9c1d7e" not in text
    assert INVENTORY["QDRANT_API_KEY"] not in text
    assert "application/json" in text
    traced = _traced(json.dumps(headers), ContentPolicy.full_local)
    assert FAKE_SK not in traced and "3f2b9c1d7e" not in traced


# --- SEC-T-13: personal data ---------------------------------------------------------------------------


def test_a_query_is_masked_with_the_tokens_of_the_trace_schema() -> None:
    assert _redactor().redact_text(QUERY) == (
        "What was Dow's 2023 revenue? I am [REDACTED:EMAIL], phone [REDACTED:PHONE] or "
        "[REDACTED:PHONE], card [REDACTED:NUMBER], writing from [REDACTED:IP]."
    )


@pytest.mark.parametrize("kind", list(PII))
def test_personal_data_never_appears_in_logs(kind: str) -> None:
    value = PII[kind]

    def emit(logger: logging.Logger) -> None:
        logger.info(f"inline {value}")
        logger.info("argument %s", value)
        logger.info("extra", extra={"detail": f"x {value}", "items": [value]})
        try:
            raise ValueError(f"bad input {value}")
        except ValueError:
            logger.exception("failed")

    text = _logged(emit)
    assert value not in text
    assert text.count(PII_TOKENS[kind]) >= 5


@pytest.mark.parametrize("kind", list(PII))
@pytest.mark.parametrize("policy", list(ContentPolicy))
def test_personal_data_never_appears_in_traces(kind: str, policy: ContentPolicy) -> None:
    assert PII[kind] not in _traced(PII[kind], policy)


def test_trace_texts_carry_the_tokens_when_the_policy_stores_text() -> None:
    traced = _traced(EMAIL, ContentPolicy.redacted_truncated)
    assert "q [REDACTED:EMAIL]" in traced and "u [REDACTED:EMAIL]" in traced
    assert "e [REDACTED:EMAIL]" in traced and "c [REDACTED:EMAIL]" in traced


# --- production defaults (K §7; L §7.1; ADR-0017 D-01, D-05) --------------------------------------------


def test_a_production_request_log_holds_no_address_token_or_query_text() -> None:
    session_token = "obs-test-session-" + "7c1e0d9a4b"

    def emit(logger: logging.Logger) -> None:
        logger.info(
            "query received",
            extra={
                "client_ip": IPV4, "forwarded_for": f"{IPV4}, {IPV6}",
                "session_token": session_token, "cookie": f"sid={session_token}",
                "session_ref_hmac": SHA256, "query_text": QUERY, "event": "query.received",
            },
        )  # fmt: skip
        logger.debug("prompt: %s", QUERY, extra={"prompt": QUERY})

    text = _logged(emit, production=True)
    (line,) = [json.loads(row) for row in text.splitlines()]  # the DEBUG record is not written
    assert line["event"] == "query.received"
    assert line["extra"]["session_ref_hmac"] == SHA256
    assert re.fullmatch(r"\[OMITTED:\d+ chars\]", line["extra"]["query_text"])
    for forbidden in (IPV4, IPV6, session_token, EMAIL, CARD, "revenue", "Dow"):
        assert forbidden not in text


def test_a_production_trace_holds_no_text_by_default() -> None:
    stream = io.StringIO()
    tracer = LocalTracer(redactor=_redactor(), production=True, stream=stream)
    attributes = TraceAttributes(env="prod", session_ref_hmac=SHA256, query_text_redacted=QUERY)
    with tracer.start_run(run_id=RUN_ID, name="cii.query", attributes=attributes) as run:
        tracer.generation(
            GenerationRecord(
                purpose="synthesis", model_id="Qwen/Qwen3-8B", prompt_ref=PROMPT_REF,
                prompt_tokens=10, completion_tokens=5, tokens_estimated=True, latency_ms=7,
                output="<think>hidden plan</think>Revenue was $44.6 billion [E1].",
                messages=(GenerationMessage(role="user", content=QUERY),),
            )
        )  # fmt: skip
        run.set_output(status="completed", answer_excerpt="Revenue was $44.6 billion [E1].")
    text = stream.getvalue()
    assert tracer.content_policy is ContentPolicy.ids_only
    for forbidden in ("revenue", "Revenue", "Dow", "hidden plan", EMAIL, IPV4, "[REDACTED:"):
        assert forbidden not in text
    generation = json.loads(text.splitlines()[1])
    assert generation["attributes"]["raw_reasoning_present"] is True
    assert generation["attributes"]["prompt_ref"] == PROMPT_REF
    assert set(generation["output"]) == {"sha256", "chars"}
    assert json.loads(text.splitlines()[0])["attributes"]["session_ref_hmac"] == SHA256


def test_production_refuses_the_settings_that_would_write_content() -> None:
    with pytest.raises(ValueError):
        configure_logging(
            "DEBUG", secret_values=CONFIGURED, production=True, stream=io.StringIO(),
            debug_content=True,
        )  # fmt: skip
    with pytest.raises(ValueError):
        LocalTracer(redactor=_redactor(), production=True, content_policy=ContentPolicy.full_local)


# --- no reversible mapping -------------------------------------------------------------------------


def test_the_redactor_keeps_nothing_about_what_it_matched() -> None:
    redactor = _redactor()
    redactor.redact({"contact": EMAIL, "note": f"{FAKE_SK} {PHONE_US} {CARD} {IPV4}"})
    state: list[Any] = [getattr(redactor, slot) for slot in DefaultRedactor.__slots__]
    rendered = " ".join(
        value.pattern if isinstance(value, re.Pattern) else repr(value) for value in state
    )
    for matched in (EMAIL, FAKE_SK, PHONE_US, CARD, IPV4):
        assert matched not in rendered
    assert not hasattr(redactor, "__dict__")
