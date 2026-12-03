"""Deterministic planning: fast path, fallback plans and plan validation (I §4.3, §8).

* ``fast_path`` (``plan_source = deterministic_fast_path``, no model call): a catalogue question,
  a help request, or exactly one metric keyword (metric catalogue ``keyword_map``) with exactly
  one target issuer.
* ``fallback_plan`` (``deterministic_fallback``, used only after LLM planning failed): keyword
  intent detection plus the I §4.3 template of that intent.
* ``validate_plan``: the I §4.3 semantic checks in order — every CIK in the allowed set, tools
  allowed for the intent, args valid for the planner schema of the tool, ``metric_id`` in the
  catalogue, ``depends_on`` names earlier steps, no duplicate step. Messages are short and
  structural (``steps[1].tool: not allowed for intent comparison``); they never quote model text.
* ``parse_plan``: I §8 steps 1-4 (strict extraction, ``json.loads``, Pydantic).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from cii.agents.json_extract import JsonExtractionError, extract_json_object
from cii.contracts.agent import PLAN_VERSION, Plan, PlanStep, TimeScope
from cii.contracts.enums import Intent, PeriodBasis, ToolName
from cii.contracts.facts import PeriodSpec
from cii.contracts.issuer import IssuerRef
from cii.contracts.tools import PLANNER_ARG_MODELS

_F = re.IGNORECASE
CATALOGUE = re.compile(
    r"\b(?:catalog(?:ue)?|covered|research[- ]ready|selectable|"
    r"available\s+(?:issuers|companies)|tracked\s+(?:issuers|companies)|data\s+tier)",
    _F,
)
# "Which companies ...?", "How many companies ...?" and "List the companies ..." are catalogue
# questions only when they ask nothing else ("Which companies can I research?", "How many companies
# are there?", "List all issuers"). "Which companies describe producing titanium dioxide?" asks about
# the filings: sent to catalogue_lookup it retrieved nothing and the answer abstained (live check
# 2026-11-29); "How many companies disclose PFAS liabilities?" and "List the companies that produce
# titanium dioxide" were routed the same way.
WHICH_ISSUERS = re.compile(
    r"\b(?:which|how\s+many|list\s+(?:the\s+|all\s+)?)\s*(?:issuers|companies)\b", _F
)
_CATALOGUE_WORDS = frozenset(
    [
        "how", "many", "all",
        "which", "issuers", "companies", "are", "is", "can", "could", "do", "does", "i", "we", "you", "me",
        "us", "my", "our", "cii", "the", "a", "an", "in", "on", "of", "for", "to", "there", "this", "here",
        "be", "been", "currently", "now", "today", "right", "ask", "about", "query", "search", "select",
        "pick", "choose", "research", "researched", "researchable", "included", "include", "supported",
        "support", "offered", "offer", "available", "tracked", "track", "indexed", "searchable", "have",
        "has", "data", "tool", "app", "service", "system", "corpus", "scope", "database", "list", "show",
    ]
)


def is_catalogue_question(question: str) -> bool:
    """Whether the question asks about the catalogue itself rather than about the filings."""
    if CATALOGUE.search(question):
        return True
    if not WHICH_ISSUERS.search(question):
        return False
    return set(re.findall(r"[a-z]+", question.lower())) <= _CATALOGUE_WORDS


HELP = re.compile(
    r"^\s*(?:help\b|what\s+can\s+you\s+do\b|how\s+do\s+(?:i|you)\s+(?:use|work)\b|"
    r"what\s+is\s+(?:cii|this\s+(?:tool|app|service))\b|what\s+do\s+you\s+do\b)",
    _F,
)
RISK = re.compile(
    r"\b(?:risks?|risk\s+factors|regulat\w+|epa|environmental|litigation|legal\s+proceedings|"
    r"lawsuits?|pfas|compliance|contingenc\w+|remediation|investigations?|penalt\w+|emissions|"
    r"cybersecurity|liabilit\w+)\b",
    _F,
)
INDUSTRY = re.compile(
    r"\b(?:industry|sector|across\s+(?:the\s+)?(?:issuers|companies|industry)|peers|"
    r"chemical\s+(?:companies|issuers|producers)|common\s+themes?|themes|trends?|all\s+issuers)\b",
    _F,
)
COMPARISON = re.compile(
    r"\b(?:compare[sd]?|comparison|comparing|versus|vs\.?|relative\s+to|higher\s+than|"
    r"lower\s+than|which\s+(?:company|issuer)\s+(?:has|had|reported))\b",
    _F,
)
LATEST = re.compile(
    r"\b(?:latest|most\s+recent|newest|last\s+(?:filing|10-?k|10-?q|annual\s+report|quarterly\s+report)|"
    r"between\s+filings|since\s+the\s+(?:prior|previous|last)\s+(?:filing|10-?k|10-?q))\b",
    _F,
)
_FISCAL_YEAR = re.compile(r"\b(?:fy|fiscal(?:\s+years?)?)\s*'?(20\d{2}|19\d{2})\b|\b(20\d{2})\s+fiscal\s+year\b", _F)
# A list of years after a fiscal-year mention: "fiscal 2024 and 2025", "fiscal years 2018, 2020 and
# 2025", "FY2018 vs FY2025". Ranges ("2018 to 2025") are not expanded: which years are meant is a guess.
_FISCAL_YEAR_LIST = re.compile(
    r"\b(?:fy|fiscal(?:\s+years?)?)\s*'?((?:19|20)\d{2})\b"
    r"((?:\s*(?:,|and|&|or|vs\.?|versus|compared\s+(?:with|to))\s*(?:(?:fy|fiscal(?:\s+years?)?)\s*'?)?(?:19|20)\d{2}\b)*)",
    _F,
)
_YEAR_IN_LIST = re.compile(r"(?:19|20)\d{2}")
# A question that also asks for narrative context ("What did Dow say about the drivers of revenue in
# fiscal 2025?"): the fallback adds a retrieval step next to the calculation.
_QUALITATIVE = re.compile(r"\b(?:say|says|said|describe[sd]?|explain(?:s|ed)?|discuss(?:es|ed)?|drivers?|why|reasons?)\b", _F)
_QUARTER = re.compile(r"\bq([1-4])\s*(?:fy)?\s*'?(20\d{2})\b|\b(20\d{2})\s*q([1-4])\b", _F)
_LATEST_QUARTER = re.compile(r"\b(?:latest|most\s+recent|last)\s+quarter\b", _F)
_YEAR = re.compile(r"\b(?:in|for|during)\s+(20\d{2})\b", _F)

RISK_SECTIONS = ["10K.ITEM_1A", "10K.ITEM_3", "10K.ITEM_7", "10Q.P2_ITEM_1", "10Q.P2_ITEM_1A"]
ALLOWED_TOOLS: dict[Intent, frozenset[str]] = {
    Intent.company_fact: frozenset({"filing_registry_lookup", "hybrid_retrieve"}),
    Intent.financial_metric: frozenset({"calculate_metric", "hybrid_retrieve", "financial_fact_lookup"}),
    Intent.comparison: frozenset({"compare_metrics", "hybrid_retrieve"}),
    Intent.risk_regulatory: frozenset({"hybrid_retrieve", "filing_registry_lookup"}),
    Intent.industry_research: frozenset({"hybrid_retrieve"}),
    Intent.catalogue_question: frozenset({"catalogue_lookup"}),
    Intent.help: frozenset(),
}
ANSWER_STYLE: dict[Intent, str] = {
    Intent.company_fact: "narrative",
    Intent.financial_metric: "metric_with_context",
    Intent.comparison: "comparison_table",
    Intent.risk_regulatory: "narrative",
    Intent.industry_research: "theme_list",
    Intent.catalogue_question: "catalogue",
    Intent.help: "narrative",
}
MAX_STEPS = 6
MAX_RETRIEVAL_TARGETS = 5
MAX_METRIC_STEPS = 3


@dataclass(frozen=True, slots=True)
class PlanningInputs:
    """What the deterministic planners read. ``question`` is the normalized question."""

    question: str
    query_text: str  # redacted question, <= 300 characters (retrieval query text)
    scope: list[IssuerRef]  # research-ready selection (or the industry scope)
    mentions: list[IssuerRef] = field(default_factory=list)
    metric_basis: Mapping[str, PeriodBasis] = field(default_factory=dict)
    keyword_map: Mapping[str, Sequence[str]] = field(default_factory=dict)
    # conversation context (the question this one follows up, ``cii.agents.conversation``)
    context_metrics: Sequence[str] = ()
    context_period: PeriodSpec | None = None

    @property
    def targets(self) -> list[IssuerRef]:
        """The named issuers of the selection, or the whole selection when none is named.

        A selected issuer also counts as named when the question uses its distinctive first name word
        ("Compare Dow and Eastman" with EASTMAN CHEMICAL CO selected): catalogue matching needs the
        full name, and a deregistered namesake ("EASTMAN CO") can hold the short one. Live acceptance
        2026-11-30 (L05): only Dow was recognized, so the fallback plan dropped selected Eastman.
        Only selected issuers are considered, so this never widens the scope.
        """
        in_scope = {ref.issuer_id for ref in self.scope}
        named = [ref for ref in self.mentions if ref.issuer_id in in_scope]
        if named:
            words = set(_NAME_WORD.findall(self.question.lower()))
            named += [ref for ref in self.scope if _short_name(ref.name) in words]
        unique: dict[UUID, IssuerRef] = {}
        for ref in named or self.scope:
            unique.setdefault(ref.issuer_id, ref)
        return list(unique.values())


_NAME_WORD = re.compile(r"[a-z0-9]+")
# Words that do not identify a company on their own (legal forms and common name words).
_GENERIC_NAME_WORDS = frozenset({
    "the", "inc", "corp", "corporation", "co", "company", "companies", "ltd", "limited", "plc", "llc",
    "lp", "nv", "sa", "ag", "se", "holdings", "holding", "group", "international", "industries",
    "industrial", "chemical", "chemicals", "american", "national", "united", "global", "resources",
    "partners", "products", "materials", "technologies", "solutions", "new", "us", "usa",
})


def _short_name(name: str) -> str | None:
    """First distinctive word of a company name (``None`` when it has none of 3+ letters)."""
    for word in _NAME_WORD.findall(name.lower()):
        if word not in _GENERIC_NAME_WORDS and len(word) >= 3 and not word.isdigit():
            return word
    return None


def detect_metrics(question: str, keyword_map: Mapping[str, Sequence[str]]) -> list[str]:
    """Metric ids whose keywords occur in ``question`` (longest keyword first, no overlaps)."""
    phrases = sorted(
        ((keyword.lower(), metric) for metric, keywords in keyword_map.items() for keyword in keywords),
        key=lambda pair: (-len(pair[0]), pair[0]),
    )
    lowered = question.lower()
    taken: list[tuple[int, int]] = []
    found: list[tuple[int, str]] = []
    for phrase, metric in phrases:
        # a plural or possessive form counts ("operating margins", "revenues", "net income's"):
        # live 2026-12-02, "revenue and operating margins" detected no metric at all
        for match in re.finditer(
            rf"(?<![a-z0-9]){re.escape(phrase)}(?:s|es|'s|’s)?(?![a-z0-9])", lowered
        ):
            span = (match.start(), match.end())
            if any(span[0] < end and span[1] > start for start, end in taken):
                continue
            taken.append(span)
            found.append((span[0], metric))
    ordered: list[str] = []
    for _position, metric in sorted(found):
        if metric not in ordered:
            ordered.append(metric)
    return ordered


def detect_period(question: str, basis: PeriodBasis | None) -> PeriodSpec:
    quarter = _QUARTER.search(question)
    if quarter is not None:
        q = int(quarter.group(1) or quarter.group(4))
        year = int(quarter.group(2) or quarter.group(3))
        if q in (1, 2, 3):
            return PeriodSpec(kind="fiscal_quarter", fiscal_year=year, fiscal_quarter=q)
        return PeriodSpec(kind="fiscal_year", fiscal_year=year)
    if _LATEST_QUARTER.search(question):
        return PeriodSpec(kind="latest_quarter")
    fiscal = _FISCAL_YEAR.search(question) or _YEAR.search(question)
    if fiscal is not None:
        # INSTANT metrics too: a fiscal-year spec resolves to the balance sheet at that fiscal-year
        # end (H §10.5; cii.finance.periods). Review finding 2026-11-30: the year was dropped and
        # the latest balance sheet answered a question about fiscal 2018.
        year_text = next(group for group in fiscal.groups() if group)
        return PeriodSpec(kind="fiscal_year", fiscal_year=int(year_text))
    if basis is PeriodBasis.INSTANT:
        return PeriodSpec(kind="latest_instant")
    if basis in (PeriodBasis.Q, PeriodBasis.YTD):
        return PeriodSpec(kind="latest_quarter")
    return PeriodSpec(kind="latest_fy")


def detect_time_scope(question: str) -> TimeScope:
    period = detect_period(question, None)
    if period.kind == "fiscal_year":
        return TimeScope(kind="fiscal_year", fiscal_year=period.fiscal_year)
    if period.kind == "fiscal_quarter":
        return TimeScope(
            kind="fiscal_quarter", fiscal_year=period.fiscal_year, fiscal_quarter=period.fiscal_quarter
        )
    if period.kind == "latest_quarter":
        return TimeScope(kind="latest_quarter")
    return TimeScope(kind="latest" if LATEST.search(question) else "any")


def _step(n: int, tool: str, args: dict[str, Any], purpose: str, depends_on: list[str] | None = None) -> PlanStep:
    return PlanStep(
        step_id=f"s{n}",
        tool=tool,
        args=args,
        depends_on=depends_on or [],
        purpose=purpose[:120],
    )


def _plan(intent: Intent, targets: list[IssuerRef], question: str, steps: list[PlanStep]) -> Plan:
    return Plan(
        plan_version=PLAN_VERSION,
        intent=intent,
        target_ciks=[ref.cik for ref in targets][:12],
        time_scope=detect_time_scope(question),
        steps=steps[:MAX_STEPS],
        answer_style=ANSWER_STYLE[intent],
    )


def _period_json(spec: PeriodSpec) -> dict[str, Any]:
    return spec.model_dump(mode="json", exclude_none=True)


def catalogue_plan(inputs: PlanningInputs) -> Plan:
    targets = inputs.mentions or inputs.scope
    unique = list({ref.issuer_id: ref for ref in targets}.values())[:12]
    step = _step(
        1,
        "catalogue_lookup",
        {"issuer_ciks": [ref.cik for ref in unique], "include_availability": True},
        "catalogue entries",
    )
    return _plan(Intent.catalogue_question, unique, inputs.question, [step])


# --- deterministic financial plans ------------------------------------------------------------
#
# A question that asks for financial figures of named companies has one right plan: the metrics it
# names (or the standard set its analysis needs), for each company, for the period it names. The
# live acceptance of 2026-12-02 showed what leaving that plan to the 8B model costs: "Compare Dow and
# Eastman Chemical's revenue and operating margins" ran no calculation, "Evaluate LyondellBasell's
# financial health" retrieved pension tables, and "What was its operating income?" was answered
# about another company. These plans are built from the question, the metric catalogue and the
# scope alone; risk and narrative questions still go to the model planner.

# Reported line items (supplementary catalogue) and metrics the normative keyword map has no words
# for. Used when the question asks for a figure (``_FIGURE_CUE``); "What drove revenue?" is not one.
REPORTED_METRIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    # not bare "sales": "Dow's sales to China" is not total revenue
    "revenue_fy": ("total revenues", "total revenue", "revenues", "revenue", "net sales", "total sales"),
    "net_income_fy": ("net income", "net loss", "net earnings", "net profit", "bottom line"),
    "gross_profit_fy": ("gross profit",),
    "operating_income_fy": (
        "operating income", "operating profit", "operating earnings", "income from operations",
        "operating loss",
    ),
    "operating_cash_flow_fy": (
        "operating cash flow", "cash flow from operations", "cash flows from operations",
        "cash from operations", "cash provided by operating activities",
        "cash generated from operations", "cash from operating activities",
    ),
    "cost_of_revenue_fy": ("cost of revenue", "cost of sales", "cost of goods sold", "cogs"),
    "total_assets": ("total assets",),
    "total_liabilities": ("total liabilities",),
    "total_debt_v1": ("total debt", "debt level", "debt load", "borrowings", "indebtedness"),
    "pretax_income_fy": ("pre-tax income", "pretax income", "income before income taxes", "earnings before taxes"),
    "pretax_margin_fy": ("pre-tax margin", "pretax margin"),
}
_FIGURE_CUE = re.compile(
    r"\b(?:what\s+(?:was|were|is|are)|what's|how\s+much|how\s+did|how\s+has|how\s+have|show|give|"
    r"tell\s+me|list|reported?|reports|compare[sd]?|comparison|comparable|versus|vs\.?|latest|"
    r"annual|fiscal|quarter(?:ly)?|year|fy\s*'?\d{2,4}|(?:19|20)\d{2}|total|amount|figures?|values?|"
    r"levels?|chang(?:e|ed|es|ing)|grow(?:th|n|ing)?|increas(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|"
    r"declin(?:e|ed|es|ing)|trend|higher|lower|better|worse|margins?|ratio|numbers?|metrics?)\b",
    _F,
)
_TREND = re.compile(
    r"\b(?:chang(?:e|ed|es|ing)|grow(?:th|n|ing)?|increas(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|"
    r"declin(?:e|ed|es|ing)|trend|year[- ]over[- ]year|yoy|vs\.?\s+(?:the\s+)?prior\s+year)\b",
    _F,
)
# Analyses that need a standard set of metrics (order = priority; a plan keeps at most six). The
# first two (health, results/performance) apply whatever else is named; the narrower ones
# (profitability, liquidity, debt, cash flow) only when the question names no metric itself:
# "What was Dow's gross margin?" asks for the gross margin, not for every margin.
_BROAD_ANALYSES = 2
_ANALYSES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (
        re.compile(
            r"\bfinancial(?:ly)?\s+(?:health|healthy|condition|position|strength|strong|stability|"
            r"stable|profile|standing|soundness|sound)|\bhealth\s+of\b|\bhow\s+healthy\b|"
            r"\b(?:overall|financial)\s+(?:analysis|assessment)|\bfundamentals\b|\bsolvency\b",
            _F,
        ),
        (
            "revenue_growth_yoy_fy", "operating_margin_fy", "net_profit_margin_fy",
            "free_cash_flow_v1", "current_ratio", "debt_to_equity_v1",
        ),
    ),
    (
        re.compile(
            r"\b(?:financial|annual|quarterly|latest|recent|operating)\s+(?:results|performance)|"
            r"\bresults\s+of\b|\bperform(?:ance|ed|ing)?\b|\banaly[sz](?:e|is)\b.*\bfinancials?\b|"
            r"\bfinancials?\b.*\banaly[sz](?:e|is)\b",
            _F,
        ),
        (
            "revenue_fy", "revenue_growth_yoy_fy", "gross_margin_fy", "operating_margin_fy",
            "net_income_fy", "operating_cash_flow_fy",
        ),
    ),
    (
        re.compile(
            r"\bprofitab(?:le|ility)\b|\bmargin\s+(?:trends?|profile|performance|pressure|compression|"
            r"expansion|squeeze)\b|\b(?:their|its|the)\s+margins\b|\bearnings\s+quality\b",
            _F,
        ),
        (
            "gross_margin_fy", "operating_margin_fy", "net_profit_margin_fy", "revenue_growth_yoy_fy",
            "operating_income_growth_yoy_fy",
        ),
    ),
    (
        re.compile(r"\bliquidity\b|\bliquid\b|\bshort[- ]term\s+obligations\b", _F),
        ("current_ratio", "working_capital", "operating_cash_flow_fy", "free_cash_flow_v1"),
    ),
    (
        re.compile(r"\b(?:debt|leverage[d]?|indebted(?:ness)?|borrowings|gearing|solvent)\b", _F),
        ("total_debt_v1", "debt_to_equity_v1", "interest_coverage_oi_v1"),
    ),
    (
        re.compile(r"\bcash\s+(?:flows?|generation|generated)\b", _F),
        (
            "operating_cash_flow_fy", "free_cash_flow_v1", "capex_fy", "operating_cash_flow_margin_fy",
            "cash_conversion_fy",
        ),
    ),
)
# A question that refers back to the previous answer's figures ("Compare that with Eastman", "Show me
# the evidence supporting that comparison"): it inherits the previous question's metrics.
_BACK_REFERENCE = re.compile(
    r"\b(?:that|this|those|these|them|same|comparison|compare[sd]?|figures?|numbers?|metrics?|"
    r"values?|evidence|supporting|support|sources?|filings?)\b",
    _F,
)
# "Compare Dow and Eastman" names nothing to compare: the standard results set is compared.
_BARE_COMPARISON_WORDS = frozenset(
    {"compare", "comparison", "comparing", "versus", "vs", "and", "with", "to", "the", "of", "how",
     "do", "does", "against", "between", "please", "can", "you", "me", "a", "an", "s", "their",
     "financials", "financially", "companies"}
)
MAX_COMPARE_METRICS = 6  # ComparisonRequest.metric_ids max_length
_COMPANIONS = {"debt_to_equity_v1": "total_debt_v1"}
# Debt named as one of several things a question asks about: "... operating margin and debt", "debt levels".
# Not "net debt" (a different measure, not in the catalogue) and not a risk or maturity phrase, which the
# risk route handles.
_NAMED_DEBT = re.compile(
    r"(?<!net\s)\b(?:debt|indebtedness|borrowings)\b(?!\s*(?:-|\s)\s*(?:to|maturit\w*|covenant\w*|risk\w*|financing))",
    _F,
)
# Liquidity and debt words that make a risk question also a question about figures ("debt maturity,
# liquidity and financing risk"): the figures are calculated and the risk sections retrieved.
_FINANCIAL_RISK = (3, 4)  # indexes in _ANALYSES: liquidity, debt
# An annual question, or an analysis that mixes fiscal-year and balance-sheet metrics, reads the balance
# sheet at the same fiscal-year end as its flows. Live 2026-12-02: a "latest available annual" health
# assessment paired FY2025 margins with the current ratio of the 30 September 2026 10-Q.
_ANNUAL = re.compile(r"\b(?:annual(?:ly)?|fiscal|year[- ]end|10-?k|fy)\b", _F)
# "Show me the SEC filing evidence supporting that comparison": the figures again, and filing text.
_EVIDENCE_REQUEST = re.compile(
    r"\b(?:evidence|sources?|support(?:s|ing|ed)?|citations?|cite|quote|excerpts?|where\s+(?:does|did)\s+"
    r"(?:it|the\s+filing)\s+say)\b",
    _F,
)
# Search words for the filing passages behind each metric (MD&A results and the financial statements).
_SALES = "net sales revenue"
# Not "income before income taxes": live acceptance 2026-12-02 (Scenario 5, turn 5) that phrase ranked Dow's
# "Income Taxes" MD&A section and its income-tax note above the passages behind the comparison. A margin's
# evidence is its numerator and its denominator, so margins also search for the sales lines (the income
# statement and the results-of-operations discussion state both).
_OPERATING = "operating income results of operations"
_NET = "net income loss attributable"
_CASH = "cash provided by operating activities capital expenditures"
_DEBT = "total debt long-term debt borrowings"
_LIQUIDITY = "liquidity current assets current liabilities"
_METRIC_SEARCH_TERMS: dict[str, str | tuple[str, ...]] = {
    "revenue_fy": _SALES, "revenue_growth_yoy_fy": _SALES, "revenue_growth_yoy_quarter": _SALES,
    "cost_of_revenue_fy": "cost of sales", "gross_profit_fy": "gross margin cost of sales",
    "gross_margin_fy": "gross margin cost of sales", "operating_income_fy": _OPERATING,
    "operating_margin_fy": (_SALES, _OPERATING), "operating_income_growth_yoy_fy": _OPERATING,
    "pretax_income_fy": "income before income taxes", "pretax_margin_fy": (_SALES, "income before income taxes"),
    "net_income_fy": _NET, "net_profit_margin_fy": _NET, "return_on_assets_avg_fy": _NET,
    "operating_cash_flow_fy": _CASH, "operating_cash_flow_margin_fy": _CASH, "free_cash_flow_v1": _CASH,
    "cash_conversion_fy": _CASH, "capex_fy": "capital expenditures", "ebitda_oi_plus_da_v1": _OPERATING,
    "total_debt_v1": _DEBT, "debt_to_equity_v1": _DEBT, "interest_coverage_oi_v1": "interest expense",
    "current_ratio": _LIQUIDITY, "working_capital": _LIQUIDITY, "total_assets": "total assets",
    "total_liabilities": "total liabilities",
}
STATEMENT_SECTIONS = ["10K.ITEM_7", "10K.ITEM_8"]
# The purpose of the retrieval steps behind "show me the evidence" (``_evidence_steps``): the executor adds
# the issuer's calculation figures to their search and the critic quotes the passage that states them.
EVIDENCE_PURPOSE = "filing evidence"


def requested_metrics(inputs: PlanningInputs) -> list[str]:
    """The metrics a question asks for, in priority order (empty: it asks for no figures).

    Named metrics first (normative keywords always; reported line items when the question asks for a
    figure), then the standard set of an analysis it asks for ("financial health", "profitability",
    "debt and liquidity"); with neither, the previous question's metrics when this question refers
    back to its answer. "Revenue" with a change or growth word is revenue growth (both years' revenue
    are its inputs).
    """
    question = inputs.question
    offered = set(inputs.metric_basis) or None

    def available(ids: Sequence[str]) -> list[str]:
        return [m for m in ids if offered is None or m in offered]

    keywords: dict[str, list[str]] = {metric: list(words) for metric, words in inputs.keyword_map.items()}
    if _FIGURE_CUE.search(question):
        for metric, words in REPORTED_METRIC_KEYWORDS.items():
            keywords.setdefault(metric, []).extend(words)
    # one pass over both maps: question order, longest phrase first ("revenue growth" is not revenue)
    metrics = available(detect_metrics(question, keywords))
    if "revenue_fy" in metrics and _TREND.search(question) and (offered is None or "revenue_growth_yoy_fy" in offered):
        metrics = [m for m in metrics if m != "revenue_fy"]
        if "revenue_growth_yoy_fy" not in metrics:
            metrics.insert(0, "revenue_growth_yoy_fy")
    # a ratio is shown with the defined figure it divides: debt-to-equity with total debt (the
    # debt definition the ratio uses is then visible on its own)
    for ratio, companion in _COMPANIONS.items():
        if ratio in metrics and companion not in metrics and (offered is None or companion in offered):
            metrics.insert(metrics.index(ratio) + 1, companion)
    named = bool(metrics)
    # "Compare Dow and LyondellBasell on revenue, net income, operating margin and debt" (production run
    # 103a7999, 2026-12-02): the named metrics left out the debt analysis, bare "debt" is no reported-metric
    # keyword, and the answer said nothing about debt. A question that names other metrics and also asks
    # about debt gets the debt figure (whose limitations say why it may be unavailable), not silence.
    if (
        named
        and _NAMED_DEBT.search(question)
        and not {"total_debt_v1", "debt_to_equity_v1"} & set(metrics)
        and (offered is None or "total_debt_v1" in offered)
    ):
        metrics.append("total_debt_v1")
    for index, (pattern, analysis) in enumerate(_ANALYSES):
        if (index < _BROAD_ANALYSES or not named) and pattern.search(question):
            metrics += [m for m in available(analysis) if m not in metrics]
    if not metrics and inputs.context_metrics and _BACK_REFERENCE.search(question) and not RISK.search(question):
        metrics = available(list(dict.fromkeys(inputs.context_metrics)))
    return metrics


def _is_bare_comparison(inputs: PlanningInputs) -> bool:
    """"Compare Dow and Eastman Chemical." : a comparison that names the companies and nothing else."""
    if not COMPARISON.search(inputs.question):
        return False
    text = inputs.question.lower()
    for ref in inputs.targets:
        for word in _NAME_WORD.findall(ref.name.lower()):
            text = re.sub(rf"(?<![a-z0-9]){re.escape(word)}(?:'s|’s)?(?![a-z0-9])", " ", text)
    words = set(_NAME_WORD.findall(text)) - _GENERIC_NAME_WORDS
    return words <= _BARE_COMPARISON_WORDS


def _periods_for(inputs: PlanningInputs, metric: str, *, annual: bool = False) -> list[PeriodSpec]:
    basis = inputs.metric_basis.get(metric)
    periods = _fallback_periods(inputs.question, basis)
    named = _QUARTER.search(inputs.question) or _FISCAL_YEAR.search(inputs.question) or _YEAR.search(inputs.question)
    context = inputs.context_period
    if not named and context is not None and context.kind in ("fiscal_year", "fiscal_quarter"):
        # "What was its operating income for the same year?": the period the conversation is about
        return [context]
    if annual and basis is PeriodBasis.INSTANT:
        # the balance sheet at the end of the latest fiscal year, like the flows beside it
        return [PeriodSpec(kind="latest_fy") if p.kind == "latest_instant" else p for p in periods]
    return periods


def search_text(metrics: Sequence[str]) -> str:
    """Search words for the filing passages that state or explain ``metrics``."""
    terms: list[str] = []
    for metric in metrics:
        words = _METRIC_SEARCH_TERMS.get(metric)
        for phrase in (words,) if isinstance(words, str) else words or ():
            if phrase not in terms:
                terms.append(phrase)
    return " ".join(terms)[:300] or "results of operations"


def _evidence_steps(inputs: PlanningInputs, metrics: Sequence[str], first: int, room: int) -> list[PlanStep]:
    """One retrieval of the statement and MD&A passages behind the metrics, per company."""
    steps: list[PlanStep] = []
    query = search_text(metrics)
    for ref in inputs.targets[:MAX_RETRIEVAL_TARGETS]:
        if len(steps) >= room:
            break
        steps.append(
            _step(
                first + len(steps),
                "hybrid_retrieve",
                {"query_text": query, "issuer_ciks": [ref.cik], "section_codes": list(STATEMENT_SECTIONS)},
                f"{EVIDENCE_PURPOSE} {ref.name}",
            )
        )
    return steps


def _risk_steps(inputs: PlanningInputs, first: int, room: int) -> list[PlanStep]:
    """One retrieval of the risk and MD&A sections per company (the risk template's retrieval)."""
    steps: list[PlanStep] = []
    for ref in inputs.targets[:MAX_RETRIEVAL_TARGETS]:
        if len(steps) >= room:
            break
        steps.append(
            _retrieve(first + len(steps), inputs, [ref.cik], f"risk disclosures {ref.name}", section_codes=RISK_SECTIONS)
        )
    return steps


def financial_plan(inputs: PlanningInputs) -> Plan | None:
    """The deterministic plan of a question that asks for financial figures of 1-5 named companies."""
    question = inputs.question
    targets = inputs.targets
    if not targets or len(targets) > 5:
        return None
    explicit = detect_metrics(question, inputs.keyword_map)
    risk = bool(RISK.search(question)) and not explicit
    if risk and not any(_ANALYSES[index][0].search(question) for index in _FINANCIAL_RISK):
        return None  # a risk question: filing text, planned by the model (risk template)
    metrics = requested_metrics(inputs)
    comparison = len(targets) >= 2
    if not metrics and comparison and _is_bare_comparison(inputs):
        metrics = [m for m in _ANALYSES[1][1] if not inputs.metric_basis or m in inputs.metric_basis]
    if not metrics:
        return None
    if (_QUARTER.search(question) or _LATEST_QUARTER.search(question)) and not any(
        inputs.metric_basis.get(metric) in (PeriodBasis.Q, PeriodBasis.YTD) for metric in metrics
    ):
        return None  # a quarter asked about with annual metrics only: left to the model planner
    qualitative = bool(_QUALITATIVE.search(question))
    evidence = bool(_EVIDENCE_REQUEST.search(question))
    bases = {inputs.metric_basis.get(metric) for metric in metrics}
    annual = bool(_ANNUAL.search(question)) or (PeriodBasis.FY in bases and len(metrics) > 1)
    steps: list[PlanStep] = []
    if comparison:
        groups: dict[str, tuple[PeriodSpec, list[str]]] = {}
        for metric in metrics:
            for period in _periods_for(inputs, metric, annual=annual):
                key = repr(sorted(_period_json(period).items()))
                group = groups.setdefault(key, (period, []))
                if len(group[1]) < MAX_COMPARE_METRICS:
                    group[1].append(metric)
        for period, metric_ids in groups.values():
            if len(steps) >= MAX_STEPS:
                break
            steps.append(
                _step(
                    len(steps) + 1,
                    "compare_metrics",
                    {
                        "metric_ids": metric_ids,
                        "issuer_ciks": [ref.cik for ref in targets],
                        "period": _period_json(period),
                    },
                    "compare metrics",
                )
            )
        if risk:
            steps += _risk_steps(inputs, len(steps) + 1, MAX_STEPS - len(steps))
        elif evidence:
            steps += _evidence_steps(inputs, metrics, len(steps) + 1, MAX_STEPS - len(steps))
        elif qualitative and len(steps) < MAX_STEPS:
            for ref in targets:
                if len(steps) >= MAX_STEPS:
                    break
                steps.append(_retrieve(len(steps) + 1, inputs, [ref.cik], f"context {ref.name}"))
        return _plan(Intent.comparison, targets, question, steps)
    ref = targets[0]
    budget = MAX_STEPS - (1 if qualitative or evidence or risk else 0)
    for metric in metrics:
        for period in _periods_for(inputs, metric, annual=annual):
            if len(steps) >= budget:
                break
            steps.append(
                _step(
                    len(steps) + 1,
                    "calculate_metric",
                    {"metric_id": metric, "issuer_cik": ref.cik, "period": _period_json(period)},
                    f"calculate {metric}",
                )
            )
    if risk:
        steps += _risk_steps(inputs, len(steps) + 1, MAX_STEPS - len(steps))
    elif evidence:
        steps += _evidence_steps(inputs, metrics, len(steps) + 1, MAX_STEPS - len(steps))
    elif qualitative and len(steps) < MAX_STEPS:
        steps.append(_retrieve(len(steps) + 1, inputs, [ref.cik], "context"))
    return _plan(Intent.financial_metric, targets, question, steps)


def fast_path(inputs: PlanningInputs) -> Plan | None:
    if is_catalogue_question(inputs.question):
        return catalogue_plan(inputs)
    if HELP.search(inputs.question):
        return _plan(Intent.help, [], inputs.question, [])
    planned = financial_plan(inputs)
    if planned is not None:
        return planned
    metrics = detect_metrics(inputs.question, inputs.keyword_map)
    targets = inputs.targets
    if len(metrics) == 1 and len(targets) == 1 and not COMPARISON.search(inputs.question):
        metric = metrics[0]
        # every fiscal year the question names (review finding 2026-11-30: "gross margin in fiscal
        # 2018 and fiscal 2025" calculated fiscal 2018 only)
        periods = _fallback_periods(inputs.question, inputs.metric_basis.get(metric))[:MAX_STEPS]
        steps = [
            _step(
                n,
                "calculate_metric",
                {"metric_id": metric, "issuer_cik": targets[0].cik, "period": _period_json(period)},
                f"calculate {metric}",
            )
            for n, period in enumerate(periods, start=1)
        ]
        return _plan(Intent.financial_metric, targets, inputs.question, steps)
    return None


def _retrieve(
    n: int,
    inputs: PlanningInputs,
    ciks: list[str],
    purpose: str,
    *,
    section_codes: list[str] | None = None,
) -> PlanStep:
    args: dict[str, Any] = {"query_text": inputs.query_text[:300] or "disclosures", "issuer_ciks": ciks}
    if section_codes:
        args["section_codes"] = list(section_codes)
    return _step(n, "hybrid_retrieve", args, purpose)


# Reported line items the deterministic fallback recognises when the question names a fiscal year
# ("Compare total revenue and net income of Dow and Eastman for fiscal year 2025"). The catalogue's
# keywords cover only calculated metrics, so when the model's plan failed validation such a question
# was answered from filing text, and live runs (2026-11-29) reported figures held as XBRL facts as
# "not provided". Fallback only, and only with an explicit fiscal year: without one, "revenue" is as
# likely the topic of a qualitative question as a request for the reported figure.
_REPORTED_METRIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "revenue_fy": ("total revenues", "total revenue", "revenues", "revenue", "net sales"),
    "net_income_fy": ("net income", "net loss", "net earnings"),
    "gross_profit_fy": ("gross profit",),
    "operating_income_fy": ("operating income",),
    "operating_cash_flow_fy": ("operating cash flow", "cash provided by operating activities"),
    "total_assets": ("total assets",),
    "total_liabilities": ("total liabilities",),
}


def _named_fiscal_years(question: str) -> list[int]:
    """The fiscal years the question names explicitly ("fiscal 2018", "FY2025", "fiscal 2024 and
    2025", "fiscal years 2018, 2020 and 2025"), in its order, without repeats."""
    years: list[int] = []
    found: list[tuple[int, int]] = []
    for match in _FISCAL_YEAR_LIST.finditer(question):
        for year in _YEAR_IN_LIST.findall(match.group(0)):
            found.append((match.start(), int(year)))
    for match in _FISCAL_YEAR.finditer(question):
        found.append((match.start(), int(next(group for group in match.groups() if group))))
    for _position, year in sorted(found, key=lambda pair: pair[0]):
        if year not in years:
            years.append(year)
    return years


def _fallback_periods(question: str, basis: PeriodBasis | None) -> list[PeriodSpec]:
    """The periods the fallback calculates a metric for.

    Each fiscal year the question names when it names two or more ("revenue in fiscal 2018, and how
    does it compare with fiscal 2025?"), otherwise the single period ``detect_period`` reads. Before
    this, only the first year named was calculated, so the second was answered from filing text and
    could be reported as "not provided" although its XBRL facts exist (the L05/L08 defect class).
    """
    period = detect_period(question, basis)
    if period.kind != "fiscal_year" or _QUARTER.search(question):
        return [period]
    years = _named_fiscal_years(question)
    if len(years) < 2:
        return [period]
    return [PeriodSpec(kind="fiscal_year", fiscal_year=year) for year in years]


def _fallback_metrics(inputs: PlanningInputs) -> list[str]:
    metrics = detect_metrics(inputs.question, inputs.keyword_map)
    if metrics or not _FISCAL_YEAR.search(inputs.question):
        return metrics
    offered = {
        metric: list(words)
        for metric, words in _REPORTED_METRIC_KEYWORDS.items()
        if metric in inputs.metric_basis  # only metrics the metric service offers
    }
    return detect_metrics(inputs.question, offered)


def fallback_plan(inputs: PlanningInputs, *, industry_scope: list[IssuerRef] | None = None) -> Plan:
    question = inputs.question
    if is_catalogue_question(question):
        return catalogue_plan(inputs)
    if HELP.search(question):
        return _plan(Intent.help, [], question, [])
    targets = inputs.targets
    metrics = _fallback_metrics(inputs)
    comparison = bool(COMPARISON.search(question))
    if metrics and targets:
        if (comparison or len(targets) >= 2) and 2 <= len(targets) <= 5:
            # one comparison per distinct period, each with the metrics that period applies to: a
            # balance-sheet metric and a flow metric need different periods when no year is named
            # (review finding 2026-11-30: the first metric's basis was used for every metric)
            groups: dict[str, tuple[PeriodSpec, list[str]]] = {}
            for metric in metrics[:6]:
                for period in _fallback_periods(question, inputs.metric_basis.get(metric)):
                    key = repr(sorted(_period_json(period).items()))
                    groups.setdefault(key, (period, []))[1].append(metric)
            compare_steps = [
                _step(
                    n,
                    "compare_metrics",
                    {
                        "metric_ids": metric_ids,
                        "issuer_ciks": [ref.cik for ref in targets],
                        "period": _period_json(period),
                    },
                    "compare metrics",
                )
                for n, (period, metric_ids) in enumerate(list(groups.values())[:MAX_STEPS], start=1)
            ]
            return _plan(Intent.comparison, targets, question, compare_steps)
        steps: list[PlanStep] = []
        for ref in targets:
            for metric in metrics[:MAX_METRIC_STEPS]:
                for period in _fallback_periods(question, inputs.metric_basis.get(metric)):
                    if len(steps) >= MAX_STEPS:
                        break
                    steps.append(
                        _step(
                            len(steps) + 1,
                            "calculate_metric",
                            {"metric_id": metric, "issuer_cik": ref.cik, "period": _period_json(period)},
                            f"calculate {metric}",
                        )
                    )
        if _QUALITATIVE.search(question) and len(steps) < MAX_STEPS:
            # the narrative half of the question ("what did Dow say about the drivers of revenue")
            steps.append(
                _retrieve(len(steps) + 1, inputs, [ref.cik for ref in targets[:MAX_RETRIEVAL_TARGETS]], "context")
            )
        return _plan(Intent.financial_metric, targets, question, steps)
    if industry_scope is not None and (INDUSTRY.search(question) or not inputs.scope):
        ciks = [ref.cik for ref in industry_scope]
        if not ciks:
            return _plan(Intent.industry_research, [], question, [])
        step = _retrieve(1, inputs, ciks, "industry evidence")
        return _plan(Intent.industry_research, industry_scope, question, [step])
    retrieval_targets = targets[:MAX_RETRIEVAL_TARGETS]
    if RISK.search(question):
        steps = [
            _retrieve(n, inputs, [ref.cik], f"risk disclosures {ref.name}", section_codes=RISK_SECTIONS)
            for n, ref in enumerate(retrieval_targets, start=1)
        ]
        return _plan(Intent.risk_regulatory, retrieval_targets, question, steps)
    if comparison and len(retrieval_targets) >= 2:
        steps = [
            _retrieve(n, inputs, [ref.cik], f"evidence {ref.name}")
            for n, ref in enumerate(retrieval_targets, start=1)
        ]
        return _plan(Intent.comparison, retrieval_targets, question, steps)
    steps = []
    depends: list[str] = []
    if LATEST.search(question) and retrieval_targets:
        steps.append(
            _step(
                1,
                "filing_registry_lookup",
                {
                    "issuer_ciks": [ref.cik for ref in retrieval_targets],
                    "form_families": ["10-K", "10-Q"],
                    "latest_n": 1,
                },
                "latest filings",
            )
        )
        depends = ["s1"]
    for ref in retrieval_targets:
        if len(steps) >= MAX_STEPS:
            break
        step = _retrieve(len(steps) + 1, inputs, [ref.cik], f"evidence {ref.name}")
        steps.append(step.model_copy(update={"depends_on": list(depends)}))
    return _plan(Intent.company_fact, retrieval_targets, question, steps)


def _ciks_of(args: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    value = args.get("issuer_ciks")
    if isinstance(value, list):
        found.extend(str(item) for item in value)
    single = args.get("issuer_cik")
    if single is not None:
        found.append(str(single))
    return found


def _short(error: Mapping[str, Any], prefix: str) -> str:
    loc = ".".join(str(part) for part in error.get("loc", ()))
    message = str(error.get("msg", "invalid"))
    return f"{prefix}{'.' + loc if loc else ''}: {message}"[:160]


def validate_plan(
    plan: Plan,
    *,
    allowed_ciks: set[str],
    metric_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    for index, cik in enumerate(plan.target_ciks):
        if cik not in allowed_ciks:
            errors.append(f"target_ciks[{index}]: CIK not in scope")
    allowed_tools = ALLOWED_TOOLS[plan.intent]
    if plan.intent is Intent.help and plan.steps:
        errors.append("steps: intent help takes no steps")
    if plan.intent is not Intent.help and not plan.steps:
        errors.append("steps: at least one step is required")
    seen_ids: list[str] = []
    seen_calls: set[str] = set()
    for index, step in enumerate(plan.steps):
        prefix = f"steps[{index}]"
        if step.step_id in seen_ids:
            errors.append(f"{prefix}.step_id: duplicate step")
        if any(dep not in seen_ids for dep in step.depends_on):
            errors.append(f"{prefix}.depends_on: must name an earlier step")
        seen_ids.append(step.step_id)
        if step.tool not in allowed_tools:
            errors.append(f"{prefix}.tool: not allowed for intent {plan.intent.value}")
        model = PLANNER_ARG_MODELS[ToolName(step.tool)]
        try:
            model.model_validate(step.args)
        except ValidationError as exc:
            errors.extend(_short(error, f"{prefix}.args") for error in exc.errors()[:3])
        for cik in _ciks_of(step.args):
            if cik not in allowed_ciks:
                errors.append(f"{prefix}.args: CIK not in scope")
                break
        ids: list[str] = []
        if isinstance(step.args.get("metric_id"), str):
            ids.append(str(step.args["metric_id"]))
        if isinstance(step.args.get("metric_ids"), list):
            ids.extend(str(item) for item in step.args["metric_ids"])  # type: ignore[union-attr]
        if any(metric not in metric_ids for metric in ids):
            errors.append(f"{prefix}.args.metric_id: not in the metric catalogue")
        signature = f"{step.tool}:{sorted(step.args.items())!r}"
        if signature in seen_calls:
            errors.append(f"{prefix}: duplicate step")
        seen_calls.add(signature)
    return errors


_CIK_TEXT = re.compile(r"^(?:CIK)?\s*0*([0-9]{1,10})$", re.IGNORECASE)


def _canonical_cik(value: Any) -> Any:
    """``1324404``, ``"1324404"`` or ``"CIK 0001324404"`` → ``"0001324404"``; anything else unchanged.

    The live acceptance of 2026-11-30 had 3 of 8 single-company plans rejected only because the model
    wrote a CIK without its leading zeros (``plan.target_ciks.0: String should match pattern``), and the
    run then spent a repair call before falling back. A CIK is a number; the zero padding is its display
    form, so restoring it changes no meaning. Scope is still enforced afterwards by ``validate_plan``:
    a canonicalized CIK that is not in scope is rejected exactly as before.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and 0 < value < 10**10:
        return f"{value:010d}"
    if isinstance(value, str):
        match = _CIK_TEXT.match(value.strip())
        if match and int(match.group(1)) > 0:
            return f"{int(match.group(1)):010d}"
    return value


def _canonicalize_ciks(obj: Any) -> Any:
    if not isinstance(obj, dict):
        return obj
    if isinstance(obj.get("target_ciks"), list):
        obj["target_ciks"] = [_canonical_cik(item) for item in obj["target_ciks"]]
    for step in obj.get("steps") or []:
        args = step.get("args") if isinstance(step, dict) else None
        if not isinstance(args, dict):
            continue
        if isinstance(args.get("issuer_ciks"), list):
            args["issuer_ciks"] = [_canonical_cik(item) for item in args["issuer_ciks"]]
        if "issuer_cik" in args:
            args["issuer_cik"] = _canonical_cik(args["issuer_cik"])
    return obj


def parse_plan(text: str) -> tuple[Plan | None, list[str]]:
    """I §8 steps 1-4: strict extraction, ``json.loads``, Pydantic (messages are structural).

    Before the Pydantic step, CIKs are restored to their 10-digit form (``_canonical_cik``).
    """
    try:
        obj = _canonicalize_ciks(extract_json_object(text))
    except JsonExtractionError as exc:
        return None, [f"output: {exc}"[:160]]
    try:
        return Plan.model_validate(obj), []
    except ValidationError as exc:
        return None, [_short(error, "plan") for error in exc.errors()[:6]]


__all__ = [
    "ALLOWED_TOOLS",
    "COMPARISON",
    "RISK_SECTIONS",
    "PlanningInputs",
    "catalogue_plan",
    "detect_metrics",
    "detect_period",
    "detect_time_scope",
    "fallback_plan",
    "fast_path",
    "financial_plan",
    "parse_plan",
    "requested_metrics",
    "search_text",
    "validate_plan",
]
