"""Obviously fake secrets, personal data and domain identifiers for the observability tests.

Every credential-shaped value is assembled at run time from harmless pieces, so that no line of
this repository looks like a credential to a secret scanner (SEC-T-11). None of them was ever
valid anywhere.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

# Planted values, in the style of tests/helpers.py.
PLANTED = "obs-test-secret-DO-NOT-LEAK-91aa"
CANARY = "obs-test-canary-DO-NOT-LEAK-c4f7"
DB_PLANTED = "obs-test-db-password-DO-NOT-LEAK-5e2d"
PLANTED_VALUES = (PLANTED, CANARY, DB_PLANTED)


def _segment(document: dict[str, Any]) -> str:
    raw = json.dumps(document, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


FAKE_JWT = ".".join(
    (
        _segment({"alg": "HS256", "typ": "JWT"}),
        _segment({"sub": "obs-test", "role": "service_role"}),
        "obsTest" + "Signature0000DoNotLeak1111",
    )
)
FAKE_AWS_ID = "AKIA" + "OBS7TEST7DONOT77"
FAKE_AWS_VALUE = "obsTest/DoNotLeak+" + "0123456789abcdefABCDEF"
FAKE_SK = "sk-" + "obsTest0DoNotLeak0000abcd"
FAKE_OPAQUE = "obsTest" + "9fQ2kLmN8pR5sT7vX1zA3bC"
FAKE_HEX_VALUE = "0f1e2d3c4b5a69788796a5b4c3d2e1f0" * 2
_BASE64_LINE = base64.b64encode(b"obs-test DO NOT LEAK " * 3).decode()


def fake_pem(label: str) -> str:
    body = "\n".join([_BASE64_LINE] * 3)
    return "-----BEGIN " + label + "-----\n" + body + "\n-----END " + label + "-----"


FAKE_PEM = fake_pem("PRIVATE" + " KEY")
FAKE_CERTIFICATE = fake_pem("CERTIFICATE")
# Passwords for URL userinfo. They are not configured anywhere: only the URL shape gives them away.
URL_WORD = "hunter2"
URL_WORD_UNENCODED = "p@ss/w0rd"

# Personal data (RFC 2606 domains, RFC 5737 / 3849 addresses, 555 numbers, scheme test cards).
EMAIL = "jane.doe+filings@example.co.uk"
PHONE_US = "(989) 555-0143"
PHONE_INTL = "+44 20 7946 0958"
CARD = "4111 1111 1111 1111"
IPV4 = "203.0.113.42"
IPV6 = "2001:db8:85a3::8a2e:370:7334"
PII_VALUES = (EMAIL, PHONE_US, PHONE_INTL, CARD, IPV4, IPV6)

# Domain identifiers that redaction must leave alone.
SHA256 = hashlib.sha256(b"cii observability test").hexdigest()
UUID_TEXT = "550e8400-e29b-41d4-a716-446655440000"
ACCESSION = "0001193125-15-118890"
CIK = "0001090727"
PROMPT_REF = "synthesis_p3@1.2.0#" + SHA256


def luhn_valid(digits: str) -> bool:
    """Independent Luhn implementation, so tests do not reuse the code under test."""
    total = 0
    for position, character in enumerate(digits[::-1]):
        value = int(character)
        if position % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0
