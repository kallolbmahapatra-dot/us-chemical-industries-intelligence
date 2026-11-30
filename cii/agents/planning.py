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
        for match in re.finditer(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", lowered):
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


def fast_path(inputs: PlanningInputs) -> Plan | None:
    if is_catalogue_question(inputs.question):
        return catalogue_plan(inputs)
    if HELP.search(inputs.question):
        return _plan(Intent.help, [], inputs.question, [])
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
    "parse_plan",
    "validate_plan",
]
