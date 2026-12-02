"""Draft splitting, labels and P2 rendering (I §4.5; H §8.1)."""

from __future__ import annotations

import pytest

from cii.agents.drafts import P2FormatError, make_draft, rebuild_text, render_p2, split_draft
from cii.contracts.enums import PromptStrategy


def test_sentences_labels_and_parts_are_extracted() -> None:
    text = (
        "## Answer\n"
        "Dow Inc. reported net sales of $42.96 billion for fiscal 2025 [E1]. "
        "The U.S. Environmental Protection Agency issued rules [E2][E3].\n"
        "- Gross margin was 10.9% in FY2025. [E4]\n"
        "Interpretation: Margins are under pressure [E1, E4].\n"
        "Limitations: No 2026 report is indexed."
    )
    split = split_draft(text, lambda label: label == "E4")
    assert [(s.text, s.labels) for s in split.sentences] == [
        ("Dow Inc. reported net sales of $42.96 billion for fiscal 2025.", ["E1"]),
        ("The U.S. Environmental Protection Agency issued rules.", ["E2", "E3"]),
        ("Gross margin was 10.9% in FY2025.", ["E4"]),
        ("Margins are under pressure.", ["E1", "E4"]),
    ]
    assert [split.parts[s.index] for s in split.sentences] == [
        "facts", "facts", "calculations", "interpretation",
    ]
    assert split.limitations == ["No 2026 report is indexed."]


@pytest.mark.parametrize(("raw", "labels"), [("A [E]", ["E"]), ("B [e3]", ["e3"]), ("C [E1; E2]", ["E1", "E2"])])
def test_malformed_labels_are_kept_as_written(raw: str, labels: list[str]) -> None:
    assert split_draft(raw).sentences[0].labels == labels


def test_label_digits_never_remain_in_the_sentence_text() -> None:
    sentence = split_draft("Sales rose [E12].").sentences[0]
    assert sentence.text == "Sales rose." and "12" not in sentence.text


def test_rebuild_text_round_trips_kept_sentences() -> None:
    draft, parts = make_draft(PromptStrategy.P1, "A rose [E1]. B fell [E2].\nInterpretation: C [E1].")
    assert rebuild_text(draft.sentences, parts) == "A rose [E1]. B fell [E2].\nInterpretation: C [E1]."


def test_p2_json_is_rendered_into_markdown_with_labels() -> None:
    text = render_p2(
        {
            "summary": "Dow grew [E1].",
            "claims": [{"text": "Sales rose", "evidence": ["E1"]}, {"text": "Interpretation: costs fell", "evidence": ["E2"]}],
            "limitations": ["none"],
        }
    )
    assert text == "Dow grew [E1].\n- Sales rose [E1].\nInterpretation: costs fell [E2].\nLimitations: none"


@pytest.mark.parametrize(
    "obj",
    [{"summary": 1, "claims": []}, {"summary": "s", "claims": [{"text": ""}]}, {"summary": "s", "claims": [], "extra": 1}, {"summary": "s", "claims": [{"text": "t", "evidence": [1]}]}],
)
def test_p2_shape_errors_are_rejected(obj: dict[str, object]) -> None:
    with pytest.raises(P2FormatError):
        render_p2(obj)


def test_a_part_marker_inside_a_line_needs_its_colon() -> None:
    """Live 2026-12-02: "... [E6]. Limitations: Key financial ratios like debt-to-equity are missing." on one
    line was shown as an unverified statement; "Limitations in supply ..." is a sentence, not a marker."""
    from cii.agents.drafts import split_draft

    split = split_draft(
        "Limitations in supply could hurt Dow [E1]. Dow reported growth [E2]. Limitations: Ratios are missing.\n"
        "**Interpretation**\nDemand looks soft."
    )
    assert [(s.text, split.parts[s.index]) for s in split.sentences] == [
        ("Limitations in supply could hurt Dow.", "facts"),
        ("Dow reported growth.", "facts"),
        ("Demand looks soft.", "interpretation"),
    ]
    assert split.limitations == ["Ratios are missing."]


def test_remarks_about_the_prompt_are_recognised_and_lead_ins_removed() -> None:
    from cii.agents.drafts import is_meta_language, without_meta_lead_in

    for text in (
        "The period for the figure cited as is FY2025.",
        "No filing evidence was provided to verify the accuracy of the calculation table data.",
        "The evidence provided does not include any data regarding Apple's revenue in fiscal 2025.",
        "The cash conversion ratio is marked as not meaningful, and the reason is not provided in the evidence.",
    ):
        assert is_meta_language(text), text
    for text in (
        "Dow reported net sales of USD 39,968.0 million for FY2025.",
        "The data provided by Dow shows lower volumes.",
        "According to the evidence provided, Dow faces cybersecurity risks.",
    ):
        assert not is_meta_language(text), text
    assert without_meta_lead_in("Based on the data provided, dow reported growth.") == "Dow reported growth."


def test_a_limitations_line_is_read_sentence_by_sentence_and_switches_back_at_its_marker() -> None:
    """Live 2026-12-02 (Scenario 3): one "Limitations:" line held a limitation, an assessment and an inline
    "Interpretation: ..." part; it was shown whole as one limitation (missing evidence)."""
    split = split_draft(
        "LyondellBasell's current ratio was 1.77x [E5].\n"
        "Limitations: The debt-to-equity ratio could not be calculated due to missing data. The financial health "
        "of LyondellBasell is affected by its negative margins. Interpretation: Despite the negative margins, the "
        "company's liquidity suggests a stable condition."
    )
    assert split.limitations == [
        "The debt-to-equity ratio could not be calculated due to missing data.",
        "The financial health of LyondellBasell is affected by its negative margins.",
    ]
    assert [(s.text, split.parts[s.index]) for s in split.sentences][-1] == (
        "Despite the negative margins, the company's liquidity suggests a stable condition.",
        "interpretation",
    )


def test_the_evidence_as_a_subject_is_prompt_talk_and_its_lead_in_is_removed() -> None:
    """Live 2026-12-02: "The evidence does not provide specific financial metrics ..." (Scenario 4) and
    "The SEC filing evidence shows that Dow Inc. reported ..." (Scenario 5 turn 5)."""
    from cii.agents.drafts import is_meta_language, without_meta_lead_in

    assert is_meta_language("The evidence does not provide specific financial metrics or quantitative analysis.")
    assert is_meta_language("The retrieved evidence lacks segment data.")
    assert is_meta_language("No additional evidence was provided to support further analysis.")  # live, ten turns
    assert is_meta_language("Tesla's revenue data is not provided in the available evidence.")  # live, Run C
    assert not is_meta_language("The data was provided by Dow's segment reporting.")
    assert is_meta_language("The reporting period for this figure is FY2025.")  # live, Scenario 5 turn 1
    assert not is_meta_language("The fiscal year for the company ends on September 30.")
    assert is_meta_language("The reporting period for this revenue is FY2025.")  # live, Run B
    assert is_meta_language("The reporting period for Dow's revenue is fiscal year 2025.")
    assert not is_meta_language("The fiscal year of Air Products is the twelve months ending September 30.")
    assert without_meta_lead_in("The SEC filing evidence shows that Dow Inc. reported a pre-tax loss.") == (
        "Dow Inc. reported a pre-tax loss."
    )
    assert not is_meta_language("The SEC filing evidence shows that Dow Inc. reported a pre-tax loss.")
    assert not is_meta_language("Evidence of impairment led Dow to record a charge.")
