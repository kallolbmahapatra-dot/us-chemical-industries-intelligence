"""ADR-0017 D-04: user-selected first (in selection order), then most recent qualifying filing date, then CIK ascending;
at most 12 research-ready issuers."""

from __future__ import annotations

from datetime import date

import pytest

from api_contract.models import IssuerSummary
from app.api.mock import data
from app.domain.ordering import (
    DEFAULT_CAP,
    apply_selection,
    not_selectable_reason,
    order_by_recency,
    plan_research_context,
    toggle,
)


def _issuer(cik: str, qualifying: date | None, *, ready: bool = True) -> IssuerSummary:
    base = next(i for i in data.all_issuer_summaries() if i.research_ready)
    return base.model_copy(update={"cik": cik, "research_ready": ready, "latest_qualifying_filing_date": qualifying})


def _pool(n: int = 15) -> list[IssuerSummary]:
    # CIK 0000000001.. with strictly decreasing filing dates, so recency order == CIK order
    return [_issuer(f"{i:010d}", date.fromordinal(date(2026, 11, 20).toordinal() - i)) for i in range(1, n + 1)]


def test_recency_then_cik_ascending_on_ties():
    same = date(2026, 11, 1)
    a, b, c = _issuer("0000000003", same), _issuer("0000000001", same), _issuer("0000000002", date(2026, 11, 2))
    assert [i.cik for i in order_by_recency([a, b, c])] == ["0000000002", "0000000001", "0000000003"]


def test_undated_issuers_sort_after_dated_ones():
    dated, undated = _issuer("0000000009", date(2020, 1, 1)), _issuer("0000000001", None)
    assert [i.cik for i in order_by_recency([undated, dated])] == ["0000000009", "0000000001"]


def test_user_selected_first_in_selection_order_then_recency_fill_to_cap():
    pool = _pool(15)
    selected = ["0000000014", "0000000003"]  # an old issuer first, then a newer one: order must be kept
    plan = plan_research_context(selected, pool, scope="industry", cap=12)
    assert plan.effective[:2] == ("0000000014", "0000000003")
    assert len(plan.effective) == 12
    # fill: remaining ordered by recency (newest = lowest CIK here), skipping the selected ones
    assert plan.added_by_recency == tuple(f"{i:010d}" for i in (1, 2, 4, 5, 6, 7, 8, 9, 10, 11))
    assert plan.user_selected == ("0000000014", "0000000003")


def test_selected_scope_adds_nothing():
    plan = plan_research_context(["0000000005"], _pool(), scope="selected")
    assert plan.effective == ("0000000005",) and plan.added_by_recency == ()


def test_industry_scope_without_selection_uses_most_recent_twelve():
    plan = plan_research_context([], _pool(15), scope="industry", cap=12)
    assert plan.effective == tuple(f"{i:010d}" for i in range(1, 13))


def test_cap_is_twelve_by_default():
    assert DEFAULT_CAP == 12
    plan = plan_research_context([], _pool(20), scope="industry")
    assert len(plan.effective) == 12


def test_over_cap_selection_keeps_first_twelve_in_order():
    pool = _pool(15)
    sel = [i.cik for i in reversed(pool)]  # 15 selected, oldest first
    plan = plan_research_context(sel, pool, scope="selected", cap=12)
    assert plan.effective == tuple(sel[:12]) and plan.over_cap == tuple(sel[12:])


def test_selected_but_not_ready_is_left_out_and_reported():
    pool = _pool(3) + [_issuer("0000000099", date(2026, 1, 1), ready=False)]
    plan = plan_research_context(["0000000099", "0000000001"], pool, scope="selected")
    assert plan.effective == ("0000000001",) and plan.not_research_ready == ("0000000099",)


def test_unknown_selected_cik_is_reported_not_ready():
    plan = plan_research_context(["0000000777"], _pool(2), scope="selected")
    assert plan.is_empty and plan.not_research_ready == ("0000000777",)


def test_duplicates_in_selection_are_ignored():
    plan = plan_research_context(["0000000002", "0000000002"], _pool(3), scope="selected")
    assert plan.effective == ("0000000002",)


def test_fixture_catalogue_has_more_than_twelve_ready_issuers():
    ready = [i for i in data.all_issuer_summaries() if i.research_ready]
    assert len(ready) > 12  # the cap and ordering are therefore exercised by the demo data
    plan = plan_research_context([], ready, scope="industry")
    dates = [next(i for i in ready if i.cik == c).latest_qualifying_filing_date for c in plan.effective]
    assert dates == sorted(dates, reverse=True)


def test_toggle_appends_removes_and_enforces_cap():
    sel, msg = toggle([], "0000000001")
    assert sel == ["0000000001"] and msg is None
    sel, _ = toggle(sel, "0000000002")
    sel, _ = toggle(sel, "0000000001")
    assert sel == ["0000000002"]
    full = [f"{i:010d}" for i in range(12)]
    same, msg = toggle(full, "0000000999", cap=12)
    assert same == full and "at most 12" in msg


def test_apply_selection_preserves_order_and_cap():
    assert apply_selection(["b", "a"], ["a", "b", "c"], cap=12) == ["b", "a", "c"]
    assert apply_selection(["a", "b", "c"], ["c", "a"], cap=12) == ["a", "c"]
    assert apply_selection([], [str(i) for i in range(20)], cap=12) == [str(i) for i in range(12)]


@pytest.mark.parametrize(("idx", "expected"), [(1, None), (25, "tier C"), (27, "review")])
def test_not_selectable_reason(idx, expected):
    issuer = next(i for i in data.all_issuer_summaries() if i.cik == data.SEEDS[idx - 1].cik)
    reason = not_selectable_reason(issuer)
    assert (reason is None) if expected is None else (expected in reason)
