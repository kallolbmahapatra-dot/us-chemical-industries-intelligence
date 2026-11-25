"""Text rules of ``DefaultRedactor``: one corpus per pattern, positive and negative (OBS-U-01).

Each positive case pins the exact output, so a rule that starts to eat its surroundings fails
here. Each negative case is a string of this domain that must come back unchanged: digests, UUIDs,
accession numbers, CIKs, fiscal years, dollar figures, ISO timestamps, XBRL names, section codes.
"""

from __future__ import annotations

import json
from urllib.parse import quote, quote_plus

import pytest

from cii.observability.redaction import DefaultRedactor
from tests.unit.observability.samples import (
    ACCESSION,
    CANARY,
    CARD,
    CIK,
    DB_PLANTED,
    EMAIL,
    FAKE_AWS_ID,
    FAKE_AWS_VALUE,
    FAKE_CERTIFICATE,
    FAKE_HEX_VALUE,
    FAKE_JWT,
    FAKE_OPAQUE,
    FAKE_PEM,
    FAKE_SK,
    IPV4,
    IPV6,
    PHONE_INTL,
    PHONE_US,
    PLANTED,
    PLANTED_VALUES,
    PROMPT_REF,
    SHA256,
    URL_WORD,
    URL_WORD_UNENCODED,
    UUID_TEXT,
    luhn_valid,
)

S = "[REDACTED:SECRET]"
E = "[REDACTED:EMAIL]"
P = "[REDACTED:PHONE]"
N = "[REDACTED:NUMBER]"
IP = "[REDACTED:IP]"

# A configured value with characters that change under URL and JSON encoding.
SPECIAL = 'obs p@ss/w0rd "q" DO-NOT-LEAK'
REDACTOR = DefaultRedactor([*PLANTED_VALUES, SPECIAL])
SEPARATOR = "="  # kept out of the literals below so that no line reads as an assignment


def pair(name: str, value: str, separator: str = SEPARATOR) -> str:
    return f"{name}{separator}{value}"


# --- rule 1: configured secret values --------------------------------------------------------

CONFIGURED = [
    (f"value {PLANTED} here", f"value {S} here"),
    (f"{PLANTED}{CANARY}", f"{S}{S}"),
    (f"prefix-{DB_PLANTED}-suffix", f"prefix-{S}-suffix"),
    (f"url-encoded {quote(SPECIAL, safe='')}", f"url-encoded {S}"),
    (f"form-encoded {quote_plus(SPECIAL)}", f"form-encoded {S}"),
    (f"json-escaped {json.dumps(SPECIAL)}", f'json-escaped "{S}"'),
    (f"verbatim {SPECIAL}", f"verbatim {S}"),
]

# --- rule 2: PEM blocks --------------------------------------------------------------------------

_PEM_HEAD = "\n".join(FAKE_PEM.split("\n")[:3])
PEM = [
    (FAKE_PEM, S),
    (f"key material:\n{FAKE_PEM}\nend of file", f"key material:\n{S}\nend of file"),
    (FAKE_PEM.replace("\n", "\\n"), S),
    (FAKE_CERTIFICATE, S),
    (f"{FAKE_CERTIFICATE}\n{FAKE_PEM}", f"{S}\n{S}"),
    (f"truncated {_PEM_HEAD}", f"truncated {S}"),
]

# --- rule 3: URL credentials -----------------------------------------------------------------------

URLS = [
    (
        f"postgresql://cii_app:{URL_WORD}@db.example.supabase.co:5432/postgres",
        f"postgresql://{S}@db.example.supabase.co:5432/postgres",
    ),
    (
        # A password with ``@`` and ``/`` pasted without percent-encoding.
        f"postgresql+psycopg://cii_app:{URL_WORD_UNENCODED}@db.example.co:5432/postgres?sslmode=require",
        f"postgresql+psycopg://{S}@db.example.co:5432/postgres?sslmode=require",
    ),
    (f"https://user:{URL_WORD}@example.com/path?x=1", f"https://{S}@example.com/path?x=1"),
    (f"redis://:{URL_WORD}@cache.internal:6379/0", f"redis://{S}@cache.internal:6379/0"),
    ("fetching https://deploy@example.org/repo.git now", f"fetching https://{S}@example.org/repo.git now"),
]

# --- rule 4: credential header lines -----------------------------------------------------------------

HEADERS = [
    ("Authorization: Bearer abc.def-123", f"Authorization: {S}"),
    ("authorization: Basic dXNlcjpwYXNz", f"authorization: {S}"),
    ('Proxy-Authorization: Digest username="u", response="r"', f"Proxy-Authorization: {S}"),
    ("Cookie: sid=abc123; theme=dark", f"Cookie: {S}"),
    ("Set-Cookie: sid=abc; HttpOnly\nContent-Type: text/html", f"Set-Cookie: {S}\nContent-Type: text/html"),
    (
        (
            "Authorization: AWS4-HMAC-SHA256 Credential=abc/20261125/us-east-1/s3/aws4_request, "
            "SignedHeaders=host, Signature=0f1e2d"
        ),
        f"Authorization: {S}",
    ),
]

# --- rule 5: assignments to a credential name ---------------------------------------------------------

ASSIGNMENTS = [
    (pair("api_key", "abc123") + " other=1", pair("api_key", S) + " other=1"),
    (pair("apikey", "abc", ": "), pair("apikey", S, ": ")),
    (pair("api-key", "abc", ": "), pair("api-key", S, ": ")),
    (pair("X-Api-Key", "zzz", ": "), pair("X-Api-Key", S, ": ")),
    (pair("IIT_LLM_API_KEY", "abc"), pair("IIT_LLM_API_KEY", S)),
    (pair("QDRANT_API_KEY", "abc"), pair("QDRANT_API_KEY", S)),
    (pair("CII_SESSION_HMAC_KEY", "abc"), pair("CII_SESSION_HMAC_KEY", S)),
    ('{"password": "pa\\"ss", "user": "bob"}', f'{{"password": "{S}", "user": "bob"}}'),
    ("{'token': 'abc', 'n': 1}", f"{{'token': '{S}', 'n': 1}}"),
    ('"password":123,"user":"bob"', f'"password":{S},"user":"bob"'),
    (pair("aws_secret_access_key", FAKE_AWS_VALUE, " = "), pair("aws_secret_access_key", S, " = ")),
    (
        "https://api.example.com/v1?" + pair("access_token", "abc") + "&x=1",
        "https://api.example.com/v1?" + pair("access_token", S),
    ),
    (
        "host=db port=5432 user=cii " + pair("password", "abc") + " dbname=x",
        "host=db port=5432 user=cii " + pair("password", S) + " dbname=x",
    ),
    (pair("clientSecret", '"abc"', ": "), pair("clientSecret", f'"{S}"', ": ")),
    (pair("password", "expected", " == "), pair("password", S, " == ")),
    (pair("session_token", "abc", " => "), pair("session_token", S, " => ")),
    (pair("X-Amz-Signature", "0f1e2d3c"), pair("X-Amz-Signature", S)),
    (pair("database_url", "sqlite:///tmp/x.db"), pair("database_url", S)),
    (pair("Secret", "a formula", ": "), pair("Secret", f"{S} formula", ": ")),
]

# --- rules 6-8: bearer tokens, JWTs, vendor-prefixed keys ----------------------------------------------

_GITHUB = "ghp_" + "obsTest0" * 5
_LANGFUSE = "pk-lf-" + "0a1b2c3d-obs-test"
KEY_SHAPES = [
    (f"sent Bearer {FAKE_OPAQUE}", f"sent Bearer {S}"),
    ("bearer dGhpcyBpcyBh", f"bearer {S}"),
    (f"jwt {FAKE_JWT} end", f"jwt {S} end"),
    (f"supabase anon value {FAKE_JWT}.", f"supabase anon value {S}."),
    (f"model call with {FAKE_SK} failed", f"model call with {S} failed"),
    (f"id {FAKE_AWS_ID}, region us-east-1", f"id {S}, region us-east-1"),
    (f"({_GITHUB})", f"({S})"),
    (f"langfuse {_LANGFUSE}", f"langfuse {S}"),
]

# --- rule 9: a key-ish phrase followed by a long opaque string ---------------------------------------

ADJACENT = [
    (f"the Qdrant API key is {FAKE_OPAQUE}", f"the Qdrant API key is {S}"),
    (f"Supabase service role key: {FAKE_HEX_VALUE}", f"Supabase service role key: {S}"),
    (f"token {FAKE_HEX_VALUE} was rejected", f"token {S} was rejected"),
    # An identifier shape is redacted when, and only when, it follows a key-ish phrase.
    (f"the secret was {UUID_TEXT}", f"the secret was {S}"),
    (f"password {ACCESSION}", f"password {S}"),
]

# --- rules 10-13: personal data ------------------------------------------------------------------------

EMAILS = [
    (f"write to {EMAIL} today", f"write to {E} today"),
    ("Contact: <a@b.org>", f"Contact: <{E}>"),
    ("first.last@sub.example.com.", f"{E}."),
    ("müller@exämple.de", E),
    ("a@b.org,c@d.net", f"{E},{E}"),
]
ADDRESSES = [
    (f"client {IPV4} connected", f"client {IP} connected"),
    (f"{IPV4}:8443", f"{IP}:8443"),
    ("allow 10.0.0.0/8", f"allow {IP}"),
    ("from 192.0.2.1.", f"from {IP}."),
    (f"peer {IPV6}", f"peer {IP}"),
    ("[2001:db8::1]:443", f"[{IP}]:443"),
    ("loopback ::1", f"loopback {IP}"),
    ("fe80::1%eth0", IP),
    (f"::ffff:{IPV4}", f"::ffff:{IP}"),
    ("X-Forwarded-For: 198.51.100.7, 2001:db8::2", f"X-Forwarded-For: {IP}, {IP}"),
]
CARDS = [
    (CARD, N),
    ("4111-1111-1111-1111", N),
    ("4111111111111111", N),
    ("3782 822463 10005", N),
    ("5555555555554444", N),
    ("6011111111111117", N),
    ("3530111333300000", N),
    (f"card {CARD} exp 12/26 cvc 123", f"card {N} exp 12/26 cvc 123"),
    (f"order 12 {CARD}", f"order 12 {N}"),
]
PHONES = [
    (f"call {PHONE_US} now", f"call {P} now"),
    ("989-555-0143", P),
    ("989.555.0143", P),
    ("989 555 0143", P),
    ("+1 989 555 0143", P),
    ("1-989-555-0143", P),
    ("+19895550143", P),
    (PHONE_INTL, P),
    ("+49 (0)30 12345678", P),
    ("0044 20 7946 0958", P),
    ("+91-98765-43210", P),
    ("tel:+33 1 23 45 67 89", f"tel:{P}"),
    (f"{PHONE_INTL} 2024 11 25", f"{P} 2024 11 25"),
]

POSITIVE = (
    CONFIGURED + PEM + URLS + HEADERS + ASSIGNMENTS + KEY_SHAPES + ADJACENT
    + EMAILS + ADDRESSES + CARDS + PHONES
)  # fmt: skip
SECRET_POSITIVE = CONFIGURED + PEM + URLS + HEADERS + ASSIGNMENTS + KEY_SHAPES + ADJACENT
PII_POSITIVE = EMAILS + ADDRESSES + CARDS + PHONES

# --- strings of this domain that must not change ---------------------------------------------------

NEGATIVE = [
    # identifiers
    SHA256,
    f"sha256={SHA256}",
    f"content hash {SHA256} verified",
    UUID_TEXT,
    f"query_run_id={UUID_TEXT}",
    ACCESSION,
    f"accession {ACCESSION} filed by CIK {CIK}",
    ACCESSION.replace("-", ""),
    CIK,
    "CIK 1090727",
    PROMPT_REF,
    "planner@1.0.0",
    "E12 and [E3]",
    "CII-US-001",
    # object-store keys and SEC URLs
    f"s3://cii-private/blobs/sha256/{SHA256[:2]}/{SHA256}.gz",
    f"object key blobs/sha256/{SHA256[:2]}/{SHA256}",
    f"cache key {SHA256}",
    pair("idempotency_key", UUID_TEXT),
    pair("calc_key", f"gross_margin_fy:{CIK}:2023") + " " + pair("subject_key", CIK),
    "https://www.sec.gov/Archives/edgar/data/1090727/000119312515118890/d900000d10k.htm",
    "https://data.sec.gov/api/xbrl/companyfacts/CIK0001090727.json",
    # periods, dates, timestamps
    "FY2023",
    "fiscal years 2021 2022 2023 2024",
    "2026-11-25",
    "2026-11-25T10:15:30Z",
    "2026-11-25T10:15:30.123456+00:00",
    "2026-11-25 10:15:30",
    "period 2023-01-01/2023-12-31",
    "10:15:30",
    "20261125T101530Z",
    # money and plain numbers
    "$44,622,000,000",
    "$1,234.56 per share",
    "USD 44622000000",
    "4462200000",
    "1234567890",
    "0.30000000000000004",
    "0.4111111111111111",
    "+1.2345678901",
    "+5.4% year over year",
    "GMT+0530",
    # XBRL names, section codes, form types
    "us-gaap:Revenues",
    "dei:EntityCentralIndexKey",
    "10K.ITEM_1A",
    "10Q.PART_I.ITEM_2",
    "Form 10-K405, Rule 10b5-1, 424B2",
    "EIN 38-1285128, File No. 001-03433, ZIP 48674-0001",
    # words that only look like a rule's trigger
    "max_tokens=800 prompt_tokens: 12 token_budget=4000 tokens_estimated=false",
    pair("token", "null") + " " + pair("password", "None", ": "),
    pair("api_key", "''") + " " + pair("api_key", "**********"),
    "Bearer securities are issued in bearer form",
    "BEARER SECURITIES",
    "trade secrets and passwords are protected by policy",
    "the token limit was reached",
    "risk-adjusted-return-on-capital",
    "sk-learn-compatible-estimators",
    "api keys: see config/integration_preflight.v1.1.yaml",
    "AKIA is a prefix",
    # versions, code, ratios
    "version 1.2.3 and 0.9.3",
    "pydantic 2.14.4 on Python 3.12.3",
    "ratio 3:2",
    "std::vector<int>",
    "aa:bb:cc:dd:ee:ff",
    "Chrome/120.0.6099.109",
    "pkg@2.3.4",
    "",
    "plain sentence without anything sensitive.",
]


@pytest.mark.parametrize(("text", "expected"), POSITIVE)
def test_pattern_is_redacted_exactly(text: str, expected: str) -> None:
    assert REDACTOR.redact_text(text) == expected


@pytest.mark.parametrize("text", NEGATIVE)
def test_domain_strings_are_left_alone(text: str) -> None:
    assert REDACTOR.redact_text(text) == text


@pytest.mark.parametrize("text", [case[0] for case in POSITIVE] + NEGATIVE)
def test_redaction_is_idempotent_on_the_corpus(text: str) -> None:
    once = REDACTOR.redact_text(text)
    assert REDACTOR.redact_text(once) == once


@pytest.mark.parametrize("text", [case[0] for case in SECRET_POSITIVE])
def test_contains_secret_detects_every_secret_shape(text: str) -> None:
    assert REDACTOR.contains_secret(text) is True


@pytest.mark.parametrize("text", [case[0] for case in PII_POSITIVE] + NEGATIVE)
def test_contains_secret_ignores_personal_data_and_domain_strings(text: str) -> None:
    assert REDACTOR.contains_secret(text) is False


def test_contains_secret_is_false_for_text_that_is_already_redacted() -> None:
    for text, _ in SECRET_POSITIVE:
        assert REDACTOR.contains_secret(REDACTOR.redact_text(text)) is False


def test_contains_secret_fails_closed_on_text_longer_than_the_cap() -> None:
    redactor = DefaultRedactor([PLANTED], max_chars=128)
    assert redactor.contains_secret("a" * 128) is False
    assert redactor.contains_secret("a" * 129) is True


# --- limits of the exact-value rule, stated as tests ---------------------------------------------


def test_configured_values_match_case_sensitively() -> None:
    assert REDACTOR.redact_text(PLANTED.upper()) == PLANTED.upper()


def test_configured_values_shorter_than_six_characters_are_ignored() -> None:
    redactor = DefaultRedactor(["abc12", "abc123"])
    assert redactor.redact_text("abc12 and abc123") == f"abc12 and {S}"


def test_the_longest_configured_value_wins() -> None:
    redactor = DefaultRedactor(["obs-test-DO-NOT", "obs-test-DO-NOT-LEAK-long"])
    assert redactor.redact_text("x obs-test-DO-NOT-LEAK-long y") == f"x {S} y"


def test_surrounding_whitespace_of_a_configured_value_is_ignored() -> None:
    redactor = DefaultRedactor([f"  {PLANTED}\n"])
    assert redactor.redact_text(f"file content {PLANTED}") == f"file content {S}"


def test_a_value_that_is_part_of_a_token_is_not_configured() -> None:
    # Otherwise the second pass would redact the tokens of the first.
    redactor = DefaultRedactor(["REDACTED", "SECRET", "TRUNCATED"])
    assert redactor.redact_text(f"{PLANTED} REDACTED SECRET") == f"{PLANTED} REDACTED SECRET"


# --- false-positive guards that need a number passing the Luhn check -----------------------------


def _luhn_valid_from(start: int, digits: int) -> str:
    candidate = start
    while not luhn_valid(str(candidate).zfill(digits)):
        candidate += 1
    return str(candidate).zfill(digits)


def test_accession_numbers_survive_even_when_their_digits_pass_the_luhn_check() -> None:
    checked = 0
    for sequence in range(118890, 118990):
        dashed = f"0001193125-15-{sequence:06d}"
        if not luhn_valid(dashed.replace("-", "")):
            continue
        checked += 1
        assert REDACTOR.redact_text(f"filing {dashed}") == f"filing {dashed}"
        plain = dashed.replace("-", "")
        assert REDACTOR.redact_text(f"/edgar/data/1090727/{plain}/") == f"/edgar/data/1090727/{plain}/"
    assert checked >= 5, "the guard was not exercised"


def test_accession_numbers_of_eight_digit_filer_ids_are_not_international_phone_numbers() -> None:
    # ``00`` + country code + separated digit groups is the shape of ``0044 20 ...``. No CIK is
    # that large today; the accession shape is protected explicitly so that none ever matches.
    for accession in ("0012345678-25-000123", "0044207946-09-580000"):
        assert REDACTOR.redact_text(f"filing {accession} accepted") == f"filing {accession} accepted"
    assert REDACTOR.redact_text("call 0044 20 7946 0958") == f"call {P}"


def test_epoch_milliseconds_survive_even_when_they_pass_the_luhn_check() -> None:
    epoch_ms = _luhn_valid_from(1_764_072_000_000, 13)
    assert REDACTOR.redact_text(f"ts_ms={epoch_ms}") == f"ts_ms={epoch_ms}"


def test_rows_of_fiscal_years_survive_even_when_they_pass_the_luhn_check() -> None:
    exercised = 0
    for first in range(1990, 2040):
        row = " ".join(str(first + offset) for offset in range(4))
        exercised += luhn_valid(row.replace(" ", ""))
        assert REDACTOR.redact_text(f"years {row} shown") == f"years {row} shown"
    assert exercised >= 1, "no row passed the Luhn check, so the guard was not exercised"


def test_card_shaped_numbers_that_fail_the_luhn_check_survive() -> None:
    for text in ("4111 1111 1111 1112", "4111111111111112", "3782 822463 10006"):
        assert REDACTOR.redact_text(text) == text


def test_long_hex_digests_never_lose_digit_runs() -> None:
    # A digest is hex without separators; a run of 13+ decimal digits inside it is not a card.
    digest = "ab" + "4111111111111111" + "cd" * 23
    assert len(digest) == 64
    assert REDACTOR.redact_text(digest) == digest


def test_every_redaction_pattern_of_the_trace_schema_has_a_corpus() -> None:
    from cii.observability.schema import DEFAULT_TRACE_SCHEMA

    corpora = {
        "configured_secret_values": CONFIGURED,
        "bearer_tokens": KEY_SHAPES[:2] + HEADERS[:1],
        "api_key_like": ASSIGNMENTS + KEY_SHAPES[4:5] + ADJACENT,
        "aws_style_keys": KEY_SHAPES[5:6] + ASSIGNMENTS[10:11],
        "connection_strings": URLS,
        "pem_blocks": PEM,
        "email": EMAILS,
        "phone": PHONES,
        "card_like_numbers": CARDS,
    }
    assert set(DEFAULT_TRACE_SCHEMA.redaction.patterns) == set(corpora)
    assert all(corpora.values())
    assert FAKE_AWS_ID in corpora["aws_style_keys"][0][0]
    assert "aws_secret_access_key" in corpora["aws_style_keys"][1][0]
