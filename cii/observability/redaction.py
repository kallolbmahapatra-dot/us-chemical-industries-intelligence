"""Redaction of secrets and personal data (K §4, §7; L §7.2; ``trace_schema.v1.0`` ``redaction``).

One ``Redactor`` serves the log filter, the tracing facade and the output guard, so a value is
masked the same way wherever it would be written (K §7). Replacement tokens follow the trace
schema: ``[REDACTED:{kind}]`` with the kinds ``SECRET``, ``EMAIL``, ``PHONE``, ``NUMBER`` and,
added here for visitor network addresses (ADR-0017 D-01), ``IP``.

What is guaranteed
    * Every configured secret value of at least ``MIN_SECRET_CHARS`` characters is replaced
      wherever it occurs as a case-sensitive substring: verbatim, percent-encoded or JSON-escaped.
    * The patterns listed in ``DefaultRedactor`` are replaced in every string that is reached, and
      the value of a mapping key that names a secret is replaced whatever it holds.
    * No reversible mapping is kept: the redacted value is the only output, and nothing about a
      match (its text, its position, a hash of it) is stored anywhere.
    * Work is bounded: strings are cut at ``max_chars`` before any pattern runs, containers are
      followed ``max_depth`` levels deep, ``max_nodes`` values and ``max_total_chars`` characters
      of text in total, and a container that contains itself is not followed twice. Every pattern
      is linear in the length of the text.
      Two steps happen before those bounds apply and cost what the object makes them cost:
      ``model_dump`` of a pydantic model and ``str()`` of an object of an unknown type.
    * ``redact(redact(x)) == redact(x)``: the text rules are repeated until the text no longer
      changes, so the result is a fixed point; text that has not settled after six passes is
      replaced as a whole by ``[REDACTED:UNSUPPORTED]``.

What is not guaranteed (known false negatives)
    * Redaction is pattern matching. A secret that is not configured and has neither a
      recognisable shape nor a neighbouring key name (a bare opaque string, a password in a
      sentence) passes through. So does a configured secret in another encoding (base64, hex,
      changed case, split across two strings) and any configured value shorter than
      ``MIN_SECRET_CHARS``.
    * Numbers passed as ``int`` or ``float`` are returned unchanged: only text is inspected.
    * An unquoted assigned value ends at the next whitespace: of ``password: two words`` only
      ``two`` is replaced. Credentials in XML elements (``<password>x</password>``) are not
      recognised.
    * Personal data other than e-mail addresses, phone numbers, card-like numbers and IP addresses
      (names, postal addresses, national identity numbers) is not detected.
    * Phone numbers are recognised in North American formats with separators and in international
      notation starting with ``+`` or ``00``. Ten bare digits, a national format of another
      country, and numbers with dots after a ``+`` country code other than ``+1`` are not: those
      shapes are indistinguishable from XBRL values, CIKs and decimals.
    * Card-like numbers must start with 2-6 (the payment-card ranges), be unseparated or grouped
      by single spaces or hyphens as cards are printed, and pass the Luhn check. Other issuer
      ranges, other separators, and an unseparated number directly after ``<digit>.`` (read as a
      decimal fraction) are not detected.
    * E-mail addresses with a quoted local part or without a dotted domain (``user@localhost``),
      and IP addresses in non-standard notation (leading zeros, integers), are not detected.
    * A structural secret that the length cap cuts in two can leave a prefix shorter than the
      pattern's minimum length. A configured secret value is never cut: the cut moves before it.

Accepted false positives
    * Four dotted numbers below 256 read as an IPv4 address (a four-part version ``1.0.0.1``), and
      a valid compressed IPv6 form reads as an address (``dead::beef``).
    * Four space-separated four-digit numbers that start with 2-6 and pass the Luhn check read as
      a card number (about one row in ten of such a table), and ``NNN NNN NNNN`` reads as a phone
      number.
    * The word after ``secret:``, ``token:`` or ``password:`` in prose is replaced, a line that
      starts ``Authorization: <scheme>`` or ``Cookie:`` is replaced to its end, and any long
      generated-looking string directly after a key-ish phrase is replaced, including a digest or
      an accession number.

The instance necessarily holds the configured secret values in memory in order to match them. It
never renders them: ``repr`` shows only how many are configured, and the class has no
``__dict__`` for a debugger dump or ``vars()`` to print.
"""

from __future__ import annotations

import bisect
import dataclasses
import ipaddress
import json
import re
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from enum import Enum
from typing import Any, Final
from urllib.parse import quote, quote_plus

from pydantic import BaseModel, SecretBytes, SecretStr

REDACTION_TEMPLATE: Final = "[REDACTED:{kind}]"  # trace_schema.v1.0 ``redaction.replacement``


def redaction_token(kind: str) -> str:
    """The replacement token for ``kind`` (``SECRET``, ``EMAIL``, ...)."""
    return REDACTION_TEMPLATE.format(kind=kind)


SECRET_TOKEN: Final = redaction_token("SECRET")
EMAIL_TOKEN: Final = redaction_token("EMAIL")
PHONE_TOKEN: Final = redaction_token("PHONE")
NUMBER_TOKEN: Final = redaction_token("NUMBER")
IP_TOKEN: Final = redaction_token("IP")
# Structural markers: nothing was matched, the value was not followed.
DEPTH_TOKEN: Final = redaction_token("DEPTH")
CYCLE_TOKEN: Final = redaction_token("CYCLE")
BUDGET_TOKEN: Final = redaction_token("BUDGET")
UNSUPPORTED_TOKEN: Final = redaction_token("UNSUPPORTED")
ALL_TOKENS: Final = (
    SECRET_TOKEN, EMAIL_TOKEN, PHONE_TOKEN, NUMBER_TOKEN, IP_TOKEN,
    DEPTH_TOKEN, CYCLE_TOKEN, BUDGET_TOKEN, UNSUPPORTED_TOKEN,
)

MIN_SECRET_CHARS: Final = 6
DEFAULT_MAX_CHARS: Final = 64 * 1024
DEFAULT_MAX_DEPTH: Final = 16
DEFAULT_MAX_NODES: Final = 50_000
DEFAULT_MAX_TOTAL_CHARS: Final = 4 * DEFAULT_MAX_CHARS
# Mapping keys that end in ``_key`` and are identifiers, not credentials. ``calc_key`` and
# ``subject_key`` are attributes of the trace schema itself; the others are column and contract
# names of E and F. Without this list the ``_key`` suffix rule would blank them.
DEFAULT_NON_SECRET_KEYS: Final = frozenset({
    "calc_key", "input_calc_key", "subject_key", "idempotency_key", "object_key", "row_key",
    "template_key", "content_address_key", "storage_key", "cache_key", "primary_key",
    "foreign_key", "sort_key", "partition_key", "dedupe_key",
})

_TRUNCATION_MARKER = "[TRUNCATED:{dropped}]"
_TRAILING_MARKER = re.compile(r"\[TRUNCATED:(\d{1,12})\]\Z")
_MAX_RECUT = 3
_MAX_PASSES = 6
_BACK_OFF_CHARS = 512
_TOKEN_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-+/=.~%")

# --- secrets: structural patterns ---------------------------------------------------------------

_PEM_MARKER = re.compile(r"-----(BEGIN|END) ([A-Z0-9 ]{1,64})-----")
# What follows an unterminated BEGIN line: base64, whitespace and escaped line breaks.
_PEM_BODY = re.compile(r"(?:[A-Za-z0-9+/=\s]|\\[nrt])*")

# ``scheme://userinfo@host``. The general form stops at the first ``/``, ``?`` or ``#`` as RFC 3986
# requires. Connection-string schemes take everything up to the LAST ``@`` of the token, because
# a database password is often pasted without percent-encoding its ``/`` or ``@``.
_URL_USERINFO = re.compile(r"\b([A-Za-z][A-Za-z0-9+.\-]{1,31}://)([^\s/?#@'\"<>]{1,1024})@")
_DSN_USERINFO = re.compile(
    r"\b((?:postgres(?:ql)?|mysql|mariadb|redis|rediss|amqp|amqps|mongodb|mssql|oracle"
    r"|cockroachdb|clickhouse)(?:\+[A-Za-z0-9_]+)?://)([^\s'\"<>]{1,2048})@",
    re.IGNORECASE,
)

_AUTH_SCHEMES = (
    r"(?:Bearer|Basic|Digest|Token|Negotiate|NTLM|ApiKey|Api-Key|OAuth|Hawk|Signature"
    r"|AWS4-HMAC-SHA256|AWS)"
)
# An unquoted HTTP credential header: everything to the end of the line belongs to it.
_AUTH_HEADER = re.compile(
    rf"(?<![A-Za-z0-9])((?:proxy-)?authorization\s*[:=]\s*){_AUTH_SCHEMES}\s+[^\r\n]+",
    re.IGNORECASE,
)
_COOKIE_HEADER = re.compile(
    r"(?<![A-Za-z0-9])((?:set-)?cookie\s*[:=]\s*)(?![\"'])([^\r\n]+)", re.IGNORECASE
)

# Names whose assigned value is a credential. The name must END the identifier, so ``max_tokens``,
# ``token_budget`` and ``prompt_tokens`` are not matched.
_ASSIGN_CORE = (
    r"api[_\-]?key|apikey|access[_\-]?key(?:[_\-]?id)?|secret[_\-]?access[_\-]?key"
    r"|secret[_\-]?key|private[_\-]?key|signing[_\-]?key|hmac[_\-]?key|encryption[_\-]?key"
    r"|master[_\-]?key|service[_\-]?role(?:[_\-]?key)?|anon[_\-]?key|auth[_\-]?key"
    r"|license[_\-]?key|client[_\-]?secret|secret|pass(?:word|wd|phrase|code)(?:[_\-]?hash)?"
    r"|pwd|(?:access|refresh|id|auth|session|bearer|csrf|xsrf|api|security)[_\-]?token|token"
    r"|authorization|credentials?|signature|dsn|database[_\-]?url|connection[_\-]?string"
    r"|conn[_\-]?str|cookie"
)
_ASSIGNMENT = re.compile(
    # A quoted name is delimited by its quotes; an unquoted one must start an identifier.
    r"(?P<q>[\"'])?(?(q)|(?<![A-Za-z0-9_.\-]))"
    r"(?P<name>(?:[A-Za-z0-9]+[_.\-])*(?:" + _ASSIGN_CORE + r"))(?(q)(?P=q))"
    r"(?P<sep>\s*(?:=>|:=|={1,3}|:)\s*)"
    # An already redacted value first: it must match exactly, or a second pass would take the
    # rest of a compact JSON line with it.
    r"(?P<value>\[REDACTED:SECRET\](?=[\s,;&)}\]\"']|\Z)"
    r"|\"(?:[^\"\\\r\n]|\\.)*\"|'(?:[^'\\\r\n]|\\.)*'"
    r"|-?\d+(?:\.\d+)?(?=[,}\]\s]|\Z)|\S+)",
    re.IGNORECASE,
)
_NON_VALUES = frozenset({"true", "false", "null", "none", "nil", "undefined"})

_BEARER = re.compile(r"(?<![A-Za-z0-9])(bearer\s+)([A-Za-z0-9._~+/=\-]{8,})", re.IGNORECASE)
_JWT = re.compile(
    r"(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]{6,}\.eyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]*"
    r"(?:\.[A-Za-z0-9_\-]+){0,2}"
)
_SK_KEY = re.compile(r"(?<![A-Za-z0-9_\-])sk-[A-Za-z0-9_\-]{16,}(?![A-Za-z0-9_\-])")
_PREFIXED_KEY = re.compile(
    r"(?<![A-Za-z0-9_\-])(?:"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|pk-lf-[A-Za-z0-9\-]{8,}"
    r"|sk_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{22,}"
    r"|xox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{35}"
    r"|hf_[A-Za-z0-9]{30,}"
    r"|sb_(?:secret|publishable)_[A-Za-z0-9_\-]{16,}|sbp_[A-Za-z0-9]{30,}"
    r")(?![A-Za-z0-9_\-])"
)

# A key-ish phrase in prose followed by a long opaque string ("the Qdrant API key is ...").
_KEYISH = (
    r"(?:api[ _\-]?keys?|apikeys?|access[ _\-]keys?|secret[ _\-](?:access[ _\-])?keys?"
    r"|private[ _\-]keys?|service[ _\-]role(?:[ _\-]keys?)?|anon[ _\-]keys?|signing[ _\-]keys?"
    r"|hmac[ _\-]keys?|(?:qdrant|supabase|langfuse|iit|openai)[ _\-](?:api[ _\-])?keys?"
    r"|secrets?|tokens?|passwords?|passcodes?|credentials?)"
)
_ADJACENT_KEY = re.compile(
    rf"(?<![A-Za-z0-9])({_KEYISH}(?:\s+(?:is|was|are|were|value|of|for|to|equals)){{0,2}}"
    r"[\s:=>\"'`(\[]{1,6})([A-Za-z0-9_\-+/=.~]{20,})",
    re.IGNORECASE,
)
_SEGMENT_SPLIT = re.compile(r"[/._\-=+~]+")
_VERSION_SEGMENT = re.compile(r"[vV]\d{1,3}")

# --- personal data --------------------------------------------------------------------------------

# The top-level label is letters only, so a prompt reference ``planner@1.0.0#<sha256>`` survives.
_EMAIL = re.compile(r"(?<![\w.%+\-])[\w.%+\-]+@(?:[\w\-]{1,63}\.)+[^\W\d_]{2,24}(?!\w)")
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_IPV4 = re.compile(rf"(?<![\w.])(?:{_OCTET}\.){{3}}{_OCTET}(?:/\d{{1,2}})?(?!\w|\.\d)")
_IPV6_CANDIDATE = re.compile(r"(?<![\w:.])[0-9A-Fa-f:]{2,39}(?:%[\w.\-]{1,16})?(?![\w:])")
_HEX_DIGIT = re.compile(r"[0-9A-Fa-f]")
_DIGIT = re.compile(r"\d")

# Shapes that are identifiers of this domain and must never be read as a phone number.
_PROTECTED = re.compile(
    r"(?<!\d)\d{10}-\d{2}-\d{6}(?!\d)"  # SEC accession number
    r"|(?<![\d.])\d{4}-\d{2}-\d{2}"  # ISO date, optionally with time and offset
    r"(?:[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d{1,9})?)?(?:Z|[+\-]\d{2}:?\d{2})?)?(?!\d)"
    r"|(?<![0-9A-Fa-f])[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}(?![0-9A-Fa-f])"  # UUID
    r"|(?<![0-9A-Za-z])[0-9A-Fa-f]{32,}(?![0-9A-Za-z])"  # digests
)
# North American numbering plan: area code and exchange start with 2-9.
_PHONE_NANP = re.compile(
    r"(?<![A-Za-z0-9+.\-/])(?:\+?1[ .\-]?)?(?:\([2-9]\d{2}\)[ .\-]?|[2-9]\d{2}[ .\-])"
    r"[2-9]\d{2}[ .\-]\d{4}(?![A-Za-z0-9]|[.\-]\d)"
)
# International: ``+`` or ``00``, a country code, then digit groups with mandatory separators.
# Dots are not separators here, so a signed decimal (``+1.2345678901``) is not a candidate.
_PHONE_SEPARATOR = r"(?:[ \-]\(?|\(|\)[ \-]?)"
_PHONE_INTL = re.compile(
    rf"(?<![A-Za-z0-9+])(\+|00)[1-9]\d{{0,14}}(?:{_PHONE_SEPARATOR}\d{{1,14}})*\)?"
    r"(?![A-Za-z0-9])"
)
_DIGITS = re.compile(r"\d+")
_PHONE_MIN_DIGITS, _PHONE_MAX_DIGITS = 10, 15

# Runs of digit groups separated by single spaces or hyphens.
_DIGIT_RUN = re.compile(r"(?<![0-9A-Za-z])\d+(?:[ \-]\d+)*(?![0-9A-Za-z])")
_CARD_MIN_DIGITS, _CARD_MAX_DIGITS = 13, 19
# How payment cards are printed in groups (16-19 digits, American Express, Diners, 13-15 digits).
_CARD_LAYOUTS = frozenset({
    (4, 4, 4, 4), (4, 4, 4, 4, 1), (4, 4, 4, 4, 2), (4, 4, 4, 4, 3),
    (4, 4, 4, 1), (4, 4, 4, 2), (4, 4, 4, 3), (4, 6, 5), (4, 6, 4), (4, 4, 5),
})
_CARD_MAX_GROUPS = 5
# Major industry identifiers of payment cards. ``0`` (every unseparated SEC accession number) and
# ``1`` (epoch milliseconds, years) are excluded on purpose.
_CARD_FIRST_DIGITS = frozenset("23456")

# --- mapping keys ---------------------------------------------------------------------------------

_CAMEL_LOWER_UPPER = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_ACRONYM = re.compile(r"([A-Z]+)([A-Z][a-z])")
_NON_KEY_CHARS = re.compile(r"[^a-z0-9]+")
_MAX_KEY_CHARS = 256
_SECRET_KEYS_EXACT = frozenset({
    "auth", "authorization", "api_key", "apikey", "password", "secret", "token", "access_key",
    "secret_access_key", "database_url", "dsn", "cookie", "set_cookie",
})
# The last ``_``-separated part of the key. ``key`` counts only as a suffix (``api_key``), never
# alone: a bare ``key`` is an object-store key or a dictionary key.
_SECRET_LAST_PARTS = frozenset({
    "key", "secret", "password", "token", "authorization", "apikey", "passwd", "pwd",
    "passphrase", "passcode", "dsn", "cookie", "cookies", "credential", "credentials",
    "signature",
})
_SECRET_ANY_PARTS = frozenset({
    "secret", "secrets", "password", "passwd", "passphrase", "passcode", "apikey",
    "authorization",
})
_SECRET_KEY_ENDINGS = ("database_url", "connection_string", "conn_str", "access_key_id")


def _normalize_key(key: str) -> str:
    """``X-Api-Key``, ``apiKey`` and ``API_KEY`` all become ``x_api_key`` / ``api_key``."""
    snake = _CAMEL_ACRONYM.sub(r"\1_\2", _CAMEL_LOWER_UPPER.sub(r"\1_\2", key[:_MAX_KEY_CHARS]))
    return _NON_KEY_CHARS.sub("_", snake.lower()).strip("_")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for index, character in enumerate(reversed(digits)):
        digit = ord(character) - 48
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _looks_like_token(value: str) -> bool:
    """A credential after ``Bearer``, as opposed to the word in "bearer securities"."""
    if len(value) >= 24 or any(character.isdigit() for character in value):
        return True
    if any(character in "_~+/=" for character in value):
        return True
    return any(character.isupper() for character in value[1:]) and any(
        character.islower() for character in value
    )


def _is_opaque(token: str) -> bool:
    """True for generated-looking strings, false for paths and words such as ``config/x.v1.yaml``."""
    for segment in _SEGMENT_SPLIT.split(token):
        if not segment:
            continue
        has_digit = any(character.isdigit() for character in segment)
        has_alpha = any(character.isalpha() for character in segment)
        if has_digit and has_alpha:
            if not _VERSION_SEGMENT.fullmatch(segment):
                return True
        elif has_digit:
            if len(segment) >= 5:
                return True
        elif has_alpha:
            if len(segment) >= 24:
                return True
            if not (segment.islower() or segment.isupper() or segment.istitle()):
                return True
    return False


def _redact_pem(text: str) -> tuple[str, int]:
    """Replace every PEM block; an unterminated block is replaced up to the end of its base64."""
    if "-----BEGIN " not in text:
        return text, 0
    markers = list(_PEM_MARKER.finditer(text))
    end_starts: dict[str, list[int]] = {}
    end_stops: dict[str, list[int]] = {}
    for marker in markers:
        if marker.group(1) == "END":
            end_starts.setdefault(marker.group(2), []).append(marker.start())
            end_stops.setdefault(marker.group(2), []).append(marker.end())
    pieces: list[str] = []
    cursor = 0
    hits = 0
    for marker in markers:
        if marker.group(1) != "BEGIN" or marker.start() < cursor:
            continue
        label = marker.group(2)
        index = bisect.bisect_left(end_starts.get(label, []), marker.end())
        if index < len(end_starts.get(label, [])):
            stop = end_stops[label][index]
        else:
            body = _PEM_BODY.match(text, marker.end())
            stop = body.end() if body is not None else marker.end()
        pieces.append(text[cursor : marker.start()])
        pieces.append(SECRET_TOKEN)
        cursor = stop
        hits += 1
    pieces.append(text[cursor:])
    return "".join(pieces), hits


def _counting(
    pattern: re.Pattern[str], replace: Callable[[re.Match[str]], str | None], text: str
) -> tuple[str, int]:
    """``pattern.sub`` where ``replace`` returns ``None`` to leave a match untouched."""
    hits = 0

    def substitute(match: re.Match[str]) -> str:
        nonlocal hits
        replacement = replace(match)
        if replacement is None:
            return match.group(0)
        hits += 1
        return replacement

    return pattern.sub(substitute, text), hits


def _userinfo(match: re.Match[str]) -> str | None:
    if match.group(2) == SECRET_TOKEN:
        return None
    return f"{match.group(1)}{SECRET_TOKEN}@"


def _cookie(match: re.Match[str]) -> str | None:
    if match.group(2).strip() == SECRET_TOKEN:
        return None
    return f"{match.group(1)}{SECRET_TOKEN}"


def _assignment(match: re.Match[str]) -> str | None:
    value = match.group("value")
    quoted = len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"
    inner = value[1:-1] if quoted else value
    if not inner or inner == SECRET_TOKEN:
        return None
    bare = inner.rstrip(",;.)}]")
    if bare.lower() in _NON_VALUES or (bare and set(bare) == {"*"}):
        return None
    mark = value[0] if quoted else ""
    name_quote = match.group("q") or ""
    name = f"{name_quote}{match.group('name')}{name_quote}"
    return f"{name}{match.group('sep')}{mark}{SECRET_TOKEN}{mark}"


def _bearer(match: re.Match[str]) -> str | None:
    return f"{match.group(1)}{SECRET_TOKEN}" if _looks_like_token(match.group(2)) else None


def _sk_key(match: re.Match[str]) -> str | None:
    body = match.group(0)[3:]
    if any(character.isdigit() or character.isupper() for character in body):
        return SECRET_TOKEN
    return None


def _adjacent_key(match: re.Match[str]) -> str | None:
    return f"{match.group(1)}{SECRET_TOKEN}" if _is_opaque(match.group(2)) else None


def _ipv6(match: re.Match[str]) -> str | None:
    candidate = match.group(0)
    if candidate.count(":") < 2 or _HEX_DIGIT.search(candidate) is None:
        return None
    try:
        ipaddress.IPv6Address(candidate)
    except ValueError:
        return None
    return IP_TOKEN


def _protected_spans(text: str) -> tuple[list[int], list[int]]:
    starts: list[int] = []
    stops: list[int] = []
    for match in _PROTECTED.finditer(text):
        starts.append(match.start())
        stops.append(match.end())
    return starts, stops


def _overlaps(spans: tuple[list[int], list[int]], start: int, stop: int) -> bool:
    starts, stops = spans
    index = bisect.bisect_right(starts, start) - 1
    if index >= 0 and stops[index] > start:
        return True
    return index + 1 < len(starts) and starts[index + 1] < stop


def _redact_phones(text: str) -> str:
    spans = _protected_spans(text)

    def nanp(match: re.Match[str]) -> str:
        if _overlaps(spans, match.start(), match.end()):
            return match.group(0)
        return PHONE_TOKEN

    text = _PHONE_NANP.sub(nanp, text)
    if "+" not in text and "00" not in text:
        return text
    spans = _protected_spans(text)

    def international(match: re.Match[str]) -> str:
        candidate = match.group(0)
        if _overlaps(spans, match.start(), match.end()):
            return candidate
        prefix = match.group(1)
        if prefix == "00" and not any(character in " -" for character in candidate):
            return candidate
        # The longest prefix that ends on a digit group and has an E.164 digit count.
        digits = 0
        stop = 0
        for group in _DIGITS.finditer(candidate, len(prefix)):
            digits += group.end() - group.start()
            if digits > _PHONE_MAX_DIGITS:
                break
            if digits >= _PHONE_MIN_DIGITS:
                stop = group.end()
        if not stop:
            return candidate
        if candidate.startswith(")", stop):
            stop += 1
        return PHONE_TOKEN + candidate[stop:]

    return _PHONE_INTL.sub(international, text)


def _is_card(groups: list[str], separators: list[str]) -> bool:
    digits = "".join(groups)
    if not _CARD_MIN_DIGITS <= len(digits) <= _CARD_MAX_DIGITS:
        return False
    if digits[0] not in _CARD_FIRST_DIGITS:
        return False
    if len(groups) > 1:
        if len(set(separators)) != 1:
            return False
        if tuple(len(group) for group in groups) not in _CARD_LAYOUTS:
            return False
        if all(len(group) == 4 and group[:2] in ("19", "20") for group in groups):
            return False  # a row of fiscal years
    return _luhn_valid(digits)


def _redact_cards(text: str) -> str:
    def run(match: re.Match[str]) -> str:
        whole = match.group(0)
        bounds = [(group.start(), group.end()) for group in _DIGITS.finditer(whole)]
        if sum(stop - start for start, stop in bounds) < _CARD_MIN_DIGITS:
            return whole
        groups = [whole[start:stop] for start, stop in bounds]
        separators = [whole[bounds[index][1]] for index in range(len(bounds) - 1)]
        # ``0.4111111111111111``: the unseparated fraction of a decimal is not a card number.
        fraction = match.string[max(0, match.start() - 2) : match.start()]
        is_fraction = len(fraction) == 2 and fraction[0].isdigit() and fraction[1] == "."
        pieces: list[str] = []
        cursor = 0
        first = 0
        while first < len(groups):
            last = min(len(groups), first + _CARD_MAX_GROUPS) - 1
            while last >= first and not _is_card(
                groups[first : last + 1], separators[first:last]
            ):
                last -= 1
            if last == first == 0 and is_fraction:
                last = -1
            if last < first:
                first += 1
                continue
            pieces.append(whole[cursor : bounds[first][0]])
            pieces.append(NUMBER_TOKEN)
            cursor = bounds[last][1]
            first = last + 1
        pieces.append(whole[cursor:])
        return "".join(pieces)

    return _DIGIT_RUN.sub(run, text)


def _redact_pii(text: str) -> str:
    if "@" in text:
        text = _EMAIL.sub(EMAIL_TOKEN, text)
    has_digit = _DIGIT.search(text) is not None
    if has_digit and "." in text:
        text = _IPV4.sub(IP_TOKEN, text)
    if text.count(":") >= 2:
        text, _ = _counting(_IPV6_CANDIDATE, _ipv6, text)
    if has_digit:
        text = _redact_cards(text)
        text = _redact_phones(text)
    return text


def _back_off(text: str, cut: int) -> int:
    """Move ``cut`` left to the nearest boundary so that no token is cut in two."""
    if cut >= len(text) or cut <= 0:
        return max(0, min(cut, len(text)))
    if text[cut].isspace() or text[cut - 1].isspace():
        return cut
    floor = max(0, cut - _BACK_OFF_CHARS)
    for index in range(cut - 1, floor - 1, -1):
        if text[index].isspace():
            return index + 1
    for index in range(cut - 1, floor - 1, -1):
        if text[index] not in _TOKEN_CHARS:
            return index + 1
    return cut


def _output_cut(text: str, limit: int) -> int:
    cut = limit
    opened = text.rfind("[", max(0, cut - 32), cut)
    if opened >= 0 and text.startswith("[REDACTED:", opened):
        closed = text.find("]", opened)
        if closed < 0 or closed >= cut:
            cut = opened
    return _back_off(text, cut)


def _secret_text(value: object) -> str:
    if isinstance(value, SecretStr):
        return value.get_secret_value()
    if isinstance(value, str):
        return value
    raise TypeError("secret values must be str or pydantic SecretStr")


def _secret_variants(value: str) -> set[str]:
    return {
        value,
        quote(value, safe=""),
        quote_plus(value),
        json.dumps(value)[1:-1],
        json.dumps(value, ensure_ascii=False)[1:-1],
    }


class _Walk:
    """State of one ``redact`` call: the two budgets and the containers currently open."""

    __slots__ = ("active", "chars", "nodes", "spent")

    def __init__(self) -> None:
        self.nodes = 0
        self.chars = 0
        self.spent = False  # a budget is used up: every container ends at the current value
        self.active: set[int] = set()


class DefaultRedactor:
    """The CII ``Redactor`` (F §2.9): recursive, bounded, and without a reversible mapping.

    Text rules, applied in this order to every string (pattern -> token):

    1. configured ``secret_values`` (verbatim, percent-encoded, JSON-escaped; longest first)
       -> ``[REDACTED:SECRET]``
    2. PEM blocks ``-----BEGIN X-----`` ... ``-----END X-----``, also unterminated
       -> ``[REDACTED:SECRET]``
    3. URL credentials ``scheme://user:pass@host`` -> ``scheme://[REDACTED:SECRET]@host``
    4. ``Authorization: <scheme> ...`` and ``Cookie:`` / ``Set-Cookie:`` header lines
       -> the header name followed by ``[REDACTED:SECRET]``
    5. assignments ``name=value``, ``name: value``, ``"name": "value"`` whose name ends in a
       credential word (``api_key``, ``x-api-key``, ``password``, ``secret``, ``token``,
       ``authorization``, ``aws_secret_access_key``, ``dsn``, ``database_url``, ...)
       -> the name is kept, the value becomes ``[REDACTED:SECRET]``
    6. ``Bearer <token>`` -> ``Bearer [REDACTED:SECRET]``
    7. JWT-shaped strings ``eyJ....eyJ....sig`` -> ``[REDACTED:SECRET]``
    8. vendor-prefixed keys: ``sk-...``, ``AKIA``/``ASIA`` access key ids, ``pk-lf-``,
       ``sk_live_``, ``ghp_``, ``github_pat_``, ``xox?-``, ``AIza``, ``hf_``, ``sb_secret_``,
       ``sbp_`` -> ``[REDACTED:SECRET]``
    9. a key-ish phrase followed by a long opaque string ("the Qdrant API key is ...")
       -> the phrase is kept, the string becomes ``[REDACTED:SECRET]``. Long hex strings, UUIDs,
       accession numbers and CIKs that do not follow such a phrase are left alone.
    10. e-mail addresses -> ``[REDACTED:EMAIL]``
    11. IPv4 (optionally with a prefix length) and IPv6 addresses -> ``[REDACTED:IP]``
    12. card-like numbers: 13-19 digits starting with 2-6, unseparated or in card groupings with
        single spaces or hyphens, that pass the Luhn check -> ``[REDACTED:NUMBER]``
    13. phone numbers with at least ten digits: North American formats with separators, and
        international numbers starting with ``+`` or ``00`` -> ``[REDACTED:PHONE]``

    The rules are repeated until the text no longer changes (see ``_apply_rules``).

    Structure rules:

    * ``str`` -> the text rules; ``bytes`` are decoded as UTF-8 with replacement and returned as
      redacted ``str``; an exception is reduced to its redacted message.
    * ``None``, ``bool``, ``int`` and ``float`` are returned unchanged; an ``Enum`` member is
      redacted as its value; pydantic ``SecretStr``/``SecretBytes`` become ``[REDACTED:SECRET]``.
    * ``Mapping`` -> ``dict``; ``list`` -> ``list``; ``tuple`` -> ``tuple``; ``set`` and
      ``frozenset`` -> a sorted ``list``; pydantic models -> the redacted ``model_dump(mode="json")``;
      dataclasses -> a redacted ``dict`` of their fields; any other object -> its redacted ``str``.
    * A mapping key that names a secret (``authorization``, ``api_key``, ``password``, ``secret``,
      ``token``, ``access_key``, ``secret_access_key``, ``database_url``, ``dsn``, ``cookie``,
      ``set-cookie``, or any key ending in ``_key``, ``_secret``, ``_password``, ``_token``;
      case, ``-``/``_`` and camelCase are ignored) has its whole value replaced by
      ``[REDACTED:SECRET]`` whatever it holds. Two deliberate exceptions: ``None`` and ``bool``
      values are kept, because they cannot hold a secret and "not configured" is useful to see;
      and the identifier keys in ``non_secret_keys`` (``calc_key``, ``subject_key``, ...) are
      redacted by content only.
    * Containers nested deeper than ``max_depth`` become ``[REDACTED:DEPTH]`` and a container met
      again inside itself becomes ``[REDACTED:CYCLE]``. Every value counts against ``max_nodes``:
      the value that exceeds it becomes ``[REDACTED:BUDGET]`` and every container around it ends
      there, so later elements are dropped, not copied. A container or object that cannot be read
      (its iteration or ``__str__`` raises) becomes ``[REDACTED:UNSUPPORTED]``. The text of one
      call is bounded in the same way by ``max_total_chars``.
    * Mapping keys are redacted as text; two keys that redact to the same text get ``#2``,
      ``#3`` ... appended instead of overwriting each other.
    * A string longer than ``max_chars`` is cut before matching and ends in ``[TRUNCATED:<n>]``,
      where ``n`` is the number of characters removed.
    """

    __slots__ = (
        "_exact", "_longest_secret", "_max_chars", "_max_depth", "_max_nodes",
        "_max_total_chars", "_non_secret_keys", "_secret_count",
    )

    def __init__(
        self,
        secret_values: Iterable[str | SecretStr] = (),
        *,
        max_chars: int = DEFAULT_MAX_CHARS,
        max_depth: int = DEFAULT_MAX_DEPTH,
        max_nodes: int = DEFAULT_MAX_NODES,
        max_total_chars: int | None = None,
        non_secret_keys: Iterable[str] = DEFAULT_NON_SECRET_KEYS,
    ) -> None:
        """``secret_values`` shorter than ``MIN_SECRET_CHARS`` are ignored (they would blank
        ordinary text), as are values that are part of a redaction token. Surrounding whitespace
        is removed first, so a secret read from a file with a trailing newline still matches.
        ``max_total_chars`` defaults to four times ``max_chars``.
        """
        if isinstance(secret_values, str | bytes):
            raise TypeError("secret_values must be an iterable of strings, not one string")
        if max_chars < 64 or max_depth < 1 or max_nodes < 1:
            raise ValueError("max_chars must be >= 64, max_depth and max_nodes must be >= 1")
        if max_total_chars is None:
            max_total_chars = 4 * max_chars
        if max_total_chars < max_chars:
            raise ValueError("max_total_chars must not be smaller than max_chars")
        accepted: set[str] = set()
        variants: set[str] = set()
        for raw in secret_values:
            value = _secret_text(raw).strip()
            if len(value) < MIN_SECRET_CHARS:
                continue
            if any(value in token for token in ALL_TOKENS) or value in _TRUNCATION_MARKER:
                continue
            accepted.add(value)
            variants |= {v for v in _secret_variants(value) if len(v) >= MIN_SECRET_CHARS}
        ordered = sorted(variants, key=lambda item: (-len(item), item))
        self._exact: re.Pattern[str] | None = (
            re.compile("|".join(re.escape(item) for item in ordered)) if ordered else None
        )
        self._longest_secret = len(ordered[0]) if ordered else 0
        self._secret_count = len(accepted)
        self._max_chars = max_chars
        self._max_depth = max_depth
        self._max_nodes = max_nodes
        self._max_total_chars = max_total_chars
        self._non_secret_keys = frozenset(_normalize_key(key) for key in non_secret_keys)

    def __repr__(self) -> str:
        return (
            f"DefaultRedactor(secret_values=<{self._secret_count} configured>, "
            f"max_chars={self._max_chars}, max_depth={self._max_depth}, "
            f"max_nodes={self._max_nodes}, max_total_chars={self._max_total_chars})"
        )

    # --- public API -----------------------------------------------------------------------------

    def redact(self, value: Any) -> Any:
        """Return a redacted copy of ``value`` (see the class docstring for the exact rules)."""
        return self._walk(value, 0, _Walk())

    def redact_text(self, text: str) -> str:
        """The text rules for one string; the fast path of ``redact`` for callers that hold text."""
        if type(text) is not str:
            text = str.__str__(text) if isinstance(text, str) else str(text)
        if not text:
            return text
        marker = _TRAILING_MARKER.search(text)
        dropped = int(marker.group(1)) if marker else 0
        body = text[: marker.start()] if marker else text
        if len(body) > self._max_chars:
            cut = self._input_cut(body)
            dropped += len(body) - cut
            body = body[:cut]
        result = self._apply_rules(body)
        for _ in range(_MAX_RECUT):
            if len(result) <= self._max_chars:
                break
            cut = _output_cut(result, self._max_chars)
            dropped += len(result) - cut
            result = self._apply_rules(result[:cut])
        if len(result) > self._max_chars:
            dropped += len(result)
            result = ""
        return result + _TRUNCATION_MARKER.format(dropped=dropped) if dropped else result

    def contains_secret(self, text: str) -> bool:
        """True when ``text`` holds a configured secret value or a secret-shaped string.

        For output guards (K §5 layer 4, T-05): configure the prompt canary as one of
        ``secret_values`` and it is detected here like any other secret. Rules 1-9 of the class
        docstring are checked; personal data is not. Text longer than ``max_chars`` is not
        scanned and is reported as containing a secret, so that a guard fails closed.
        """
        if type(text) is not str:
            text = str.__str__(text) if isinstance(text, str) else str(text)
        if len(text) > self._max_chars:
            return True
        return self._apply_secret_rules(text)[1] > 0

    # --- text -----------------------------------------------------------------------------------

    def _input_cut(self, body: str) -> int:
        cut = self._max_chars
        if self._exact is not None:
            reach = self._longest_secret
            for match in self._exact.finditer(body, max(0, cut - reach), cut + reach):
                if match.start() < cut < match.end():
                    cut = match.start()
                    break
                if match.start() >= cut:
                    break
        return _back_off(body, cut)

    def _apply_rules(self, text: str) -> str:
        """All text rules, repeated until the text no longer changes.

        One pass is not enough: a value that directly follows another one (``a@b.org+c@d.net``,
        a card number after ``+1 989 555 0143.``) is only recognisable once its neighbour has been
        replaced, because the neighbour's last characters stood where a boundary is required. The
        result is therefore always a fixed point of the rules, which is what makes ``redact``
        idempotent. Text that has not settled after ``_MAX_PASSES`` passes is replaced as a whole.
        """
        for _ in range(_MAX_PASSES):
            changed = _redact_pii(self._apply_secret_rules(text)[0])
            if changed == text:
                return text
            text = changed
        return UNSUPPORTED_TOKEN

    def _apply_secret_rules(self, text: str) -> tuple[str, int]:
        hits = 0
        if self._exact is not None:
            text, count = self._exact.subn(SECRET_TOKEN, text)
            hits += count
        text, count = _redact_pem(text)
        hits += count
        if "://" in text:
            for pattern in (_DSN_USERINFO, _URL_USERINFO):
                text, count = _counting(pattern, _userinfo, text)
                hits += count
        text, count = _AUTH_HEADER.subn(lambda match: f"{match.group(1)}{SECRET_TOKEN}", text)
        hits += count
        for pattern, replace in (
            (_COOKIE_HEADER, _cookie),
            (_ASSIGNMENT, _assignment),
            (_BEARER, _bearer),
        ):
            text, count = _counting(pattern, replace, text)
            hits += count
        text, count = _JWT.subn(SECRET_TOKEN, text)
        hits += count
        text, count = _counting(_SK_KEY, _sk_key, text)
        hits += count
        text, count = _PREFIXED_KEY.subn(SECRET_TOKEN, text)
        hits += count
        text, count = _counting(_ADJACENT_KEY, _adjacent_key, text)
        hits += count
        return text, hits

    # --- structure ------------------------------------------------------------------------------

    def _names_secret(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        name = _normalize_key(key)
        if not name or name in self._non_secret_keys:
            return False
        if name in _SECRET_KEYS_EXACT:
            return True
        parts = name.split("_")
        if parts[-1] in _SECRET_LAST_PARTS and (parts[-1] != "key" or len(parts) > 1):
            return True
        if not _SECRET_ANY_PARTS.isdisjoint(parts):
            return True
        return name.endswith(_SECRET_KEY_ENDINGS)

    def _walk(self, value: Any, depth: int, walk: _Walk) -> Any:
        # Every value counts, scalars included, and a value and its redacted form count the
        # same. That keeps the budget a real bound on work and the cut in the same place when
        # the result is redacted again.
        walk.nodes += 1
        if walk.nodes > self._max_nodes:
            walk.spent = True
        if walk.spent:
            return BUDGET_TOKEN
        if value is None or isinstance(value, bool | int | float):
            return value
        if isinstance(value, str):
            return self._leaf(value, walk)
        if isinstance(value, bytes | bytearray | memoryview):
            return self._leaf(bytes(value).decode("utf-8", errors="replace"), walk)
        if isinstance(value, SecretStr | SecretBytes):
            return SECRET_TOKEN
        if isinstance(value, BaseException):
            return self._leaf(_safe_str(value), walk)
        if isinstance(value, Enum):
            walk.nodes -= 1  # an enum member and its value are one node
            return self._walk(value.value, depth, walk)
        if not _is_container(value):
            return self._leaf(_safe_str(value), walk)
        if depth >= self._max_depth:
            return DEPTH_TOKEN
        if id(value) in walk.active:
            return CYCLE_TOKEN
        counted = walk.nodes
        walk.active.add(id(value))
        try:
            return self._walk_container(value, depth, walk)
        except RecursionError:
            walk.nodes = counted
            return DEPTH_TOKEN
        except Exception:  # noqa: BLE001 - a hostile __iter__ or serializer must not break logging
            walk.nodes = counted
            return UNSUPPORTED_TOKEN
        finally:
            walk.active.discard(id(value))

    def _charge(self, text: str, redacted: str, walk: _Walk) -> None:
        """Count one string against the text budget.

        The charge is the larger of what was read and what was produced. A redacted string is
        therefore never charged more than its original was, which keeps the cut in the same
        place (or later) when a result is redacted again.
        """
        walk.chars += max(min(len(text), self._max_chars), len(redacted))
        if walk.chars > self._max_total_chars:
            walk.spent = True

    def _leaf(self, text: str, walk: _Walk) -> str:
        redacted = self.redact_text(text)
        self._charge(text, redacted, walk)
        return BUDGET_TOKEN if walk.spent else redacted

    def _walk_items(self, items: Iterable[Any], depth: int, walk: _Walk) -> list[Any]:
        """Redact ``items`` in order, stopping after the item that used up the budget."""
        redacted: list[Any] = []
        for item in items:
            redacted.append(self._walk(item, depth + 1, walk))
            if walk.spent:
                break
        return redacted

    def _walk_container(self, value: Any, depth: int, walk: _Walk) -> Any:
        if isinstance(value, BaseModel):
            try:
                value = value.model_dump(mode="json")
            except Exception:  # noqa: BLE001 - a field that has no JSON form
                value = value.model_dump()
        elif dataclasses.is_dataclass(value) and not isinstance(value, type):
            value = {
                field.name: getattr(value, field.name, None) for field in dataclasses.fields(value)
            }
        if isinstance(value, Mapping):
            redacted: dict[Any, Any] = {}
            collisions: dict[Any, int] = {}
            for key, item in value.items():
                if self._names_secret(key) and item is not None and not isinstance(item, bool):
                    walk.nodes += 1  # replaced without being read, but still one value
                    new_item: Any = SECRET_TOKEN
                else:
                    new_item = self._walk(item, depth + 1, walk)
                redacted[_free_key(redacted, collisions, self._redact_key(key, walk))] = new_item
                if walk.nodes > self._max_nodes:
                    walk.spent = True
                if walk.spent:
                    break
            return redacted
        if isinstance(value, tuple):
            return tuple(self._walk_items(value, depth, walk))
        if isinstance(value, set | frozenset):
            items = self._walk_items(value, depth, walk)
            # The item that used up the budget stays last, so a second pass stops at it again.
            tail = [items.pop()] if items and walk.spent else []
            return sorted(items, key=lambda item: (type(item).__name__, repr(item))) + tail
        if isinstance(value, list | deque):
            return self._walk_items(value, depth, walk)
        walk.nodes -= 1  # a pydantic root model that dumps to a scalar is one node, not two
        return self._walk(value, depth + 1, walk)

    def _redact_key(self, key: Any, walk: _Walk) -> Any:
        if key is None or isinstance(key, bool | int | float):
            return key
        text = key if isinstance(key, str) else _safe_str(key)
        redacted = self.redact_text(text)
        self._charge(text, redacted, walk)
        return redacted


def _is_container(value: object) -> bool:
    if isinstance(value, Mapping | list | tuple | set | frozenset | deque | BaseModel):
        return True
    return dataclasses.is_dataclass(value) and not isinstance(value, type)


def _safe_str(value: object) -> str:
    try:
        return str(value)
    except Exception:  # noqa: BLE001 - an object whose __str__ raises
        return UNSUPPORTED_TOKEN


def _free_key(existing: Mapping[Any, Any], collisions: dict[Any, int], key: Any) -> Any:
    """Two keys that redact to the same text (two e-mail addresses) must not overwrite each other."""
    if key not in existing:
        return key
    suffix = collisions.get(key, 1) + 1
    while f"{key}#{suffix}" in existing:
        suffix += 1
    collisions[key] = suffix
    return f"{key}#{suffix}"


__all__ = [
    "ALL_TOKENS",
    "BUDGET_TOKEN",
    "CYCLE_TOKEN",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_NODES",
    "DEFAULT_MAX_TOTAL_CHARS",
    "DEFAULT_NON_SECRET_KEYS",
    "DEPTH_TOKEN",
    "EMAIL_TOKEN",
    "IP_TOKEN",
    "MIN_SECRET_CHARS",
    "NUMBER_TOKEN",
    "PHONE_TOKEN",
    "REDACTION_TEMPLATE",
    "SECRET_TOKEN",
    "UNSUPPORTED_TOKEN",
    "DefaultRedactor",
    "redaction_token",
]
