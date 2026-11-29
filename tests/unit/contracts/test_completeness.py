"""Filing index completeness: a filing with missing chunks is never reported as fully indexed."""

from __future__ import annotations

import pytest

from cii.contracts.completeness import IndexCompleteness, completeness_of


@pytest.mark.parametrize(
    ("total", "entries", "state"),
    [
        (3, [("upserted", None)] * 3, "complete"),
        (3, [("upserted", None), ("upserted", None), ("failed", "over_limit_no_safe_split")], "partial"),
        (3, [("upserted", None), ("pending", None), ("failed", "embedding_failed")], "in_progress"),
        (2, [("failed", "embedding_failed"), ("failed", "over_limit_table_row")], "failed"),
        (2, [], "not_started"),
        (0, [], "not_started"),
        (3, [("upserted", None), ("upserted", None)], "partial"),  # a chunk without an entry
    ],
)
def test_the_state_follows_the_chunk_entries(total, entries, state) -> None:  # type: ignore[no-untyped-def]
    assert completeness_of("c2_v1_e2", total, entries).state == state


def test_unembeddable_and_other_failures_are_counted_separately_and_explained() -> None:
    result = completeness_of(
        "c2_v1_e2",
        253,
        [("upserted", None)] * 251
        + [("failed", "over_limit_no_safe_split"), ("failed", "embedding_failed")],
    )
    assert (result.upserted, result.unembeddable, result.failed, result.missing) == (251, 1, 1, 2)
    assert result.state == "partial"
    message = result.message()
    assert message.startswith("251 of 253 chunks are searchable")
    assert "1 could not be embedded" in message and "1 failed" in message
    assert "over_limit_no_safe_split" in message


def test_a_fully_indexed_filing_says_so() -> None:
    result = IndexCompleteness("c2_v1_e2", 10, 10, 0, 0, 0)
    assert result.state == "complete"
    assert result.message() == "10 of 10 chunks are searchable in the serving index."
