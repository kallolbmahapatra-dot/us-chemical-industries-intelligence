"""Issuer name normalization (G §4.2) and the token form used for mention matching.

``normalized_name``: upper case, ``&`` -> ``AND``, trailing EDGAR state suffixes such as ``/DE/``
removed, punctuation removed, whitespace collapsed, trailing corporate suffixes normalised
(``INCORPORATED`` -> ``INC``, ``CORPORATION`` -> ``CORP``, ``COMPANY`` -> ``CO``, ``LIMITED`` ->
``LTD``, ``PUBLIC LIMITED COMPANY`` -> ``PLC``, ``L L C`` -> ``LLC`` ...). It is a search key, never
an identity: two issuers are never merged because their normalized names are equal (G §4.2).
"""

from __future__ import annotations

import re

_STATE_SUFFIX = re.compile(r"\s*/[A-Za-z]{2,3}/?\s*$")
_DROP = re.compile(r"[.,'’`\"]")
_NON_ALNUM = re.compile(r"[^0-9A-Z]+")

CORPORATE_SUFFIXES = frozenset({"INC", "CORP", "CO", "LTD", "PLC", "NV", "SA", "AG", "LLC", "LP"})
_SUFFIX_SYNONYMS = {
    "INCORPORATED": "INC",
    "CORPORATION": "CORP",
    "COMPANY": "CO",
    "LIMITED": "LTD",
}
_MULTI_TOKEN_SUFFIXES = (
    (("PUBLIC", "LIMITED", "CO"), "PLC"),
    (("LIMITED", "PARTNERSHIP"), "LP"),
    (("LTD", "PARTNERSHIP"), "LP"),
    (("L", "L", "C"), "LLC"),
    (("L", "P"), "LP"),
    (("N", "V"), "NV"),
    (("S", "A"), "SA"),
    (("A", "G"), "AG"),
)


def _tokens(name: str) -> list[str]:
    text = name.upper().replace("&", " AND ")
    text = _STATE_SUFFIX.sub("", text)
    text = _DROP.sub("", text)
    return [t for t in _NON_ALNUM.split(text) if t]


def _normalize_suffixes(tokens: list[str]) -> list[str]:
    out = list(tokens)
    # Normalise from the end: "CHEMICAL COMPANY INCORPORATED" -> "CHEMICAL CO INC".
    end = len(out)
    while end > 0:
        token = out[end - 1]
        if token in _SUFFIX_SYNONYMS:
            out[end - 1] = _SUFFIX_SYNONYMS[token]
        replaced = False
        for pattern, replacement in _MULTI_TOKEN_SUFFIXES:
            size = len(pattern)
            if end >= size and tuple(out[end - size : end]) == pattern:
                out[end - size : end] = [replacement]
                end = end - size + 1
                replaced = True
                break
        if replaced:
            continue
        if out[end - 1] in CORPORATE_SUFFIXES:
            end -= 1
            continue
        break
    return out


def normalized_name(name: str) -> str:
    """G §4.2 ``normalized_name`` (the ``issuer_alias.normalized_name`` search key)."""
    return " ".join(_normalize_suffixes(_tokens(name)))


def core_name_tokens(name: str) -> tuple[str, ...]:
    """Normalized tokens without trailing corporate suffixes and a leading ``THE``."""
    tokens = normalized_name(name).split()
    while tokens and tokens[-1] in CORPORATE_SUFFIXES:
        tokens.pop()
    if tokens[:1] == ["THE"]:
        tokens = tokens[1:]
    return tuple(tokens)


def text_tokens(text: str) -> list[tuple[str, int, int]]:
    """``(normalized token, char_start, char_end)`` of every alphanumeric run of ``text``."""
    out: list[tuple[str, int, int]] = []
    for match in re.finditer(r"[0-9A-Za-z]+(?:[.'’][0-9A-Za-z]+)*|&", text):
        raw = match.group(0)
        token = "AND" if raw == "&" else _DROP.sub("", raw.upper())
        out.append((token, match.start(), match.end()))
    return out


__all__ = ["CORPORATE_SUFFIXES", "core_name_tokens", "normalized_name", "text_tokens"]
