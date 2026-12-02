"""Deterministic text helpers of retrieval and citation checks (H §6, §8; pure functions).

* ``content_terms``: lower-case word tokens without English stopwords and with a light plural
  rule. It APPROXIMATES Qdrant's analyzer (word tokenizer, lowercase, Snowball English, English
  stopwords; AMB-08 D07) for the H §6 lexical-coverage rule and the H §8.2 V8 overlap; it is not
  a Snowball stemmer and is not used for ranking.
* ``sentence_spans``: sentence boundaries of a text as verbatim substrings (quotes stay verbatim).
* ``split_draft``: the H §8.1 step 2 split of a draft into sentences and the ``[E#]`` labels
  written after each one (malformed labels are kept as written so the validator can report them).
* ``extract_numbers``: the numbers H §8.2 V6 checks (currency, percent and multipliers are
  normalized; years, item/note/part/quarter numbers, days of a month and form names are
  excluded).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Final

_STOPWORD_TEXT: Final = """
    a about above after again against all am an and any are as at be because been before being
    below between both but by can could did do does doing down during each few for from further
    had has have having he her here hers herself him himself his how i if in into is it its itself
    just me more most my myself no nor not now of off on once only or other our ours ourselves out
    over own same she should so some such than that the their theirs them themselves then there
    these they this those through to too under until up very was we were what when where which
    while who whom why will with would you your yours yourself yourselves"""
STOPWORDS: Final = frozenset(_STOPWORD_TEXT.split())
_WORD = re.compile(r"[a-z0-9]+")
# A boundary needs the next sentence to start like one, so "U.S. sales" or "Inc. reported" stay.
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[A-Z0-9\[\"“(*-])")
_LABEL_TOKEN = re.compile(r"\[([Ee][^\[\]\n]{0,40})\]")
_LABEL = re.compile(r"E[0-9]{1,3}")
_SPACES = re.compile(r"\s+")


def _stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def content_terms(text: str) -> set[str]:
    return {_stem(token) for token in _WORD.findall(text.lower()) if token not in STOPWORDS}


def lexical_coverage(query: str, text: str) -> float:
    """Share of the query's content terms present in ``text`` (0 when the query has none)."""
    terms = content_terms(query)
    if not terms:
        return 0.0
    return len(terms & content_terms(text)) / len(terms)


def jaccard(left: str, right: str) -> float:
    a, b = content_terms(left), content_terms(right)
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def sentence_spans(text: str) -> list[str]:
    """Sentences (and lines) of ``text``, each a verbatim substring without edge whitespace."""
    sentences: list[str] = []
    for line in text.splitlines():
        start = 0
        for match in _SENTENCE_END.finditer(line):
            piece = line[start : match.start()].strip()
            if piece:
                sentences.append(piece)
            start = match.end()
        tail = line[start:].strip()
        if tail:
            sentences.append(tail)
    return sentences


# --- drafts ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SplitSentence:
    text: str  # without label tokens
    labels: tuple[str, ...]  # as written, e.g. "E3", "E 4", "e5", "E1234"


def is_valid_label(label: str) -> bool:
    return bool(_LABEL.fullmatch(label))


def _labels_in(token_body: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]", token_body) if part.strip()]


def split_draft(text: str) -> list[SplitSentence]:
    """H §8.1 step 2: sentences and their labels (a leading label belongs to the previous one)."""
    pieces: list[tuple[str, list[str]]] = []
    for raw in sentence_spans(text):
        leading: list[str] = []
        rest = raw
        while True:
            match = _LABEL_TOKEN.match(rest.lstrip())
            if match is None:
                break
            leading.extend(_labels_in(match.group(1)))
            rest = rest.lstrip()[match.end() :]
        if leading and pieces:
            pieces[-1][1].extend(leading)
            leading = []
        labels = leading + [
            label for token in _LABEL_TOKEN.findall(rest) for label in _labels_in(token)
        ]
        body = _SPACES.sub(" ", _LABEL_TOKEN.sub(" ", rest)).strip()
        body = re.sub(r"\s+([.,;:!?])", r"\1", body)
        if body:
            pieces.append((body, labels))
        elif labels and pieces:
            pieces[-1][1].extend(labels)
    return [SplitSentence(text=body, labels=tuple(labels)) for body, labels in pieces]


# --- numbers (H §8.2 V6) ---------------------------------------------------------------------

_MULTIPLIERS: Final = {
    "thousand": Decimal(1000),
    "million": Decimal(10) ** 6,
    "mn": Decimal(10) ** 6,
    "billion": Decimal(10) ** 9,
    "bn": Decimal(10) ** 9,
    "trillion": Decimal(10) ** 12,
}
_NUMBER = re.compile(
    r"(?:(?P<cur>[$€£])\s?)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<pct>%|percent\b|per cent\b))?"
    r"(?:\s?(?P<mult>thousand|million|billion|trillion|mn\b|bn\b))?"
    r"(?P<times>\s?[x×](?![A-Za-z]))?",
    re.IGNORECASE,
)
_EXCLUDE_BEFORE = re.compile(
    r"(?:\bitems?|\bnotes?|\bparts?|\bq|\bquarter|\bsections?|\brules?|\bexhibits?|\bex-|"
    r"\bfy|\bpage|\bstep|\bphase|\btier|\blevel)\s*$",
    re.IGNORECASE,
)
_MONTH_BEFORE = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*$", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class NumberToken:
    raw: str
    value: Decimal  # as written, without multiplier, always non-negative
    multiplier: Decimal  # 1 when no multiplier word
    percent: bool
    decimals: int  # digits after the decimal point as written

    @property
    def absolute(self) -> Decimal:
        return self.value * self.multiplier


def _token(match: re.Match[str]) -> NumberToken | None:
    digits = match.group("num").replace(",", "")
    try:
        value = Decimal(digits)
    except InvalidOperation:
        return None
    mult = (match.group("mult") or "").lower()
    decimals = len(digits.split(".")[1]) if "." in digits else 0
    return NumberToken(
        raw=match.group(0).strip(),
        value=value,
        multiplier=_MULTIPLIERS.get(mult, Decimal(1)),
        percent=match.group("pct") is not None,
        decimals=decimals,
    )


def extract_numbers(text: str, *, exclude_identifiers: bool = True) -> list[NumberToken]:
    """Numbers in ``text``; with ``exclude_identifiers`` years and identifiers are skipped."""
    found: list[NumberToken] = []
    for match in _NUMBER.finditer(text):
        token = _token(match)
        if token is None:
            continue
        if exclude_identifiers:
            before = text[max(0, match.start() - 12) : match.start()]
            after = text[match.end() : match.end() + 2]
            plain = (
                match.group("cur") is None
                and not token.percent
                and token.multiplier == 1
                and match.group("times") is None
                and "," not in match.group("num")
                and token.decimals == 0
            )
            hyphen_joined = before.endswith("-") and before[-2:-1].isalnum()
            if before[-1:].isalnum() or before.endswith("/") or hyphen_joined:
                continue  # part of an identifier such as "EX-99" or "Rule 12b-25"
            # A hyphen after a space, a bracket or nothing is a minus sign: "a pre-tax margin of -6.3%",
            # "net income of -2,444.0 million". Skipping those (live acceptance 2026-12-02) left every
            # negative figure the model wrote unchecked by V6; the magnitude is checked, as for any figure.
            if after[:1].isalpha() or (after[:1] == "-" and after[1:2].isalpha()):
                continue  # form names and ordinals: "10-K", "2nd"
            if plain and 1900 <= token.value <= 2099 and len(match.group("num")) == 4:
                continue  # a year
            if plain and _EXCLUDE_BEFORE.search(before):
                continue  # Item 7, Note 12, Q3, FY...
            if plain and token.value <= 31 and _MONTH_BEFORE.search(before):
                continue  # December 31
        found.append(token)
    return found


def rounds_to(candidate: Decimal, token: NumberToken) -> bool:
    """True when ``candidate`` (an absolute amount) displays as ``token`` at its precision."""
    try:
        scaled = abs(candidate) / token.multiplier
        quantum = Decimal(1).scaleb(-token.decimals)
        return scaled.quantize(quantum, rounding=ROUND_HALF_UP) == token.value.quantize(quantum)
    except InvalidOperation:
        return False


__all__ = [
    "STOPWORDS",
    "NumberToken",
    "SplitSentence",
    "content_terms",
    "extract_numbers",
    "is_valid_label",
    "jaccard",
    "lexical_coverage",
    "rounds_to",
    "sentence_spans",
    "split_draft",
]
