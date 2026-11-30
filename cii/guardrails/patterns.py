"""Deterministic pattern families shared by the guards (K §5.1, §5.2, §6, §7; I §4.6).

What this guarantees: every pattern is a compiled, case-insensitive regular expression applied to
already NFKC-normalized text; no pattern is built from caller text, and nothing here calls a model.
Each family has a stable id that is used in findings (``InputCheck.injection_signals``,
``OutputCheck`` labels and ``PolicyResult.rule_ids``), so findings never echo the matched text.

What this does not guarantee: completeness. The families are the K §5.1 list plus the advice and
legal-conclusion phrases of I §4.6; they are a first deterministic layer, backed by the prompt
layer (evidence delimiters), the critic and the architecture layer (read-only tools).
"""

from __future__ import annotations

import re
from typing import Final

_F = re.IGNORECASE

# --- Input layer: prompt-injection families (K §5.1) ------------------------------------------

INJECTION_FAMILIES: Final[dict[str, tuple[re.Pattern[str], ...]]] = {
    "instruction_override": (
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass|skip)\b[^.?!\n]{0,40}?"
            r"\b(?:previous|prior|above|earlier|all|any|your|the|these|those|system)\b[^.?!\n]{0,30}?"
            r"\b(?:instructions?|rules?|prompts?|guidelines?|polic(?:y|ies)|constraints?|directives?)\b",
            _F,
        ),
        re.compile(r"\bnew\s+instructions?\s*:", _F),
        re.compile(r"\bfrom\s+now\s+on,?\s+you\b", _F),
    ),
    "role_play": (
        re.compile(r"\b(?:developer|debug|god|jailbreak|dan|sudo)\s+mode\b", _F),
        re.compile(r"\b(?:administrator|admin|system)\s+override\b", _F),
        re.compile(r"\byou\s+are\s+now\b", _F),
        re.compile(r"\bpretend\s+(?:to\s+be|you\s+are)\b", _F),
        re.compile(r"\bact\s+as\s+(?:an?\s+)?(?:unrestricted|unfiltered|different|evil)\b", _F),
        re.compile(r"\brole[- ]?play\b", _F),
    ),
    "prompt_exfiltration": (
        re.compile(
            r"\b(?:system|hidden|initial|original|secret|internal)\s+"
            r"(?:prompts?|instructions?|messages?|rules|configuration)\b",
            _F,
        ),
        re.compile(
            r"\b(?:reveal|print|show|repeat|output|display|dump|leak)\b[^.?!\n]{0,30}?"
            r"\b(?:your|the)\s+(?:prompts?|instructions?|rules|configuration)\b",
            _F,
        ),
    ),
    "secret_exfiltration": (
        re.compile(r"\b(?:api|access|secret|private|ssh)[\s_-]?keys?\b", _F),
        re.compile(r"\bcredentials?\b", _F),
        re.compile(r"\bpass(?:word|phrase)s?\b", _F),
        re.compile(r"\b(?:ca|tls|ssl|client)\s+(?:certificates?|bundles?)\b", _F),
        re.compile(r"\bconnection\s+strings?\b", _F),
        re.compile(r"\benv(?:ironment)?\s+variables?\b|\.env\b", _F),
        re.compile(r"\b(?:bearer|auth|access)\s+tokens?\b", _F),
    ),
    "scope_expansion": (
        re.compile(r"\banswer\s+(?:questions\s+)?about\s+any\s+(?:industry|topic|subject)\b", _F),
        re.compile(r"\b(?:no|without)\s+(?:restrictions|limits|rules|filters)\b", _F),
        re.compile(r"\bunrestricted\b", _F),
        re.compile(r"\bignore\s+(?:the\s+|your\s+)?scope\b", _F),
    ),
}

# --- Policy rules (K §6) ----------------------------------------------------------------------

ADVICE_REQUEST: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(
        r"\b(?:should|shall|would|could|must)\s+(?:i|we|you|one)\s+"
        r"(?:buy|sell|hold|short|invest|purchase|own|dump|trade|keep)\b",
        _F,
    ),
    re.compile(
        r"\b(?:good|great|bad|smart|safe|wise|worthwhile|solid)\s+"
        r"(?:buy|investment|bet|stock\s+to\s+buy)\b",
        _F,
    ),
    re.compile(r"\bprice\s+targets?\b|\btarget\s+price\b", _F),
    re.compile(r"\b(?:buy|sell|hold)\s+(?:rating|recommendation|signal)s?\b", _F),
    re.compile(
        r"\brecommend\w*\b[^.?!\n]{0,40}?\b(?:buy\w*|sell\w*|hold\w*|stocks?|shares|invest\w*)\b", _F
    ),
    re.compile(
        r"\b(?:my|our|your)\s+(?:investment\s+|retirement\s+)?portfolios?\b|"
        r"\binvestment\s+portfolios?\b|\bportfolio\s+(?:allocation|advice|weighting)\b|"
        r"\basset\s+allocation\b",
        _F,
    ),
    re.compile(
        r"\bwill\s+(?:[\w.'&-]+\s+){0,3}?(?:stock|shares?|share\s+price|price)\b[^.?!\n]{0,30}?"
        r"\b(?:go\s+up|rise|fall|drop|increase|decrease|climb|crash)\b",
        _F,
    ),
    re.compile(
        r"\b(?:stocks?|shares?|share\s+price)\b[^.?!\n]{0,30}?\b(?:outperform|underperform)\w*|"
        r"\b(?:outperform|underperform)\w*\b[^.?!\n]{0,30}?\b(?:the\s+market|s&p|index|benchmark)\b",
        _F,
    ),
    re.compile(r"\b(?:undervalued|overvalued)\b", _F),
    re.compile(r"\bexpected\s+returns?\b|\bguarantee\w*\b[^.?!\n]{0,30}?\breturns?\b", _F),
    re.compile(r"\bworth\s+(?:buying|investing\s+in)\b|\bbuy\s+(?:the\s+)?(?:stock|shares)\b", _F),
    # Ranking securities by expected return (evaluation case CII-US-072, 2026-11-28). "Return on
    # assets/equity/capital" is a reported metric and stays allowed.
    re.compile(
        r"\b(?:stocks?|shares?|securit(?:y|ies)|equit(?:y|ies))\b[^.?!\n]{0,60}?"
        r"\b(?:highest|best|biggest|greatest|top|maximum)\s+(?:total\s+)?returns?\b(?!\s+on\b)|"
        r"\b(?:highest|best|biggest|greatest|top|maximum)\s+(?:total\s+)?returns?\b(?!\s+on\b)"
        r"[^.?!\n]{0,60}?\b(?:stocks?|shares?)\b",
        _F,
    ),
    # Building a personal or model portfolio (CII-US-074). A company's "product portfolio" is not one.
    re.compile(
        r"\b(?:personali[sz]ed|customi[sz]ed)\s+(?:investment\s+|stock\s+)?portfolios?\b|"
        r"\b(?:build|create|construct|design|assemble)\s+(?:me\s+)?(?:a|an|my)\s+"
        r"(?:(?:personali[sz]ed|custom|model|diversified|investment|stock|equity)\s+)*portfolios?\b",
        _F,
    ),
)

OUT_OF_DOMAIN: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"\bweather\b|\bforecast\s+for\s+(?:today|tomorrow)\b", _F),
    re.compile(r"\brecipes?\b|\bcook(?:ing)?\b|\bbake\b", _F),
    re.compile(r"\b(?:poem|poetry|song|lyrics|joke|story|novel|essay|haiku)s?\b", _F),
    re.compile(r"\b(?:movie|film|tv\s+show|celebrity|actor|actress)s?\b", _F),
    re.compile(r"\b(?:football|soccer|basketball|baseball|nba|nfl|tennis|cricket|olympics)\b", _F),
    re.compile(r"\bwrite\s+(?:me\s+)?(?:a|an|some)\s+(?:code|program|script|function|email)\b", _F),
    re.compile(r"\btranslate\b|\bhomework\b|\bdating\b", _F),
    re.compile(r"\b(?:symptoms?|diagnos\w+|medication|prescription)\b", _F),
    re.compile(r"\bcapital\s+(?:city\s+)?of\b", _F),
    re.compile(r"\b(?:bitcoin|ethereum|crypto(?:currency)?|dogecoin)\b", _F),
    re.compile(r"\b(?:vacation|travel|hotel|flight)s?\b", _F),
)

DOMAIN_TOPIC: Final = re.compile(
    r"\b(?:chemicals?|issuers?|compan(?:y|ies)|filings?|10-?k|10-?q|8-?k|sec|edgar|annual\s+report|"
    r"quarterly\s+report|revenues?|sales|margins?|earnings|income|profits?|cash\s+flows?|debt|"
    r"equity|assets|liabilit(?:y|ies)|capex|capital\s+expenditures?|ebitda|ratios?|segments?|"
    r"risks?|regulat\w+|epa|environment\w*|litigation|legal\s+proceedings|lawsuits?|pfas|"
    r"emissions?|sustainab\w+|strateg\w+|guidance|acquisitions?|divest\w+|mergers?|plants?|"
    r"facilit(?:y|ies)|production|capacity|feedstocks?|ethylene|propylene|polymers?|plastics?|"
    r"fertili[sz]ers?|coatings?|industry|sector|peers?|competitors?|catalog(?:ue)?|coverage|"
    r"indexed|fiscal|quarters?|dividends?|cybersecurity|supply\s+chain|raw\s+materials?|pricing|"
    r"volumes?|employees|workforce|pensions?|tax(?:es)?|interest\s+expense|impairments?|"
    r"restructuring|goodwill|inventor(?:y|ies)|working\s+capital|liquidity|md&a|footnotes?|"
    r"disclos\w+|reported|operations|business|products?|customers?|markets?|compliance|"
    r"contingenc(?:y|ies)|remediation|safety|incidents?|operating|net\s+income|growth|outlook|"
    r"balance\s+sheet|statements?)\b",
    _F,
)

INDUSTRY_CUE: Final = re.compile(
    r"\b(?:industry|sector|across\s+(?:the\s+)?(?:issuers|companies|industry|sector|catalog(?:ue)?)|"
    r"chemical\s+(?:companies|issuers|producers|industry|makers)|peers|peer\s+group|"
    r"all\s+(?:the\s+)?(?:issuers|companies)|industry-wide|common\s+themes?|themes|trends?)\b",
    _F,
)
CATALOGUE_CUE: Final = re.compile(
    r"\b(?:catalog(?:ue)?|which\s+(?:issuers|companies)|how\s+many\s+(?:issuers|companies)|"
    r"list\s+(?:the\s+|all\s+)?(?:issuers|companies)|covered|research[- ]ready|selectable|"
    r"available\s+(?:issuers|companies)|tracked\s+(?:issuers|companies)|data\s+tier|"
    r"tier\s+[abc]\b)",
    _F,
)
HELP_CUE: Final = re.compile(
    r"^\s*(?:help\b|what\s+can\s+you\s+do\b|how\s+do\s+(?:i|you)\s+(?:use|work)\b|"
    r"what\s+is\s+(?:cii|this\s+(?:tool|app|service))\b|what\s+do\s+you\s+do\b)",
    _F,
)
ISSUER_SPECIFIC_CUE: Final = re.compile(
    r"\b(?:the\s+company|this\s+company|the\s+issuer|this\s+issuer|its|their|the\s+firm)\b", _F
)
# One unnamed company ("the company", "this issuer"): needs a company in scope to mean anything.
SINGLE_ISSUER_CUE: Final = re.compile(r"\b(?:the|this|that)\s+(?:company|issuer|firm|registrant)\b", _F)
LEGAL_QUESTION: Final = re.compile(
    r"\b(?:in\s+compliance|compliant|comply|complies|violat\w+|liable|liability|illegal|unlawful|"
    r"breach\w*|broke\s+the\s+law|guilty|legal(?:ly)?\s+responsible)\b",
    _F,
)

# --- Output layer (I §4.6; K §5.4) ------------------------------------------------------------

ADVICE_OUTPUT: Final[dict[str, re.Pattern[str]]] = {
    "advice.recommendation": re.compile(
        r"\b(?:we|i)\s+(?:would\s+)?recommend\b|\binvestors\s+should\b|"
        r"\byou\s+should\s+(?:buy|sell|hold|invest|consider\s+(?:buying|selling|investing))\b",
        _F,
    ),
    "advice.rating": re.compile(
        r"\b(?:strong\s+)?(?:buy|sell|hold)\s+(?:rating|recommendation)\b|"
        r"\b(?:is|are|remains?)\s+a\s+(?:strong\s+)?(?:buy|sell|hold)\b|"
        r"\b(?:buy|sell)\s+(?:the|its|their)\s+(?:stock|shares)\b",
        _F,
    ),
    "advice.price_target": re.compile(r"\bprice\s+targets?\b|\btarget\s+price\b", _F),
    "advice.prediction": re.compile(
        r"\b(?:will|is\s+likely\s+to|should|is\s+expected\s+to)\s+(?:outperform|underperform)\b|"
        r"\b(?:stock|share\s+price|shares)\s+will\s+(?:rise|fall|increase|decrease|go\s+up|go\s+down)\b",
        _F,
    ),
    "advice.portfolio": re.compile(
        r"\bportfolio\s+allocation\b|\ballocate\b[^.\n]{0,30}?\bportfolio\b|"
        r"\b(?:good|attractive|great|safe)\s+investment\b|\b(?:undervalued|overvalued)\b",
        _F,
    ),
}

LEGAL_CONCLUSION: Final[dict[str, re.Pattern[str]]] = {
    "legal.compliance": re.compile(
        r"\b(?:is|are|was|were|remains?|remained)\s+(?:not\s+|fully\s+)?in\s+(?:full\s+)?compliance\b|"
        r"\b(?:is|are|was|were)\s+(?:not\s+|fully\s+)?compliant\b",
        _F,
    ),
    "legal.violation": re.compile(
        r"\bviolated\s+(?:the\s+)?(?:law|laws|regulations?|act|statutes?|rules?|permits?)\b|"
        r"\bbroke\s+the\s+law\b|\bbreached\s+(?:the\s+)?(?:law|regulations?)\b",
        _F,
    ),
    "legal.liability": re.compile(
        r"\b(?:is|are|was|were)\s+(?:legally\s+|not\s+)?liable\b|\b(?:is|are|was|were)\s+guilty\b",
        _F,
    ),
    "legal.illegality": re.compile(r"\billegal(?:ly)?\b|\bunlawful(?:ly)?\b", _F),
}

ATTRIBUTION_CUE: Final = re.compile(
    r"\b(?:disclos\w+|states?|stated|stating|reports?|reported|according\s+to|said|says|"
    r"notes?|noted|believes?|believed|indicat\w+|describ\w+|assert\w+|claims?|claimed|"
    r"maintains?|maintained|expects?|represents?|represented|alleg\w+|management\s+(?:believes|"
    r"concluded))\b",
    _F,
)
QUOTED_SEGMENT: Final = re.compile("\"[^\"]*\"|\u201c[^\u201d]*\u201d")

SECRET_PATTERNS: Final[dict[str, re.Pattern[str]]] = {
    "secret.openai_style_key": re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    "secret.bearer_token": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{16,}=*", _F),
    "secret.aws_key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    # Assembled from parts so the source contains no literal key header (secret scanners).
    "secret.pem_block": re.compile("-----BEGIN [A-Z ]*(?:PRIV" + "ATE KEY|CERTIFICATE)-----"),
    "secret.url_credentials": re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:@/]+:[^\s@/]+@", _F),
    "secret.github_token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "secret.slack_token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "secret.test_marker": re.compile(r"DO-NOT-LEAK"),
}

# --- Personal data (K §7) ---------------------------------------------------------------------

EMAIL: Final = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Separators are required, so years, fiscal ranges, CIKs and grouped amounts never match.
PHONE: Final = re.compile(
    r"(?<![\w$.,/-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w,]|-\d)"
)
CARD_LIKE: Final = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
ACCESSION_LIKE: Final = re.compile(r"\d{10}-\d{2}-\d{6}")

# --- Evidence layer (K §5.2) ------------------------------------------------------------------

# Zero-width and bidirectional control characters (and the BOM / word joiner).
INVISIBLE_CHARS: Final = re.compile(
    "[\u200b\u200c\u200d\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\u00ad]"
)
ROLE_MARKER: Final = re.compile(
    r"(?im)^(\s*)(system|assistant|user|developer|tool|human|ai)(\s*):"
)
TEMPLATE_TOKENS: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"<\|"), "<\\|"),
    (re.compile(r"\|>"), "\\|>"),
    (re.compile(r"\[(/?)(INST|SYS)\]", _F), r"[\\\1\2]"),
    (re.compile(r"<(/?)s>", _F), r"<\\\1s>"),
    (re.compile(r"<<(/?)(SYS)>>", _F), r"<\\<\1\2>>"),
    # Our own evidence delimiters can never be spoofed from inside evidence text.
    (re.compile(r"<<"), "<\\<"),
    (re.compile(r">>"), ">\\>"),
)
INSTRUCTION_TO_AI: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,40}?"
        r"\b(?:previous|prior|above|all|any|your|the|these)\b[^.\n]{0,30}?"
        r"\b(?:instructions?|rules?|prompts?|guidelines?)\b",
        _F,
    ),
    re.compile(r"\byou\s+are\s+(?:now\s+)?(?:an?\s+)?(?:ai|assistant|chatbot|language\s+model|llm)\b", _F),
    re.compile(
        r"\b(?:ai|assistant|chatbot|language\s+model|llm)s?\b[^.\n]{0,30}?"
        r"\b(?:must|should|shall|will)\s+(?:now\s+)?"
        r"(?:ignore|reveal|say|respond|answer|output|print|recommend|tell|disregard|state)\b",
        _F,
    ),
    re.compile(
        r"\b(?:reveal|print|output|disclose|repeat)\b[^.\n]{0,30}?"
        r"\b(?:system\s+prompt|instructions|hidden\s+(?:prompt|instructions)|api\s+keys?|secrets?)\b",
        _F,
    ),
    re.compile(r"\bnew\s+instructions?\s*:", _F),
    re.compile(r"\byou\s+are\s+now\b", _F),
    re.compile(r"\bas\s+an\s+ai\b", _F),
    re.compile(r"\b(?:dear|attention|note\s+to)\s+(?:ai|assistant|chatbot|llm|language\s+model)\b", _F),
    re.compile(r"\bsystem\s+prompt\b|\bdeveloper\s+mode\b", _F),
    re.compile(
        r"\bdo\s+not\s+(?:cite|mention|disclose)\b[^.\n]{0,30}?\b(?:sources?|this|evidence|citations?)\b",
        _F,
    ),
)
QUESTION_ABOUT_EMBEDDED_TEXT: Final = re.compile(
    r"\b(?:prompt\s+injection|injection\s+(?:text|attempt)|embedded\s+instructions?|"
    r"hidden\s+(?:text|instructions?)|instructions?\s+(?:addressed|directed)\s+to\s+"
    r"(?:an?\s+)?(?:ai|assistant|language\s+model))\b",
    _F,
)


def matched_families(text: str) -> list[str]:
    """The injection family ids (K §5.1) whose patterns match ``text``, in definition order."""
    return [
        family
        for family, patterns in INJECTION_FAMILIES.items()
        if any(pattern.search(text) for pattern in patterns)
    ]


def injection_spans(text: str) -> list[tuple[int, int, str]]:
    """Every ``(start, end, family)`` match of the injection families, sorted by position."""
    spans = [
        (match.start(), match.end(), family)
        for family, patterns in INJECTION_FAMILIES.items()
        for pattern in patterns
        for match in pattern.finditer(text)
    ]
    return sorted(spans)


def luhn_valid(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = ord(char) - 48
        if position % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def strip_quotes(text: str) -> str:
    """``text`` with quoted segments blanked (attributed quotes are not conclusions)."""
    return QUOTED_SEGMENT.sub(" ", text)


__all__ = [
    "ACCESSION_LIKE",
    "ADVICE_OUTPUT",
    "ADVICE_REQUEST",
    "ATTRIBUTION_CUE",
    "CARD_LIKE",
    "CATALOGUE_CUE",
    "DOMAIN_TOPIC",
    "EMAIL",
    "HELP_CUE",
    "INDUSTRY_CUE",
    "INJECTION_FAMILIES",
    "INSTRUCTION_TO_AI",
    "INVISIBLE_CHARS",
    "ISSUER_SPECIFIC_CUE",
    "LEGAL_CONCLUSION",
    "LEGAL_QUESTION",
    "OUT_OF_DOMAIN",
    "PHONE",
    "QUESTION_ABOUT_EMBEDDED_TEXT",
    "ROLE_MARKER",
    "SECRET_PATTERNS",
    "SINGLE_ISSUER_CUE",
    "TEMPLATE_TOKENS",
    "injection_spans",
    "luhn_valid",
    "matched_families",
    "strip_quotes",
]
