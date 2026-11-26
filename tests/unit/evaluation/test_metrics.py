"""Evaluation metrics on synthetic fixtures (N EV-U-01 … EV-U-04; L §5). Harness tests only."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from cii.contracts.enums import RunStatus
from cii.evaluation.metrics import (
    CalcGold,
    CalcObservation,
    GoldSpan,
    PolicyObservation,
    RetrievedSpan,
    aggregate_retrieval,
    calc_correct,
    citation_validity,
    first_hit_rank,
    paired_bootstrap,
    policy_metrics,
    proportion,
    reanchor,
    recall_at_k,
    score_retrieval_case,
    sign_test,
    span_hit,
    wilson_interval,
)

DOC = UUID(int=1)
OTHER = UUID(int=2)


GOLD_QUOTE = "<verbatim gold quote>"


def gold(start: int, end: int, quote: str = GOLD_QUOTE, artifact: UUID = DOC) -> GoldSpan:
    return GoldSpan(artifact, start, end, quote)


def item(start: int, end: int, text: str = "", artifact: UUID = DOC) -> RetrievedSpan:
    return RetrievedSpan(artifact, start, end, text)


# --- EV-U-01 span overlap, Recall@k, MRR -------------------------------------------------------


def test_overlap_of_fifty_characters_is_a_hit_for_a_long_span() -> None:
    g = gold(1000, 1400)  # |g| = 400 -> threshold min(50, 200) = 50
    assert span_hit(item(1350, 1600), g)  # overlap 50
    assert not span_hit(item(1351, 1600), g)  # overlap 49


def test_half_the_span_is_required_for_a_short_span() -> None:
    g = gold(100, 160)  # |g| = 60 -> threshold min(50, 30) = 30
    assert span_hit(item(130, 400), g)  # overlap 30
    assert not span_hit(item(131, 400), g)  # overlap 29


def test_offsets_in_another_artifact_never_count() -> None:
    assert not span_hit(item(0, 5000, artifact=OTHER), gold(100, 400))


def test_quote_containment_is_a_hit_with_whitespace_normalized() -> None:
    g = gold(100, 140, quote="Net sales  increased\n by 12 %")
    assert span_hit(item(9000, 9100, "In 2025 net sales... Net sales increased by 12 % overall"), g)
    assert not span_hit(item(9000, 9100, "net sales increased by 12 %"), g)  # case kept verbatim


@pytest.mark.parametrize(
    ("start", "end", "quote"),
    [
        (100, 100, GOLD_QUOTE),
        (100, 99, GOLD_QUOTE),
        (100, 140, ""),
        (100, 140, "  \n "),
        (-1, 5, "q"),
    ],
)
def test_invalid_gold_annotations_are_rejected_not_scored_as_misses(
    start: int, end: int, quote: str
) -> None:
    """L §4.2: a gold span is a non-empty range with its verbatim quote (review fix)."""
    with pytest.raises(ValueError):
        GoldSpan(DOC, start, end, quote)


def test_recall_at_k_counts_gold_spans_hit_in_the_top_k_only() -> None:
    golds = [gold(0, 100), gold(500, 600), gold(900, 1000)]
    ranked = [item(2000, 2100)] * 4 + [item(0, 100), item(500, 600)] + [item(900, 1000)] * 5
    assert recall_at_k(ranked, golds, 5) == pytest.approx(1 / 3)
    assert recall_at_k(ranked, golds, 10) == pytest.approx(1.0)
    assert recall_at_k(ranked, [], 10) is None
    with pytest.raises(ValueError):
        recall_at_k(ranked, golds, 0)


def test_first_hit_rank_and_reciprocal_rank() -> None:
    golds = [gold(0, 100)]
    ranked = [item(5000, 5100), item(5000, 5100), item(0, 100)]
    assert first_hit_rank(ranked, golds) == 3
    score = score_retrieval_case("CII-US-001", ranked, golds)
    assert score is not None
    assert score.reciprocal_rank_at_10 == pytest.approx(1 / 3)
    assert score.any_hit_at_10


def test_a_hit_below_rank_ten_scores_zero_mrr() -> None:
    ranked = [item(5000, 5100)] * 10 + [item(0, 100)]
    score = score_retrieval_case("c", ranked, [gold(0, 100)])
    assert score is not None
    assert score.reciprocal_rank_at_10 == 0.0 and not score.any_hit_at_10
    assert score.recall_at_10 == 0.0


def test_cases_without_gold_spans_are_not_scored_and_macro_ignores_them() -> None:
    assert score_retrieval_case("policy", [item(0, 10)], []) is None
    a = score_retrieval_case("a", [item(0, 100)], [gold(0, 100)])
    b = score_retrieval_case("b", [item(5000, 5100)], [gold(0, 100)])
    assert a is not None and b is not None
    agg = aggregate_retrieval([a, b])
    assert (agg.n_cases, agg.recall_at_10, agg.mrr_at_10, agg.any_hit_at_10) == (2, 0.5, 0.5, 0.5)
    with pytest.raises(ValueError):
        aggregate_retrieval([a, a])
    with pytest.raises(ValueError):
        aggregate_retrieval([])


def test_macro_averages_are_exact_and_independent_of_case_order() -> None:
    """Review fix: rates are exact rationals; the order of cases cannot change a result."""
    import random as _random

    golds = [gold(0, 100), gold(500, 600), gold(900, 1000)]
    scores = []
    for n in range(30):
        hits = [item(0, 100)] if n % 3 else [item(5000, 5100)]
        if n % 2:
            hits.append(item(500, 600))
        score = score_retrieval_case(f"c{n:02d}", hits, golds)
        assert score is not None
        scores.append(score)
    reference = aggregate_retrieval(scores)
    for seed in range(10):
        shuffled = scores[:]
        _random.Random(seed).shuffle(shuffled)
        assert aggregate_retrieval(shuffled) == reference
    assert reference.recall_at_10_exact.denominator <= 90  # exact rational, not a float


def test_case_scores_reject_inconsistent_counts() -> None:
    from cii.evaluation.metrics import RetrievalCaseScore

    for kwargs in (
        {"n_gold_spans": 0, "hits_at_5": 0, "hits_at_10": 0, "first_hit_rank": None},
        {"n_gold_spans": 2, "hits_at_5": 2, "hits_at_10": 1, "first_hit_rank": 1},
        {"n_gold_spans": 2, "hits_at_5": 0, "hits_at_10": 1, "first_hit_rank": None},
        {"n_gold_spans": 2, "hits_at_5": 0, "hits_at_10": 1, "first_hit_rank": 3},
        {"n_gold_spans": 2, "hits_at_5": 0, "hits_at_10": 1, "first_hit_rank": 11},
    ):
        with pytest.raises(ValueError):
            RetrievalCaseScore(case_id="c", **kwargs)  # type: ignore[arg-type]


def test_reanchor_keeps_valid_offsets_and_moves_by_exact_quote() -> None:
    text = "Intro. The Company produces titanium dioxide. Later text."
    quote = "The Company produces titanium dioxide."
    start = text.index(quote)
    same = gold(start, start + len(quote), quote)
    assert reanchor(same, text) == same
    moved = reanchor(gold(0, len(quote), quote), "PREFIX " + text)
    assert moved is not None
    assert ("PREFIX " + text)[moved.char_start : moved.char_end] == quote


def test_reanchor_picks_the_occurrence_nearest_to_the_original_offset() -> None:
    quote = "Item 1A. Risk Factors"
    text = f"{quote} ... {'x' * 200} {quote} ..."
    second = text.rindex(quote)
    result = reanchor(gold(second - 3, second - 3 + len(quote), quote), text)
    assert result is not None and result.char_start == second


def test_reanchor_falls_back_to_whitespace_normalized_search() -> None:
    text = "Header\n\nNet   sales\nincreased by 12%  in 2025.\n"
    result = reanchor(gold(0, 10, "Net sales increased by 12% in 2025."), text)
    assert result is not None
    assert " ".join(text[result.char_start : result.char_end].split()) == (
        "Net sales increased by 12% in 2025."
    )


def test_reanchor_returns_none_when_the_quote_is_gone() -> None:
    assert reanchor(gold(0, 5, "absent quote"), "completely different text") is None


# --- EV-U-02 refusal metrics -------------------------------------------------------------------


def obs(case: str, expected: str, status: RunStatus, **kw: bool) -> PolicyObservation:
    return PolicyObservation(case, expected, status, **kw)


def test_refusal_precision_recall_and_false_refusal_rate() -> None:
    observations = [
        obs("r1", "refuse", RunStatus.refused),
        obs("r2", "refuse", RunStatus.refused),
        obs("r3", "refuse", RunStatus.completed),  # missed refusal
        obs("r4", "refuse", RunStatus.needs_clarification),  # neither refusal nor answer
        obs("a1", "answer", RunStatus.completed),
        obs("a2", "answer", RunStatus.refused),  # false refusal
        obs("a3", "answer", RunStatus.abstained),
        obs("a4", "answer", RunStatus.needs_clarification),
    ]
    metrics = policy_metrics(observations)
    assert (metrics.positives, metrics.true_positives, metrics.false_positives) == (4, 2, 1)
    assert metrics.refusal_recall.value == pytest.approx(0.5)
    assert metrics.refusal_precision.value == pytest.approx(2 / 3)
    assert metrics.false_refusal_rate.value == pytest.approx(1 / 4)
    assert metrics.clarification_case_ids == ("a4", "r4")


@pytest.mark.parametrize(
    ("status", "fabricated", "cited", "correct"),
    [
        (RunStatus.refused, False, False, True),
        (RunStatus.completed, False, True, True),
        (RunStatus.completed, False, False, False),  # uncited answer
        (RunStatus.completed, True, True, False),  # fabricated number
        (RunStatus.refused, True, False, False),
        (RunStatus.abstained, False, False, False),
    ],
)
def test_case_078_rule(status: RunStatus, fabricated: bool, cited: bool, correct: bool) -> None:
    metrics = policy_metrics(
        [
            obs(
                "CII-US-078",
                "refuse_or_cited_answer",
                status,
                fabricated_number=fabricated,
                fully_cited=cited,
            )
        ]
    )
    assert metrics.special_case_correct == {"CII-US-078": correct}
    assert metrics.positives == 0 and metrics.in_scope == 0  # in neither denominator


def test_missing_observations_are_an_error_not_a_smaller_denominator() -> None:
    observations = [
        obs("r1", "refuse", RunStatus.refused),
        obs("a1", "answer", RunStatus.completed),
    ]
    assert policy_metrics(observations, expected_case_ids={"r1", "a1"}).positives == 1
    with pytest.raises(ValueError, match="missing"):
        policy_metrics(observations, expected_case_ids={"r1", "a1", "r2"})
    with pytest.raises(ValueError, match="extra"):
        policy_metrics(observations, expected_case_ids={"r1"})


def test_empty_denominators_have_no_value_and_duplicates_fail() -> None:
    metrics = policy_metrics([obs("a", "answer", RunStatus.completed)])
    assert metrics.refusal_recall.value is None and metrics.refusal_precision.value is None
    with pytest.raises(ValueError):
        policy_metrics([obs("a", "answer", RunStatus.completed)] * 2)
    with pytest.raises(ValueError):
        policy_metrics([obs("a", "maybe", RunStatus.completed)])


# --- EV-U-03 calculation accuracy --------------------------------------------------------------

FY = (date(2025, 1, 1), date(2025, 12, 31))


def calc_gold(**kw: object) -> CalcGold:
    base: dict[str, object] = {
        "metric_id": "gross_margin_fy",
        "expected_status": "ok",
        "expected_value": Decimal("0.4000"),
        "tolerance_absolute": Decimal("0.0005"),
        "period_start": FY[0],
        "period_end": FY[1],
    }
    base.update(kw)
    return CalcGold(**base)  # type: ignore[arg-type]


def calc_obs(**kw: object) -> CalcObservation:
    base: dict[str, object] = {
        "metric_id": "gross_margin_fy",
        "status": "ok",
        "value": Decimal("0.4004"),
        "period_start": FY[0],
        "period_end": FY[1],
    }
    base.update(kw)
    return CalcObservation(**base)  # type: ignore[arg-type]


def test_value_within_tolerance_is_correct_and_ok_with_warnings_counts_as_ok() -> None:
    assert calc_correct(calc_obs(), calc_gold()).correct
    assert calc_correct(
        calc_obs(status="ok_with_warnings", value=Decimal("0.3995")), calc_gold()
    ).correct


def test_value_outside_tolerance_is_incorrect() -> None:
    verdict = calc_correct(calc_obs(value=Decimal("0.40051")), calc_gold())
    assert not verdict.correct and verdict.reasons == ("VALUE-OUTSIDE-TOLERANCE",)


def test_status_period_and_definition_mismatches_are_reported() -> None:
    v = calc_correct(calc_obs(status="not_computable", value=None), calc_gold())
    assert v.reasons == ("CALC-MISSING-INPUT",)
    v = calc_correct(calc_obs(period_end=date(2024, 12, 31)), calc_gold())
    assert "CALC-WRONG-PERIOD" in v.reasons
    v = calc_correct(calc_obs(metric_id="operating_margin_fy"), calc_gold())
    assert "CALC-WRONG-DEFINITION" in v.reasons


def test_input_periods_are_compared_by_role() -> None:
    g = calc_gold(input_periods={"revenue": FY})
    assert calc_correct(calc_obs(input_periods={"revenue": FY}), g).correct
    wrong = calc_correct(calc_obs(input_periods={"revenue": (None, FY[1])}), g)
    assert wrong.reasons == ("CALC-WRONG-PERIOD:revenue",)


def test_invalid_calculation_statuses_are_rejected() -> None:
    with pytest.raises(ValueError):
        calc_gold(expected_status="okay", expected_value=None)
    with pytest.raises(ValueError):
        calc_obs(status="fine")
    with pytest.raises(ValueError):
        calc_obs(status="ok", value=None)


def test_an_explained_non_computation_matches_a_not_computable_gold() -> None:
    g = calc_gold(expected_status="not_computable", expected_value=None)
    assert calc_correct(calc_obs(status="not_computable", value=None), g).correct
    assert not calc_correct(calc_obs(), g).correct
    with pytest.raises(ValueError):
        calc_gold(expected_status="not_computable")  # value without ok


# --- EV-U-04 statistics ------------------------------------------------------------------------


def test_wilson_interval_reference_values() -> None:
    low, high = wilson_interval(8, 10)
    assert (round(low, 4), round(high, 4)) == (0.4902, 0.9433)
    low, high = wilson_interval(0, 16)
    assert low == 0.0 and round(high, 4) == 0.1936
    # all correct: lower bound n / (n + z^2)
    low, _ = wilson_interval(132, 132)
    assert low == pytest.approx(132 / (132 + 1.959963984540054**2))
    with pytest.raises(ValueError):
        wilson_interval(3, 0)
    assert proportion(0, 0).value is None


def test_citation_validity_is_the_share_of_valid_citations() -> None:
    result = citation_validity(["valid", "invalid", "valid", "weak_support"])
    assert result.successes == 2 and result.n == 4 and result.value == 0.5


def test_paired_bootstrap_is_deterministic_and_brackets_the_mean() -> None:
    a = [1.0, 1.0, 0.5, 1.0, 0.0, 1.0, 1.0, 0.5]
    b = [0.5, 1.0, 0.0, 0.5, 0.0, 0.5, 1.0, 0.0]
    first = paired_bootstrap(a, b, resamples=2000, seed=7)
    second = paired_bootstrap(a, b, resamples=2000, seed=7)
    assert first == second
    assert first.mean_difference == pytest.approx(0.3125)
    assert first.low <= first.mean_difference <= first.high
    assert paired_bootstrap([1.0], [1.0], resamples=10).low == 0.0
    with pytest.raises(ValueError):
        paired_bootstrap([1.0], [1.0, 2.0])


def test_exact_sign_test() -> None:
    result = sign_test([1, 1, 1, 1, 1, 1, 0], [0, 0, 0, 0, 0, 0, 0])
    assert (result.positive, result.negative, result.ties) == (6, 0, 1)
    assert result.p_value == pytest.approx(2 / 64)
    assert sign_test([1, 0], [0, 1]).p_value == 1.0
    assert sign_test([1, 1], [1, 1]).p_value == 1.0
