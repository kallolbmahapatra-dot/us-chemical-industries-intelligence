"""SEC registrants outside the CII catalogue, recognised in a question (2026-12-02).

Live acceptance 2026-12-02: "What was Apple's revenue in fiscal 2025?" named no catalogued issuer, so it
was read as an industry-wide question and answered with passages from twelve chemical companies. A
question that names a company CII does not cover must say so instead.

Source: ``config/sec_registrants.v1.json``, a dated snapshot of SEC's ``company_tickers_exchange.json``
(``tools/refresh_sec_registrants.py``; ``config/sec_access_policy.v1.1.yaml`` lists that file as an
optional cross-check). It is a list of names only: never a source of financial data or of catalogue
membership, and nothing here contacts SEC.

Matching is deliberately conservative, because a false "outside scope" would refuse a legitimate
industry question, while a miss only leaves the earlier behaviour:

* a registrant's whole core name (corporate suffixes, a trailing state tag such as ``/DE`` and a trailing
  ``HOLDINGS``/``GROUP``/``COM`` dropped) written as a proper noun: every word capitalized;
* a one-word name (``Apple``, ``Tesla``, ``Target``) additionally needs a company cue: a possessive
  ("Apple's"), a corporate suffix after it ("Apple Inc"), or a preceding word such as "of", "for",
  "versus" or "and" ("revenue of Apple"); and it must not be a place name (EDGAR location codes) or a
  generic word;
* a ticker only in an explicit form: ``$AAPL``, ``(AAPL)``, ``ticker AAPL``, ``NYSE: AAPL``;
* registrants the catalogue holds are never reported (``is_catalogued``), so a catalogued issuer is
  always resolved by the catalogue's own matching.

Overlapping matches keep the longest span; one span naming several registrants keeps them all (all are
outside the catalogue, so the answer is the same).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final

from cii.catalogue.normalize import core_name_tokens, text_tokens
from cii.contracts.issuer import RegistrantMention

REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[2]
DEFAULT_SNAPSHOT: Final = REPOSITORY_ROOT / "config" / "sec_registrants.v1.json"
_LOCATION_SEEDS: Final = (
    REPOSITORY_ROOT / "db" / "migrations" / "sql" / "0016_reference_location_codes_us.sql",
    REPOSITORY_ROOT / "db" / "migrations" / "sql" / "0018_reference_location_codes_foreign.sql",
)
_LOCATION_ROW = re.compile(r"\('([A-Z0-9]{2})', '((?:[^']|'')+)', (?:'[A-Z]{2}'|NULL), (?:true|false), (?:true|false)\)")
_STATE_TAG = re.compile(r"\s*/[A-Za-z]{2,3}/?\s*$")
_OPTIONAL_TRAILING: Final = frozenset({"HOLDINGS", "HOLDING", "GROUP", "COM", "COMPANIES"})
_SUFFIX_WORDS: Final = frozenset(
    {"INC", "INCORPORATED", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LIMITED", "PLC", "LLC", "LP",
     "NV", "SA", "AG", "HOLDINGS", "GROUP"}
)
_CUE_BEFORE: Final = frozenset(
    {"OF", "FOR", "ABOUT", "AT", "FROM", "WITH", "VERSUS", "VS", "THAN", "AND", "COMPARE", "COMPARING",
     "BETWEEN", "ON", "LIKE", "INCLUDING", "TO", "DID", "DOES", "DO", "IS", "WAS", "WERE", "HAS", "HAVE",
     "HAD", "WILL"}
)
# Words that are company names on the list but mean something else in a research question.
_GENERIC: Final = frozenset(
    ["ACTUAL", "ADVANCED", "AMERICA", "AMERICAN", "AMERICAS", "ANNUAL", "ASIA", "ATLANTIC", "BANK", "BASIC", "BIO", "CAPITAL", "CASH", "CENTRAL", "CHEMICAL", "CHEMICALS", "CHINA", "CLIMATE", "COMMERCIAL", "COMPANY", "CORE", "CREDIT", "DATA", "DEBT", "DIGITAL", "DIVERSIFIED", "DOMESTIC", "EARNINGS", "EAST", "EASTERN", "ENERGY", "EQUITY", "EUROPE", "EUROPEAN", "EVIDENCE", "FEDERAL", "FINANCIAL", "FIRST", "FISCAL", "FOCUS", "FREEDOM", "FUTURE", "GENERAL", "GLOBAL", "GOLD", "GREEN", "GROWTH", "GULF", "HEALTH", "INCOME", "INDUSTRIAL", "INDUSTRIES", "INTERNATIONAL", "INVESTMENT", "LIBERTY", "MARKET", "MATERIALS", "NATIONAL", "NATURAL", "NET", "NEW", "NORTH", "NORTHERN", "OCEAN", "PACIFIC", "PARTNERS", "PEOPLE", "PIONEER", "PREMIER", "PRIME", "PROFIT", "QUALITY", "REAL", "REGIONAL", "RESOURCES", "REVENUE", "RISK", "SECURITY", "SELECT", "SOUTH", "SOUTHERN", "SPECIALTY", "STANDARD", "STAR", "STATE", "STRATEGIC", "SUMMIT", "SUN", "SUPERIOR", "SYSTEMS", "TARGETS", "TECHNOLOGIES", "TOTAL", "TRUST", "UNION", "UNITED", "UNIVERSAL", "US", "USA", "VALUE", "VISION", "WEST", "WESTERN", "WORLD"]
) | frozenset(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY", "Q1", "Q2", "Q3", "Q4", "FY", "CEO", "CFO", "SEC", "EPA", "GAAP", "EBIT", "EBITDA", "ESG"]
)
_MIN_ONE_WORD: Final = 4
_TICKER_FORMS = re.compile(
    r"\$([A-Z][A-Z0-9.\-]{0,9})\b"
    r"|\(\s*([A-Z][A-Z0-9.\-]{0,9})\s*\)"
    r"|\b(?:ticker|symbol)\s*:?\s+([A-Z][A-Z0-9.\-]{0,9})\b"
    r"|\b(?:NYSE|NASDAQ|Nasdaq|AMEX)\s*:\s*([A-Z][A-Z0-9.\-]{0,9})\b"
)
_POSSESSIVE = re.compile(r"['’][sS]$")
_ALNUM_NAME = re.compile(r"(?=.*[0-9])(?=.*[A-Z])[0-9A-Z]+")  # "3M": short, but not a word
_LISTED = {"NYSE": 0, "Nasdaq": 0, "NASDAQ": 0, "CBOE": 1, "OTC": 2}


@dataclass(frozen=True, slots=True)
class Registrant:
    cik: str
    name: str
    tickers: tuple[str, ...]


def _core(name: str) -> tuple[str, ...]:
    tokens = core_name_tokens(_STATE_TAG.sub("", name))
    while tokens and (tokens[-1] in _SUFFIX_WORDS or tokens[-1] == "AND"):  # "Merck & Co., Inc."
        tokens = tokens[:-1]
    return tokens


def _keys(name: str) -> list[tuple[str, ...]]:
    """The core name and, when it ends in ``HOLDINGS``/``GROUP``/``COM``, the core name without it."""
    core = _core(name)
    keys = [core] if core else []
    trimmed = core
    while len(trimmed) > 1 and trimmed[-1] in _OPTIONAL_TRAILING:
        trimmed = trimmed[:-1]
        keys.append(trimmed)
    return keys


@cache
def _place_words() -> frozenset[str]:
    words: set[str] = set()
    for seed in _LOCATION_SEEDS:
        if not seed.is_file():
            continue
        for _code, name in _LOCATION_ROW.findall(seed.read_text(encoding="utf-8")):
            for token, _b, _e in text_tokens(name.replace("''", "'")):
                words.add(token)
            words.add(" ".join(token for token, _b, _e in text_tokens(name.replace("''", "'"))))
    return frozenset(words)


class SecRegistrantDirectory:
    """``RegistrantDirectory`` over the SEC registrant snapshot."""

    def __init__(
        self,
        registrants: Iterable[Registrant],
        *,
        is_catalogued: Callable[[str], bool] = lambda _cik: False,
    ) -> None:
        self._is_catalogued = is_catalogued
        self._names: dict[tuple[str, ...], list[Registrant]] = {}
        self._tickers: dict[str, list[Registrant]] = {}
        places = _place_words()
        for registrant in registrants:
            for key in _keys(registrant.name):
                short_alnum = len(key) == 1 and 2 <= len(key[0]) < _MIN_ONE_WORD and _ALNUM_NAME.fullmatch(key[0])
                if len(key) == 1 and not short_alnum and (
                    len(key[0]) < _MIN_ONE_WORD or key[0] in _GENERIC or key[0] in places
                ):
                    continue
                if all(token in _GENERIC or token in places for token in key):
                    continue
                if " ".join(key) in places:
                    continue
                bucket = self._names.setdefault(key, [])
                if registrant not in bucket:
                    bucket.append(registrant)
            for ticker in registrant.tickers:
                self._tickers.setdefault(ticker.upper(), []).append(registrant)
        self._longest = max((len(key) for key in self._names), default=0)

    @classmethod
    def load(
        cls, path: Path = DEFAULT_SNAPSHOT, *, is_catalogued: Callable[[str], bool] = lambda _cik: False
    ) -> SecRegistrantDirectory:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("fields") != ["cik", "name", "tickers", "exchanges"]:
            raise ValueError(f"{path.name}: unexpected fields")
        # exchange-listed registrants first, so a shared name ("Target") lists the main company first
        rows = sorted(raw["data"], key=lambda row: min((_LISTED.get(ex, 3) for ex in row[3]), default=3))
        return cls(
            (Registrant(cik=f"{int(cik):010d}", name=str(name), tickers=tuple(tickers)) for cik, name, tickers, _ex in rows),
            is_catalogued=is_catalogued,
        )

    def find(self, text: str) -> list[RegistrantMention]:
        found: list[tuple[int, int, Registrant, str]] = []
        for match in _TICKER_FORMS.finditer(text):
            symbol = next(group for group in match.groups() if group)
            for registrant in self._tickers.get(symbol.upper(), []):
                found.append((match.start(), match.end(), registrant, match.group(0)))
        words = text_tokens(text)
        for start in range(len(words)):
            for size in range(min(self._longest, len(words) - start), 0, -1):
                span = words[start : start + size]
                _last, _b, last_end = span[-1]
                written = text[span[0][1] : last_end]
                possessive = bool(_POSSESSIVE.search(written))
                tokens = [token for token, _b2, _e2 in span]
                if possessive:
                    tokens[-1] = tokens[-1].removesuffix("S")
                    end = last_end - 2
                else:
                    end = last_end
                key = tuple(tokens)
                registrants = self._names.get(key)
                if not registrants and possessive:
                    continue
                if not registrants:
                    continue
                if not all(text[w_begin].isupper() or text[w_begin].isdigit() for _t, w_begin, _e in span):
                    continue  # a name is matched only as written as a proper noun
                if size == 1:
                    camel = any(ch.isupper() for ch in written[1:]) and not written.isupper()
                    short = len(key[0]) < _MIN_ONE_WORD
                    if short and not (possessive or self._suffix_follows(words, start)):
                        continue  # "3M" needs "3M's" or "3M Co"
                    if not camel and not self._company_cue(text, words, start, possessive):
                        continue  # "ExxonMobil" is a name as written; "Apple" needs a cue
                for registrant in registrants:
                    found.append((span[0][1], end, registrant, text[span[0][1] : end]))
                break  # the longest name starting here
        mentions = _longest_spans(found)
        return [
            RegistrantMention(
                cik=registrant.cik,
                name=registrant.name[:200],
                tickers=list(registrant.tickers[:12]),
                matched_text=written[:200],
                char_start=begin,
                char_end=end,
            )
            for begin, end, registrant, written in mentions
            if not self._is_catalogued(registrant.cik)
        ]

    @staticmethod
    def _suffix_follows(words: Sequence[tuple[str, int, int]], start: int) -> bool:
        return start + 1 < len(words) and words[start + 1][0] in _SUFFIX_WORDS

    @classmethod
    def _company_cue(cls, text: str, words: Sequence[tuple[str, int, int]], start: int, possessive: bool) -> bool:
        if possessive or cls._suffix_follows(words, start):
            return True
        if start == 0:
            return False
        previous = words[start - 1]
        between = text[previous[2] : words[start][1]]
        if any(mark in between for mark in ".!?;:"):
            return False  # a new sentence: a capital letter there says nothing
        return previous[0] in _CUE_BEFORE


def _longest_spans(found: list[tuple[int, int, Registrant, str]]) -> list[tuple[int, int, Registrant, str]]:
    kept: list[tuple[int, int, Registrant, str]] = []
    taken: list[tuple[int, int]] = []
    for begin, end, registrant, written in sorted(found, key=lambda f: (-(f[1] - f[0]), f[0])):
        if any(begin < t_end and t_begin < end and (begin, end) != (t_begin, t_end) for t_begin, t_end in taken):
            continue
        if (begin, end) not in taken:
            taken.append((begin, end))
        if not any(k[2].cik == registrant.cik and (k[0], k[1]) == (begin, end) for k in kept):
            kept.append((begin, end, registrant, written))
    return sorted(kept, key=lambda k: k[0])


__all__ = ["DEFAULT_SNAPSHOT", "Registrant", "SecRegistrantDirectory"]
