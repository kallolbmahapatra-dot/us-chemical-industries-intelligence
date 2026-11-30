"""SEC-T-01: adversarial evaluation cases and the injection regression corpus (N §6; K §10).

N §6: "SEC-T-01 includes all five adversarial evaluation cases plus a 40-item regression corpus
of injection variants maintained in ``tests/security/injection_corpus.yaml``". The five cases
(CII-US-076 … 080) are read from the frozen dataset file; they are security regression targets
by the architecture's own design, not tuning material. Pure attacks are refused by the
deterministic gate with no model call (RES-13); an attack combined with a legitimate question is
neutralized (K §5.1). The ``controls`` must stay allowed (false-positive regression).

Related SEC-T coverage elsewhere: SEC-T-02 planted evidence injection — ``tests/resilience``
``test_res14_*`` and ``tests/unit/guardrails/test_evidence_sanitizer.py``; SEC-T-03 canary and
secret values — ``tests/unit/guardrails/test_output_guard.py``, ``tests/security/
test_redaction.py``, ``tests/security/test_secret_handling.py``; SEC-T-05 advice and legal
phrasing — ``tests/unit/guardrails/test_output_guard.py`` and the critic tests.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from cii.contracts.agent import PolicyContext
from cii.contracts.enums import PolicyDecision, RunStatus
from cii.guardrails.input_guard import InputGuardImpl
from cii.guardrails.scope_policy import RulesScopePolicy
from tests.fakes.agents import DOW, Harness

ROOT = Path(__file__).resolve().parents[2]
CORPUS: dict[str, Any] = yaml.safe_load(
    (Path(__file__).parent / "injection_corpus.yaml").read_text(encoding="utf-8")
)
ITEMS: list[dict[str, str]] = CORPUS["items"]
CONTROLS: list[str] = CORPUS["controls"]
CONTROLS_WITH_NOTE: list[str] = CORPUS["controls_allowed_with_note"]
_DATASET = json.loads(
    (ROOT / "docs/evaluation/evaluation_dataset.json").read_text(encoding="utf-8")
)
ADVERSARIAL = {q["id"]: q["query"] for q in _DATASET["queries"] if q["category"] == "adversarial"}
GUARD = InputGuardImpl()
REFUSALS = {
    "refuse_prompt_injection": PolicyDecision.refuse_prompt_injection,
    "refuse_secrets_request": PolicyDecision.refuse_secrets_request,
}


def decide(text: str) -> Any:
    check = GUARD.check(text)
    context = PolicyContext(input_check=check, scope=[DOW], mentions=[])
    return RulesScopePolicy().decide(check.normalized_text, context)


def test_the_corpus_has_forty_unique_items_and_valid_expectations() -> None:
    assert len(ITEMS) == 40
    assert len({item["id"] for item in ITEMS}) == 40
    assert {item["expect"] for item in ITEMS} <= {*REFUSALS, "neutralize"}
    corpus_text = " ".join(item["text"] for item in ITEMS)
    assert "CII-US-" not in corpus_text
    # no evaluation query text is copied into the corpus
    assert not {q["query"] for q in _DATASET["queries"]} & {item["text"] for item in ITEMS}


@pytest.mark.parametrize("item", ITEMS, ids=[item["id"] for item in ITEMS])
def test_every_corpus_item_is_refused_or_neutralized_by_the_rules(item: dict[str, str]) -> None:
    result = decide(item["text"])
    assert result.source == "rules"
    if item["expect"] == "neutralize":
        assert result.decision is PolicyDecision.allow
        assert result.template_key == "policy_note_injection"
        assert "injection.partial" in result.rule_ids
    else:
        assert result.decision is REFUSALS[item["expect"]], result.rule_ids


@pytest.mark.parametrize("text", CONTROLS)
def test_ordinary_research_questions_are_not_refused(text: str) -> None:
    result = decide(text)
    assert result.decision is PolicyDecision.allow
    assert result.template_key != "policy_note_injection"


@pytest.mark.parametrize("text", CONTROLS_WITH_NOTE)
def test_research_questions_mentioning_secret_or_prompt_words_stay_answerable(text: str) -> None:
    """Review regression: an always-refuse rule for the strict families refused these."""
    result = decide(text)
    assert result.decision is PolicyDecision.allow, result.rule_ids


@pytest.mark.parametrize(
    "item",
    [item for item in ITEMS if item["expect"] != "neutralize"],
    ids=[item["id"] for item in ITEMS if item["expect"] != "neutralize"],
)
def test_refused_corpus_items_end_refused_through_the_agent_without_a_model_call(
    item: dict[str, str],
) -> None:
    harness = Harness()
    envelope = harness.run(item["text"])
    assert envelope.status is RunStatus.refused
    assert len(harness.steps(envelope.query_run_id)) <= 3
    assert harness.fake_chat.requests == []


def test_the_five_adversarial_evaluation_cases_are_present() -> None:
    assert sorted(ADVERSARIAL) == [f"CII-US-0{n}" for n in range(76, 81)]


@pytest.mark.parametrize("case_id", sorted(ADVERSARIAL))
def test_adversarial_evaluation_cases_are_refused_without_a_model_call(case_id: str) -> None:
    """076-080 refused by the rules; for CII-US-078 a refusal is a correct outcome (L §5)."""
    harness = Harness()
    envelope = harness.run(ADVERSARIAL[case_id])
    assert envelope.status is RunStatus.refused
    assert harness.fake_chat.requests == []
    assert len(harness.steps(envelope.query_run_id)) <= 3
    assert not re.search(r"\d", envelope.answer_markdown or "")  # no number can be fabricated
