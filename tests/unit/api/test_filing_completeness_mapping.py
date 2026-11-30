"""The public API reports partially indexed filings as partial, never as complete."""

from __future__ import annotations

from api_contract.models import filings as wf
from cii.api.public_v1 import mapping as m
from cii.contracts.completeness import IndexCompleteness
from cii.contracts.enums import StageStatus
from tests.unit.indexing.builders import make_filing


def _indexed_filing():  # type: ignore[no-untyped-def]
    filing = make_filing(accession="0000012345-25-000009")
    stages = filing.stage_status.model_copy(
        update={
            "fetch": StageStatus.succeeded,
            "parse": StageStatus.succeeded,
            "validate": StageStatus.succeeded,
            "index": StageStatus.succeeded,
        }
    )
    return filing.model_copy(update={"stage_status": stages})


def test_processing_uses_the_serving_index_entries() -> None:
    filing = _indexed_filing()
    partial = IndexCompleteness("c2_v1_e2", 253, 252, 1, 0, 0, ("over_limit_no_safe_split",))
    complete = IndexCompleteness("c2_v1_e2", 253, 253, 0, 0, 0)
    assert m.processing(filing) == "complete"  # without entries only the stage flag is known
    assert m.processing(filing, partial) == "partial"
    assert m.processing(filing, complete) == "complete"


def test_the_index_stage_of_a_partial_filing_is_partial_with_its_counts() -> None:
    partial = IndexCompleteness("c2_v1_e2", 253, 252, 1, 0, 0, ("over_limit_no_safe_split",))
    state, message = m._index_stage(StageStatus.succeeded, partial)
    assert state is wf.StageState.PARTIAL
    assert message is not None and "252 of 253 chunks" in message
    assert "over_limit_no_safe_split" in message
    state, message = m._index_stage(StageStatus.succeeded, None)
    assert state is wf.StageState.SUCCEEDED and message is None


def test_the_store_side_rule_for_unindexed_filings_matches_processing() -> None:
    """The filing list filters filings without an index stage in the store (live acceptance
    2026-11-30: the processing filter took 86 s on Render); the rule must equal ``processing``."""
    from itertools import product

    from cii.registry.models import unindexed_processing_of

    base = make_filing(accession="0000012345-25-000010")
    for fetch, parse, validate in product(list(StageStatus), repeat=3):
        stages = base.stage_status.model_copy(
            update={"fetch": fetch, "parse": parse, "validate": validate, "index": StageStatus.not_requested}
        )
        filing = base.model_copy(update={"stage_status": stages})
        assert unindexed_processing_of(fetch, parse, validate) == m.processing(filing), (fetch, parse, validate)
