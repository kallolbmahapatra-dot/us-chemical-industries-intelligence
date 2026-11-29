"""Deterministic issuer-name enforcement for composed answers (live finding L02, 2026-11-29).

Why this exists: in the live evaluation the chat model wrote "Ecology Lab Inc." for ECOLAB INC. while
the citation under the sentence named the right issuer and accession. The model's prose is otherwise
kept verbatim, but a misnamed issuer is a factual error a reader cannot detect from the sentence alone.

What it does: a company-name mention is a run of up to five capitalized words followed by a corporate
suffix ("... Inc.", "... Corp", "... Company", "... plc", ...). A mention is left alone when it is one
of the issuers in the answer's scope (same normalized core name, or a short form that is a prefix of
it, such as "Dow" for DOW INC.). A mention that is NOT an in-scope issuer but closely resembles exactly
one of them (character similarity >= ``MATCH_THRESHOLD``, the same first two letters, and clearly
better than any other issuer) is replaced by that issuer's display name. A mention directly after a
lowercase name connector ("DuPont de Nemours, Inc.") is the tail of a longer name and is not touched. Anything else, including other companies the filings
legitimately mention (a former parent, a counterparty), is left unchanged.

The input is the composed answer and the names of the in-scope issuers only; no model call, no
network, no document text. Replacements are returned so the caller can log them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher

MATCH_THRESHOLD = 0.72
MATCH_MARGIN = 0.08
_MIN_PREFIX = 3

_SUFFIX_WORDS = (
    "incorporated", "inc", "corporation", "corp", "company", "co", "lp", "l.p", "plc", "n.v", "nv",
    "ltd", "limited", "llc", "s.a", "sa", "ag", "se", "holdings", "holding", "group", "the",
)
_SUFFIX = (
    r"(?:Inc\.?|Incorporated|Corp\.?|Corporation|Co\.?|Company|L\.P\.|LP|plc|PLC|N\.V\.|Ltd\.?|"
    r"Limited|LLC|S\.A\.|AG|SE)"
)
_WORD = r"[A-Z][A-Za-z0-9&'\-]*\.?"
_MENTION = re.compile(rf"\b((?:{_WORD}\s+){{0,4}}{_WORD}),?\s+({_SUFFIX})(?![A-Za-z])")
_STATE_TAG = re.compile(r"/[A-Z]{2,3}/")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_LEADING = re.compile(r"^(?:The|A|An)\s+")
# A lowercase word that joins parts of one name ("DuPont de Nemours", "Bank of America"): a mention
# right after one is only the tail of a longer name and is never rewritten.
_CONNECTOR_BEFORE = re.compile(r"(?:^|\s)(?:de|du|des|da|del|der|van|von|la|le|of|and|y|e)\s+$")
_SHARED_INITIAL = 2


def _words(name: str) -> tuple[str, ...]:
    words = _NON_ALNUM.sub(" ", _STATE_TAG.sub(" ", name).lower().replace("&", " ")).split()
    while words and words[-1] in _SUFFIX_WORDS:
        words.pop()
    while words and words[0] == "the":
        words.pop(0)
    return tuple(words)


def _core(name: str) -> str:
    return "".join(_words(name))


def display_name(name: str) -> str:
    """A readable form of an SEC conformed name ("ECOLAB INC." -> "Ecolab Inc."); mixed-case names
    are returned unchanged apart from the state tag ("DOW CHEMICAL CO /DE/" -> "Dow Chemical Co")."""
    cleaned = " ".join(_STATE_TAG.sub(" ", name).split())
    if cleaned != cleaned.upper():
        return cleaned
    out = []
    for token in cleaned.split(" "):
        letters = re.sub(r"[^A-Za-z]", "", token)
        if letters and len(letters) <= 4 and not re.search(r"[AEIOU]", letters):
            out.append(token)  # an acronym without vowels: CF, FMC, PPG, LSB, LP, PLC
        else:
            out.append("-".join(part[:1].upper() + part[1:].lower() for part in token.split("-")))
    return " ".join(out)


@dataclass(frozen=True, slots=True)
class NameReplacement:
    written: str
    replaced_by: str
    similarity: float


class IssuerNameGuard:
    def __init__(self, names: Iterable[str]) -> None:
        unique = {display_name(n): _words(n) for n in names if n and _words(n)}
        self._issuers = [(display, "".join(words)) for display, words in unique.items()]
        self._word_lists = set(unique.values())

    def _is_known(self, words: tuple[str, ...]) -> bool:
        """An in-scope issuer, or a word-level short form of one ("Air Products" for AIR PRODUCTS &
        CHEMICALS; "Dow Chemical" is TDCC or a longer form of Dow): never a character-level prefix."""
        for known in self._word_lists:
            shorter, longer = sorted((words, known), key=len)
            if longer[: len(shorter)] == shorter and len("".join(shorter)) >= _MIN_PREFIX:
                return True
        return False

    def _best(self, core: str, allowed: set[str] | None = None) -> tuple[str, float] | None:
        scored = sorted(
            ((SequenceMatcher(None, core, known).ratio(), display) for display, known in self._issuers),
            reverse=True,
        )
        if allowed is not None and scored and scored[0][1] not in allowed:
            return None  # the closest issuer is not one the sentence cites: never rewrite toward it
        if not scored or scored[0][0] < MATCH_THRESHOLD:
            return None
        best_core = next(known for display, known in self._issuers if display == scored[0][1])
        if core[:_SHARED_INITIAL] != best_core[:_SHARED_INITIAL]:
            return None  # a misspelling keeps the name's first letters ("Ecology Lab" / Ecolab)
        if len(scored) > 1 and scored[0][0] - scored[1][0] < MATCH_MARGIN:
            return None  # ambiguous between two issuers: leave the text as written
        return scored[0][1], scored[0][0]

    def enforce(self, text: str, targets: Iterable[str] | None = None) -> tuple[str, list[NameReplacement]]:
        """Rewrite misnamed mentions. ``targets``: the names a rewrite may produce (the issuers the
        sentence's own citations belong to); ``None`` allows any in-scope issuer.

        Only the trailing words of a captured run are ever replaced: "Most Mosaic Company" keeps
        "Most" (review finding 2026-11-30: leading words were swallowed). If any trailing part of
        the run is an in-scope name, the mention is correct and left alone."""
        if not self._issuers or not text:
            return text, []
        allowed = None if targets is None else {display_name(t) for t in targets}
        if allowed is not None and not allowed:
            return text, []
        replacements: list[NameReplacement] = []

        def repl(match: re.Match[str]) -> str:
            if _CONNECTOR_BEFORE.search(text, 0, match.start()):
                return match.group(0)
            run = _LEADING.sub("", match.group(1))
            tokens = run.split()
            best: tuple[int, str, float] | None = None
            for start in range(len(tokens)):
                tail_words = " ".join(tokens[start:])
                core = _core(tail_words)
                if not core:
                    continue
                if self._is_known(_words(tail_words)):
                    return match.group(0)  # a trailing part is an in-scope name: correct as written
                found = self._best(core, allowed)
                if found is not None and (best is None or found[1] > best[2]):
                    best = (start, found[0], found[1])
            if best is None:
                return match.group(0)
            start, display, score = best
            kept = " ".join(tokens[:start])
            prefix = match.group(1)[: len(match.group(1)) - len(run)] + (kept + " " if kept else "")
            replacements.append(NameReplacement(match.group(0), display, round(score, 3)))
            # keep sentence punctuation that the suffix pattern consumed ("Inc." at a sentence end)
            tail = "." if match.group(0).endswith(".") and not display.endswith(".") else ""
            return f"{prefix}{display}{tail}"

        return _MENTION.sub(repl, text), replacements


__all__ = ["MATCH_MARGIN", "MATCH_THRESHOLD", "IssuerNameGuard", "NameReplacement", "display_name"]
