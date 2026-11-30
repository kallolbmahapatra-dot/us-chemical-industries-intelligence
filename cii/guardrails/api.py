"""Public interface of ``cii.guardrails`` (F §2.9): input, scope, evidence and output guards.

Guardrails never log raw user text (F §1).

Additions to F §2.9 (all additive; reported as contract candidates):

* ``InputGuard.redact`` returns the K §7 masked text (``[REDACTED:EMAIL|PHONE|NUMBER|SECRET]``)
  that ``query_run.query_text_redacted``, logs and traces may hold; ``InputCheck`` has no field for
  it.
* ``ScopeClassifier`` is the optional model-backed classifier that ``ScopePolicy`` consults only
  when its rules are inconclusive (I §4.1; prompt ``prompts/policy/scope_classifier.v1.md``). It is
  implemented above this layer (``cii.agents``) and injected, so this module calls no model.
* ``MentionFinder`` lets ``OutputGuard`` find issuers named in a draft (I §4.6 "Scope") without
  importing the catalogue, which sits in a higher layer.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from cii.contracts.agent import InputCheck, OutputCheck, OutputContext, PolicyContext, PolicyResult
from cii.contracts.citations import DraftAnswer
from cii.contracts.issuer import IssuerRef
from cii.contracts.retrieval import EvidenceItem

ScopeCategory = Literal["in_scope", "out_of_domain", "investment_advice", "injection", "secrets"]
SCOPE_CATEGORIES: tuple[ScopeCategory, ...] = (
    "in_scope",
    "out_of_domain",
    "investment_advice",
    "injection",
    "secrets",
)


@runtime_checkable
class InputGuard(Protocol):
    def check(self, text: str) -> InputCheck:
        """Normalized text, personal-data findings and injection signals."""
        ...

    def redact(self, text: str) -> str:
        """``text`` with personal data and key-shaped secrets masked (K §7 tokens)."""
        ...


@runtime_checkable
class ScopeClassifier(Protocol):
    def classify(self, text: str) -> ScopeCategory:
        """One category (I §12 scope classifier); raises ``CIIError`` when no valid answer."""
        ...


@runtime_checkable
class ScopePolicy(Protocol):
    def decide(self, text: str, ctx: PolicyContext) -> PolicyResult: ...


@runtime_checkable
class EvidenceSanitizer(Protocol):
    def sanitize(self, items: list[EvidenceItem]) -> list[EvidenceItem]:
        """Neutralizes instruction-like content and sets ``injection_risk`` (K §5)."""
        ...


@runtime_checkable
class MentionFinder(Protocol):
    def find(self, text: str) -> list[IssuerRef]:
        """Catalogued issuers named in ``text`` (deterministic alias matching)."""
        ...


@runtime_checkable
class OutputGuard(Protocol):
    def check(self, draft: DraftAnswer, ctx: OutputContext) -> OutputCheck: ...


__all__ = [
    "SCOPE_CATEGORIES",
    "EvidenceSanitizer",
    "InputGuard",
    "MentionFinder",
    "OutputGuard",
    "ScopeCategory",
    "ScopeClassifier",
    "ScopePolicy",
]
