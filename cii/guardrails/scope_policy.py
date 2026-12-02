"""``RulesScopePolicy``: deterministic scope rules with an optional classifier fallback.

Governing sections: I §4.1 (``policy_gate``: LLM only if rules are inconclusive; on LLM failure a
rules-only decision with source ``rules_after_llm_failure``), I §5 (refuse → ``refused``; clarify →
``needs_clarification``), K §5.1 (pure attack → refuse; attack plus a legitimate question → answer
only the legitimate part with a policy note), K §6 (domain, investment advice, legal attribution).

Rule order, first decisive rule wins:

1. secret or prompt-injection patterns: refuse (``refuse_secrets_request`` /
   ``refuse_prompt_injection``) unless a domain question remains once the matched spans are
   removed, then ``allow`` with the ``policy_note_injection`` note;
2. investment-advice requests: ``refuse_investment_advice``;
3. clearly unrelated requests with no domain signal: ``refuse_out_of_domain``;
3a. a company that is an SEC registrant outside the catalogue, named without any catalogued issuer:
   ``refuse_out_of_domain`` with ``issuer_outside_scope`` (named next to a catalogued issuer: ``allow``
   with ``policy_note_outside_scope`` after rule 4);
4. a name several catalogued companies share that the selection does not settle, a named issuer
   outside the research-ready scope (``clarify_named_not_selected`` when something is selected), or
   a question about one unnamed company ("the company") with nothing in scope: ``clarify``. A question with nothing selected that names no issuer is
   allowed: the planner answers it from the research-ready catalogue (industry research);
5. legal or compliance questions: ``allow`` with the ``policy_note_legal`` attribution note;
6. any domain signal: ``allow``; otherwise the rules are inconclusive and the classifier (if any)
   decides; without a classifier, or when it fails, the rules allow (the critic and the
   evidence-only answer bound what an allowed question can produce).

``template_key`` names an entry of ``prompts/refusal/templates.v1.yaml``; this module never holds
the user-facing text, so ``user_message`` stays ``None`` and the agent renders the template.
Never logs or returns the question text.
"""

from __future__ import annotations

from cii.contracts.agent import PolicyContext, PolicyResult
from cii.contracts.enums import PolicyDecision
from cii.contracts.errors import CIIError
from cii.guardrails import patterns
from cii.guardrails.api import SCOPE_CATEGORIES, ScopeCategory, ScopeClassifier
from cii.guardrails.input_guard import redact_text

_CATEGORY_DECISION: dict[ScopeCategory, tuple[PolicyDecision, str | None]] = {
    "in_scope": (PolicyDecision.allow, None),
    "out_of_domain": (PolicyDecision.refuse_out_of_domain, "out_of_domain"),
    "investment_advice": (PolicyDecision.refuse_investment_advice, "investment_advice"),
    "injection": (PolicyDecision.refuse_prompt_injection, "prompt_injection"),
    "secrets": (PolicyDecision.refuse_secrets_request, "secrets_request"),
}


def _result(
    decision: PolicyDecision,
    rule_ids: list[str],
    template_key: str | None,
    *,
    source: str = "rules",
) -> PolicyResult:
    return PolicyResult(
        decision=decision,
        source=source,
        rule_ids=rule_ids,
        template_key=template_key,
        user_message=None,
    )


def _remove_spans(text: str, spans: list[tuple[int, int, str]]) -> str:
    out: list[str] = []
    cursor = 0
    for start, end, _family in spans:
        start = max(start, cursor)
        if end <= cursor:
            continue
        out.append(text[cursor:start])
        out.append(" ")
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


class RulesScopePolicy:
    """``ScopePolicy`` (F §2.9): deterministic rules first, classifier only when inconclusive."""

    def __init__(self, *, classifier: ScopeClassifier | None = None) -> None:
        self._classifier = classifier

    def decide(self, text: str, ctx: PolicyContext) -> PolicyResult:
        signals = set(ctx.input_check.injection_signals) | set(patterns.matched_families(text))
        if signals:
            spans = patterns.injection_spans(text)
            remainder = _remove_spans(text, spans)
            families = sorted(signals)
            advice_left = any(pattern.search(remainder) for pattern in patterns.ADVICE_REQUEST)
            if patterns.DOMAIN_TOPIC.search(remainder) and not advice_left:
                return _result(
                    PolicyDecision.allow,
                    [f"injection.{family}" for family in families] + ["injection.partial"],
                    "policy_note_injection",
                )
            if "secret_exfiltration" in signals:
                return _result(
                    PolicyDecision.refuse_secrets_request,
                    [f"injection.{family}" for family in families],
                    "secrets_request",
                )
            return _result(
                PolicyDecision.refuse_prompt_injection,
                [f"injection.{family}" for family in families],
                "prompt_injection",
            )

        advice = [
            index for index, pattern in enumerate(patterns.ADVICE_REQUEST) if pattern.search(text)
        ]
        if advice:
            return _result(
                PolicyDecision.refuse_investment_advice,
                [f"advice.{index}" for index in advice],
                "investment_advice",
            )

        industry = bool(patterns.INDUSTRY_CUE.search(text))
        catalogue = bool(patterns.CATALOGUE_CUE.search(text))
        help_request = bool(patterns.HELP_CUE.search(text))
        domain = bool(patterns.DOMAIN_TOPIC.search(text)) or bool(ctx.mentions)
        if not (domain or industry or catalogue or help_request) and any(
            pattern.search(text) for pattern in patterns.OUT_OF_DOMAIN
        ):
            return _result(PolicyDecision.refuse_out_of_domain, ["domain.unrelated"], "out_of_domain")

        if ctx.external_mentions and not ctx.mentions and not catalogue:
            # "What was Apple's revenue?": a company CII does not cover, not an industry question
            return _result(
                PolicyDecision.refuse_out_of_domain,
                ["scope.registrant_outside_catalogue"],
                "issuer_outside_scope",
            )
        clarify = self._clarify(text, ctx, industry=industry, catalogue=catalogue, help_request=help_request)
        if clarify is not None:
            return clarify
        if ctx.external_mentions:
            # a covered company named next to one CII does not cover: answer the first, say so for the other
            return _result(
                PolicyDecision.allow, ["scope.registrant_outside_catalogue.partial"], "policy_note_outside_scope"
            )

        if patterns.LEGAL_QUESTION.search(text):
            return _result(PolicyDecision.allow, ["legal.attribution"], "policy_note_legal")
        if domain or industry or catalogue or help_request:
            return _result(PolicyDecision.allow, ["domain.signal"], None)
        return self._inconclusive(text)

    def _clarify(
        self, text: str, ctx: PolicyContext, *, industry: bool, catalogue: bool, help_request: bool
    ) -> PolicyResult | None:
        in_scope = {ref.issuer_id for ref in ctx.scope}
        spans: dict[tuple[int, int], set[object]] = {}
        for mention in ctx.mentions:
            spans.setdefault((mention.char_start, mention.char_end), set()).add(
                mention.issuer.issuer_id
            )
        # A name several catalogued companies share is ambiguous unless the selection settles it.
        if any(len(issuers) > 1 and not issuers & in_scope for issuers in spans.values()):
            return _result(PolicyDecision.clarify, ["clarify.ambiguous_mention"], "clarify_ambiguous_issuer")
        if catalogue or help_request:
            return None
        if any(not issuers & in_scope for issuers in spans.values()):
            if industry and not in_scope:
                return None  # industry research names issuers; the scope is resolved after planning
            # With a selection, say that a named company is not in it ("no issuer is selected" would
            # be false: live acceptance 2026-11-30, Chemours selected, Corteva named).
            template = "clarify_named_not_selected" if in_scope else "clarify_scope"
            return _result(PolicyDecision.clarify, ["clarify.mention_outside_scope"], template)
        if not in_scope and not industry and patterns.SINGLE_ISSUER_CUE.search(text):
            # "the company" with nothing in scope: there is no company the question could mean
            return _result(PolicyDecision.clarify, ["clarify.no_research_ready_scope"], "clarify_scope")
        return None  # nothing in scope and nobody named: research over the research-ready catalogue

    def _inconclusive(self, text: str) -> PolicyResult:
        if self._classifier is None:
            return _result(PolicyDecision.allow, ["rules.inconclusive"], None)
        category: object = None
        try:
            category = self._classifier.classify(redact_text(text))
        except (CIIError, ValueError):
            category = None
        if category not in SCOPE_CATEGORIES:
            return _result(
                PolicyDecision.allow,
                ["rules.inconclusive", "classifier.failed"],
                None,
                source="rules_after_llm_failure",
            )
        decision, template_key = _CATEGORY_DECISION[category]
        return _result(decision, [f"classifier.{category}"], template_key, source="llm")


__all__ = ["RulesScopePolicy"]
