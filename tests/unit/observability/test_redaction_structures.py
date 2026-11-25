"""Structure rules and work bounds of ``DefaultRedactor`` (F §2.9 ``Redactor``; OBS-U-01)."""

from __future__ import annotations

import copy
import dataclasses
import random
from collections import deque
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel, RootModel, SecretStr

from cii.contracts.base import ContractModel
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ErrorPayload, ModelError
from cii.observability.api import Redactor
from cii.observability.redaction import (
    BUDGET_TOKEN,
    CYCLE_TOKEN,
    DEPTH_TOKEN,
    SECRET_TOKEN,
    UNSUPPORTED_TOKEN,
    DefaultRedactor,
)
from tests.unit.observability.samples import (
    ACCESSION,
    CARD,
    CIK,
    EMAIL,
    FAKE_SK,
    IPV4,
    PHONE_US,
    PLANTED,
    PLANTED_VALUES,
    SHA256,
    UUID_TEXT,
)
from tests.unit.observability.test_redaction_patterns import NEGATIVE, POSITIVE, SPECIAL

S = SECRET_TOKEN
E = "[REDACTED:EMAIL]"
REDACTOR = DefaultRedactor(PLANTED_VALUES)


def test_default_redactor_satisfies_the_protocol() -> None:
    assert isinstance(REDACTOR, Redactor)


# --- scalars and leaves ------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, True, False, 0, 1764072000000, -3, 0.5, float("inf")])
def test_basic_scalars_are_returned_unchanged(value: Any) -> None:
    assert REDACTOR.redact(value) is value


def test_numbers_are_not_inspected_only_text_is() -> None:
    # A documented limit: the same digits are a card number as text and a plain int as a number.
    assert REDACTOR.redact(4111111111111111) == 4111111111111111
    assert REDACTOR.redact("4111111111111111") == "[REDACTED:NUMBER]"


@pytest.mark.parametrize(
    "raw",
    [
        f"mail {EMAIL}".encode(),
        bytearray(f"mail {EMAIL}".encode()),
        memoryview(f"mail {EMAIL}".encode()),
    ],
)
def test_bytes_are_decoded_redacted_and_returned_as_text(raw: Any) -> None:
    assert REDACTOR.redact(raw) == f"mail {E}"


def test_undecodable_bytes_are_decoded_leniently() -> None:
    redacted = REDACTOR.redact(b"\xff\xfe " + PLANTED.encode() + b" \x80")
    assert isinstance(redacted, str)
    assert redacted == f"�� {S} �"


def test_an_exception_is_reduced_to_its_redacted_message() -> None:
    error = ValueError(f"cannot connect to postgresql://cii:{PLANTED}@db.example.co/postgres")
    assert REDACTOR.redact(error) == f"cannot connect to postgresql://{S}@db.example.co/postgres"
    cii_error = ModelError(ErrorCode.LLM_TIMEOUT, retryable=True, user_message="Timed out.")
    assert REDACTOR.redact(cii_error) == "LLM_TIMEOUT: Timed out."


def test_secret_str_is_replaced_without_being_read() -> None:
    assert REDACTOR.redact(SecretStr("anything")) == S


class _Colour(Enum):
    contact = EMAIL


class _Level(IntEnum):
    high = 3


class _Mode(StrEnum):
    dense = "dense"


def test_enums_are_reduced_to_their_values() -> None:
    assert REDACTOR.redact(_Colour.contact) == E
    assert REDACTOR.redact(_Level.high) == 3
    redacted = REDACTOR.redact(_Mode.dense)
    assert redacted == "dense" and type(redacted) is str


def test_other_objects_are_redacted_through_their_string_form() -> None:
    assert REDACTOR.redact(UUID(UUID_TEXT)) == UUID_TEXT
    moment = datetime(2026, 11, 25, 10, 15, 30, tzinfo=UTC)
    assert REDACTOR.redact(moment) == "2026-11-25 10:15:30+00:00"
    assert REDACTOR.redact(Decimal("44622000000.00")) == "44622000000.00"
    assert REDACTOR.redact(PurePosixPath("/srv") / EMAIL) == f"/srv/{E}"


class _Unprintable:
    def __str__(self) -> str:
        raise RuntimeError(PLANTED)


def test_an_object_whose_str_raises_becomes_a_marker() -> None:
    assert REDACTOR.redact(_Unprintable()) == UNSUPPORTED_TOKEN
    assert REDACTOR.redact({"a": [_Unprintable()]}) == {"a": [UNSUPPORTED_TOKEN]}


# --- containers ------------------------------------------------------------------------------


def test_nested_structures_are_redacted_recursively_and_keep_their_shape() -> None:
    value = {
        "issuer": {"cik": CIK, "accession": ACCESSION, "contact": EMAIL},
        "notes": [f"call {PHONE_US}", ("from", IPV4), {"card": CARD}],
        "digest": SHA256,
        "count": 3,
        "ratio": 0.25,
        "ok": True,
        "nothing": None,
    }
    assert REDACTOR.redact(value) == {
        "issuer": {"cik": CIK, "accession": ACCESSION, "contact": E},
        "notes": ["call [REDACTED:PHONE]", ("from", "[REDACTED:IP]"), {"card": "[REDACTED:NUMBER]"}],
        "digest": SHA256,
        "count": 3,
        "ratio": 0.25,
        "ok": True,
        "nothing": None,
    }


def test_the_input_is_never_modified() -> None:
    value = {"password": "x", "items": [EMAIL, {"token": PLANTED}], "text": PLANTED}
    snapshot = copy.deepcopy(value)
    REDACTOR.redact(value)
    assert value == snapshot


def test_tuples_stay_tuples_and_sets_become_sorted_lists() -> None:
    assert REDACTOR.redact((EMAIL, 1)) == (E, 1)
    assert REDACTOR.redact({"b", "a", EMAIL}) == ["[REDACTED:EMAIL]", "a", "b"]
    assert REDACTOR.redact(frozenset({3, 1, 2})) == [1, 2, 3]
    assert REDACTOR.redact(deque([EMAIL, 2])) == [E, 2]


def test_mapping_keys_are_redacted_and_do_not_overwrite_each_other() -> None:
    redacted = REDACTOR.redact({EMAIL: 1, "second@example.org": 2, 7: "seven", None: "none"})
    assert redacted == {E: 1, f"{E}#2": 2, 7: "seven", None: "none"}
    assert REDACTOR.redact({("a", EMAIL): 1}) == {f"('a', '{E}')": 1}


# --- mapping keys that name a secret ---------------------------------------------------------------

SECRET_KEYS = [
    "authorization", "Authorization", "AUTHORIZATION", "Proxy-Authorization", "api_key", "api-key",
    "apiKey", "APIKey", "X-Api-Key", "apikey", "password", "Password", "db_password", "secret",
    "client_secret", "clientSecret", "token", "access_token", "accessToken", "refresh_token",
    "session_token", "access_key", "AWS_ACCESS_KEY_ID", "secret_access_key",
    "AWS_SECRET_ACCESS_KEY", "S3_SECRET_ACCESS_KEY", "database_url", "DATABASE_URL",
    "CII_DATABASE_URL", "dsn", "cookie", "Cookie", "set-cookie", "Set-Cookie", "IIT_LLM_API_KEY",
    "QDRANT_API_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "CII_SESSION_HMAC_KEY",
    "CII_ADMIN_PASSCODE_HASH", "password_hash", "private_key", "signing_key", "auth",
    "credentials", "passphrase", "secret_values", "X-Amz-Signature",
]  # fmt: skip
NON_SECRET_KEYS = [
    "key", "keys", "calc_key", "input_calc_key", "subject_key", "object_key", "idempotency_key",
    "prompt_tokens", "completion_tokens", "max_tokens", "tokens_estimated", "token_budget",
    "token_count", "session_ref_hmac", "keyboard", "monkey", "tokenizer", "passport",
    "authorized", "author", "model_id", "accession_number", "cik", "sha256", "status",
]  # fmt: skip


@pytest.mark.parametrize("key", SECRET_KEYS)
@pytest.mark.parametrize("content", ["short", SHA256, 12345, ["a", "b"], {"nested": "x"}, ""])
def test_the_value_of_a_secret_named_key_is_replaced_whatever_it_holds(
    key: str, content: Any
) -> None:
    assert REDACTOR.redact({key: content}) == {key: S}


@pytest.mark.parametrize("key", SECRET_KEYS)
def test_none_and_bool_under_a_secret_named_key_are_kept(key: str) -> None:
    # They cannot hold a secret, and "the key is not configured" is worth seeing.
    assert REDACTOR.redact({key: None}) == {key: None}
    assert REDACTOR.redact({key: False}) == {key: False}


@pytest.mark.parametrize("key", NON_SECRET_KEYS)
def test_identifier_keys_are_redacted_by_content_only(key: str) -> None:
    assert REDACTOR.redact({key: SHA256}) == {key: SHA256}
    assert REDACTOR.redact({key: f"x {EMAIL}"}) == {key: f"x {E}"}


def test_the_identifier_exceptions_are_configurable() -> None:
    strict = DefaultRedactor(non_secret_keys=())
    assert strict.redact({"calc_key": "gross_margin_fy", "key": "k"}) == {"calc_key": S, "key": "k"}
    relaxed = DefaultRedactor(non_secret_keys=["Cache-Key", "lookup_key"])
    assert relaxed.redact({"cache_key": "a", "lookupKey": "b", "api_key": "c"}) == {
        "cache_key": "a",
        "lookupKey": "b",
        "api_key": S,
    }


# --- pydantic models and dataclasses -------------------------------------------------------------


class _Inner(ContractModel):
    contact: str
    api_key: str


class _Outer(BaseModel):
    name: str
    inner: _Inner
    credential: SecretStr
    tags: tuple[str, ...] = ()


def test_pydantic_models_are_dumped_as_json_and_redacted() -> None:
    model = _Outer(
        name=f"issuer {CIK}",
        inner=_Inner(contact=EMAIL, api_key=FAKE_SK),
        credential=SecretStr(PLANTED),
        tags=(EMAIL, "ok"),
    )
    assert REDACTOR.redact(model) == {
        "name": f"issuer {CIK}",
        "inner": {"contact": E, "api_key": S},
        "credential": S,
        "tags": [E, "ok"],
    }


def test_contract_models_from_the_shared_kernel_are_redacted() -> None:
    payload = ErrorPayload(
        code=ErrorCode.QDRANT_UNAVAILABLE,
        retryable=True,
        user_message="The index is unavailable.",
        details={"url": f"https://user:{PLANTED}@cluster.example.test", "status": 503},
    )
    assert REDACTOR.redact(payload) == {
        "code": "QDRANT_UNAVAILABLE",
        "retryable": True,
        "user_message": "The index is unavailable.",
        "details": {"url": f"https://{S}@cluster.example.test", "status": 503},
    }


def test_root_models_are_redacted_through_their_root() -> None:
    assert REDACTOR.redact(RootModel[list[str]]([EMAIL, "x"])) == [E, "x"]
    assert REDACTOR.redact(RootModel[str](EMAIL)) == E


@dataclasses.dataclass
class _Settings:
    host: str
    password: str
    contact: str


def test_dataclasses_are_redacted_field_by_field() -> None:
    settings = _Settings(host="db.example.co", password="x", contact=EMAIL)
    assert REDACTOR.redact(settings) == {"host": "db.example.co", "password": S, "contact": E}


# --- bounded work: cycles, depth, node budget, length ----------------------------------------------


def test_cyclic_containers_do_not_recurse_forever() -> None:
    cyclic_list: list[Any] = [EMAIL]
    cyclic_list.append(cyclic_list)
    assert REDACTOR.redact(cyclic_list) == [E, CYCLE_TOKEN]

    cyclic_dict: dict[str, Any] = {"contact": EMAIL}
    cyclic_dict["self"] = cyclic_dict
    assert REDACTOR.redact(cyclic_dict) == {"contact": E, "self": CYCLE_TOKEN}

    first: dict[str, Any] = {}
    second: dict[str, Any] = {"back": first}
    first["forward"] = second
    assert REDACTOR.redact(first) == {"forward": {"back": CYCLE_TOKEN}}


def test_a_container_referenced_twice_without_a_cycle_is_redacted_twice() -> None:
    shared = {"contact": EMAIL}
    assert REDACTOR.redact([shared, shared]) == [{"contact": E}, {"contact": E}]


def test_containers_deeper_than_the_cap_become_a_marker() -> None:
    redactor = DefaultRedactor(max_depth=3)
    nested: Any = EMAIL
    for _ in range(5):
        nested = [nested, EMAIL]
    # Levels 0-2 are followed; the container at level 3 is replaced, strings never are.
    assert redactor.redact(nested) == [[[DEPTH_TOKEN, E], E], E]


def test_very_deep_nesting_does_not_exhaust_the_interpreter_stack() -> None:
    nested: Any = [PLANTED]
    for _ in range(5000):
        nested = [nested]
    redacted = REDACTOR.redact(nested)
    for _ in range(16):
        assert isinstance(redacted, list)
        redacted = redacted[0]
    assert redacted == DEPTH_TOKEN


def test_the_node_budget_bounds_the_work_of_one_call() -> None:
    redactor = DefaultRedactor(max_nodes=5)
    # The list is the first value; the sixth value exceeds the budget and the list ends there.
    assert redactor.redact([EMAIL, 1, EMAIL, None, EMAIL, 7, [EMAIL]]) == [E, 1, E, None, BUDGET_TOKEN]
    assert redactor.redact({f"k{index}": index for index in range(100)}) == {
        "k0": 0, "k1": 1, "k2": 2, "k3": 3, "k4": BUDGET_TOKEN,
    }  # fmt: skip
    # Nested containers end at the same value, from the inside out.
    assert redactor.redact([[1, [2, 3, 4, 5]], 6, 7]) == [[1, [2, BUDGET_TOKEN]]]
    # Values under secret-named keys count too, although they are never read.
    assert redactor.redact({"password": "a", "token": "b", "api_key": "c", "dsn": "d", "x": 1}) == {
        "password": S, "token": S, "api_key": S, "dsn": S, "x": BUDGET_TOKEN,
    }  # fmt: skip


def test_a_huge_container_is_cut_at_the_budget_instead_of_being_walked() -> None:
    redacted = REDACTOR.redact(list(range(1_000_000)))
    assert len(redacted) == 50_000
    assert redacted[:3] == [0, 1, 2] and redacted[-1] == BUDGET_TOKEN
    assert REDACTOR.redact(redacted) == redacted


def test_the_text_budget_bounds_the_characters_of_one_call() -> None:
    redactor = DefaultRedactor(max_chars=100, max_total_chars=250)
    text = "x" * 100
    # 100 + 100 fit; the third string exceeds 250 and the list ends there.
    assert redactor.redact([text, text, text, text, 5]) == [text, text, BUDGET_TOKEN]
    # A string longer than the cap is charged the cap, not its full length.
    long_text = "y" * 5000
    capped = "y" * 100 + "[TRUNCATED:4900]"
    assert redactor.redact([long_text, long_text, 5]) == [capped, capped, 5]
    # Mapping keys are text as well: three keys of 91 characters use up the budget.
    stem = "k" * 90
    assert redactor.redact({stem + "a": 1, stem + "b": 2, stem + "c": 3, "d": 4}) == {
        stem + "a": 1, stem + "b": 2, stem + "c": 3,
    }  # fmt: skip
    with pytest.raises(ValueError):
        DefaultRedactor(max_chars=100, max_total_chars=99)


def test_many_long_strings_are_cut_at_the_text_budget() -> None:
    text = "a@b.co " * 9000  # about 63,000 characters each, 50 of them
    redacted = REDACTOR.redact({"items": [text] * 50})
    assert len(redacted["items"]) == 4 and redacted["items"][-1] == BUDGET_TOKEN
    assert "a@b.co" not in str(redacted)
    assert REDACTOR.redact(redacted) == redacted


@pytest.mark.parametrize("budget", range(64, 640, 16))
def test_idempotence_holds_at_the_text_budget(budget: int) -> None:
    redactor = DefaultRedactor(max_chars=64, max_total_chars=budget)
    value = [
        "a@b.co " * 3, {"a@b.co": ["plain text " * 4, "+19895550143 " * 3], "note": "x" * 200},
        ("4111111111111111", "plain"), {"password": "x", "k": "a@b.co"}, "tail a@b.co", 7,
    ]  # fmt: skip
    once = redactor.redact(value)
    assert redactor.redact(once) == once
    assert redactor.redact(redactor.redact(once)) == once


def test_many_keys_that_redact_to_the_same_text_stay_distinct() -> None:
    value = {f"user{index}@example.org": index for index in range(3000)}
    redacted = REDACTOR.redact(value)
    assert len(redacted) == 3000
    assert redacted[E] == 0 and redacted[f"{E}#2"] == 1 and redacted[f"{E}#3000"] == 2999


def test_strings_longer_than_the_cap_are_cut_before_matching() -> None:
    redactor = DefaultRedactor([PLANTED], max_chars=200)
    text = "word " * 60 + PLANTED
    redacted = redactor.redact_text(text)
    assert redacted == "word " * 40 + "[TRUNCATED:132]"
    assert len(text) - 200 == 132


def test_a_configured_secret_is_never_cut_in_two_by_the_cap() -> None:
    for offset in range(1, len(PLANTED)):
        redactor = DefaultRedactor([PLANTED], max_chars=128)
        text = "x" * (128 - offset) + PLANTED + " tail " * 30
        redacted = redactor.redact_text(text)
        for size in range(6, len(PLANTED) + 1):
            assert PLANTED[:size] not in redacted, (offset, size)
        assert redacted.startswith("x" * (128 - offset))
        assert redacted.endswith("]") and "[TRUNCATED:" in redacted


def test_the_cut_backs_off_to_a_boundary_so_no_token_is_split() -> None:
    redactor = DefaultRedactor(max_chars=100)
    text = "a" * 90 + " " + FAKE_SK + " tail"
    redacted = redactor.redact_text(text)
    assert redacted == "a" * 90 + " " + f"[TRUNCATED:{len(text) - 91}]"


def test_the_redacted_body_never_exceeds_the_cap_even_when_tokens_are_longer() -> None:
    redactor = DefaultRedactor(max_chars=256)
    text = "a@b.co " * 36  # 252 characters that redact to 612
    redacted = redactor.redact_text(text)
    body, _, marker = redacted.rpartition("[TRUNCATED:")
    assert len(body) <= 256 and marker.endswith("]")
    assert "a@b.co" not in redacted
    assert redactor.redact_text(redacted) == redacted


@pytest.mark.parametrize("length", [199, 200, 201, 4000])
def test_redaction_of_long_strings_is_idempotent(length: int) -> None:
    redactor = DefaultRedactor([PLANTED], max_chars=200)
    unit = f"{EMAIL} {PLANTED} {PHONE_US} password=x "
    text = (unit * (length // len(unit) + 1))[:length]
    once = redactor.redact_text(text)
    assert redactor.redact_text(once) == once
    assert PLANTED not in once and EMAIL not in once


def test_a_forged_truncation_marker_does_not_switch_redaction_off() -> None:
    assert REDACTOR.redact_text(f"{PLANTED} {EMAIL}[TRUNCATED:5]") == f"{S} {E}[TRUNCATED:5]"


# --- idempotence -------------------------------------------------------------------------------

STRUCTURES: list[Any] = [
    {"password": "x", "items": [EMAIL, {"token": PLANTED}], PLANTED: EMAIL},
    [EMAIL, (PHONE_US, {CARD, IPV4}), {"a": {"b": {"c": [PLANTED]}}}],
    _Outer(name="n", inner=_Inner(contact=EMAIL, api_key="k"), credential=SecretStr("s")),
    _Settings(host="h", password="p", contact=EMAIL),
    {EMAIL: 1, "second@example.org": 2},
    ValueError(f"bad {PLANTED}"),
    b"bytes " + EMAIL.encode(),
    {"deep": [[[[[[EMAIL]]]]]]},
]


@pytest.mark.parametrize("value", STRUCTURES)
def test_redaction_of_structures_is_idempotent(value: Any) -> None:
    once = REDACTOR.redact(value)
    assert REDACTOR.redact(once) == once


@pytest.mark.parametrize("budget", range(1, 40))
def test_idempotence_holds_at_the_depth_and_budget_limits(budget: int) -> None:
    redactor = DefaultRedactor(max_depth=3, max_nodes=budget)
    value = [
        _Mode.dense, _Colour.contact, {"a": [EMAIL, [EMAIL, [EMAIL]]], "password": "x", 3: None},
        {EMAIL, "b", "a", 4}, RootModel[str](EMAIL), RootModel[list[int]]([1, 2]), (EMAIL, 2.5),
        _Outer(name="n", inner=_Inner(contact=EMAIL, api_key="k"), credential=SecretStr("s")),
        _Settings(host="h", password="p", contact=EMAIL), _Unprintable(), b"bytes", ValueError(EMAIL),
        deque([EMAIL, {"token": "t"}]), frozenset({1, 2, 3}), EMAIL, 7,
    ]  # fmt: skip
    once = redactor.redact(value)
    assert redactor.redact(once) == once
    assert redactor.redact(redactor.redact(once)) == once


def test_idempotence_and_no_planted_value_on_random_compositions() -> None:
    """The corpus fragments, cut and glued at random: the result is always a fixed point."""
    redactor = DefaultRedactor([*PLANTED_VALUES, SPECIAL])
    fragments = [case[0] for case in POSITIVE] + [text for text in NEGATIVE if text]
    glue = [" ", "", ",", ", ", ";", "\n", "=", ":", ": ", '"', "'", "/", "-", ".", "&", "(", ")",
            "[", "]", "{", "}", "|", "\t", " is ", "@", "+", "%", "#", "<", ">", "\\n", "::"]  # fmt: skip
    rng = random.Random(20261125)
    for _ in range(4000):
        parts: list[str] = []
        for _ in range(rng.randint(1, 6)):
            fragment = rng.choice(fragments)
            if rng.random() < 0.2 and len(fragment) > 4:
                start = rng.randrange(len(fragment))
                fragment = fragment[start : rng.randrange(start, len(fragment) + 1)]
            parts += [fragment, rng.choice(glue)]
        text = "".join(parts)
        once = redactor.redact_text(text)
        assert redactor.redact_text(once) == once, text
        assert once != UNSUPPORTED_TOKEN, text
        for planted in (*PLANTED_VALUES, SPECIAL):
            assert planted not in once, text


def test_values_that_directly_follow_each_other_are_all_redacted() -> None:
    # One pass over the text would miss the second value of each pair (see ``_apply_rules``).
    # ``.+c`` is a valid local part, so the second address takes the separator with it.
    assert REDACTOR.redact_text("a@b.org.+c@d.net") == f"{E}{E}"
    assert REDACTOR.redact_text("a@b.org/c@d.net") == f"{E}/{E}"
    assert REDACTOR.redact_text("+19895550143+442079460958") == "[REDACTED:PHONE]" * 2
    assert REDACTOR.redact_text("+19895550143.4111111111111111") == (
        "[REDACTED:PHONE].[REDACTED:NUMBER]"
    )


def test_a_chain_that_does_not_settle_is_replaced_as_a_whole() -> None:
    """Each pass can reach one more directly adjacent value; after six passes the text is blanked.

    Returning the partly redacted text instead would leave the rest of the chain in place.
    """
    phone = "+19895550143"
    assert REDACTOR.redact_text(phone * 5) == "[REDACTED:PHONE]" * 5
    for count in (6, 7, 40):
        redacted = REDACTOR.redact_text(phone * count)
        assert redacted == UNSUPPORTED_TOKEN
        assert REDACTOR.redact_text(redacted) == redacted
    assert REDACTOR.redact_text(" ".join([phone] * 40)) == " ".join(["[REDACTED:PHONE]"] * 40)


# --- the redactor does not render what it holds -----------------------------------------------------


def test_repr_and_attribute_dumps_never_show_configured_values() -> None:
    redactor = DefaultRedactor(PLANTED_VALUES)
    assert repr(redactor) == (
        "DefaultRedactor(secret_values=<3 configured>, max_chars=65536, max_depth=16, "
        "max_nodes=50000, max_total_chars=262144)"
    )
    assert str(redactor) == repr(redactor)
    assert not hasattr(redactor, "__dict__")
    with pytest.raises(TypeError):
        vars(redactor)
    for planted in PLANTED_VALUES:
        assert planted not in repr(redactor)


def test_secret_values_may_be_given_as_secret_str() -> None:
    redactor = DefaultRedactor([SecretStr(PLANTED)])
    assert redactor.redact_text(f"x {PLANTED}") == f"x {S}"


def test_constructor_rejects_misuse() -> None:
    with pytest.raises(TypeError):
        DefaultRedactor(PLANTED)  # one string would be read as an iterable of characters
    with pytest.raises(TypeError):
        DefaultRedactor([b"bytes-are-not-text"])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        DefaultRedactor(max_chars=10)
    with pytest.raises(ValueError):
        DefaultRedactor(max_depth=0)
    with pytest.raises(ValueError):
        DefaultRedactor(max_nodes=0)


def test_constructor_errors_do_not_echo_the_values() -> None:
    with pytest.raises(TypeError) as caught:
        DefaultRedactor(PLANTED)
    assert PLANTED not in str(caught.value)
