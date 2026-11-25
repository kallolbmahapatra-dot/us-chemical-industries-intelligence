"""Model-backed ``ScopeClassifier`` and catalogue-backed ``MentionFinder`` (I §4.1, §12; K §5.4).

``LlmScopeClassifier`` is injected into ``RulesScopePolicy`` (``cii.guardrails``), which calls it
only when its rules are inconclusive and falls back to a rules-only decision on any failure. It
sends the redacted question inside delimiters, asks for ``{"category": ...}`` (JSON mode only when
the capability says so), accepts nothing but that exact shape, and never retries (I §6: "Policy
classifier invalid output: 0 retries"). Inside a run it accounts its call to the run
(``CURRENT_RUN``) and respects the deadline and token budget.

``CatalogueMentionFinder`` adapts ``CatalogueQuery.resolve_mentions`` (whole catalogue) for the
output guard's scope check.
"""

from __future__ import annotations

from cii.agents.json_extract import JsonExtractionError, extract_json_object
from cii.agents.llm import estimate_tokens
from cii.agents.models import AgentConfig
from cii.agents.nodes.common import escape_untrusted
from cii.agents.prompts import PromptLibrary
from cii.agents.runtime import CURRENT_RUN
from cii.catalogue.api import CatalogueQuery
from cii.contracts.agent import CapabilityFlags
from cii.contracts.enums import ErrorCode, ModelCallPurpose
from cii.contracts.errors import CIIError, ModelError
from cii.contracts.issuer import IssuerRef
from cii.contracts.model_gateway import ChatMessage, ChatRequest
from cii.guardrails.api import SCOPE_CATEGORIES, ScopeCategory
from cii.platform.clock import Clock
from cii.platform.models.gateway import ChatModel

_PURPOSE = ModelCallPurpose.policy_classifier


def _invalid(code: ErrorCode) -> ModelError:
    return ModelError(
        code,
        retryable=False,
        user_message="The scope classifier returned no valid category.",
        details={"purpose": _PURPOSE.value},
    )


class LlmScopeClassifier:
    """``ScopeClassifier`` over the chat gateway (prompt ``policy.scope_classifier``)."""

    def __init__(
        self,
        chat: ChatModel,
        *,
        prompts: PromptLibrary,
        capabilities: CapabilityFlags,
        clock: Clock,
        config: AgentConfig | None = None,
    ) -> None:
        self._chat = chat
        self._prompts = prompts
        self._capabilities = capabilities
        self._clock = clock
        self._config = config or AgentConfig()

    def classify(self, text: str) -> ScopeCategory:
        template = self._prompts.get("policy.scope_classifier")
        content = template.render(question=escape_untrusted(text))
        timeout = float(self._config.llm_timeout_s[_PURPOSE])
        max_tokens = int(self._config.max_output_tokens[_PURPOSE])
        run = CURRENT_RUN.get()
        if run is not None:
            if run.remaining_s(self._clock) <= timeout + self._config.llm_deadline_margin_s:
                raise _invalid(ErrorCode.GRAPH_DEADLINE_EXCEEDED)
            if estimate_tokens(content) + max_tokens > run.tokens_left():
                raise _invalid(ErrorCode.TOKEN_BUDGET_EXCEEDED)
            run.prompt_versions["policy_classifier"] = template.ref
            run.node.llm_calls += 1
        chat = self._capabilities.chat
        request = ChatRequest(
            purpose=_PURPOSE,
            messages=[ChatMessage(role="user", content=content)],
            max_tokens=max_tokens,
            temperature=0.0 if chat.temperature_supported is True else None,
            json_mode=chat.json_mode is True,
            timeout_s=timeout,
            query_run_id=run.query_run_id if run is not None else None,
            eval_run_id=run.request.eval_run_id if run is not None else None,
        )
        response = self._chat.complete(request)
        if run is not None:
            run.model_id = response.model_id
            run.record_usage(
                _PURPOSE,
                response.usage.prompt_tokens,
                response.usage.completion_tokens,
                response.usage.estimated,
            )
        try:
            obj = extract_json_object(response.text)
        except JsonExtractionError:
            obj = None
        if obj is None:
            raise _invalid(ErrorCode.LLM_MALFORMED_JSON)
        category = obj.get("category")
        if set(obj) != {"category"} or category not in SCOPE_CATEGORIES:
            raise _invalid(ErrorCode.LLM_SCHEMA_INVALID)
        return category  # type: ignore[no-any-return]


class CatalogueMentionFinder:
    """``MentionFinder`` backed by deterministic catalogue alias matching."""

    def __init__(self, catalogue: CatalogueQuery) -> None:
        self._catalogue = catalogue

    def find(self, text: str) -> list[IssuerRef]:
        try:
            mentions = self._catalogue.resolve_mentions(text, [])
        except CIIError:
            return []
        return [mention.issuer for mention in mentions]


__all__ = ["CatalogueMentionFinder", "LlmScopeClassifier"]
