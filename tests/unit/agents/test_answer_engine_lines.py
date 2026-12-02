"""``states_calc_value``: whether a model sentence already states an engine result (live 2026-12-02).

Every live answer stated each figure twice: the model's sentence ("Dow Inc.'s latest annual revenue was
USD 39,968.0 million for FY2025.") and then the engine's line for the same result. The engine line is
now left out when a kept sentence citing the result states its value, at the precision written.
"""

from __future__ import annotations

import pytest

from cii.agents.answer import states_calc_value
from cii.contracts.enums import CalcStatus, ErrorCode
from tests.fakes.agents import DOW, calculation


def _usd(value: str) -> object:
    return calculation(DOW, "revenue_fy", value=value, display=None).model_copy(update={"unit": "USD"})


@pytest.mark.parametrize(
    "text",
    [
        "Dow Inc.'s latest annual revenue was USD 39,968.0 million for FY2025.",
        "Revenue was $39,968 million in fiscal 2025.",
        "Revenue was $40.0 billion.",
        "Revenue was $39.97 billion.",
        "Revenue was USD 39,968,000,000.",
    ],
)
def test_an_amount_is_recognised_in_units_millions_or_billions(text: str) -> None:
    assert states_calc_value(text, _usd("39968000000"))


@pytest.mark.parametrize(
    "text",
    [
        "Revenue fell in fiscal 2025.",  # no figure
        "Revenue was USD 42,964.0 million in FY2024.",  # another figure
        "Revenue was $39.9 billion.",  # wrong at the precision written
        "Dow filed its 10-K for 2025 on 2026-02-03.",  # years and dates are not figures
    ],
)
def test_other_numbers_are_not_the_value(text: str) -> None:
    assert not states_calc_value(text, _usd("39968000000"))


def test_a_ratio_is_recognised_as_a_percent_or_a_multiple_sign_ignored() -> None:
    margin = calculation(DOW, "pretax_margin_fy", value="-0.0628", display="-6.3%")
    assert states_calc_value("Dow's pre-tax margin was -6.3% in FY2025.", margin)
    assert states_calc_value("a pre-tax loss of 6.28% of sales", margin)
    assert not states_calc_value("a margin of 6.2%", margin)
    leverage = calculation(DOW, "debt_to_equity_v1", value="0.5759", display="0.58x")
    assert states_calc_value("Debt-to-equity was 0.58x.", leverage)
    assert states_calc_value("Debt-to-equity was 0.6x.", leverage)  # 0.5759 at the one decimal written
    assert not states_calc_value("Debt-to-equity was 0.7x.", leverage)
    tiny = calculation(DOW, "debt_to_equity_v1", value="0.0043", display="0.00x")  # DuPont FY2025, live
    assert states_calc_value("The debt-to-equity ratio for fiscal 2025 was 0.00x.", tiny)
    assert not states_calc_value("It has 0 plants in Asia.", tiny)


def test_a_result_without_a_value_is_never_stated() -> None:
    missing = calculation(
        DOW, "operating_margin_fy", value=None, display=None, status=CalcStatus.not_computable,
        reasons=[ErrorCode.CALC_MISSING_INPUT],
    )
    assert not states_calc_value("Operating margin was 12.0%.", missing)
