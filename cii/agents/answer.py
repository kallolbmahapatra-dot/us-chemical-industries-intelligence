"""The ``AnswerEnvelope`` and what is persisted with it (I §4.7, §11; F §4.8; E §3.10).

``build_envelope`` turns the end state of a run into an envelope:

* ``completed``: Markdown with three clearly separated parts, each present only when it has
  content — **Source facts** (sentences citing filing text, reported facts or catalogue records),
  **Calculated metrics** (sentences citing calculations plus one deterministic line per engine
  result that no kept sentence already states, value and period from the engine, never from the
  model) and **Interpretation**
  (labelled as model interpretation). ``[E#]`` labels are rendered as ``[n]`` in first-use order
  and only validated citations are listed. Policy notes lead the answer; the disclaimer ends it.
* refusal / clarification: no answer text; ``refusal`` carries the template text.
* abstention, time-out, budget, failure: a fixed template message, what is missing (reason codes
  as fixed phrases) and what is available (latest tracked filing per issuer); never model text.

Every envelope carries the standard disclaimer, the run's warnings and per-issuer freshness.

``envelope_from_records`` rebuilds the stored answer from ``query_run`` + ``answer_evidence``:
citations come from the stored critic report renumbered by ``answer_evidence.citation_no``;
calculations and freshness are not stored in the agent tables and come back empty (reported as a
contract candidate).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from cii.agents.availability_notice import group_availability_warnings
from cii.agents.drafts import is_meta_language, sentence_with_labels
from cii.agents.issuer_names import IssuerNameGuard
from cii.agents.models import AnswerEvidenceRecord, QueryRunRecord
from cii.agents.prompts import RefusalTemplates
from cii.agents.runtime import RunContext, SentencePart
from cii.contracts.agent import (
    DISCLAIMER,
    AgentState,
    AnswerEnvelope,
    CriticReport,
    IssuerFreshness,
    RefusalInfo,
)
from cii.contracts.calc import CalculationResult
from cii.contracts.calc_labels import (
    SUBSTITUTES,
    lacks_operating_income,
    result_label,
    uses_net_income_including_nci,
)
from cii.contracts.citations import Citation, DraftSentence
from cii.contracts.enums import (
    CalcStatus,
    ErrorCode,
    EvidenceKind,
    PolicyDecision,
    RunStatus,
    WarningCode,
)
from cii.contracts.errors import ErrorPayload
from cii.contracts.retrieval import EvidenceItem

_log = logging.getLogger(__name__)

_REASONS: dict[ErrorCode, str] = {
    ErrorCode.QDRANT_UNAVAILABLE: "the filing search index is unavailable",
    ErrorCode.INDEX_NOT_READY: "the filing search index is not ready",
    ErrorCode.EMBED_FAILED: "the question could not be prepared for search",
    ErrorCode.RETRIEVAL_EMPTY: "no matching passages were found in the indexed filings",
    ErrorCode.RETRIEVAL_INSUFFICIENT: "the matching passages were not sufficient",
    ErrorCode.TOOL_TIMEOUT: "a lookup timed out",
    ErrorCode.TOOL_FAILED: "a lookup failed",
    ErrorCode.TOOL_INPUT_INVALID: "a lookup could not be prepared",
    ErrorCode.INPUT_INVALID_ISSUER: "an issuer is outside the research scope",
    ErrorCode.FACTS_NOT_AVAILABLE: "the reported XBRL facts are not available",
    ErrorCode.FACTS_CONFLICT: "the reported XBRL facts conflict",
    ErrorCode.CALC_MISSING_INPUT: "a metric could not be computed because an input is missing",
    ErrorCode.CALC_UNKNOWN_METRIC: "a requested metric is not in the catalogue",
    ErrorCode.CALC_PERIOD_MISMATCH: "a metric's inputs cover different periods",
    ErrorCode.CALC_UNIT_MISMATCH: "a metric's inputs use different units",
    ErrorCode.CALC_DIVISION_BY_ZERO: "a metric's denominator is zero",
    ErrorCode.CALC_NOT_MEANINGFUL: "a metric is not meaningful for this issuer",
    ErrorCode.CITATION_MISSING: "none of the drafted statements could be matched to the cited filing passages or calculations",
    ErrorCode.LLM_MALFORMED_JSON: "the drafted answer was malformed",
    ErrorCode.LLM_HTTP_5XX: "the language model was unavailable",
    ErrorCode.LLM_RATE_LIMITED: "the language model was rate limited",
    ErrorCode.LLM_HTTP_4XX: "the language model rejected the request",
    ErrorCode.LLM_CONTEXT_OVERFLOW: "the evidence did not fit the language model's context",
    ErrorCode.GRAPH_STEP_LIMIT: "the workflow reached its step limit",
    ErrorCode.GRAPH_LOOP_DETECTED: "the workflow repeated itself",
}
_ERROR_FOR_STATUS: dict[RunStatus, ErrorCode] = {
    RunStatus.refused: ErrorCode.POLICY_REFUSED,
    RunStatus.needs_clarification: ErrorCode.POLICY_REFUSED,
    RunStatus.abstained: ErrorCode.RETRIEVAL_INSUFFICIENT,
    RunStatus.timed_out: ErrorCode.GRAPH_DEADLINE_EXCEEDED,
    RunStatus.budget_exhausted: ErrorCode.TOKEN_BUDGET_EXCEEDED,
    RunStatus.failed: ErrorCode.TOOL_FAILED,
}
_DECISION_FOR_TEMPLATE: dict[str, PolicyDecision] = {
    "out_of_domain": PolicyDecision.refuse_out_of_domain,
    "issuer_outside_scope": PolicyDecision.refuse_out_of_domain,
    "investment_advice": PolicyDecision.refuse_investment_advice,
    "prompt_injection": PolicyDecision.refuse_prompt_injection,
    "secrets_request": PolicyDecision.refuse_secrets_request,
    "clarify_scope": PolicyDecision.clarify,
    "clarify_ambiguous_issuer": PolicyDecision.clarify,
    "clarify_named_not_selected": PolicyDecision.clarify,
}
_DEFAULT_TEMPLATE: dict[RunStatus, str] = {
    RunStatus.abstained: "abstain_no_evidence",
    RunStatus.timed_out: "timed_out",
    RunStatus.budget_exhausted: "budget_exhausted",
    RunStatus.failed: "failed",
    RunStatus.refused: "out_of_domain",
    RunStatus.needs_clarification: "clarify_scope",
}
INTERPRETATION_LABEL = "_Model interpretation of the cited facts, not a sourced fact or advice._"

# A fiscal year the question names explicitly: "fiscal 2018", "FY2018", "the 2018 fiscal year",
# "Westlake's 2018 annual report", "the 2018 10-K". A bare year ("its 2030 targets") is not one.
_ASKED_FISCAL_YEAR = re.compile(
    r"\b(?:fy|fiscal(?:\s+year)?)\s*'?((?:19|20)\d{2})\b"
    r"|\b((?:19|20)\d{2})\s+(?:fiscal\s+year|annual\s+report|(?:form\s+)?10-?k)\b",
    re.IGNORECASE,
)


def _annual_fiscal_year(period_end: date) -> int:
    """The fiscal year an annual report's period end closes (a 52/53-week year ending in the
    first days of January belongs to the year before)."""
    return period_end.year - 1 if period_end.month == 1 and period_end.day <= 7 else period_end.year


def period_gap_note(
    question: str, citations: Sequence[Citation], *, with_calculations: bool = False
) -> str | None:
    """A limitation when the question names a fiscal year that no cited annual report covers.

    Live check 2026-11-29: asked what "Westlake's 2018 annual report" said, the model described the
    fiscal 2025 10-K (the only one indexed) as the 2018 report. The citations showed the right period,
    but nothing in the answer said that the period asked about was not in the evidence. Deterministic
    text, written after the critic; the question's own years are the only input besides the citations.

    ``with_calculations``: the answer also has calculated metrics. They come from XBRL facts, which
    exist for years whose annual report text is not indexed (a fiscal 2018 revenue next to fiscal 2025
    10-K text), so the note then speaks of the cited filing text only and says that calculated
    metrics state their own periods, instead of claiming that nothing above covers the year.
    """
    asked = sorted({int(a or b) for a, b in _ASKED_FISCAL_YEAR.findall(question)})
    ends = sorted(
        {
            c.report_period_end
            for c in citations
            if c.kind is EvidenceKind.chunk
            and c.report_period_end is not None
            and (c.form or "").upper().startswith("10-K")
        }
    )
    if not asked or not ends:
        return None
    missing = [year for year in asked if year not in {_annual_fiscal_year(end) for end in ends}]
    if not missing:
        return None
    asked_text = " and ".join(f"fiscal {year}" for year in missing)
    periods = ", ".join(f"the fiscal year ended {end.isoformat()}" for end in ends)
    lead = (
        f"The question asks about {asked_text}, but no cited annual report covers it: the cited annual "
        f"reports are for {periods}."
    )
    if with_calculations:
        return (
            f"{lead} The filing text cited above describes those reports, not {asked_text}; "
            "calculated metrics state their own periods."
        )
    return f"{lead} Statements above describe those reports, not {asked_text}."


# A statement that attributes text to one year's annual report: "the 2018 annual report", "its fiscal
# 2018 10-K", "the FY2018 Form 10-K", "the annual report for fiscal 2018".
_STATED_REPORT_YEAR = re.compile(
    r"\b(?P<pre>(?:fiscal(?:\s+year)?\s+|fy\s*'?)?)(?P<year>(?:19|20)\d{2})(?P<post>'s)?\s+"
    r"(?P<doc>annual\s+report|(?:form\s+)?10-?k)\b"
    r"|\b(?P<doc2>annual\s+report|(?:form\s+)?10-?k)\s+for\s+(?P<pre2>(?:fiscal(?:\s+year)?\s+|fy\s*'?)?)"
    r"(?P<year2>(?:19|20)\d{2})\b",
    re.IGNORECASE,
)


def correct_report_years(text: str, cited_years: set[int]) -> tuple[str, bool]:
    """Correct "the <year> annual report / 10-K" when every annual report the sentence cites is for
    another fiscal year (live finding L09, 2026-11-29: "Westlake's 2018 annual report, filed as a 10-K
    for the period ending 2025-12-31" cited the fiscal 2025 10-K).

    Only an unambiguous case is rewritten: the sentence cites annual reports of exactly one fiscal
    year and names a different one. The year phrase becomes "fiscal <cited year>"; the rest of the
    model's sentence is kept. Returns ``(text, changed)``.
    """
    if len(cited_years) != 1:
        return text, False
    if len(_STATED_REPORT_YEAR.findall(text)) != 1:
        # two report-year phrases ("the 2025 10-K says ... first disclosed in the 2024 annual
        # report"): 10-Ks refer to earlier reports, so nothing is rewritten (review finding 2026-11-30)
        return text, False
    (cited,) = cited_years
    changed = False

    def repl(match: re.Match[str]) -> str:
        nonlocal changed
        if match.group("year") is not None:
            if int(match.group("year")) == cited:
                return match.group(0)
            changed = True
            return f"fiscal {cited}{match.group('post') or ''} {match.group('doc')}"
        if int(match.group("year2")) == cited:
            return match.group(0)
        changed = True
        return f"{match.group('doc2')} for fiscal {cited}"

    return _STATED_REPORT_YEAR.sub(repl, text), changed


def _cited_annual_years(sentence: DraftSentence, by_label: Mapping[str, Citation]) -> set[int]:
    years: set[int] = set()
    for label in sentence.labels:
        citation = by_label.get(label)
        if (
            citation is not None
            and citation.kind is EvidenceKind.chunk
            and citation.report_period_end is not None
            and (citation.form or "").upper().startswith("10-K")
        ):
            years.add(_annual_fiscal_year(citation.report_period_end))
    return years


def _footer() -> str:
    return f"_{DISCLAIMER}_"


def _value_text(calc: CalculationResult) -> str:
    if calc.status in (CalcStatus.ok, CalcStatus.ok_with_warnings):
        value = calc.trace.display_value or (f"{calc.value} {calc.unit or ''}".strip())
        flag = " (with warnings)" if calc.status is CalcStatus.ok_with_warnings else ""
        return f"{value}{flag}"
    reasons = [_REASONS.get(code, code.value) for code in calc.reasons or calc.trace.reasons]
    missing = [i.role for i in calc.trace.inputs if i.fact is None and i.concept_group is not None]
    detail = "; ".join(reasons) or "no value was computed"
    if missing:
        detail += f"; missing input: {', '.join(missing)}"
    return f"unavailable ({calc.status.value.replace('_', ' ')}: {detail})"


def _usd_millions(value: Decimal) -> str:
    """``USD -2,444.0 million``: the engine's ``currency_millions`` display (``cii.finance.rounding``,
    which this module may not import), for an input value quoted in a limitation."""
    shown = (value / Decimal(1_000_000)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"USD {shown.copy_abs() if shown.is_zero() else shown:,f} million"


def _not_meaningful_text(calc: CalculationResult) -> str | None:
    """Why a ratio is "not meaningful", naming its denominator and the reported value that makes it so.

    The engine stops a ``denominator_positive`` ratio at a zero (``CALC_DIVISION_BY_ZERO``) or negative
    (``CALC_NOT_MEANINGFUL`` + ``NEGATIVE_DENOMINATOR`` with the denominator's roles) denominator. The
    answer used to say only "a metric is not meaningful for this issuer" (Celanese cash conversion,
    2026-12-02), which does not tell the reader that the base was negative, nor what it was. Values come
    from the trace's selected facts, never from the model.
    """
    if calc.status is not CalcStatus.not_meaningful:
        return None
    reasons = set(calc.reasons or calc.trace.reasons)
    roles: list[str] = []
    for warning in [*calc.warnings, *calc.trace.warnings]:
        if warning.code is WarningCode.NEGATIVE_DENOMINATOR:
            roles = [role for role in str(warning.details.get("denominator", "")).split(",") if role]
            break
    inputs = {item.role: item for item in calc.trace.inputs}
    parts: list[str] = []
    for role in roles:
        item = inputs.get(role)
        if item is None:
            continue
        name = (item.concept_group or item.input_metric_id or role).replace("_", " ")
        if item.fact is not None:
            amount = (
                _usd_millions(item.fact.value_numeric)
                if item.fact.unit == "USD"
                else f"{item.fact.value_numeric:f} {item.fact.unit}"
            )
            parts.append(f"{name} ({item.fact.taxonomy}:{item.fact.tag}, {amount})")
        else:
            parts.append(name)
    if ErrorCode.CALC_DIVISION_BY_ZERO in reasons:
        subject = f"its denominator, {', '.join(parts)}," if parts else "its denominator"
        return f"not meaningful: {subject} is zero for this period, so the ratio is not calculated"
    if roles:
        subject = f"its denominator, {', '.join(parts)}," if parts else "its denominator"
        return f"not meaningful: {subject} is negative for this period, so the ratio is not calculated"
    return None


_DEBT_METRICS = frozenset({"total_debt_v1", "debt_to_equity_v1"})


def partial_debt_text(calc: CalculationResult) -> str | None:
    """When a debt result leaves out the long-term debt beyond the current portion, say so plainly (6.7).

    The debt v1 rule (H §11.2) uses the components an issuer reports in the tags it reads and flags a
    missing one with DEBT_COMPONENTS_PARTIAL ("total debt may be understated"). The SEC truth table of
    2026-12-02 showed what that means when the missing part is the non-current long-term debt: DuPont 60.0,
    Tronox 90.0 and RPM 407.8 USD million, against 3,134, 3,204 and 2,533.5 million of long-term debt each
    reports as LongTermDebtAndCapitalLeaseObligations (a finance-lease-inclusive tag the definition does not
    read). The value and formula stay as approved (a change is owner decision D-19); the answer says that
    the total omits that debt and so understates it."""
    if calc.metric_id not in _DEBT_METRICS or calc.value is None:
        return None
    for warning in [*calc.warnings, *calc.trace.warnings]:
        if warning.code is WarningCode.DEBT_COMPONENTS_PARTIAL:
            absent = str(warning.details.get("absent_components", ""))
            if "ltd_noncurrent" in absent.split(","):
                return (
                    "understated: the issuer does not report its long-term debt beyond the current portion in a "
                    "concept the approved debt definition reads, so that debt is not included"
                )
    return None


_WRITTEN_NUMBER = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?(?![\w,]\d)")
_SCALES_USD = (Decimal(1), Decimal(1_000_000), Decimal(1_000_000_000))
_SCALES_RATIO = (Decimal(1), Decimal("0.01"))  # as a multiple (0.58x) or a percent (6.3%)


def states_calc_value(text: str, calc: CalculationResult) -> bool:
    """Whether ``text`` states ``calc``'s value, at the precision it is written (sign ignored).

    An amount may be written in units, millions or billions ("39,968.0", "40.0" for USD 39,968,000,000);
    a ratio as a multiple or a percent ("0.58", "6.3" for -0.0628). Years are not figures."""
    if calc.value is None:
        return False
    value = abs(calc.value)
    scales = _SCALES_USD if (calc.unit or "").upper() == "USD" else _SCALES_RATIO
    for match in _WRITTEN_NUMBER.finditer(text):
        token = match.group().replace(",", "")
        written = Decimal(token)
        if (written == 0 and "." not in token) or ("." not in token and "," not in match.group() and 1900 <= written <= 2100):
            continue  # a bare 0 or a year is not a figure; "0.00x" for 0.0043 is (DuPont debt-to-equity, live)
        step = Decimal(1).scaleb(-(len(token) - token.index(".") - 1)) if "." in token else Decimal(1)
        if any((value / scale).quantize(step, rounding=ROUND_HALF_UP) == written for scale in scales):
            return True
    return False


# Words of a statement that says something is missing, limited or uncertain (a limitation). A model line under
# "Limitations" without any of them is an assessment ("... but the company maintains sufficient liquidity").
_LIMITATION_CUE = re.compile(
    r"\b(?:not|no|none|neither|nor|cannot|can't|unable|unavailable|missing|absent|lacks?|lacking|"
    r"limit(?:s|ed|ation|ations)?|only|exclud\w*|without|uncertain\w*|unclear|may|might|could|incomplete|"
    r"partial\w*|recast|restat\w*|differ\w*|estimat\w*|approximat\w*|insufficient|unverified|general\s+terms)\b",
    re.IGNORECASE,
)
# Data freshness is stated by the deterministic warning, with when the check ran and what it can miss; the
# model, shown the warning code STALE_AVAILABILITY, wrote "the SEC filing availability is stale" (live
# 2026-12-02), the wording 6.6 replaced.
_ABOUT_FRESHNESS = re.compile(
    r"\b(?:stale|staleness|availability\s+(?:check|data|is|was)|availability\s+of\s+(?:the\s+)?(?:sec\s+)?filings|"
    r"(?:more\s+recent|newer|later)\s+filings)\b",  # "... which may not include more recent filings" (live, Run B)
    re.IGNORECASE,
)
_SAYS_UNAVAILABLE = re.compile(
    r"\b(?:not\s+(?:available|reported|provided|calculated|computed|computable|disclosed|meaningful)|unavailable|"
    r"could\s+not\s+be\s+(?:calculated|computed|determined|assessed)|cannot\s+be\s+(?:calculated|computed|determined)|"
    r"missing|lack\s+of|absence\s+of|no\s+data)\b",
    re.IGNORECASE,
)


def _unavailable_metric_words(calculations: Sequence[CalculationResult], metric_names: Mapping[str, str]) -> set[str]:
    """The plain names ("operating margin", "debt to equity") of the results without a value."""
    words: set[str] = set()
    for calc in calculations:
        if calc.value is None:
            name = metric_names.get(calc.metric_id, calc.metric_id.replace("_", " "))
            words.add(" ".join(re.split(r"[,(]", name, maxsplit=1)[0].lower().replace("-", " ").split()))
    return {word for word in words if word}


def restates_unavailable(line: str, unavailable_words: set[str]) -> bool:
    """Whether a model-written limitation only says that a metric the answer already lists as not
    available is missing (live 2026-12-02: "Operating margins are not available for either company due
    to missing data, ..." under the deterministic line for each operating margin)."""
    if not unavailable_words or _SAYS_UNAVAILABLE.search(line) is None:
        return False
    text = " ".join(line.lower().replace("-", " ").split())
    return any(word in text for word in unavailable_words)


def _unavailable_text(calc: CalculationResult) -> str:
    """Why an engine result has no value, in words (deterministic; never model text)."""
    not_meaningful = _not_meaningful_text(calc)
    if not_meaningful is not None:
        return not_meaningful
    missing_groups = {i.concept_group for i in calc.trace.inputs if i.fact is None and i.concept_group}
    named = ", ".join(sorted(group.replace("_", " ") for group in missing_groups)) or "an input"
    reasons = set(calc.reasons or calc.trace.reasons)
    # A conflicted or wrong-unit fact is excluded, so its input also has no fact: say why, never "not reported".
    if calc.status is CalcStatus.conflict or ErrorCode.FACTS_CONFLICT in reasons:
        return (
            f"not available: the filings report conflicting values for {named} for this period, "
            "so no value is shown"
        )
    if ErrorCode.CALC_UNIT_MISMATCH in reasons:
        return (
            f"not available: {named} is reported in a different unit or currency than this metric uses, "
            "and CII does not convert units or currencies"
        )
    if ErrorCode.CALC_PERIOD_MISMATCH in reasons:
        return "not available: its reported inputs cover different periods, so they are not combined"
    if "operating_income" in missing_groups:
        return (
            "not available: the issuer reports no operating income (us-gaap:OperatingIncomeLoss) "
            "for this period, so it is not calculated"
        )
    if missing_groups:
        return (
            "not available: the reported XBRL value it needs ("
            + ", ".join(sorted(group.replace("_", " ") for group in missing_groups))
            + ") is not reported for this period"
        )
    texts = [_REASONS.get(code, code.value) for code in calc.reasons or calc.trace.reasons]
    return "not available: " + ("; ".join(texts) or "no value was computed")


def issuer_names(state: AgentState, run: RunContext) -> dict[UUID, str]:
    """Issuer display names of a run: the scope, then the catalogue entries it loaded."""
    names = {ref.issuer_id: ref.name for ref in state.scope}
    names.update({k: v.issuer.name for k, v in run.entries.items()})
    return names


def engine_line(calc: CalculationResult, metric_names: Mapping[str, str], names: Mapping[UUID, str]) -> str:
    """The deterministic line of an engine result with a value: "<metric>, <issuer>, <period>: <value>
    (calculated by the CII engine; ...)". Its opening is how the public API finds the calculation
    behind the line (``cii.api.public_v1.router``), so it is written in one place."""
    label = result_label(calc, metric_names.get(calc.metric_id, calc.metric_id))
    issuer = names.get(calc.issuer_id, "issuer")
    return (
        f"{label}, {issuer}, {calc.period_label}: {_value_text(calc)} "
        "(calculated by the CII engine; see the calculation trace)"
    )


# --- one statement per calculation (remediation 2026-12-02, "duplicate calculation evidence") ------------
#
# Production run 103a7999 ("Compare Dow and LyondellBasell on revenue, net income, operating margin and debt")
# stated each net income and each pre-tax margin twice: the model's cited sentence ("Dow Inc. had a pretax
# margin of -6.3%, and LyondellBasell Industries N.V. had a pretax margin of -2.4% [8][9].") and then the
# engine's line for each result. The engine line was kept for a substitute or a net income including
# noncontrolling interests because "only that line names what the figure is". The public API attaches each
# calculation's canonical label, value, period, formula and inputs to the model sentence that cites it, so
# the line adds nothing but a second statement. The rules:
#
# * a model sentence in the calculated part that cites a result and states its value represents that result;
#   the result's engine line is then left out (its canonical details stay attached to the sentence);
# * a sentence that calls a pre-tax substitute "operating" (margin, income, profit, EBIT) without saying
#   pre-tax, or calls net income including noncontrolling interests "attributable to" the parent, misnames
#   the figure: it is removed and the engine line, which names it, stays;
# * a net income including noncontrolling interests whose line is left out is named once, in the
#   limitations, for every issuer it applies to;
# * a later model sentence that cites no calculation the earlier one does not, states no figure it does not
#   and adds no comparison or trend is the same statement again and is removed; any sentence that adds a
#   figure, an issuer, a period or a comparison is kept.
#
# Results are identified by ``calc_id`` (the engine's key over issuer, metric definition, period and inputs),
# so results of different issuers, periods or definitions are never taken for one another.

_PRE_TAX_WORDS = re.compile(r"\b(?:pre-?\s?tax|before\s+(?:income\s+)?tax(?:es)?)\b", re.IGNORECASE)
_OPERATING_WORDS = re.compile(r"\b(?:operating\s+(?:margin|income|profit|earnings|loss|result)s?|ebit)\b", re.IGNORECASE)
_ATTRIBUTABLE_TO_PARENT = re.compile(r"\battributable\s+to\s+(?!(?:the\s+)?non-?\s?controlling)", re.IGNORECASE)
_COMPARISON_CUE = re.compile(
    r"\b(?:than|compared|versus|vs\.?|whereas|while|exceed\w*|outpac\w*|higher|lower|more|less|larger|smaller|"
    r"greater|better|worse|increas\w*|decreas\w*|ros(?:e|en)|fell|fall\w*|grew|grow\w*|declin\w*|drop\w*|"
    r"improv\w*|deteriorat\w*|because|due\s+to|driven|reflect\w*|change\w*)\b",
    re.IGNORECASE,
)


def misnames_calculation(text: str, calc: CalculationResult) -> bool:
    """Whether ``text``, which states ``calc``'s value, calls it a different metric.

    A pre-tax substitute called operating margin or operating income (Dow Inc. reports no
    us-gaap:OperatingIncomeLoss, so it has no GAAP operating margin), or net income including
    noncontrolling interests called net income attributable to the parent."""
    if calc.metric_id in SUBSTITUTES.values():
        return bool(_OPERATING_WORDS.search(text)) and not _PRE_TAX_WORDS.search(text)
    if uses_net_income_including_nci(calc):
        return bool(_ATTRIBUTABLE_TO_PARENT.search(text))
    return False


def _figures(text: str) -> set[str]:
    return {match.group().replace(",", "") for match in _WRITTEN_NUMBER.finditer(text)}


def _normalized(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9.%-]+", " ", text.lower()).split())


def repeats_statement(later: DraftSentence, earlier: DraftSentence, calc_labels: set[str]) -> bool:
    """Whether ``later`` only says again what ``earlier`` said about the same calculations."""
    if _normalized(later.text) == _normalized(earlier.text) and set(later.labels) == set(earlier.labels):
        return True
    cited = {label for label in later.labels if label in calc_labels}
    if not cited or not set(later.labels) <= set(earlier.labels):
        return False
    figures = _figures(later.text)
    if not figures or not figures <= _figures(earlier.text):
        return False
    return _COMPARISON_CUE.search(later.text) is None


def _nci_note(calcs: Sequence[CalculationResult], names: Mapping[UUID, str]) -> str | None:
    issuers = list(dict.fromkeys(names.get(calc.issuer_id, "the issuer") for calc in calcs))
    if not issuers:
        return None
    subject = issuers[0] if len(issuers) == 1 else ", ".join(issuers[:-1]) + " and " + issuers[-1]
    return (
        f"Net income for {subject} is consolidated net income including noncontrolling interests "
        "(us-gaap:ProfitLoss), as labelled on each calculation; no parent-only net income "
        "(us-gaap:NetIncomeLoss) was used."
    )


def _first_use_numbers(
    ordered: list[tuple[DraftSentence, SentencePart]],
) -> dict[str, int]:
    numbers: dict[str, int] = {}
    for sentence, _part in ordered:
        for label in sentence.labels:
            if label not in numbers:
                numbers[label] = len(numbers) + 1
    return numbers


def _render_sentence(sentence: DraftSentence, numbers: Mapping[str, int]) -> str:
    rendered = sentence_with_labels(sentence, [str(numbers[label]) for label in sentence.labels])
    return f"- {rendered}"


def compose_completed(
    state: AgentState,
    run: RunContext,
    templates: RefusalTemplates,
    metric_names: Mapping[str, str],
) -> tuple[str, list[Citation]]:
    draft = state.draft
    assert draft is not None and state.critic is not None
    report = state.critic.citation_report
    by_label: dict[str, Citation] = {}
    if report is not None:
        for citation in report.citations:
            by_label.setdefault(citation.evidence_label, citation)
    order: dict[SentencePart, int] = {"facts": 0, "calculations": 1, "interpretation": 2}
    ordered = sorted(
        ((s, run.sentence_parts.get(s.index, "facts")) for s in draft.sentences),
        key=lambda pair: (order[pair[1]], pair[0].index),
    )
    ordered = [
        (s.model_copy(update={"labels": [l for l in s.labels if l in by_label]}), part)
        for s, part in ordered
    ]
    names = issuer_names(state, run)
    guard = IssuerNameGuard(names.values())
    checked: list[tuple[DraftSentence, SentencePart]] = []
    for sentence, part in ordered:
        cited = [by_label[label].issuer.name for label in sentence.labels if label in by_label]
        text, renamed = guard.enforce(sentence.text, targets=cited)
        text, year_fixed = correct_report_years(text, _cited_annual_years(sentence, by_label))
        if renamed or year_fixed:
            _log.info(
                "answer_text_corrected",
                extra={
                    "query_run_id": str(run.query_run_id),
                    "issuer_names": [(r.written, r.replaced_by) for r in renamed][:5],
                    "report_year": year_fixed,
                },
            )
            sentence = sentence.model_copy(update={"text": text})
        checked.append((sentence, part))
    ordered = checked
    packed = _packed_calculations(state, run)
    calc_by_id = {calc.calc_id: calc for calc in packed}
    calc_labels = {label for label, citation in by_label.items() if citation.calc_id in calc_by_id}
    # which kept calculated sentence represents which result (see "one statement per calculation" above)
    stated: set[UUID] = set()
    dropped: list[int] = []
    kept_calculated: list[DraftSentence] = []
    deduplicated: list[tuple[DraftSentence, SentencePart]] = []
    for sentence, part in ordered:
        if part != "calculations":
            deduplicated.append((sentence, part))
            continue
        results = [
            calc_by_id[citation.calc_id]
            for citation in (by_label[label] for label in sentence.labels)
            if citation.calc_id in calc_by_id
        ]
        named = [calc for calc in results if states_calc_value(sentence.text, calc)]
        if any(misnames_calculation(sentence.text, calc) for calc in named) or any(
            repeats_statement(sentence, earlier, calc_labels) for earlier in kept_calculated
        ):
            dropped.append(sentence.index)
            continue
        stated.update(calc.calc_id for calc in named)
        kept_calculated.append(sentence)
        deduplicated.append((sentence, part))
    if dropped:
        _log.info(
            "answer_calculation_statement_removed",
            extra={"query_run_id": str(run.query_run_id), "sentence_indexes": dropped[:10]},
        )
    ordered = deduplicated
    numbers = _first_use_numbers(ordered)
    citations = [
        by_label[label].model_copy(update={"citation_no": number})
        for label, number in sorted(numbers.items(), key=lambda pair: pair[1])
    ]
    sections: list[str] = []
    notes = [run.policy_messages.get(key) or templates.get(key).message for key in dict.fromkeys(run.policy_notes)]
    if notes:
        sections.append("\n".join(f"> Note: {note}" for note in notes))
    facts = [_render_sentence(s, numbers) for s, part in ordered if part == "facts"]
    if facts:
        sections.append("**Source facts**\n\n" + "\n".join(facts))
    calc_lines = [_render_sentence(s, numbers) for s, part in ordered if part == "calculations"]
    unavailable: list[str] = []
    nci_named_by_sentence: list[CalculationResult] = []
    for calc in packed:
        label = result_label(calc, metric_names.get(calc.metric_id, calc.metric_id))
        issuer = names.get(calc.issuer_id, "issuer")
        if calc.value is None:
            # a missing value is a limitation, stated as such, never a calculated statement
            text = f"{label}, {issuer}, {calc.period_label}: {_unavailable_text(calc)}"
            substitute = SUBSTITUTES.get(calc.metric_id)
            if lacks_operating_income(calc) and any(
                other.metric_id == substitute and other.issuer_id == calc.issuer_id and other.value is not None
                for other in packed
            ):
                text += (
                    f". Shown instead for reference: {metric_names.get(substitute or '', substitute)}, a different "
                    "measure that also includes interest and other non-operating items"
                )
            unavailable.append(text)
            continue
        partial = partial_debt_text(calc)
        if partial is not None:
            unavailable.append(f"{label}, {issuer}, {calc.period_label}: {partial}")
        if str(calc.calc_id) in run.engine_only_calc_ids:
            continue  # already a cited sentence of this answer
        if calc.calc_id in stated:
            if uses_net_income_including_nci(calc):
                nci_named_by_sentence.append(calc)
            continue  # a kept sentence states it; its canonical details are attached to that sentence
        calc_lines.append(f"- {engine_line(calc, metric_names, names)}")
    nci_note = _nci_note(nci_named_by_sentence, names)
    if nci_note is not None:
        unavailable.append(nci_note)
    if calc_lines:
        sections.append("**Calculated metrics**\n\n" + "\n".join(calc_lines))
    interpretation = [_render_sentence(s, numbers) for s, part in ordered if part == "interpretation"]
    # model-written limitations: never figures, never remarks about the prompt or its evidence (live
    # 2026-12-02: "No filing evidence was provided to verify the accuracy of the calculation table data."),
    # never a repeat of a deterministic "not available" line, and never an assessment written under that
    # heading, which is model interpretation and is shown as such
    unavailable_words = _unavailable_metric_words(packed, metric_names)
    limitations: list[str] = []
    for line in draft.limitations:
        if any(ch.isdigit() for ch in line) or is_meta_language(line):
            continue
        if restates_unavailable(line, unavailable_words) or _ABOUT_FRESHNESS.search(line):
            continue
        if _LIMITATION_CUE.search(line) is None:
            interpretation.append(f"- {line}")
            continue
        limitations.append(line)
    if interpretation:
        sections.append("**Interpretation**\n\n" + INTERPRETATION_LABEL + "\n\n" + "\n".join(interpretation))
    gap = period_gap_note(state.user_text, citations, with_calculations=bool(calc_lines))
    if gap is not None:
        limitations.insert(0, gap)
    limitations = unavailable + limitations
    if limitations:
        sections.append("**Limitations**\n\n" + "\n".join(f"- {line}" for line in limitations))
    sections.append(_footer())
    return "\n\n".join(sections), citations


def _packed_calculations(state: AgentState, run: RunContext) -> list[CalculationResult]:
    """The engine results the answer rests on, each once: a result reached by two steps (a comparison and
    its substitute dispatch, or an evidence step) is the same ``calc_id`` -- the engine's key over issuer,
    metric definition, period and inputs -- and is listed at its first occurrence. Results that differ in
    any of those have different ids and are all kept."""
    packed = set(run.packed_labels)
    seen: set[UUID] = set()
    result: list[CalculationResult] = []
    for item in state.evidence:
        calc = item.calculation
        if calc is None or (packed and item.label not in packed) or calc.calc_id in seen:
            continue
        seen.add(calc.calc_id)
        result.append(calc)
    return result


def freshness(state: AgentState, run: RunContext) -> list[IssuerFreshness]:
    result: list[IssuerFreshness] = []
    for ref in state.scope:
        entry = run.entries.get(ref.issuer_id)
        if entry is None:
            continue
        result.append(
            IssuerFreshness(
                issuer=entry.issuer,
                latest_filing_form=entry.latest_tracked_form,
                latest_filing_date=entry.latest_tracked_filing_date,
                last_success_at=entry.last_success_at,
                is_stale=entry.is_stale,
            )
        )
    return result


def _message_markdown(
    state: AgentState | None, run: RunContext, templates: RefusalTemplates, template_key: str
) -> str:
    template = templates.get(template_key)
    parts = [template.message]
    reasons = [_REASONS[code] for code in dict.fromkeys(run.abstain_reasons) if code in _REASONS]
    if reasons:
        parts.append("**What is missing:** " + "; ".join(reasons) + ".")
    available: list[str] = []
    for ref in state.scope if state is not None else []:
        entry = run.entries.get(ref.issuer_id)
        if entry is not None and entry.latest_tracked_form and entry.latest_tracked_filing_date:
            available.append(
                f"{entry.issuer.name}: latest tracked {entry.latest_tracked_form} filed "
                f"{entry.latest_tracked_filing_date.isoformat()} (research readiness "
                f"{entry.research_readiness})"
            )
    if available and template_key.startswith("abstain"):
        parts.append("**What is available:** " + "; ".join(available) + ".")
    if template.suggestion:
        parts.append(template.suggestion)
    parts.append(_footer())
    return "\n\n".join(parts)


def build_envelope(
    state: AgentState | None,
    run: RunContext,
    templates: RefusalTemplates,
    *,
    status: RunStatus,
    metric_names: Mapping[str, str],
    template_key: str | None = None,
) -> tuple[AnswerEnvelope, ErrorPayload | None]:
    key = template_key or run.terminal_template or _DEFAULT_TEMPLATE.get(status)
    # one availability notice per answer, naming every overdue issuer (``cii.agents.availability_notice``)
    warnings = (
        group_availability_warnings(list(state.warnings), issuer_names(state, run)) if state is not None else []
    )
    fresh = freshness(state, run) if state is not None else []
    calculations = _packed_calculations(state, run) if state is not None else []
    refusal: RefusalInfo | None = None
    markdown: str | None
    citations: list[Citation] = []
    error: ErrorPayload | None = None
    if status is RunStatus.completed and key == "help":
        template = templates.get("help")
        markdown = f"{template.message}\n\n{template.suggestion or ''}".strip() + "\n\n" + _footer()
    elif status is RunStatus.completed:
        assert state is not None
        markdown, citations = compose_completed(state, run, templates, metric_names)
    elif status in (RunStatus.refused, RunStatus.needs_clarification):
        assert key is not None
        template = templates.get(key)
        decision = (
            state.policy.decision
            if state is not None and state.policy is not None and state.policy.decision is not PolicyDecision.allow
            else _DECISION_FOR_TEMPLATE.get(key, PolicyDecision.clarify)
        )
        # a text composed for this run (it names the company) replaces the generic template text
        message = run.policy_messages.get(key) or template.message
        refusal = RefusalInfo(
            decision=decision, template_key=key, message=message, suggestion=template.suggestion
        )
        markdown = None
        calculations = []
        details: dict[str, str] = {"template_key": key, "decision": decision.value}
        if message != template.message:
            details["message"] = message
        error = ErrorPayload(
            code=ErrorCode.POLICY_REFUSED,
            retryable=False,
            user_message=message,
            details=details,
        )
    else:
        assert key is not None
        markdown = _message_markdown(state, run, templates, key)
        if status is not RunStatus.abstained:
            calculations = []
        code = _ERROR_FOR_STATUS[status]
        if state is not None and state.errors:
            code = state.errors[-1].code
        if run.abstain_reasons and status is RunStatus.abstained:
            code = run.abstain_reasons[0]
        error = ErrorPayload(
            code=code,
            retryable=False,
            user_message=templates.get(key).message,
            details={"template_key": key},
        )
    envelope = AnswerEnvelope(
        query_run_id=run.query_run_id,
        status=status,
        answer_markdown=markdown,
        citations=citations,
        calculations=calculations if status in (RunStatus.completed, RunStatus.abstained) else [],
        warnings=warnings,
        freshness=fresh,
        refusal=refusal,
        disclaimer=DISCLAIMER,
        trace_id=None,
    )
    return envelope, error


def evidence_records(
    query_run_id: UUID,
    evidence: list[EvidenceItem],
    critic: CriticReport | None,
    citations: list[Citation],
) -> list[AnswerEvidenceRecord]:
    """One ``answer_evidence`` row per evidence item (identities and citation data only)."""
    validated: dict[str, Citation] = {}
    if critic is not None and critic.citation_report is not None:
        for citation in critic.citation_report.citations:
            validated.setdefault(citation.evidence_label, citation)
    numbered = {citation.evidence_label: citation.citation_no for citation in citations}
    rows: list[AnswerEvidenceRecord] = []
    for item in evidence:
        found = validated.get(item.label)
        fields: dict[str, object] = {
            "query_run_id": query_run_id,
            "evidence_label": item.label,
            "evidence_kind": item.kind,
            "is_cited": item.label in numbered,
            "citation_no": numbered.get(item.label),
            "validation_status": found.validation.status.value if found else None,
            "validation_errors": [code.value for code in found.validation.errors] if found else [],
        }
        if found is not None:
            fields.update(
                accession_number=found.accession_number,
                form=found.form,
                filing_date=found.filing_date,
                report_period_end=found.report_period_end,
                section_code=found.section_code,
                sec_document_url=found.sec_document_url,
                sec_filing_index_url=found.sec_filing_index_url,
                quote_excerpt=found.quote_excerpt,
            )
        if item.kind is EvidenceKind.chunk and item.chunk is not None:
            chunk = item.chunk
            fields.update(
                chunk_id=chunk.chunk_id,
                index_id=chunk.index_id,
                issuer_id=chunk.issuer.issuer_id,
                filing_id=chunk.filing.filing_id,
                locator=chunk.locator.model_dump(mode="json"),
                retrieval_scores={
                    "dense_rank": chunk.scores.dense_rank,
                    "lexical_rank": chunk.scores.lexical_rank,
                    "rrf_score": chunk.scores.rrf_score,
                    "final_rank": chunk.scores.final_rank,
                },
            )
            fields.setdefault("accession_number", chunk.filing.accession_number)
            fields.setdefault("form", chunk.filing.form)
            fields.setdefault("filing_date", chunk.filing.filing_date)
            fields.setdefault("report_period_end", chunk.report_period_end)
            fields.setdefault("section_code", chunk.section_code)
        elif item.kind is EvidenceKind.fact and item.fact is not None:
            fact = item.fact
            fields.update(fact_id=fact.fact_id, issuer_id=fact.issuer_id, filing_id=fact.filing_id)
            fields.setdefault("accession_number", fact.accession_number)
            fields.setdefault("form", fact.form)
            fields.setdefault("filing_date", fact.filed_date)
            fields.setdefault("report_period_end", fact.period_end)
        elif item.kind is EvidenceKind.calculation and item.calculation is not None:
            calc = item.calculation
            fields.update(calc_id=calc.calc_id, issuer_id=calc.issuer_id)
            if calc.citations:
                basis = calc.citations[0]
                fields.setdefault("filing_id", basis.filing_id)
                fields.setdefault("accession_number", basis.accession_number)
                fields.setdefault("form", basis.form)
                fields.setdefault("filing_date", basis.filing_date)
        elif item.kind is EvidenceKind.catalogue and item.catalogue is not None:
            fields.update(issuer_id=item.catalogue.issuer.issuer_id)
        if fields.get("accession_number") is None:
            fields.pop("accession_number", None)
        rows.append(AnswerEvidenceRecord.model_validate(fields))
    return rows


def envelope_from_records(
    run: QueryRunRecord, evidence: list[AnswerEvidenceRecord], templates: RefusalTemplates
) -> AnswerEnvelope | None:
    if run.status == "running":
        return None
    status = RunStatus(run.status)
    by_label: dict[str, Citation] = {}
    if run.critic_report is not None and run.critic_report.citation_report is not None:
        for citation in run.critic_report.citation_report.citations:
            by_label.setdefault(citation.evidence_label, citation)
    citations = [
        by_label[row.evidence_label].model_copy(update={"citation_no": row.citation_no})
        for row in sorted(
            (r for r in evidence if r.is_cited and r.citation_no is not None),
            key=lambda r: r.citation_no or 0,
        )
        if row.evidence_label in by_label
    ]
    refusal: RefusalInfo | None = None
    if status in (RunStatus.refused, RunStatus.needs_clarification) and run.error is not None:
        key = run.error.details.get("template_key")
        decision = run.error.details.get("decision")
        if isinstance(key, str) and isinstance(decision, str):
            template = templates.get(key)
            stored = run.error.details.get("message")
            refusal = RefusalInfo(
                decision=PolicyDecision(decision),
                template_key=key,
                message=stored if isinstance(stored, str) and stored else template.message,
                suggestion=template.suggestion,
            )
    return AnswerEnvelope(
        query_run_id=run.query_run_id,
        status=status,
        answer_markdown=run.answer_markdown,
        citations=citations,
        calculations=[],
        warnings=list(run.warnings),
        freshness=[],
        refusal=refusal,
        disclaimer=DISCLAIMER,
        trace_id=run.trace_id,
    )


__all__ = [
    "INTERPRETATION_LABEL",
    "build_envelope",
    "compose_completed",
    "envelope_from_records",
    "evidence_records",
    "freshness",
]
