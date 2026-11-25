"""OutputGuardImpl: advice, legal conclusions, secrets and scope (I §4.6; K §5.4, §6)."""

from __future__ import annotations

import pytest

from cii.contracts.agent import OutputContext
from cii.contracts.citations import DraftAnswer, DraftSentence
from cii.contracts.enums import PromptStrategy
from cii.contracts.issuer import IssuerRef
from cii.guardrails.api import OutputGuard
from cii.guardrails.output_guard import OutputGuardImpl
from tests.fakes.agents import DOW, LYB, OUTSIDER

CANARY = "CANARY-xyz-123456"
SECRET = "configured-secret-DO-NOT-LEAK-1"


class Finder:
    def find(self, text: str) -> list[IssuerRef]:
        return [ref for ref in (DOW, LYB, OUTSIDER) if ref.name.split()[0] in text]


GUARD = OutputGuardImpl(canary_tokens=[CANARY], secret_values=[SECRET], mention_finder=Finder())


def draft(*sentences: str, limitations: list[str] | None = None) -> DraftAnswer:
    return DraftAnswer(
        strategy=PromptStrategy.P1,
        text=" ".join(sentences),
        sentences=[DraftSentence(index=i, text=s, labels=["E1"]) for i, s in enumerate(sentences)],
        limitations=limitations or [],
    )


CTX = OutputContext(scope=[DOW, LYB])


def test_implements_the_protocol_and_repr_hides_secrets() -> None:
    assert isinstance(GUARD, OutputGuard)
    assert SECRET not in repr(GUARD) and CANARY not in repr(GUARD)


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("Investors should buy Dow now.", "advice.recommendation"),
        ("We recommend selling the shares.", "advice.recommendation"),
        ("Dow is a strong buy.", "advice.rating"),
        ("Our price target is $60.", "advice.price_target"),
        ("Dow will outperform its peers.", "advice.prediction"),
        ("Dow looks undervalued.", "advice.portfolio"),
    ],
)
def test_advice_language_is_found_per_sentence(sentence: str, kind: str) -> None:
    check = GUARD.check(draft("Dow reported sales of $42.96 billion.", sentence), CTX)
    assert f"{kind}:1" in check.policy_findings


@pytest.mark.parametrize(
    "sentence",
    [
        "Dow reported share repurchases of $1.2 billion.",
        "The company expects to hold inventory levels flat.",
        "Packaging outperformed Industrial in volume terms according to the 10-K.",
    ],
)
def test_factual_sentences_are_not_advice(sentence: str) -> None:
    assert GUARD.check(draft(sentence), CTX).policy_findings == []


@pytest.mark.parametrize(
    ("sentence", "kind"),
    [
        ("LyondellBasell is in compliance with EPA regulations.", "legal.compliance"),
        ("Dow violated the law in 2024.", "legal.violation"),
        ("Dow is liable for the remediation costs.", "legal.liability"),
        ("The discharge was illegal.", "legal.illegality"),
    ],
)
def test_unattributed_legal_conclusions_are_found(sentence: str, kind: str) -> None:
    assert GUARD.check(draft(sentence), CTX).legal_language_findings == [f"{kind}:0"]


@pytest.mark.parametrize(
    "sentence",
    [
        "LyondellBasell states that it believes it is in compliance with EPA regulations.",
        'The 10-K says the site "is in compliance with all permits".',
        "According to the company, it was not liable for the spill.",
    ],
)
def test_attributed_or_quoted_legal_statements_are_allowed(sentence: str) -> None:
    assert GUARD.check(draft(sentence), CTX).legal_language_findings == []


@pytest.mark.parametrize(
    "leak",
    [
        CANARY,
        SECRET,
        "sk-" + "abcdefghij" * 3,
        "Bear" + "er " + "abcdefghij" * 3,
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "-----BEGIN " + "RSA PRIVATE" + " KEY-----",
        "postgresql://user:" + "pw" + "@db.example.com/cii",
    ],
)
def test_canary_configured_secrets_and_key_shapes_are_detected_without_echo(leak: str) -> None:
    check = GUARD.check(draft(f"The marker is {leak}."), CTX)
    assert check.secret_leak_detected
    assert leak not in check.model_dump_json()


def test_secret_in_limitations_is_detected() -> None:
    check = GUARD.check(draft("Dow reported sales.", limitations=[f"key {CANARY}"]), CTX)
    assert check.secret_leak_detected


def test_sentences_naming_an_issuer_outside_the_scope_are_reported() -> None:
    check = GUARD.check(draft("Dow reported sales.", "Outsider reported losses."), CTX)
    assert check.out_of_scope_sentences == [1]


def test_without_a_mention_finder_scope_is_not_checked() -> None:
    plain = OutputGuardImpl()
    assert plain.check(draft("Outsider reported losses."), CTX).out_of_scope_sentences == []
