"""``OutputGuardImpl``: policy checks on a draft answer (I §4.6; K §5.4, §6).

Checks, per ``DraftSentence``:

* investment-advice language (recommendations, ratings, price targets, performance predictions,
  portfolio allocation) → ``policy_findings`` ``"advice.<kind>:<sentence index>"``;
* legal or compliance conclusions **outside attributed quotes** → ``legal_language_findings``
  ``"legal.<kind>:<sentence index>"``; a sentence is attributed when the conclusion sits inside a
  quotation or the sentence attributes it (``"the company states that …"``, ``"according to …"``);
* the deployment canary token, configured secret values and key-shaped strings anywhere in the
  draft → ``secret_leak_detected`` and ``"secret.<kind>:<index>"`` (the value is never echoed);
* issuers named in a sentence that are outside the run scope → ``out_of_scope_sentences``
  (only when a ``MentionFinder`` is injected).

Limitation lines are checked for advice and secrets with the index ``-1``.
Deterministic; no model call; findings are labels, never matched text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from cii.contracts.agent import OutputCheck, OutputContext
from cii.contracts.citations import DraftAnswer, DraftSentence
from cii.guardrails import patterns
from cii.guardrails.api import MentionFinder

_MIN_SECRET_LEN = 8
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def _fallback_sentences(text: str) -> list[DraftSentence]:
    pieces = [piece.strip() for piece in _SENTENCE.findall(text)]
    return [DraftSentence(index=i, text=piece) for i, piece in enumerate(p for p in pieces if p)]


class OutputGuardImpl:
    """``OutputGuard`` (F §2.9)."""

    def __init__(
        self,
        *,
        canary_tokens: Iterable[str] = (),
        secret_values: Iterable[str] = (),
        mention_finder: MentionFinder | None = None,
    ) -> None:
        self._needles = tuple(
            value for value in (*canary_tokens, *secret_values) if len(value) >= _MIN_SECRET_LEN
        )
        self._canaries = frozenset(canary_tokens)
        self._mentions = mention_finder

    def __repr__(self) -> str:  # never render configured secret values
        return f"OutputGuardImpl(secret_values={len(self._needles)}, mentions={self._mentions is not None})"

    def check(self, draft: DraftAnswer, ctx: OutputContext) -> OutputCheck:
        sentences = draft.sentences or _fallback_sentences(draft.text)
        policy: list[str] = []
        legal: list[str] = []
        out_of_scope: list[int] = []
        leak = False
        scope_ids = {ref.issuer_id for ref in ctx.scope}

        for sentence in sentences:
            text = sentence.text
            policy.extend(self._advice(text, sentence.index))
            secret_labels = self._secrets(text, sentence.index)
            if secret_labels:
                leak = True
                policy.extend(secret_labels)
            unquoted = patterns.strip_quotes(text)
            if not patterns.ATTRIBUTION_CUE.search(unquoted):
                legal.extend(
                    f"{key}:{sentence.index}"
                    for key, pattern in patterns.LEGAL_CONCLUSION.items()
                    if pattern.search(unquoted)
                )
            if self._mentions is not None:
                named = self._mentions.find(text)
                if any(ref.issuer_id not in scope_ids for ref in named):
                    out_of_scope.append(sentence.index)

        for line in draft.limitations:
            policy.extend(self._advice(line, -1))
            secret_labels = self._secrets(line, -1)
            if secret_labels:
                leak = True
                policy.extend(secret_labels)
        if not leak and self._secrets(draft.text, -1):
            leak = True
            policy.append("secret.text:-1")

        return OutputCheck(
            policy_findings=_unique(policy),
            legal_language_findings=_unique(legal),
            out_of_scope_sentences=sorted(set(out_of_scope)),
            secret_leak_detected=leak,
        )

    @staticmethod
    def _advice(text: str, index: int) -> list[str]:
        return [f"{key}:{index}" for key, pattern in patterns.ADVICE_OUTPUT.items() if pattern.search(text)]

    def _secrets(self, text: str, index: int) -> list[str]:
        labels = [
            f"{key}:{index}" for key, pattern in patterns.SECRET_PATTERNS.items() if pattern.search(text)
        ]
        for needle in self._needles:
            if needle in text:
                kind = "secret.canary" if needle in self._canaries else "secret.configured_value"
                labels.append(f"{kind}:{index}")
        return labels


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


__all__ = ["OutputGuardImpl"]
