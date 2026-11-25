"""What every node receives: the injected services, and small shared helpers (I §4).

A node is ``fn(state, services, run) -> partial update``. Nodes never raise for an expected
failure: they record an ``ErrorRecord``, set the terminal ``status`` (I §5) and choose the
template of the message ``finalize`` shows (``run.terminal_template``). An unexpected exception is
turned into ``failed`` by the graph's node wrapper.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from cii.agents.llm import LlmCaller
from cii.agents.models import AgentConfig
from cii.agents.prompts import PromptLibrary, RefusalTemplates
from cii.agents.repo import QueryRunRepository
from cii.agents.runtime import RunContext
from cii.agents.tools.base import Dispatcher
from cii.agents.tools.context import ToolDeps
from cii.contracts.agent import AgentState, CapabilityFlags, ErrorRecord
from cii.contracts.enums import ErrorCode
from cii.contracts.issuer import CatalogueEntry, IssuerRef
from cii.guardrails.api import EvidenceSanitizer, InputGuard, OutputGuard, ScopePolicy
from cii.platform.clock import Clock

RESEARCH_READY = ("indexed", "facts_only")


@dataclass(frozen=True, slots=True)
class AgentServices:
    tools: ToolDeps
    input_guard: InputGuard
    scope_policy: ScopePolicy
    sanitizer: EvidenceSanitizer
    output_guard: OutputGuard
    prompts: PromptLibrary
    templates: RefusalTemplates
    llm: LlmCaller
    dispatcher: Dispatcher
    repo: QueryRunRepository
    clock: Clock
    config: AgentConfig
    capabilities: CapabilityFlags
    keyword_map: Mapping[str, Sequence[str]] = field(default_factory=dict)

    @property
    def context_tokens(self) -> int:
        measured = self.capabilities.chat.max_context_tokens
        value = measured if measured is not None else self.config.max_context_tokens
        if value is None:  # guarded at construction (ResearchAgentImpl)
            raise ValueError("the model context limit is neither measured nor configured")
        return int(value)


def error_record(
    services: AgentServices, node: str, code: ErrorCode, message: str, *, retryable: bool = False
) -> ErrorRecord:
    return ErrorRecord(
        node=node, code=code, retryable=retryable, message=message[:300], at=services.clock.now()
    )


def add_error(
    state: AgentState, services: AgentServices, node: str, code: ErrorCode, message: str
) -> list[ErrorRecord]:
    return [*state.errors, error_record(services, node, code, message)]


def research_ready_refs(run: RunContext) -> list[IssuerRef]:
    return [
        entry.issuer for entry in run.selected_entries if entry.research_readiness in RESEARCH_READY
    ]


def remember_entries(run: RunContext, entries: Sequence[CatalogueEntry]) -> None:
    for entry in entries:
        run.entries[entry.issuer.issuer_id] = entry


def issuer_names(state: AgentState, run: RunContext) -> dict[UUID, str]:
    names = {ref.issuer_id: ref.name for ref in state.scope}
    names.update({issuer_id: entry.issuer.name for issuer_id, entry in run.entries.items()})
    return names


def escape_untrusted(text: str) -> str:
    """User text inside a prompt can never spoof a delimiter (``<<`` / ``>>``)."""
    return text.replace("<<", "<\\<").replace(">>", ">\\>")


def terminal(run: RunContext, template_key: str) -> None:
    run.terminal_template = template_key


def update(**fields: Any) -> dict[str, Any]:
    return fields


__all__ = [
    "RESEARCH_READY",
    "AgentServices",
    "add_error",
    "error_record",
    "escape_untrusted",
    "issuer_names",
    "remember_entries",
    "research_ready_refs",
    "terminal",
    "update",
]
